import os
from pathlib import Path

from app import create_app

application = create_app(
    Path('/data/inventario.sqlite3'),
    secure=os.getenv('INVENTARIO_SECURE_COOKIE', '1') == '1',
)
