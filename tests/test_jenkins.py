"""Tests for Jenkins client and models."""

from __future__ import annotations

import re

from src.jenkins.models import ERROR_PATTERNS


def test_error_patterns_compilation():
    """Verify all error patterns compile and match expected strings."""
    test_cases = {
        "compilation": "COMPILATION ERROR",
        "test_failure": "Tests run: 10, Failures: 1, Errors: 0",
        "dependency": "Could not resolve dependencies for project",
        "docker": "docker: Error response from daemon",
        "kubernetes": "ImagePullBackOff",
        "infrastructure": "Connection refused",
        "git": "Could not read from remote repository",
        "timeout": "Build timed out after 30 minutes",
    }

    for category, test_string in test_cases.items():
        patterns = ERROR_PATTERNS[category]
        matched = any(re.search(p, test_string) for p in patterns)
        assert matched, f"No pattern in '{category}' matched '{test_string}'"


def test_all_categories_present():
    expected = {
        "compilation", "test_failure", "dependency", "docker",
        "kubernetes", "infrastructure", "git", "timeout",
    }
    assert set(ERROR_PATTERNS.keys()) == expected
