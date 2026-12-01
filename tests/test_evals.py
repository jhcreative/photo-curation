"""The eval record: every recorded score row names its model and prompt, the bar sits in code, the scorer counts what
it says it counts, and the public labels carry no private category or path. No network, no private data."""

import csv
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVALS = ROOT / "evals"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


score = _load("evals_score", EVALS / "score.py")


def _rows():
    p = EVALS / "runs" / "scores.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def test_every_score_row_names_its_model_and_prompt():
    rows = _rows()
    assert rows, "no recorded runs"
    for r in rows:
        assert r.get("model"), f"row {r.get('run')} lacks model"
        assert re.fullmatch(r"[0-9a-f]{64}", r.get("prompt_sha256") or ""), f"row {r.get('run')} lacks prompt_sha"
        assert re.fullmatch(r"[0-9a-f]{64}", r.get("gold_sha256") or ""), f"row {r.get('run')} lacks gold_sha"


def test_each_row_prompt_sha_matches_a_prompt_file_and_two_versions_ran():
    shas = {score.sha256_file(p): p.name for p in (EVALS / "prompts").glob("pick-v*.md")}
    for r in _rows():
        assert shas.get(r["prompt_sha256"]) == r["prompt"], f"{r['run']}: prompt file changed after the run"
    assert len({r["prompt_sha256"] for r in _rows()}) >= 2


@pytest.mark.parametrize("missing", ["model", "prompt_sha256"])
def test_append_refuses_a_row_without_model_or_prompt(missing, tmp_path, monkeypatch):
    monkeypatch.setattr(score, "SCORES", tmp_path / "scores.jsonl")
    row = {"model": "m", "prompt_sha256": "a" * 64, "gold_sha256": "b" * 64, "n": 1, "date": "2026-12-01"}
    row[missing] = ""
    with pytest.raises(ValueError):
        score.append(row)
    assert not (tmp_path / "scores.jsonl").exists()


def test_targets_live_in_code():
    assert {"precision", "recall_removed", "agreement", "complete"} <= set(score.TARGETS)


def test_scorer_counts_keep_as_positive_and_unanswered_as_incomplete():
    gold = {"a": {"label": "kept"}, "b": {"label": "removed"}, "c": {"label": "removed"}, "d": {"label": "kept"}}
    r = score.score({"a": "keep", "b": "keep", "c": "remove"}, gold)  # d unanswered
    assert (r["precision"], r["recall_removed"], r["agreement"]) == (0.5, 0.5, 0.667)
    assert r["unscored"] == 1 and r["complete"] is False and r["all_met"] is False


def test_wilson_interval_brackets_the_rate():
    lo, hi = score.wilson(209, 539)
    assert lo < 209 / 539 < hi and (lo, hi) == (0.348, 0.43)


def test_public_labels_hold_no_private_category_or_path():
    with open(EVALS / "jewelry" / "labels.tsv") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    assert rows
    for r in rows:
        assert re.fullmatch(r"[0-9a-f]{12}", r["id"])
        assert r["category"] not in {"W", "H", "S"}, "worn, in-hand and bench shots never go public"
        assert r["label"] in {"kept", "removed"}
        assert (r["label"] == "removed") == bool(r["removed_at"])
    text = (EVALS / "jewelry" / "labels.tsv").read_text()
    assert not re.search(r"/(Users|home)/|\.(jpe?g|png|psd|tiff?|gif)\b", text, re.I)


def test_eval_score_needs_no_key_and_reproduces_the_shipped_table(monkeypatch, capsys):
    """`python3 -m photocuration eval score`, recomputed on the 504 photos that ship in demo/heather/eval/."""
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from photocuration import evals_cli
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    rows = {r["prompt"] or "as run": r for r in evals_cli.rescore()}
    got = {k: (r["n"], r["tp_keep_kept"], r["fp_keep_removed"], r["fn_remove_kept"], r["tn_remove_removed"],
               r["precision"], r["recall_removed"], r["agreement"], r["all_met"]) for k, r in rows.items()}
    assert got == {  # evals/jewelry/baseline.md, "On the shipped set"
        "as run": (504, 188, 316, 0, 0, 0.373, 0.0, 0.373, False),
        "pick-v1.md": (504, 165, 290, 23, 26, 0.363, 0.082, 0.379, False),
        "pick-v2.md": (504, 114, 62, 74, 254, 0.648, 0.804, 0.730, True),
    }
    assert all(r["prompt_ok"] for r in rows.values())
    # The bar on the held-out half alone, where the v2 rubric was not counted from.
    assert {k: r["holdout_met"] for k, r in rows.items()} == {"as run": False, "pick-v1.md": False, "pick-v2.md": True}
    assert evals_cli.cli(["score"]) == 0
    assert "pick-v2.md (claude-sonnet-5-5)" in capsys.readouterr().out


def test_eval_run_refuses_without_a_key(monkeypatch):
    rerun = _load("evals_rerun", EVALS / "rerun.py")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="ANTHROPIC_API_KEY"):
        rerun.load_key(None)


def test_eval_run_reads_the_demo_set():
    rerun = _load("evals_rerun", EVALS / "rerun.py")
    photos = rerun.DemoSet()
    gold = score.load_gold()
    assert all(photos.has(i) for i in gold) and len(photos.rows) == len(gold)
    i = sorted(gold)[0]
    assert photos.dims(i)[0] > 0 and len(photos.b64(i)) > 1000
