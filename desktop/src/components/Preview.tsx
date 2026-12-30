import { Code2, ExternalLink, FileText, FolderOpen, Globe, Pencil, Save, Table2, Undo2, X } from "lucide-react";
import { type CSSProperties, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CreateKind, DocumentStyle } from "../core";
import { type Answer, CREATE, type Nux, type Work } from "../state";
import { Segmented } from "../ui";
import { Markdown } from "./Markdown";

const ICONS: Record<CreateKind, typeof FileText> = { document: FileText, table: Table2, code: Code2, page: Globe };
const FORMATS: Record<string, string> = { docx: "Word", pdf: "PDF", md: "Markdown", xlsx: "Excel", csv: "CSV", html: "HTML" };
const MAX_ROWS = 300;  // oltre, l'anteprima rallenta: il file salvato è sempre intero

function status(work: Work, done: boolean): string {
  if (work.error) return work.error;
  if (work.undone) return "Modifica annullata";
  if (work.id) return CREATE[work.kind];
  return done ? "Interrotto: il file non è stato creato" : "Sto scrivendo…";
}

/** Il file in chat: un clic apre l'anteprima. */
export function WorkCard({ work, done, opened, open }: { work: Work; done: boolean; opened: boolean; open: () => void }) {
  const Icon = ICONS[work.kind];
  const failed = work.error || (done && !work.id);
  return (
    <button className={`file work${failed ? " failed" : ""}${opened ? " opened" : ""}`} aria-pressed={opened} onClick={open}>
      <span className="file-icon"><Icon size={18} /></span>
      <span><strong>{work.name || CREATE[work.kind]}</strong><small role="status">{status(work, done)}</small></span>
    </button>
  );
}

/** Le righe di un CSV, con campi tra virgolette. Il separatore è quello più usato nella prima riga. */
function parse(text: string): string[][] {
  const first = text.split("\n", 1)[0];
  const separator = [";", "\t", ","].reduce((best, item) => (first.split(item).length > first.split(best).length ? item : best));
  const rows: string[][] = [[""]];
  let quoted = false;
  for (let i = 0; i < text.length && rows.length <= MAX_ROWS + 2; i++) {
    const char = text[i], row = rows.at(-1)!;
    if (quoted && char === '"' && text[i + 1] === '"') { row[row.length - 1] += '"'; i++; }
    else if (char === '"' && (quoted || !row.at(-1))) quoted = !quoted;
    else if (!quoted && char === separator) row.push("");
    else if (!quoted && char === "\n") rows.push([""]);
    else if (quoted || char !== "\r") row[row.length - 1] += char;
  }
  return rows.filter((row) => row.some(Boolean));
}

