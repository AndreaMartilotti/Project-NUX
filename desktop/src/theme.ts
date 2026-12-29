/** Aspetto scelto dall'utente: sfondo e secondo colore. Il resto dei colori sta in style.css. */
import { useState } from "react";

export const BACKGROUNDS = { night: "Blu notte", black: "Nero" };
export type Background = keyof typeof BACKGROUNDS;
export type Theme = { background: Background; accent: string };

export const ACCENTS: Record<string, string> = {
  "#9dbb96": "Salvia", "#c89f73": "Noce", "#d9705a": "Mattone",
  "#d58aa0": "Rosa antico", "#8db4d8": "Celeste", "#e4e0d6": "Osso",
};

const KEY = "nux.theme";
const DEFAULT: Theme = { background: "night", accent: "#9dbb96" };
/** La superficie più chiara su cui può stare un testo colorato: vale per entrambi gli sfondi. */
const LIGHTEST_SURFACE = "#252a36";

const channels = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

function luminance(hex: string): number {
  const [r, g, b] = channels(hex).map((value) => {
    const c = value / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [dark, light] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (light + 0.05) / (dark + 0.05);
}

/** Schiarisce il colore quanto basta per raggiungere il contrasto richiesto. */
function readable(hex: string, ratio: number): string {
  for (let white = 0; white < 1; white += 0.02) {
    const mixed = "#" + channels(hex)
      .map((c) => Math.round(c + (255 - c) * white).toString(16).padStart(2, "0")).join("");
    if (contrast(mixed, LIGHTEST_SURFACE) >= ratio) return mixed;
  }
  return "#ffffff";
}

/** Colori ricavati da quello scelto: riempimento, testo sopra il riempimento, testo colorato. */
export function shades(accent: string) {
  const fill = readable(accent, 3);
  const onFill = contrast(fill, "#000000") >= contrast(fill, "#ffffff") ? "#000000" : "#ffffff";
  return { fill, onFill, text: readable(accent, 5) };
}

function load(): Theme {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    return {
      background: saved.background in BACKGROUNDS ? saved.background : DEFAULT.background,
      accent: /^#[0-9a-f]{6}$/i.test(saved.accent) ? saved.accent : DEFAULT.accent,
    };
  } catch {
    return DEFAULT;
  }
}

function apply({ background, accent }: Theme) {
  const root = document.documentElement;
  const { fill, onFill, text } = shades(accent);
  root.dataset.background = background;
  root.style.setProperty("--accent", fill);
  root.style.setProperty("--on-accent", onFill);
  root.style.setProperty("--accent-text", text);
}

/** Da chiamare prima di disegnare, così la finestra non cambia colore all'avvio. */
export const applySavedTheme = () => apply(load());

/** L'aspetto non è una traccia delle chat: si conserva quando si cancella il resto. */
export const savedTheme = () => localStorage.getItem(KEY);

export function restoreTheme(theme: string | null) {
  if (theme) localStorage.setItem(KEY, theme);
  applySavedTheme();
}

export function useTheme() {
  const [theme, setTheme] = useState(load);
  const change = (part: Partial<Theme>) => {
    const next = { ...theme, ...part };
    localStorage.setItem(KEY, JSON.stringify(next));
    apply(next);
    setTheme(next);
  };
  return [theme, change] as const;
}
