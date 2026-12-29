"""Unico punto del progetto che cerca modelli su Hugging Face.

httpx si importa solo quando serve, per non rallentare l'avvio.
"""
import re

HUB = "https://huggingface.co"
LIMIT = 30
TIMEOUT = 15
HEADERS = {"User-Agent": "nux"}
# Versioni compresse più usate, che Ollama riconosce per nome
COMMON = ("Q3_K_M", "Q4_K_M", "Q5_K_M", "Q6_K", "Q8_0")
CHAT_TYPES = (None, "text-generation", "image-text-to-text", "any-to-any")

_QUANT = re.compile(r"[-._]((?:UD-)?(?:I?Q\d\w*|MXFP4|BF16|F16|F32))\.gguf$", re.I)
# File che accompagnano un modello, o parti di un modello diviso: Ollama
# non installa i modelli divisi
_EXTRA = re.compile(r"/|mmproj|imatrix|dflash|draft|^mtp-|^eagle|-of-\d+\.gguf$",
                    re.I)

_NAME = re.compile(r"(?:hf\.co|huggingface\.co)/([^:]+)(?::(.+))?$")

# Modelli del catalogo di Ollama, che hanno già il formato di chat giusto
RECOMMENDED = [
    {"name": "qwen3.5:4b", "size": 3_300_000_000, "about": "Leggero e veloce"},
    {"name": "qwen3.5:9b", "size": 6_600_000_000, "about": "Buono per tutto"},
    {"name": "gemma4:12b", "size": 8_000_000_000, "about": "Di Google, legge anche le immagini"},
    {"name": "ministral-3:14b", "size": 9_100_000_000, "about": "Di Mistral, legge anche le immagini"},
    {"name": "gpt-oss:20b", "size": 14_000_000_000, "about": "Di OpenAI, con livelli di ragionamento"},
]


def _get(path, **params):
    import httpx
    response = httpx.get(HUB + path, params=params, timeout=TIMEOUT,
                         headers=HEADERS)
    response.raise_for_status()
    return response.json()


def _models(files):
    """I file che contengono un modello intero."""
    return [f for f in files if f["rfilename"].lower().endswith(".gguf")
            and not _EXTRA.search(f["rfilename"])]


def _license(tags):
    return next((t.removeprefix("license:") for t in tags
                 if t.startswith("license:")), "")


def search(text):
    """I modelli di chat installabili, dal più scaricato."""
    found = _get("/api/models", **{
        "search": text, "filter": "gguf", "sort": "downloads", "limit": LIMIT,
        "expand[]": ["siblings", "gated", "downloads", "tags", "pipeline_tag"]})
    return [{"id": m["id"], "downloads": m.get("downloads", 0),
             "license": _license(m.get("tags", [])),
             "gated": bool(m.get("gated"))}
            for m in found if m.get("pipeline_tag") in CHAT_TYPES
            and _models(m.get("siblings", []))]


def versions(model):
    """Le versioni di un modello, dalla più leggera, e se Ollama ha il formato
    di chat."""
    files = _get(f"/api/models/{model}", blobs="true")["siblings"]
    # il file per leggere le immagini si scarica insieme al modello
    vision = min((f["size"] for f in files if "mmproj" in f["rfilename"].lower()),
                 default=0)
    whole = _models(files)
    largest = max((f["size"] for f in whole), default=0)
    # un file minuscolo e senza versione nel nome è un componente aggiuntivo
    whole = [f for f in whole if _quant(f) or f["size"] > largest / 30]
    quants = [_quant(f) for f in whole]
    result = []
    for file, quant in zip(whole, quants):
        # il nome breve vale solo se indica un file solo
        known = quant.removeprefix("UD-") in COMMON and quants.count(quant) == 1
        tag = quant if known else file["rfilename"]
        result.append({"name": f"hf.co/{model}:{tag}", "common": known,
                       "label": quant or file["rfilename"],
                       "size": file["size"] + vision})
    result.sort(key=lambda v: v["size"])
    return result, bool(result) and _has_template(model, result[0]["name"])


def licenses(name):
    """Le licenze di un modello di Hugging Face, come coppie impronta e testo.

    Ollama 0.40 non riesce a scaricarle da solo: si ferma con l'errore
    "no Location header in response".
    """
    match = _NAME.match(name)
    if not match:
        return []
    model, tag = match[1], match[2] or "latest"
    return [(layer["digest"], _blob(model, layer["digest"]))
            for layer in _get(f"/v2/{model}/manifests/{tag}")["layers"]
            if layer["mediaType"].endswith(".license")]


def _blob(model, digest):
    import httpx
    response = httpx.get(f"{HUB}/v2/{model}/blobs/{digest}", timeout=TIMEOUT,
                         headers=HEADERS, follow_redirects=True)
    response.raise_for_status()
    return response.content


def _quant(file):
    match = _QUANT.search(file["rfilename"])
    return match[1].upper() if match else ""


def _has_template(model, name):
    import httpx
    tag = name.rpartition(":")[2]
    try:
        layers = _get(f"/v2/{model}/manifests/{tag}")["layers"]
    except httpx.HTTPError:
        return True  # nel dubbio non si mostra un avviso
    return any(layer["mediaType"].endswith(".template") for layer in layers)
