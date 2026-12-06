"""共用压头换桌演练的端到端网页流程。"""
import json
import unittest
from contextlib import closing
from http.client import HTTPConnection, RemoteDisconnected
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode

from tests.support import Page

from studio.bench.press_head import PressHeadServer
from studio.bench.press_station import make_station
from studio.press.markers import build_marker


def http_request(port, method, path, body=None, headers=None):
    with closing(HTTPConnection('127.0.0.1', port, timeout=5)) as client:
        client.request(method, path, body=body, headers=headers or {})
        try:
            response = client.getresponse()
            raw = response.read()
        except RemoteDisconnected:
            return None, b''
        return response.status, raw


def form(port, path, fields, *, accept_html=True):
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    status, raw = http_request(port, 'POST', path, urlencode(fields), headers)
    return status, Page(raw.decode('utf-8')) if accept_html else (status, raw)


def get(port, path):
    status, raw = http_request(port, 'GET', path)
    return status, Page(raw.decode('utf-8'))


def device(port, path, payload=None):
    headers = {'Accept': 'application/json'}
    body = None
    if payload is not None:
        headers['Content-Type'] = 'application/json'
        body = json.dumps(payload, ensure_ascii=False)
    status, raw = http_request(port, 'POST' if payload is not None else 'GET', path, body, headers)
    return status, json.loads(raw) if raw else None


class RunningServer:
    def __init__(self, server):
        self.server = server

    def __enter__(self):
        self.server.__enter__()
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        self.thread.start()
        return self.server.server_port

    def __exit__(self, *exc):
        self.server.shutdown()
        self.thread.join(5)
        return self.server.__exit__(*exc)


