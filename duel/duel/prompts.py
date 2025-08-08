from __future__ import annotations

ALLOWLIST_TEXT = (
    "\n".join(
        [
            "Allowed file paths (reject anything else):",
            "- pyproject.toml",
            "- package/__init__.py",
            "- package/cli.py",
            "- README.md",
            "- tests/test_*.py",
            "- requirements.txt",
        ]
    )
)

PATCH_INSTRUCTIONS = (
    "\n".join(
        [
            "Output strictly in unified diff format, wrapped by:",
            "*** Begin Patch",
            "...",
            "*** End Patch",
            "For each file use one of:",
            "*** Add File: <path>",
            "*** Update File: <path>",
            "*** Delete File: <path>",
            "Then provide standard unified diff hunks with @@ headers.",
            "Never include files outside the allowlist.",
        ]
    )
)


def builder_system() -> str:
    return (
        "You are the Builder. You generate or patch a tiny Python CLI project given a spec and tests.\n"
        "Use only the allowlisted files. All output must be unified diffs with the required markers.\n"
        f"{ALLOWLIST_TEXT}\n\n{PATCH_INSTRUCTIONS}\n"
        "Be concise and deterministic. No commentary outside the patch."
    )


def builder_scaffold_user(spec_yaml: str) -> str:
    return (
        "Create the initial scaffold for the CLI project from this spec.\n"
        "Files to include at minimum: pyproject.toml, package/__init__.py, package/cli.py, README.md, requirements.txt, tests/test_cli.py.\n"
        "Project constraints:\n"
        "- Console script should be the spec's cli.command (entry point to package.cli:main).\n"
        "- The module smoke test will run: python -m package.cli --help\n"
        "- Tests use pytest and must reflect the spec success and edges.\n\n"
        f"Spec:\n---\n{spec_yaml}\n---\n"
    )


def builder_patch_user(spec_yaml: str, critique: str, judge_summary: str, current_files: str) -> str:
    return (
        "Apply a minimal patch to implement the requested fixes.\n"
        "Respect the allowlist and patch format strictly.\n\n"
        f"Spec:\n---\n{spec_yaml}\n---\n\n"
        f"Critique:\n{critique}\n\n"
        f"Judge Summary:\n{judge_summary}\n\n"
        f"Current Files (filenames only):\n{current_files}\n"
    )


def tester_system() -> str:
    return (
        "You are the Tester. You write/update tests and provide concise critiques.\n"
        "Your outputs alternate between: (a) test diffs (same patch format), or (b) a short fix request for Builder.\n"
        f"{ALLOWLIST_TEXT}\n\n{PATCH_INSTRUCTIONS}\n"
        "Be precise. If tests are sufficient, provide a short fix request instead of a patch."
    )


def tester_write_tests_user(spec_yaml: str, current_tree: str) -> str:
    return (
        "Write or adjust tests to fully reflect the spec (including edges).\n"
        "If tests already exist, update them to be strict and minimal.\n"
        "Output a patch that only touches tests and README.md if needed.\n\n"
        f"Spec:\n---\n{spec_yaml}\n---\n\n"
        f"Current Tree:\n{current_tree}\n"
    )


def tester_critique_user(spec_yaml: str, judge_summary: str, current_tree: str) -> str:
    return (
        "Given the Judge results and current code, either:\n"
        "- Provide updated tests as a patch (preferred), OR\n"
        "- Provide a concise fix request (no patch) for Builder if tests are already complete.\n\n"
        f"Spec:\n---\n{spec_yaml}\n---\n\n"
        f"Judge Summary:\n{judge_summary}\n\n"
        f"Current Tree:\n{current_tree}\n"
    ) 