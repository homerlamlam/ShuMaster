"""Public domain selectors for the offline report and paired runner."""

import json
from pathlib import Path

PUBLIC_DOMAINS = ("sci", "med", "sec", "ind", "fin", "off", "dev", "mat")
FORMS = Path(__file__).resolve().parents[1] / "forms"


def selector():
    for key in (*PUBLIC_DOMAINS, "domains-all"):
        form = json.loads((FORMS / (key + ".json")).read_bytes())
        yield dict(id=key, label=form["title"], count=len(form["chosen"]))
