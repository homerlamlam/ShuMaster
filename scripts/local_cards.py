"""Resolve locally licensed prompts without bundling raw task text in Git."""
import hashlib


def read_card(card):
    text = card.read_text("utf8")
    marker = "\n---\nlocal-prompt-sha256: "
    if marker not in text:
        return text
    header, expected = text.split(marker, 1)
    from local_trials import PACK, TASKS
    if card.stem not in TASKS:
        raise ValueError("Unknown external card")
    source = PACK / card.stem / "prompt.txt"
    raw = source.read_text("utf8")
    body = "\n".join(line.rstrip() for line in raw.splitlines()) + "\n"
    if hashlib.sha256(body.encode()).hexdigest() != expected.strip():
        raise ValueError("Local task prompt changed: " + card.stem)
    return header + "\n---\n" + body