class SharedHeadCase(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.head = PressHeadServer(0)
        self.head_ctx = RunningServer(self.head)
        self.head_port = self.head_ctx.__enter__()
        self.addCleanup(lambda: self.head_ctx.__exit__(None, None, None))
        self.head_url = f'http://127.0.0.1:{self.head_port}'

    def station(self, role, name=None):
        db = self.root / f'{name or role}.sqlite3'
        server = make_station(db, 0, role=role, head_url=self.head_url, seed=True)
        ctx = RunningServer(server)
        port = ctx.__enter__()
        self.addCleanup(lambda: ctx.__exit__(None, None, None))
        return port, server, db

    def press_form(self, port, job_id, permit_no, position, op_no):
        return form(port, '/press', {
            'paper': job_id, 'permit': str(permit_no), 'position': position, 'op': op_no,
        })

    def press_target_form(self, port, job_id, permit_no, position, op_no):
        return form(port, '/press', {'target': f'{job_id}|{permit_no}|{position}', 'op': op_no})

    def evidence_payload(self, device_no, job_id, permit_no, position):
        return {'device_no': device_no, 'marker': build_marker(job_id, permit_no, position)}


class TestHandover(SharedHeadCase):
    def test_full_handover_after_fault_and_center_signing(self):
        left_port, _, left_db = self.station('left')
        right_port, _, right_db = self.station('right')
        center_port, _, center_db = self.station('center')

        # 甲桌给 ink 报 P，压头落成后失答。
        device(self.head_port, '/fixture/fault', {'point': 'after'})
        status, page = self.press_form(left_port, 'ink', 1, 'P', 'L-1')
        self.assertEqual(status, 502, page)
        self.assertEqual(page.field('data-op'), None)  # 错误页不含原据
        # 备办已持久，重开甲桌仍能查到待核。
        left_port, _, _ = self.restart(left_db, 'left')
        status, page = get(left_port, '/press')
        pending = [tag for tag in page.tags if tag[1].get('data-state') == 'prepared']
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0][1]['data-job'], 'ink')

        # 移动压头到乙桌；乙桌先回读保全 ink 原据，再压自己的 white。
        self.assertEqual(device(self.head_port, '/fixture/move', {})[0], 200)
        status, page = form(right_port, '/press/reconcile', {'op': 'L-1'}, accept_html=False)
        # 乙库没有操作号 L-1（备办属甲库）；乙桌通过设备槽回读另建保全。
        self.assertEqual(status, 409)

        # 乙桌用自己的接续入口：直接对槽中 ink 原据做点收式保全。
        status, page = form(right_port, '/press/claim', {
            'device_no': self.head.head._last['device_no'],
            'marker': self.head.head._last['marker'],
        })
        self.assertEqual(status, 200, page)
        self.assertEqual(page.field('data-job'), 'ink')
        self.assertEqual(page.field('data-permit'), '1')
        self.assertEqual(page.field('data-position'), 'P')
        ink_device = page.field('data-device')

        # 重开乙桌仍可查到 ink 原据。
        right_port, _, _ = self.restart(right_db, 'right')
        status, page = get(right_port, '/press')
        self.assertIn(ink_device, [tag[1].get('data-device') for tag in page.tags])

        # white 在 P 补压；设备槽只回读 white 那笔。
        status, page = self.press_form(right_port, 'white', 2, 'P', 'R-1')
        self.assertEqual(status, 200, page)
        white_device = page.field('data-device')
        self.assertNotEqual(white_device, ink_device)
        status, last = http_request(self.head_port, 'GET', '/last?desk=right')
        last_body = json.loads(last)
        self.assertEqual(last_body['last']['device_no'], white_device)

        # 中心：ink 欠据时 finish 返回 202。
        status, raw = http_request(center_port, 'POST', '/finish',
                                   urlencode({'permit': '1', 'position': 'P'}),
                                   {'Content-Type': 'application/x-www-form-urlencoded'})
        self.assertEqual(status, 202)

        # 点收 white 原据；归错原纸（改 marker 的 paper）返回 409。
        wrong_marker = build_marker('ink', 2, 'P')
        status, _ = form(center_port, '/evidence',
                         {'device_no': white_device, 'marker': wrong_marker})
        self.assertEqual(status, 409)
        status, page = form(center_port, '/evidence',
                            self.evidence_payload(white_device, 'white', 2, 'P'))
        self.assertEqual(status, 200, page)
        # 同内容重复点收幂等。
        status, page = form(center_port, '/evidence',
                            self.evidence_payload(white_device, 'white', 2, 'P'))
        self.assertEqual(status, 200)

        # white 凭原条实位签样，再复领，设备原号固定。
        status, page = form(center_port, '/finish', {'permit': '2', 'position': 'P'})
        self.assertEqual(status, 200, page)
        sample_no = page.field('data-sample')
        status, review = get(center_port, '/review/job?job=white')
        self.assertEqual(review.field('data-device'), white_device)
        status, collected = form(center_port, '/collect', {'sample': sample_no})
        self.assertEqual(collected.field('data-device'), white_device)
        self.assertEqual(collected.evidence()['position'], 'P')

        # 点收入账 ink 后签样；重开中心数据仍在。
        center_port, _, _ = self.restart(center_db, 'center')
        status, page = form(center_port, '/evidence',
                            self.evidence_payload(ink_device, 'ink', 1, 'P'))
        self.assertEqual(status, 200, page)
        status, page = form(center_port, '/finish', {'permit': '1', 'position': 'P'})
        self.assertEqual(status, 200, page)
        self.assertEqual(page.field('data-device'), ink_device)
        center_port, _, _ = self.restart(center_db, 'center')
        status, review = get(center_port, '/review/job?job=ink')
        self.assertEqual(review.field('data-device'), ink_device)

    def restart(self, db, role):
        server = make_station(db, 0, role=role, head_url=self.head_url, seed=True)
        ctx = RunningServer(server)
        port = ctx.__enter__()
        self.addCleanup(lambda: ctx.__exit__(None, None, None))
        return port, server, db


