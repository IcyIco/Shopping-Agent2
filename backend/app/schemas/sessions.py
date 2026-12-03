from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Role = Literal["user", "assistant", "system", "tool"]


class SessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title | None = None


class SessionRename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title


class SessionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str | None
    created_at: datetime
    last_active_at: datetime


class SessionPage(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[SessionView]


class HistoryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    after_position: int = Field(default=0, ge=0, le=2147483647)
    limit: int = Field(default=50, ge=1, le=200)


class MessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    role: Role
    content: str | None = None
    payload: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_protocol(self):
        if not (self.content or "").strip() and not self.payload:
            raise ValueError("message needs text or structured content")
        if "tool_calls" in self.payload:
            calls = self.payload["tool_calls"]
            if self.role != "assistant" or not isinstance(calls, list) or not calls:
                raise ValueError("tool_calls must be a non-empty assistant call list")
            ids = set()
            for call in calls:
                code = call.get("id") if isinstance(call, dict) else None
                if not isinstance(code, str) or not code.strip() or code in ids:
                    raise ValueError("tool calls require distinct non-empty IDs")
                ids.add(code)
        if self.role == "tool":
            code = self.payload.get("tool_call_id")
            if not isinstance(code, str) or not code.strip():
                raise ValueError("tool results require a tool_call_id")
        elif "tool_call_id" in self.payload:
            raise ValueError("only tool results can carry tool_call_id")
        return self


class MessageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    position: int
    role: Role
    content: str | None
    payload: dict[str, JsonValue]
    created_at: datetime


class HistoryPage(BaseModel):
    items: list[MessageView]
    next_after: int | None
