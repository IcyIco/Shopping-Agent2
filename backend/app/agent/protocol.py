from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ChatInput(Input):
    session_id: UUID
    message: str = Field(min_length=1, max_length=2000)


Expert = Literal["guide", "pricing", "support"]


class Task(Input):
    expert: Expert
    goal: str = Field(min_length=1, max_length=300)
    depends_on: list[int] = Field(default_factory=list, max_length=2)


class Plan(Input):
    intent: Literal["recommend", "product", "coupon", "order", "knowledge", "mixed", "clarify", "direct"]
    tasks: list[Task] = Field(default_factory=list, max_length=3)
    question: str = Field(default="", max_length=240)
    reply: str = Field(default="", max_length=900)

    @model_validator(mode="after")
    def validate_steps(self):
        if self.intent == "direct":
            if self.tasks or self.question or not self.reply:
                raise ValueError("a direct turn needs only a reply")
        elif self.intent == "clarify":
            if self.tasks or not self.question:
                raise ValueError("a clarification needs one question and no tasks")
            self.reply = ""
        elif not self.tasks:
            raise ValueError("a business request needs at least one expert")
        else:
            self.question = self.reply = ""
        for i, task in enumerate(self.tasks):
            if len(set(task.depends_on)) != len(task.depends_on) or any(j < 0 or j >= i for j in task.depends_on):
                raise ValueError("dependencies must reference distinct earlier tasks")
        return self


class Function(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    arguments: str = Field(max_length=6000)


class ToolCall(BaseModel):
    id: str = Field(min_length=1, max_length=160)
    type: Literal["function"]
    function: Function


class Decision(BaseModel):
    content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def valid_message(self):
        if not self.tool_calls and not (self.content or "").strip():
            raise ValueError("empty model response")
        if len({c.id for c in self.tool_calls}) != len(self.tool_calls):
            raise ValueError("duplicate tool call ID")
        return self
