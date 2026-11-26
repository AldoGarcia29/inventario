import argparse
import sys
from pathlib import Path
from time import perf_counter
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tests'))

from playwright.sync_api import Error as PlaywrightError
from reporting import InventoryResult, write_report
from pdf_report import write_pdf
import support


def select_tests(suite, api_only):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from select_tests(item, api_only)
        elif not api_only or item.__class__.__module__ != 'test_browser':
            yield item


def main():
    parser = argparse.ArgumentParser(description='Ejecuta la suite de Inventario con Playwright.')
    parser.add_argument('--api-only', action='store_true', help='Ejecuta solo la API HTTP sin instalar Chromium.')
    parser.add_argument('--chromium', type=Path, help='Ruta opcional a un ejecutable Chromium.')
    parser.add_argument('--report', type=Path, default=ROOT / 'resultados' / 'reporte.html')
    parser.add_argument('--verbose', action='store_true', help='Muestra cada caso en la terminal.')
    args = parser.parse_args()
    discovered = unittest.defaultTestLoader.discover(str(ROOT / 'tests'))
    suite = unittest.TestSuite(select_tests(discovered, args.api_only))
    print(f'Casos seleccionados: {suite.countTestCases()}', flush=True)
    support.ENV = support.Environment()
    support.ENV.screenshot_dir = args.report.parent / 'capturas'
    support.ENV.screenshots = {}
    started = perf_counter()
    try:
        if not args.api_only:
            options = {'executable_path': str(args.chromium.resolve())} if args.chromium else {}
            try:
                support.ENV.browser = support.ENV.playwright.chromium.launch(**options)
            except PlaywrightError as error:
                print(f'Chromium no inició: {str(error).splitlines()[0]}', file=sys.stderr)
        result = unittest.TextTestRunner(verbosity=2 if args.verbose else 1,
                                         resultclass=InventoryResult).run(suite)
    finally:
        support.ENV.close()
    mode = 'Solo API HTTP' if args.api_only else 'API HTTP e interfaz'
    elapsed = perf_counter() - started
    write_report(args.report, result.rows, elapsed, mode)
    pdf = args.report.with_suffix('.pdf')
    if pdf == args.report:
        pdf = args.report.with_name(args.report.stem + '-impreso.pdf')
    write_pdf(pdf, result.rows, elapsed, mode, support.ENV.screenshots)
    print(f'PDF: {pdf}')
    print(f'Reporte: {args.report}')
    if not result.wasSuccessful():
        return 1
    return 2 if result.skipped else 0


if __name__ == '__main__':
    raise SystemExit(main())
