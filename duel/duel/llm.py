from __future__ import annotations

from typing import Optional
import requests

OLLAMA_URL = "http://localhost:11434"


class LLMError(RuntimeError):
    pass


def generate(
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.2,
    timeout: float = 60.0,
) -> str:
    """
    Call local Ollama using /api/chat to get a non-streamed response.
    """
    url = f"{OLLAMA_URL}/api/chat"
    try:
        response = requests.post(
            url,
            json={
                "model": model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "options": {"temperature": temperature},
            },
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise LLMError(f"Failed to reach Ollama at {url}: {exc}") from exc

    if response.status_code != 200:
        raise LLMError(f"Ollama error {response.status_code}: {response.text}")

    data = response.json()
    msg = data.get("message") or {}
    content: Optional[str] = msg.get("content") if isinstance(msg, dict) else None
    if not content:
        # Some models return choices or alternate shapes; be strict and fail.
        raise LLMError("Empty content from Ollama response")
    return content 