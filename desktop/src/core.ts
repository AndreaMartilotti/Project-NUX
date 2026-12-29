/** Unico punto dell'interfaccia che parla con il nucleo Python (nux/bridge.py). */
import { Channel, invoke } from "@tauri-apps/api/core";

export type Thinking = "off" | "low" | "medium" | "high";
export type Length = "short" | "standard" | "long";
export type Kind = "thought" | "body" | "notice" | "info" | "error";

/** size è in byte. */
export type Model = { name: string; size: number; parameters: string; quantization: string };

/** gpu: ci sta tutto. slow: serve anche la RAM. big: non ci sta. */
export type Fit = "gpu" | "slow" | "big" | "unknown";
/** size e memory sono in byte: memory è la stima di quella necessaria. */
type Installable = { name: string; size: number; memory: number; fit: Fit };
export type Recommended = Installable & { about: string };
export type Version = Installable & { label: string; common: boolean };
export type Found = { id: string; downloads: number; license: string; gated: boolean };

/** Dati personali, uguali per tutte le chat e tutti i modelli. */
export type Profile = { name: string; job: string; preferences: string };

/** Una domanda salvata, con la sua risposta. */
export type Turn = { model: string; question: string } & Record<Kind, string>;

export type Request =
  | { cmd: "connect" } | { cmd: "stop" } | { cmd: "recommended" }
  | ({ cmd: "profile" } & Profile)
  | { cmd: "wipe"; profile_too: boolean }
  | { cmd: "search"; text: string }
  | { cmd: "versions"; model: string }
  | { cmd: "open" | "forget"; chat: number }
  | { cmd: "rename"; chat: number; title: string }
  | { cmd: "pull" | "remove"; name: string }
  | { cmd: "note"; model: string; thinking: Thinking }
  | { cmd: "send"; chat: number; title: string; model: string; text: string; thinking: Thinking; length: Length };

export type CoreEvent =
  | { event: "models"; models: Model[] }
  | { event: "chats"; chats: { id: number; title: string }[] }
  | { event: "turns"; chat: number; turns: Turn[] }
  | { event: "unsaved"; text: string }
  | { event: "offline"; text: string }
  | { event: "note"; model: string; thinking: Thinking; approximate: boolean }
  | { event: "delta"; chat: number; kind: Kind; text: string }
  | { event: "done"; chat: number }
  | { event: "gpu"; model: string; memory: number; percent: number | null }
  | { event: "recommended"; models: Recommended[] }
  | { event: "results"; text: string; models: Found[]; error: string }
  | { event: "versions"; model: string; versions: Version[]; template: boolean; error: string }
  | ({ event: "profile"; error: string } & Profile)
  | { event: "profile_saved"; error: string }
  | { event: "wiped"; failed: string[] }
  | { event: "task"; text: string; active: boolean }
  | { event: "closed"; text: string };

/** Avvia il nucleo. Un nuovo collegamento sostituisce quello precedente. */
export async function connect(onEvent: (event: CoreEvent) => void): Promise<void> {
  const channel = new Channel<CoreEvent>();
  channel.onmessage = onEvent;
  await invoke("connect", { onEvent: channel });
  await request({ cmd: "connect" });
}

export const request = (message: Request) => invoke<void>("request", { message });

/** Esito della cancellazione delle tracce: failed elenca ciò che è rimasto. */
export type Report = { failed: string[]; theme: string | null };

/** Riavvia l'app cancellando i dati della finestra. */
export const wipeAndRestart = (report: Report) => invoke<void>("wipe_and_restart", { report });

/** L'esito della cancellazione, se l'app è appena ripartita per questo. */
export const takeReport = () => invoke<Report | null>("wiped");
