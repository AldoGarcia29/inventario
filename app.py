import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from decimal import Decimal, InvalidOperation
from http.cookies import SimpleCookie
from pathlib import Path
from wsgiref.simple_server import make_server

ROOT = Path(__file__).resolve().parent
MAX_BODY = 16384
SESSION_SECONDS = 8 * 60 * 60
USER_FIELDS = 'id, name, email, role'
PRODUCT_FIELDS = 'id, name, sku, category, price_cents, stock'
STATUS = {200: 'OK', 201: 'Created', 400: 'Bad Request', 401: 'Unauthorized',
          403: 'Forbidden', 404: 'Not Found', 405: 'Method Not Allowed',
          409: 'Conflict', 413: 'Content Too Large', 415: 'Unsupported Media Type'}


class ApiError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message


def connect(path, factory=sqlite3.Connection):
    db = sqlite3.connect(path, factory=factory)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    value = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return f'{salt}:{value.hex()}'


def initialize(path, demo=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('admin', 'viewer'))
            );
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, sku TEXT NOT NULL UNIQUE,
                category TEXT NOT NULL, price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
                stock INTEGER NOT NULL CHECK (stock >= 0)
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires INTEGER NOT NULL
            );
        """)
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM users LIMIT 1').fetchone():
            return
        if demo:
            email, password = 'admin@inventario.test', 'Inventario123!'
        else:
            email = os.getenv('INVENTARIO_ADMIN_EMAIL', '').strip().lower()
            password = os.getenv('INVENTARIO_ADMIN_PASSWORD', '')
            if not valid_email(email) or not 8 <= len(password) <= 128:
                raise SystemExit('Configura INVENTARIO_ADMIN_EMAIL y INVENTARIO_ADMIN_PASSWORD o inicia con --demo.')
        db.execute('INSERT INTO users(name,email,password_hash,role) VALUES (?,?,?,?)',
                   ('Administración', email, password_hash(password), 'admin'))
        if demo:
            db.executemany('INSERT OR IGNORE INTO products(name,sku,category,price_cents,stock) VALUES (?,?,?,?,?)', [
                ('Teclado mecánico', 'TEC-101', 'Accesorios', 129900, 24),
                ('Mouse inalámbrico', 'MOU-204', 'Accesorios', 54900, 8),
                ('Monitor 27 pulgadas', 'MON-027', 'Pantallas', 429900, 15),
                ('Hub USB-C', 'HUB-007', 'Conectividad', 89900, 0),
                ('Base para laptop', 'BAS-105', 'Oficina', 74900, 32),
            ])


def valid_email(value):
    return len(value) <= 254 and re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', value)


def field(data, key, label, limit):
    value = data.get(key)
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise ApiError(400, f'{label} debe tener entre 1 y {limit} caracteres.')
    return value.strip()


def read_json(env):
    if env.get('CONTENT_TYPE', '').partition(';')[0].strip() != 'application/json':
        raise ApiError(415, 'Envía un objeto JSON.')
    try:
        length = int(env.get('CONTENT_LENGTH') or 0)
        if length > MAX_BODY:
            raise ApiError(413, 'Solicitud demasiado grande.')
        data = json.loads(env['wsgi.input'].read(max(0, length)), parse_float=Decimal)
        # Reject unpaired surrogates before values reach SQLite or password hashing.
        json.dumps(data, ensure_ascii=False, default=str).encode('utf-8')
        if isinstance(data, dict):
            return data
    except (ValueError, RecursionError):
        pass
    raise ApiError(400, 'El cuerpo debe ser un objeto JSON válido.')


def user_values(data, creating):
    name = field(data, 'name', 'El nombre', 100)
    email = field(data, 'email', 'El correo', 254).lower()
    if not valid_email(email):
        raise ApiError(400, 'Ingresa un correo válido.')
    role = data.get('role')
    if role not in ('admin', 'viewer'):
        raise ApiError(400, 'Selecciona un rol válido.')
    password = data.get('password', '')
    if not isinstance(password, str) or ((creating or password) and not 8 <= len(password) <= 128):
        raise ApiError(400, 'La contraseña debe tener entre 8 y 128 caracteres.')
    return name, email, role, password


def product_values(data):
    name = field(data, 'name', 'El nombre', 120)
    sku = field(data, 'sku', 'El SKU', 40).upper()
    category = field(data, 'category', 'La categoría', 80)
    stock = data.get('stock')
    if type(stock) is not int or not 0 <= stock <= 1000000:
        raise ApiError(400, 'El stock debe ser un entero entre 0 y 1,000,000.')
    try:
        raw_price = data.get('price')
        if not isinstance(raw_price, (str, int, Decimal)) or isinstance(raw_price, bool):
            raise InvalidOperation
        price = Decimal(raw_price)
        if not price.is_finite() or not 0 <= price <= 1000000 or price != price.quantize(Decimal('.01')):
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        raise ApiError(400, 'El precio debe estar entre 0 y 1,000,000 con máximo dos decimales.')
    return name, sku, category, int(price * 100), stock


def session_cookie(token='', lifetime=0, secure=False):
    flag = '; Secure' if secure else ''
    return ('Set-Cookie', f'inventory_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={lifetime}{flag}')


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def record(db, table, columns, key):
    row = db.execute(f'SELECT {columns} FROM {table} WHERE id = ?', (key,)).fetchone()
    if row is None:
        raise ApiError(404, 'Registro no encontrado.')
    return dict(row)


def crud(db, table, key, method, user, env):
    users = table == 'users'
    columns = USER_FIELDS if users else PRODUCT_FIELDS
    if (users or method != 'GET') and user['role'] != 'admin':
        raise ApiError(403, 'Esta acción requiere acceso de administración.')
    if method == 'GET':
        if key is not None:
            return 200, record(db, table, columns, key), []
        rows = db.execute(f'SELECT {columns} FROM {table} ORDER BY id').fetchall()
        return 200, [dict(row) for row in rows], []
    if (method == 'POST' and key is not None) or (method in ('PUT', 'DELETE') and key is None):
        raise ApiError(405, 'Método no disponible para esta ruta.')
    if method == 'DELETE':
        record(db, table, columns, key)
        if users and key == user['id']:
            raise ApiError(409, 'No puedes eliminar tu propia cuenta.')
        db.execute(f'DELETE FROM {table} WHERE id = ?', (key,))
        return 200, {'ok': True}, []
    if method not in ('POST', 'PUT'):
        raise ApiError(405, 'Método no disponible.')
    data = read_json(env)
    creating = method == 'POST'
    if not creating:
        record(db, table, columns, key)
    try:
        if users:
            name, email, role, password = user_values(data, creating)
            if key == user['id'] and role != 'admin':
                raise ApiError(409, 'No puedes cambiar tu propio rol de administrador.')
            if creating:
                cursor = db.execute('INSERT INTO users(name,email,role,password_hash) VALUES (?,?,?,?)',
                                    (name, email, role, password_hash(password)))
            else:
                db.execute('UPDATE users SET name=?,email=?,role=? WHERE id=?', (name, email, role, key))
                if password:
                    db.execute('UPDATE users SET password_hash=? WHERE id=?', (password_hash(password), key))
                    db.execute('DELETE FROM sessions WHERE user_id=?', (key,))
        else:
            values = product_values(data)
            if creating:
                cursor = db.execute('INSERT INTO products(name,sku,category,price_cents,stock) VALUES (?,?,?,?,?)', values)
            else:
                db.execute('UPDATE products SET name=?,sku=?,category=?,price_cents=?,stock=? WHERE id=?',
                           (*values, key))
    except sqlite3.IntegrityError as exc:
        if exc.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise ApiError(409, 'Ese correo ya está registrado.' if users else 'Ese SKU ya está registrado.')
        raise
    return (201 if creating else 200), record(db, table, columns, cursor.lastrowid if creating else key), []


def api(db, env, secure):
    path, method = env['PATH_INFO'], env['REQUEST_METHOD']
    if path == '/api/health' and method == 'GET':
        db.execute('SELECT 1')
        return 200, {'status': 'ok'}, []
    if method in ('POST', 'PUT', 'DELETE'):
        db.execute('BEGIN IMMEDIATE')
    if path == '/api/auth/login' and method == 'POST':
        data = read_json(env)
        email = field(data, 'email', 'El correo', 254).lower()
        password = data.get('password')
        if not isinstance(password, str) or not 1 <= len(password) <= 128:
            raise ApiError(400, 'Ingresa una contraseña válida.')
        row = db.execute('SELECT * FROM users WHERE email=?', (email,)).fetchone()
        expected = row['password_hash'] if row else f'{"00" * 16}:{"00" * 64}'
        matches = hmac.compare_digest(password_hash(password, expected.split(':')[0]), expected)
        if not row or not matches:
            raise ApiError(401, 'Correo o contraseña incorrectos.')
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        db.execute('DELETE FROM sessions WHERE expires <= ?', (now,))
        db.execute('INSERT INTO sessions VALUES (?,?,?)', (token_hash(token), row['id'], now + SESSION_SECONDS))
        return 200, record(db, 'users', USER_FIELDS, row['id']), [session_cookie(token, SESSION_SECONDS, secure)]
    cookie = SimpleCookie(env.get('HTTP_COOKIE', ''))
    session = cookie.get('inventory_session')
    key_hash = token_hash(session.value) if session else ''
    user = db.execute("""
        SELECT u.id,u.name,u.email,u.role FROM users u JOIN sessions s ON s.user_id=u.id
        WHERE s.token_hash=? AND s.expires>?
    """, (key_hash, int(time.time()))).fetchone()
    if path == '/api/auth/logout' and method == 'POST':
        db.execute('DELETE FROM sessions WHERE token_hash=?', (key_hash,))
        return 200, {'ok': True}, [session_cookie(secure=secure)]
    if user is None:
        raise ApiError(401, 'Inicia sesión para continuar.')
    if path == '/api/auth/me' and method == 'GET':
        return 200, dict(user), []
    match = re.fullmatch(r'/api/(users|products)(?:/([1-9][0-9]{0,18}))?', path)
    if match:
        key = int(match[2]) if match[2] else None
        if key is not None and key > 2**63 - 1:
            raise ApiError(404, 'Registro no encontrado.')
        return crud(db, match[1], key, method, user, env)
    raise ApiError(404, 'Ruta no encontrada.')


def create_app(path, demo=False, secure=False, *, db_factory=sqlite3.Connection):
    initialize(path, demo)
    assets = {'/': ('index.html', 'text/html'), '/style.css': ('style.css', 'text/css'),
              '/app.js': ('app.js', 'text/javascript')}

    def application(env, start_response):
        route = env['PATH_INFO']
        headers = [('X-Content-Type-Options', 'nosniff'), ('Cache-Control', 'no-store'),
                   ('Content-Security-Policy', "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")]
        if route in assets and env['REQUEST_METHOD'] == 'GET':
            filename, media = assets[route]
            payload = (ROOT / 'static' / filename).read_bytes()
            status = 200
        else:
            media = 'application/json'
            try:
                if not route.startswith('/api/'):
                    raise ApiError(404, 'Ruta no encontrada.')
                if env.get('HTTP_SEC_FETCH_SITE') == 'cross-site' and env['REQUEST_METHOD'] != 'GET':
                    raise ApiError(403, 'Origen no permitido.')
                with closing(connect(path, db_factory)) as db, db:
                    status, data, extra = api(db, env, secure)
                headers += extra
            except ApiError as exc:
                status, data = exc.status, {'error': exc.message}
            payload = json.dumps(data, ensure_ascii=False).encode()
        start_response(f'{status} {STATUS[status]}', headers + [
            ('Content-Type', f'{media}; charset=utf-8'), ('Content-Length', str(len(payload)))])
        return [payload]

    return application


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Panel de inventario')
    parser.add_argument('--demo', action='store_true', help='Inicializa datos de demostración')
    parser.add_argument('--db', type=Path, default=ROOT / 'data' / 'inventario.sqlite3')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--secure-cookie', action='store_true', help='Requiere HTTPS para la sesión')
    args = parser.parse_args()
    app = create_app(args.db, args.demo, args.secure_cookie)
    with make_server('127.0.0.1', args.port, app) as server:
        print(f'Inventario disponible en http://127.0.0.1:{args.port}', flush=True)
        server.serve_forever()
