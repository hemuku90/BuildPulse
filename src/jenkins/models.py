"""Jenkins-specific data models and type mappings."""

from __future__ import annotations

# Maps Jenkins result codes to human-readable descriptions
RESULT_DESCRIPTIONS = {
    "SUCCESS": "Build completed successfully",
    "FAILURE": "Build failed",
    "UNSTABLE": "Build completed with test failures",
    "ABORTED": "Build was manually aborted",
    "NOT_BUILT": "Build was not executed",
}

# Common Jenkins error patterns for quick classification
ERROR_PATTERNS = {
    "compilation": [
        r"COMPILATION ERROR",
        r"error: cannot find symbol",
        r"error TS\d+:",
        r"SyntaxError:",
        r"error\[E\d+\]:",
    ],
    "test_failure": [
        r"Tests run:.*Failures: [1-9]",
        r"FAILED\s+\[",
        r"AssertionError",
        r"FAIL\s+\./",
        r"✗|✘|FAIL",
    ],
    "dependency": [
        r"Could not resolve dependencies",
        r"npm ERR! 404",
        r"ModuleNotFoundError",
        r"No matching distribution found",
        r"ENOENT.*package\.json",
    ],
    "docker": [
        r"docker: Error",
        r"manifest unknown",
        r"pull access denied",
        r"ERROR: failed to solve",
        r"Cannot connect to the Docker daemon",
    ],
    "kubernetes": [
        r"kubectl.*error",
        r"ImagePullBackOff",
        r"CrashLoopBackOff",
        r"OOMKilled",
        r"Evicted",
    ],
    "infrastructure": [
        r"Connection refused",
        r"Connection timed out",
        r"No space left on device",
        r"Out of memory",
        r"Permission denied",
    ],
    "git": [
        r"fatal: .* not found",
        r"Could not read from remote repository",
        r"merge conflict",
        r"Authentication failed",
    ],
    "timeout": [
        r"Build timed out",
        r"Timeout.*exceeded",
        r"deadline exceeded",
    ],
}
