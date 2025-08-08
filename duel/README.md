# Duel: Builder–Tester AI Loop (Local, Ollama)

Duel orchestrates a two-model Builder–Tester loop to generate and refine a tiny Python CLI app from a YAML spec, with a deterministic Judge that runs tests in a sandbox.

## Requirements
- Python 3.10+
- Ollama running locally (`http://localhost:11434/`)
- Two local instruct models pulled (defaults):
  - `gemma:2b-instruct` (Builder)
  - `phi3:mini` (Tester)
- Python deps: see `requirements.txt`

## Install

1) Install and start Ollama, then pull models:
```
ollama pull gemma:2b-instruct
ollama pull phi3:mini
```

2) Create a virtualenv and install deps:
```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

3) (Optional) Install the package for a console script:
```
pip install -e .
```

## Run

The default spec is `specs/seed.yaml` for a `wcount` CLI.

Examples:
```
# Via module
python -m duel.controller --spec specs/seed.yaml --builder gemma:2b-instruct --tester phi3:mini --max-iters 5 --verbose

# Via console script (after editable install)
duel --spec specs/seed.yaml --builder gemma:2b-instruct --tester phi3:mini --max-iters 5 --verbose
```

## What it does
- Loads a YAML CLI app spec
- Builder generates scaffold as unified diffs (strict allowlist):
  - `pyproject.toml`, `package/__init__.py`, `package/cli.py`, `README.md`, `requirements.txt`, `tests/test_*.py`
- Tester writes/upgrades tests and critiques
- Judge runs in a sandbox (5s timeout):
  - `pytest`
  - optional `ruff` if installed (to catch undefined names)
  - smoke: `python -m package.cli --help`
- Loop continues until tests pass or `max_iters`

## Example output snippet (verbose)
```
Iter 1: Builder scaffold applied (6 files). Judge: 2/3 tests failing
Iter 2: Tester updated tests. Judge: 3/3 tests failing
Iter 3: Builder patch applied (1 file). Judge: 3/3 tests passing
Saved run log: runs/2024-01-01T12-34-56.json
```

## Notes
- All model outputs MUST be unified diffs, wrapped by `*** Begin Patch` / `*** End Patch`.
- Changes outside the allowlist are rejected.
- All builds/tests run in a temporary sandbox per iteration.
- No network calls except to local Ollama. 