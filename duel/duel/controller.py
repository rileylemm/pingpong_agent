from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import shutil
import sys
import tempfile
from typing import Dict, List, Tuple

from .diff_utils import apply_patch_text, format_tree_listing, snapshot_allowed_tree
from .judge import judge_project
from .llm import LLMError, generate
from .prompts import (
    builder_patch_user,
    builder_scaffold_user,
    builder_system,
    tester_critique_user,
    tester_system,
    tester_write_tests_user,
)
from .specs import load_spec


def _now_stamp() -> str:
    return dt.datetime.now().strftime("%Y-%m-%dT%H-%M-%S")


def _ensure_runs_dir(repo_root: str) -> str:
    runs_dir = os.path.join(repo_root, "runs")
    os.makedirs(runs_dir, exist_ok=True)
    return runs_dir


def _write_json(path: str, data: Dict) -> None:
    with io.open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def _collect_current_files(work_dir: str) -> str:
    tree = format_tree_listing(work_dir)
    return tree


def run(
    spec_path: str,
    builder_model: str,
    tester_model: str,
    max_iters: int,
    verbose: bool,
    out_dir: str,
) -> Dict:
    repo_root = out_dir
    runs_dir = _ensure_runs_dir(repo_root)
    spec = load_spec(spec_path)
    spec_yaml = json.dumps(spec, indent=2)

    session_id = _now_stamp()
    session_dir = tempfile.mkdtemp(prefix=f"duel_run_{session_id}_")
    work_dir = os.path.join(session_dir, "work")
    os.makedirs(work_dir, exist_ok=True)

    history: List[Dict] = []

    def log(msg: str) -> None:
        if verbose:
            print(msg)

    # Iteration 0: Builder scaffold
    try:
        builder_out = generate(builder_model, builder_system(), builder_scaffold_user(spec_yaml))
    except LLMError as e:
        raise RuntimeError(f"Builder failed: {e}")
    changed = apply_patch_text(builder_out, work_dir)
    log(f"Iter 1: Builder scaffold applied ({len(changed)} files)")

    # Tester writes/updates tests
    current_tree = _collect_current_files(work_dir)
    try:
        tester_out = generate(tester_model, tester_system(), tester_write_tests_user(spec_yaml, current_tree))
    except LLMError as e:
        raise RuntimeError(f"Tester failed (write tests): {e}")

    # If tester responded with a patch, apply it; otherwise treat as critique text
    tester_is_patch = "*** Begin Patch" in tester_out and "*** End Patch" in tester_out
    critique_text = ""
    if tester_is_patch:
        changed = apply_patch_text(tester_out, work_dir)
        log(f"Iter 1: Tester tests applied ({len(changed)} files)")
    else:
        critique_text = tester_out.strip()
        log("Iter 1: Tester provided critique (no patch)")

    # Judge
    result = judge_project(work_dir)
    log(f"Iter 1 Judge: passed={result['passed']}")
    history.append({
        "iteration": 1,
        "who": "init",
        "judge": result,
        "work_tree": snapshot_allowed_tree(work_dir),
    })
    if result["passed"]:
        final = {
            "spec": spec,
            "history": history,
            "passed": True,
            "final_tree": snapshot_allowed_tree(work_dir),
        }
        out_path = os.path.join(runs_dir, f"{session_id}.json")
        _write_json(out_path, final)
        log(f"Saved run log: {out_path}")
        # Copy final into repo_root for visibility (optional)
        _copy_final_artifacts(work_dir, repo_root)
        return final

    # Loop for fixes
    for it in range(2, max_iters + 1):
        judge_summary = _summarize_judge(result)
        current_tree = _collect_current_files(work_dir)

        # Tester critique or test patch
        try:
            tester_out = generate(tester_model, tester_system(), tester_critique_user(spec_yaml, judge_summary, current_tree))
        except LLMError as e:
            raise RuntimeError(f"Tester failed (critique): {e}")

        if "*** Begin Patch" in tester_out and "*** End Patch" in tester_out:
            changed = apply_patch_text(tester_out, work_dir)
            log(f"Iter {it}: Tester tests updated ({len(changed)} files)")
        else:
            critique_text = tester_out.strip()
            # Builder fixes
            try:
                builder_out = generate(
                    builder_model,
                    builder_system(),
                    builder_patch_user(spec_yaml, critique_text, judge_summary, current_tree),
                )
            except LLMError as e:
                raise RuntimeError(f"Builder failed (patch): {e}")
            changed = apply_patch_text(builder_out, work_dir)
            log(f"Iter {it}: Builder patch applied ({len(changed)} files)")

        # Judge
        result = judge_project(work_dir)
        log(f"Iter {it} Judge: passed={result['passed']}")
        history.append({
            "iteration": it,
            "who": "tester_patch" if "*** Begin Patch" in tester_out else "builder_fix",
            "tester_output": tester_out,
            "judge": result,
            "work_tree": snapshot_allowed_tree(work_dir),
        })

        if result["passed"]:
            final = {
                "spec": spec,
                "history": history,
                "passed": True,
                "final_tree": snapshot_allowed_tree(work_dir),
            }
            out_path = os.path.join(runs_dir, f"{session_id}.json")
            _write_json(out_path, final)
            log(f"Saved run log: {out_path}")
            _copy_final_artifacts(work_dir, repo_root)
            return final

    # If we reach here, failed
    final = {
        "spec": spec,
        "history": history,
        "passed": False,
        "final_tree": snapshot_allowed_tree(work_dir),
    }
    out_path = os.path.join(runs_dir, f"{session_id}.json")
    _write_json(out_path, final)
    log(f"Saved run log: {out_path}")
    _copy_final_artifacts(work_dir, repo_root)
    return final


def _copy_final_artifacts(work_dir: str, repo_root: str) -> None:
    # Export the working project (allowed files) next to the repo root for inspection
    export_dir = os.path.join(repo_root, "last_work")
    if os.path.exists(export_dir):
        shutil.rmtree(export_dir)
    os.makedirs(export_dir, exist_ok=True)
    tree = snapshot_allowed_tree(work_dir)
    for rel, content in tree.items():
        abs_path = os.path.join(export_dir, rel)
        os.makedirs(os.path.dirname(abs_path) or export_dir, exist_ok=True)
        with open(abs_path, "w", encoding="utf-8") as f:
            f.write(content)


def _summarize_judge(result: Dict) -> str:
    lines: List[str] = [f"passed={result.get('passed', False)}"]
    for detail in result.get("details", []):
        name = detail.get("name", "")
        rc = detail.get("returncode", -1)
        lines.append(f"{name}: rc={rc}")
        if detail.get("stdout"):
            lines.append(f"stdout:\n{detail['stdout'][:1000]}")
        if detail.get("stderr"):
            lines.append(f"stderr:\n{detail['stderr'][:1000]}")
    return "\n".join(lines)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="duel", description="Two-model Builder–Tester AI loop with deterministic Judge")
    parser.add_argument("--spec", default="specs/seed.yaml", help="Path to YAML spec")
    parser.add_argument("--builder", default="gemma:2b-instruct", help="Builder Ollama model")
    parser.add_argument("--tester", default="phi3:mini", help="Tester Ollama model")
    parser.add_argument("--max-iters", type=int, default=5)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    # Determine repository root as the directory containing this package's parent (duel/..)
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))

    try:
        run(
            spec_path=args.spec,
            builder_model=args.builder,
            tester_model=args.tester,
            max_iters=args.max_iters,
            verbose=args.verbose,
            out_dir=repo_root,
        )
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main()) 