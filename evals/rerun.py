#!/usr/bin/env python3
"""E3: the recorded rerun. The same pick task through the API, scored against the reviewer's labels (George, 2026-12-01).

    ANTHROPIC_API_KEY=... python3 -m photocuration eval run --prompt evals/prompts/pick-v2.md [--limit N] [--model ID]
    ANTHROPIC_API_KEY=... python3 evals/rerun.py --prompt v2 [--limit N]          # the same thing, called directly

For every labelled image (evals/jewelry/labels.tsv) this sends demo/heather/eval/<id>.jpg, byte for byte the JPEG the
recorded runs sent (the original resized to at most 1024 px on the long edge and re-encoded from pixels only: no EXIF,
no GPS, no ICC), and asks the model keep or remove with a versioned prompt (evals/prompts/pick-<v>.md). The original's
pixel size, which pick-v2 names, comes from demo/heather/SOURCES.tsv. The reply is constrained to
{"decision": "keep" | "remove"}: no free text.

With --root <archive>, it reads the photographer's originals instead and makes that JPEG in memory (how the recorded
runs were made, before the demo set existed); the archive is not in this repo.

Writes evals/runs/<run id>/predictions.tsv (id, decision, tokens; resumable) and appends one row to
evals/runs/scores.jsonl with the model ID, prompt SHA-256, gold SHA-256, counts, scores, tokens and dollars.

Budget: USD 50 across every run ever recorded here. The running tally is the sum of cost_usd in scores.jsonl plus
this run's spend so far, and a request is not sent if its worst case would cross the cap.

The key comes from ANTHROPIC_API_KEY in the environment (or --key-file, a file holding ANTHROPIC_API_KEY=...) into the
client only; it is never printed.
No server-side model fallback is enabled: a refusal stays a refusal (counted unscored), so the model in the row is
the model that answered every scored photo.
"""
from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import io
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PIL import Image, ImageOps

EVALS = Path(__file__).resolve().parent
DEMO = EVALS.parent / "demo" / "heather"
sys.path.insert(0, str(EVALS))
sys.path.insert(0, str(EVALS / "jewelry"))
import score  # noqa: E402

BUDGET_USD = 50.0
# USD per million tokens, from Anthropic's published price list as cached 2026-11-03.
PRICES = {"claude-sonnet-5-5": (2.00, 10.00), "claude-opus-5-5": (4.00, 20.00), "claude-haiku-5-5": (0.10, 0.50)}
MAX_EDGE = 1024
MAX_TOKENS = 2048          # thinking is adaptive on this model; the answer itself is a few tokens
WORST_INPUT = 3000         # a 1024 px image is about 1,400 tokens; the prompt under 400
EFFORT = "low"             # a classification; low is the documented level for this shape of task
GALLERY_NAMES = {"rings": "Rings", "wedding-engagement": "Wedding & Engagement", "bespoke": "Bespoke",
                 "promo-bangles": "Bangles & Cuffs", "recent": "Recent work"}
SCHEMA = {"type": "object", "properties": {"decision": {"type": "string", "enum": ["keep", "remove"]}},
          "required": ["decision"], "additionalProperties": False}


def load_key(key_file: str | None) -> str:
    """ANTHROPIC_API_KEY from the environment, else from --key-file. Never printed, never written."""
    if key_file:
        for line in Path(key_file).expanduser().read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "ANTHROPIC_API_KEY":
                return v.strip().strip('"').strip("'")
        raise SystemExit("ANTHROPIC_API_KEY not found in the key file")
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise SystemExit("set ANTHROPIC_API_KEY in the environment (or pass --key-file); `eval score` needs no key")
    return key


class DemoSet:
    """The public photos: demo/heather/eval/<id>.jpg are the exact bytes the recorded runs sent."""

    def __init__(self, root: Path = DEMO):
        with open(root / "SOURCES.tsv", newline="") as f:
            rows = [r for r in csv.DictReader(f, delimiter="\t") if r["role"] == "eval"]
        self.root = root
        self.rows = {r["id"]: r for r in rows}

    def has(self, i: str) -> bool:
        return i in self.rows

    def dims(self, i: str) -> tuple[int, int]:
        return int(self.rows[i]["width"]), int(self.rows[i]["height"])

    def b64(self, i: str) -> str:
        return base64.standard_b64encode((self.root / self.rows[i]["file"]).read_bytes()).decode()


