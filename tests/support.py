import json
import unittest
from contextlib import closing
from html.parser import HTMLParser
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode

from studio.bench.http_server import WorkshopHTTPServer
from studio.bench.workshop import Workshop


def trial(name, positions, effects):
    return {
        'name': name,
        'positions': list(positions),
        'effects': {
            layout: {'reading': reading, 'finish_positions': list(allowed)}
            for layout, (reading, allowed) in effects.items()
        },
    }


def two_layouts(job_id='two'):
    return {
        'job_id': job_id,
        'design': '河岸版样',
        'layouts': ['甲', '乙'],
        'positions': ['E', 'P', 'Q'],
        'trials': [
            trial('左试', ['E'], {'甲': ('X', ['P']), '乙': ('X', ['Q'])}),
            trial('右试', ['E'], {'甲': ('A', ['P']), '乙': ('B', ['Q'])}),
        ],
    }


def single_layout(job_id='single'):
    return {
        'job_id': job_id,
        'design': '窗格版样',
        'layouts': ['甲'],
        'positions': ['E', 'P'],
        'trials': [trial('边试', ['E'], {'甲': ('A', ['P'])})],
    }


def occupancy(connection, job_id):
    rows = connection.execute('''
        SELECT position, state, permit_no FROM paper_usage WHERE job_id = ? ORDER BY position
    ''', (job_id,))
    return [tuple(row) for row in rows]


def collection_numbers(connection):
    return [row['sample_no'] for row in connection.execute('SELECT sample_no FROM collections ORDER BY sample_no')]


class Page(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.source = source
        self.tags = []
        self.forms = {}
        self.active_form = None
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if tag == 'form':
            self.active_form = attrs['action']
            self.forms[self.active_form] = {}
        if tag == 'input' and self.active_form is not None and attrs.get('type') == 'hidden':
            self.forms[self.active_form][attrs['name']] = attrs['value']

    def handle_endtag(self, tag):
        if tag == 'form':
            self.active_form = None

    def form(self, action):
        return dict(self.forms[action])

    def matching(self, tag, **attrs):
        return [
            values for name, values in self.tags
            if name == tag and all(values.get(key) == value for key, value in attrs.items())
        ]

    def field(self, key):
        return next((attrs[key] for _, attrs in self.tags if key in attrs), None)

    def choices(self, name):
        return [attrs['value'] for attrs in self.matching('button', name=name)]

    def evidence(self):
        return {
            key: self.field('data-' + key)
            for key in ('sample', 'job', 'permit', 'reading', 'position')
        }


class LiveWorkshop:
    def __init__(self, db_path):
        self.db_path = db_path
        self.server = None

    def start(self):
        self.workshop = Workshop(self.db_path)
        self.workshop.initialize()
        self.server = WorkshopHTTPServer(self.workshop, 0)
        self.port = self.server.server_port
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        self.thread.start()

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.thread.join(5)
            self.server.server_close()
            self.server = None
            if self.thread.is_alive():
                raise RuntimeError('本地测试服务未结束。')

    def restart(self):
        self.stop()
        self.start()

    def request(self, method, path, body=None, headers=None):
        with closing(HTTPConnection('127.0.0.1', self.port, timeout=5)) as client:
            client.request(method, path, body=body, headers=headers or {})
            with client.getresponse() as response:
                return response.status, response.read().decode('utf-8')

    def discard_reading_reply(self, fields):
        with closing(HTTPConnection('127.0.0.1', self.port, timeout=5)) as client:
            client.request('POST', '/reading', body=urlencode(fields), headers={
                'Content-Type': 'application/x-www-form-urlencoded',
            })
            # 首部表示请求已完成提交。测试客户端关掉响应，不把办理页面交给操作者。
            with client.getresponse() as response:
                return response.status


def job_url(job_id, path='/job'):
    return path + '?' + urlencode({'job': job_id})


class WorkshopCase(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.app = LiveWorkshop(self.path / 'workshop.sqlite3')
        self.app.start()
        self.addCleanup(self.app.stop)

    @property
    def workshop(self):
        return self.app.workshop

    def page(self, path, fields=None, *, status=200):
        if fields is None:
            actual, body = self.app.request('GET', path)
        else:
            actual, body = self.app.request('POST', path, urlencode(fields), {
                'Content-Type': 'application/x-www-form-urlencoded',
            })
        self.assertEqual(actual, status, body)
        return Page(body)

    def register(self, definition, *, status=200):
        actual, body = self.app.request('POST', '/jobs', json.dumps(definition).encode('utf-8'), {
            'Content-Type': 'application/json',
        })
        self.assertEqual(actual, status, body)
        return json.loads(body)

    def formal(self, permit_no):
        actual, body = self.app.request('GET', f'/trial?permit={permit_no}', headers={'Accept': 'application/json'})
        self.assertEqual(actual, 200, body)
        return json.loads(body)

    def issue(self, job_id, choice):
        choices = self.page(job_url(job_id))
        self.assertIn(choice, choices.choices('choice'))
        return self.page('/issue', {**choices.form('/issue'), 'choice': choice})

    def read_trial(self, issued, reading):
        fields = issued.form('/reading')
        self.assertEqual(fields, {'permit': issued.field('data-permit')})
        return self.page('/reading', {**fields, 'reading': reading})

    def finish(self, reading_page, position):
        self.assertIn(position, reading_page.choices('position'))
        return self.page('/finish', {**reading_page.form('/finish'), 'position': position})
