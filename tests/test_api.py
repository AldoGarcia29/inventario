import json
import sqlite3
import time

import support
from support import ADMIN, ApiCase, LOGIN, LOGOUT, ME, MISSING, PRODUCTS, USERS, add_case


class Authentication(ApiCase):
    def test_login_email_normalization(self):
        account = {**ADMIN, 'email': ' ADMIN@INVENTARIO.TEST '}
        client = self.client(account)
        self.assertEqual(self.request(client, 'GET', ME, 200).json()['email'], ADMIN['email'])

    def test_separate_sessions_logout_only_current(self):
        second = self.client(ADMIN)
        self.request(self.admin, 'POST', LOGOUT, 200)
        self.request(self.admin, 'GET', ME, 401)
        self.request(second, 'GET', ME, 200)

    def test_login_and_logout_cookie_properties(self):
        client = self.client()
        cookie = self.request(client, 'POST', LOGIN, 200, ADMIN).headers['set-cookie']
        for expected in ['inventory_session=', 'Path=/', 'HttpOnly', 'SameSite=Strict', 'Max-Age=28800']:
            self.assertIn(expected, cookie)
        self.assertNotIn(ADMIN['password'], cookie)
        cookie = self.request(client, 'POST', LOGOUT, 200).headers['set-cookie']
        self.assertIn('Max-Age=0', cookie)

    def test_logout_without_session_is_idempotent(self):
        client = self.client()
        for _ in range(2):
            self.assertEqual(self.request(client, 'POST', LOGOUT, 200).json(), {'ok': True})

    def test_expired_session(self):
        client = self.client()
        response = self.request(client, 'POST', LOGIN, 200, ADMIN)
        token = response.headers['set-cookie'].split(';', 1)[0].split('=', 1)[1]
        with sqlite3.connect(support.ENV.path) as db:
            db.execute('UPDATE sessions SET expires=? WHERE token_hash=?',
                       (int(time.time()) - 1, support.token_digest(token)))
        self.request(client, 'GET', ME, 401)

    def test_password_change_revokes_all_user_sessions(self):
        record = self.make(USERS)
        credentials = self.payload(USERS)
        first = self.client(credentials)
        second = self.client(credentials)
        new_credentials = {**credentials, 'password': 'NuevaClave2026'}
        self.request(self.admin, 'PUT', f'{USERS}/{record["id"]}', 200, new_credentials)
        for client in (first, second):
            self.request(client, 'GET', ME, 401)
        self.request(self.client(), 'POST', LOGIN, 401, credentials)
        self.client(new_credentials)

    def test_deleting_user_revokes_session(self):
        user = self.make(USERS)
        member = self.client(self.payload(USERS))
        self.request(self.admin, 'DELETE', f'{USERS}/{user["id"]}', 200)
        self.request(member, 'GET', ME, 401)

    def test_password_hash_never_returned(self):
        member = self.make(USERS)
        target = f'{USERS}/{member["id"]}'
        for value in (member, self.request(self.admin, 'GET', target, 200).json(),
                      self.request(self.admin, 'GET', ME, 200).json()):
            self.assertEqual(set(value), {'id', 'name', 'email', 'role'})
        with sqlite3.connect(support.ENV.path) as db:
            saved, = db.execute('SELECT password_hash FROM users WHERE id=?', (member['id'],)).fetchone()
        self.assertNotEqual(saved, self.payload(USERS)['password'])
        self.assertRegex(saved, r'^[a-f0-9]{32}:[a-f0-9]{128}$')


def login_rejected(self, field, value, expected):
    client = self.client()
    credentials = dict(ADMIN)
    if value is MISSING:
        del credentials[field]
    else:
        credentials[field] = value
    response = self.request(client, 'POST', LOGIN, expected, credentials)
    self.assertNotIn('set-cookie', response.headers)
    self.assertTrue(response.json().get('error'))
    if expected == 401:
        self.assertEqual(response.json(), {'error': 'Correo o contraseña incorrectos.'})
    self.request(client, 'GET', ME, 401)


invalid_types = {'missing': MISSING, 'null': None, 'bool_true': True, 'bool_false': False,
                 'integer': 5, 'decimal': 5.5, 'list': ['x'], 'object': {'value': 'x'}, 'empty': ''}
