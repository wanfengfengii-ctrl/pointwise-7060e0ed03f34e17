import argparse
import json
import sqlite3
from dataclasses import asdict
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from studio.bench.finish_page import render_signed_sample, submit_finish
from studio.bench.job_page import render_job_page
from studio.bench.reading_page import render_trial_status, submit_reading
from studio.bench.trial_forms import submit_trial_choice
from studio.bench.workshop import Workshop
from studio.catalog.jobs import JobDefinitionConflict, JobNotFound, decode_definition, register_job
from studio.finish.positions import FinishPositionError
from studio.finish.receipts import SampleNotFound
from studio.press.acceptance import EvidenceMissing
from studio.press.head_client import HeadClient, HeadFault, HeadRejected
from studio.press.markers import MarkerError
from studio.press.pages import (
    render_center_press,
    render_station_press,
    submit_center_evidence,
    submit_shared_finish,
    submit_slot_claim,
)
from studio.press.records import DeviceUnavailable, PressConflict, get_evidence, receipt_device_no
from studio.press.service import (
    call_press,
    guard_slot,
    reconcile_press,
    stage_preparation,
    stage_preservation,
)
from studio.review.collection import collect_sample
from studio.review.sample_view import render_collected_sample, render_job_review, render_review_inbox
from studio.trial.eligibility import TrialIneligible
from studio.trial.permits import PermitNotFound, get_permit
from studio.trial.readings import ReadingError, TrialStatus, get_trial_status
from studio.trial.usage import PositionUnavailable


class RequestError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _fields(encoded: str, *names: str) -> dict[str, str]:
    try:
        fields = parse_qs(encoded, keep_blank_values=True, strict_parsing=True, errors='strict', max_num_fields=16)
    except ValueError as error:
        raise RequestError(400, '请求参数格式有误。') from error
    if fields.keys() != set(names) or any(len(values) != 1 for values in fields.values()):
        raise RequestError(400, '请求参数缺失、重复或超出此入口的字段。')
    return {key: values[0] for key, values in fields.items()}


def _number(value: str) -> int:
    if value.isascii() and value.isdecimal() and len(value) <= 19:
        number = int(value)
        if 0 < number <= 9223372036854775807:
            return number
    raise RequestError(400, '条号或样号须为有效的正整数。')


def _html(title: str, fragment: str, status: int = 200) -> tuple[int, str, str]:
    body = f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} · 版画工坊</title>
