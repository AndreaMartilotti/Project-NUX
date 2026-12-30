"""Documenti lunghi: tutto deve arrivare al modello, in una o più letture."""
import re
import threading
import unittest
from unittest.mock import patch

from nux.core import attachments, context, reading
from nux.core.chat import AT_ONCE, Chat
from nux.llm.capabilities import Capabilities, _context

PAGES = 300
GB = 10**9


def document(pages, words):
    """Un PDF già letto, con un fatto diverso in ogni slide."""
    text = "\n\n".join(f"[Pagina {n}]\nFATTO-{n} " + "parola " * words
                       for n in range(1, pages + 1))
    return attachments._text("corso.pdf", 1, text)


class ReadingTest(unittest.TestCase):
    def setUp(self):
        context._used.clear()
        self.requests = []
        self.crowded = 0  # token oltre i quali gli appunti si interrompono
        self.blank = 0  # il blocco a cui il modello non risponde
        for target, value in (("client.stream_chat", self.model),
                              ("capabilities.detect", lambda model: Capabilities())):
            patcher = patch(f"nux.core.chat.{target}", value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def model(self, model, messages, think, stop, size, most=-1):
        """Come appunti ripete i fatti che trova."""
        self.requests.append((messages, size, most))
        text = messages[-1]["content"]
        self.assertLess(sum(attachments.text_tokens(m["content"])
                            for m in messages) + max(most, 4096), size + 1)
        if most > 0 and len(self.requests) != self.blank:
            yield "body", " ".join(re.findall(r"FATTO-\d+", text))
            if self.crowded and attachments.text_tokens(text) > self.crowded:
                yield "cut", ""
        elif most < 0:
            yield "body", "Riassunto"

    def ask(self, chat, text, files=(), most=131_072):
        pieces = list(chat.ask("m", text, "off", "standard", threading.Event(),
                               files=files, most=most))
        return {kind: "".join(p for k, p in pieces if k == kind)
                for kind in ("thought", "notice", "body")}

    def seen(self, index=-1):
        text = self.requests[index][0][-1]["content"]
        return {int(n) for n in re.findall(r"FATTO-(\d+)", text)}

    def test_ninety_slides_are_read_together(self):
        said = self.ask(Chat(), "Riassumi", [document(90, 100)])
        self.assertEqual(self.seen(), set(range(1, 91)))
        self.assertEqual((len(self.requests), self.requests[0][1]), (1, 32_768))
        self.assertEqual(said["notice"], "")
        self.assertIn("(p. 12)", self.requests[0][0][0]["content"])

    def test_longer_documents_are_read_in_blocks(self):
        for most in (131_072, 28_672, context.SMALL):
            self.requests, chat = [], Chat()
            said = self.ask(chat, "Riassumi", [document(PAGES, 200)], most)
            self.assertGreater(len(self.requests), 2)
            read = set().union(*(self.seen(i) for i in range(len(self.requests) - 1)))
            self.assertEqual(read, set(range(1, PAGES + 1)))
            self.assertEqual(self.seen(), read)  # gli appunti arrivano tutti
            self.assertIn("pagine 1-", said["thought"])
            self.assertEqual(said["notice"], "")
            # la domanda dopo rilegge appunti e pagine utili
            said = self.ask(chat, "Che cosa dice la slide 137?", most=most)
            earlier = "".join(m["content"] for m in self.requests[-1][0])
            self.assertIn("[Pagina 137]\nFATTO-137", earlier)
            self.assertIn("corso.pdf", said["notice"])

    def test_unread_block_is_reported(self):
        self.blank = 2
        said = self.ask(Chat(), "Riassumi", [document(PAGES, 200)])
        self.assertRegex(said["notice"], r"non ha letto pagine \d+-\d+")

    def test_cut_notes_are_taken_again_in_smaller_parts(self):
        self.crowded = 15_000
        said = self.ask(Chat(), "Riassumi", [document(PAGES, 200)])
        self.assertEqual(said["notice"], "")
        self.assertEqual(self.seen(), set(range(1, PAGES + 1)))
        self.requests, self.crowded = [], 1
        said = self.ask(Chat(), "Riassumi", [document(PAGES, 200)])
        self.assertIn("non sono completi", said["notice"])

    def test_stop_while_reading(self):
        stop, chat = threading.Event(), Chat()
        for kind, piece in chat.ask("m", "Riassumi", "off", "standard", stop,
                                    files=[document(PAGES, 200)], most=131_072):
            stop.set()
        self.assertEqual((len(self.requests), chat.history), (1, []))

    def test_blocks_lose_nothing(self):
        for text in (document(9, 3000).text, "riga di testo\n" * 5000, "x" * 50_000):
            blocks = reading.blocks(text, 1000)
            self.assertLessEqual(max(map(len, blocks)), 3000)
            joined = re.sub(r"\[Pagina \d+\]|\s", "", "".join(blocks))
            self.assertEqual(joined, re.sub(r"\[Pagina \d+\]|\s", "", text))

    def test_context_stays_on_the_gpu(self):
        qwen = _context({"general.architecture": "q", "q.context_length": 262_144,
                         "q.block_count": 33, "q.attention.head_count": 16,
                         "q.attention.head_count_kv": 4, "q.embedding_length": 4096,
                         "q.attention.key_length": 256, "q.full_attention_interval": 4,
                         "q.attention.value_length": 256})
        caps = Capabilities(context=qwen[0], token_bytes=qwen[1])
        gpu = 16_368 * 2**20
        self.assertEqual(context.limit(caps, 6.6 * GB, gpu), 131_072)
        self.assertEqual(context.limit(caps, 6.6 * GB, 0), context.SMALL)
        heavy = Capabilities(context=262_144, token_bytes=40 * 8 * 256 * 2)
        most = context.limit(heavy, 9.1 * GB, gpu)
        self.assertTrue(context.SMALL <= most < 40_000)
        self.assertEqual(context.choose("m", 20_000, 131_072), 32_768)
        self.assertEqual(context.choose("m", 10, 131_072), 32_768)
        self.assertGreater(AT_ONCE, 80 * 300)


if __name__ == "__main__":
    unittest.main()
