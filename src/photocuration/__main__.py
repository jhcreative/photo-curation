"""python3 -m photocuration <command> [options]

Archive (the engine):
  demo                       the whole pipeline on demo/heather/, end to end, into out/ (git-ignored), with a check of
                             how many old versions it paired back to their originals (demo/heather/SOURCES.tsv)
  ingest                     copy the config's source folders into the library, one original per SHA-256
  build                      file the catalog into the config's galleries (manifest.tsv each)
  quality                    measure every photo and sort it into ready / upscale / look / cut
  dedupe candidates|score    near-repeat groups and group sheets; then keepers for the confirmed groups
  sheets make|apply FILE     contact sheets for a model to tag; record what it said
  review [--render] [--no-open]   the localhost review page; removals logged to removed.tsv
  edit [--no-open]           the hand crop and tone editor, http://127.0.0.1:8771/crop/ (the review server);
                             non-destructive: results to <workspace>/crop/out/, originals untouched; `crop` is the same
  upscale-qc [stage] [--stand-in] the 100% check of an upscaler's results
Other uses:
  commons "<plant>"          public-domain article images from Wikimedia Commons (photocuration.commons)
  eval ...                   the model-versus-person scores (photocuration.evals_cli)

Every command takes --config FILE (TOML or JSON). Without it: ./photocuration.toml, else demo/heather/photocuration.toml.
"""
from __future__ import annotations

import importlib
import importlib.util
import sys

from . import config as config_mod


def _pop(argv: list[str], flag: str, has_value: bool = False):
    if flag not in argv:
        return None
    i = argv.index(flag)
    if has_value:
        if i + 1 >= len(argv):
            raise SystemExit(f"{flag} needs a value")
        v = argv[i + 1]
        del argv[i:i + 2]
        return v
    del argv[i]
    return True


def _delegate(module: str, argv: list[str]) -> int:
    """Hand over to another lane's module, or say plainly that it isn't built."""
    if importlib.util.find_spec(f"photocuration.{module}") is None:
        print(f"photocuration.{module}: not built yet", file=sys.stderr)
        return 2
    mod = importlib.import_module(f"photocuration.{module}")
    if not hasattr(mod, "cli"):
        print(f"photocuration.{module}: not built yet (no cli())", file=sys.stderr)
        return 2
    return int(mod.cli(argv) or 0)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0 if argv else 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "commons":
        return _delegate("commons", rest)
    if cmd == "eval":
        return _delegate("evals_cli", rest)

    cfg = config_mod.load(config_mod.find(_pop(rest, "--config", True)))
    from .archive import dedupe, demo, galleries, ingest, quality, review, sheets, upscale_qc

    if cmd == "demo":
        demo.run(cfg)
    elif cmd == "ingest":
        ingest.ingest(cfg)
    elif cmd == "build":
        galleries.build(cfg)
    elif cmd == "quality":
        quality.run(cfg)
    elif cmd == "dedupe":
        sub = rest[0] if rest else "candidates"
        for g in cfg.galleries():
            {"candidates": lambda n: dedupe.candidates(cfg, n), "score": lambda n: dedupe.score(cfg, n)}[sub](g["name"])
    elif cmd == "sheets":
        sub = rest[0] if rest else "make"
        if sub == "make":
            per = _pop(rest, "--per", True)
            sheets.make(cfg, int(per) if per else None)
        elif sub == "apply" and len(rest) > 1:
            sheets.apply(cfg, rest[1])
        else:
            raise SystemExit("sheets make [--per N] | sheets apply NNN.json")
    elif cmd == "review":
        if _pop(rest, "--render"):
            for p in review.render_all(cfg):
                print(p)
        else:
            review.serve(cfg, open_browser=not _pop(rest, "--no-open"))
    elif cmd in ("edit", "crop"):
        review.serve(cfg, open_browser=not _pop(rest, "--no-open"), start="/crop/")
    elif cmd == "upscale-qc":
        if rest and rest[0] == "stage":
            upscale_qc.stage(cfg)
        else:
            upscale_qc.run(cfg, standin=bool(_pop(rest, "--stand-in")))
    else:
        print(f"unknown command {cmd!r}\n{__doc__}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
