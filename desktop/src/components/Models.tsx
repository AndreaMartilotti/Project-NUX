import { Download, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import type { Model } from "../core";
import type { Nux } from "../state";
import { Confirm } from "../ui";

/** Dimensione leggibile, con le unità decimali che usa anche Ollama. */
const size = (bytes: number) => {
  const [value, unit] = bytes >= 1e9 ? [bytes / 1e9, "GB"] : [bytes / 1e6, "MB"];
  return `${value.toLocaleString("it", { maximumFractionDigits: unit === "GB" ? 1 : 0 })} ${unit}`;
};

export function Models({ nux }: { nux: Nux }) {
  const [name, setName] = useState("");
  const [doomed, setDoomed] = useState<Model | null>(null);
  const install = (event: FormEvent) => {
    event.preventDefault();
    nux.install(name.trim());
    setName("");
  };
  const total = nux.models.reduce((sum, model) => sum + model.size, 0);
  const blocked = nux.task.active || !!nux.crash;
  return (
    <main className="models">
      <div>
        <h2>Modelli</h2>
        <p className="muted">{nux.models.length
          ? `${nux.models.length === 1 ? "1 modello installato" : `${nux.models.length} modelli installati`}, ${size(total)} su disco`
          : "Nessun modello installato"}</p>
        <form onSubmit={install}>
          <input placeholder="Nome del modello, es. qwen3.5:9b" aria-label="Nome del modello da installare"
                 value={name} onChange={(e) => setName(e.target.value)} />
          <button className="primary" disabled={blocked || !name.trim()}><Download size={16} /> Installa</button>
        </form>
        <p className="muted status" role="status">{nux.task.text}</p>
        <ul>
          {nux.models.map((model) => {
            const current = model.name === nux.model;
            const busy = current && nux.answering !== null;
            return (
              <li key={model.name} className={current ? "current" : ""}>
                <div><strong>{model.name}</strong>
                  <small>{[model.parameters && `${model.parameters} parametri`, model.quantization, size(model.size)]
                    .filter(Boolean).join(", ")}</small></div>
                {current ? <span className="tag">In uso</span>
                  : <button className="secondary" disabled={nux.answering !== null} aria-label={`Usa ${model.name}`}
                            onClick={() => nux.setModel(model.name)}>Usa</button>}
                <button className="icon" disabled={blocked || busy} aria-label={`Rimuovi ${model.name}`}
                        title={busy ? "Sta rispondendo: aspetta o premi Ferma" : "Rimuovi"}
                        onClick={() => setDoomed(model)}><Trash2 size={16} /></button>
              </li>
            );
          })}
        </ul>
      </div>
      {doomed && (
        <Confirm title="Rimuovere il modello?" action="Rimuovi" close={() => setDoomed(null)}
                 confirm={() => nux.remove(doomed.name)}>
          {doomed.name} verrà eliminato dal disco ({size(doomed.size)}). Per usarlo ancora dovrai riscaricarlo.</Confirm>
      )}
    </main>
  );
}
