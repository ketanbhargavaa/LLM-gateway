"""OpenAI-compatible request and response models for /v1/chat/completions."""

import time
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatMessage(BaseModel):
    # Extra fields (tool_call_id, tool_calls, name...) are kept and forwarded upstream.
    model_config = ConfigDict(extra="allow")

    role: Literal["system", "developer", "user", "assistant", "tool"]
    # A string, a list of content parts (text, images...), or None (assistant tool calls).
    content: str | list[dict[str, Any]] | None = None


def message_text(message: ChatMessage) -> str:
    """Plain text of a message, ignoring non-text content parts."""
    if message.content is None:
        return ""
    if isinstance(message.content, str):
        return message.content
    return " ".join(
        str(part.get("text", "")) for part in message.content if part.get("type") == "text"
    )


class ChatCompletionRequest(BaseModel):
    # Unknown fields (top_p, tools, user...) are passed through to the provider unchanged.
    model_config = ConfigDict(extra="allow")

    model: str = "auto"
    messages: list[ChatMessage] = Field(min_length=1)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, gt=0)
    stream: bool = False


class AssistantMessage(BaseModel):
    model_config = ConfigDict(extra="allow")  # keeps tool_calls and similar fields

    role: str = "assistant"
    content: str | None = None


class Choice(BaseModel):
    index: int = 0
    message: AssistantMessage
    finish_reason: str | None = None


class Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ChatCompletionResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: f"chatcmpl-{uuid.uuid4().hex[:24]}")
    object: str = "chat.completion"
    created: int = Field(default_factory=lambda: int(time.time()))
    model: str
    choices: list[Choice] = Field(min_length=1)
    usage: Usage = Field(default_factory=Usage)

    @field_validator("usage", mode="before")
    @classmethod
    def _usage_may_be_null(cls, value: object) -> object:
        return value or {}
