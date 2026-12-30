import { ArrowUp, ChevronDown, Nut, Paperclip, Square, X } from "lucide-react";
import { type ClipboardEvent, memo, useEffect, useLayoutEffect, useRef, useState } from "react";
import { type Answer, CREATE, LENGTH, type Message, type Nux, shortName, THINKING } from "../state";
import type { CreateKind } from "../core";
import { ChipMenu, useNow } from "../ui";
import { onFileDrag } from "../core";
import { FileCard } from "./FileCard";
import { WorkCard } from "./Preview";
import { Markdown } from "./Markdown";

export function Chat({ nux }: { nux: Nux }) {
  const scroller = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  // una nuova domanda riporta in fondo anche chi stava rileggendo
  const answering = nux.answering === nux.chatId;
  useLayoutEffect(() => { if (answering) follow.current = true; }, [answering]);
  useLayoutEffect(() => {
    const el = scroller.current!;
    if (follow.current) el.scrollTop = el.scrollHeight;
  }, [nux.messages]);
  const fresh = !nux.loading && nux.messages.length === 0;
  const onScroll = () => {
    const el = scroller.current!;
    follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
  };
  const [dragging, setDragging] = useState(false);
  const attach = useRef(nux.attach);
  useEffect(() => { attach.current = nux.attach; });
  useEffect(() => onFileDrag(setDragging, (paths) => attach.current(paths.map((path) => ({ path })))), []);
  return (
    <main className={fresh ? "chat fresh" : "chat"}>
      {dragging && <div className="drop"><Paperclip size={20} /> Rilascia per allegare</div>}
      <div className="messages" ref={scroller} onScroll={onScroll}>
        <div className="thread">
          {fresh && <Welcome nux={nux} />}
          {nux.messages.map((message, i) => <Bubble key={i} message={message} index={i} open={nux.openPreview} opened={nux.preview === i} />)}
        </div>
      </div>
      <Composer nux={nux} />
    </main>
  );
}

/** Il saluto di una chat vuota: il campo di testo gli sta subito sotto, al centro. */
function Welcome({ nux }: { nux: Nux }) {
  // all'avvio l'elenco dei modelli arriva un attimo dopo: l'avviso aspetta, per non comparire a vuoto
  const [late, setLate] = useState(false);
  useEffect(() => { const timer = setTimeout(() => setLate(true), 1500); return () => clearTimeout(timer); }, []);
  const [hour] = useState(() => new Date().getHours());
  const greeting = hour >= 5 && hour < 13 ? "Buongiorno" : hour >= 13 && hour < 18 ? "Buon pomeriggio" : "Buonasera";
  const name = nux.profile?.name.trim();
  // il saluto compare quando si sa se c'è un nome, così non cambia sotto gli occhi
  const ready = nux.profile || nux.crash;
  return (
    <div className={ready ? "welcome" : "welcome reserved"}>
      <Nut size={44} strokeWidth={1.5} className="accent" aria-hidden />
      <h1>{name ? `${greeting}, ${name}` : greeting}</h1>
      {late && !nux.model && !nux.offline && !nux.crash && <p>Per cominciare installa un modello dalla scheda Modelli, a sinistra.</p>}
    </div>
  );
}

type BubbleProps = { message: Message; index: number; open: (index: number) => void; opened: boolean };

const Bubble = memo(({ message, index, open: openWork, opened }: BubbleProps) => {
  const [open, setOpen] = useState(false);
  if (message.role === "user") return (
    <div className="asked">
      {message.files.length > 0 && <ul className="files" aria-label="File allegati">
        {message.files.map((file, i) => <FileCard key={i} file={file} />)}</ul>}
      <div className="question">{message.body}</div>
    </div>
  );
  return (
    <article className="answer">
      {message.thought && (
        <section className="thought">
          <button aria-expanded={open} onClick={() => setOpen(!open)}>
            Ragionamento
            <ChevronDown size={16} className={open ? "chevron open" : "chevron"} /></button>
          {open && <p>{message.thought}</p>}
        </section>
      )}
      {message.body && <Markdown text={message.body} />}
      {message.work && <WorkCard work={message.work} done={message.done} opened={opened} open={() => openWork(index)} />}
      {!message.body && !message.work?.content && !message.done && <Waiting answer={message} />}
      {message.notice && <Markdown text={message.notice.trim()} />}
      {message.error && <p className="error" role="alert">Errore: {message.error}</p>}
      <div className="info"><span className="tag">{shortName(message.model)}</span> {message.info}</div>
    </article>
  );
});

function Waiting({ answer }: { answer: Answer }) {
  const seconds = Math.max(0, Math.floor((useNow() - (answer.thoughtAt || answer.sentAt)) / 1000));
  const time = seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
  return <p className="muted waiting">{answer.progress || (answer.thoughtAt ? "Sta ragionando" : "Attendo il modello")}, {time}</p>;
}

const CREATE_MENU: Record<CreateKind | "", string> = { "": "Solo chat", ...CREATE };
const PROMPTS: Record<CreateKind, string> = {
  document: "Descrivi il documento da creare", table: "Descrivi la tabella da creare",
  code: "Descrivi il codice da creare e in quale linguaggio", page: "Descrivi la pagina web da creare",
};
const NAMES: Record<CreateKind, string> = { document: "un documento", table: "una tabella", code: "un file di codice", page: "una pagina web" };

