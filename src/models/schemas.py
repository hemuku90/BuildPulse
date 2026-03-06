from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class BuildStatus(str, Enum):
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"
    UNSTABLE = "UNSTABLE"
    ABORTED = "ABORTED"
    NOT_BUILT = "NOT_BUILT"


class Severity(str, Enum):
    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"
    DEBUG = "DEBUG"
    FATAL = "FATAL"


class ConfidenceLevel(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


# --- Jenkins Models ---


class JenkinsBuild(BaseModel):
    job_name: str
    build_number: int
    url: str
    status: BuildStatus
    timestamp: datetime
    duration_ms: int = 0
    parameters: dict[str, Any] = {}
    branch: str = ""
    commit_sha: str = ""
    triggered_by: str = ""


class JenkinsWebhookPayload(BaseModel):
    name: str
    url: str
    build: dict[str, Any]


# --- Log Models ---


class LogChunk(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    job_name: str
    build_number: int
    stage: str = "unknown"
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    chunk_text: str
    line_start: int
    line_end: int
    severity: Severity = Severity.INFO
    stacktrace: str | None = None
    metadata: dict[str, Any] = {}


class LogMetadata(BaseModel):
    job_name: str
    build_number: int
    total_lines: int
    total_size_bytes: int
    stages: list[str] = []
    error_count: int = 0
    warning_count: int = 0
    has_stacktrace: bool = False
    storage_path: str = ""


# --- Diagnosis Models ---


class DiagnosisResult(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    job_name: str
    build_number: int
    root_cause: str
    explanation: str
    suggested_fix: str
    confidence: ConfidenceLevel
    error_category: str = ""
    related_incidents: list[str] = []
    relevant_log_chunks: list[str] = []
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    agent_reasoning: dict[str, str] = {}
    metadata: dict[str, Any] = {}


class HistoricalIncident(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    job_name: str
    build_number: int
    error_category: str
    root_cause: str
    resolution: str
    resolved_by: str = ""
    approved: bool = False
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    tags: list[str] = []


# --- API Models ---


class DiagnoseRequest(BaseModel):
    job_name: str
    build_number: int
    force_reanalyze: bool = False


class ChatRequest(BaseModel):
    message: str
    job_name: str | None = None
    build_number: int | None = None
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()))


class ChatResponse(BaseModel):
    response: str
    session_id: str
    sources: list[str] = []


class HealthResponse(BaseModel):
    status: str
    version: str
    components: dict[str, str] = {}


class PaginatedResponse(BaseModel):
    items: list[Any]
    total: int
    page: int
    page_size: int


# --- Auth Models ---


class TokenPayload(BaseModel):
    sub: str
    exp: datetime
    scopes: list[str] = []


class User(BaseModel):
    username: str
    email: str = ""
    full_name: str = ""
    scopes: list[str] = ["read"]
    disabled: bool = False
