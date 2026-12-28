import unittest

from nux.llm.adapter import build
from nux.llm.capabilities import Capabilities


class AdapterTest(unittest.TestCase):
    def test_switch_only(self):
        caps = Capabilities(thinking=True)
        self.assertFalse(build(caps, "off", "standard").think)
        self.assertTrue(build(caps, "high", "standard").approximate)

    def test_levels_cannot_be_off(self):
        request = build(Capabilities(True, True), "off", "standard")
        self.assertEqual(request.think, "low")

    def test_no_thinking(self):
        request = build(Capabilities(), "medium", "short")
        self.assertIsNone(request.think)
        self.assertIn("passo passo", request.system)


if __name__ == "__main__":
    unittest.main()