/** Il messaggio sembra chiedere un file: Nux lo crea solo dopo una conferma. */
function Suggestion({ nux, send }: { nux: Nux; send: (create: CreateKind | "none", from?: number) => void }) {
  const kind = nux.suggested as CreateKind;
  const current = nux.current(kind);
  return (
    <div className="suggestion" role="group" aria-label="Creare un file?">
      <p role="status">{current ? `Vuoi modificare ${current.name}?` : `Vuoi che crei ${NAMES[kind]}?`}</p>
      {current && <button className="secondary" onClick={() => send(kind, current.id)}>Modifica</button>}
      <button className="secondary" onClick={() => send(kind)}>{current ? "Crea un file nuovo" : "Crea il file"}</button>
      <button className="secondary" onClick={() => send("none")}>Rispondi in chat</button>
    </div>
  );
}

/** I byte di un file incollato, in base64. */
const encode = (file: File) => new Promise<string>((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve((reader.result as string).split(",")[1] ?? "");
  reader.onerror = () => reject(reader.error);
  reader.readAsDataURL(file);
});

function Composer({ nux }: { nux: Nux }) {
  const text = nux.draft;
  const target = nux.messages.find((message): message is Answer => message.role === "assistant" && !!nux.from && message.work?.id === nux.from)?.work;
  const ready = nux.answering === null && !nux.loading && !nux.crash && nux.model && nux.filesReady && text.trim();
  const field = useRef<HTMLTextAreaElement>(null);
  const paste = async (event: ClipboardEvent) => {
    const files = [...event.clipboardData.files];
    // Word ed Excel copiano il testo insieme a una sua immagine: vale il testo
    if (!files.length || event.clipboardData.types.includes("text/plain")) return;
    event.preventDefault();
    const images = files.filter((file) => file.type.startsWith("image/"));
    if (images.length < files.length) nux.warn("Si possono incollare solo immagini: per gli altri file usa la graffetta o trascinali qui.");
    try {
      nux.attach(await Promise.all(images.map(async (file) => (
        { name: file.name === "image.png" ? "Immagine incollata.png" : file.name, data: await encode(file) }))));
    } catch (reason) { nux.warn(`Non riesco a leggere l'immagine incollata: ${reason}`); }
  };
  const send = (create?: CreateKind | "none", from = 0) => {
    if (!ready) return;
    if (create) nux.send(text.trim(), create, from);
    else if (nux.suggested) nux.send(text.trim(), nux.suggested, nux.current(nux.suggested)?.id);
    else nux.send(text.trim());
  };
  return (
    <div className="composer">
      <div className="input">
        {nux.files.length > 0 && <ul className="files" aria-label="File da inviare">
          {nux.files.map((file) => <FileCard key={file.file} file={file} draft={file} blocked={nux.unreadable.includes(file)}
            remove={() => { nux.detach(file.file); field.current?.focus(); }} />)}</ul>}
        <FileWarnings nux={nux} />
        {nux.suggested && <Suggestion nux={nux} send={send} />}
        <textarea ref={field} autoFocus value={text} onPaste={paste}
                  placeholder={target ? "Che cosa vuoi cambiare?" : nux.create ? PROMPTS[nux.create] : nux.files.length ? "Scrivi che cosa vuoi sapere dei file" : "Scrivi un messaggio (Invio per inviare)"}
                  onChange={(e) => nux.setDraft(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
        <div className="input-bar">
          <button className="clip" onClick={nux.choose} aria-label="Allega file" title="Allega file: puoi anche trascinarli o incollare un'immagine"><Paperclip size={17} /></button>
          {target
            ? <button className="chip on target" onClick={() => { nux.setCreate(""); field.current?.focus(); }}
                      title={`Non modificare ${target.name}`} aria-label={`Modifica ${target.name}: annulla la scelta`}>
                <span>Modifica: {target.name}</span> <X size={12} /></button>
            : <ChipMenu label="Crea" options={CREATE_MENU} value={nux.create} onChange={(kind) => { nux.setCreate(kind); setTimeout(() => field.current?.focus()); }}
                        text={nux.create ? undefined : "Crea"} on={!!nux.create} />}
          <ChipMenu label="Ragionamento" options={THINKING}
                    value={nux.thinking} onChange={nux.setThinking} />
          <ChipMenu label="Risposta" options={LENGTH}
                    value={nux.length} onChange={nux.setLength} />
          {nux.answering !== null && nux.answering !== nux.chatId && (
            <small role="status">Un'altra chat sta rispondendo</small>)}
          {nux.answering === nux.chatId
            ? <button className="round stop" onClick={nux.stop} aria-label="Ferma"><Square size={14} /></button>
            : <button className="round" onClick={() => send()} disabled={!ready} aria-label="Invia"><ArrowUp size={18} /></button>}
        </div>
      </div>
    </div>
  );
}

/** Dice perché i file non si possono ancora inviare, oppure quanto spazio occupano. */
function FileWarnings({ nux }: { nux: Nux }) {
  return (
    <>
      {nux.unreadable.length > 0 && (
        <p className="file-warning" role="alert">
          {shortName(nux.model)} non legge le immagini. Scegli un altro modello oppure togli {nux.unreadable.map((file) => file.name).join(", ")}.</p>)}
      {nux.crowded && <p className="file-warning" role="alert">Le immagini sono troppe per {shortName(nux.model)}. Togline qualcuna per inviare.</p>}
      {nux.blocks && <p className="file-space">È molto testo: Nux lo legge tutto, a blocchi. Ci vorrà più tempo.</p>}
    </>
  );
}
