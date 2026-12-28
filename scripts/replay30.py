"""Reconstruct selection from the frozen native pool without using run scores."""

import csv
import sys
from pathlib import Path

from local_io import atomic_csv
from local_io import read_json as read


def replay(root, banks):
    import tri_forms as tri

    manifest = read(root / "frozen.json")
    pool = set(manifest["eligible"])
    (bank,) = [
        b
        for b in read(banks)
        if pool.issubset({r["id"] for r in b["rows"]})
        and "train_off_trials" in b["rows"][0]
    ]
    rows = [r for r in bank["rows"] if r["id"] in pool]
    features = tri.features(rows, "train")
    selected = tri.select(rows, features, 30, 4096, manifest["seed"], True)["three"]
    if [rows[i]["id"] for i in selected] != manifest["chosen"]:
        raise ValueError("Selection does not match frozen form")
    write_selection(root / "report" / "selection.csv", rows, features, selected)


def write_selection(target, rows, features, selected):
    """Publish a complete row per eligible task, or keep the last export."""
    with atomic_csv(target) as f:
        w = csv.writer(f)
        w.writerow(
            [
                "task",
                "selected",
                "historical_pct",
                "difficulty_band_0_hardest",
                "model_gap_pp",
                "corrected_skill_signal_pp2",
            ]
        )
        for i, (row, p, b, m, s) in enumerate(zip(rows, *features, strict=True)):
            w.writerow(
                [
                    row["id"],
                    int(i in selected),
                    round(100 * p, 4),
                    b,
                    round(100 * m, 4),
                    round(10000 * s, 4),
                ]
            )


if __name__ == "__main__":
    replay(Path(sys.argv[1]), Path(sys.argv[2]))
