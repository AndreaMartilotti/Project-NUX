"""I file che il modello scrive su richiesta.

Il modello scrive solo testo semplice (Markdown, CSV, codice, HTML): lo si
converte dopo, in nux.core.export, e non lo si esegue mai.
"""
import re
from dataclasses import dataclass

LANGUAGES = {
    "python": "py", "py": "py", "javascript": "js", "js": "js", "jsx": "jsx",
    "typescript": "ts", "ts": "ts", "tsx": "tsx", "html": "html", "css": "css",
    "json": "json", "yaml": "yaml", "yml": "yaml", "toml": "toml", "xml": "xml",
    "sql": "sql", "bash": "sh", "sh": "sh", "shell": "sh", "powershell": "ps1",
    "ps1": "ps1", "batch": "bat", "bat": "bat", "java": "java", "kotlin": "kt",
    "swift": "swift", "c": "c", "cpp": "cpp", "c++": "cpp", "csharp": "cs",
    "cs": "cs", "c#": "cs", "go": "go", "rust": "rs", "ruby": "rb", "php": "php",
    "r": "r", "lua": "lua", "dart": "dart", "qml": "qml", "latex": "tex",
    "markdown": "md", "ini": "ini", "dockerfile": "dockerfile",
}
FORMATS = {"document": ["docx", "pdf", "md"], "table": ["xlsx", "csv"],
           "page": ["html"]}
_ONLY = ("La tua risposta diventa un file: scrivi soltanto il suo contenuto, "
         "completo, senza saluti, premesse o commenti finali. ")
