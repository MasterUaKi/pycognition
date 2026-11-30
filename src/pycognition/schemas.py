# File: src/pycognition/schemas.py
# Version: 1.4.0 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, ClassVar, Dict, Optional
import uuid
from pydantic import BaseModel, Field, model_validator


class SkillCapability(str, Enum):
    """Профили прав и возможностей исполнения синтезируемых процедурных навыков."""
    GENERAL = "GENERAL"
    PURE_COMPUTATION = "PURE_COMPUTATION"
    DATA_TRANSFORMATION = "DATA_TRANSFORMATION"
    DATA_EXTRACTOR = "DATA_EXTRACTOR"


class ExecutionStatus(str, Enum):
    """Статусы жизненного цикла задач и вызовов навыков."""
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"
    TIMEOUT = "TIMEOUT"
    ERROR = "ERROR"
    RETRY = "RETRY"


class CognitiveTrack(str, Enum):
    """Когнитивные треки исполнения задач в рантайме."""
    SYSTEM_1 = "SYSTEM_1"
    SYSTEM_2 = "SYSTEM_2"
    FAST = "FAST"
    DELIBERATIVE = "DELIBERATIVE"
    PROCEDURAL = "PROCEDURAL"
    HYBRID = "HYBRID"


class SystemRoute(str, Enum):
    """Направления маршрутизации когнитивных задач."""
    SYSTEM_1 = "SYSTEM_1"
    SYSTEM_2 = "SYSTEM_2"
    HYBRID = "HYBRID"
    FALLBACK = "FALLBACK"


class SkillSignature(BaseModel):
    """Метаданные и сигнатура процедурного навыка Системы 1."""
    name: str
    description: Optional[str] = ""
    capability: SkillCapability = SkillCapability.GENERAL
    parameters: Dict[str, Any] = Field(default_factory=dict)
    parameters_schema: Dict[str, Any] = Field(default_factory=dict)
    return_type: Optional[str] = "Any"
    return_schema: Dict[str, Any] = Field(default_factory=dict)
    docstring: Optional[str] = ""
    created_at: Optional[str] = None
    version: Optional[str] = "1.4.0"

    @model_validator(mode="after")
    def _sync_schema_aliases(self) -> "SkillSignature":
        if self.parameters_schema and not self.parameters:
            self.parameters = dict(self.parameters_schema)
        elif self.parameters and not self.parameters_schema:
            self.parameters_schema = dict(self.parameters)
        return self


class RoutingDecision(BaseModel):
    """Решение мета-арбитра о выборе исполнительного контура (Система 1 / Система 2)."""
    route: str = "SYSTEM_1"
    target_system: str = "SYSTEM_1"
    decision: str = "SYSTEM_1"
    selected_track: CognitiveTrack = CognitiveTrack.SYSTEM_1
    confidence: float = 1.0
    confidence_score: float = 1.0
    skill_name: Optional[str] = None
    matched_skill: Optional[SkillSignature] = None
    reason: Optional[str] = ""
    rationale: Optional[str] = ""
    reasoning: Optional[str] = ""
    metadata: Dict[str, Any] = Field(default_factory=dict)

    SYSTEM_1: ClassVar[Any] = None
    SYSTEM_2: ClassVar[Any] = None
    FALLBACK: ClassVar[Any] = None

    def __init__(self, *args: Any, **data: Any) -> None:
        if args and isinstance(args[0], (str, Enum)):
            val = args[0].value if isinstance(args[0], Enum) else args[0]
            data.setdefault("route", val)
            data.setdefault("target_system", val)
            data.setdefault("decision", val)

        if "selected_track" in data and "route" not in data:
            track = data["selected_track"]
            val = track.value if isinstance(track, Enum) else str(track)
            data["route"] = val
            data["target_system"] = val
            data["decision"] = val

        if "confidence_score" in data and "confidence" not in data:
            data["confidence"] = data["confidence_score"]
        elif "confidence" in data and "confidence_score" not in data:
            data["confidence_score"] = data["confidence"]

        if "matched_skill" in data and data["matched_skill"] is not None and "skill_name" not in data:
            ms = data["matched_skill"]
            data["skill_name"] = ms.name if isinstance(ms, SkillSignature) else str(ms)

        if "reasoning" in data and not data.get("reason"):
            data["reason"] = data["reasoning"]
            data.setdefault("rationale", data["reasoning"])

        super().__init__(**data)

    @model_validator(mode="after")
    def _sync_routing_aliases(self) -> "RoutingDecision":
        try:
            self.selected_track = CognitiveTrack(self.route)
        except ValueError:
            self.selected_track = CognitiveTrack.SYSTEM_2
        self.target_system = self.route
        self.decision = self.route
        self.confidence_score = self.confidence
        if self.reasoning and not self.reason:
            self.reason = self.reasoning
        if self.reason and not self.reasoning:
            self.reasoning = self.reason
        if self.matched_skill and not self.skill_name:
            self.skill_name = self.matched_skill.name
        return self

    @property
    def value(self) -> str:
        return self.route

    @property
    def name(self) -> str:
        return self.route

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, str):
            return self.route == other or self.target_system == other or self.decision == other
        if isinstance(other, Enum):
            return self.route == other.value or self.target_system == other.value
        if isinstance(other, RoutingDecision):
            return self.route == other.route
        return super().__eq__(other)

    def __hash__(self) -> int:
        return hash(self.route)


