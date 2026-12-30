"""Prove con la libreria ollama vera e un finto server Ollama locale."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import ollama

from nux.core import context
from nux.core.attachments import CHARS_PER_TOKEN
from nux.core.chat import Chat, Turn
from nux.llm import capabilities, client


def chunk(thinking="", content="", reason=None):
    data = {"message": {"role": "assistant", "thinking": thinking,
                        "content": content}, "done": reason is not None}
    if reason:
        data.update(done_reason=reason, eval_count=10,
                    eval_duration=10**9, total_duration=10**9)
    return data


SPACE = context.SMALL - context.answer_space(context.SMALL)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.server.off:
            self.send_error(503)
            return
        if self.path == "/api/ps":
            self.reply({"models": [{"model": m} for m in self.server.loaded]})
            return
        self.reply({"models": [
            {"model": m, "size": 5, "details": {
                "parameter_size": "9B", "quantization_level": "Q4"}}
            for m in self.server.installed]})

    def do_DELETE(self):
        name = json.loads(self.rfile.read(
            int(self.headers["Content-Length"])))["model"]
        if name in self.server.loaded:  # come Windows con un file in uso
            self.send_error(500)
            return
        self.server.installed.remove(name)
        self.reply({})

    def do_POST(self):
        data = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path.startswith("/api/blobs/"):
            self.server.blobs[self.path.rpartition("/")[2]] = data
            self.reply({})
            return
        body = json.loads(data)
        if self.path == "/api/generate" and body["keep_alive"] == 0:
            self.server.loaded.remove(body["model"])
            self.reply({"response": "", "done": True, "done_reason": "unload"})
            return
        if self.path == "/api/show":
            self.reply({"capabilities": self.server.capabilities, "model_info": {},
                        "details": {"family": "x"}})
            return
        self.server.messages = body.get("messages")
        if self.server.chunks:
            self.send_response(200)
            self.end_headers()
            for data in self.server.chunks:
                self.wfile.write(json.dumps(data).encode() + b"\n")
                self.wfile.flush()
        if self.server.hang:  # come un modello che non finisce di caricarsi
            self.server.waiting.set()
            self.connection.settimeout(5)
            try:
                if self.connection.recv(1) == b"":
                    self.server.disconnected.set()
            except ConnectionError:
                self.server.disconnected.set()
            except TimeoutError:
                pass


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.chunks, self.server.hang = [], False
        self.server.off, self.server.blobs = False, {}
        self.server.capabilities = ["thinking", "vision"]
        self.server.installed, self.server.loaded = ["m"], []
        self.server.waiting = threading.Event()
        self.server.disconnected = threading.Event()
        threading.Thread(target=self.server.serve_forever, daemon=True,
                         kwargs={"poll_interval": 0.01}).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        host = f"http://127.0.0.1:{self.server.server_port}"
        quick = ollama.Client(host=host, timeout=5)
        self.addCleanup(quick.close)
        for patcher in (patch.dict("os.environ", {"OLLAMA_HOST": host}),
                        patch.object(client, "_quick", lambda: quick)):
            patcher.start()
            self.addCleanup(patcher.stop)
        capabilities.detect.cache_clear()
        self.addCleanup(capabilities.detect.cache_clear)


class ChatTest(ServerTest):
    def ask(self, *chunks):
        self.server.chunks = chunks
        chat = Chat()
        pieces = list(chat.ask("m", "ciao", "high", "standard",
                               threading.Event()))
        return chat, pieces

    def test_complete_answer(self):
        chat, pieces = self.ask(chunk(thinking="penso"), chunk(content="Sì"),
                                chunk(reason="stop"))
        self.assertEqual([kind for kind, _ in pieces],
                         ["thought", "body", "info"])
        self.assertEqual(chat.history[-1].answer, "Sì")

    def test_notice_shown_but_not_in_history(self):
        chat, pieces = self.ask(chunk(content="Parte"), chunk(reason="length"))
        self.assertIn("notice", [kind for kind, _ in pieces])
        self.assertEqual(chat.history[-1].answer, "Parte")

    def test_only_reasoning_leaves_history_empty(self):
        chat, pieces = self.ask(chunk(thinking="penso"), chunk(reason="length"))
        self.assertIn("notice", [kind for kind, _ in pieces])
        self.assertEqual(chat.history, [])

    def test_long_chat_drops_the_first_messages_and_says_so(self):
        self.server.chunks = [chunk(content="Sì"), chunk(reason="stop")]
        long = "x" * (SPACE - 200) * CHARS_PER_TOKEN
        chat = Chat([Turn("uno", answer="1"), Turn("due", answer="2")])
        pieces = dict(chat.ask("m", long, "off", "standard", threading.Event()))
        self.assertNotIn("notice", pieces)
        chat = Chat([Turn(long, answer="1"), Turn("y" * 900, answer="2")])
        pieces = dict(chat.ask("m", "e poi?", "off", "standard",
                               threading.Event()))
        self.assertIn("primo messaggio", pieces["notice"])
        self.assertEqual(self.server.messages[0]["content"], "y" * 900)

    def test_message_too_long_is_refused(self):
        with self.assertRaisesRegex(ValueError, "spazio"):
            list(Chat().ask("m", "x" * SPACE * CHARS_PER_TOKEN, "off",
                            "standard", threading.Event()))


if __name__ == "__main__":
    unittest.main()
