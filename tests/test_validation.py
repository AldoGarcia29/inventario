import json

from support import ApiCase, MISSING, PRODUCTS, USERS, add_case


class UserValidation(ApiCase):
    pass


class ProductValidation(ApiCase):
    pass


def invalid_field(self, path, key, value, method):
    payload = self.payload(path)
    target = path
    if method == 'PUT':
        target += '/' + str(self.seed_id(path))
        before = self.request(self.admin, 'GET', target, 200).json()
    else:
        before = self.request(self.admin, 'GET', target, 200).json()
    if value is MISSING:
        del payload[key]
    else:
        payload[key] = value
    response = self.request(self.admin, method, target, 400, json.dumps(payload), headers={'Content-Type': 'application/json'}).json()
    self.assertTrue(response.get('error'))
    self.assertEqual(self.request(self.admin, 'GET', target, 200).json(), before)


def wrong_types():
    return {
        'missing': MISSING, 'null': None, 'boolean_true': True, 'boolean_false': False,
        'integer': 123, 'decimal': 12.5, 'empty_list': [], 'list': ['x'],
        'empty_object': {}, 'object': {'value': 'x'},
    }


def invalid_text(length):
    return {
        **wrong_types(), 'empty': '', 'space': ' ', 'tabs': '\t', 'line_break': '\r\n',
        'unicode_spaces': '\u00a0\u2003', 'over_limit': 'x' * (length + 1),
        'well_over_limit': 'é' * (length + 20),
    }


user_fields = {
    'name': invalid_text(100),
    'email': {**invalid_text(254), 'missing_at': 'dominio.test',
              'missing_local': '@dominio.test', 'missing_host': 'persona@',
              'missing_tld': 'persona@dominio', 'internal_space': 'per sona@dominio.test',
              'internal_tab': 'persona@do\tminio.test', 'multiple_at': 'a@b@dominio.test',
              'invalid_start': 'a@.test', 'invalid_end': 'a@dominio.'},
    'role': {**wrong_types(), 'empty': '', 'unknown': 'operator', 'upper_admin': 'ADMIN',
             'capitalized': 'Viewer', 'trailing_space': 'admin ', 'spanish': 'Consulta'},
    'password': {**wrong_types(), 'one_character': 'a', 'seven_characters': 'a' * 7,
                 'six_characters': 'abc123', 'short_unicode': 'ó' * 7,
                 'over_limit': 'a' * 129, 'well_over_limit': 'a' * 256},
}
product_fields = {
    'name': invalid_text(120),
    'sku': invalid_text(40),
    'category': invalid_text(80),
    'price': {
        'missing': MISSING, 'null': None, 'boolean_true': True, 'boolean_false': False,
        'list': [1], 'object': {'value': 1}, 'empty': '', 'spaces': ' ', 'letters': 'abc',
        'currency_symbol': '$12.30', 'decimal_comma': '12,30', 'thousands_separator': '1,000.25',
        'multiple_decimal_points': '1.2.3', 'negative_cent': '-0.01', 'negative_integer': -2,
        'negative_decimal': -1.2, 'above_limit_integer': 1000001, 'above_limit_cent': '1000000.01',
        'three_decimals': '1.001', 'four_decimals': 12.3456, 'fraction_of_cent': '0.0001',
        'infinity': 'Infinity', 'negative_infinity': '-Infinity', 'nan': 'NaN',
        'signaling_nan': 'sNaN', 'large_exponent': '1e999',
    },
    'stock': {
        'missing': MISSING, 'null': None, 'boolean_true': True, 'boolean_false': False,
        'list': [1], 'object': {'value': 1}, 'empty': '', 'space': ' ', 'letters': 'abc',
        'numeric_string': '10', 'zero_string': '0', 'negative_integer': -1,
        'negative_large': -1000, 'negative_decimal': -0.1, 'positive_decimal': 1.5,
        'integral_decimal_type': 1.0, 'zero_decimal_type': 0.0,
        'above_limit': 1000001, 'well_above_limit': 999999999999,
    },
}
for cls, path, fields in [(UserValidation, USERS, user_fields), (ProductValidation, PRODUCTS, product_fields)]:
    for method in ('POST', 'PUT'):
        for field, variants in fields.items():
            for name, value in variants.items():
                if path == USERS and field == 'password' and method == 'PUT' and value is MISSING:
                    continue
                add_case(cls, f'{method.lower()}_{field}_{name}', invalid_field, path, field, value, method)

add_case(UserValidation, 'post_password_empty', invalid_field, USERS, 'password', '', 'POST')

# unittest discovers each module-level TestCase reference.
del cls
