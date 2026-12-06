"""Exercise only the provided device and seeded V1 stations over HTTP."""
import json
import unittest
from contextlib import contextmanager
from http.client import HTTPConnection, RemoteDisconnected
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from studio.bench.press_head import MARKER_LIMIT, PressHeadServer
from studio.bench.press_station import make_station


@contextmanager
def running(server):
    with server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def request(port, path, payload=None):
    connection = HTTPConnection('127.0.0.1', port, timeout=5)
    headers = {'Accept': 'application/json'}
    try:
        if payload is None:
            connection.request('GET', path, headers=headers)
        else:
            headers['Content-Type'] = 'application/json'
            connection.request('POST', path, json.dumps(payload), headers)
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


class FixtureTest(unittest.TestCase):
    def test_device_slot(self):
        with running(PressHeadServer(0)) as port:
            self.assertEqual(request(port, '/ready'), (200, {'ready': True}))
            left = {'desk': 'left', 'marker': '界' * (MARKER_LIMIT // 3) + 'a'}
            self.assertEqual(request(port, '/last?desk=left'), (200, {'last': None}))
            self.assertEqual(request(port, '/last?desk=right')[0], 409)
            self.assertEqual(request(port, '/press', {**left, 'marker': left['marker'] + 'x'})[0], 400)
            self.assertEqual(request(port, '/fixture/fault', {'point': 'before'})[0], 200)
            with self.assertRaises(RemoteDisconnected):
                request(port, '/press', left)
            self.assertEqual(request(port, '/last?desk=left'), (200, {'last': None}))
            self.assertEqual(request(port, '/fixture/fault', {'point': 'after'})[0], 200)
            with self.assertRaises(RemoteDisconnected):
                request(port, '/press', left)
            status, result = request(port, '/last?desk=left')
            self.assertEqual(status, 200)
            first = result['last']
            self.assertEqual(first['marker'], left['marker'])
            self.assertTrue(first['device_no'])
            self.assertEqual(request(port, '/fixture/move', {}), (200, {'desk': 'right'}))
            self.assertEqual(request(port, '/last?desk=left')[0], 409)
            self.assertEqual(request(port, '/last?desk=right'), (200, {'last': first}))
            status, second = request(port, '/press', {'desk': 'right', 'marker': left['marker']})
            self.assertEqual(status, 200)
            self.assertNotEqual(second['device_no'], first['device_no'])
            self.assertEqual(request(port, '/last?desk=right'), (200, {'last': second}))
            self.assertEqual(request(port, '/fixture/move', {})[0], 409)

    def test_independent_paper_databases(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with running(PressHeadServer(0)) as device:
                head_url = f'http://127.0.0.1:{device}'
                for role in ('left', 'right', 'center', 'right'):
                    server = make_station(root / f'{role}.sqlite3', 0, role=role,
                                          head_url=head_url, seed=True)
                    with running(server) as port:
                        for permit, paper, positions in ((1, 'ink', ['P', 'Q']), (2, 'white', ['P'])):
                            status, body = request(port, f'/trial?permit={permit}')
                            self.assertEqual(status, 200)
                            self.assertEqual(body['permit']['job_id'], paper)
                            self.assertEqual(body['reading'], 'A')
                            self.assertEqual(body['finish_positions'], positions)
            self.assertEqual(sorted(p.name for p in root.glob('*.sqlite3')),
                             ['center.sqlite3', 'left.sqlite3', 'right.sqlite3'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
