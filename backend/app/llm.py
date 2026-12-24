"""Один клиент для OpenAI-совместимых /chat/completions (xAI Grok, GoRouter и т.п.)."""
from __future__ import annotations

import httpx

from .config import Settings


def chat(settings: Settings, system: str, user: str, max_tokens: int = 1600) -> str:
    """Текст ответа модели. Любая ошибка сети/ключа поднимается: решает вызывающий (у всех есть текст без ИИ)."""
    if not settings.llm_api_key:
        raise RuntimeError("LLM_API_KEY не задан")
    base = settings.llm_base_url.rstrip("/")
    if not base.endswith("/v1"):
        base += "/v1"
    resp = httpx.post(
        base + "/chat/completions",
        headers={"Authorization": f"Bearer {settings.llm_api_key}"},
        json={
            "model": settings.llm_model,
            "temperature": 0.4,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        },
        timeout=90,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()
