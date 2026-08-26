"""LLM client wrapper using LiteLLM for provider-agnostic calls.

Supports 100+ providers via model string format: {provider}/{model}
(e.g., "openai/gpt-4o", "anthropic/claude-3-5-sonnet", "bedrock/anthropic.claude-3-5-sonnet-20241022-v2:0")

API keys are read from environment variables automatically:
  - OPENAI_API_KEY for openai/*
  - ANTHROPIC_API_KEY for anthropic/*
  - AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY for bedrock/*
  - etc. (see https://docs.litellm.ai/docs/providers)
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

import litellm

logger = logging.getLogger(__name__)


@dataclass
class LLMConfig:
    """Configuration for LLM calls.

    model_name uses LiteLLM format: {provider}/{model}
    e.g., "openai/gpt-4o", "anthropic/claude-3-5-sonnet"
    """

    model_name: str = field(
        default_factory=lambda: os.environ.get("OPENAI_MODEL", "openai/gpt-4o")
    )
    temperature: float = 0.1
    top_p: float = 0.95
    max_tokens: int = 4096
    max_retries: int = 3
    retry_delay_s: float = 2.0
    api_key: str | None = None
    api_base: str | None = field(
        default_factory=lambda: os.environ.get("OPENAI_BASE_URL")
    )


@dataclass
class LLMResponse:
    """Parsed LLM response with metadata."""

    content: str
    model: str
    usage: dict[str, int]
    finish_reason: str
    wall_time_s: float = 0.0
    raw_json: dict[str, Any] = field(default_factory=dict)


class LLMClient:
    """Provider-agnostic LLM client using LiteLLM."""

    def __init__(self, config: LLMConfig | None = None):
        self.config = config or LLMConfig()

    def chat(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        """Send a chat completion request with retry logic.

        Args:
            system_prompt: System message setting the role/constraints.
            user_prompt: User message with the extraction task.

        Returns:
            LLMResponse with parsed content and metadata.

        Raises:
            RuntimeError: If all retries fail.
        """
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        last_error: Exception | None = None
        for attempt in range(1, self.config.max_retries + 1):
            try:
                start = time.monotonic()
                kwargs: dict[str, Any] = {
                    "model": self.config.model_name,
                    "messages": messages,
                    "temperature": self.config.temperature,
                    "top_p": self.config.top_p,
                    "max_tokens": self.config.max_tokens,
                }
                if self.config.api_key:
                    kwargs["api_key"] = self.config.api_key
                if self.config.api_base:
                    kwargs["api_base"] = self.config.api_base

                response = litellm.completion(**kwargs)
                wall_time = time.monotonic() - start

                choice = response.choices[0]
                content = choice.message.content or ""
                usage = {
                    "prompt_tokens": response.usage.prompt_tokens if response.usage else 0,
                    "completion_tokens": response.usage.completion_tokens if response.usage else 0,
                    "total_tokens": response.usage.total_tokens if response.usage else 0,
                }

                logger.debug(
                    "LLM call succeeded (attempt %d/%d, %.1fs, %d tokens)",
                    attempt,
                    self.config.max_retries,
                    wall_time,
                    usage["total_tokens"],
                )

                # Try to parse as JSON
                raw_json = {}
                try:
                    raw_json = json.loads(content)
                except json.JSONDecodeError:
                    logger.warning("LLM response is not valid JSON (attempt %d)", attempt)
                    # Still return the response — parser will handle validation

                return LLMResponse(
                    content=content,
                    model=response.model,
                    usage=usage,
                    finish_reason=choice.finish_reason or "unknown",
                    wall_time_s=wall_time,
                    raw_json=raw_json,
                )

            except Exception as e:
                last_error = e
                logger.warning(
                    "LLM call failed (attempt %d/%d): %s",
                    attempt,
                    self.config.max_retries,
                    str(e),
                )
                if attempt < self.config.max_retries:
                    time.sleep(self.config.retry_delay_s * attempt)

        raise RuntimeError(
            f"LLM call failed after {self.config.max_retries} attempts: {last_error}"
        )

    def chat_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        """Send a chat completion and return parsed JSON.

        Adds JSON-only instruction to the system prompt.
        """
        json_system = system_prompt + "\n\nYou MUST respond with valid JSON only. No markdown, no explanation."
        response = self.chat(json_system, user_prompt)

        if not response.raw_json:
            raise ValueError("LLM response is not valid JSON")

        return response.raw_json