PROMPTS = {
    "document": _ONLY + (
        "Usa Markdown e comincia con un titolo di primo livello (#). Solo se "
        "l'utente chiede un aspetto particolare, metti prima del titolo le righe "
        "che servono tra queste, racchiuse tra due righe ---:\n"
        "font: nome del carattere\ncolor: colore dei titoli, come #1F4E79\n"
        "size: grandezza del testo in punti\nalign: left, center o justify"),
    "table": _ONLY + (
        "Usa il formato CSV con la virgola come separatore e i nomi delle colonne "
        "nella prima riga. Metti tra virgolette i valori che contengono virgole. "
        "Scrivi i numeri senza unità né separatore delle migliaia, con il punto "
        "per i decimali. Puoi usare formule di Excel in inglese, come "
        "=SUM(B2:B9)."),
    "code": _ONLY + (
        "Scrivi un unico blocco di codice delimitato da ```, con il nome del "
        "linguaggio dopo i primi ```."),
    "page": _ONLY + (
        "Scrivi una pagina HTML completa, da <!DOCTYPE html> a </html>, con lo "
        "stile dentro la pagina e senza risorse prese da Internet."),
}
STYLE = {
    "font": re.compile(r"[\w -]{1,40}"),
    "color": re.compile(r"#[0-9a-fA-F]{6}"),
    "size": re.compile(r"(?:[6-9]|[1-3]\d)"),
    "align": re.compile(r"left|center|justify"),
}
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})([^\n`]*)\n(.*?)(?:^ {0,3}\1[ \t]*$|\Z)",
                    re.M | re.S)
_VERB = (r"\b(?:cre|gener|prepar|esport|salv|scriv|compil|realizz)(?:a|i|are|ere|"
         r"ami|imi|armi|ermi|alo|ala|ilo|ila)\b|\b(?:fammi|fai|farmi|voglio|vorrei|"
         r"dammi|mi serve)\b")
_EDIT = (r"\s*(?:ora |adesso |poi |puoi )?(?:accorci|allung|modific|aggiung|togli|"
         r"elimin|rimuov|corregg|cambi|sostitui|traduc|tradur|riscriv|rend|spost|"
         r"aggiorn|inseri|metti)\w*\b")
_NOUNS = {  # il primo che corrisponde
    "table": r"(?:file |foglio |documento |tabella |formato |di )*"
             r"(?:excel|xlsx|\.xlsx|csv|\.csv|foglio di calcolo)",
    "page": r"(?:file |formato )*(?:pagina web|pagina html|html|sito web|\.html)",
    "code": r"(?:file |script )(?:di |in )?(?:codice|python|javascript|typescript|"
            r"json|sql|css|powershell|bash|java|php|rust|yaml|xml)|script",
    "document": r"(?:file |formato |documento )*"
                r"(?:word|docx|\.docx|pdf|\.pdf|markdown|\.md|documento)",
}


@dataclass
class Created:
    kind: str
    name: str
    content: str  # come l'ha scritto il modello, con le righe dello stile
    source: int = 0  # il file da cui parte una modifica
    undone: bool = False
    id: int = 0

    @property
    def formats(self):
        return FORMATS.get(self.kind) or [self.name.rpartition(".")[2]]

    def filename(self, format):
        return self.name if self.kind == "code" else f"{self.name}.{format}"

    def event(self):
        style, text = split_style(self)
        return {"id": self.id, "kind": self.kind, "name": self.name,
                "from": self.source, "formats": self.formats,
                "content": text, "style": style}


def suggest(text, current=""):
    """Il tipo di file che il messaggio sembra chiedere, oppure "".

    current: il tipo dell'ultimo file della chat, che si può voler modificare.
    """
    for verb in re.finditer(_VERB, text, re.I):
        if re.search(r"\bcome\s+(?:si\s+)?$", text[:verb.start()], re.I):
            continue  # "come creare un pdf" chiede una spiegazione
        rest = text[verb.end():].split("\n")[0]
        for kind, noun in _NOUNS.items():
            # "di questo pdf" parla di un file che c'è già, "un pdf" di uno nuovo
            if re.search(rf"^.{{0,80}}?\b(?:un|uno|una|in|come)\s+(?:{noun})(?!\w)",
                         rest, re.I):
                return kind
    return current if re.match(_EDIT, text, re.I) else ""


def request(kind, text, source=None):
    """Il messaggio per il modello, con il file da modificare se c'è."""
    if source is None:
        return text
    return (f"Questo è il file «{source.name}»:\n\n{source.content}\n\n"
            f"Riscrivilo per intero con questa modifica, lasciando uguale il "
            f"resto: {text}")


def finish(kind, answer, question, source=None):
    """Ricava il file dalla risposta. ValueError se non c'è niente da salvare."""
    content, language = _unwrap(kind, answer)
    if not content.strip():
        raise ValueError("il modello non ha scritto il contenuto del file")
    if source:
        name = source.name
    else:
        name = _title(kind, content) or question
    if kind == "code":
        extension = (LANGUAGES.get(language)
                     or (source.formats[0] if source else "txt"))
        name = f"{_clean(name.rpartition('.')[0] if source else name)}.{extension}"
    return Created(kind, _clean(name) if kind != "code" else name,
                   content.strip("\n") + "\n", source.id if source else 0)


def preview(kind, answer):
    """Il contenuto già scritto, senza ciò che il modello ci mette intorno."""
    if kind == "document":
        start = answer.lstrip()
        if start[:3] in ("", "-", "--", "---", "`", "``", "```"):
            header = re.match(r"(---|```)[^\n]*\n.*?\n---[ \t]*\n", start, re.S)
            if not start.startswith(("---", "```")) or (
                    start.startswith("---") and not header):
                return ""
        start = re.sub(r"\A```(?:markdown|md)?[ \t]*\n", "", start)
        return split_style(Created(kind, "", start))[1]
    if not _FENCE.search(answer) and ("```" in answer or len(answer) < 200):
        return ""  # potrebbe essere una premessa, o la prima riga del blocco
    # l'ultima riga può essere l'inizio dei ``` finali
    return re.sub(r"\n[`~]{0,3}\Z", "", _unwrap(kind, answer)[0])


def _unwrap(kind, answer):
    """Toglie il blocco ``` e le frasi che il modello ci mette intorno."""
    if kind == "document":  # i blocchi di codice al suo interno restano
        whole = re.fullmatch(r"\s*```(?:markdown|md)?[ \t]*\n(.*?)\n```\s*", answer,
                             re.S)
        return (whole[1] if whole else answer), ""
    blocks = _FENCE.findall(answer)
    if blocks:
        _, language, content = max(blocks, key=lambda block: len(block[2]))
        return content, language.strip().split(" ")[0].lower()
    if kind == "page":
        page = re.search(r"<!doctype html|<html", answer, re.I)
        end = answer.lower().rfind("</html>")
        if page:
            answer = answer[page.start():end + 7 if end > 0 else None]
    return answer, ""


def _title(kind, content):
    pattern = {"document": r"^# +([^\n]+)$", "page": r"<title>(.*?)</title>"}.get(kind)
    found = pattern and re.search(pattern, content, re.M | re.I | re.S)
    return re.sub(r"[*_`]", "", found[1]) if found else ""


def _clean(name):
    """Un nome valido su Windows, senza estensione."""
    name = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name).split())
    if len(name) > 50:
        name = name[:50].rpartition(" ")[0] or name[:50]
    name = name.strip(". ")
    if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", name):
        name = f"File {name}"
    return name or "File"


def split_style(file):
    """Le scelte di stile valide e il testo senza le loro righe."""
    if file.kind != "document":
        return {}, file.content
    found = re.match(r"\s*---[ \t]*\n(.*?)\n---[ \t]*\n", file.content, re.S)
    if not found:
        return {}, file.content
    style = {}
    for line in found[1].splitlines():
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip().strip("\"'")
        if key in STYLE and STYLE[key].fullmatch(value):
            style[key] = value
    return style, file.content[found.end():].lstrip("\n")
