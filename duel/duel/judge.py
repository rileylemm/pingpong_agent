from __future__ import annotations

import json
import os
import shutil
from typing import Dict, List

from . import sandbox


def _maybe_run_ruff(sbx_dir: str) -> dict:
    if shutil.which("ruff") is None:
        return {"skipped": True}
    res = sandbox.run_command(["ruff", "check", ".", "--select", "F"], cwd=sbx_dir)
    return {
        "command": res.command,
        "returncode": res.returncode,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "skipped": False,
        "passed": res.returncode == 0,
    }


def _run_pytest(sbx_dir: str) -> dict:
    res = sandbox.run_command(["pytest", "-q"], cwd=sbx_dir)
    return {
        "command": res.command,
        "returncode": res.returncode,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "passed": res.returncode == 0,
    }


def _run_smoke(sbx_dir: str) -> dict:
    # We avoid requiring package/__main__.py by running module package.cli
    res = sandbox.run_command(["python", "-m", "package.cli", "--help"], cwd=sbx_dir)
    return {
        "command": res.command,
        "returncode": res.returncode,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "passed": res.returncode == 0,
    }


def judge_project(src_dir: str) -> Dict:
    """Copy to a sandbox and run checks. Returns a structured result."""
    sbx = sandbox.create_sandbox(src_dir)
    try:
        smoke = _run_smoke(sbx)
        tests = _run_pytest(sbx)
        ruff = _maybe_run_ruff(sbx)
        passed = smoke.get("passed", False) and tests.get("passed", False) and (ruff.get("skipped", False) or ruff.get("passed", False))
        details: List[dict] = [
            {"name": "smoke", **smoke},
            {"name": "pytest", **tests},
            {"name": "ruff", **ruff},
        ]
        return {"passed": passed, "details": details}
    finally:
        # Cleanup sandbox directory
        try:
            shutil.rmtree(sbx)
        except Exception:
            pass 