RoutingDecision.SYSTEM_1 = RoutingDecision(
    route="SYSTEM_1",
    target_system="SYSTEM_1",
    decision="SYSTEM_1",
    selected_track=CognitiveTrack.SYSTEM_1,
    confidence=1.0,
)
RoutingDecision.SYSTEM_2 = RoutingDecision(
    route="SYSTEM_2",
    target_system="SYSTEM_2",
    decision="SYSTEM_2",
    selected_track=CognitiveTrack.SYSTEM_2,
    confidence=1.0,
)
RoutingDecision.FALLBACK = RoutingDecision(
    route="FALLBACK",
    target_system="FALLBACK",
    decision="FALLBACK",
    selected_track=CognitiveTrack.DELIBERATIVE,
    confidence=0.0,
)


class Task(BaseModel):
    """Единица когнитивной работы в рантайме pycognition."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    prompt: str
    payload: Dict[str, Any] = Field(default_factory=dict)
    status: ExecutionStatus = ExecutionStatus.PENDING
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    context: Dict[str, Any] = Field(default_factory=dict)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _sync_task_dicts(self) -> "Task":
        if self.metadata and not self.context:
            self.context = self.metadata
        elif self.context and not self.metadata:
            self.metadata = self.context
        return self


class DeliberationResult(BaseModel):
    """Результат рассуждения Системы 2 (LLMDeliberator)."""
    task_id: Optional[str] = None
    output: Any = None
    result: Any = None
    status: ExecutionStatus = ExecutionStatus.SUCCESS
    tokens_used: int = 0
    confidence: float = 1.0
    error: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ExecutionResult(BaseModel):
    """Унифицированный результат выполнения задачи Системой 1 или Системой 2."""
    task_id: Optional[str] = None
    track_used: CognitiveTrack = CognitiveTrack.SYSTEM_1
    status: ExecutionStatus = ExecutionStatus.SUCCESS
    output: Any = None
    result: Any = None
    execution_time_sec: float = 0.0
    latency_ms: float = 0.0
    tokens_used: int = 0
    token_usage: Dict[str, int] = Field(default_factory=dict)
    error: Optional[str] = None
    error_message: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _sync_execution_aliases(self) -> "ExecutionResult":
        if self.output is not None and self.result is None:
            self.result = self.output
        elif self.result is not None and self.output is None:
            self.output = self.result

        if self.latency_ms > 0.0 and self.execution_time_sec == 0.0:
            self.execution_time_sec = self.latency_ms / 1000.0
        elif self.execution_time_sec > 0.0 and self.latency_ms == 0.0:
            self.latency_ms = self.execution_time_sec * 1000.0

        if self.error_message and not self.error:
            self.error = self.error_message
        elif self.error and not self.error_message:
            self.error_message = self.error

        if self.token_usage and self.tokens_used == 0:
            self.tokens_used = int(self.token_usage.get("total_tokens", 0))
        elif self.tokens_used > 0 and not self.token_usage:
            self.token_usage = {"total_tokens": self.tokens_used}

        return self
