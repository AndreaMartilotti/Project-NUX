/** Unico punto dell'interfaccia che parla con il nucleo Python (nux/bridge.py). */
import { Channel, invoke } from "@tauri-apps/api/core";

export type Thinking = "off" | "low" | "medium" | "high";
export type Length = "short" | "standard" | "long";
export type Kind = "thought" | "body" | "notice" | "info" | "error";

/** size è in byte. */
export type Model = { name: string; size: number; parameters: string; quantization: string };

export type Request =
  | { cmd: "connect" } | { cmd: "stop" }
  | { cmd: "forget"; chat: number }
  | { cmd: "pull" | "remove"; name: string }
  | { cmd: "note"; model: string; thinking: Thinking }
  | { cmd: "send"; chat: number; model: string; text: string; thinking: Thinking; length: Length };

export type CoreEvent =
  | { event: "models"; models: Model[] }
  | { event: "offline"; text: string }
  | { event: "note"; model: string; thinking: Thinking; approximate: boolean }
  | { event: "delta"; chat: number; kind: Kind; text: string }
  | { event: "done"; chat: number }
  | { event: "gpu"; percent: number | null }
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