class PrivateSet:
    """The photographer's originals (--root): the same JPEG, made in memory."""

    def __init__(self, root: Path):
        import build_labels
        _, _, self.idmap = build_labels.build(root)
        self.arch = build_labels.Archive(root)

    def has(self, i: str) -> bool:
        return i in self.idmap

    def dims(self, i: str) -> tuple[int, int]:
        return self.arch.dims(self.idmap[i])

    def b64(self, i: str) -> str:
        return image_b64(self.arch.original(self.idmap[i]))


def image_b64(path: Path) -> str:
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)  # honour the orientation, then drop every tag by re-encoding pixels only
    im = im.convert("RGB")
    im.thumbnail((MAX_EDGE, MAX_EDGE))
    clean = Image.frombytes("RGB", im.size, im.tobytes())
    buf = io.BytesIO()
    clean.save(buf, "JPEG", quality=88)
    return base64.standard_b64encode(buf.getvalue()).decode()


def spent_so_far() -> float:
    """Every dollar recorded: scored runs (scores.jsonl) and smoke runs (spend.jsonl)."""
    total = 0.0
    for p in (score.SCORES, score.EVALS / "runs" / "spend.jsonl"):
        if p.exists():
            total += sum(json.loads(l).get("cost_usd", 0) or 0 for l in p.read_text().splitlines() if l.strip())
    return total


