"""Score a model's keep/remove calls against the reviewer's labels (George, 2026-12-01).

    python3 evals/score.py <run dir>          # rescore a recorded run; does not append

Provenance: the shape follows rockstar-reels' `score.py` (a TARGETS bar in code, one JSON line per run in
runs/scores.jsonl); no code is copied.

The gold is evals/jewelry/labels.tsv: every image Claude picked into a gallery, labelled kept or removed by one
reviewer. The task is binary: keep or remove. Positive class = keep, so precision reads the same way as the as-run
baseline (evals/jewelry/baseline.md: of the photos the model would put in the gallery, the share the reviewer kept).

    precision       kept by the reviewer / called keep by the model
    recall_removed  called remove by the model / removed by the reviewer   (how many of his removals it catches)
    agreement       same call / scored
    keep_rate       called keep / scored

A refusal or an unreadable reply is a miss, never a silent drop: it is counted in `unscored` and the run's `complete`
is false, which fails the bar.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import sys
from pathlib import Path

EVALS = Path(__file__).resolve().parent
GOLD = EVALS / "jewelry" / "labels.tsv"
SCORES = EVALS / "runs" / "scores.jsonl"

# The bar (George, 2026-12-01): "the model's first cut is worth handing to a person". The as-run picks kept everything
# and scored precision 0.388 (209 of 539, the set before the last 35 photos came out; 0.373 on the 504 that ship);
# a rerun earns the bar when at least 6 in 10 of its keeps survive the reviewer, it catches at least 6 in 10 of his
# removals, it agrees on 7 in 10 photos overall, and every photo got an answer. Set before any rerun was scored; not
# tuned to the results.
TARGETS = {
    "precision": 0.60,
    "recall_removed": 0.60,
    "agreement": 0.70,
    "complete": True,
}

# Rows without these are not evidence (tests/test_evals.py fails on any such row).
REQUIRED = ("model", "prompt_sha256", "gold_sha256", "n", "date")


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float] | None:
    """Wilson score interval for k successes in n trials (95% by default)."""
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 3), round(c + h, 3))


def load_gold(path: Path = GOLD) -> dict[str, dict]:
    with open(path) as f:
        return {r["id"]: r for r in csv.DictReader(f, delimiter="\t")}


def half(i: str) -> str:
    """The fixed split v2's rubric was derived on: ids starting 0-7 derive, 8-f hold out."""
    return "derive" if int(i[0], 16) < 8 else "holdout"


def metrics(pred: dict[str, str], gold: dict[str, dict]) -> dict:
    """pred: id -> 'keep' | 'remove' | anything else (unscored)."""
    tp = fp = fn = tn = un = 0
    for i, g in gold.items():
        p = pred.get(i)
        kept = g["label"] == "kept"
        if p not in ("keep", "remove"):
            un += 1
        elif p == "keep":
            tp += kept
            fp += not kept
        else:
            fn += kept
            tn += not kept
    scored = tp + fp + fn + tn
    removed = fp + tn
    r = {
        "n": len(gold), "scored": scored, "unscored": un, "complete": un == 0,
        "tp_keep_kept": tp, "fp_keep_removed": fp, "fn_remove_kept": fn, "tn_remove_removed": tn,
        "precision": round(tp / (tp + fp), 3) if tp + fp else None,
        "precision_ci95": wilson(tp, tp + fp),
        "recall_removed": round(tn / removed, 3) if removed else None,
        "recall_removed_ci95": wilson(tn, removed),
        "agreement": round((tp + tn) / scored, 3) if scored else None,
        "agreement_ci95": wilson(tp + tn, scored),
        "keep_rate": round((tp + fp) / scored, 3) if scored else None,
    }
    return r


def score(pred: dict[str, str], gold: dict[str, dict] | None = None) -> dict:
    gold = gold if gold is not None else load_gold()
    res = metrics(pred, gold)
    for h in ("derive", "holdout"):
        sub = {i: g for i, g in gold.items() if half(i) == h}
        m = metrics(pred, sub)
        res[h] = {k: m[k] for k in ("n", "scored", "precision", "precision_ci95", "recall_removed", "agreement")}
    res["meets"] = {k: _meets(res.get(k), v) for k, v in TARGETS.items()}
    res["all_met"] = all(res["meets"].values())
    # The bar again on the held-out half alone: pick-v2's rubric was counted from the other half, so its whole-set
    # score flatters it. A reader needs both verdicts side by side (Toby's cold review, 2026-12-01).
    hm = res["holdout"]
    res["holdout_met"] = all(_meets(hm.get(k), v) for k, v in TARGETS.items() if not isinstance(v, bool))
    return res


def _meets(v, target) -> bool:
    if isinstance(target, bool):
        return v is target
    return v is not None and v >= target


def append(row: dict) -> None:
    missing = [k for k in REQUIRED if not row.get(k)]
    if missing:
        raise ValueError(f"score row lacks {missing}; not recorded")
    SCORES.parent.mkdir(exist_ok=True)
    with open(SCORES, "a") as f:
        f.write(json.dumps(row) + "\n")


def read_predictions(run: Path) -> dict[str, str]:
    with open(run / "predictions.tsv") as f:
        return {r["id"]: r["decision"] for r in csv.DictReader(f, delimiter="\t")}


if __name__ == "__main__":
    r = score(read_predictions(Path(sys.argv[1])))
    print(json.dumps(r, indent=1))
