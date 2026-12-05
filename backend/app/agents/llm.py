"""OpenAI-compatible chat LLM client. Configuration comes ONLY from .env.

If the model does not support tool calling, the request fails gracefully and the
backend falls back to the deterministic domain planner. No model IDs are
hardcoded.
"""
from __future__ import annotations

import json
import time
from typing import Any

import httpx

from ..config import settings


class LLMError(RuntimeError):
    pass


def chat_completion(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if not settings.llm_configured:
        raise LLMError("LLM is not configured (LLM_BASE_URL / LLM_API_KEY / LLM_MODEL)")
    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    payload: dict[str, Any] = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": 0.2,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    # Retry only the planning API, never an order or payment.
    for attempt in range(3):
        try:
            with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
                response = client.post(
                    url,
                    headers={
                        "Authorization": f"Bearer {settings.llm_api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except httpx.TransportError as exc:
            if attempt == 2:
                raise LLMError("LLM connection failed after retries") from exc
            time.sleep(2 ** attempt)
            continue
        if response.status_code in (502, 503, 504) and attempt < 2:
            time.sleep(2 ** attempt)
            continue
        break
    if response.status_code >= 400:
        raise LLMError(f"LLM HTTP {response.status_code}; check model access, API key and quota")
    try:
        data = response.json()
    except ValueError as exc:
        raise LLMError("LLM returned invalid JSON") from exc
    if not data.get("choices"):
        raise LLMError("LLM response has no choices")
    return data


def message_of(data: dict[str, Any]) -> dict[str, Any]:
    return data["choices"][0]["message"]


def tool_calls_of(message: dict[str, Any]) -> list[dict[str, Any]]:
    return message.get("tool_calls") or []


def parse_json_content(message: dict[str, Any]) -> dict[str, Any] | None:
    content = message.get("content") or ""
    content = content.strip()
    if content.startswith("```"):
        content = content.strip("`")
        if content.startswith("json"):
            content = content[4:]
    try:
        parsed = json.loads(content)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        start, end = content.find("{"), content.rfind("}")
        if start >= 0 and end > start:
            try:
                parsed = json.loads(content[start : end + 1])
                return parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                return None
    return None
