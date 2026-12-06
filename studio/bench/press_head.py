"""Loopback fixture for a shared press head with one result slot."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4


MARKER_LIMIT = 65_536
BODY_LIMIT = 1024 * 1024
DESKS = ('left', 'right')


class DeviceError(ValueError):
    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status = status


class PressHead:
    def __init__(self):
        self._desk = 'left'
        self._last = None
        self._fault = None
        self._lock = Lock()

    def _require_connection(self, desk):
        if desk not in DESKS:
            raise DeviceError(400, 'unknown desk')
        if desk != self._desk:
            raise DeviceError(409, 'head connected to the other desk')

    def last(self, desk):
        with self._lock:
            self._require_connection(desk)
            return None if self._last is None else self._last.copy()

    def press(self, desk, marker):
        if not isinstance(marker, str) or not marker or not marker.isprintable():
            raise DeviceError(400, 'expected a nonempty printable marker')
        if len(marker.encode('utf-8')) > MARKER_LIMIT:
            raise DeviceError(400, 'marker too large')
        with self._lock:
            self._require_connection(desk)
            fault, self._fault = self._fault, None
            if fault == 'before':
                return None
            self._last = {'device_no': uuid4().hex, 'marker': marker}
            if fault == 'after':
                return None
            return self._last.copy()

    def move(self):
        with self._lock:
            if self._desk != 'left':
                raise DeviceError(409, 'head already moved')
            self._desk = 'right'
            return {'desk': self._desk}

    def drop_next_reply(self, point):
        if point not in ('before', 'after'):
            raise DeviceError(400, 'expected before or after')
        with self._lock:
            self._fault = point
        return {'point': point}


class PressHeadHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._respond('GET')

    def do_POST(self):
        self._respond('POST')

    def _respond(self, method):
        try:
            payload = self._route(method)
            status = 200
        except DeviceError as error:
            status, payload = error.status, {'error': str(error)}
        if payload is None:
            self.close_connection = True
            return
        raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _route(self, method):
        try:
            target = urlsplit(self.path)
        except ValueError as error:
            raise DeviceError(400, 'invalid request target') from error
        head = self.server.head
        if method == 'GET':
            if target.path == '/ready' and not target.query:
                return {'ready': True}
            if target.path == '/last':
                params = parse_qs(target.query, keep_blank_values=True)
                if params.keys() != {'desk'} or len(params['desk']) != 1:
                    raise DeviceError(400, 'expected one desk')
                return {'last': head.last(params['desk'][0])}
        elif not target.query:
            if target.path == '/press':
                payload = self._body('desk', 'marker')
                return head.press(payload['desk'], payload['marker'])
            if target.path == '/fixture/move':
                self._body()
                return head.move()
            if target.path == '/fixture/fault':
                return head.drop_next_reply(self._body('point')['point'])
        raise DeviceError(404, 'unknown device route')

    def _body(self, *fields):
        if self.headers.get_content_type() != 'application/json':
            raise DeviceError(415, 'expected application/json')
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length > BODY_LIMIT:
                raise DeviceError(413, 'request too large')
            if length <= 0:
                raise ValueError('missing JSON body')
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError('incomplete JSON body')
            value = json.loads(raw.decode('utf-8'))
        except DeviceError:
            raise
        except ValueError as error:
            raise DeviceError(400, 'invalid JSON body') from error
        if not isinstance(value, dict) or value.keys() != set(fields):
            raise DeviceError(400, 'unexpected JSON fields')
        return value


class PressHeadServer(ThreadingHTTPServer):
    def __init__(self, port):
        self.head = PressHead()
        super().__init__(('127.0.0.1', port), PressHeadHandler)


def main():
    parser = argparse.ArgumentParser(description='共用压头夹具')
    parser.add_argument('--port', required=True, type=int)
    args = parser.parse_args()
    with PressHeadServer(args.port) as server:
        print(f'http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
