import csv
import io
import unittest

from docx import Document
from openpyxl import load_workbook
from pypdfium2 import PdfDocument

from nux.core import creation, export
from nux.core.creation import Created, finish, preview, suggest

DOCUMENT = """---
font: Georgia
color: #1F4E79
size: 99
---
# Contratto: "casa"

Testo **forte** con € e <b>.

1. Uno
   - sotto

| Voce | Costo |
|---|---|
| Pane | 2 |
| Latte |

```python
x = 1
```
"""


class CreationTest(unittest.TestCase):
    def test_suggests_only_when_a_file_is_wanted(self):
        for text, kind in {
                "Creami un documento Word sul vino": "document",
                "salvalo come pdf": "document", "esporta in Excel": "table",
                "mi serve un csv con i mesi": "table",
                "scrivi uno script che somma": "code",
                "Crea una pagina web per il bar": "page",
                "fammi un riassunto di questo pdf": "", "che cos'è un pdf?": "",
                "spiegami come creare un pdf": "", "Scrivi una poesia": "",
                "accorcia l'introduzione": ""}.items():
            self.assertEqual(suggest(text), kind, text)
        self.assertEqual(suggest("accorcia l'introduzione", "document"), "document")
        self.assertEqual(suggest("grazie", "document"), "")

    def test_document_in_every_format(self):
        file = finish("document", DOCUMENT, "?")
        self.assertEqual(file.name, "Contratto casa")
        event = file.event()
        self.assertEqual(event["style"], {"font": "Georgia", "color": "#1F4E79"})
        self.assertTrue(event["content"].startswith("# Contratto"))
        self.assertNotIn(b"Georgia", export.convert(file, "md"))
        word = Document(io.BytesIO(export.convert(file, "docx")))
        text = "\n".join(p.text for p in word.paragraphs)
        self.assertIn("Testo forte con € e <b>.", text)
        self.assertIn("•\tsotto", text)
        self.assertEqual(word.tables[0].cell(1, 0).text, "Pane")
        self.assertEqual(word.styles["Heading 1"].font.name, "Georgia")
        page = PdfDocument(export.convert(file, "pdf"))[0].get_textpage()
        self.assertIn("Testo forte con € e <b>.", page.get_text_bounded())

    def test_long_table_cells_and_code_fit_the_pdf(self):
        text = "|a|b|\n|---|---|\n|" + "parola " * 2000 + "|x|\n\n```\n" + "y" * 9000
        file = Created("document", "x", text)
        self.assertGreater(len(PdfDocument(export.convert(file, "pdf"))), 2)

    def test_table(self):
        file = finish("table", 'Ecco:\n```csv\nVoce,Costo\n"Pane, latte",2.5\n'
                      '007,=SUM(B2:B2)\nx,"=WEBSERVICE(""http://x"")"\n```\nFatto!',
                      "Tabella: spese di casa")
        self.assertEqual(file.name, "Tabella spese di casa")
        sheet = load_workbook(io.BytesIO(export.convert(file, "xlsx"))).active
        self.assertEqual([c.value for c in sheet[2]], ["Pane, latte", 2.5])
        self.assertEqual([c.data_type for c in sheet[3]], ["s", "f"])
        self.assertEqual(sheet["B4"].data_type, "s")
        rows = list(csv.reader(io.StringIO(
            export.convert(file, "csv").decode("utf-8-sig")), delimiter=";"))
        self.assertEqual(rows[1], ["Pane, latte", "2,5"])
        self.assertTrue(rows[3][1].startswith("'="))

    def test_code_and_page(self):
        file = finish("code", "```python\nprint(1)\n```", "somma due numeri")
        self.assertEqual((file.name, file.formats), ("somma due numeri.py", ["py"]))
        self.assertEqual(export.convert(file, "py"), b"print(1)\n")
        newer = finish("code", "```\nprint(2)\n```", "cambia",
                       Created("code", "somma.py", "", id=7))
        self.assertEqual((newer.name, newer.source), ("somma.py", 7))
        page = finish("page", "Ecco <!DOCTYPE html><html><title>Bar\n Uno</title>"
                      "</html> Ciao", "?")
        self.assertEqual(page.name, "Bar Uno")
        self.assertTrue(page.content.endswith("</html>\n"))

    def test_names_are_valid_on_windows(self):
        self.assertEqual(finish("document", "# CON", "?").name, "File CON")
        self.assertEqual(finish("document", "# a/b\\c...", "?").name, "a b c")
        self.assertLessEqual(len(finish("table", "a,b", "x " * 90).name), 50)

    def test_empty_file_is_refused(self):
        with self.assertRaises(ValueError):
            finish("code", "```python\n```", "?")

    def test_preview_grows_without_wrapping(self):
        for kind, answer in {"document": DOCUMENT, "code": "Ecco:\n```py\n"
                             + "x = 1\n" * 60 + "```\nFatto"}.items():
            shown = ""
            for end in range(len(answer) + 1):
                content = preview(kind, answer[:end])
                self.assertTrue(content.startswith(shown), (kind, end))
                shown = content
            final = finish(kind, answer, "?").event()["content"]
            self.assertEqual(shown.strip(), final.strip())
            self.assertFalse(shown.startswith(("---", "```", "Ecco")))


if __name__ == "__main__":
    unittest.main()
