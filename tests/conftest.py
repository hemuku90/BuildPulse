"""Test fixtures and configuration."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from src.api.main import create_app


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
async def client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
def sample_log_lines():
    return [
        (1, "[Pipeline] { (Build)"),
        (2, "Running on agent-1"),
        (3, "$ mvn clean package"),
        (4, "[INFO] Scanning for projects..."),
        (5, "[INFO] Building my-app 1.0.0"),
        (6, "[ERROR] COMPILATION ERROR :"),
        (7, "[ERROR] /src/main/java/App.java:[15,8] error: cannot find symbol"),
        (8, "[ERROR]   symbol:   class FooService"),
        (9, "[ERROR]   location: package com.example"),
        (10, "[INFO] BUILD FAILURE"),
        (11, "[INFO] Total time: 5.432 s"),
        (12, "[Pipeline] }"),
    ]


@pytest.fixture
def sample_stacktrace_lines():
    return [
        (1, "[Pipeline] { (Test)"),
        (2, "Running tests..."),
        (3, "java.lang.NullPointerException"),
        (4, "    at com.example.MyService.process(MyService.java:42)"),
        (5, "    at com.example.MyService.run(MyService.java:15)"),
        (6, "    at sun.reflect.NativeMethodAccessorImpl.invoke(Native Method)"),
        (7, "Caused by: java.io.FileNotFoundException: /tmp/config.yml"),
        (8, "    at java.io.FileInputStream.open(FileInputStream.java:195)"),
        (9, "Tests run: 10, Failures: 1, Errors: 1, Skipped: 0"),
        (10, "[Pipeline] }"),
    ]
