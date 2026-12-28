import { Check, ChevronDown, Nut, PanelRight, Zap } from "lucide-react";
import { useState } from "react";
import type { Nux } from "../state";
import { useDismiss } from "../ui";

type Props = { nux: Nux; controls: boolean; toggleControls: () => void };

export function TopBar({ nux, controls, toggleControls }: Props) {
  return (
    <header className="topbar">
      <div className="logo"><Nut size={18} /></div>
      <strong>Nux</strong>
      <ModelMenu nux={nux} />
      {/* nella scheda Modelli l'avanzamento è già accanto al campo */}
      {nux.view === "chat" && nux.task.text && <span className="task" role="status">{nux.task.text}</span>}
      {nux.gpu !== null && (
        <div className={nux.gpu < 100 ? "telemetry warning" : "telemetry muted"} title="Quota del modello caricata nella memoria della GPU, dopo l'ultima risposta">
          <Zap size={14} /> GPU {nux.gpu}%{nux.gpu < 100 && ", il resto è in RAM: più lento"}
        </div>
      )}
      {nux.view === "chat" && (
        <button className="icon" data-keep-open onClick={toggleControls} aria-expanded={controls} aria-label="Controlli">
          <PanelRight size={18} /></button>
      )}
    </header>
  );
}

function ModelMenu({ nux }: { nux: Nux }) {
  const [open, setOpen] = useState(false);
  const anchor = useDismiss<HTMLDivElement>(open, () => setOpen(false));
  return (
    <div className="menu-anchor" ref={anchor}>
      <button className="pill" disabled={nux.answering !== null} aria-expanded={open} onClick={() => setOpen(!open)}>
        <i className={nux.model ? "dot ok" : "dot"} /> {nux.model || "Nessun modello"} <ChevronDown size={14} /></button>
      {open && (
        <div className="menu">
          <h3>Modelli installati</h3>
          {nux.models.map(({ name }) => (
            <button key={name} onClick={() => { nux.setModel(name); setOpen(false); }}>
              {name} {name === nux.model && <Check size={16} className="accent" />}
            </button>
          ))}
          <button className="manage" onClick={() => { nux.setView("models"); setOpen(false); }}>Gestisci modelli</button>
        </div>
      )}
    </div>
  );
}
