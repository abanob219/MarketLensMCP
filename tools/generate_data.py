"""Generate deterministic fictional price series; no network or market data."""
from datetime import date, timedelta
from pathlib import Path
import csv
import math
import random

def generate(root: Path):
    root.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20261228)
    d, t = date(2024, 1, 2), 0
    a, b, prev = 100., 82., 0.
    records = [[], []]
    while t < 420:
        if d.weekday() < 5:
            # Shared fictional factor plus autoregression, regime changes and independent noise.
            shared = rng.gauss(0, 0.006 if t < 250 else 0.014)
            regime = 0.0007 if t < 150 or t > 350 else -0.0003
            ra = regime + 0.18 * prev + shared + rng.gauss(0, .006) + .001 * math.sin(t / 11)
            rb = .0002 + .65 * shared + rng.gauss(0, .009)
            if t in {180, 310}: ra -= 0.07
            a *= 1 + ra; b *= 1 + rb; prev = ra
            records[0].append((d.isoformat(), f"{a:.6f}"))
            records[1].append((d.isoformat(), f"{b:.6f}"))
            t += 1
        d += timedelta(days=1)
    for name, rows in zip(("SYNTH_A.csv", "SYNTH_B.csv"), records):
        with (root / name).open("w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(("date", "close")); w.writerows(rows)

if __name__ == "__main__":
    generate(Path(__file__).resolve().parents[1] / "data")
