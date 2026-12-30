/** Unico punto dell'interfaccia che parla con il nucleo Python (nux/bridge.py). */
import { Channel, invoke } from "@tauri-apps/api/core";
import { getCurrentWebview } from "@tauri-apps/api/webview";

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

/** scan è un PDF fatto di sole immagini. */
export type FileKind = "text" | "image" | "video" | "scan";
/** Un file di un messaggio. size è in byte, preview è un'immagine piccola oppure "". */
export type SentFile = { name: string; kind: FileKind; size: number; note: string; preview: string };
/** Da dove arriva un file: un percorso, oppure i byte in base64 di un'immagine incollata. */
export type Source = { path: string } | { name: string; data: string };

export type CreateKind = "document" | "table" | "code" | "page";
/** Un file scritto dal modello. Ogni modifica ne crea uno nuovo: from è il precedente, oppure 0. */
type Created = { id: number; kind: CreateKind; name: string; from: number; formats: string[]; style: DocumentStyle };
/** L'aspetto chiesto dall'utente per un documento: color è dei titoli, size è in punti. */
export type DocumentStyle = { font?: string; color?: string; size?: string; align?: "left" | "center" | "justify" };
export type CreatedFile = Created & { content: string; undone: boolean };

/** Una domanda salvata, con la sua risposta. */
export type Turn = { model: string; question: string; files: SentFile[]; created: CreatedFile | null } & Record<Kind, string>;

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
  | { cmd: "undo"; chat: number; id: number }
  | { cmd: "export"; id: number; format: string; action: "open" | "show" }
  | { cmd: "export"; id: number; format: string; action: "save"; path: string }
  | ({ cmd: "attach"; file: number } & Source) | { cmd: "detach"; file: number }
  | { cmd: "send"; chat: number; title: string; model: string; text: string; files: number[];
      create: CreateKind | "" | "none"; from: number; thinking: Thinking; length: Length };

export type CoreEvent =
  | { event: "models"; models: Model[] }
  | { event: "chats"; chats: { id: number; title: string }[] }
  | { event: "turns"; chat: number; turns: Turn[] }
  | { event: "unsaved"; text: string }
  | { event: "offline"; text: string }
  | { event: "note"; model: string; thinking: Thinking; approximate: boolean; images: boolean; space: number }
  | { event: "reading"; file: number; text: string }
  | { event: "progress"; chat: number; text: string }
  | ({ event: "attached"; file: number; tokens: number; error: string } & SentFile)
  | { event: "delta"; chat: number; kind: Kind | "file"; text: string }
  | ({ event: "created"; chat: number; error: string } & Created)
  | { event: "undone"; chat: number; id: number; error: string }
  | { event: "suggest"; chat: number; kind: CreateKind }
  | { event: "exported"; id: number; action: "open" | "save" | "show"; path: string; error: string }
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

/** Apre la finestra di scelta e dà i percorsi: nessuno, se si annulla. */
export const pickFiles = () => invoke<string[]>("pick_files");

/** Apre la finestra Salva con nome e dà il percorso: null, se si annulla. */
export const pickSave = (name: string) => invoke<string | null>("pick_save", { name });

/** Segue i file trascinati sulla finestra. Restituisce la funzione che smette. */
export function onFileDrag(over: (dragging: boolean) => void, drop: (paths: string[]) => void): () => void {
  const stop = getCurrentWebview().onDragDropEvent(({ payload }) => {
    if (payload.type === "over") return;
    over(payload.type === "enter" && payload.paths.length > 0);
    if (payload.type === "drop" && payload.paths.length) drop(payload.paths);
  });
  return () => { stop.then((unlisten) => unlisten()); };
}

/** Esito della cancellazione delle tracce: failed elenca ciò che è rimasto. */
export type Report = { failed: string[]; theme: string | null };

/** Riavvia l'app cancellando i dati della finestra. */
export const wipeAndRestart = (report: Report) => invoke<void>("wipe_and_restart", { report });

/** L'esito della cancellazione, se l'app è appena ripartita per questo. */
export const takeReport = () => invoke<Report | null>("wiped");
