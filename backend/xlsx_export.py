"""A minimal standard .xlsx writer (stdlib zipfile only) for coloured P&L reports.

Cells are (value, kind): 'header' bold text, 'text', 'num' a plain number, 'signed' a number in
green when positive and red when negative. Numbers stay numbers so Excel can sum them.
"""
import io
import zipfile
from decimal import Decimal, InvalidOperation
from xml.sax.saxutils import escape

GREEN, RED = 'FF1A9E5A', 'FFD23F3F'
STYLE = {'default': 0, 'header': 1, 'green': 2, 'red': 3}
_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


def _column(index):
    letters = ''
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _number(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _cell(ref, value, kind):
    if value in (None, ''):
        return ''
    if kind in ('num', 'signed'):
        number = _number(value)
        if number is not None:
            style = STYLE['green'] if kind == 'signed' and number > 0 else STYLE['red'] if kind == 'signed' and number < 0 else 0
            attr = f' s="{style}"' if style else ''
            return f'<c r="{ref}"{attr}><v>{number}</v></c>'
    style = f' s="{STYLE["header"]}"' if kind == 'header' else ''
    return f'<c r="{ref}" t="inlineStr"{style}><is><t xml:space="preserve">{escape(str(value))}</t></is></c>'


def _sheet(rows, widths):
    cols = ''.join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths))
    body = ''.join(f'<row r="{r + 1}">' + ''.join(_cell(f'{_column(c)}{r + 1}', v, k) for c, (v, k) in enumerate(row)) + '</row>'
                   for r, row in enumerate(rows))
    return (f'{_XML}<worksheet xmlns="{_MAIN}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
            f'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
            f'{"<cols>" + cols + "</cols>" if cols else ""}<sheetData>{body}</sheetData></worksheet>')


def workbook(sheets):
    """sheets: [(name, rows, column_widths)] -> .xlsx bytes."""
    styles = (f'{_XML}<styleSheet xmlns="{_MAIN}"><fonts count="4"><font><sz val="11"/><name val="Calibri"/></font>'
              f'<font><b/><sz val="11"/><name val="Calibri"/></font><font><sz val="11"/><color rgb="{GREEN}"/><name val="Calibri"/></font>'
              f'<font><sz val="11"/><color rgb="{RED}"/><name val="Calibri"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
              '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
              '<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs></styleSheet>')
    sheet_tags = ''.join(f'<sheet name="{escape(name)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, (name, _, _) in enumerate(sheets))
    book = f'{_XML}<workbook xmlns="{_MAIN}" xmlns:r="{_REL}"><sheets>{sheet_tags}</sheets></workbook>'
    rels = (f'{_XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + ''.join(f'<Relationship Id="rId{i + 1}" Type="{_REL}/worksheet" Target="worksheets/sheet{i + 1}.xml"/>' for i in range(len(sheets)))
            + f'<Relationship Id="rId{len(sheets) + 1}" Type="{_REL}/styles" Target="styles.xml"/></Relationships>')
    types = (f'{_XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
             '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
             + ''.join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
                       'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(len(sheets)))
             + '</Types>')
    root = (f'{_XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', types)
        z.writestr('_rels/.rels', root)
        z.writestr('xl/workbook.xml', book)
        z.writestr('xl/_rels/workbook.xml.rels', rels)
        z.writestr('xl/styles.xml', styles)
        for i, (_, rows, widths) in enumerate(sheets):
            z.writestr(f'xl/worksheets/sheet{i + 1}.xml', _sheet(rows, widths))
    return out.getvalue()