def prompt_path(p: str) -> Path:
    """'v2', 'pick-v2.md' or a path to the file."""
    if Path(p).exists():
        return Path(p).resolve()
    name = p if p.endswith(".md") else f"pick-{p}.md"
    q = EVALS / "prompts" / name
    if not q.exists():
        raise SystemExit(f"no prompt {p!r} (looked for {q.relative_to(EVALS.parent)})")
    return q


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="photocuration eval run")
    ap.add_argument("--prompt", required=True, help="v2, pick-v2.md or evals/prompts/pick-v2.md")
    ap.add_argument("--model", default="claude-sonnet-5-5")
    ap.add_argument("--limit", type=int, default=0, help="first N ids only (a smoke test; not appended as a score)")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--images", default=str(DEMO), help="the demo set (default demo/heather)")
    ap.add_argument("--root", default=None, help="the photographer's archive instead of the demo set (not in this repo)")
    ap.add_argument("--key-file", default=None, help="a file holding ANTHROPIC_API_KEY=... (default: the environment)")
    a = ap.parse_args(argv)
    if a.model not in PRICES:
        raise SystemExit(f"no price on record for {a.model!r}; the cost cap needs one (PRICES in evals/rerun.py)")
    pin, pout = PRICES[a.model]
    ppath = prompt_path(a.prompt)
    template = ppath.read_text()
    prompt_sha = score.sha256_file(ppath)
    version = ppath.stem.removeprefix("pick-")
    gold = score.load_gold()
    gold_sha = score.sha256_file(score.GOLD)

    photos = PrivateSet(Path(a.root).expanduser()) if a.root else DemoSet(Path(a.images))
    missing = [i for i in gold if not photos.has(i)]
    if missing:
        raise SystemExit(f"{len(missing)} labelled ids have no photo in the set; labels and photos disagree")
    ids = sorted(gold)[: a.limit] if a.limit else sorted(gold)

    run_id = f"{dt.date.today().isoformat()}-{a.model}-pick-{version}-{prompt_sha[:8]}" + (f"-limit{a.limit}" if a.limit else "")
    run = score.EVALS / "runs" / run_id
    run.mkdir(parents=True, exist_ok=True)
    pred_path = run / "predictions.tsv"
    done = {}
    if pred_path.exists():
        with open(pred_path) as f:
            done = {r["id"]: r for r in csv.DictReader(f, delimiter="\t")}
    tally = {"in": sum(int(r["input_tokens"]) for r in done.values()),
             "out": sum(int(r["output_tokens"]) for r in done.values())}
    lock = threading.Lock()
    prior = spent_so_far()

    def cost() -> float:
        return (tally["in"] * pin + tally["out"] * pout) / 1e6

    import anthropic  # only a live run needs the SDK
    client = anthropic.Anthropic(api_key=load_key(a.key_file), max_retries=4)
    new = not pred_path.exists()
    out = open(pred_path, "a")
    w = csv.writer(out, delimiter="\t", lineterminator="\n")
    if new:
        w.writerow(["id", "decision", "stop_reason", "input_tokens", "output_tokens"])
    stopped = []

    def one(i: str):
        worst = (WORST_INPUT * pin + MAX_TOKENS * pout) / 1e6
        with lock:
            if prior + cost() + worst > BUDGET_USD:
                stopped.append(i)
                return None
            tally["in"] += WORST_INPUT  # reserve, settled below
            tally["out"] += MAX_TOKENS
        gw, gh = photos.dims(i)
        text = template.format(gallery=GALLERY_NAMES[gold[i]["gallery"]], width=gw, height=gh)
        try:
            r = client.messages.create(
                model=a.model, max_tokens=MAX_TOKENS,
                output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
                messages=[{"role": "user", "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                 "data": photos.b64(i)}},
                    {"type": "text", "text": text}]}])
            uin, uout, stop = r.usage.input_tokens, r.usage.output_tokens, r.stop_reason
            dec = ""
            if stop != "refusal":
                txt = next((b.text for b in r.content if b.type == "text"), "")
                try:
                    dec = json.loads(txt).get("decision", "")
                except json.JSONDecodeError:
                    dec = ""
        except anthropic.BadRequestError as e:
            uin = uout = 0
            stop, dec = f"error {e.status_code}", ""
        with lock:
            tally["in"] += uin - WORST_INPUT
            tally["out"] += uout - MAX_TOKENS
            w.writerow([i, dec, stop, uin, uout])
            out.flush()
        return dec

    todo = [i for i in ids if i not in done]
    with ThreadPoolExecutor(a.workers) as ex:
        futs = [ex.submit(one, i) for i in todo]
        for n, f in enumerate(as_completed(futs), 1):
            f.result()
            if n % 50 == 0:
                print(f"{n}/{len(todo)}  run ${cost():.2f}  all runs ${prior + cost():.2f}", flush=True)
    out.close()
    if stopped:
        print(f"BUDGET: stopped before {len(stopped)} requests; the cap is USD {BUDGET_USD}", flush=True)

    pred = score.read_predictions(run)
    sub = {i: gold[i] for i in ids}
    res = score.score(pred, sub)
    row = {"run": run_id, "model": a.model, "prompt": ppath.name, "prompt_sha256": prompt_sha,
           "gold": "evals/jewelry/labels.tsv", "gold_sha256": gold_sha, "effort": EFFORT, "max_edge_px": MAX_EDGE,
           **{k: v for k, v in res.items()},
           "refusals": sum(1 for l in csv.DictReader(open(pred_path), delimiter="\t") if l["stop_reason"] == "refusal"),
           "input_tokens": tally["in"], "output_tokens": tally["out"], "cost_usd": round(cost(), 4),
           "price_per_mtok_usd": [pin, pout], "budget_usd_total": BUDGET_USD,
           "spent_usd_all_runs": round(prior + cost(), 4),
           "images": "private archive" if a.root else "demo/heather/eval",
           "date": dt.datetime.now(dt.UTC).isoformat(timespec="seconds")}
    (run / "score.json").write_text(json.dumps(row, indent=1) + "\n")
    if a.limit:
        print("smoke run (--limit): score.json written, not appended to scores.jsonl")
        # a smoke run still spent money: record it so the budget tally stays honest
        with open(score.EVALS / "runs" / "spend.jsonl", "a") as f:
            f.write(json.dumps({"run": run_id, "model": a.model, "cost_usd": row["cost_usd"], "date": row["date"]}) + "\n")
    else:
        score.append(row)
    show = {k: row[k] for k in ("model", "prompt", "n", "scored", "precision", "recall_removed", "agreement",
                                 "keep_rate", "cost_usd", "spent_usd_all_runs", "all_met")}
    print(json.dumps(show, indent=1))


if __name__ == "__main__":
    main()
