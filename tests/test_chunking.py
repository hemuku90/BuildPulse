"""Tests for the log chunking engine."""

from __future__ import annotations

from src.chunking.engine import LogChunkingEngine
from src.models.schemas import Severity


def test_basic_chunking(sample_log_lines):
    engine = LogChunkingEngine(chunk_size=5)
    chunks = engine.chunk_lines(sample_log_lines, "test-job", 1)
    final = engine.flush("test-job", 1)
    all_chunks = chunks + final

    assert len(all_chunks) >= 1
    assert all_chunks[0].job_name == "test-job"
    assert all_chunks[0].build_number == 1


def test_stage_detection(sample_log_lines):
    engine = LogChunkingEngine(chunk_size=100)
    chunks = engine.chunk_lines(sample_log_lines, "test-job", 1)
    final = engine.flush("test-job", 1)
    all_chunks = chunks + final

    assert any(c.stage == "Build" for c in all_chunks)


def test_error_severity_detection(sample_log_lines):
    engine = LogChunkingEngine(chunk_size=100)
    engine.chunk_lines(sample_log_lines, "test-job", 1)
    final = engine.flush("test-job", 1)

    assert final[0].severity == Severity.ERROR


def test_stacktrace_detection(sample_stacktrace_lines):
    engine = LogChunkingEngine(chunk_size=100)
    engine.chunk_lines(sample_stacktrace_lines, "test-job", 1)
    final = engine.flush("test-job", 1)

    assert final[0].stacktrace is not None
    assert "NullPointerException" in final[0].stacktrace


def test_empty_input():
    engine = LogChunkingEngine()
    chunks = engine.chunk_lines([], "test-job", 1)
    final = engine.flush("test-job", 1)

    assert chunks == []
    assert final == []


def test_large_chunk_splitting():
    """Test that large inputs are split into multiple chunks."""
    engine = LogChunkingEngine(chunk_size=10)
    lines = [(i, f"Log line {i}") for i in range(1, 101)]

    chunks = engine.chunk_lines(lines, "test-job", 1)
    final = engine.flush("test-job", 1)
    all_chunks = chunks + final

    assert len(all_chunks) >= 5  # 100 lines / ~10 per chunk
