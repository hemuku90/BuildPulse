"""Smart log chunking engine — context-aware splitting for Jenkins logs."""

from __future__ import annotations

import re
from datetime import datetime

from src.models.schemas import LogChunk, Severity

# Stage markers for pipeline-aware chunking
STAGE_PATTERNS = [
    re.compile(r"\[Pipeline\]\s*\{\s*\((.+?)\)"),         # Jenkins Pipeline
    re.compile(r"Stage \"(.+?)\""),                         # Declarative Pipeline
    re.compile(r"\[Stage:(.+?)\]"),                         # Custom format
    re.compile(r"={3,}\s*(.+?)\s*={3,}"),                   # === Stage Name ===
    re.compile(r"#{3,}\s*(.+?)\s*#{3,}"),                   # ### Stage Name ###
]

# Stack trace detection
STACKTRACE_START = re.compile(
    r"(Traceback \(most recent|Exception in thread|"
    r"Caused by:|^\s+at\s+[\w.$]+\(|"
    r"^\s+File \"|"
    r"^[\w.$]*(?:Exception|Error|Throwable)(?::\s|$))",
    re.MULTILINE,
)
STACKTRACE_CONTINUATION = re.compile(r"^\s+(at\s+|File\s+|\.\.\.\s+\d+|Caused by:|\s+\.\.\.)")

# Severity detection
SEVERITY_PATTERNS = {
    Severity.FATAL: re.compile(r"\b(FATAL|CRITICAL)\b", re.IGNORECASE),
    Severity.ERROR: re.compile(r"\b(ERROR|SEVERE|FAILURE|FAILED)\b", re.IGNORECASE),
    Severity.WARNING: re.compile(r"\b(WARNING|WARN)\b", re.IGNORECASE),
}

DEFAULT_CHUNK_SIZE = 150  # lines
MIN_CHUNK_SIZE = 30
MAX_CHUNK_SIZE = 300
OVERLAP_LINES = 10


class LogChunkingEngine:
    """Context-aware chunking that preserves stack traces, stages, and error context."""

    def __init__(self, chunk_size: int = DEFAULT_CHUNK_SIZE):
        self.chunk_size = chunk_size
        self._buffer: list[tuple[int, str]] = []
        self._current_stage = "unknown"
        self._in_stacktrace = False
        self._stacktrace_lines: list[str] = []

    def chunk_lines(
        self,
        lines: list[tuple[int, str]],
        job_name: str,
        build_number: int,
    ) -> list[LogChunk]:
        """Process a batch of (line_number, line_text) and emit complete chunks."""
        chunks: list[LogChunk] = []

        for line_num, line_text in lines:
            # Detect stage transitions
            for pattern in STAGE_PATTERNS:
                match = pattern.search(line_text)
                if match:
                    # Flush current buffer on stage change
                    if self._buffer:
                        chunk = self._emit_chunk(job_name, build_number)
                        if chunk:
                            chunks.append(chunk)
                    self._current_stage = match.group(1).strip()

            # Detect stack trace boundaries
            # When already in a stacktrace, check continuation first
            if self._in_stacktrace:
                if STACKTRACE_CONTINUATION.match(line_text) or STACKTRACE_START.search(line_text):
                    self._stacktrace_lines.append(line_text)
                else:
                    self._in_stacktrace = False
            elif STACKTRACE_START.search(line_text):
                self._in_stacktrace = True
                self._stacktrace_lines = [line_text]

            self._buffer.append((line_num, line_text))

            # Emit chunk when buffer is full (but don't break stack traces)
            if len(self._buffer) >= self.chunk_size and not self._in_stacktrace:
                chunk = self._emit_chunk(job_name, build_number)
                if chunk:
                    chunks.append(chunk)

        return chunks

    def flush(self, job_name: str, build_number: int) -> list[LogChunk]:
        """Flush remaining buffer as final chunk(s)."""
        chunks = []
        if self._buffer:
            chunk = self._emit_chunk(job_name, build_number)
            if chunk:
                chunks.append(chunk)
        self._in_stacktrace = False
        self._stacktrace_lines = []
        return chunks

    def _emit_chunk(self, job_name: str, build_number: int) -> LogChunk | None:
        if not self._buffer:
            return None

        line_start = self._buffer[0][0]
        line_end = self._buffer[-1][0]
        text = "\n".join(line for _, line in self._buffer)

        severity = self._detect_severity(text)
        stacktrace = (
            "\n".join(self._stacktrace_lines)
            if self._stacktrace_lines
            else None
        )

        chunk = LogChunk(
            job_name=job_name,
            build_number=build_number,
            stage=self._current_stage,
            chunk_text=text,
            line_start=line_start,
            line_end=line_end,
            severity=severity,
            stacktrace=stacktrace,
        )

        # Keep overlap for context continuity
        if len(self._buffer) > OVERLAP_LINES:
            self._buffer = self._buffer[-OVERLAP_LINES:]
        else:
            self._buffer = []

        self._stacktrace_lines = []
        return chunk

    @staticmethod
    def _detect_severity(text: str) -> Severity:
        for severity, pattern in SEVERITY_PATTERNS.items():
            if pattern.search(text):
                return severity
        return Severity.INFO
