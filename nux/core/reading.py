"""Divide i documenti lunghi, per leggerli a blocchi o cercarci dentro."""
import re
from collections import Counter
from math import log

from nux.core.attachments import CHARS_PER_TOKEN, text_tokens

_PAGE = re.compile(r"\[(Pagina|Slide) (\d+)\]")
_PIECE = 1500  # caratteri di un pezzo, se il testo non ha pagine
_WORD = re.compile(r"\w{3,}")


def parts(text):
    """Le pagine del documento, oppure pezzi di testo di pochi paragrafi."""
    if _PAGE.match(text):
        return re.split(r"\n\n(?=\[(?:Pagina|Slide) \d+\]\n)", text)
    found = [""]
    for line in text.splitlines(keepends=True):
        if len(found[-1]) + len(line) > _PIECE and found[-1]:
            found.append("")
        found[-1] += line
    return found


def blocks(text, tokens):
    """Tutto il testo, in blocchi di al massimo tokens token."""
    size, found = tokens * CHARS_PER_TOKEN, [""]
    for part in parts(text):
        header = _PAGE.match(part)
        while part:
            piece, part = part[:size], part[size:]
            if part and header:  # una pagina enorme continua nel blocco dopo
                part = f"{header[0]}\n{part}"
                if len(piece) <= len(header[0]) + 1:
                    raise ValueError("lo spazio per leggere il documento è troppo poco")
            if found[-1] and len(found[-1]) + len(piece) + 2 > size:
                found.append("")
            found[-1] += ("\n\n" if found[-1] and header else "") + piece
    return found


def label(block):
    """Le pagine di un blocco, come "pagine 1-28"."""
    pages = _PAGE.findall(block)
    if not pages:
        return ""
    first, last = pages[0][1], pages[-1][1]
    one, many = {"Pagina": ("pagina", "pagine"), "Slide": ("slide", "slide")}[
        pages[0][0]]
    return f"{one} {first}" if first == last else f"{many} {first}-{last}"


def relevant(text, question, tokens):
    """Le parti più vicine alla domanda, nell'ordine del documento."""
    found = parts(text)
    asked = {int(n) for n in re.findall(
        r"(?:pagin[ae]|slide|pag\.|p\.)\s*(\d+)", question, re.I)}
    words = {word.lower()[:7] for word in _WORD.findall(question)}
    counts = [Counter(w.lower()[:7] for w in _WORD.findall(part)) for part in found]
    average = sum(map(len, found)) / len(found) or 1

    def score(index):
        page = _PAGE.match(found[index])
        if page and int(page[2]) in asked:
            return float("inf")
        total = 0
        for word in words:
            number = counts[index][word]
            if number:
                rare = log(1 + len(found) / sum(word in count for count in counts))
                total += rare * number * 2.2 / (
                    number + .3 + .9 * len(found[index]) / average)
        return total

    kept, scores = [], [score(i) for i in range(len(found))]
    for index in sorted(range(len(found)), key=lambda i: -scores[i]):
        need = text_tokens(found[index]) + 1
        if need <= tokens:
            kept.append(index)
            tokens -= need
    return "\n\n".join(found[i] for i in sorted(kept))
