"""Logica della chat, senza dipendenze da Qt."""
from nux.llm import client


class Chat:
    def __init__(self):
        self.history = []

    def ask(self, model, text):
        messages = self.history + [{"role": "user", "content": text}]
        reply = ""
        for piece in client.stream_chat(model, messages):
            reply += piece
            yield piece
        self.history = messages + [{"role": "assistant", "content": reply}]

    def reset(self):
        self.history = []
