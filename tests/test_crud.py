from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, build_opener, HTTPCookieProcessor
from http.cookiejar import CookieJar
import json

import support
from support import ADMIN, ApiCase, LOGIN, PRODUCTS, USERS, MISSING, add_case


class Crud(ApiCase):
    def test_own_account_cannot_be_deleted(self):
        self.request(self.admin, 'DELETE', f'{USERS}/{self.seed_id(USERS)}', 409)

    def test_own_admin_role_cannot_be_downgraded(self):
        self.request(self.admin, 'PUT', f'{USERS}/{self.seed_id(USERS)}', 409,
                     self.payload(USERS, role='viewer'))

    def test_second_admin_can_manage_users_and_products(self):
        self.make(USERS, role='admin')
        client = self.client(self.payload(USERS))
        self.request(client, 'GET', USERS, 200)
        self.request(client, 'POST', PRODUCTS, 201, self.payload(PRODUCTS))

    def test_live_permission_change(self):
        user = self.make(USERS)
        viewer = self.client(self.payload(USERS))
        path = f'{USERS}/{user["id"]}'
        self.request(viewer, 'GET', USERS, 403)
        self.request(self.admin, 'PUT', path, 200, self.payload(USERS, role='admin', password=''))
        self.request(viewer, 'GET', USERS, 200)
        self.request(self.admin, 'PUT', path, 200, self.payload(USERS, role='viewer', password=''))
        self.request(viewer, 'GET', USERS, 403)

    def test_reject_cross_site_write(self):
        self.request(self.admin, 'POST', PRODUCTS, 403, self.payload(PRODUCTS),
                     headers={'Sec-Fetch-Site': 'cross-site'})

    def test_same_origin_write_supported(self):
        self.request(self.admin, 'POST', PRODUCTS, 201, self.payload(PRODUCTS),
                     headers={'Sec-Fetch-Site': 'same-origin'})

    def test_persistence_after_server_restart(self):
        # Dedicated database so this E2E API test can restart without affecting the suite.
        env = support.Environment.__new__(support.Environment)
        with TemporaryDirectory() as directory:
            env.path = Path(directory) / 'restart.sqlite3'
            opener = build_opener(HTTPCookieProcessor(CookieJar()))

            def request(path, data=None):
                body = json.dumps(data).encode() if data is not None else None
                req = Request(env.url + path, data=body,
                              headers={'Content-Type': 'application/json'})
                with opener.open(req, timeout=5) as response:
                    return json.load(response)

            env.start()
            try:
                request(LOGIN, ADMIN)
                product = request(PRODUCTS, self.payload(PRODUCTS))
                user = request(USERS, self.payload(USERS))
            finally:
                env.stop_server()
            env.start()
            try:
                request(LOGIN, ADMIN)
                self.assertEqual(request(f'{PRODUCTS}/{product["id"]}'), product)
                self.assertEqual(request(f'{USERS}/{user["id"]}'), user)
                self.assertEqual(len(request(PRODUCTS)), 6)
            finally:
                env.stop_server()


def accepts(self, path, field, value, result_key, expected, method):
    changes = {field: value}
    payload = self.payload(path, **changes)
    if method == 'POST':
        response = self.request(self.admin, method, path, 201, payload).json()
        target = f'{path}/{response["id"]}'
    else:
        original = self.make(path)
        target = f'{path}/{original["id"]}'
        response = self.request(self.admin, method, target, 200, payload).json()
    saved = self.request(self.admin, 'GET', target, 200).json()
    self.assertEqual(saved, response)
    if field == 'password':
        self.assertNotIn('password', saved)
        self.client(self.payload(USERS, password=expected))
    else:
        self.assertEqual(saved[result_key], expected)
    self.request(self.admin, 'DELETE', target, 200)


