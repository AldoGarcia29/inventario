import os
from pathlib import Path

from app import create_app

database = Path('/data/inventario.sqlite3')
secure = os.getenv('INVENTARIO_SECURE_COOKIE', '1') == '1'
endpoint = os.getenv('INVENTARIO_OTLP_ENDPOINT', '').strip()
auth = os.getenv('INVENTARIO_OTLP_AUTHORIZATION', '').strip()

if endpoint and auth:
    from telemetry import instrument
    application = instrument(create_app, database, secure, endpoint, auth)
elif endpoint or auth:
    raise RuntimeError('Configura INVENTARIO_OTLP_ENDPOINT e INVENTARIO_OTLP_AUTHORIZATION juntos.')
else:
    application = create_app(database, secure=secure)
