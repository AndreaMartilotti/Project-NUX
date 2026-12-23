"""Confronta i modelli: token/s, quota in GPU e risposte da valutare a mano."""
from pathlib import Path

import ollama

MODELS = ["qwen3.5:9b", "ministral-3:14b"]
QUESTIONS = [
    "Spiega in 5 righe che cos'è un grafo aciclico diretto.",
    "Un treno percorre 180 km in 1 ora e 30 minuti. Qual è la velocità media?",
    "Scrivi una funzione Python che rimuove i duplicati mantenendo l'ordine.",
    "Riassumi in una frase: la memoria resta, il modello cambia.",
    "Quanti giorni ci sono tra il 3 marzo e il 18 aprile dello stesso anno?",
]

report = []
for model in MODELS:
    speeds, answers, vram = [], [], "?"
    for question in QUESTIONS:
        r = ollama.generate(model=model, prompt=question, think=False,
                            options={"num_ctx": 8192})
        speeds.append(r.eval_count / (r.eval_duration / 1e9))
        answers.append(f"### {question}\n\n{r.response}\n")
    for m in ollama.ps().models:
        if m.model == model:
            vram = f"{m.size_vram / 1e9:.1f} GB su {m.size / 1e9:.1f} GB"
    summary = (f"{model}: {sum(speeds) / len(speeds):.1f} token/s, "
               f"in VRAM {vram}")
    print(summary)
    report.append(f"## {summary}\n\n" + "\n".join(answers))
    ollama.generate(model=model, keep_alive=0)

Path("benchmark.md").write_text("\n".join(report), encoding="utf-8")
print("Risposte salvate in benchmark.md")
