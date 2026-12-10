import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zapretcontrol import assistant, core  # noqa: E402


class AssistantBrainTest(unittest.TestCase):
    def test_greeting(self):
        result = assistant.LocalBrain().reply("привет")
        self.assertTrue(result["text"])
        self.assertIsNone(result["action"])

    def test_help(self):
        result = assistant.LocalBrain().reply("что ты умеешь")
        self.assertIn("добавь сайт", result["text"])

    def test_status_action(self):
        result = assistant.LocalBrain().reply("статус")
        self.assertEqual(result["action"]["name"], "status")

    def test_add_action(self):
        result = assistant.LocalBrain().reply("добавь сайт example.com")
        self.assertEqual(result["action"]["name"], "add")
        self.assertEqual(result["action"]["arg"], "example.com")

    def test_insult_polite(self):
        result = assistant.LocalBrain().reply("ты дурак")
        self.assertTrue(result["text"])


class SiteRootTest(unittest.TestCase):
    def test_prefix_stripped(self):
        self.assertEqual(core.site_root("https://www.example.com/foo"), "example.com")

    def test_subdomain_kept(self):
        self.assertEqual(core.site_root("cdn.example.com"), "cdn.example.com")


if __name__ == "__main__":
    unittest.main()