import { useCallback, useEffect, useRef, useState } from "react";
import { connect, type CoreEvent, type CreatedFile, type CreateKind, type Found, type Kind, type Length, type Model, type Profile, pickFiles, pickSave, type Recommended, type Request, request,
         type SentFile, type Source, takeReport, type Thinking, type Turn, type Version, wipeAndRestart } from "./core";
import { restoreTheme, savedTheme } from "./theme";

export const THINKING: Record<Thinking, string> = { off: "Spento", low: "Basso", medium: "Standard", high: "Alto" };
export const LENGTH: Record<Length, string> = { short: "Breve", standard: "Standard", long: "Lunga" };

export const CREATE: Record<CreateKind, string> = { document: "Documento", table: "Tabella", code: "Codice", page: "Pagina web" };

/** Accorcia i nomi dei modelli dentro una frase. */
const shorten = (text: string) => text.replace(/hf\.co\/\S+?(?=:?\s|…|$)/g, shortName);

/** Un file della bozza. ready è falso finché il nucleo non l'ha letto; con error non è allegato. */
export type Attachment = SentFile & { file: number; source: Source; ready: boolean; tokens: number; error: string; progress?: string };
export const MAX_FILES = 10;
const AT_ONCE = 60_000;  // token di testo oltre i quali il nucleo legge a blocchi

type Question = { role: "user"; body: string; files: SentFile[] };
/** Il file di una risposta. id è 0 finché il modello lo scrive, e resta 0 se non ci riesce. */
export type Work = CreatedFile & { error: string };
/** Gli istanti sono in millisecondi: thoughtAt è 0 finché il modello non inizia a ragionare. */
export type Answer = { role: "assistant"; model: string; done: boolean; sentAt: number; thoughtAt: number; progress?: string; work: Work | null }
  & Record<Kind, string>;
export type Message = Question | Answer;
/** messages è null finché una chat salvata non viene aperta. */
export type Chat = { id: number; title: string; draft: string; files: Attachment[]; messages: Message[] | null;
  /** Che cosa creare con il prossimo messaggio; from è il file da modificare, oppure 0. */
  create: CreateKind | ""; from: number;
  /** Il tipo di file che il messaggio sembra chiedere: l'utente deve confermare. */
  suggested: CreateKind | "" };
/** path e format sono quelli dell'ultimo salvataggio; action è quella in corso. */
type Export = { action: "open" | "save" | "show" | ""; format: string; path: string; error: string };

const LAST_MODEL = "nux.model";  // l'ultimo modello scelto, ricordato tra un avvio e l'altro
const MEMORY = "nux.memory";  // la memoria misurata di ogni modello già usato
export type Search = { text: string; loading: boolean; models: Found[]; error: string };
export type Versions = { versions: Version[]; template: boolean; error: string };

