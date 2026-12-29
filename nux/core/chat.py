"""Logica della chat, senza dipendenze da Qt."""
from nux.llm import adapter, capabilities, client


class Chat:
    def __init__(self):
        self.history = []

    def ask(self, model, text, thinking, length, stop, about=""):
        """about: chi è l'utente e come vuole le risposte."""
        request = adapter.build(capabilities.detect(model), thinking, length)
        user = {"role": "user", "content": text}
        # per ultime le scelte del pannello, che prevalgono sul profilo
        content = "\n".join(part for part in (about, request.system) if part)
        system = [{"role": "system", "content": content}] if content else []
        reply = ""
        stream = client.stream_chat(model, system + self.history + [user],
                                    request.think, stop)
        for kind, piece in stream:
            if kind == "body":
                reply += piece
            yield kind, piece
        # il ragionamento non viene rimandato al modello successivo
        if reply:
            self.history += [user, {"role": "assistant", "content": reply}]

    def reset(self):
        self.history = []
