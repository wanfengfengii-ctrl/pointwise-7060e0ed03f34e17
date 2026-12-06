"""共用压头设备的本机 HTTP 客户端。"""
import json
from http.client import HTTPConnection, RemoteDisconnected
from urllib.parse import urlencode, urlsplit


class HeadFault(RuntimeError):
    """压头在动作前或动作后失答，连接已关闭且没有 HTTP 响应。"""


class HeadRejected(RuntimeError):
    """压头以明确状态码拒绝，例如未接通返回 409。"""


class HeadClient:
    def __init__(self, head_url: str, *, timeout: float = 5.0):
        target = urlsplit(head_url)
        if target.scheme != 'http' or not target.hostname or target.query or target.fragment:
            raise ValueError('压头地址须为不含查询串的 http 地址。')
        self._host = target.hostname
        self._port = target.port or 80
        self._prefix = target.path.rstrip('/')
        self._timeout = timeout

    def _connect(self) -> HTTPConnection:
        return HTTPConnection(self._host, self._port, timeout=self._timeout)

    def _request(self, method: str, path: str, payload: object | None = None) -> dict:
        headers = {'Accept': 'application/json'}
        body = None
        if payload is not None:
            headers['Content-Type'] = 'application/json'
            body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        connection = self._connect()
        try:
            connection.request(method, self._prefix + path, body=body, headers=headers)
            response = connection.getresponse()
            raw = response.read()
            if response.status != 200:
                try:
                    message = json.loads(raw.decode('utf-8')).get('error', raw.decode('utf-8'))
                except ValueError:
                    message = raw.decode('utf-8', 'replace')
                raise HeadRejected(f'{response.status} {message}')
            return json.loads(raw.decode('utf-8'))
        except (OSError, RemoteDisconnected, json.JSONDecodeError) as error:
            if isinstance(error, HeadRejected):
                raise
            raise HeadFault('压头失答或不可接通。') from error
        finally:
            connection.close()

    def ready(self) -> bool:
        return bool(self._request('GET', '/ready').get('ready'))

    def last(self, desk: str) -> dict | None:
        return self._request('GET', '/last?' + urlencode({'desk': desk}))['last']

    def press(self, desk: str, marker: str) -> dict:
        return self._request('POST', '/press', {'desk': desk, 'marker': marker})