<style>
body {{ max-width: 48rem; margin: 2rem auto; padding: 0 1rem; font: 1rem/1.65 system-ui, sans-serif; color: #27251f; background: #fbfaf5; }}
nav {{ display: flex; gap: 1.5rem; border-bottom: 1px solid #beb8a4; padding-bottom: .7rem; }}
a {{ color: #285543; }}
button, input {{ font: inherit; padding: .35rem .55rem; }}
button {{ background: #285543; color: white; border: 1px solid #285543; border-radius: .25rem; cursor: pointer; }}
li {{ margin: .55rem 0; }}
section {{ margin: 1.1rem 0; }}
dd {{ margin: 0 0 .55rem 0; }}
[role=alert] {{ border-left: .3rem solid #9b432d; padding: .4rem .8rem; background: #f5e9dd; }}
</style></head><body><nav><a href="/">师傅工作台</a><a href="/review">助教复核</a><a href="/press">压头办理台</a></nav>
<main>{fragment}</main></body></html>'''
    return status, 'text/html; charset=utf-8', body


def _json(value: object, status: int = 200) -> tuple[int, str, str]:
    return status, 'application/json; charset=utf-8', json.dumps(value, ensure_ascii=False)


def _find_job_form() -> str:
    return (
        '<h1>版画校样工作台</h1><form method="get" action="/job">'
        '<label>工单号 <input name="job" required autofocus></label> '
        '<button>打开工单</button></form>'
    )


def _trial_page(connection: sqlite3.Connection, status: TrialStatus) -> str:
    link = escape('/job?' + urlencode({'job': status.permit.job_id}))
    return f'<h1>试条办理</h1><p><a href="{link}">回到工单</a></p>' + render_trial_status(connection, status)


class WorkshopHandler(BaseHTTPRequestHandler):
    @property
    def workshop(self) -> Workshop:
        return self.server.workshop

    def do_GET(self) -> None:
        self._respond('GET')

    def do_POST(self) -> None:
        self._respond('POST')

    def _respond(self, method: str) -> None:
        path = ''
        try:
            try:
                target = urlsplit(self.path)
            except ValueError as error:
                raise RequestError(400, '请求地址格式有误。') from error
            path = target.path
            if method == 'GET':
                reply = self._get(path, target.query)
            else:
                if target.query:
                    raise RequestError(400, '请在请求正文提交参数。')
                reply = self._post(path)
        except RequestError as error:
            reply = self._error(path, error.status, str(error))
        except (JobNotFound, PermitNotFound, SampleNotFound) as error:
            reply = self._error(path, 404, str(error))
        except (TrialIneligible, JobDefinitionConflict, PositionUnavailable) as error:
            reply = self._error(path, 409, str(error))
        except PressConflict as error:
            reply = self._error(path, 409, str(error))
        except EvidenceMissing as error:
            reply = self._error(path, 202, str(error))
        except (DeviceUnavailable, HeadFault, HeadRejected) as error:
            reply = self._error(path, 502, str(error))
        except MarkerError as error:
            reply = self._error(path, 400, str(error))
        self._send(*reply)

    def _error(self, path: str, status: int, message: str) -> tuple[int, str, str]:
        if path == '/jobs' or (path == '/trial' and self.headers.get('Accept') == 'application/json'):
            return _json({'error': message}, status)
        return _html('办理未完成', f'<h1>办理未完成</h1><p role="alert">{escape(message)}</p>', status)

    def _get(self, path: str, query: str) -> tuple[int, str, str]:
        if path == '/':
            _fields(query)
            return _html('工作台', _find_job_form())
        if path == '/job':
            fields = _fields(query, 'job')
            return _html('工单', self.workshop.read(render_job_page, fields['job']))
        if path == '/trial':
            number = _number(_fields(query, 'permit')['permit'])
            if self.headers.get('Accept') == 'application/json':
                status = self.workshop.read(get_trial_status, number)
                return _json({**asdict(status), 'stage': status.stage})
            return _html('试条', self.workshop.read(self._resume_trial, number))
        if path == '/review':
            _fields(query)
            return _html('助教复核', self.workshop.read(render_review_inbox))
        if path == '/review/job':
            fields = _fields(query, 'job')
            return _html('工单复核', self.workshop.read(render_job_review, fields['job']))
        if path == '/press':
            _fields(query)
            role = self.server.station_role
            if role == 'center':
                return _html('中心点收', self.workshop.read(render_center_press))
            return _html(
                '压头办理',
                self.workshop.read(render_station_press, role, self.server.head_url),
            )
        raise RequestError(404, '找不到此页面。')

    def _body(self, content_type: str) -> str:
        if self.headers.get_content_type() != content_type:
            raise RequestError(415, '请求媒体类型与入口不符。')
        try:
            size = int(self.headers.get('Content-Length', ''))
        except ValueError as error:
            raise RequestError(400, '缺少有效的请求长度。') from error
        if size <= 0:
            raise RequestError(400, '请求正文不能为空。')
        if size > 1024 * 1024:
            raise RequestError(413, '请求正文过大。')
        raw = self.rfile.read(size)
        if len(raw) != size:
            raise RequestError(400, '请求正文不完整。')
        try:
            return raw.decode('utf-8')
        except UnicodeDecodeError as error:
            raise RequestError(400, '请求正文须使用 UTF-8。') from error

    def _form(self, *names: str) -> dict[str, str]:
        return _fields(self._body('application/x-www-form-urlencoded'), *names)

    def _post(self, path: str) -> tuple[int, str, str]:
        if path == '/jobs':
            body = self._body('application/json')
            try:
                definition = decode_definition(body)
                job = self.workshop.write(register_job, definition)
            except JobDefinitionConflict:
                raise
            except ValueError as error:
                raise RequestError(422, str(error)) from error
            return _json(job.definition())
        if path == '/issue':
            fields = self._form('job', 'choice')
            fragment = self.workshop.write(self._issue, fields['job'], fields['choice'])
            return _html('试条', fragment)
        if path == '/reading':
            fields = self._form('permit', 'reading')
            number = _number(fields['permit'])
            try:
                fragment = self.workshop.write(self._read_trial, number, fields['reading'])
            except (ReadingError, PositionUnavailable) as error:
                return self._resume_after_rejection(number, str(error))
            return _html('实读登记', fragment)
        if path == '/finish':
            fields = self._form('permit', 'position')
            number = _number(fields['permit'])
            shared_outcome = self.workshop.write(self._finish_shared, number, fields['position'])
            if shared_outcome is not None:
                receipt, device_no = shared_outcome
                return _html('签样', render_signed_sample(receipt, device_no=device_no))
            try:
                receipt = self.workshop.write(submit_finish, number, fields['position'])
            except (FinishPositionError, PositionUnavailable) as error:
                return self._resume_after_rejection(number, str(error))
            return _html('签样', render_signed_sample(receipt))
        if path == '/press':
            if self.server.station_role == 'center':
                raise RequestError(404, '中心不直接实压，请在点收台办理。')
            encoded = self._body('application/x-www-form-urlencoded')
            try:
                parsed = parse_qs(encoded, keep_blank_values=True, strict_parsing=True,
                                  errors='strict', max_num_fields=16)
            except ValueError as error:
                raise RequestError(400, '请求参数格式有误。') from error
            if any(len(values) != 1 for values in parsed.values()):
                raise RequestError(400, '请求参数重复。')
            single = {key: values[0] for key, values in parsed.items()}
            if single.keys() == {'target', 'op'}:
                parts = single['target'].split('|')
                if len(parts) != 3:
                    raise RequestError(400, '报办须给出原纸、原条和实位。')
                job_id, permit_text, position = (part.strip() for part in parts)
                op_no = single['op']
            elif single.keys() == {'paper', 'permit', 'position', 'op'}:
                job_id = single['paper'].strip()
                permit_text = single['permit'].strip()
                position = single['position'].strip()
                op_no = single['op']
            else:
                raise RequestError(400, '报办须含原条号、纸位和操作号。')
            self._validate_op_no(op_no)
            if not job_id or not position or job_id != job_id.strip() or position != position.strip():
                raise RequestError(400, '原纸号或实位无效。')
            permit_no = _number(permit_text)
            owned = self.workshop.read(get_permit, permit_no)
            if owned.job_id != job_id:
                raise RequestError(409, '原条号不属于所报原纸，禁止串纸办理。')
            fragment = self._run_station_press(permit_no, position, op_no)
            return _html('实压办理', fragment)
        if path == '/press/reconcile':
            if self.server.station_role == 'center':
                raise RequestError(404, '中心没有工位待核备办。')
            op_no = self._form('op')['op']
            self._validate_op_no(op_no)
            fragment = self.workshop.write(self._station_reconcile, op_no)
            return _html('接续保全', fragment)
        if path == '/press/claim':
            if self.server.station_role == 'center':
                raise RequestError(404, '槽位保全只在工位办理。')
            fields = self._form('device_no', 'marker')
            device_no = fields['device_no'].strip()
            if not device_no:
                raise RequestError(400, '设备原号不能为空。')
            evidence = self.workshop.write(submit_slot_claim, device_no, fields['marker'])
            return _html('接续保全', self._press_result_html(evidence))
        if path == '/evidence':
            if self.server.station_role != 'center':
                raise RequestError(404, '原据点收只在中心办理。')
            fields = self._form('device_no', 'marker')
            device_no, marker = fields['device_no'].strip(), fields['marker']
            if not device_no:
                raise RequestError(400, '设备原号不能为空。')
            evidence = self.workshop.write(submit_center_evidence, device_no, marker)
            fragment = (
                '<h1>原据已点收</h1>'
                f'<p data-evidence data-job="{escape(evidence.job_id)}" '
                f'data-permit="{evidence.permit_no}" data-position="{escape(evidence.position)}" '
                f'data-device="{escape(evidence.device_no)}">原纸 {escape(evidence.job_id)} · '
                f'原条 {evidence.permit_no} · 实位 {escape(evidence.position)} · '
                f'设备原号 {escape(evidence.device_no)}</p><p><a href="/press">返回点收台</a></p>'
            )
            return _html('点收完成', fragment)
        if path == '/collect':
            number = _number(self._form('sample')['sample'])
            return _html('签样领取', self.workshop.write(self._collect, number))
        raise RequestError(404, '找不到此办理入口。')

    @staticmethod
    def _finish_shared(connection: sqlite3.Connection, permit_no: int, position: str):
        receipt = submit_shared_finish(connection, permit_no, position)
        if receipt is None:
            return None
        return receipt, receipt_device_no(connection, receipt.number)

    @staticmethod
    def _validate_op_no(op_no: str) -> None:
        if not op_no or not op_no.isprintable() or op_no != op_no.strip():
            raise RequestError(400, '操作号须为非空可打印字符串，首尾不能含空白。')
        if len(op_no.encode('utf-8')) > 256:
            raise RequestError(400, '操作号过长。')

    def _run_station_press(self, permit_no: int, position: str, op_no: str) -> str:
        head = HeadClient(self.server.head_url)
        desk = self.server.station_role

        # 第一段事务：备办落库（只备办不算实压），提交后即使失答也能接续。
        operation, permit = self.workshop.write(self._prepare, permit_no, position, op_no)
        existing = self.workshop.read(get_evidence, permit_no)
        if existing is not None:
            # 同号同参的已有实绩只复领，不再次接通压头。
            return self._press_result_html(existing)

        # 压头调用在事务之外：失败不影响已提交的备办。
        self.workshop.write(lambda connection: guard_slot(connection, head, desk))
        receipt = call_press(head, desk, permit, position)

        # 第二段事务：原据归属校验通过才持久保全。
        evidence = self.workshop.write(stage_preservation, operation, permit, receipt)
        return self._press_result_html(evidence)

    @staticmethod
    def _prepare(connection: sqlite3.Connection, permit_no: int, position: str, op_no: str):
        permit = get_permit(connection, permit_no)
        operation = stage_preparation(connection, op_no, permit, position)
        return operation, permit

    def _station_reconcile(self, connection: sqlite3.Connection, op_no: str) -> str:
        head = HeadClient(self.server.head_url)
        evidence = reconcile_press(connection, head, self.server.station_role, op_no)
        return self._press_result_html(evidence)

    @staticmethod
    def _press_result_html(evidence) -> str:
        return (
            '<h1>原据已保全</h1>'
            f'<p data-evidence data-job="{escape(evidence.job_id)}" data-permit="{evidence.permit_no}" '
            f'data-position="{escape(evidence.position)}" data-device="{escape(evidence.device_no)}">'
            f'原纸 {escape(evidence.job_id)} · 原条 {evidence.permit_no} · '
            f'实位 {escape(evidence.position)} · 设备原号 {escape(evidence.device_no)}</p>'
            '<p><a href="/press">返回压头办理台</a></p>'
        )

    @staticmethod
    def _issue(connection: sqlite3.Connection, job_id: str, choice: str) -> str:
        permit = submit_trial_choice(connection, job_id, choice)
        return _trial_page(connection, get_trial_status(connection, permit.number))

    @staticmethod
    def _resume_trial(connection: sqlite3.Connection, number: int) -> str:
        return _trial_page(connection, get_trial_status(connection, number))

    @staticmethod
    def _read_trial(connection: sqlite3.Connection, number: int, reading: str) -> str:
        return _trial_page(connection, submit_reading(connection, number, reading))

    @staticmethod
    def _collect(connection: sqlite3.Connection, number: int) -> str:
        receipt = collect_sample(connection, number)
        return render_collected_sample(connection, receipt)

    def _resume_after_rejection(self, number: int, message: str) -> tuple[int, str, str]:
        current = self.workshop.read(self._resume_trial, number)
        notice = f'<p role="alert">{escape(message)}</p>'
        return _html('办理未完成', current + notice, 409)

    def _send(self, status: int, content_type: str, body: str) -> None:
        encoded = body.encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(encoded)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(encoded)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True


class WorkshopHTTPServer(ThreadingHTTPServer):
    def __init__(self, workshop: Workshop, port: int):
        self.workshop = workshop
        self.station_role = 'ordinary'
        self.head_url = ''
        self.shared_papers: dict[str, str] = {}
        super().__init__(('127.0.0.1', port), WorkshopHandler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='社区版画工坊校样台')
    commands = parser.add_subparsers(dest='command', required=True)
    init = commands.add_parser('init', help='校验并导入工单清单')
    init.add_argument('--db', required=True, type=Path)
    init.add_argument('--manifest', required=True, type=Path)
    serve = commands.add_parser('serve', help='在本机启动工作台')
    serve.add_argument('--db', required=True, type=Path)
    serve.add_argument('--port', type=int, default=8000)
    args = parser.parse_args(argv)

    workshop = Workshop(args.db)
    try:
        if args.command == 'init':
            jobs = workshop.initialize(args.manifest)
            for job in jobs:
                print(f'工单 {job.job_id} · {job.design}')
            return 0

        workshop.initialize()
        with WorkshopHTTPServer(workshop, args.port) as server:
            print(f'工作台 http://127.0.0.1:{server.server_port}/', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                return 0
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
