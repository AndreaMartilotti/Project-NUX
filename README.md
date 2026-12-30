# Progetto Nux
Assistente desktop per modelli locali (Ollama).

    uv sync
    uv run python scripts/benchmark.py

## App desktop

`desktop/` contiene l'interfaccia (React in una finestra Tauri). Avvia da sola
il nucleo Python e gli parla attraverso `nux/bridge.py`, un messaggio JSON per riga.

```
uv sync                    # ambiente Python, una volta sola
desktop\bin\nux.exe        # versione già compilata, da lasciare in questa cartella
```

Per modificare l'interfaccia servono Node.js e Rust, poi da `desktop/`:

```
npm install
npm run tauri dev
```

## Test

```
uv run python -m unittest discover -s tests -t .
```

## Versione da distribuire

```
powershell -ExecutionPolicy Bypass -File scripts\release.ps1
```

Crea in Download uno zip con l'app, Python e le librerie: chi lo scarica deve
installare solo Ollama. Usa `desktop\bin\nux.exe`, quindi va compilato prima.
