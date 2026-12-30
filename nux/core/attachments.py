"""Legge i file allegati: ne ricava testo e immagini adatti a un modello.

Non dipende dal modello né da come lo si esegue. Il file originale non si
conserva: resta quello che se ne è letto. Le librerie si importano solo quando
servono, per non rallentare l'avvio.
"""
import base64
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree

from nux.core import ocr

MB = 10**6
MAX_SIZE = 100 * MB
MAX_VIDEO = 2000 * MB
MAX_PASTED = 20 * MB
MAX_TEXT = 400_000  # token di un file: oltre, se ne legge solo l'inizio
CHARS_PER_TOKEN = 3  # stima prudente per l'italiano e per il codice
IMAGE_SIDE = 1024  # pixel del lato lungo
FRAME_SIDE = 512
PAGE_SIDE = 1280
FRAMES = (8, 32)  # il minimo e il massimo, uno ogni 5 secondi se ci stanno
FEW_LETTERS = 20  # con meno, una pagina è una scansione o un disegno
PICTURED = .2  # parte della pagina occupata da immagini perché si leggano
SCANNED_PAGES = 5
PIXELS_PER_TOKEN = 28 * 28  # come i modelli Qwen; gli altri usano meno token

IMAGES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
VIDEOS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".mpg", ".mpeg", ".wmv"}


class Unreadable(Exception):
    """Il file non si può allegare: il testo lo spiega all'utente."""


@dataclass
class Attachment:
    name: str
    kind: str  # text, image, video o scan (un PDF senza alcun testo)
    size: int  # byte del file originale
    text: str = ""
    images: list = field(default_factory=list)  # JPEG
    tokens: int = 0
    note: str = ""  # che cosa è rimasto fuori
    preview: str = ""  # data URL
    digest: str = ""  # gli appunti, se è troppo lungo per leggerlo in una volta


def read(path, tell=lambda progress: None):
    """tell riceve l'avanzamento e può interrompere con un'eccezione."""
    path = Path(path)
    try:
        if path.is_dir():
            raise Unreadable("è una cartella, allega i singoli file")
        suffix, size = path.suffix.lower(), path.stat().st_size
        _check(size, MAX_VIDEO if suffix in VIDEOS else MAX_SIZE)
        if suffix in VIDEOS:
            return _video(path, size)
        return _parse(path.name, path.read_bytes(), tell)
    except OSError as e:
        raise Unreadable(f"non riesco ad aprirlo: {e.strerror or e}") from e


def paste(name, data):
    """Un'immagine incollata, in base64."""
    data = base64.b64decode(data)
    _check(len(data), MAX_PASTED)
    return _image(name, data)


def text_tokens(text):
    return len(text) // CHARS_PER_TOKEN + 1


def _check(size, limit):
    if not size:
        raise Unreadable("il file è vuoto")
    if size > limit:
        raise Unreadable(f"è troppo grande: il massimo è {limit // MB} MB")


def _parse(name, data, tell):
    suffix = Path(name).suffix.lower()
    if suffix in IMAGES:
        return _image(name, data)
    if data.startswith(b"%PDF"):
        return _pdf(name, data, tell)
    office = {".docx": _document, ".pptx": _slides, ".xlsx": _sheet,
              ".xlsm": _sheet}.get(suffix)
    if office:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                # un file piccolo può espandersi fino a riempire la memoria
                _check(sum(i.file_size for i in archive.infolist()), MAX_SIZE)
            return office(name, data, tell)
        except Unreadable:
            raise
        except Exception as e:
            raise Unreadable("il documento è danneggiato o protetto da "
                             "password") from e
    return _text(name, len(data), _decode(data))


