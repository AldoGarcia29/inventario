from collections import Counter
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from time import perf_counter
import unittest


class InventoryResult(unittest.TextTestResult):
    def __init__(self, *args):
        super().__init__(*args)
        self.rows = []

    def startTest(self, test):
        self.started = perf_counter()
        super().startTest(test)

    def note(self, test, status, detail=''):
        self.rows.append((test.id(), status, perf_counter() - self.started, detail))

    def addSuccess(self, test):
        self.note(test, 'Aprobada')
        super().addSuccess(test)

    def addFailure(self, test, error):
        self.note(test, 'Fallida', self._exc_info_to_string(error, test))
        super().addFailure(test, error)

    def addError(self, test, error):
        self.note(test, 'Error', self._exc_info_to_string(error, test))
        super().addError(test, error)

    def addSkip(self, test, reason):
        self.note(test, 'Omitida', reason)
        super().addSkip(test, reason)


GROUPS = {
    'Authentication': 'Autenticación',
    'Protocol': 'Protocolo HTTP',
    'Crud': 'CRUD, roles y persistencia',
    'UserValidation': 'Validaciones de usuarios',
    'ProductValidation': 'Validaciones de productos',
    'BrowserFlows': 'Interfaz en Chromium',
}
COLORS = {'Aprobada': 'ok', 'Omitida': 'skipped', 'Fallida': 'bad', 'Error': 'bad'}


def write_report(path, rows, elapsed, mode):
    summary = Counter(row[1] for row in rows)
    groups = Counter(case.split('.')[-2] for case, *_ in rows)
    overview = ''.join(f'<li><strong>{escape(GROUPS[key])}</strong> · {count}</li>'
                       for key, count in groups.items())
    entries = []
    for case, status, seconds, detail in rows:
        group, name = case.split('.')[-2:]
        extra = f'<details><summary>Detalle</summary><pre>{escape(detail)}</pre></details>' if detail else ''
        entries.append(
            f'<tr><td>{escape(GROUPS[group])}</td><td><code>{escape(name)}</code>{extra}</td>'
            f'<td class="{COLORS[status]}">{status}</td><td>{seconds:.3f}</td></tr>'
        )
    date = datetime.now(timezone.utc).isoformat(timespec='seconds')
    approved, skipped = summary['Aprobada'], summary['Omitida']
    failed = summary['Fallida'] + summary['Error']
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Inventario · Resultados de pruebas</title><style>
body {{font: 15px system-ui; color:#172c29; background:#f1f6f4; margin:0}}
main {{max-width:1150px; margin:auto; padding:28px 16px}}
h1 {{margin:.25em 0}} .summary,section {{background:white; border:1px solid #d6e2de; border-radius:14px; padding:16px; margin:12px 0}}
.summary {{font-size:1.15rem}} .table {{overflow:auto}} table {{width:100%;border-collapse:collapse;text-align:left}}
td,th {{padding:9px;border-bottom:1px solid #d6e2de; vertical-align:top}} th {{background:#e4f0eb}}
.ok {{color:#176655}} .bad {{color:#972232}} .skipped {{color:#705500}}
pre {{white-space:pre-wrap; overflow-wrap:anywhere; max-width:660px}}
</style></head><body><main>
<h1>Resultados de pruebas de Inventario</h1>
<p>{escape(date)} · {elapsed:.1f} s · {escape(mode)}</p>
<section class="summary">{len(rows)} casos registrados · {approved} aprobados · {failed} fallidos o con error · {skipped} omitidos</section>
<section><h2>Casos por módulo</h2><ul>{overview}</ul></section>
<section><h2>Detalle de ejecución</h2><div class="table">
<table><thead><tr><th>Módulo</th><th>Caso</th><th>Estado</th><th>Segundos</th></tr></thead>
<tbody>{''.join(entries)}</tbody></table></div></section></main></body></html>""", encoding='utf-8')
