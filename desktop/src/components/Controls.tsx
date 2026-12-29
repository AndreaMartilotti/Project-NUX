import { LENGTH, type Nux, THINKING } from "../state";
import { Segmented } from "../ui";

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
