import unittest

from playwright.sync_api import Error as PlaywrightError, expect

import support
from support import ADMIN, LOGIN, PRODUCTS, USERS, add_case


class BrowserFlows(unittest.TestCase):
    def setUp(self):
        if support.ENV.browser is None:
            self.skipTest('Chromium no disponible. Ejecuta: python -m playwright install chromium')
        self.context = support.ENV.browser.new_context(base_url=support.ENV.url)
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.errors = []
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.addCleanup(self.capture_page)
        self.addCleanup(self.check_page_errors)

    def capture_page(self):
        folder = support.ENV.screenshot_dir
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f'{self._testMethodName}.png'
        try:
            self.page.screenshot(
                path=target, animations='disabled', timeout=5000,
                mask=[self.page.locator('input[name="password"]')],
            )
            support.ENV.screenshots[self.id()] = target
        except PlaywrightError as error:
            print(f'Captura no disponible para {self._testMethodName}: {str(error).splitlines()[0]}')

    def check_page_errors(self):
        self.assertEqual(self.errors, [])

    def login(self, email=ADMIN['email'], password=ADMIN['password']):
        self.page.goto('/')
        self.page.get_by_label('Correo electrónico').fill(email)
        self.page.get_by_label('Contraseña').fill(password)
        self.page.get_by_role('button', name='Entrar al panel').click()

    def heading(self, value):
        return self.page.get_by_role('heading', name=value, exact=True)

    def open_products(self):
        self.login()
        expect(self.heading('Productos')).to_be_visible()

    def editor(self):
        return self.page.get_by_role('dialog')

    def fill(self, fields):
        for label, value in fields.items():
            self.editor().get_by_label(label, exact=True).fill(value)

    def submit(self):
        self.editor().get_by_role('button', name='Guardar', exact=True).click()

    def create_product(self, name, sku, stock='5'):
        self.page.get_by_role('button', name='Nuevo producto').click()
        self.fill({'Nombre': name, 'SKU': sku, 'Categoría': 'Pruebas GUI',
                   'Precio (MXN)': '12.35', 'Stock': stock})
        self.submit()
        expect(self.page.get_by_role('row').filter(has_text=name)).to_be_visible()

    def create_user_api(self, label, role='viewer'):
        result = self.page.request.post(LOGIN, data=ADMIN)
        self.assertEqual(result.status, 200)
        credentials = {'email': f'{label}@qa.test', 'password': 'ClaveDeInterfaz123!'}
        result = self.page.request.post(USERS, data={**credentials, 'name': label, 'role': role})
        self.assertEqual(result.status, 201)
        self.context.clear_cookies()
        return credentials
    

    def test_login_form_accessible(self):
        self.fail("RF-02: fallo intencional para verificar el bloqueo del despliegue")
        self.page.goto('/')
        expect(self.heading('Iniciar sesión')).to_be_visible()
        expect(self.page.get_by_label('Correo electrónico')).to_be_focused()
        expect(self.page.get_by_label('Contraseña')).to_have_attribute('type', 'password')

    def test_password_visibility_toggle(self):
        self.page.goto('/')
        field = self.page.get_by_label('Contraseña')
        field.fill('TextoDePrueba')
        self.page.get_by_role('button', name='Mostrar').click()
        expect(field).to_have_attribute('type', 'text')
        self.page.get_by_role('button', name='Ocultar').click()
        expect(field).to_have_attribute('type', 'password')
        expect(field).to_have_value('TextoDePrueba')

    def test_login_then_refresh_preserves_session(self):
        self.open_products()
        self.page.reload()
        expect(self.heading('Productos')).to_be_visible()
        expect(self.page.get_by_role('button', name='Cerrar sesión')).to_be_visible()

    def test_logout_then_refresh_preserves_logged_out_state(self):
        self.open_products()
        self.page.get_by_role('button', name='Cerrar sesión').click()
        expect(self.heading('Iniciar sesión')).to_be_visible()
        self.page.reload()
        expect(self.heading('Iniciar sesión')).to_be_visible()
        self.assertEqual(self.page.request.get(PRODUCTS).status, 401)

    def test_login_missing_required_values(self):
        self.page.goto('/')
        self.page.get_by_role('button', name='Entrar al panel').click()
        expect(self.heading('Iniciar sesión')).to_be_visible()
        self.assertFalse(self.page.locator('#login-form').evaluate('(form) => form.checkValidity()'))

    def test_login_malformed_email_native_validation(self):
        self.login('sin-arroba', 'alguna-clave')
        self.assertTrue(self.page.get_by_label('Correo electrónico').evaluate('(field) => field.validity.typeMismatch'))
        expect(self.heading('Iniciar sesión')).to_be_visible()

    def test_admin_module_navigation(self):
        self.open_products()
        self.page.get_by_role('button', name='Usuarios', exact=True).click()
        expect(self.heading('Usuarios')).to_be_visible()
        expect(self.page.get_by_role('button', name='Usuarios', exact=True)).to_have_attribute('aria-current', 'page')
        self.page.get_by_role('button', name='Productos', exact=True).click()
        expect(self.heading('Productos')).to_be_visible()

    def test_viewer_can_browse_but_cannot_edit(self):
        self.login(**self.create_user_api('gui-viewer'))
        expect(self.heading('Productos')).to_be_visible()
        expect(self.page.get_by_role('button', name='Usuarios', exact=True)).to_be_hidden()
        expect(self.page.get_by_role('button', name='Nuevo producto')).to_be_hidden()
        expect(self.page.get_by_role('button', name='Editar Teclado mecánico')).to_be_hidden()
        expect(self.page.get_by_text('Teclado mecánico', exact=True)).to_be_visible()

    def test_products_complete_crud(self):
        self.open_products()
        self.create_product('Producto GUI', 'GUI-CICLO')
        self.page.get_by_role('button', name='Editar Producto GUI', exact=True).click()
        self.fill({'Nombre': 'Producto GUI actualizado', 'Stock': '19'})
        self.submit()
        expect(self.page.get_by_role('row').filter(has_text='Producto GUI actualizado')).to_contain_text('19')
        self.page.reload()
        expect(self.page.get_by_text('Producto GUI actualizado', exact=True)).to_be_visible()
        self.page.get_by_role('button', name='Eliminar Producto GUI actualizado', exact=True).click()
        self.editor().get_by_role('button', name='Eliminar', exact=True).click()
        expect(self.page.get_by_text('Producto GUI actualizado', exact=True)).to_be_hidden()
        self.assertFalse(any(item['sku'] == 'GUI-CICLO' for item in self.page.request.get(PRODUCTS).json()))

    def test_products_duplicate_sku_error(self):
        self.open_products()
        self.create_product('Base duplicado GUI', 'GUI-DUPE')
        self.page.get_by_role('button', name='Nuevo producto').click()
        self.fill({'Nombre': 'Duplicado GUI', 'SKU': 'gui-dupe', 'Categoría': 'QA',
                   'Precio (MXN)': '1.00', 'Stock': '1'})
        self.submit()
        expect(self.editor().get_by_role('alert')).to_have_text('Ese SKU ya está registrado.')

    def test_product_stock_zero_label(self):
        self.open_products()
        self.create_product('Sin stock GUI', 'GUI-ZERO', '0')
        expect(self.page.get_by_role('row').filter(has_text='Sin stock GUI')).to_contain_text('Agotado')

    def test_cancel_delete_preserves_product(self):
        self.open_products()
        self.page.get_by_role('button', name='Eliminar Teclado mecánico', exact=True).click()
        self.editor().get_by_role('button', name='Cancelar').click()
        expect(self.editor()).to_be_hidden()
        expect(self.page.get_by_text('Teclado mecánico', exact=True)).to_be_visible()

    def test_editor_escape_preserves_list(self):
        self.open_products()
        self.page.get_by_role('button', name='Nuevo producto').click()
        self.page.keyboard.press('Escape')
        expect(self.editor()).to_be_hidden()
        expect(self.heading('Productos')).to_be_visible()

    def test_users_complete_crud(self):
        self.open_products()
        self.page.get_by_role('button', name='Usuarios', exact=True).click()
        self.page.get_by_role('button', name='Nuevo usuario').click()
        self.fill({'Nombre': 'Usuario GUI', 'Correo electrónico': 'usuario-gui@qa.test',
                   'Contraseña': 'ClaveGui123!'})
        self.submit()
        expect(self.page.get_by_role('row').filter(has_text='Usuario GUI')).to_contain_text('Consulta')
        self.page.get_by_role('button', name='Editar Usuario GUI', exact=True).click()
        self.fill({'Nombre': 'Usuario GUI editado'})
        self.editor().get_by_label('Rol').select_option('admin')
        self.submit()
        expect(self.page.get_by_role('row').filter(has_text='Usuario GUI editado')).to_contain_text('Administración')
        self.page.get_by_role('button', name='Eliminar Usuario GUI editado', exact=True).click()
        self.editor().get_by_role('button', name='Eliminar', exact=True).click()
        expect(self.page.get_by_text('Usuario GUI editado', exact=True)).to_be_hidden()
        self.assertFalse(any(item['email'] == 'usuario-gui@qa.test' for item in self.page.request.get(USERS).json()))

    def test_self_role_and_self_delete_are_unavailable(self):
        self.open_products()
        self.page.get_by_role('button', name='Usuarios', exact=True).click()
        row = self.page.get_by_role('row').filter(has_text=ADMIN['email'])
        expect(row.get_by_role('button', name='Eliminar', exact=False)).to_have_count(0)
        row.get_by_role('button', name='Editar', exact=False).click()
        expect(self.editor().get_by_label('Rol')).to_be_disabled()

    def test_duplicate_user_shows_conflict(self):
        self.open_products()
        self.page.get_by_role('button', name='Usuarios', exact=True).click()
        self.page.get_by_role('button', name='Nuevo usuario').click()
        self.fill({'Nombre': 'Conflicto GUI', 'Correo electrónico': ADMIN['email'],
                   'Contraseña': 'ClaveGui123!'})
        self.submit()
        expect(self.editor().get_by_role('alert')).to_have_text('Ese correo ya está registrado.')

    def test_password_update_requires_sign_in_again(self):
        account = self.create_user_api('gui-password', 'admin')
        self.login(**account)
        self.page.get_by_role('button', name='Usuarios', exact=True).click()
        self.page.get_by_role('button', name='Editar gui-password', exact=True).click()
        self.fill({'Contraseña': 'OtraClaveGUI123!'})
        self.submit()
        expect(self.heading('Iniciar sesión')).to_be_visible()
        expect(self.page.get_by_role('alert')).to_contain_text('Contraseña actualizada')
        self.login(account['email'], 'OtraClaveGUI123!')
        expect(self.heading('Productos')).to_be_visible()


