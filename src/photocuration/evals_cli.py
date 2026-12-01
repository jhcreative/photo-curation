"""The model-versus-person scores, from the command line.

    python3 -m photocuration eval score [--json]        re-score every recorded run against the labels; no API key
    python3 -m photocuration eval run --prompt evals/prompts/pick-v2.md [--limit N] [--model ID]
                                                        rerun the pick task on demo/heather/eval/ (needs
                                                        ANTHROPIC_API_KEY in the environment and the `anthropic` SDK)

`score` reads evals/runs/<run>/predictions.tsv (the model's keep or remove for each photo, as recorded) and scores it
against evals/jewelry/labels.tsv with evals/score.py, beside the as-run baseline (Claude's original picks, which kept
every photo). Smoke runs (a --limit in the run's name) are left out. `run` is evals/rerun.py, with its cost cap.

Both live in evals/ at the repo root, next to the labels they score, so this needs a clone of the repo, not only the
installed package.

Provenance: new in this repo; it wraps the eval harness in evals/ (score.py, rerun.py).
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVALS = ROOT / "evals"


def _load(name: str):
    path = EVALS / f"{name}.py"
    if not path.exists():
        raise SystemExit(f"{path.relative_to(ROOT)} not found: `eval` runs from a clone of the repo")
    if str(EVALS) not in sys.path:
        sys.path.insert(0, str(EVALS))
    spec = importlib.util.spec_from_file_location(f"photocuration_evals_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rescore() -> list[dict]:
    """One row per recorded full run, plus the as-run baseline first. Every number recomputed here, now."""
    score = _load("score")
    gold = score.load_gold()
    prompts = {score.sha256_file(p): p.name for p in (EVALS / "prompts").glob("*.md")}
    rows = [{"run": "as run, in chat (Claude's original picks)", "model": "Claude in chat, November 2026",
             "prompt": "", "prompt_ok": True, **score.score({i: "keep" for i in gold}, gold)}]
    for d in sorted((EVALS / "runs").iterdir()):
        if not (d / "predictions.tsv").exists() or "-limit" in d.name:
            continue
        meta = json.loads((d / "score.json").read_text()) if (d / "score.json").exists() else {}
        sha = meta.get("prompt_sha256", "")
        rows.append({"run": d.name, "model": meta.get("model", "?"), "prompt": meta.get("prompt", "?"),
                     "prompt_ok": prompts.get(sha) == meta.get("prompt"),
                     **score.score(score.read_predictions(d), gold)})
    return rows


def table(rows: list[dict]) -> str:
    def ci(v):
        return f"{v[0]:.3f}-{v[1]:.3f}" if v else ""

    def f3(v):
        return "" if v is None else f"{v:.3f}"

    head = ["Run", "n", "Precision (95%)", "Removals caught", "Agreement", "Keeps", "Held-out prec. / agr.", "Bar"]
    out = [head]
    for r in rows:
        removed = r["fp_keep_removed"] + r["tn_remove_removed"]
        h = r["holdout"]
        name = r["prompt"] or r["run"]
        if r["prompt"]:
            name = f"{r['prompt']} ({r['model']})" + ("" if r["prompt_ok"] else " PROMPT FILE CHANGED SINCE THE RUN")
        out.append([name, str(r["scored"]) + ("" if r["complete"] else f" of {r['n']}"),
                    f"{f3(r['precision'])} ({ci(r['precision_ci95'])})",
                    f"{r['tn_remove_removed']} of {removed}, {f3(r['recall_removed'])}",
                    f3(r["agreement"]), str(r["tp_keep_kept"] + r["fp_keep_removed"]),
                    f"{f3(h['precision'])} / {f3(h['agreement'])}",
                    ("met" if r["all_met"] else "not met") + ("; held-out " + ("met" if r.get("holdout_met") else "not met"))])
    w = [max(len(row[i]) for row in out) for i in range(len(head))]
    lines = ["  ".join(c.ljust(w[i]) for i, c in enumerate(row)).rstrip() for row in out]
    lines.insert(1, "  ".join("-" * x for x in w))
    return "\n".join(lines)


def cli(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0 if argv else 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "score":
        rows = rescore()
        if "--json" in rest:
            print(json.dumps(rows, indent=1))
            return 0
        score = _load("score")
        gold = score.load_gold()
        kept = sum(g["label"] == "kept" for g in gold.values())
        print(f"labels: evals/jewelry/labels.tsv, {len(gold)} photos ({kept} kept, {len(gold) - kept} removed by the"
              f" reviewer); sha256 {score.sha256_file(score.GOLD)[:12]}")
        print(f"bar (evals/score.py TARGETS): {', '.join(f'{k} {v}' for k, v in score.TARGETS.items())}\n")
        print(table(rows))
        print("\nPrecision: of the photos the model would keep, the share the reviewer kept. Held-out: ids 8-f, the"
              " half pick-v2's rubric was not counted from.")
        return 0
    if cmd == "run":
        _load("rerun").main(rest)
        return 0
    print(f"unknown eval command {cmd!r}\n{__doc__}", file=sys.stderr)
    return 2
