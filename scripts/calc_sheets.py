"""Windows CSV calculation adapter for the two ssconvert verifiers."""

import csv
import sys
from pathlib import Path
import ironcalc
from openpyxl import load_workbook

path = Path(sys.argv[1])
book = load_workbook(path, read_only=True)
engine = ironcalc.load_from_xlsx(str(path))
engine.evaluate()
for n, s in enumerate(book.worksheets):
    with (path.parent / ("sheet.csv." + str(n))).open(
        "w", newline="", encoding="utf8"
    ) as out:
        w = csv.writer(out)
        for r in range(1, s.max_row + 1):
            w.writerow(
                [engine.get_cell_value(n, r, c) for c in range(1, s.max_column + 1)]
            )
