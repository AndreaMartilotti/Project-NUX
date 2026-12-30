"""Converte i file scritti dal modello nei formati da salvare."""
import csv
import io
import os
import re
from html import escape
from itertools import count
from pathlib import Path

from nux.core.creation import split_style

FONT, SIZE, COLOR = "Calibri", 11, "#1A1A1A"  # l'aspetto se l'utente non lo dice
_NUMBER = re.compile(r"-?(?:0|[1-9]\d{0,14})(?:\.\d+)?")
# formule che possono leggere altri file, aprire programmi o usare Internet
_UNSAFE = re.compile(r"WEBSERVICE|HYPERLINK|IMAGE|CALL|EXEC|REGISTER|RTD|DDE|[|!\[]",
                     re.I)


def convert(file, format):
    if format not in file.formats:
        raise ValueError(f"formato non disponibile: {format}")
    style, text = split_style(file)
    if format == "docx":
        return _docx(text, style)
    if format == "pdf":
        return _pdf(text, style, file.name)
    if format == "xlsx":
        return _xlsx(text)
    if format == "csv":
        return _csv(text)
    return text.encode()


# Tabelle

def _rows(text):
    return [row for row in csv.reader(io.StringIO(text), skipinitialspace=True)
            if any(cell.strip() for cell in row)]


def _formula(cell):
    return cell.startswith("=") and not _UNSAFE.search(cell)


def _xlsx(text):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    book = Workbook()
    sheet, rows = book.active, _rows(text)
    for y, row in enumerate(rows, 1):
        for x, value in enumerate(row, 1):
            value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value.strip())
            cell = sheet.cell(y, x)
            if _NUMBER.fullmatch(value):
                cell.value = float(value) if "." in value else int(value)
            else:
                cell.value = value
                if value.startswith("=") and not _formula(value):
                    cell.data_type = "s"  # resta testo
            if y == 1:
                cell.font = Font(bold=True)
    for x in range(1, max(map(len, rows), default=0) + 1):
        width = max(len(row[x - 1]) for row in rows if len(row) >= x)
        sheet.column_dimensions[get_column_letter(x)].width = min(width + 3, 60)
    sheet.freeze_panes = "A2"
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()


def _csv(text):
    """Come lo apre Excel in italiano: punto e virgola, e virgola nei decimali."""
    output = io.StringIO()
    writer = csv.writer(output, delimiter=";")
    for row in _rows(text):
        cells = [cell.strip() for cell in row]
        writer.writerow(
            cell.replace(".", ",") if _NUMBER.fullmatch(cell)
            else f"'{cell}" if cell.startswith("=") and not _formula(cell)
            else cell for cell in cells)
    return output.getvalue().encode("utf-8-sig")


# Documenti

def _tokens(text):
    from markdown_it import MarkdownIt
    return MarkdownIt("commonmark").enable(["table", "strikethrough"]).parse(text)


def _runs(inline):
    """I pezzi di una riga: testo, grassetto, corsivo, codice."""
    bold = italic = 0
    for token in inline.children or []:
        if token.type in ("strong_open", "strong_close"):
            bold += token.nesting
        elif token.type in ("em_open", "em_close"):
            italic += token.nesting
        elif token.type in ("softbreak", "hardbreak"):
            yield (" " if token.type == "softbreak" else "\n"), bold, italic, False
        elif token.type in ("text", "code_inline", "image", "html_inline"):
            if token.type == "html_inline" and re.match(r"<br\s*/?>", token.content):
                yield "\n", bold, italic, False
            elif token.content:
                yield token.content, bold, italic, token.type == "code_inline"


def _blocks(text):
    """Il documento come elenco semplice, uguale per Word e PDF.

    (tipo, dati, livello, simbolo): il simbolo è quello di un elenco.
    """
    lists, marker, quote, table, heading = [], None, 0, None, 0
    for token in _tokens(text):
        kind = token.type
        if kind in ("bullet_list_open", "ordered_list_open"):
            start = int(token.attrs.get("start", 1))
            lists.append(count(start) if kind[0] == "o" else None)
        elif kind in ("bullet_list_close", "ordered_list_close"):
            lists.pop()
        elif kind == "list_item_open":
            marker = "•" if lists[-1] is None else f"{next(lists[-1])}."
        elif kind in ("blockquote_open", "blockquote_close"):
            quote += token.nesting
        elif kind == "heading_open":
            heading = int(token.tag[1])
        elif kind == "table_open":
            table = []
        elif kind == "tr_open":
            table.append([])
        elif kind == "table_close":
            yield "table", table, 0, None
            table = None
        elif kind == "inline":
            runs = list(_runs(token))
            if table is not None:
                table[-1].append(runs)
            elif heading:
                yield "heading", runs, heading, None
                heading = 0
            else:
                yield ("quote" if quote else "text"), runs, len(lists), marker
                marker = None
        elif kind in ("fence", "code_block"):
            yield "code", token.content.rstrip("\n"), len(lists), None
        elif kind == "hr":
            yield "rule", None, 0, None


