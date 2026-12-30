"""Prove del ponte come lo usa l'interfaccia: un processo vero su stdin/stdout."""
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from tests.test_attachments import picture
from tests.test_chat import ServerTest, chunk


class BridgeTest(ServerTest):
    def setUp(self):
        super().setUp()
        host = f"http://127.0.0.1:{self.server.server_port}"
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name) / "Nux"
        self.environment = {**os.environ, "OLLAMA_HOST": host,
                            "NUX_DATA": str(self.data),
                            "LOCALAPPDATA": folder.name}
        self.start()

    def start(self):
        self.process = subprocess.Popen(
            [sys.executable, "-m", "nux.bridge"], encoding="utf-8",
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            env=self.environment)
        self.addCleanup(self.process.stdout.close)
        self.addCleanup(self.process.wait, 5)
        self.addCleanup(self.process.kill)
        self.addCleanup(self.process.stdin.close)
        self.events = queue.Queue()
        threading.Thread(target=self.read, daemon=True,
                         args=(self.process.stdout, self.events)).start()

    def restart(self):
        self.process.stdin.close()
        self.process.wait(5)
        self.start()

    def read(self, stdout, events):
        for line in stdout:
            events.put(json.loads(line))

    def command(self, cmd, **values):
        self.process.stdin.write(json.dumps({"cmd": cmd, **values}) + "\n")
        self.process.stdin.flush()

    def send(self, text="perché?", chat=1):
        self.command("send", chat=chat, title="Titolo", model="m", text=text, thinking="high",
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

    def save_profile(self, **values):
        self.command("profile", **values)
        return self.until("profile_saved")[-1]["error"]

    def test_profile_is_saved_and_reaches_the_model(self):
        self.assertEqual(self.save_profile(
            name=" Zoé ", job="", preferences="x" * 2000), "")
        self.server.off = True  # il profilo arriva anche con Ollama spento
        self.command("connect")
        saved = self.until("offline")[0]
        self.assertEqual((saved["event"], saved["name"], saved["error"]),
                         ("profile", "Zoé", ""))
        self.assertEqual(len(saved["preferences"]), 1000)
        self.server.chunks = [chunk(content="Sì"), chunk(reason="stop")]
        self.send()
        self.until("done")
        system = self.server.messages[0]
        self.assertEqual(system["role"], "system")
        self.assertIn("Zoé", system["content"])
        self.assertTrue(system["content"].endswith("ricontrolla."))

    def test_empty_profile_adds_nothing(self):
        self.save_profile(name="Zoé", job="", preferences="")
        self.save_profile(name="", job=" ", preferences="")
        self.server.chunks = [chunk(content="Sì"), chunk(reason="stop")]
        self.send()
        self.until("done")
        self.assertEqual(self.server.messages[0]["content"],
                         "Ragiona a fondo e ricontrolla.")

    def test_broken_profile_does_not_stop_the_chat(self):
        self.data.mkdir()
        (self.data / "profile.json").write_text("[1", encoding="utf-8")
        self.command("connect")
        self.assertIn("leggere", self.until("profile")[-1]["error"])
        self.server.chunks = [chunk(content="Sì"), chunk(reason="stop")]
        self.send()
        self.assertEqual(self.texts(self.until("done"))["body"], "Sì")

    def answer(self, text, question="perché?", chat=1):
        self.server.chunks = [chunk(thinking="penso"), chunk(content=text),
                              chunk(reason="stop")]
        self.send(question, chat)
        return self.until("done")

    def saved(self):
        self.command("connect")
        chats = self.until("chats")[-1]["chats"]
        self.until("models")
        return [(chat["id"], chat["title"]) for chat in chats]

    def turns(self, chat=1):
        self.command("open", chat=chat)
        return self.until("turns")[-1]["turns"]

    def test_chats_survive_a_restart(self):
        self.answer("Perché sì")
        self.answer("Altro", chat=2)
        self.answer("Di nuovo", "ancora?")
        self.restart()
        self.assertEqual(self.saved(), [(1, "Titolo"), (2, "Titolo")])
        first, second = self.turns()
        self.assertEqual((first["question"], first["thought"], first["body"],
                          first["model"]), ("perché?", "penso", "Perché sì", "m"))
        self.assertIn("token", first["info"])
        self.assertEqual(second["body"], "Di nuovo")
        self.answer("Fine", "e poi?")
        # il modello riceve la conversazione, ma non il ragionamento
        self.assertEqual([m["content"] for m in self.server.messages[1:]],
                         ["perché?", "Perché sì", "ancora?", "Di nuovo", "e poi?"])

    def test_startup_does_not_load_slow_libraries(self):
        code = ("import sys, nux.bridge; "
                "print({'ollama', 'httpx', 'asyncio', 'PIL', 'cv2'} & set(sys.modules))")
        loaded = subprocess.run([sys.executable, "-c", code], text=True,
                                capture_output=True, check=True).stdout
        self.assertEqual(loaded.strip(), "set()")

    def attach(self, name, data, file=1):
        path = self.data.parent / name
        path.write_bytes(data)
        self.command("attach", file=file, path=str(path))
        return self.until("attached")[-1]

    def test_attachments_reach_the_model_and_are_saved(self):
        note = self.attach("nota.txt", "La parola è girasole".encode())
        self.assertEqual((note["name"], note["kind"], note["error"]),
                         ("nota.txt", "text", ""))
        photo = self.attach("foto.png", picture(), 2)
        self.assertGreater(photo["tokens"], 500)
        self.server.chunks = [chunk(content="Sì"), chunk(reason="stop")]
        self.command("send", chat=1, title="T", model="m", text="Che cos'è?",
                     thinking="off", length="standard", files=[1, 2])
        self.until("done")
        first = self.server.messages[0]
        self.assertIn("girasole", first["content"])
        self.assertTrue(first["content"].endswith("Che cos'è?"))
        self.assertEqual(len(first["images"]), 1)
        self.restart()
        files = self.turns()[0]["files"]
        self.assertEqual([f["name"] for f in files], ["nota.txt", "foto.png"])
        self.assertTrue(files[1]["preview"])
        self.answer("Di nuovo", "ancora?")
        self.assertEqual(self.server.messages[1], first)
        # un modello che non vede le immagini riceve solo il testo
        self.server.capabilities = []
        self.restart()
        events = self.answer("Ok", "e ora?")
        self.assertNotIn("images", self.server.messages[1])
        self.assertIn("non legge le immagini", self.texts(events)["notice"])
        self.command("forget", chat=1)
        self.assertEqual(self.saved(), [])
        self.assertNotIn("girasole".encode(),
                         (self.data / "chats.db").read_bytes())

    def test_images_need_a_model_that_reads_them(self):
        self.server.capabilities = []
        self.command("note", model="m", thinking="off")
        self.assertFalse(self.until("note")[-1]["images"])
        self.attach("foto.png", picture())
        self.command("send", chat=1, title="T", model="m", text="?",
                     thinking="off", length="standard", files=[1])
        self.assertIn("non legge le immagini",
                      self.texts(self.until("done"))["error"])

    def test_refused_and_removed_attachments(self):
        refused = self.attach("a.exe", b"MZ\0")
        self.assertIn("non è supportato", refused["error"])
        self.attach("nota.txt", b"segreto")
        self.command("detach", file=1)
        self.answer("Sì")
        self.command("send", chat=1, title="T", model="m", text="?",
                     thinking="off", length="standard", files=[1])
        self.until("done")
        self.assertNotIn("segreto", json.dumps(self.server.messages))

    def create(self, answer, create="document", source=0, text="Scrivi", **more):
        self.server.chunks = [chunk(content=answer), chunk(reason="stop")]
        self.command("send", chat=1, title="T", model="m", text=text,
                     thinking="off", length="standard", create=create,
                     **{"from": source}, **more)
        events = self.until("done")
        return next((e for e in events if e["event"] == "created"), None)

    def test_created_file_versions_undo_and_save(self):
        first = self.create("# Lettera\n\nCara zia girasole")
        self.assertEqual((first["name"], first["error"]), ("Lettera", ""))
        second = self.create("# Lettera\n\nCaro zio", source=first["id"], text="Al zio")
        self.assertEqual(second["from"], first["id"])
        sent = self.server.messages
        self.assertIn("girasole", sent[-1]["content"])
        self.assertNotIn("girasole", json.dumps(sent[:-1]))  # non due volte
        self.assertIn("Markdown", sent[0]["content"])
        self.answer("Ok", "e ora?")
        self.assertIn("Caro zio", json.dumps(self.server.messages))
        self.assertNotIn("girasole", json.dumps(self.server.messages))
        self.command("undo", chat=1, id=second["id"])
        self.assertEqual(self.until("undone")[-1]["error"], "")
        for _ in range(2):  # anche dopo un riavvio
            self.answer("Ok", "e adesso?")
            self.assertIn("girasole", json.dumps(self.server.messages))
            self.assertNotIn("Caro zio", json.dumps(self.server.messages))
            self.restart()
        made = [turn["created"] for turn in self.turns()][:3]
        self.assertEqual([m and m["undone"] for m in made], [False, True, None])
        target = self.data.parent / "Mia lettera"
        self.command("export", id=first["id"], format="docx", action="save",
                     path=str(target))
        saved = self.until("exported")[-1]
        self.assertEqual(saved["error"], "")
        self.assertEqual(Path(saved["path"]).read_bytes()[:2], b"PK")
        self.command("export", id=first["id"], format="pdf", action="show")
        self.assertIn("Salva", self.until("exported")[-1]["error"])

    def test_code_cannot_be_opened(self):
        made = self.create("```python\nprint(1)\n```", "code")
        self.assertEqual(made["formats"], ["py"])
        self.command("export", id=made["id"], format="py", action="open")
        self.assertIn("solo salvare", self.until("exported")[-1]["error"])

    def test_suggestion_keeps_message_and_attachments(self):
        self.attach("nota.txt", b"girasole")
        request = dict(chat=1, title="T", model="m", text="Crea un pdf", files=[1],
                       thinking="off", length="standard", **{"from": 0})
        self.command("send", **request, create="")
        self.assertEqual(self.until("suggest")[-1]["kind"], "document")
        self.assertEqual(self.saved(), [])
        self.assertEqual(self.create("# X", text="Crea un pdf", files=[1])["name"], "X")
        self.assertIn("girasole", self.server.messages[-1]["content"])
        self.assertIsNone(self.create("Ciao", "none", text="Crea un pdf"))

    def test_empty_file_reports_an_error(self):
        made = self.create(" ")
        self.assertEqual(made["id"], 0)
        self.assertTrue(made["error"])

    def test_failed_and_interrupted_answers_after_a_restart(self):
        self.server.chunks = [{"error": "guasto"}]
        self.send("uno")
        self.until("done")
        self.server.chunks, self.server.hang = [chunk(content="Metà")], True
        self.send("due")
        self.assertTrue(self.server.waiting.wait(10))
        self.command("stop")
        self.until("done")
        self.server.waiting.clear()
        self.send("tre")
        self.assertTrue(self.server.waiting.wait(10))
        self.restart()  # Nux si chiude durante la risposta
        one, two, three = self.turns()
        self.assertTrue(one["error"])
        self.assertEqual((two["body"], two["info"]), ("Metà", "Interrotta"))
        self.assertEqual((three["question"], three["body"]), ("tre", ""))
        self.server.hang = False
        self.answer("Sì", "quattro")
        self.assertEqual([m["content"] for m in self.server.messages[1:]],
                         ["due", "Metà", "quattro"])

    def test_rename_and_delete(self):
        self.answer("Sì", "segretissimo")
        self.answer("Sì", chat=2)
        self.command("rename", chat=2, title="Nuovo «nome»")
        self.command("forget", chat=1)
        self.assertEqual(self.saved(), [(2, "Nuovo «nome»")])
        self.assertEqual(self.turns(1), [])
        self.assertNotIn(b"segretissimo", (self.data / "chats.db").read_bytes())

    def test_chat_deleted_while_answering_does_not_come_back(self):
        self.server.chunks, self.server.hang = [chunk(content="penso")], True
        self.send()
        self.assertTrue(self.server.waiting.wait(10))
        self.command("stop")
        self.command("forget", chat=1)
        self.until("done")
        self.assertEqual(self.saved(), [])

    def test_chat_works_without_the_saved_ones(self):
        self.data.mkdir()
        (self.data / "chats.db").write_text("non è un archivio " * 99)
        events = self.answer("Sì")
        self.assertEqual(self.texts(events)["body"], "Sì")
        self.assertIn("chat salvate", next(
            e["text"] for e in events if e["event"] == "unsaved"))
        self.answer("No", "ancora?")
        self.assertIn("Sì", json.dumps(self.server.messages, ensure_ascii=False))

    def wipe(self, profile_too):
        self.command("wipe", profile_too=profile_too)
        return self.until("wiped")[-1]["failed"]

    def test_wipe_leaves_nothing_of_the_conversations(self):
        local = self.data.parent
        for name in ("Ollama/server.log", "Ollama/server-2.log",
                     "Ollama/app.log", "CrashDumps/nux.exe.12.dmp",
                     "Ollama/db.sqlite", "CrashDumps/altro.exe.3.dmp"):
            (local / name).parent.mkdir(exist_ok=True)
            (local / name).write_text("x")
        for number, command in ((1, "-m nux.bridge"), (2, "altro.py")):
            (local / f"CrashDumps/python.exe.{number}.dmp").write_bytes(
                b"x" + command.encode("utf-16-le"))
        self.save_profile(name="Zoé", job="", preferences="")
        self.server.chunks = [chunk(content="Sì"), chunk(reason="stop")]
        self.server.loaded = ["m", "altro"]
        self.send("segreto")
        self.until("done")
        self.assertEqual(self.wipe(False), [])
        self.assertEqual(self.server.loaded, [])
        # restano i file degli altri programmi e il profilo
        left = {p.name for p in local.rglob("*") if p.is_file()}
        self.assertEqual(left, {"db.sqlite", "altro.exe.3.dmp",
                                "python.exe.2.dmp", "profile.json"})
        self.send("ciao")
        self.until("done")
        self.assertNotIn("segreto", json.dumps(self.server.messages))
        self.assertEqual(self.wipe(True), [])
        self.assertFalse((self.data / "profile.json").exists())

    def test_wipe_during_an_answer(self):
        self.server.chunks, self.server.hang = [chunk(content="penso")], True
        self.send()
        self.assertTrue(self.server.waiting.wait(10))
        self.assertEqual(self.wipe(False), [])
        self.assertTrue(self.server.disconnected.wait(1))
        self.assertFalse((self.data / "chats.db").exists())

    def test_wipe_reports_what_is_left(self):
        (self.data.parent / "Ollama/server.log").mkdir(parents=True)
        self.assertEqual(self.wipe(False), ["server.log"])

    def test_wipe_with_ollama_off(self):
        self.server.shutdown()
        self.server.server_close()
        self.assertEqual(self.wipe(False), [])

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
