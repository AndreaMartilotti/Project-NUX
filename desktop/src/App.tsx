import { useEffect, useState } from "react";
import { Chat } from "./components/Chat";
import { Controls } from "./components/Controls";
import { Models } from "./components/Models";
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
  return (
    <div className="app">
      <TopBar nux={nux} controls={open} toggleControls={() => (wide ? setColumn(!column) : setDrawer(!drawer))} />
      {nux.crash ? (
        <div className="banner" role="alert">
          <span>Il nucleo di Nux si è fermato: {nux.crash}. Dopo il riavvio il modello non ricorda i messaggi già scritti.</span>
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
        {chatting && open && <div ref={panel} className={wide ? "controls" : "controls drawer"}><Controls nux={nux} /></div>}
      </div>
    </div>
  );
}