def _docx(text, style):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
    document = Document()
    page = document.sections[0]
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    page.left_margin = page.right_margin = page.top_margin = page.bottom_margin = Cm(2)
    size = int(style.get("size", SIZE))
    color = RGBColor.from_string(style.get("color", COLOR)[1:])
    normal = document.styles["Normal"]
    normal.font.size = Pt(size)
    normal.paragraph_format.space_after = Pt(size * .6)

    def set_font(target):
        name = style.get("font", FONT)
        target.font.name = name
        fonts = target.element.get_or_add_rPr().get_or_add_rFonts()
        for key in list(fonts.attrib):  # quelli del tema prevalgono sul nome
            if key.endswith("Theme"):
                del fonts.attrib[key]
        fonts.set(qn("w:eastAsia"), name)

    set_font(normal)
    for level in range(1, 7):
        heading = document.styles[f"Heading {level}"]
        set_font(heading)
        heading.font.color.rgb = color
        heading.font.size = Pt(size * _SCALE[level])
    align = {"center": WD_ALIGN_PARAGRAPH.CENTER,
             "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}.get(style.get("align"))

    def add(paragraph, runs, bold=False):
        for content, strong, italic, code in runs:
            run = paragraph.add_run(_printable(content))
            run.bold, run.italic = bool(strong or bold) or None, bool(italic) or None
            if code:
                run.font.name = "Consolas"

    for kind, data, level, marker in _blocks(text):
        if kind == "heading":
            add(document.add_heading(level=level), data)
        elif kind == "table":
            columns = max(map(len, data))
            table = document.add_table(len(data), columns, "Table Grid")
            for y, row in enumerate(data):
                for x, runs in enumerate(row):
                    add(table.cell(y, x).paragraphs[0], runs, bold=y == 0)
            document.add_paragraph()
        elif kind == "rule":
            border = OxmlElement("w:pBdr")
            line = OxmlElement("w:bottom")
            for key, value in (("val", "single"), ("sz", "6"), ("color", "AAAAAA")):
                line.set(qn(f"w:{key}"), value)
            border.append(line)
            document.add_paragraph()._p.get_or_add_pPr().append(border)
        else:
            paragraph = document.add_paragraph()
            layout = paragraph.paragraph_format
            layout.left_indent = Cm(.75 * level + (.75 if kind == "quote" else 0))
            if kind == "code":
                run = paragraph.add_run(_printable(data))
                run.font.name, run.font.size = "Consolas", Pt(size - 1.5)
                continue
            if marker:
                layout.first_line_indent = Cm(-.6)
                layout.tab_stops.add_tab_stop(Cm(.75 * level))
                paragraph.add_run(f"{marker}\t")
                layout.space_after = Pt(size * .2)
            elif align is not None and not level:
                paragraph.alignment = align
            add(paragraph, data)
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


_SCALE = {1: 2, 2: 1.5, 3: 1.25, 4: 1.1, 5: 1, 6: 1}


def _printable(text):
    """Word e PDF non accettano i caratteri di controllo."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)


# Caratteri per i PDF: normale, grassetto, corsivo, grassetto corsivo, codice.
# I PDF devono contenere il carattere, quindi serve il suo file.
_WINDOWS = {
    "calibri": ("calibri", "calibrib", "calibrii", "calibriz"),
    "arial": ("arial", "arialbd", "ariali", "arialbi"),
    "times new roman": ("times", "timesbd", "timesi", "timesbi"),
    "georgia": ("georgia", "georgiab", "georgiai", "georgiaz"),
    "verdana": ("verdana", "verdanab", "verdanai", "verdanaz"),
    "cambria": ("cambria.ttc", "cambriab", "cambriai", "cambriaz"),
    "segoe ui": ("segoeui", "segoeuib", "segoeuii", "segoeuiz"),
    "trebuchet ms": ("trebuc", "trebucbd", "trebucit", "trebucbi"),
    "courier new": ("cour", "courbd", "couri", "courbi"),
    "garamond": ("gara", "garabd", "garait", "garabd"),
}
_LINUX = tuple(f"/usr/share/fonts/truetype/dejavu/DejaVuSans{kind}.ttf"
               for kind in ("", "-Bold", "-Oblique", "-BoldOblique", "Mono"))


def _fonts(name):
    """Registra i caratteri. Restituisce il nome del testo e del codice."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFError, TTFont
    folder = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    choices = [[str(folder / (file if "." in file else f"{file}.ttf"))
                for file in (*_WINDOWS[key], "consola")]
               for key in (name.lower(), FONT.lower(), "arial") if key in _WINDOWS]
    for number, files in enumerate((*choices, _LINUX)):
        names = [f"nux{number}{part}" for part in ("", "b", "i", "bi", "code")]
        try:
            for font, path in zip(names, files):
                pdfmetrics.registerFont(TTFont(font, path))
        except (OSError, TTFError):
            continue
        pdfmetrics.registerFontFamily(names[0], *names[:4])
        return names[0], names[4]
    return "Helvetica", "Courier"


def _pdf(text, style, title):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (HRFlowable, Paragraph, SimpleDocTemplate, Spacer,
                                    Table, TableStyle, XPreformatted)
    font, mono = _fonts(style.get("font", FONT))
    size = int(style.get("size", SIZE))
    align = {"center": TA_CENTER, "justify": TA_JUSTIFY}.get(
        style.get("align"), TA_LEFT)

    def look(**values):
        return ParagraphStyle("nux", **{
            "fontName": font, "fontSize": size, "leading": size * 1.4,
            "spaceAfter": size * .6, "splitLongWords": 1,
            "bulletFontName": font, "bulletFontSize": size, **values})

    def markup(runs, bold=False):
        parts = []
        for content, strong, italic, code in runs:
            part = escape(_printable(content)).replace("\n", "<br/>")
            if code:
                part = f'<font name="{mono}">{part}</font>'
            if italic:
                part = f"<i>{part}</i>"
            if strong or bold:
                part = f"<b>{part}</b>"
            parts.append(part)
        return "".join(parts)

    story, width = [], A4[0] - 4 * cm
    for kind, data, level, marker in _blocks(text):
        if kind == "heading":
            big = size * _SCALE[level]
            story.append(Paragraph(markup(data, bold=True), look(
                fontSize=big, leading=big * 1.25, spaceBefore=big * .5,
                textColor=style.get("color", COLOR), keepWithNext=1)))
        elif kind == "table":
            columns = max(map(len, data))
            cell = look(spaceAfter=0, fontSize=size - 1, leading=size * 1.25)
            rows = [[Paragraph(markup(runs, bold=y == 0), cell) for runs in row]
                    + [""] * (columns - len(row)) for y, row in enumerate(data)]
            story += [Table(rows, [width / columns] * columns, repeatRows=1,
                            splitInRow=1, style=TableStyle([
                                ("GRID", (0, 0), (-1, -1), .5, colors.lightgrey),
                                ("VALIGN", (0, 0), (-1, -1), "TOP")])),
                      Spacer(1, size)]
        elif kind == "rule":
            story.append(HRFlowable(width="100%", color=colors.lightgrey,
                                    spaceBefore=size * .5, spaceAfter=size))
        elif kind == "code":
            wide = max(int((width - level * .75 * cm) / ((size - 1.5) * .61)), 20)
            lines = [line[i:i + wide] for line in _printable(data).expandtabs(4).split("\n")
                     for i in range(0, max(len(line), 1), wide)]
            story.append(XPreformatted(escape("\n".join(lines)), look(
                fontName=mono, fontSize=size - 1.5, leading=size * 1.2,
                leftIndent=level * .75 * cm)))
        else:
            indent = (.75 * level + (.75 if kind == "quote" else 0)) * cm
            story.append(Paragraph(
                markup(data), look(leftIndent=indent, bulletIndent=indent - .6 * cm,
                                   alignment=TA_LEFT if level else align,
                                   spaceAfter=size * (.2 if marker else .6)),
                bulletText=marker))
    output = io.BytesIO()
    SimpleDocTemplate(output, pagesize=A4, title=title, leftMargin=2 * cm,
                      rightMargin=2 * cm, topMargin=2 * cm,
                      bottomMargin=2 * cm).build(story)
    return output.getvalue()
