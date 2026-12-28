import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import local_cards
import local_trials
from report_values import verified_cases


class TestLocalCards(unittest.TestCase):
    def test_partial_verifier_result_keeps_fraction_but_rejects_invalid_counts(self):
        key = "workspace-18"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "actions.json").write_bytes(b"[]")
            src = root / "source" / key / "verifier/test_outputs.py"
            src.parent.mkdir(parents=True)
            src.write_bytes(b"# fixture")
            for i, result in enumerate(
                (
                    [0.5, 1, 4, "partial"],
                    [True, 1, 1, "bad score"],
                    [0.5, 0.5, 2, "bad count"],
                    [0.5, 0, True, "bad total"],
                )
            ):
                dest = root / str(i)
                dest.mkdir()
                reply = subprocess.CompletedProcess(
                    [], 0, b"GRADE " + json.dumps(result).encode(), b""
                )
                with (
                    self.subTest(result=result),
                    patch.object(local_trials, "BASE", root),
                    patch.object(local_trials, "PACK", root),
                    patch.object(local_trials, "validate"),
                    patch("subprocess.run", return_value=reply),
                ):
                    if i:
                        with self.assertRaises(ValueError):
                            local_trials.verify(
                                key, root, dest, local_trials.digest(src)
                            )
                        self.assertFalse((dest / "score.json").exists())
                    else:
                        grade = local_trials.verify(
                            key, root, dest, local_trials.digest(src)
                        )
                        self.assertEqual(
                            (grade["score"], grade["fraction"]), (0.5, 0.25)
                        )
                        self.assertEqual(
                            verified_cases(dest, grade)[1],
                            {key + "::delivery": "failure"},
                        )
                        for changes in (
                            dict(score=1),
                            dict(fraction=0.9),
                            dict(check_count=0),
                            dict(check_hits=True),
                        ):
                            with (
                                self.subTest(changes=changes),
                                self.assertRaises(ValueError),
                            ):
                                verified_cases(dest, dict(grade, **changes))

    def test_ordinary_card_needs_no_pack(self):
        with tempfile.TemporaryDirectory() as folder:
            card = Path(folder) / "example.md"
            card.write_text("---\n---\nExample", encoding="utf8")
            self.assertEqual(local_cards.read_card(card), "---\n---\nExample")

    def test_verified_body_and_mismatch(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(local_trials, "PACK", Path(folder)),
        ):
            name = next(iter(local_trials.TASKS))
            card = Path(folder) / (name + ".md")
            digest = hashlib.sha256(b"Line one\nLine two\n").hexdigest()
            card.write_bytes(
                f"---\ntest\n---\nlocal-prompt-sha256: {digest}\n".encode()
            )
            prompt = Path(folder) / name / "prompt.txt"
            prompt.parent.mkdir()
            with self.assertRaises(FileNotFoundError):
                local_cards.read_card(card)
            prompt.write_bytes(b"Line one  \r\nLine two")
            self.assertEqual(
                local_cards.read_card(card), "---\ntest\n---\nLine one\nLine two\n"
            )
            prompt.write_bytes(b"Changed")
            with self.assertRaises(ValueError):
                local_cards.read_card(card)
