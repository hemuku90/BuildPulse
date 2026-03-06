"""Tests for the diagnosis parsing logic."""

from __future__ import annotations

from src.ai.engine import DiagnosisEngine
from src.models.schemas import ConfidenceLevel


def test_parse_valid_json_response():
    engine = DiagnosisEngine.__new__(DiagnosisEngine)

    llm_response = """Here is my analysis:

```json
{
    "root_cause": "Missing dependency: com.example:foo:1.0",
    "explanation": "The Maven build failed because the foo dependency could not be resolved from any configured repository.",
    "suggested_fix": "1. Add the correct repository to pom.xml\\n2. Verify the artifact version exists",
    "confidence": "HIGH",
    "error_category": "dependency"
}
```"""

    result = engine._parse_diagnosis(llm_response, "test-job", 42, [])

    assert result.root_cause == "Missing dependency: com.example:foo:1.0"
    assert result.confidence == ConfidenceLevel.HIGH
    assert result.error_category == "dependency"
    assert result.job_name == "test-job"
    assert result.build_number == 42


def test_parse_malformed_response():
    engine = DiagnosisEngine.__new__(DiagnosisEngine)

    llm_response = "The build failed due to a missing config file."

    result = engine._parse_diagnosis(llm_response, "test-job", 42, [])

    assert result.confidence == ConfidenceLevel.LOW
    assert result.root_cause != ""


def test_parse_json_without_code_block():
    engine = DiagnosisEngine.__new__(DiagnosisEngine)

    llm_response = '{"root_cause": "OOM", "explanation": "Out of memory", "suggested_fix": "Increase limits", "confidence": "MEDIUM", "error_category": "infrastructure"}'

    result = engine._parse_diagnosis(llm_response, "test-job", 1, [])

    assert result.root_cause == "OOM"
    assert result.confidence == ConfidenceLevel.MEDIUM
