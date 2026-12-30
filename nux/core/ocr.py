"""Legge il testo dentro le immagini, sul PC e senza Internet."""
import logging
from functools import lru_cache

SURE = 0.6  # sotto questa sicurezza, di solito è un disegno e non testo


@lru_cache
def _engine():
    try:
        from rapidocr import RapidOCR
    except ImportError as e:  # su Windows, di solito mancano le librerie di Microsoft
        raise ImportError("per leggere le immagini serve Microsoft Visual C++ "
                          "Redistributable: https://aka.ms/vs/17/release/"
                          "vc_redist.x64.exe") from e
    engine = RapidOCR(params={"Global.log_level": "critical"})
    logging.getLogger("RapidOCR").setLevel(logging.CRITICAL)
    return engine


def read(picture):
    """Il testo di un'immagine PIL, una riga per riga trovata."""
    import numpy
    found = _engine()(numpy.asarray(picture.convert("RGB"))[:, :, ::-1])
    if found.txts is None:
        return ""
    return "\n".join(text for text, score in zip(found.txts, found.scores)
                     if score >= SURE)
