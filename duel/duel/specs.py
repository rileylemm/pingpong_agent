from __future__ import annotations

import io
import os
from typing import Any, Dict

import yaml


def load_spec(spec_path: str) -> Dict[str, Any]:
    if not os.path.exists(spec_path):
        raise FileNotFoundError(f"Spec file not found: {spec_path}")
    with io.open(spec_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError("Spec must be a YAML mapping")
    return data 