def _text(name, size, text):
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise Unreadable("non contiene testo")
    note, kept = "", text[:MAX_TEXT * CHARS_PER_TOKEN]
    if len(kept) < len(text):
        percent = max(1, 100 * len(kept) // len(text))
        note = f"Letto solo l'inizio, circa il {percent}%: il resto non ci sta"
    return Attachment(name, "text", size, kept, tokens=text_tokens(kept),
                      note=note)


def _decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    if b"\0" in data:
        raise Unreadable("questo tipo di file non è supportato")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    strange = sum(not (c.isprintable() or c.isspace()) or c == "\ufffd"
                  for c in text)
    if strange > len(text) / 50:
        raise Unreadable("questo tipo di file non è supportato")
    return text


def _document(name, data, tell):
    """Il testo di Word, un paragrafo per riga."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return _text(name, len(data), _paragraphs(archive, "word/document.xml"))


def _slides(name, data, tell):
    """Il testo delle slide, comprese le immagini abbastanza grandi."""
    from PIL import Image
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        parts = sorted((n for n in archive.namelist()
                        if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                       key=lambda n: int(re.sub(r"\D", "", n)))
        used = [_media(archive, part) for part in parts]
        pages, scanned = [], 0
        for index, part in enumerate(parts):
            tell(f"Slide {index + 1} di {len(parts)}")
            text = _paragraphs(archive, part)
            for media in used[index]:
                if sum(media in others for others in used) > 3:
                    continue  # un logo o uno sfondo
                try:
                    picture = Image.open(io.BytesIO(archive.read(media)))
                    if min(picture.size) < 150:
                        continue
                    picture = _flat(picture)
                    picture.thumbnail((PAGE_SIDE, PAGE_SIDE))
                    seen = ocr.read(picture)
                except (OSError, KeyError, ValueError, Image.DecompressionBombError):
                    continue  # un formato che non si può leggere, come EMF
                if seen:
                    text += "\n" + seen
                    scanned += 1
            pages.append(text)
    found = _paged(name, len(data), "Slide", pages, 0)
    if scanned:
        found.note += f". Letto anche il testo di {scanned} immagini"
    return found


def _media(archive, part):
    """Le immagini di una slide."""
    folder, _, file = part.rpartition("/")
    try:
        links = archive.read(f"{folder}/_rels/{file}.rels").decode()
    except KeyError:
        return set()
    return {f"ppt/media/{n}" for n in re.findall(r'"\.\./media/([^"]+)"', links)}


def _paragraphs(archive, part):
    return "\n".join(
        "".join("\t" if node.tag.endswith("}tab") else node.text or ""
                for node in paragraph.iter() if node.tag.endswith(("}t", "}tab")))
        for paragraph in ElementTree.fromstring(archive.read(part)).iter()
        if paragraph.tag.endswith("}p"))


def _sheet(name, data, tell):
    from openpyxl import load_workbook
    book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    lines, length = [], 0
    for sheet in book:
        lines.append(f"Foglio «{sheet.title}»")
        for row in sheet.iter_rows(values_only=True):
            cells = ["" if cell is None else str(cell) for cell in row]
            if any(cells):
                lines.append("\t".join(cells).rstrip())
                length += len(lines[-1])
    book.close()
    if not length:
        raise Unreadable("il foglio è vuoto")
    return _text(name, len(data), "\n".join(lines))


def _pdf(name, data, tell):
    import pypdfium2
    try:
        document = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as e:
        raise Unreadable("il PDF è danneggiato o protetto da password") from e
    try:
        pages, total, scanned = [], len(document), 0
        for index in range(total):
            tell(f"Pagina {index + 1} di {total}")
            page = document[index]
            text = page.get_textpage().get_text_bounded().strip()
            if len(text) < FEW_LETTERS or _pictured(page):
                seen = ocr.read(_render(page))
                # il testo nelle figure manca da quello del PDF
                if len(seen) > 1.2 * len(text):
                    text, scanned = seen, scanned + 1
            pages.append(text)
            page.close()
        if not any(pages):
            return _scan(name, len(data), document, total)
    finally:
        document.close()
    return _paged(name, len(data), "Pagina", pages, scanned)


def _paged(name, size, unit, pages, scanned):
    """Il testo con i numeri di pagina. La nota dice sempre che cosa manca."""
    found = _text(name, size, "\n\n".join(
        f"[{unit} {i}]\n{text.strip()}" for i, text in enumerate(pages, 1)
        if text.strip()))
    empty = [str(i) for i, text in enumerate(pages, 1) if not text.strip()]
    one, many = ("slide",) * 2 if unit == "Slide" else ("pagina", "pagine")
    count = f"{len(pages)} {many if len(pages) > 1 else one}"
    notes = [found.note] if found.note else []
    if len(pages) > 1 and not empty and not found.note:
        notes.append("lette tutte")
    if scanned:
        notes.append(f"{scanned} dalle immagini")
    if empty:
        shown = ", ".join(empty[:10]) + ("…" if len(empty) > 10 else "")
        notes.append(f"{len(empty)} senza testo ({shown})")
    found.note = f"{count}: {', '.join(notes)}" if notes else ""
    return found


def _pictured(page):
    """Le immagini occupano una buona parte della pagina."""
    from pypdfium2.raw import FPDF_PAGEOBJ_IMAGE
    width, height = page.get_size()
    area = 0
    for image in page.get_objects([FPDF_PAGEOBJ_IMAGE]):
        left, bottom, right, top = image.get_bounds()
        area += max(right - left, 0) * max(top - bottom, 0)
    return area > PICTURED * width * height


def _render(page):
    return page.render(scale=PAGE_SIDE / max(page.get_size())).to_pil()


def _scan(name, size, document, total):
    pictures = []
    for index in range(min(total, SCANNED_PAGES)):
        pictures.append(_render(document[index]))
    note = "PDF senza testo: si leggono le pagine come immagini"
    if total > len(pictures):
        note += f", solo le prime {len(pictures)} su {total}"
    return _pictures(name, "scan", size, pictures, PAGE_SIDE, note)


def _image(name, data):
    from PIL import Image, ImageOps
    try:
        picture = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
        return _pictures(name, "image", len(data), [picture], IMAGE_SIDE)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise Unreadable("l'immagine è danneggiata o troppo grande") from e


def _video(path, size):
    """Alcuni fotogrammi a distanza regolare: l'audio non si legge."""
    import cv2
    from PIL import Image
    video = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        rate, total = (video.get(key) for key in (
            cv2.CAP_PROP_FPS, cv2.CAP_PROP_FRAME_COUNT))
        length = total / rate if rate > 0 and total > 0 else 0
        frames = min(max(int(length / 5), FRAMES[0]), FRAMES[1]) if length else 1
        pictures = []
        for i in range(frames):
            if length:
                video.set(cv2.CAP_PROP_POS_MSEC, 1000 * length * (i + 0.5) / frames)
            found, frame = video.read()
            if found:
                pictures.append(Image.fromarray(frame[:, :, ::-1]))
    finally:
        video.release()
    if not pictures:
        raise Unreadable("il video è danneggiato o non supportato")
    minutes, seconds = divmod(round(length), 60)
    return _pictures(path.name, "video", size, pictures, FRAME_SIDE,
                     f"{len(pictures)} fotogrammi su {minutes}:{seconds:02} "
                     "di video, senza audio")


def _pictures(name, kind, size, pictures, side, note=""):
    images, tokens = [], 0
    for picture in pictures:
        picture = _flat(picture)
        picture.thumbnail((side, side))
        tokens += picture.width * picture.height // PIXELS_PER_TOKEN + 1
        images.append(_jpeg(picture, 85))
    small = _flat(pictures[0])
    small.thumbnail((160, 160))
    preview = base64.b64encode(_jpeg(small, 70)).decode()
    return Attachment(name, kind, size, images=images, tokens=tokens, note=note,
                      preview=f"data:image/jpeg;base64,{preview}")


def _flat(picture):
    """Senza trasparenza, su sfondo bianco."""
    from PIL import Image
    if not picture.has_transparency_data:
        return picture.convert("RGB")
    picture = picture.convert("RGBA")
    flat = Image.new("RGB", picture.size, "white")
    flat.paste(picture, mask=picture.getchannel("A"))
    return flat


def _jpeg(picture, quality):
    output = io.BytesIO()
    picture.save(output, "JPEG", quality=quality)
    return output.getvalue()
