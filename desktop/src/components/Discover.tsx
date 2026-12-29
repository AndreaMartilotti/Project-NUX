import { ChevronDown, Search } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import type { Fit, Found, Version } from "../core";
import type { Nux } from "../state";
import { bytes } from "../ui";

const FIT: Record<Fit, [string, string]> = {
  gpu: ["Va in GPU", "success"], slow: ["Lento, usa anche la RAM", "warning"],
  big: ["Troppo grande", "error"], unknown: ["", ""],
};

/** Ricerca di nuovi modelli: consigliati, poi i risultati di Hugging Face. */
export function Discover({ nux }: { nux: Nux }) {
  const [text, setText] = useState(nux.search?.text ?? "");
  const { search, recommended, loadRecommended } = nux;
  useEffect(() => { if (!recommended.length) loadRecommended(); }, []);
  const submit = (event: FormEvent) => { event.preventDefault(); nux.find(text.trim()); };
  const change = (value: string) => {
    setText(value);
    if (!value) nux.find("");  // campo svuotato: tornano i consigliati
  };
  return (
    <>
      <form onSubmit={submit}>
        <input type="search" placeholder="Cerca su Hugging Face, es. gemma" aria-label="Cerca un modello su Hugging Face"
               value={text} onChange={(e) => change(e.target.value)} />
        <button className="primary" disabled={!text.trim() || search?.loading || !!nux.crash}><Search size={16} /> Cerca</button>
      </form>
      {!search ? (
        <>
          <h3>Consigliati, dal catalogo di Ollama</h3>
          <ul>{recommended.map((model) => (
            <li key={model.name}><div><strong>{model.name}</strong><small>{model.about}. {need(model)}</small></div>
              <Install nux={nux} {...model} /></li>
          ))}</ul>
        </>
      ) : search.loading ? <p className="muted" role="status">Cerco «{search.text}»…</p>
        : search.error ? <p className="error" role="alert">{search.error}</p>
        : !search.models.length ? <p className="muted" role="status">Nessun modello installabile per «{search.text}».</p>
        : (
          <>
            <p className="muted note">Con i modelli di Hugging Face il ragionamento può non funzionare: se lo stesso modello è tra i consigliati, scegli quello.</p>
            <ul>{search.models.map((model) => <Result key={model.id} nux={nux} model={model} />)}</ul>
          </>
        )}
    </>
  );
}

const need = (model: { size: number; memory: number }) =>
  `${bytes(model.size)} da scaricare, circa ${bytes(model.memory)} di memoria`;

function Install({ nux, name, fit }: { nux: Nux; name: string; fit: Fit }) {
  const installed = nux.models.some((model) => model.name.toLowerCase() === name.toLowerCase());
  const [label, tone] = FIT[fit];
  return (
    <>
      {label && <span className={`fit ${tone}`}>{label}</span>}
      {installed ? <span className="tag">Installato</span>
        : <button className="secondary" disabled={nux.task.active || !!nux.crash} aria-label={`Installa ${name}`}
                  onClick={() => nux.install(name)}>Installa</button>}
    </>
  );
}

function Result({ nux, model }: { nux: Nux; model: Found }) {
  const [open, setOpen] = useState(false);
  const [author, name] = model.id.split("/");
  const toggle = () => {
    if (!open && !model.gated) nux.loadVersions(model.id);
    setOpen(!open);
  };
  return (
    <li className="found">
      <button aria-expanded={open} onClick={toggle}>
        <div><strong>{name}</strong>
          <small>{author}, {model.downloads.toLocaleString("it")} download, {model.license ? `licenza ${model.license}` : "licenza non indicata"}</small></div>
        <ChevronDown size={16} className={open ? "chevron open" : "chevron"} /></button>
      {open && <div className="versions">{model.gated
        ? <p className="muted">Per scaricarlo bisogna accettare le condizioni su Hugging Face: da Nux non si può ancora installare.</p>
        : <Versions nux={nux} id={model.id} />}</div>}
    </li>
  );
}

function Versions({ nux, id }: { nux: Nux; id: string }) {
  const [all, setAll] = useState(false);
  const found = nux.versions[id];
  if (!found || found === "loading") return <p className="muted" role="status">Leggo le versioni…</p>;
  if (found.error) return <p className="error" role="alert">{found.error}</p>;
  const common = found.versions.filter((version) => version.common);
  // le meno usate si mostrano subito solo se sono le uniche ad andare in GPU
  const fits = (versions: Version[]) => versions.some((version) => version.fit === "gpu");
  const main = common.length && (fits(common) || !fits(found.versions)) ? common : found.versions;
  const shown = all ? found.versions : main;
  const best = advised(common);
  return (
    <>
      {!found.template && <p className="warning note">Manca il formato di chat per Ollama: potrebbe rispondere male.</p>}
      <ul>{shown.map((version) => (
        <li key={version.name}><div><strong>{version.label}</strong>{version === best && <span className="accent"> consigliata</span>}
          <small>{need(version)}</small></div>
          <Install nux={nux} {...version} /></li>
      ))}</ul>
      {shown.length < found.versions.length && (
        <button className="more" onClick={() => setAll(true)}>Mostra tutte le {found.versions.length} versioni</button>)}
    </>
  );
}

/** Q4_K_M è il compromesso più usato; se non va in GPU, la più grande che ci va. */
const advised = (versions: Version[]) => {
  const fitting = versions.filter((version) => version.fit === "gpu");
  return fitting.find((version) => version.label.endsWith("Q4_K_M")) ?? fitting.at(-1);
};
