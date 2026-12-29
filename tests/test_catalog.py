"""Prove della ricerca su Hugging Face, con risposte finte."""
import hashlib
import unittest
from unittest.mock import patch

import httpx
import ollama

from nux import bridge
from nux.core import hardware
from nux.llm import catalog, client
from tests.test_chat import ServerTest

GB = hardware.GB


def files(*names, size=5):
    return [{"rfilename": name, "size": size} for name in names]


class CatalogTest(unittest.TestCase):
    def answer(self, **paths):
        """Risponde a ogni percorso che contiene la chiave."""
        def get(url, **_):
            data = next(v for k, v in paths.items() if k in url)
            return httpx.Response(200, json=data,
                                  request=httpx.Request("GET", url))
        patcher = patch.object(httpx, "get", get)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_search_skips_what_cannot_be_installed(self):
        def model(name, *names, kind="text-generation"):
            return {"id": name, "downloads": 3, "gated": False,
                    "tags": ["gguf", "license:mit"], "pipeline_tag": kind,
                    "siblings": files(*names)}
        self.answer(api=[
            model("a/intero", "m-Q4_K_M.gguf"),
            model("a/diviso", "m-Q4_K_M-00001-of-00002.gguf",
                  "m-Q4_K_M-00002-of-00002.gguf"),
            model("a/solo-immagini", "mmproj-F16.gguf"),
            model("a/embedding", "m-Q8_0.gguf", kind="feature-extraction")])
        self.assertEqual(catalog.search("m"), [
            {"id": "a/intero", "downloads": 3, "license": "mit",
             "gated": False}])

    def versions(self, listed, *layers):
        self.answer(api={"siblings": listed}, manifests={"layers": [
            {"mediaType": f"application/vnd.ollama.image.{x}"}
            for x in layers]})
        return catalog.versions("a/m")

    def test_versions_names_and_sizes(self):
        found, template = self.versions(
            files("m-Q8_0.gguf", size=9) + files("m-Q4_K_M.gguf", size=5)
            + files("m-UD-Q4_K_XL.gguf", size=6)
            + files("m-UD-Q6_K.gguf", size=8) + files("mmproj-F16.gguf", size=1)
            + files("mtp-m-Q8_0.gguf", "MTP/m-Q8_0.gguf", size=1),
            "model", "template")
        self.assertTrue(template)
        self.assertEqual([(v["name"], v["size"]) for v in found], [
            ("hf.co/a/m:Q4_K_M", 6), ("hf.co/a/m:m-UD-Q4_K_XL.gguf", 7),
            ("hf.co/a/m:UD-Q6_K", 9), ("hf.co/a/m:Q8_0", 10)])

    def test_same_quantization_twice_uses_the_file_name(self):
        found, template = self.versions(
            files("uno-Q8_0.gguf", "due-Q8_0.gguf"), "model")
        self.assertFalse(template)
        self.assertEqual({v["name"] for v in found}, {
            "hf.co/a/m:uno-Q8_0.gguf", "hf.co/a/m:due-Q8_0.gguf"})

    def test_tiny_file_without_a_version_is_not_a_model(self):
        found, _ = self.versions(
            files("m-Q4_K_M.gguf", size=900) + files("m-Extra.gguf", size=1)
            + files("m.gguf", size=800), "model")
        self.assertEqual([v["label"] for v in found], ["m.gguf", "Q4_K_M"])

    def test_offline_message(self):
        events = []
        with patch.object(httpx, "get", side_effect=httpx.ConnectError("x")):
            bridge.Bridge(lambda **e: events.append(e))._search("m")
        self.assertIn("non risponde", events[0]["error"])


class LicenseTest(ServerTest):
    """Le licenze di Hugging Face, che Ollama non scarica da solo."""

    def pull(self, name):
        events, content = [], b"Apache"
        digest = "sha256:" + hashlib.sha256(content).hexdigest()

        def get(url, **_):
            request = httpx.Request("GET", url)
            if "/manifests/" in url:
                return httpx.Response(200, request=request, json={"layers": [
                    {"mediaType": "application/x.model", "digest": "sha256:1"},
                    {"mediaType": "application/x.license", "digest": digest}]})
            return httpx.Response(200, request=request, content=content)
        self.server.chunks = [{"status": "success"}]
        core = bridge.Bridge(lambda **e: events.append(e))
        core._managing.acquire()
        with patch.object(httpx, "get", get), \
                patch.object(ollama, "pull", client._quick().pull):
            core._pull(name)
        self.assertIn("installato", events[-1]["text"])
        return {digest: content}

    def test_licenses_are_given_to_ollama_before_the_download(self):
        self.assertEqual(self.pull("hf.co/a/m:Q8_0"), self.server.blobs)

    def test_models_of_ollama_need_nothing(self):
        self.pull("qwen3.5:9b")
        self.assertEqual(self.server.blobs, {})


class HardwareTest(unittest.TestCase):
    def test_fit(self):
        gpu, ram = 17 * GB, 16 * GB
        for size, expected in ((9, "gpu"), (16, "slow"), (40, "big")):
            self.assertEqual(hardware.fit(size * GB, gpu, ram), expected)
        self.assertEqual(hardware.fit(GB, 0, ram), "unknown")


if __name__ == "__main__":
    unittest.main()
