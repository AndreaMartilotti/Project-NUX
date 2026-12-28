import type { KeyboardEvent } from "react";
import { LENGTH, type Nux, THINKING } from "../state";

export function Controls({ nux }: { nux: Nux }) {
  return (
    <aside aria-label="Controlli">
      <section><h3>Ragionamento</h3>
        <Segmented label="Ragionamento" options={THINKING} value={nux.thinking} onChange={nux.setThinking} />
        {/* lo spazio resta occupato, così i pulsanti sotto non si spostano */}
        <small className={nux.approximate ? "" : "reserved"}>Livello indicativo per questo modello</small></section>
      <section><h3>Lunghezza della risposta</h3>
        <Segmented label="Lunghezza della risposta" options={LENGTH} value={nux.length} onChange={nux.setLength} /></section>
    </aside>
  );
}

type Props<T extends string> = { label: string; options: Record<T, string>; value: T; onChange: (value: T) => void };

function Segmented<T extends string>({ label, options, value, onChange }: Props<T>) {
  const keys = Object.keys(options) as T[];
  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = (keys.indexOf(value) + step + keys.length) % keys.length;
    onChange(keys[next]);
    (event.currentTarget.children[next] as HTMLElement).focus();
  };
  return (
    <div className="segmented" role="radiogroup" aria-label={label} onKeyDown={move}>
      {keys.map((key) => (
        <button key={key} role="radio" aria-checked={key === value} tabIndex={key === value ? 0 : -1} onClick={() => onChange(key)}>{options[key]}</button>
      ))}
    </div>
  );
}