login_variants = {
    'email': {
        400: {**invalid_types, 'spaces': '   ', 'tab': '\t', 'linebreak': '\n', 'over_limit': 'x' * 255},
        401: {'unknown': 'noexiste@inventario.test', 'wrong_domain': 'admin@otro.test',
              'accented_local': 'ádmin@inventario.test', 'subdomain': 'admin@sub.inventario.test',
              'missing_at': 'admininventario.test', 'wrong_exact_domain': 'admin@inventario.com',
              'internal_space': 'ad min@inventario.test', 'internal_tab': 'ad\tmin@inventario.test',
              'nondomain': 'admin@inventario', 'max_length': 'x' * 254,
              'unicode_at': 'admin＠inventario.test', 'extra_dot': 'admin@inventario.test.'},
    },
    'password': {
        400: {**invalid_types, 'over_limit': 'x' * 129, 'large_unicode': 'ñ' * 129},
        401: {'wrong': 'Incorrecta123!', 'lowercase': ADMIN['password'].lower(),
              'uppercase': ADMIN['password'].upper(), 'prefix_space': ' ' + ADMIN['password'],
              'suffix_space': ADMIN['password'] + ' ', 'no_symbol': ADMIN['password'][:-1],
              'extra_symbol': ADMIN['password'] + '!', 'wrong_digit': 'Inventario124!',
              'wrong_symbol': 'Inventario123?', 'short': 'x', 'limit': 'x' * 128,
              'only_spaces': '    ', 'tab': ADMIN['password'] + '\t',
              'unicode': 'Inventarió123!', 'newline': ADMIN['password'] + '\n'},
    },
}
for field, variants in login_variants.items():
    for expected, inputs in variants.items():
        for label, value in inputs.items():
            add_case(Authentication, f'{field}_{label}', login_rejected, field, value, expected)


class Protocol(ApiCase):
    def test_health(self):
        response = self.request(self.client(), 'GET', '/api/health', 200)
        self.assertEqual(response.json(), {'status': 'ok'})
        self.assertIn('application/json', response.headers['content-type'])

    def test_cache_and_browser_headers(self):
        response = self.request(self.client(), 'GET', '/', 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(response.headers['x-content-type-options'], 'nosniff')
        self.assertIn("frame-ancestors 'none'", response.headers['content-security-policy'])


def invalid_body(self, path, raw, media, expected):
    result = self.request(self.admin, 'POST', path, expected, raw, headers={'Content-Type': media})
    self.assertTrue(result.json().get('error'))


def invalid_route(self, method, path, expected, payload=MISSING):
    self.assertTrue(self.request(self.admin, method, path, expected, payload).json()['error'])


for label, path in [('login', LOGIN), ('users', USERS), ('products', PRODUCTS)]:
    for suffix, raw, media, expected in [
        ('empty', '', 'application/json', 400), ('truncated', '{', 'application/json', 400),
        ('numeric', '42', 'application/json', 400), ('quoted', '"hola"', 'application/json', 400),
        ('list', '[{"name":"demo"}]', 'application/json', 400), ('null', 'null', 'application/json', 400),
        ('boolean', 'true', 'application/json', 400), ('trailing_comma', '{"name":"QA",}', 'application/json', 400),
        ('surrogate', r'{"name":"\ud800"}', 'application/json', 400),
        ('invalid_utf8', b'{"name":"\xff"}', 'application/json', 400),
        ('plain', '{}', 'text/plain', 415), ('form', 'email=test', 'application/x-www-form-urlencoded', 415),
        ('oversize', json.dumps({'name': 'x' * 16500}), 'application/json', 413),
    ]:
        add_case(Protocol, f'{label}_body_{suffix}', invalid_body, path, raw, media, expected)

for label, path in [('user', USERS), ('product', PRODUCTS)]:
    for suffix, target in [('zero', '0'), ('negative', '-1'), ('text', 'abc'), ('decimal', '1.5'),
                           ('leading_zero', '01'), ('overflow', '9223372036854775808'),
                           ('long', '99999999999999999999')]:
        add_case(Protocol, f'{label}_id_{suffix}', invalid_route, 'GET', f'{path}/{target}', 404)
    for method, suffix in [('PATCH', ''), ('DELETE', ''), ('PUT', ''), ('POST', '/1'), ('PATCH', '/1')]:
        add_case(Protocol, f'{label}_{method.lower()}_route_{"item" if suffix else "list"}',
                 invalid_route, method, path + suffix, 405)
