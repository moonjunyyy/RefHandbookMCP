"""Runs a module of the site as an administrator runs it, in a container whose user is nobody's root but its own: what a file
is given to is the one id there is, so giving it away is passed by."""
import os
import runpy
import sys

if os.geteuid() != 0:
    os.geteuid = lambda: 0  # type: ignore[assignment]
    os.chown = os.lchown = lambda *a, **k: None  # type: ignore[assignment]
module, sys.argv = sys.argv[1], sys.argv[1:]
runpy.run_module(module, run_name="__main__", alter_sys=True)
