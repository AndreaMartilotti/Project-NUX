import { Pipette } from "lucide-react";
import { useEffect, useState } from "react";
import type { Nux } from "../state";
import { ACCENTS, BACKGROUNDS, useTheme } from "../theme";
import { Confirm, Segmented } from "../ui";

/** Chi sei, come vuoi le risposte e l'aspetto dell'app. */
export function Profile({ nux }: { nux: Nux }) {
  const { profile, editProfile, profileStatus: status, flushProfile } = nux;
  useEffect(() => flushProfile, [flushProfile]);  // uscendo dalla sezione si salva subito
  return (
    <main className="page">
      <div>
        <h2>Profilo</h2>
        <p className="muted">Nux lo tiene a mente in ogni chat, con qualsiasi modello. Resta sul tuo PC.</p>
        <fieldset disabled={!profile}>
          <div className="pair">
            <label>Nome
              <input id="profile-name" maxLength={60} autoComplete="off" value={profile?.name ?? ""}
                     onChange={(e) => editProfile({ name: e.target.value })} /></label>
            <label>Impiego
              <input id="profile-job" maxLength={100} autoComplete="off" placeholder="Es. sviluppatore Python"
                     value={profile?.job ?? ""} onChange={(e) => editProfile({ job: e.target.value })} /></label>
          </div>
          <label>Come vuoi le risposte
            <textarea id="profile-preferences" maxLength={1000} aria-describedby="profile-note"
                      placeholder="Es. vai dritto al punto, usa esempi in Python, spiegami i termini tecnici"
                      value={profile?.preferences ?? ""} onChange={(e) => editProfile({ preferences: e.target.value })} /></label>
          <small id="profile-note">Valgono dal prossimo messaggio e occupano un po' di spazio in ogni chat.
            La lunghezza scelta nella chat ha la precedenza.</small>
        </fieldset>
        <p className={status.error ? "error status" : "muted status"} role="status">{status.text}</p>
        <Appearance />
        <Rantu nux={nux} />
      </div>
    </main>
  );
}

function Appearance() {
  const [theme, change] = useTheme();
  const custom = !(theme.accent in ACCENTS);
  return (
    <section className="appearance">
      <h2>Aspetto</h2>
      <h3>Colore</h3>
      <div className="swatches">
        {Object.entries(ACCENTS).map(([color, name]) => (
          <button key={color} aria-label={name} title={name} aria-pressed={color === theme.accent}
                  style={{ background: color }} onClick={() => change({ accent: color })} />
        ))}
        <label className={custom ? "custom chosen" : "custom"} title="Un altro colore">
          <Pipette size={14} />
          <input type="color" aria-label="Un altro colore" value={theme.accent}
                 onChange={(e) => change({ accent: e.target.value })} /></label>
      </div>
      <h3>Sfondo</h3>
      <Segmented label="Sfondo" options={BACKGROUNDS} value={theme.background}
                 onChange={(background) => change({ background })} />
    </section>
  );
}

/** Cancella ogni traccia delle conversazioni. */
function Rantu({ nux }: { nux: Nux }) {
  const [asking, setAsking] = useState(false);
  const [profileToo, setProfileToo] = useState(false);
  return (
    <section className="appearance rantu">
      <h2>Rantu Button</h2>
      <p className="muted">Cancella dal PC le conversazioni e le loro tracce, compresi i log, poi riavvia Nux.
        {nux.task.active && " Aspetta la fine dell'operazione in corso sui modelli."}</p>
      <button className="danger" disabled={nux.wiping || nux.task.active || !!nux.crash}
              onClick={() => { setProfileToo(false); setAsking(true); }}>
        {nux.wiping ? "Cancello…" : "Rantu Button"}</button>
      {asking && (
        <Confirm title="Cancellare tutte le tracce?" action="Cancella tutto" close={() => setAsking(false)}
                 confirm={() => nux.wipe(profileToo)}>
          <p>Verranno cancellati tutte le chat, i dati salvati dalla finestra di Nux, i log e i file di errore di Nux e di
            Ollama. I modelli in uso usciranno dalla memoria e Nux si riavvierà. Non si può annullare.</p>
          <p>I log di Ollama riguardano anche gli altri programmi che lo usano. I modelli installati restano. Nux non può
            cancellare eventuali copie di backup, né escludere il recupero dal disco con programmi specializzati.</p>
          <label className="check"><input type="checkbox" checked={profileToo}
                                          onChange={(e) => setProfileToo(e.target.checked)} />
            Cancella anche nome, impiego e preferenze</label>
        </Confirm>
      )}
    </section>
  );
}
