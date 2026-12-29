import { Download, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import type { Model } from "../core";
import { type Nux, shortName } from "../state";
import { bytes, Confirm } from "../ui";
import { Discover } from "./Discover";

const TABS = { installed: "Installati", discover: "Cerca" };

export function Models({ nux }: { nux: Nux }) {
  const [tab, setTab] = useState<keyof typeof TABS>(nux.search || !nux.models.length ? "discover" : "installed");
  const total = nux.models.reduce((sum, model) => sum + model.size, 0);
  return (
    <main className="page models">
      <div>
        <h2>Modelli</h2>
        <p className="muted">{nux.models.length
          ? `${nux.models.length === 1 ? "1 modello installato" : `${nux.models.length} modelli installati`}, ${bytes(total)} su disco`
          : "Nessun modello installato"}</p>
        <div className="segmented tabs" role="tablist">
          {(Object.keys(TABS) as (keyof typeof TABS)[]).map((key) => (
            <button key={key} role="tab" aria-selected={key === tab} onClick={() => setTab(key)}>{TABS[key]}</button>
          ))}
        </div>
        <p className="muted status" role="status">{nux.task.text}</p>
        {tab === "installed" ? <Installed nux={nux} /> : <Discover nux={nux} />}
      </div>
    </main>
  );
}

function Installed({ nux }: { nux: Nux }) {
  const [name, setName] = useState("");
  const [doomed, setDoomed] = useState<Model | null>(null);
  const install = (event: FormEvent) => {
    event.preventDefault();
    nux.install(name.trim());
    setName("");
  };
  const blocked = nux.task.active || !!nux.crash;
  return (
    <>
      <ul>
        {nux.models.map((model) => {
          const current = model.name === nux.model;
          const busy = current && nux.answering !== null;
          const used = nux.memory[model.name];
          return (
            <li key={model.name} className={current ? "current" : ""}>
              <div><strong title={model.name}>{shortName(model.name)}</strong>
                <small>{[model.parameters && `${model.parameters} parametri`, model.quantization !== "unknown" && model.quantization,
                          `${bytes(model.size)} su disco`, used && `${bytes(used)} in memoria`].filter(Boolean).join(", ")}</small></div>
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
      <form onSubmit={install}>
        <input placeholder="Installa per nome da Ollama, es. qwen3.5:9b" aria-label="Nome del modello da installare"
               value={name} onChange={(e) => setName(e.target.value)} />
        <button className="primary" disabled={blocked || !name.trim()}><Download size={16} /> Installa</button>
      </form>
      {doomed && (
        <Confirm title="Rimuovere il modello?" action="Rimuovi" close={() => setDoomed(null)}
                 confirm={() => nux.remove(doomed.name)}>
          {shortName(doomed.name)} verrà eliminato dal disco ({bytes(doomed.size)}). Per usarlo ancora dovrai riscaricarlo.</Confirm>
      )}
    </>
  );
}
