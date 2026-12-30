/** Pezzi condivisi: richiesta di conferma, chiusura dei menu, larghezza della finestra, orologio, scelte singole. */
import { Check, ChevronDown } from "lucide-react";
import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState, useSyncExternalStore } from "react";

/** Chiude un menu con Esc o con un clic fuori. I pulsanti che lo aprono da fuori hanno data-keep-open. */
export function useDismiss<T extends HTMLElement>(open: boolean, close: () => void) {
  const anchor = useRef<T>(null);
  const latest = useRef(close);
  useEffect(() => { latest.current = close; });
  useEffect(() => {
    if (!open) return;
    const click = (event: PointerEvent) => {
      const target = event.target as Element;
      if (!anchor.current?.contains(target) && !target.closest("[data-keep-open]")) latest.current();
    };
    const key = (event: globalThis.KeyboardEvent) => { if (event.key === "Escape") latest.current(); };
    window.addEventListener("pointerdown", click);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("pointerdown", click);
      window.removeEventListener("keydown", key);
    };
  }, [open]);
  return anchor;
}

/** Dimensione leggibile, con le unità decimali che usa anche Ollama. */
export function bytes(size: number): string {
  const [value, unit] = size >= 1e9 ? [size / 1e9, "GB"] : size >= 1e6 ? [size / 1e6, "MB"] : [Math.max(1, size / 1e3), "KB"];
  return `${value.toLocaleString("it", { maximumFractionDigits: unit === "GB" ? 1 : 0 })} ${unit}`;
}

export function useMedia(query: string): boolean {
  return useSyncExternalStore((changed) => {
    const media = matchMedia(query);
    media.addEventListener("change", changed);
    return () => media.removeEventListener("change", changed);
  }, () => matchMedia(query).matches);
}

/** L'ora attuale in millisecondi, aggiornata ogni secondo. */
export function useNow(): number {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return now;
}

type ChipProps<T extends string> = {
  label: string; options: Record<T, string>; value: T; onChange: (value: T) => void;
  /** Il testo dell'etichetta, se non è la scelta attuale. */
  text?: string; on?: boolean;
};

/** Etichetta che mostra la scelta attuale e apre un menu per cambiarla. */
export function ChipMenu<T extends string>({ label, options, value, onChange, text, on }: ChipProps<T>) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const close = () => {
    // il fuoco torna all'etichetta solo se era nel menu
    if (menu.current?.contains(document.activeElement)) button.current?.focus();
    setOpen(false);
  };
  const anchor = useDismiss<HTMLDivElement>(open, close);
  useEffect(() => {
    if (open) menu.current?.querySelector<HTMLElement>("[aria-checked=true]")?.focus();
  }, [open]);
  const move = (event: KeyboardEvent) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (event.key === "Tab") setOpen(false);
    if (!step) return;
    event.preventDefault();
    const items = [...menu.current!.querySelectorAll<HTMLElement>("[role=menuitemradio]")];
    items.at((items.indexOf(document.activeElement as HTMLElement) + step) % items.length)?.focus();
  };
  return (
    <div className="menu-anchor" ref={anchor}>
      <button ref={button} className={on ? "chip on" : "chip"} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        {text ?? `${label}: ${options[value].toLowerCase()}`} <ChevronDown size={12} /></button>
      {open && (
        <div ref={menu} className="menu up" role="menu" aria-label={label} onKeyDown={move}>
          {(Object.keys(options) as T[]).map((key) => (
            <button key={key} role="menuitemradio" aria-checked={key === value}
                    onClick={() => { onChange(key); close(); }}>
              {options[key]} {key === value && <Check size={16} className="accent" />}</button>
          ))}
        </div>
      )}
    </div>
  );
}

type ConfirmProps = { title: string; action: string; children: ReactNode; close: () => void; confirm: () => void };

/** Chiede conferma prima di eliminare qualcosa. */
export function Confirm({ title, action, children, close, confirm }: ConfirmProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  return (
    <dialog ref={dialog} aria-labelledby="confirm-title" onClose={close}
            onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
      <div>
        <h2 id="confirm-title">{title}</h2>
        <div className="text">{children}</div>
        <footer>
          <button className="secondary" autoFocus onClick={close}>Annulla</button>
          <button className="danger" onClick={() => { confirm(); close(); }}>{action}</button>
        </footer>
      </div>
    </dialog>
  );
}

type SegmentedProps<T extends string> = { label: string; options: Record<T, string>; value: T; onChange: (value: T) => void };

/** Scelta singola tra poche opzioni affiancate. */
export function Segmented<T extends string>({ label, options, value, onChange }: SegmentedProps<T>) {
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
