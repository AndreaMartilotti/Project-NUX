import { useEffect, useState } from "react";
import { Chat } from "./components/Chat";
import { Controls } from "./components/Controls";
import { Models } from "./components/Models";
import { Preview } from "./components/Preview";
import { Profile } from "./components/Profile";
import { Sidebar } from "./components/Sidebar";
import { TopBar } from "./components/TopBar";
import { useNux } from "./state";
import { useDismiss, useMedia } from "./ui";

export function App() {
  const nux = useNux();
  // con poco spazio i controlli si aprono sopra la chat, invece di stringerla
  const wide = useMedia("(min-width: 1200px)");
  const [column, setColumn] = useState(true);
  const [drawer, setDrawer] = useState(false);
  const panel = useDismiss<HTMLDivElement>(drawer, () => setDrawer(false));
  useEffect(() => { if (wide) setDrawer(false); }, [wide]);
  const open = wide ? column : drawer;
  const chatting = nux.view === "chat";
  const shown = nux.preview === null ? null : nux.messages[nux.preview];
  const preview = chatting && shown?.role === "assistant" && shown.work ? { ...shown, work: shown.work } : null;
  // l'anteprima prende il posto dei controlli: il loro pulsante li riporta
  const toggle = () => {
    if (preview) nux.closePreview();
    if (wide) setColumn(preview ? true : !column); else setDrawer(preview ? true : !drawer);
  };
  return (
    <div className="app">
      <TopBar nux={nux} controls={open && !preview} toggleControls={toggle} />
      {nux.crash ? (
        <div className="banner" role="alert">
          <span>Il nucleo di Nux si è fermato: {nux.crash}.</span>
          <button className="secondary" onClick={nux.restart}>Riavvia</button>
        </div>
      ) : nux.offline && <div className="banner" role="status">{nux.offline}</div>}
      {nux.notice.text && (
        <div className={nux.notice.error ? "banner" : "banner done"} role={nux.notice.error ? "alert" : "status"}>
          <span>{nux.notice.text}</span>
          <button className="secondary" onClick={nux.dismissNotice}>Chiudi</button>
        </div>
      )}
      <div className="columns">
        <Sidebar nux={nux} />
        {chatting ? <Chat key={nux.chatId} nux={nux} /> 
          : nux.view === "models" ? <Models nux={nux} /> : <Profile nux={nux} />}
        {preview && <div className={wide ? "preview" : "preview drawer"}><Preview key={nux.preview} nux={nux} answer={preview} /></div>}
        {chatting && open && !preview && <div ref={panel} className={wide ? "controls" : "controls drawer"}><Controls nux={nux} /></div>}
      </div>
    </div>
  );
}
