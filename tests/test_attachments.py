"""Prove con file veri, creati al momento, di ogni tipo che si può allegare."""
import base64
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy
import reportlab
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont

from nux.core import attachments
from nux.core.attachments import Unreadable, paste, read


FONT = Path(reportlab.__file__).with_name("fonts") / "Vera.ttf"


def picture(size=(3000, 2000), color="red", kind="PNG", mode="RGB"):
    output = io.BytesIO()
    Image.new(mode, size, color).save(output, kind)
    return output.getvalue()


def pdf(*pages):
    """Un PDF minimo con una riga di testo per pagina."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects = ["<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, text in enumerate(pages):
        content = f"BT /F1 9 Tf 10 100 Td ({text}) Tj ET"
        objects += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 90000 200] "
                    f"/Resources << /Font << /F1 3 0 R >> >> "
                    f"/Contents {5 + 2 * i} 0 R >>",
                    f"<< /Length {len(content)} >>\nstream\n{content}\nendstream"]
    data, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{number} 0 obj\n{body}\nendobj\n".encode()
    table = "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    return data + (f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}"
                   f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
                   f"startxref\n{len(data)}\n%%EOF").encode()


def slide(text):
    """Una slide fatta solo di un'immagine."""
    image = Image.new("RGB", (1280, 720), "white")
    ImageDraw.Draw(image).text((90, 90), text, "black", ImageFont.truetype(FONT, 48))
    return image


def office(**parts):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, body in parts.items():
            archive.writestr(name, body if isinstance(body, bytes)
                             else f'<r xmlns:w="w">{body}</r>')
    return output.getvalue()


class AttachmentsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def read(self, name, data):
        path = self.folder / name
        path.write_bytes(data)
        return read(str(path))

    def refused(self, name, data):
        with self.assertRaises(Unreadable) as caught:
            self.read(name, data)
        return str(caught.exception)

    def test_text_in_common_encodings(self):
        for encoding in ("utf-8", "utf-8-sig", "utf-16", "cp1252"):
            found = self.read("nota.md", "Perché sì".encode(encoding))
            self.assertEqual((found.kind, found.text, found.note),
                             ("text", "Perché sì", ""))

    def test_too_long_text_says_what_is_missing(self):
        with patch.object(attachments, "MAX_TEXT", 10_000):
            found = self.read("lungo.txt", b"parola " * 20_000)
        self.assertIn("21%", found.note)
        self.assertLessEqual(found.tokens, 10_001)

    def test_pdf(self):
        found = self.read("a.pdf", pdf("Contratto di affitto annuale", "Seconda pagina del testo"))
        self.assertEqual((found.kind, found.note), ("text", "2 pagine: lette tutte"))
        self.assertIn("[Pagina 2]\nSeconda pagina", found.text)

    def test_long_pdf_is_read_to_the_end(self):
        steps = []
        path = self.folder / "a.pdf"
        path.write_bytes(pdf(*[f"argomento numero {n} " * 40 for n in range(1, 121)]))
        found = read(path, steps.append)
        self.assertIn("argomento numero 120 ", found.text)
        self.assertEqual(found.note, "120 pagine: lette tutte")
        self.assertEqual(steps[-1], "Pagina 120 di 120")

    def test_scanned_pages_are_read_with_ocr(self):
        pages = [slide("La velocità è più alta"), slide(""), slide("Perché l'entropia")]
        output = io.BytesIO()
        pages[0].save(output, "PDF", save_all=True, append_images=pages[1:])
        found = self.read("scan.pdf", output.getvalue())
        self.assertEqual(found.text, "[Pagina 1]\nLa velocità è più alta\n\n"
                         "[Pagina 3]\nPerché l'entropia")
        self.assertEqual(found.note, "3 pagine: 2 dalle immagini, 1 senza testo (2)")

    def test_pdf_without_any_text_becomes_images(self):
        output, page = io.BytesIO(), Image.new("RGB", (600, 800), "white")
        page.save(output, "PDF", save_all=True, append_images=[page] * 6)
        found = self.read("scan.pdf", output.getvalue())
        self.assertEqual((found.kind, len(found.images)), ("scan", 5))
        self.assertIn("prime 5 su 7", found.note)

    def test_word_and_powerpoint(self):
        paragraph = "<w:p><w:t>Ciao </w:t><w:t>{}</w:t></w:p>"
        found = self.read("a.docx", office(**{
            "word/document.xml": paragraph.format("Zoé") + paragraph.format("qui")}))
        self.assertEqual(found.text, "Ciao Zoé\nCiao qui")
        found = self.read("a.pptx", office(**{
            f"ppt/slides/slide{n}.xml": paragraph.format(n) for n in (10, 2)}))
        self.assertEqual(found.text, "[Slide 1]\nCiao 2\n\n[Slide 2]\nCiao 10")

    def test_powerpoint_pictures_are_read(self):
        output = io.BytesIO()
        slide("Schema della cellula").save(output, "PNG")
        found = self.read("a.pptx", office(**{
            "ppt/slides/slide1.xml": "<w:p><w:t>Titolo</w:t></w:p>",
            "ppt/slides/_rels/slide1.xml.rels": '<x T="../media/image1.png"/>',
            "ppt/media/image1.png": output.getvalue()}))
        self.assertEqual(found.text, "[Slide 1]\nTitolo\nSchema della cellula")

    def test_excel(self):
        book, output = Workbook(), io.BytesIO()
        book.active.append(["Voce", "Costo"])
        book.active.append(["Pane", 2.5])
        book.save(output)
        self.assertIn("Voce\tCosto\nPane\t2.5",
                      self.read("a.xlsx", output.getvalue()).text)

    def test_image_is_reduced(self):
        for kind in ("PNG", "WEBP", "GIF", "BMP", "TIFF", "JPEG"):
            found = self.read(f"foto.{kind.lower()}", picture(kind=kind))
            image = Image.open(io.BytesIO(found.images[0]))
            self.assertEqual((image.format, image.size), ("JPEG", (1024, 683)))
        self.assertTrue(found.preview.startswith("data:image/jpeg;base64,"))

    def test_transparent_image_gets_a_white_background(self):
        data = picture((50, 50), (0, 0, 0, 0), mode="RGBA")
        found = paste("Incollata", base64.b64encode(data).decode())
        color = Image.open(io.BytesIO(found.images[0])).getpixel((9, 9))
        self.assertGreater(min(color), 250)

    def test_video_frames_cover_the_whole_length(self):
        path = self.folder / "però è.mp4"
        video = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"mp4v"), 10,
                                (640, 360))
        for i in range(80):
            video.write(numpy.full((360, 640, 3), (0, 0, i * 3), numpy.uint8))
        video.release()
        found = read(path)
        reds = [Image.open(io.BytesIO(d)).getpixel((9, 9))[0] for d in found.images]
        self.assertEqual((found.kind, len(reds)), ("video", 8))
        self.assertEqual(reds, sorted(reds))
        self.assertLess(reds[0], 40)
        self.assertGreater(reds[-1], 200)
        self.assertIn("0:08", found.note)

    def test_unsupported_and_broken_files(self):
        self.assertIn("non è supportato", self.refused("a.exe", b"MZ\0\1\2"))
        self.assertIn("vuoto", self.refused("a.txt", b""))
        self.assertIn("non contiene testo", self.refused("a.txt", b" \n"))
        self.assertIn("danneggiat", self.refused("a.pdf", b"%PDF-1.4 rotto"))
        self.assertIn("danneggiat", self.refused("a.docx", b"PK rotto"))
        self.assertIn("danneggiat", self.refused("a.png", b"\x89PNG rotto"))
        self.assertIn("danneggiat", self.refused("a.mp4", b"non un video"))
        with self.assertRaisesRegex(Unreadable, "cartella"):
            read(self.folder)
        with self.assertRaisesRegex(Unreadable, "aprirlo"):
            read(self.folder / "manca.txt")

    def test_too_large(self):
        with patch.object(attachments, "MAX_SIZE", 10):
            self.assertIn("troppo grande", self.refused("a.txt", b"x" * 11))


if __name__ == "__main__":
    unittest.main()
