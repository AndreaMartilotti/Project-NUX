import { Boxes, MessageSquare, Plus, Search, Trash2, UserRound } from "lucide-react";
import { useState } from "react";
import type { Chat, Nux } from "../state";
import { Confirm } from "../ui";

const TABS = [["models", "Modelli", Boxes], ["profile", "Profilo", UserRound]] as const;

export function Sidebar({ nux }: { nux: Nux }) {
  const [filter, setFilter] = useState("");
  const [doomed, setDoomed] = useState<Chat | null>(null);
  // una chat ancora vuota non ha niente da perdere
  const remove = (chat: Chat) => (chat.messages.length ? setDoomed(chat) : nux.deleteChat(chat.id));
  const shown = nux.chats.filter((chat) => chat.title.toLowerCase().includes(filter.toLowerCase()));
  return (
    <aside className="sidebar">
      <button className="new-chat" onClick={nux.newChat}><Plus size={16} /> Nuova chat</button>
      <label className="search"><Search size={14} />
        <input placeholder="Cerca nelle chat" value={filter} onChange={(e) => setFilter(e.target.value)} /></label>
      <nav>
        {shown.map((chat) => (
          <div key={chat.id} className={nux.view === "chat" && chat.id === nux.chatId ? "chat-row active" : "chat-row"}>
            <button onClick={() => nux.openChat(chat.id)}>
              <MessageSquare size={16} /><span>{chat.title}</span>
              {chat.id === nux.answering && <i className="dot live" role="img" aria-label="Sta rispondendo" />}</button>
            <button className="icon delete" aria-label={`Elimina ${chat.title}`}
                    onClick={() => remove(chat)}><Trash2 size={14} /></button>
          </div>
        ))}
      </nav>
      <div className="tabs">
        {TABS.map(([view, label, Icon]) => (
          <button key={view} className={nux.view === view ? "tab active" : "tab"} aria-current={nux.view === view ? "page" : undefined}
                  onClick={() => nux.setView(view)}><Icon size={16} /> {label}</button>
        ))}
      </div>
      <footer>Per ora le chat restano solo finché l'app è aperta.</footer>
      {doomed && <Confirm title="Eliminare la chat?" action="Elimina" close={() => setDoomed(null)}
                          confirm={() => nux.deleteChat(doomed.id)}>
        «{doomed.title}» verrà eliminata e non potrai recuperarla.</Confirm>}
    </aside>
  );
}
