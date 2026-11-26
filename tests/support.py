import threading
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

from playwright.sync_api import sync_playwright

from app import create_app, token_hash as token_digest

ADMIN = {'email': 'admin@inventario.test', 'password': 'Inventario123!'}
LOGIN = '/api/auth/login'
ME = '/api/auth/me'
LOGOUT = '/api/auth/logout'
PRODUCTS = '/api/products'
USERS = '/api/users'
USER = {'name': 'Cuenta QA', 'email': 'cuenta@prueba.test', 'role': 'viewer', 'password': 'ClavePrueba123'}
PRODUCT = {'name': 'Producto QA', 'sku': 'QA-001', 'category': 'Pruebas', 'price': '12.35', 'stock': 2}
MISSING = object()


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *_args):
        pass


class Environment:
    def __init__(self):
        self.storage = TemporaryDirectory()
        self.path = Path(self.storage.name) / 'test.sqlite3'
        self.playwright = sync_playwright().start()
        self.browser = None
        self.start()

    def start(self):
        self.server = make_server('127.0.0.1', 0, create_app(self.path, demo=True),
                                  handler_class=QuietHandler)
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop_server(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def close(self):
        if self.browser:
            self.browser.close()
        self.playwright.stop()
        self.stop_server()
        self.storage.cleanup()


ENV = None


class ApiCase(unittest.TestCase):
    def setUp(self):
        self.admin = self.client(ADMIN)
        self.token = self._testMethodName.replace('_', '-')[-28:]

    def client(self, account=None):
        client = ENV.playwright.request.new_context(base_url=ENV.url, timeout=5000)
        self.addCleanup(client.dispose)
        if account:
            self.request(client, 'POST', LOGIN, 200, account)
        return client

    def request(self, client, method, path, expected, data=MISSING, **kwargs):
        if data is not MISSING:
            kwargs['data'] = data
        response = client.fetch(path, method=method, **kwargs)
        self.assertEqual(response.status, expected, f'{method} {path}: {response.text()[:240]}')
        return response

    def make(self, path, **changes):
        return self.request(self.admin, 'POST', path, 201, self.payload(path, **changes)).json()

    def payload(self, path, **changes):
        base = {**USER, 'email': f'{self.token}@prueba.test'} if path == USERS else {
            **PRODUCT, 'sku': self.token}
        return {**base, **changes}

    def seed_id(self, path):
        return self.request(self.admin, 'GET', path, 200).json()[0]['id']


def add_case(cls, name, check, *args):
    def test(self):
        check(self, *args)
    method = 'test_' + name
    if hasattr(cls, method):
        raise ValueError(f'Caso duplicado: {cls.__name__}.{method}')
    setattr(cls, method, test)