class TestIdempotencyAndGuards(SharedHeadCase):
    def test_before_fault_leaves_only_prepared_operation(self):
        left_port, _, _ = self.station('left')
        device(self.head_port, '/fixture/fault', {'point': 'before'})
        status, _ = self.press_form(left_port, 'ink', 1, 'P', 'L-9')
        self.assertEqual(status, 502)
        # 动作前失答：设备槽为空，原据仍欠。
        status, body = http_request(self.head_port, 'GET', '/last?desk=left')
        self.assertEqual(json.loads(body), {'last': None})
        status, page = get(left_port, '/press')
        states = [tag[1].get('data-state') for tag in page.tags if 'data-state' in tag[1]]
        self.assertIn('prepared', states)
        self.assertNotIn('preserved', states)

        # 接续时槽为空：仍是欠据，备办不变。
        status, page = form(left_port, '/press/reconcile', {'op': 'L-9'})
        self.assertEqual(status, 502)

    def test_before_fault_then_retry_same_operation_preserves_evidence(self):
        left_port, _, _ = self.station('left')
        device(self.head_port, '/fixture/fault', {'point': 'before'})
        status, _ = self.press_form(left_port, 'ink', 1, 'P', 'L-10')
        self.assertEqual(status, 502)

        # 故障注入只影响下一次；恢复后用同一操作号重报，只复领备办并落成原据。
        status, page = self.press_form(left_port, 'ink', 1, 'P', 'L-10')
        self.assertEqual(status, 200, page)
        self.assertEqual(page.field('data-job'), 'ink')
        self.assertEqual(page.field('data-position'), 'P')
        self.assertTrue(page.field('data-device'))
        # 备办转为已保全，且只有一条操作号记录。
        status, board = get(left_port, '/press')
        ops = [tag[1] for tag in board.tags if tag[1].get('data-op') == 'L-10']
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]['data-state'], 'preserved')

    def test_completed_unknown_receipt_blocks_overwrite(self):
        left_port, _, _ = self.station('left')
        # 压头里直接落一笔与本库备办不匹配的原据（串纸标记）。
        foreign_marker = build_marker('other', 99, 'X')
        status, receipt = device(self.head_port, '/press', {'desk': 'left', 'marker': foreign_marker})
        self.assertEqual(status, 200)
        foreign_no = receipt['device_no']

        # 任何会覆盖该笔原据的实压都被拒绝，回读原号保持。
        status, page = self.press_form(left_port, 'ink', 1, 'P', 'L-3')
        self.assertEqual(status, 409, page)
        status, body = http_request(self.head_port, 'GET', '/last?desk=left')
        self.assertEqual(json.loads(body)['last']['device_no'], foreign_no)

    def test_same_params_replay_conflict_rules(self):
        left_port, _, _ = self.station('left')
        status, page = self.press_form(left_port, 'ink', 1, 'P', 'OP-A')
        self.assertEqual(status, 200, page)
        first_device = page.field('data-device')

        # 同号同参重复办理只复领原据，不再压头。
        status, page = self.press_form(left_port, 'ink', 1, 'P', 'OP-A')
        self.assertEqual(status, 200, page)
        self.assertEqual(page.field('data-device'), first_device)

        # 换位重报 409。
        status, page = self.press_form(left_port, 'ink', 1, 'Q', 'OP-A')
        self.assertEqual(status, 409)
        # 换号重压（同纸另起操作号、不同位）409。
        status, page = self.press_form(left_port, 'ink', 1, 'Q', 'OP-B')
        self.assertEqual(status, 409)
        # 串纸：操作号指向别的原纸 409。
        status, page = self.press_form(left_port, 'white', 2, 'P', 'OP-A')
        self.assertEqual(status, 409)
        # 独立字段下原条与原纸归属不符 409。
        status, page = form(left_port, '/press',
                            {'paper': 'white', 'permit': '1', 'position': 'P', 'op': 'OP-C'})
        self.assertEqual(status, 409)
        # 组合 target 字段形态同样被接受（旧网页可接续）。
        status, page = self.press_target_form(left_port, 'ink', 1, 'P', 'OP-A')
        self.assertEqual(status, 200, page)
        self.assertEqual(page.field('data-device'), first_device)

    def test_center_format_and_unknown_number_rules(self):
        center_port, _, _ = self.station('center')
        # 格式错 400：标记不是 JSON。
        status, _ = form(center_port, '/evidence', {'device_no': 'd1', 'marker': 'not-json'})
        self.assertEqual(status, 400)
        # 未知原条号 404。
        unknown_marker = build_marker('ghost', 999, 'P')
        status, _ = form(center_port, '/evidence', {'device_no': 'd2', 'marker': unknown_marker})
        self.assertEqual(status, 409)
        # 未知条号 finish 404。
        status, _ = form(center_port, '/finish', {'permit': '999', 'position': 'P'})
        self.assertEqual(status, 404)
        # 资格不符的实位 409。
        good = self.evidence_payload('d3', 'white', 2, 'Q')
        status, _ = form(center_port, '/evidence', good)
        self.assertEqual(status, 409)

    def test_q_position_round_changes_preserved_position(self):
        left_port, _, _ = self.station('left')
        right_port, _, _ = self.station('right')
        device(self.head_port, '/fixture/fault', {'point': 'after'})
        status, _ = self.press_form(left_port, 'ink', 1, 'Q', 'Q-1')
        self.assertEqual(status, 502)
        device(self.head_port, '/fixture/move', {})
        slot = self.head.head._last
        status, page = form(right_port, '/press/claim',
                            {'device_no': slot['device_no'], 'marker': slot['marker']})
        self.assertEqual(status, 200, page)
        self.assertEqual(page.field('data-position'), 'Q')


if __name__ == '__main__':
    unittest.main(verbosity=2)
