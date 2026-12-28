import { AlignLeft, ArrowUp, Bot, ChevronDown, Lightbulb, Sparkles, Square } from "lucide-react";
import { memo, useLayoutEffect, useRef, useState } from "react";
import { type Answer, LENGTH, type Message, type Nux, THINKING } from "../state";
import { ChipMenu, useNow } from "../ui";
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
  const onScroll = () => {
    const el = scroller.current!;
    follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
  };
  return (
    <main className="chat">
      <div className="messages" ref={scroller} onScroll={onScroll}>
        <div className="thread">
          {nux.messages.length === 0 && (
            <div className="empty">
              <h2>{nux.model ? `Nuova chat con ${nux.model}` : "Nessun modello"}</h2>
              <p>{nux.model ? "Puoi cambiare modello in alto, anche a metà conversazione."
                            : "Installane uno dalla scheda Modelli, a sinistra."}</p>
            </div>
          )}
          {nux.messages.map((message, i) => <Bubble key={i} message={message} />)}
        </div>
      </div>
      <Composer nux={nux} />
    </main>
  );
}

const Bubble = memo(({ message }: { message: Message }) => {
  const [open, setOpen] = useState(false);
  if (message.role === "user") return <div className="question">{message.body}</div>;
  return (
    <article className="answer">
      <div className="avatar"><Bot size={16} /></div>
      <div>
        {message.thought && (
          <section className="thought">
            <button aria-expanded={open} onClick={() => setOpen(!open)}>
              <Sparkles size={14} className="accent" /> Ragionamento
              <ChevronDown size={16} className={open ? "chevron open" : "chevron"} /></button>
            {open && <p>{message.thought}</p>}
          </section>
        )}
        {message.body && <Markdown text={message.body} />}
        {!message.body && !message.done && <Waiting answer={message} />}
        {message.notice && <Markdown text={message.notice.trim()} />}
        {message.error && <p className="error" role="alert">Errore: {message.error}</p>}
        <div className="info"><span className="tag">{message.model}</span> {message.info}</div>
      </div>
    </article>
  );
});

function Waiting({ answer }: { answer: Answer }) {
  const seconds = Math.max(0, Math.floor((useNow() - (answer.thoughtAt || answer.sentAt)) / 1000));
  const time = seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
  return <p className="muted waiting">{answer.thoughtAt ? "Sta ragionando" : "Attendo il modello"}, {time}</p>;
}

function Composer({ nux }: { nux: Nux }) {
  const text = nux.draft;
  const ready = nux.answering === null && !nux.crash && nux.model && text.trim();
  const send = () => {
    if (!ready) return;
    nux.send(text.trim());
  };
  return (
    <div className="composer">
      <div className="input">
        <textarea autoFocus value={text} placeholder="Scrivi un messaggio (Invio per inviare)"
                  onChange={(e) => nux.setDraft(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
        <div className="input-bar">
          <ChipMenu label="Ragionamento" icon={<Lightbulb size={12} />} options={THINKING}
                    value={nux.thinking} onChange={nux.setThinking} />
          <ChipMenu label="Risposta" icon={<AlignLeft size={12} />} options={LENGTH}
                    value={nux.length} onChange={nux.setLength} />
          {nux.answering !== null && nux.answering !== nux.chatId && (
            <small role="status">Un'altra chat sta rispondendo</small>)}
          {nux.answering === nux.chatId
            ? <button className="round stop" onClick={nux.stop} aria-label="Ferma"><Square size={14} /></button>
            : <button className="round" onClick={send} disabled={!ready} aria-label="Invia"><ArrowUp size={18} /></button>}
        </div>
      </div>
    </div>
  );
}
