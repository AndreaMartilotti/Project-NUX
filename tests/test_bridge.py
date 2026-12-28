"""Prove del ponte come lo usa l'interfaccia: un processo vero su stdin/stdout."""
import json
import os
import queue
import subprocess
import sys
import threading
import unittest

from tests.test_chat import ServerTest, chunk


class BridgeTest(ServerTest):
    def setUp(self):
        super().setUp()
        host = f"http://127.0.0.1:{self.server.server_port}"
        self.process = subprocess.Popen(
            [sys.executable, "-m", "nux.bridge"], encoding="utf-8",
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            env={**os.environ, "OLLAMA_HOST": host})
        self.addCleanup(self.process.stdout.close)
        self.addCleanup(self.process.wait, 5)
        self.addCleanup(self.process.kill)
        self.addCleanup(self.process.stdin.close)
        self.events = queue.Queue()
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        for line in self.process.stdout:
            self.events.put(json.loads(line))

    def command(self, cmd, **values):
        self.process.stdin.write(json.dumps({"cmd": cmd, **values}) + "\n")
        self.process.stdin.flush()

    def send(self, text="perché?", chat=1):
        self.command("send", chat=chat, model="m", text=text, thinking="high",
                     length="standard")

    def until(self, name):
        """Gli eventi ricevuti fino a quello cercato, compreso."""
        events = [self.events.get(timeout=10)]
        while events[-1]["event"] != name:
            events.append(self.events.get(timeout=10))
        return events

    def texts(self, events):
        return {e["kind"]: e["text"] for e in events if e["event"] == "delta"}

    def test_models_and_note(self):
        self.command("connect")
        self.assertEqual(self.until("models")[-1]["models"], [
            {"name": "m", "size": 5, "parameters": "9B", "quantization": "Q4"}])
        self.command("note", model="m", thinking="high")
        self.assertTrue(self.until("note")[-1]["approximate"])

    def test_answer_keeps_accents(self):
        self.server.chunks = [chunk(content="Perché sì"), chunk(reason="stop")]
        self.send()
        texts = self.texts(self.until("done"))
        self.assertEqual(texts["body"], "Perché sì")
        self.assertIn("token", texts["info"])

    def test_stop_then_send_again(self):
        self.server.hang = True
        self.send()
        self.assertTrue(self.server.waiting.wait(10))
        self.command("stop")
        self.assertEqual(self.texts(self.until("done"))["info"], "Interrotta")
        self.assertTrue(self.server.disconnected.wait(1))
        self.server.hang = False
        self.server.chunks = [chunk(content="Sì"), chunk(reason="stop")]
        self.send()
        self.assertEqual(self.texts(self.until("done"))["body"], "Sì")

    def test_stop_while_reasoning(self):
        self.server.chunks, self.server.hang = [chunk(thinking="penso")], True
        self.send()
        self.assertTrue(self.server.waiting.wait(10))
        self.command("stop")
        texts = self.texts(self.until("done"))
        self.assertEqual(texts, {"thought": "penso", "info": "Interrotta"})

    def test_models_appear_when_ollama_comes_back(self):
        self.server.off = True
        self.command("connect")
        self.assertIn("non risponde", self.until("offline")[-1]["text"])
        self.server.off = False
        self.assertEqual(len(self.until("models")[-1]["models"]), 1)

    def pull(self, *lines):
        self.server.chunks = lines
        self.command("pull", name="nuovo:1b")
        return self.task()

    def task(self):
        """Le frasi mostrate durante un download o una rimozione."""
        events = [self.events.get(timeout=10)]
        while events[-1].get("active") is not False:
            events.append(self.events.get(timeout=10))
        return [e["text"] for e in events if e["event"] == "task"]

    def test_pull_progress(self):
        texts = self.pull(
            {"status": "pulling manifest"},
            {"status": "pulling a", "digest": "a", "total": 90, "completed": 45},
            {"status": "pulling a", "digest": "a", "total": 90, "completed": 90},
            {"status": "pulling b", "digest": "b", "total": 10, "completed": 0},
            {"status": "verifying sha256 digest"}, {"status": "success"})
        self.assertEqual(texts, [
            "Scarico nuovo:1b: 50%", "Scarico nuovo:1b: 100%",
            "Scarico nuovo:1b: 90%", "Verifico il download…",
            "nuovo:1b installato"])

    def test_pull_unknown_model(self):
        texts = self.pull(
            {"error": "pull model manifest: file does not exist"})
        self.assertEqual(texts, [
            "Download fallito: modello non trovato, controlla il nome"])

    def test_remove_unloads_the_model_first(self):
        self.server.installed, self.server.loaded = ["m", "altro"], ["m"]
        self.command("remove", name="m")
        self.assertEqual(self.task(), ["Rimuovo m…", "m rimosso"])
        self.assertEqual(self.server.loaded, [])
        self.command("connect")
        names = [m["name"] for m in self.until("models")[-1]["models"]]
        self.assertEqual(names, ["altro"])

    def test_closing_the_interface_ends_the_process(self):
        self.server.hang = True
        self.send()
        self.assertTrue(self.server.waiting.wait(10))
        self.process.stdin.close()
        self.assertEqual(self.process.wait(5), 0)


if __name__ == "__main__":
    unittest.main()
