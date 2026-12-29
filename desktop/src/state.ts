import { useCallback, useEffect, useRef, useState } from "react";
import { connect, type CoreEvent, type Found, type Kind, type Length, type Model, type Profile, type Recommended, type Request, request,
         takeReport, type Thinking, type Turn, type Version, wipeAndRestart } from "./core";
import { restoreTheme, savedTheme } from "./theme";

export const THINKING: Record<Thinking, string> = { off: "Spento", low: "Basso", medium: "Standard", high: "Alto" };
export const LENGTH: Record<Length, string> = { short: "Breve", standard: "Standard", long: "Lunga" };

/** Accorcia i nomi dei modelli dentro una frase. */
const shorten = (text: string) => text.replace(/hf\.co\/\S+?(?=:?\s|…|$)/g, shortName);

type Question = { role: "user"; body: string };
/** Gli istanti sono in millisecondi: thoughtAt è 0 finché il modello non inizia a ragionare. */
export type Answer = { role: "assistant"; model: string; done: boolean; sentAt: number; thoughtAt: number }
  & Record<Kind, string>;
export type Message = Question | Answer;
/** messages è null finché una chat salvata non viene aperta. */
export type Chat = { id: number; title: string; draft: string; messages: Message[] | null };

const LAST_MODEL = "nux.model";  // l'ultimo modello scelto, ricordato tra un avvio e l'altro
const MEMORY = "nux.memory";  // la memoria misurata di ogni modello già usato
export type Search = { text: string; loading: boolean; models: Found[]; error: string };
export type Versions = { versions: Version[]; template: boolean; error: string };

