from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.errors import APIError

logger = logging.getLogger("trip-planner.ai-agent")


def _request_config() -> tuple[str, str, str]:
    settings = get_settings()
    if not settings.ai_api_base_url or not settings.ai_api_key or not settings.ai_model:
        raise APIError(
            "AI agent is not configured. Set AI_API_BASE_URL, AI_API_KEY, and AI_MODEL.",
            503,
        )
    return (
        f"{settings.ai_api_base_url.rstrip('/')}/chat/completions",
        settings.ai_api_key,
        settings.ai_model,
    )


def _chat_body(messages: list[dict[str, str]], model: str) -> dict[str, Any]:
    return {"model": model, "messages": messages, "temperature": 0.7}


def _extract_content(payload: dict[str, Any]) -> str:
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as err:
        raise APIError("AI provider returned an invalid response", 502) from err
    if not isinstance(content, str) or not content.strip():
        raise APIError("AI provider returned an empty response", 502)
    return content.strip()


async def complete_chat(messages: list[dict[str, str]]) -> str:
    url, api_key, model = _request_config()
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {api_key}"},
                json=_chat_body(messages, model),
            )
            response.raise_for_status()
            return _extract_content(response.json())
    except httpx.HTTPStatusError as err:
        logger.warning("AI provider returned HTTP %s", err.response.status_code)
        raise APIError("AI provider could not complete the request", 502) from err
    except httpx.RequestError as err:
        logger.warning("AI provider request failed: %s", err.__class__.__name__)
        raise APIError("AI provider is unavailable", 502) from err
    except ValueError as err:
        raise APIError("AI provider returned invalid JSON", 502) from err


async def stream_chat(messages: list[dict[str, str]]) -> AsyncIterator[str]:
    url, api_key, model = _request_config()
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            async with client.stream(
                "POST",
                url,
                headers={"Authorization": f"Bearer {api_key}"},
                json={**_chat_body(messages, model), "stream": True},
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                        content = chunk["choices"][0]["delta"].get("content")
                    except (KeyError, IndexError, TypeError, json.JSONDecodeError):
                        continue
                    if isinstance(content, str) and content:
                        yield content
    except httpx.HTTPStatusError as err:
        logger.warning("AI provider returned HTTP %s", err.response.status_code)
        raise APIError("AI provider could not complete the request", 502) from err
    except httpx.RequestError as err:
        logger.warning("AI provider request failed: %s", err.__class__.__name__)
        raise APIError("AI provider is unavailable", 502) from err