/** Nome breve: hf.co/autore/Modello-GGUF:Q4_K_M diventa Modello:Q4_K_M. */
export const shortName = (name: string) => name.replace(/^hf\.co\/[^/]+\//, "").replace(/-GGUF(?=:|$)/i, "")
  .replace(/^(.+):\1[-._](.+)\.gguf$/i, "$1:$2");

const NONE: Message[] = [];
const DRAFT = { draft: "", files: [], create: "", from: 0, suggested: "" } as const;
const EMPTY = { thought: "", body: "", notice: "", info: "", error: "" };
/** L'istante di creazione fa da identificativo: non si ripete tra un avvio e l'altro. */
const emptyChat = (): Chat => ({ id: Date.now(), title: "Nuova chat", ...DRAFT, files: [], messages: [] });

let lastFile = 0;
const fileName = (source: Source) => ("path" in source ? source.path.split(/[\\/]/).pop()! : source.name);

const fromTurn = ({ model, question, files, created, ...parts }: Turn): Message[] => [
  { role: "user", body: question, files },
  // se Nux si è chiuso durante la risposta, non ne è rimasto niente
  { role: "assistant", model, done: true, sentAt: 0, thoughtAt: 0, ...parts, work: created && { ...created, error: "" },
    info: created || Object.values(parts).some(Boolean) ? parts.info : "Interrotta" },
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
  const [vision, setVision] = useState({ model: "", images: true, space: 0 });  // che cosa può leggere quel modello
  const [preview, setPreview] = useState<{ chat: number; index: number } | null>(null);  // il file aperto a destra
  const [exports, setExports] = useState<Record<number, Export>>({});
  const before = useRef<Chat | null>(null);  // la chat prima dell'ultimo invio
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
  const latest = useRef(chats);
  useEffect(() => { latest.current = chats; });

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
    setExports({});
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
          .map((saved) => ({ ...saved, ...DRAFT, files: [], messages: null }))]);
        setConnected(true);
        break;
      case "turns":
        setChats((all) => all.map((chat) => (chat.id === event.chat && !chat.messages
          ? { ...chat, messages: event.turns.flatMap(fromTurn) } : chat)));
        break;
      case "unsaved": setConnected(true); setNotice({ text: event.text, error: true }); break;
      case "offline": setOffline(event.text); break;
      case "note":
        setApproximate(event.approximate);
        setVision({ model: event.model, images: event.images, space: event.space });
        break;
      case "reading":
        setChats((all) => all.map((chat) => ({ ...chat, files: chat.files.map((item) =>
          item.file === event.file ? { ...item, progress: event.text } : item) })));
        break;
      case "progress": updateAnswer(event.chat, (answer) => ({ ...answer, progress: event.text })); break;
      case "attached": {
        const { event: _, ...read } = event;
        setChats((all) => all.map((chat) => ({ ...chat, files: chat.files.map((item) =>
          item.file === read.file ? { ...item, ...read, name: read.name || item.name, ready: true } : item) })));
        break;
      }
      case "delta":
        updateAnswer(event.chat, (answer) => ({
          ...answer,
          ...(event.kind === "file"
            ? { work: answer.work && { ...answer.work, content: answer.work.content + event.text } }
            : { [event.kind]: answer[event.kind] + event.text }),
          thoughtAt: answer.thoughtAt || (event.kind === "thought" ? Date.now() : 0),
        }));
        break;
      case "done":
        updateAnswer(event.chat, (answer) => ({ ...answer, done: true }));
        setAnswering(null);
        break;
      case "created": {
        const { event: _, chat, ...file } = event;
        updateAnswer(chat, (answer) => ({ ...answer, work: { content: "", undone: false, ...answer.work, ...file } }));
        break;
      }
      case "undone":
        if (event.error) { setNotice({ text: event.error, error: true }); break; }
        setChats((all) => all.map((chat) => (chat.id !== event.chat ? chat : {
          ...chat, ...(chat.from === event.id && { create: "", from: 0 }),
          messages: chat.messages && chat.messages.map((message) => (message.role === "assistant" && message.work?.id === event.id
            ? { ...message, work: { ...message.work, undone: true } } : message)),
        })));
        break;
      case "suggest": {
        // il messaggio non è partito: torna nella bozza, in attesa di una conferma
        const old = before.current;
        setAnswering(null);
        if (old?.id === event.chat) setChats((all) => all.map((chat) => (chat.id === old.id ? { ...old, suggested: event.kind } : chat)));
        break;
      }
      case "exported":
        setExports((all) => ({ ...all, [event.id]: { ...all[event.id], action: "", error: event.error,
          path: event.action === "save" && !event.error ? event.path : all[event.id]?.path ?? "" } }));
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
    setChats((all) => all.map((chat) => ({ ...chat, files: chat.files.map((item) => ({ ...item, ready: false, error: "" })) })));
    // gli eventi di un nucleo già sostituito non contano più
    connect((event) => { if (id === connection.current) receive(event); }).then(() => {
      // un nucleo nuovo non conosce i file delle bozze: li rilegge
      for (const { file, source } of latest.current.flatMap((chat) => chat.files)) ask({ cmd: "attach", file, ...source });
    }).catch(fail);
  }, [ask, fail, receive]);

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

  const attach = (sources: Source[]) => {
    const files = latest.current.find((item) => item.id === chatId)?.files ?? [];
    const fresh = sources.filter((source) => !("path" in source)
      || !files.some((item) => "path" in item.source && item.source.path === source.path));
    const added = fresh.slice(0, MAX_FILES - files.length).map((source): Attachment => ({
      file: ++lastFile, source, name: fileName(source), kind: "text", size: 0, tokens: 0, note: "", preview: "", error: "", ready: false }));
    if (added.length < fresh.length) setNotice({ text: `Puoi allegare al massimo ${MAX_FILES} file per messaggio: gli altri non sono stati aggiunti.`, error: true });
    if (!added.length) return;
    setChats((all) => all.map((chat) => (chat.id === chatId ? { ...chat, files: [...chat.files, ...added] } : chat)));
    for (const { file, source } of added) ask({ cmd: "attach", file, ...source });
  };

  const detach = (file: number) => {
    setChats((all) => all.map((chat) => ({ ...chat, files: chat.files.filter((item) => item.file !== file) })));
    ask({ cmd: "detach", file });
  };

  const choose = () => pickFiles().then((paths) => attach(paths.map((path) => ({ path }))))
    .catch((reason) => setNotice({ text: `Non riesco ad aprire la scelta dei file: ${reason}`, error: true }));

  const files = chat.files.filter((item) => !item.error);
  const unreadable = vision.model === model && !vision.images ? files.filter((item) => item.ready && item.kind !== "text") : [];
  const tokens = (text: boolean) => files.reduce((sum, item) => sum + ((item.kind === "text") === text ? item.tokens : 0), 0);
  const known = vision.model === model && vision.space > 0;
  /** Le immagini si leggono tutte insieme, il testo anche a blocchi. */
  const crowded = known && tokens(false) > vision.space;
  const blocks = known && tokens(true) > Math.min(AT_ONCE, vision.space - tokens(false));
  /** I file della bozza si possono mandare: tutti letti, adatti al modello e non troppo lunghi. */
  const filesReady = files.every((item) => item.ready) && !unreadable.length && !crowded;

  /** Il file di quel tipo su cui si sta lavorando in questa chat. */
  const current = (kind: CreateKind) => [...messages].reverse().find((message): message is Answer =>
    message.role === "assistant" && !!message.work?.id && !message.work.undone && message.work.kind === kind)?.work;

  const setCreate = (create: CreateKind | "", from = 0) =>
    setChats((all) => all.map((chat) => (chat.id === chatId ? { ...chat, create, from, suggested: "" } : chat)));

  const openPreview = useCallback((index: number) => setPreview({ chat: chatId, index }), [chatId]);

  const exportFile = async (file: Work, format: string, action: "open" | "save" | "show") => {
    const update = (part: Partial<Export>) => setExports((all) => ({ ...all, [file.id]: { ...(all[file.id] ?? { path: "", format }), action: "", error: "", ...part } }));
    if (action !== "save") { update({ action }); ask({ cmd: "export", id: file.id, format, action }); return; }
    try {
      const path = await pickSave(file.name.endsWith(`.${format}`) ? file.name : `${file.name}.${format}`);
      if (!path) return;
      update({ action, format, path: "" });
      ask({ cmd: "export", id: file.id, format, action, path });
    } catch (reason) { update({ error: `Non riesco ad aprire la finestra di salvataggio: ${reason}` }); }
  };

  /** create "none" chiede una risposta in chat, anche se il testo sembra chiedere un file. */
  const send = (text: string, create: CreateKind | "" | "none" = chat.create, from = chat.from) => {
    before.current = chat;
    const making = create && create !== "none";
    if (making && matchMedia("(min-width: 1200px)").matches) setPreview({ chat: chatId, index: messages.length + 1 });
    flushProfile();  // la risposta deve già tenerne conto
    setAnswering(chatId);
    const title = messages.length ? chat.title : text.slice(0, 60);
    // la chat usata per ultima sta in cima, come al prossimo avvio
    setChats((all) => [{
      ...chat, title, ...DRAFT, files: [],
      messages: [...messages, { role: "user", body: text, files },
                 { ...EMPTY, role: "assistant", model, done: false, sentAt: Date.now(), thoughtAt: 0,
                   work: making ? { id: 0, kind: create, name: "", from, formats: [], style: {}, content: "", undone: false, error: "" } : null }],
    }, ...all.filter((other) => other.id !== chatId)]);
    ask({ cmd: "send", chat: chatId, title, model, text, files: files.map((item) => item.file), create, from, thinking, length });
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
    setChats((all) => all.map((chat) => (chat.id === chatId ? { ...chat, draft, suggested: "" as const } : chat)));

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
    for (const { file } of chats.find((chat) => chat.id === id)?.files ?? []) ask({ cmd: "detach", file });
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
    view, setView, openChat, messages, loading, connected, draft: chat.draft, setDraft,
    create: chat.create, from: chat.from, suggested: chat.suggested, setCreate, current,
    preview: preview?.chat === chatId ? preview.index : null, openPreview, closePreview: () => setPreview(null),
    exports, exportFile, undo: (id: number) => ask({ cmd: "undo", chat: chatId, id }),
    files: chat.files, attach, detach, choose, unreadable, crowded, blocks, filesReady, answering, gpu, offline, crash,
    task, wipe, wiping, notice, warn: (text: string) => setNotice({ text, error: true }), dismissNotice: () => setNotice({ text: "", error: false }), restart: start, send, stop: () => ask({ cmd: "stop" }), newChat, deleteChat, renameChat,
    profile, editProfile, flushProfile, profileStatus, memory, recommended, loadRecommended: () => ask({ cmd: "recommended" }), search, find, versions, loadVersions,
    install: (name: string) => manage("pull", name, `Scarico ${name}…`),
    remove: (name: string) => manage("remove", name, `Rimuovo ${name}…`),
  };
}
export type Nux = ReturnType<typeof useNux>;
