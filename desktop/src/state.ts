import { useCallback, useEffect, useRef, useState } from "react";
import { connect, type CoreEvent, type Kind, type Length, type Model, type Request, request, type Thinking } from "./core";

export const THINKING: Record<Thinking, string> = { off: "Spento", low: "Basso", medium: "Standard", high: "Alto" };
export const LENGTH: Record<Length, string> = { short: "Breve", standard: "Standard", long: "Lunga" };

type Question = { role: "user"; body: string };
/** Gli istanti sono in millisecondi: thoughtAt è 0 finché il modello non inizia a ragionare. */
export type Answer = { role: "assistant"; model: string; done: boolean; sentAt: number; thoughtAt: number }
  & Record<Kind, string>;
export type Message = Question | Answer;
export type Chat = { id: number; title: string; draft: string; messages: Message[] };

const LAST_MODEL = "nux.model";  // l'ultimo modello scelto, ricordato tra un avvio e l'altro
const EMPTY = { thought: "", body: "", notice: "", info: "", error: "" };
const emptyChat = (id: number): Chat => ({ id, title: "Nuova chat", draft: "", messages: [] });

export function useNux() {
  const [models, setModels] = useState<Model[]>([]);
  const [model, setModel] = useState("");
  const [thinking, setThinking] = useState<Thinking>("off");
  const [length, setLength] = useState<Length>("standard");
  const [chats, setChats] = useState([emptyChat(1)]);
  const [chatId, setChatId] = useState(1);
  const [answering, setAnswering] = useState<number | null>(null);  // la chat che aspetta una risposta
  const [approximate, setApproximate] = useState(false);
  const [gpu, setGpu] = useState<number | null>(null);
  const [offline, setOffline] = useState("");
  const [crash, setCrash] = useState("");
  const [view, setView] = useState<"chat" | "models">("chat");
  const [task, setTask] = useState({ text: "", active: false });
  const nextId = useRef(2);
  const connection = useRef(0);

  const updateAnswer = useCallback((id: number, change: (answer: Answer) => Answer) =>
    setChats((all) => all.map((chat) => {
      const last = chat.messages.at(-1);
      if (chat.id !== id || last?.role !== "assistant") return chat;
      return { ...chat, messages: [...chat.messages.slice(0, -1), change(last)] };
    })), []);

  /** Il nucleo non c'è più: si sblocca l'interfaccia e si offre il riavvio. */
  const fail = useCallback((reason: unknown) => {
    setCrash(String(reason));
    setAnswering(null);
    setTask({ text: "", active: false });
    setChats((all) => all.map((chat) => ({ ...chat, messages: chat.messages.map((message) =>
      message.role === "assistant" && !message.done ? { ...message, done: true, info: "Interrotta" } : message) })));
  }, []);

  const receive = useCallback((event: CoreEvent) => {
    switch (event.event) {
      case "models":
        setModels(event.models);
        setModel((current) => [current, localStorage.getItem(LAST_MODEL) ?? ""]
          .find((name) => event.models.some((item) => item.name === name)) ?? event.models[0]?.name ?? "");
        setOffline("");
        break;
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
      case "gpu": setGpu(event.percent); break;
      case "task": setTask({ text: event.text, active: event.active }); break;
      case "closed": fail(event.text); break;
    }
  }, [fail, updateAnswer]);

  const start = useCallback(() => {
    const id = ++connection.current;
    setCrash("");
    // gli eventi di un nucleo già sostituito non contano più
    connect((event) => { if (id === connection.current) receive(event); }).catch(fail);
  }, [fail, receive]);

  useEffect(start, [start]);

  const ask = useCallback((message: Request) => { request(message).catch(fail); }, [fail]);

  useEffect(() => {
    setApproximate(false);
    if (model) ask({ cmd: "note", model, thinking });
  }, [ask, model, thinking]);

  const send = (text: string) => {
    setAnswering(chatId);
    setChats((all) => all.map((chat) => (chat.id !== chatId ? chat : {
      ...chat,
      draft: "",
      title: chat.messages.length ? chat.title : text.slice(0, 60),
      messages: [...chat.messages, { role: "user", body: text },
                 { ...EMPTY, role: "assistant", model, done: false, sentAt: Date.now(), thoughtAt: 0 }],
    })));
    ask({ cmd: "send", chat: chatId, model, text, thinking, length });
  };

  const chooseModel = (name: string) => {
    localStorage.setItem(LAST_MODEL, name);
    setModel(name);
  };

  const setDraft = (draft: string) =>
    setChats((all) => all.map((chat) => (chat.id === chatId ? { ...chat, draft } : chat)));

  const newChat = () => {
    const unused = chats.find((chat) => chat.messages.length === 0);
    setView("chat");
    if (unused) { setChatId(unused.id); return; }
    const id = nextId.current++;
    setChats([emptyChat(id), ...chats]);
    setChatId(id);
  };

  const deleteChat = (id: number) => {
    const rest = chats.filter((chat) => chat.id !== id);
    if (!rest.length) rest.push(emptyChat(nextId.current++));
    setChats(rest);
    if (id === chatId) setChatId(rest[0].id);
    if (id === answering) ask({ cmd: "stop" });
    ask({ cmd: "forget", chat: id });
  };

  const openChat = (id: number) => { setChatId(id); setView("chat"); };

  const manage = (cmd: "pull" | "remove", name: string, text: string) => {
    setTask({ text, active: true });
    ask({ cmd, name });
  };

  const chat = chats.find((item) => item.id === chatId)!;
  return {
    models, model, setModel: chooseModel, thinking, setThinking, length, setLength, approximate, chats, chatId,
    view, setView, openChat, messages: chat.messages, draft: chat.draft, setDraft, answering, gpu, offline, crash,
    task, restart: start, send, stop: () => ask({ cmd: "stop" }), newChat, deleteChat,
    install: (name: string) => manage("pull", name, `Scarico ${name}…`),
    remove: (name: string) => manage("remove", name, `Rimuovo ${name}…`),
  };
}
export type Nux = ReturnType<typeof useNux>;
