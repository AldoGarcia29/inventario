from collections import Counter
from datetime import datetime
from html import escape
from importlib.metadata import version
import platform

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    Image, LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, TableStyle,
)

from reporting import GROUPS


def write_pdf(path, rows, elapsed, mode, screenshots):
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle('Case', fontName='Courier', fontSize=8, leading=11))
    styles.add(ParagraphStyle('Trace', fontName='Courier', fontSize=7, leading=9))
    styles.add(ParagraphStyle('Cell', fontName='Helvetica', fontSize=8, leading=11))
    styles.add(ParagraphStyle('Time', parent=styles['Cell'], alignment=TA_RIGHT))
    page = landscape(A4)
    doc = SimpleDocTemplate(str(path), pagesize=page, leftMargin=32, rightMargin=32,
                            topMargin=30, bottomMargin=34, title='Inventario | Pruebas Playwright')

    def para(value, style='Normal'):
        return Paragraph(escape(str(value)), styles[style])

    def table(data, widths):
        grid = LongTable(data, colWidths=widths, repeatRows=1, hAlign='LEFT')
        grid.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#d9ede6')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f1f6f4')]),
            ('LINEBELOW', (0, 0), (-1, 0), .6, colors.HexColor('#a6bbb2')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        return grid

    totals = Counter(row[1] for row in rows)
    groups = Counter(case.split('.')[-2] for case, *_ in rows)
    story = [
        para('Inventario — Pruebas Playwright / Python', 'Title'),
        para(f'{datetime.now().astimezone():%d/%m/%Y %H:%M %Z}  ·  {mode}  ·  {elapsed:.1f} s'),
        para(f'Python {platform.python_version()}  ·  Playwright {version("playwright")}  ·  {platform.system()}'),
        para('Resumen', 'Heading2'),
        para(f'{len(rows)} casos | {totals["Aprobada"]} aprobados | '
             f'{totals["Fallida"] + totals["Error"]} fallidos o con error | {totals["Omitida"]} omitidos'),
        para(f'Capturas incorporadas de Chromium: {len(screenshots)}. Los casos HTTP se registran en la tabla.'),
        Spacer(1, 9),
        table([['Módulo', 'Casos']] + [[GROUPS[group], str(count)] for group, count in groups.items()], [300, 60]),
        para('Detalle de ejecución', 'Heading2'),
    ]
    details = [['Módulo', 'Caso', 'Estado', 'Segundos', 'Captura']]
    numbered = {case: number for number, case in enumerate(screenshots, 1)}
    for case, status, duration, _ in rows:
        group, name = case.split('.')[-2:]
        details.append([para(GROUPS[group], 'Cell'), para(name, 'Case'), para(status, 'Cell'),
                        para(f'{duration:.3f}', 'Time'), para(numbered.get(case, '—'), 'Cell')])
    story.append(table(details, [146, 405, 76, 62, 65]))

    for case, _, _, detail in rows:
        if not detail:
            continue
        story.append(para(case.split('.')[-1], 'Heading3'))
        for line in detail.splitlines():
            story.append(para(line, 'Trace'))

    labels = {case: status for case, status, *_ in rows}
    for case, image_path in screenshots.items():
        width, height = ImageReader(str(image_path)).getSize()
        scale = min(735 / width, 440 / height)
        shot = Image(str(image_path), width * scale, height * scale)
        shot.hAlign = 'LEFT'
        story.extend([
            PageBreak(),
            para(f'Captura {numbered[case]} · {labels.get(case, "Registrada")}', 'Heading2'),
            para(case.split('.')[-1], 'Case'),
            Spacer(1, 10),
            shot,
        ])

    def footer(canvas, document):
        canvas.setFont('Helvetica', 8)
        canvas.setFillColor(colors.HexColor('#536863'))
        canvas.drawString(32, 19, 'Inventario · Resultados de pruebas automatizadas')
        canvas.drawRightString(page[0] - 32, 19, str(document.page))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