function Table({ text }: { text: string }) {
  const [head = [], ...body] = useMemo(() => parse(text), [text]);
  return (
    <>
      <table className="sheet">
        <thead><tr>{head.map((cell, i) => <th key={i}>{cell}</th>)}</tr></thead>
        <tbody>{body.slice(0, MAX_ROWS).map((row, i) => <tr key={i}>{row.map((cell, j) => <td key={j}>{cell}</td>)}</tr>)}</tbody>
      </table>
      {body.length > MAX_ROWS && <p className="muted">L'anteprima mostra le prime {MAX_ROWS} righe. Il file salvato le contiene tutte.</p>}
    </>
  );
}

/** Il documento su un foglio bianco, con lo stesso aspetto che avrà in Word e PDF. */
function Paper({ text, style }: { text: string; style: DocumentStyle }) {
  const look = {
    ...(style.font && { "--paper-font": `"${style.font}"` }), ...(style.color && { "--paper-color": style.color }),
    ...(style.size && { "--paper-size": `${style.size}pt` }), ...(style.align && { "--paper-align": style.align }),
  } as CSSProperties;
  return <div className="paper" style={look}><Markdown text={text} /></div>;
}

/** Il pannello a destra: anteprima del file, salvataggio e modifiche. */
export function Preview({ nux, answer }: { nux: Nux; answer: Answer & { work: Work } }) {
  const { work, done } = answer;
  const [view, setView] = useState<"page" | "source">("page");
  const [chosen, setChosen] = useState("");
  const format = work.formats.includes(chosen) ? chosen : work.formats[0] ?? "";
  const saved = nux.exports[work.id];
  const page = work.kind === "page" && done && view === "page";
  const newer = nux.messages.some((message) => message.role === "assistant" && message.work && message.work.id
    && message.work.from === work.id && !message.work.undone);
  const busy = !!saved?.action;

  const body = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  useLayoutEffect(() => { if (!done && follow.current) body.current!.scrollTop = body.current!.scrollHeight; }, [work.content, done]);
  const { closePreview } = nux;
  useEffect(() => {
    const key = (event: KeyboardEvent) => { if (event.key === "Escape" && !document.querySelector(".menu, dialog")) closePreview(); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });

  const edit = () => {
    nux.setCreate(work.kind, work.id);
    // sopra la chat il pannello coprirebbe il campo di testo
    if (!matchMedia("(min-width: 1200px)").matches) closePreview();
    document.querySelector<HTMLElement>(".composer textarea")?.focus();
  };

  return (
    <aside className="preview-body" aria-label="Anteprima del file">
      <header>
        <div><h2 title={work.name}>{work.name || CREATE[work.kind]}</h2>
          <small className={work.error || (done && !work.id) ? "error" : "muted"} role="status">{status(work, done)}</small></div>
        {work.kind === "page" && done && (
          <Segmented label="Vista" options={{ page: "Pagina", source: "Codice" }} value={view} onChange={setView} />)}
        <button className="icon" onClick={closePreview} aria-label="Chiudi l'anteprima"><X size={18} /></button>
      </header>
      <div className={page ? "sheet-area page-area" : "sheet-area"} ref={body} tabIndex={0} onScroll={() => {
        const el = body.current!;
        follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
      }}>
        {/* sandbox vuoto: la pagina scritta dal modello non può eseguire script */}
        {page ? <iframe sandbox="" srcDoc={work.content} title={work.name} />
          : work.kind === "document" ? <Paper text={work.content} style={work.style} />
          : work.kind === "table" ? <Table text={work.content} />
          : <pre className="source"><code>{work.content}</code></pre>}
      </div>
      {!!work.id && !work.error && (
        <footer>
          {work.formats.length > 1 && (
            <Segmented label="Formato" options={Object.fromEntries(work.formats.map((item) => [item, FORMATS[item] ?? item.toUpperCase()]))}
                       value={format} onChange={setChosen} />)}
          <div className="actions">
            <button className="primary" disabled={busy} onClick={() => nux.exportFile(work, format, "save")}><Save size={15} /> Salva con nome</button>
            {work.kind !== "code" && (
              <button className="secondary" disabled={busy} onClick={() => nux.exportFile(work, format, "open")}><ExternalLink size={15} /> Apri</button>)}
            {!work.undone && !newer && <button className="secondary" disabled={nux.answering !== null} onClick={edit}><Pencil size={15} /> Modifica</button>}
            {!work.undone && !newer && work.from > 0 && (
              <button className="secondary" disabled={nux.answering !== null} onClick={() => nux.undo(work.id)}><Undo2 size={15} /> Torna al precedente</button>)}
          </div>
          {newer && <p className="muted">C'è una versione più recente di questo file nella chat.</p>}
          {saved?.action && <p className="muted" role="status">{saved.action === "save" ? "Salvo…" : "Apro…"}</p>}
          {saved?.error && <p className="error" role="alert">{saved.error}</p>}
          {saved?.path && !saved.error && (
            <p className="saved"><span role="status">Salvato in {saved.path}</span>
              <button className="secondary" onClick={() => nux.exportFile(work, saved.format, "show")}><FolderOpen size={15} /> Mostra nella cartella</button></p>)}
        </footer>
      )}
    </aside>
  );
}