/** Nome breve: hf.co/autore/Modello-GGUF:Q4_K_M diventa Modello:Q4_K_M. */
export const shortName = (name: string) => name.replace(/^hf\.co\/[^/]+\//, "").replace(/-GGUF(?=:|$)/i, "")
  .replace(/^(.+):\1[-._](.+)\.gguf$/i, "$1:$2");

const NONE: Message[] = [];
const EMPTY = { thought: "", body: "", notice: "", info: "", error: "" };
/** L'istante di creazione fa da identificativo: non si ripete tra un avvio e l'altro. */
const emptyChat = (): Chat => ({ id: Date.now(), title: "Nuova chat", draft: "", messages: [] });

const fromTurn = ({ model, question, ...parts }: Turn): Message[] => [
  { role: "user", body: question },
  // se Nux si è chiuso durante la risposta, non ne è rimasto niente
  { role: "assistant", model, done: true, sentAt: 0, thoughtAt: 0, ...parts,
    info: Object.values(parts).some(Boolean) ? parts.info : "Interrotta" },
];

export function useNux() {
  const [models, setModels] = useState<Model[]>([]);
  const [model, setModel] = useState("");
  const [thinking, setThinking] = useState<Thinking>("off");
  const [length, setLength] = useState<Length>("standard");
  const [chats, setChats] = useState(() => [emptyChat()]);
  const [chatId, setChatId] = useState(chats[0].id);
  const [connected, setConnected] = useState(false);  // il nucleo ha mandato le chat salvate
  const [answering, setAnswering] = useState<number | null>(null);  // la chat che aspetta una risposta
  const [approximate, setApproximate] = useState(false);
  const [gpu, setGpu] = useState<number | null>(null);
  const [offline, setOffline] = useState("");
  const [crash, setCrash] = useState("");
  const [view, setView] = useState<"chat" | "models" | "profile">("chat");
  const [wiping, setWiping] = useState(false);
  const [notice, setNotice] = useState({ text: "", error: false });
  const [task, setTask] = useState({ text: "", active: false });
  const [memory, setMemory] = useState<Record<string, number>>(() => JSON.parse(localStorage.getItem(MEMORY) ?? "{}"));
  const [recommended, setRecommended] = useState<Recommended[]>([]);
  const [search, setSearch] = useState<Search | null>(null);
  const [versions, setVersions] = useState<Record<string, Versions | "loading">>({});
  const [profile, setProfile] = useState<Profile | null>(null);  // null finché il nucleo non lo manda
  const [profileStatus, setProfileStatus] = useState({ text: "", error: false });
  // modifiche non ancora confermate: profile resta qui finché il nucleo non risponde all'ultimo salvataggio
  const unsaved = useRef<{ profile: Profile | null; timer: number; sent: number }>({ profile: null, timer: 0, sent: 0 });
  const connection = useRef(0);

  const updateAnswer = useCallback((id: number, change: (answer: Answer) => Answer) =>
    setChats((all) => all.map((chat) => {
      const last = chat.messages?.at(-1);
      if (chat.id !== id || last?.role !== "assistant") return chat;
      return { ...chat, messages: [...chat.messages!.slice(0, -1), change(last)] };
    })), []);

  /** Il nucleo non c'è più: si sblocca l'interfaccia e si offre il riavvio. */
  const fail = useCallback((reason: unknown) => {
    setCrash(String(reason));
    setConnected(false);
    setAnswering(null);
    setWiping(false);
    setTask({ text: "", active: false });
    setSearch(null);
    setVersions({});
    unsaved.current.sent = 0;
    setChats((all) => all.map((chat) => ({ ...chat, messages: chat.messages && chat.messages.map((message) =>
      message.role === "assistant" && !message.done ? { ...message, done: true, info: "Interrotta" } : message) })));
  }, []);

  const ask = useCallback((message: Request) => { request(message).catch(fail); }, [fail]);

  /** Manda subito l'ultima modifica al profilo, se il nucleo non l'ha ancora ricevuta. */
  const saveProfile = useCallback(() => {
    const waiting = unsaved.current;
    clearTimeout(waiting.timer);
    waiting.timer = 0;
    if (!waiting.profile) return;
    waiting.sent++;
    ask({ cmd: "profile", ...waiting.profile });
  }, [ask]);

  const receive = useCallback((event: CoreEvent) => {
    switch (event.event) {
      case "models":
        setModels(event.models);
        setModel((current) => [current, localStorage.getItem(LAST_MODEL) ?? ""]
          .find((name) => event.models.some((item) => item.name === name)) ?? event.models[0]?.name ?? "");
        setOffline("");
        break;
      case "chats":
        // dopo un riavvio del nucleo le chat già aperte restano come sono
        setChats((all) => [...all, ...event.chats.filter(({ id }) => !all.some((chat) => chat.id === id))
          .map((saved) => ({ ...saved, draft: "", messages: null }))]);
        setConnected(true);
        break;
      case "turns":
        setChats((all) => all.map((chat) => (chat.id === event.chat && !chat.messages
          ? { ...chat, messages: event.turns.flatMap(fromTurn) } : chat)));
        break;
      case "unsaved": setConnected(true); setNotice({ text: event.text, error: true }); break;
      case "offline": setOffline(event.text); break;
      case "note": setApproximate(event.approximate); break;
      case "delta":
        updateAnswer(event.chat, (answer) => ({
          ...answer, [event.kind]: answer[event.kind] + event.text,
          thoughtAt: answer.thoughtAt || (event.kind === "thought" ? Date.now() : 0),
        }));
        break;
      case "done":
        updateAnswer(event.chat, (answer) => ({ ...answer, done: true }));
        setAnswering(null);
        break;
      case "gpu":
        setGpu(event.percent);
        if (event.memory) setMemory((all) => ({ ...all, [event.model]: event.memory }));
        break;
      case "recommended": setRecommended(event.models); break;
      case "results":
        setSearch((now) => (now?.text === event.text ? { ...event, loading: false } : now));
        break;
      case "versions": {
        const { model, ...found } = event;
        setVersions(({ [model]: _, ...all }) => ({ ...all, [model]: found }));
        break;
      }
      case "profile": {
        const { profile } = unsaved.current;
        if (profile) { saveProfile(); break; }  // il nucleo è ripartito prima di confermare
        setProfile({ name: event.name, job: event.job, preferences: event.preferences });
        setProfileStatus({ text: event.error, error: !!event.error });
        break;
      }
      case "profile_saved": {
        const waiting = unsaved.current;
        waiting.sent = Math.max(0, waiting.sent - 1);
        if (waiting.timer || waiting.sent) break;  // c'è già una modifica più recente
        setProfileStatus({ text: event.error || "Salvato", error: !!event.error });
        if (!event.error) waiting.profile = null;
        break;
      }
      case "wiped":
        wipeAndRestart({ failed: event.failed, theme: savedTheme() }).catch((reason) => {
          setWiping(false);
          setNotice({ text: `Cancellazione incompleta. ${reason}`, error: true });
        });
        break;
      case "task": setTask({ text: shorten(event.text), active: event.active }); break;
      case "closed": fail(event.text); break;
    }
  }, [fail, saveProfile, updateAnswer]);

  const start = useCallback(() => {
    const id = ++connection.current;
    setCrash("");
    // gli eventi di un nucleo già sostituito non contano più
    connect((event) => { if (id === connection.current) receive(event); }).catch(fail);
  }, [fail, receive]);

  useEffect(start, [start]);

  useEffect(() => {
    takeReport().then((report) => {
      if (!report) return;
      const failed = report.failed ?? [];
      restoreTheme(report.theme);
      setNotice(failed.length
        ? { text: `Cancellazione incompleta. Non è stato possibile cancellare: ${failed.join(", ")}.`, error: true }
        : { text: "Fatto: chat, dati della finestra e log sono stati cancellati.", error: false });
    }).catch(fail);
  }, [fail]);

  useEffect(() => {
    setApproximate(false);
    if (model) ask({ cmd: "note", model, thinking });
  }, [ask, model, thinking]);

  useEffect(() => { localStorage.setItem(MEMORY, JSON.stringify(memory)); }, [memory]);

  const chat = chats.find((item) => item.id === chatId)!;
  const messages = chat.messages ?? NONE;
  const loading = !chat.messages;
  useEffect(() => { if (connected && loading) ask({ cmd: "open", chat: chatId }); }, [ask, chatId, connected, loading]);

  const send = (text: string) => {
    flushProfile();  // la risposta deve già tenerne conto
    setAnswering(chatId);
    const title = messages.length ? chat.title : text.slice(0, 60);
    // la chat usata per ultima sta in cima, come al prossimo avvio
    setChats((all) => [{
      ...chat, title, draft: "",
      messages: [...messages, { role: "user", body: text },
                 { ...EMPTY, role: "assistant", model, done: false, sentAt: Date.now(), thoughtAt: 0 }],
    }, ...all.filter((other) => other.id !== chatId)]);
    ask({ cmd: "send", chat: chatId, title, model, text, thinking, length });
  };

  /** Salva da solo, mezzo secondo dopo l'ultima modifica. */
  const editProfile = (part: Partial<Profile>) => {
    if (!profile) return;
    const next = { ...profile, ...part };
    const waiting = unsaved.current;
    setProfile(next);
    setProfileStatus({ text: "Salvo…", error: false });
    waiting.profile = next;
    clearTimeout(waiting.timer);
    waiting.timer = window.setTimeout(saveProfile, 500);
  };

  const flushProfile = useCallback(() => { if (unsaved.current.timer) saveProfile(); }, [saveProfile]);

  /** Cancella ogni traccia delle conversazioni e riavvia l'app. */
  const wipe = (profileToo: boolean) => {
    if (profileToo) { clearTimeout(unsaved.current.timer); unsaved.current.timer = 0; unsaved.current.profile = null; }
    else flushProfile();
    setWiping(true);
    ask({ cmd: "wipe", profile_too: profileToo });
  };

  const chooseModel = (name: string) => {
    localStorage.setItem(LAST_MODEL, name);
    setModel(name);
  };

  const setDraft = (draft: string) =>
    setChats((all) => all.map((chat) => (chat.id === chatId ? { ...chat, draft } : chat)));

  const newChat = () => {
    const unused = chats.find((chat) => chat.messages?.length === 0);
    setView("chat");
    if (unused) { setChatId(unused.id); return; }
    const empty = emptyChat();
    setChats([empty, ...chats]);
    setChatId(empty.id);
  };

  const deleteChat = (id: number) => {
    const rest = chats.filter((chat) => chat.id !== id);
    if (!rest.length) rest.push(emptyChat());
    setChats(rest);
    if (id === chatId) setChatId(rest[0].id);
    if (id === answering) ask({ cmd: "stop" });
    ask({ cmd: "forget", chat: id });
  };

  const renameChat = (id: number, title: string) => {
    setChats(chats.map((chat) => (chat.id === id ? { ...chat, title } : chat)));
    ask({ cmd: "rename", chat: id, title });
  };

  const openChat = (id: number) => { setChatId(id); setView("chat"); };

  const manage = (cmd: "pull" | "remove", name: string, text: string) => {
    setTask({ text: shorten(text), active: true });
    ask({ cmd, name });
  };

  const find = (text: string) => {
    setSearch(text ? { text, loading: true, models: [], error: "" } : null);
    if (text) ask({ cmd: "search", text });
  };

  /** Chiede le versioni di un modello, se non ci sono già. */
  const loadVersions = (id: string) => {
    const known = versions[id];
    if (known && (known === "loading" || !known.error)) return;
    setVersions({ ...versions, [id]: "loading" });
    ask({ cmd: "versions", model: id });
  };

  return {
    models, model, setModel: chooseModel, thinking, setThinking, length, setLength, approximate, chats, chatId,
    view, setView, openChat, messages, loading, connected, draft: chat.draft, setDraft, answering, gpu, offline, crash,
    task, wipe, wiping, notice, dismissNotice: () => setNotice({ text: "", error: false }), restart: start, send, stop: () => ask({ cmd: "stop" }), newChat, deleteChat, renameChat,
    profile, editProfile, flushProfile, profileStatus, memory, recommended, loadRecommended: () => ask({ cmd: "recommended" }), search, find, versions, loadVersions,
    install: (name: string) => manage("pull", name, `Scarico ${name}…`),
    remove: (name: string) => manage("remove", name, `Rimuovo ${name}…`),
  };
}
export type Nux = ReturnType<typeof useNux>;
