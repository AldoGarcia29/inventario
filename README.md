# Inventario

Panel web en español con login, gestión de usuarios y catálogo de productos. Backend en Python, interfaz en HTML/CSS/JavaScript y persistencia en SQLite. Todo se sirve desde el mismo origen.

## Arranque local

Se requiere Python 3.10 o posterior. No hay dependencias externas para ejecutar la aplicación. Abre una terminal en la carpeta `inventario`.

```bat
py app.py --demo
```

En macOS o Linux usa `python3 app.py --demo`. Abre [http://127.0.0.1:8000](http://127.0.0.1:8000).

| Acceso de demostración | Valor |
|---|---|
| Correo | `admin@inventario.test` |
| Contraseña | `Inventario123!` |

La primera ejecución crea `data/inventario.sqlite3` e incluye cinco productos de ejemplo. Los datos se conservan al cerrar el servidor. Usa `--port 8001` para elegir otro puerto y `--db ruta.sqlite3` para usar una base independiente.

Para iniciar una base limpia con credenciales propias, define las variables `INVENTARIO_ADMIN_EMAIL` e `INVENTARIO_ADMIN_PASSWORD` y arranca sin `--demo`. La inicialización solo crea la cuenta cuando la base no contiene usuarios. El servidor incluido escucha en localhost y está pensado para desarrollo y pruebas.

## Permisos

| Rol | Productos | Usuarios |
|---|---|---|
| Administración | Crear, consultar, editar y eliminar | Crear, consultar, editar y eliminar otras cuentas. Puede editar su propio perfil y contraseña |
| Consulta | Consultar y buscar | Sin acceso |

## API

| Método | Ruta | Uso |
|---|---|---|
| GET | `/api/health` | Estado de la aplicación y conexión a SQLite |
| POST | `/api/auth/login` | Iniciar sesión con `email` y `password` |
| GET | `/api/auth/me` | Consultar la cuenta autenticada |
| POST | `/api/auth/logout` | Cerrar la sesión actual |
| GET, POST | `/api/users`, `/api/products` | Listar y crear |
| GET, PUT, DELETE | `/api/users/{id}`, `/api/products/{id}` | Consultar, actualizar y eliminar |

Los cuerpos de escritura usan JSON. Los usuarios tienen `name`, `email`, `role` (`admin` o `viewer`) y `password` (opcional en edición). Los productos tienen `name`, `sku`, `category`, `price` en MXN y `stock` entero. La respuesta devuelve `price_cents` como entero. La cookie HttpOnly identifica la sesión y se invalida en el servidor al cerrar sesión. Cambiar una contraseña revoca las sesiones de la cuenta.

## Preparación para Playwright

Arranca el servidor con un archivo SQLite temporal y puerto propios para cada trabajador que necesite datos aislados. Usa `--demo` para una semilla reproducible. Por ejemplo, `python app.py --demo --db pruebas-1.sqlite3 --port 8001`. Los formularios tienen etiquetas accesibles, las acciones por fila incluyen el nombre del registro y los avisos exponen roles de estado o alerta. La ruta `/api/health` permite comprobar cuándo está listo el servidor antes de iniciar el navegador.

## Evaluación automatizada

La suite contiene **600 casos**. Usa Playwright para las solicitudes HTTP y para controlar Chromium. El servidor arranca automáticamente en un puerto libre con una SQLite temporal. No hace falta iniciar `app.py` ni usar la base de trabajo.

| Área | Casos |
|---|---:|
| Autenticación y sesiones | 59 |
| Protocolo HTTP | 65 |
| CRUD, permisos y persistencia | 107 |
| Validaciones de usuarios y productos | 342 |
| Interfaz en Chromium | 27 |
| **Total** | **600** |

Desde la carpeta `inventario`, ejecuta estos comandos en la terminal de VS Code de Windows:

```powershell
py -m pip install -r requirements-test.txt
py -m playwright install chromium
py run_tests.py
```

En macOS o Linux sustituye `py` por `python3`. Puedes usar `--verbose` para ver los nombres en la terminal o `--report ruta.html` para guardar el reporte con otro nombre. El reporte predeterminado se guarda en `resultados/reporte.html`. La ejecución completa termina con código 0 si todos los casos pasan, 1 si hay fallos y 2 si se omiten casos. Para ejecutar solo los 573 casos de API en un entorno sin navegador usa `py run_tests.py --api-only`.

El archivo `Evidencia_Ejecucion.html` incluido en esta entrega contiene los resultados obtenidos en el entorno de evaluación. Los casos de interfaz verifican el flujo de usuario, los controles de formularios, permisos, búsqueda, persistencia al recargar y el diseño adaptable. Las pruebas apuntan al servidor local y usan datos ficticios.
