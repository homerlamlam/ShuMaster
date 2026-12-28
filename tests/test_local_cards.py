import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import local_cards
import local_trials


class TestLocalCards(unittest.TestCase):
    def test_ordinary_card_needs_no_pack(self):
        with tempfile.TemporaryDirectory() as folder:
            card = Path(folder) / "example.md"
            card.write_text("---\n---\nExample", encoding="utf8")
            self.assertEqual(local_cards.read_card(card), "---\n---\nExample")

    def test_verified_body_and_mismatch(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(local_trials, "PACK", Path(folder)):
            name = next(iter(local_trials.TASKS))
            card = Path(folder) / (name + ".md")
            digest = hashlib.sha256(b"Line one\nLine two\n").hexdigest()
            card.write_bytes(f"---\ntest\n---\nlocal-prompt-sha256: {digest}\n".encode())
            prompt = Path(folder) / name / "prompt.txt"
            prompt.parent.mkdir()
            with self.assertRaises(FileNotFoundError):
                local_cards.read_card(card)
            prompt.write_bytes(b"Line one  \r\nLine two")
            self.assertEqual(local_cards.read_card(card), "---\ntest\n---\nLine one\nLine two\n")
            prompt.write_bytes(b"Changed")
            with self.assertRaises(ValueError):
                local_cards.read_card(card)
