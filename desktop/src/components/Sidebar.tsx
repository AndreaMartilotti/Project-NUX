import { Boxes, MessageSquare, Pencil, Plus, Search, Trash2, UserRound } from "lucide-react";
import { useRef, useState } from "react";
import type { Chat, Nux } from "../state";
import { Confirm } from "../ui";

const TABS = [["models", "Modelli", Boxes], ["profile", "Profilo", UserRound]] as const;

export function Sidebar({ nux }: { nux: Nux }) {
  const [filter, setFilter] = useState("");
  const [editing, setEditing] = useState<number | null>(null);
  const [doomed, setDoomed] = useState<Chat | null>(null);
  // una chat ancora vuota non ha niente da perdere
  const remove = (chat: Chat) => (chat.messages?.length !== 0 ? setDoomed(chat) : nux.deleteChat(chat.id));
  const shown = nux.chats.filter((chat) => chat.title.toLowerCase().includes(filter.toLowerCase()));
  return (
    <aside className="sidebar">
      <button className="new-chat" onClick={nux.newChat}><Plus size={16} /> Nuova chat</button>
      <label className="search"><Search size={14} />
        <input placeholder="Cerca nelle chat" value={filter} onChange={(e) => setFilter(e.target.value)} /></label>
      <nav>
        {shown.map((chat) => (
          <div key={chat.id} className={nux.view === "chat" && chat.id === nux.chatId ? "chat-row active" : "chat-row"}>
            {editing === chat.id ? <Rename chat={chat} close={() => setEditing(null)} rename={nux.renameChat} /> : <>
            <button onClick={() => nux.openChat(chat.id)}>
              <MessageSquare size={16} /><span>{chat.title}</span>
              {chat.id === nux.answering && <i className="dot live" role="img" aria-label="Sta rispondendo" />}</button>
            {chat.messages?.length !== 0 && (
              <button className="icon delete" aria-label={`Rinomina ${chat.title}`}
                      onClick={() => setEditing(chat.id)}><Pencil size={14} /></button>)}
            <button className="icon delete" aria-label={`Elimina ${chat.title}`}
                    onClick={() => remove(chat)}><Trash2 size={14} /></button></>}
          </div>
        ))}
        {!nux.connected && !nux.crash && <p className="muted loading" role="status">Carico le chat salvate…</p>}
      </nav>
      <div className="tabs">
        {TABS.map(([view, label, Icon]) => (
          <button key={view} className={nux.view === view ? "tab active" : "tab"} aria-current={nux.view === view ? "page" : undefined}
                  onClick={() => nux.setView(view)}><Icon size={16} /> {label}</button>
        ))}
      </div>
      <footer>Le chat restano salvate su questo PC.</footer>
      {doomed && <Confirm title="Eliminare la chat?" action="Elimina" close={() => setDoomed(null)}
                          confirm={() => nux.deleteChat(doomed.id)}>
        «{doomed.title}» verrà eliminata e non potrai recuperarla.</Confirm>}
    </aside>
  );
}

/** Il titolo da modificare: Invio o un clic fuori lo salvano, Esc lo lascia com'era. */
function Rename({ chat, close, rename }: { chat: Chat; close: () => void; rename: Nux["renameChat"] }) {
  const cancelled = useRef(false);
  return (
    <input className="rename" autoFocus defaultValue={chat.title} maxLength={60} aria-label="Nuovo titolo"
           onFocus={(e) => e.target.select()}
           onKeyDown={(e) => {
             if (e.key === "Escape") cancelled.current = true;
             if (e.key === "Escape" || e.key === "Enter") e.currentTarget.blur();
           }}
           onBlur={(e) => {
             const title = e.target.value.trim();
             if (!cancelled.current && title && title !== chat.title) rename(chat.id, title);
             close();
           }} />
  );
}