valid_products = [
    ('name_min', 'name', 'a', 'name', 'a'), ('name_max', 'name', 'é' * 120, 'name', 'é' * 120),
    ('name_trim', 'name', '  Café molido  ', 'name', 'Café molido'),
    ('name_punctuation', 'name', 'Cable USB-C / 2 m', 'name', 'Cable USB-C / 2 m'),
    ('sku_min', 'sku', 'z', 'sku', 'Z'), ('sku_max', 'sku', 'z' * 40, 'sku', 'Z' * 40),
    ('sku_trim_upper', 'sku', '  ab-21.x  ', 'sku', 'AB-21.X'),
    ('category_min', 'category', 'A', 'category', 'A'),
    ('category_max', 'category', 'R' * 80, 'category', 'R' * 80),
    ('category_trim', 'category', '  Conexión  ', 'category', 'Conexión'),
    ('price_zero', 'price', 0, 'price_cents', 0),
    ('price_cent', 'price', '0.01', 'price_cents', 1),
    ('price_maximum', 'price', '1000000.00', 'price_cents', 100000000),
    ('price_before_maximum', 'price', '999999.99', 'price_cents', 99999999),
    ('price_numeric', 'price', 1.23, 'price_cents', 123),
    ('price_integer', 'price', 18, 'price_cents', 1800),
    ('price_exact_trailing_zeros', 'price', '1.2300', 'price_cents', 123),
    ('stock_zero', 'stock', 0, 'stock', 0), ('stock_one', 'stock', 1, 'stock', 1),
    ('stock_maximum', 'stock', 1000000, 'stock', 1000000),
    ('stock_before_maximum', 'stock', 999999, 'stock', 999999),
]
email_max = 'a' * 247 + '@b.test'
valid_users = [
    ('name_min', 'name', 'a', 'name', 'a'),
    ('name_max', 'name', 'ñ' * 100, 'name', 'ñ' * 100),
    ('name_trim', 'name', '   Ana Mérida  ', 'name', 'Ana Mérida'),
    ('name_hyphen', 'name', 'Ana María Ruiz-López', 'name', 'Ana María Ruiz-López'),
    ('email_trim_lower', 'email', '  QA@Empresa.TEST  ', 'email', 'qa@empresa.test'),
    ('email_subdomain', 'email', 'qa@ventas.empresa.test', 'email', 'qa@ventas.empresa.test'),
    ('email_plus', 'email', 'qa+ventas@empresa.test', 'email', 'qa+ventas@empresa.test'),
    ('email_limit', 'email', email_max, 'email', email_max),
    ('role_admin', 'role', 'admin', 'role', 'admin'),
    ('role_viewer', 'role', 'viewer', 'role', 'viewer'),
    ('password_min', 'password', 'abc12345', None, 'abc12345'),
    ('password_max', 'password', 'a' * 128, None, 'a' * 128),
    ('password_unicode', 'password', 'Clavé🔑2026', None, 'Clavé🔑2026'),
    ('password_spaces', 'password', ' clave2026 ', None, ' clave2026 '),
]
for path, label, cases in [(PRODUCTS, 'product', valid_products), (USERS, 'user', valid_users)]:
    for method in ('POST', 'PUT'):
        for name, *args in cases:
            add_case(Crud, f'{label}_{method.lower()}_{name}', accepts, path, *args, method)


def check_duplicate(self, path, method):
    first = self.make(path)
    field = 'email' if path == USERS else 'sku'
    duplicate = first[field].swapcase()
    target = path
    if method == 'PUT':
        second = self.make(path, **{field: ('other-' + first[field])})
        target += '/' + str(second['id'])
    self.request(self.admin, method, target, 409, self.payload(path, **{field: f' {duplicate} '}))


def missing_id(self, path, method):
    self.request(self.admin, method, f'{path}/9223372036854775807', 404,
                 self.payload(path) if method == 'PUT' else MISSING)


def check_access(self, path, method, level, item_path):
    client = self.client()
    if level == 'viewer':
        self.make(USERS)
        client = self.client(self.payload(USERS))
    response_code = 401
    if level == 'viewer':
        response_code = 200 if path == PRODUCTS and method == 'GET' else 403
    url = f'{path}/{self.seed_id(path)}' if item_path else path
    self.request(client, method, url, response_code,
                 self.payload(path) if method in ('POST', 'PUT') else MISSING)


for path, label in [(PRODUCTS, 'product'), (USERS, 'user')]:
    for method in ('POST', 'PUT'):
        add_case(Crud, f'{label}_duplicate_{method.lower()}', check_duplicate, path, method)
    for method in ('GET', 'PUT', 'DELETE'):
        add_case(Crud, f'{label}_missing_{method.lower()}', missing_id, path, method)
    for level in ('viewer', 'anonymous'):
        for method, item_path in [('GET', False), ('POST', False), ('GET', True),
                                  ('PUT', True), ('DELETE', True)]:
            scope = 'item' if item_path else 'list'
            add_case(Crud, f'{label}_{level}_{method.lower()}_{scope}', check_access,
                     path, method, level, item_path)