def browser_login_failure(self, email, password):
    self.login(email, password)
    expect(self.page.get_by_role('alert')).to_have_text('Correo o contraseña incorrectos.')
    expect(self.heading('Iniciar sesión')).to_be_visible()


def product_search(self, query, expected):
    self.open_products()
    self.page.get_by_role('searchbox').fill(query)
    expect(self.page.get_by_text(expected, exact=True)).to_be_visible()
    if expected == 'No hay coincidencias.':
        expect(self.page.locator('#records tr')).to_have_count(0)


def layout(self, width, height):
    self.page.set_viewport_size({'width': width, 'height': height})
    self.open_products()
    expect(self.page.get_by_role('button', name='Nuevo producto')).to_be_visible()
    self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth === innerWidth'))
    self.page.get_by_role('button', name='Nuevo producto').click()
    expect(self.editor()).to_be_visible()


for label, email, password in [
    ('wrong_password', ADMIN['email'], 'Incorrecta123!'),
    ('unknown_user', 'desconocido@inventario.test', ADMIN['password']),
    ('wrong_case_password', ADMIN['email'], ADMIN['password'].upper()),
]:
    add_case(BrowserFlows, 'login_' + label, browser_login_failure, email, password)

for label, query, expected in [
    ('sku', 'tec-101', 'Teclado mecánico'),
    ('name', '  MONITOR  ', 'Monitor 27 pulgadas'),
    ('category', 'conectividad', 'Hub USB-C'),
    ('empty_results', 'sin-coincidencias-2026', 'No hay coincidencias.'),
]:
    add_case(BrowserFlows, 'search_' + label, product_search, query, expected)

for label, width, height in [('mobile', 390, 844), ('tablet', 768, 1024), ('desktop', 1440, 900)]:
    add_case(BrowserFlows, 'layout_' + label, layout, width, height)
