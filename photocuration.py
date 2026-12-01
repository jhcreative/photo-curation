"""Lets `python3 -m photocuration ...` run from the root of a fresh clone, before (or without) `pip install -e .`.

The package lives in src/photocuration (the src layout keeps tests honest about what is installed). Run as a module,
this file puts src/ first on the path and hands over to the real package's __main__; imported, it replaces itself
with the real package. Nothing else lives here.
"""
import importlib
import os
import runpy
import sys

_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
# src/ must come first even when it is already on the path (PYTHONPATH=src): otherwise the root directory, ahead of
# it, finds this file again and the import below recurses.
while _SRC in sys.path:
    sys.path.remove(_SRC)
sys.path.insert(0, _SRC)

if __name__ == "__main__":
    runpy.run_module("photocuration", run_name="__main__", alter_sys=True)
else:
    del sys.modules[__name__]
    sys.modules[__name__] = importlib.import_module(__name__)
