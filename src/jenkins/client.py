"""Jenkins API client with streaming support for large logs."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

import httpx
import structlog
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings
from src.models.schemas import BuildStatus, JenkinsBuild

logger = structlog.get_logger()


class JenkinsClient:
    """Production Jenkins API client supporting multiple instances and streaming."""

    def __init__(
        self,
        base_url: str | None = None,
        username: str | None = None,
        api_token: str | None = None,
    ):
        self.base_url = (base_url or settings.jenkins.url).rstrip("/")
        self.username = username or settings.jenkins.username
        self.api_token = api_token or settings.jenkins.api_token
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                auth=(self.username, self.api_token) if self.api_token else None,
                timeout=httpx.Timeout(30.0, read=300.0),
                limits=httpx.Limits(
                    max_connections=20,
                    max_keepalive_connections=10,
                ),
                follow_redirects=True,
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10))
    async def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        client = await self._get_client()
        response = await client.request(method, path, **kwargs)
        response.raise_for_status()
        return response

    async def get_build_info(self, job_name: str, build_number: int) -> JenkinsBuild:
        path = f"/job/{job_name}/{build_number}/api/json"
        response = await self._request("GET", path)
        data = response.json()

        actions = {a.get("_class", ""): a for a in data.get("actions", [])}
        params_action = actions.get(
            "hudson.model.ParametersAction", {}
        )
        parameters = {}
        for p in params_action.get("parameters", []):
            parameters[p.get("name", "")] = p.get("value", "")

        branch = ""
        commit = ""
        git_action = actions.get("hudson.plugins.git.util.BuildData", {})
        if git_action:
            branch_info = git_action.get("lastBuiltRevision", {}).get("branch", [{}])
            if branch_info:
                branch = branch_info[0].get("name", "")
                commit = branch_info[0].get("SHA1", "")

        return JenkinsBuild(
            job_name=job_name,
            build_number=build_number,
            url=data.get("url", ""),
            status=BuildStatus(data.get("result", "FAILURE")),
            timestamp=datetime.fromtimestamp(
                data.get("timestamp", 0) / 1000, tz=timezone.utc
            ),
            duration_ms=data.get("duration", 0),
            parameters=parameters,
            branch=branch,
            commit_sha=commit,
            triggered_by=data.get("displayName", ""),
        )

    async def get_failed_builds(
        self, job_name: str, limit: int = 10
    ) -> list[JenkinsBuild]:
        path = f"/job/{job_name}/api/json?tree=builds[number,result,timestamp,duration,url]{{0,{limit}}}"
        response = await self._request("GET", path)
        data = response.json()

        builds = []
        for b in data.get("builds", []):
            if b.get("result") in ("FAILURE", "UNSTABLE"):
                builds.append(
                    JenkinsBuild(
                        job_name=job_name,
                        build_number=b["number"],
                        url=b.get("url", ""),
                        status=BuildStatus(b["result"]),
                        timestamp=datetime.fromtimestamp(
                            b.get("timestamp", 0) / 1000, tz=timezone.utc
                        ),
                        duration_ms=b.get("duration", 0),
                    )
                )
        return builds

    async def stream_console_log(
        self, job_name: str, build_number: int
    ) -> AsyncIterator[bytes]:
        """Stream console log in chunks — handles 10GB+ logs without memory issues."""
        path = f"/job/{job_name}/{build_number}/consoleText"
        client = await self._get_client()

        async with client.stream("GET", path) as response:
            response.raise_for_status()
            chunk_size = settings.jenkins.log_stream_chunk_size
            async for chunk in response.aiter_bytes(chunk_size):
                yield chunk

    async def get_console_log_text(
        self, job_name: str, build_number: int, max_bytes: int = 50 * 1024 * 1024
    ) -> str:
        """Get console log as text. Use stream_console_log for large logs."""
        path = f"/job/{job_name}/{build_number}/consoleText"
        response = await self._request("GET", path)

        text = response.text
        if len(text) > max_bytes:
            logger.warning(
                "log_truncated",
                job=job_name,
                build=build_number,
                size=len(text),
                max_bytes=max_bytes,
            )
            text = text[:max_bytes]
        return text

    async def get_pipeline_stages(
        self, job_name: str, build_number: int
    ) -> list[dict[str, Any]]:
        """Get pipeline stage info via Blue Ocean REST API."""
        path = f"/blue/rest/organizations/jenkins/pipelines/{job_name}/runs/{build_number}/nodes/"
        try:
            response = await self._request("GET", path)
            return response.json()
        except httpx.HTTPStatusError:
            logger.debug("blue_ocean_not_available", job=job_name, build=build_number)
            return []

    async def list_jobs(self, folder: str = "") -> list[dict[str, Any]]:
        path = f"/job/{folder}/api/json" if folder else "/api/json"
        response = await self._request(
            "GET", path, params={"tree": "jobs[name,url,color]"}
        )
        return response.json().get("jobs", [])


class MultiJenkinsClient:
    """Manages connections to multiple Jenkins instances."""

    def __init__(self):
        self._clients: dict[str, JenkinsClient] = {}

    def register(
        self, instance_id: str, base_url: str, username: str, api_token: str
    ):
        self._clients[instance_id] = JenkinsClient(base_url, username, api_token)

    def get(self, instance_id: str) -> JenkinsClient:
        if instance_id not in self._clients:
            raise KeyError(f"Jenkins instance '{instance_id}' not registered")
        return self._clients[instance_id]

    @property
    def instances(self) -> dict[str, JenkinsClient]:
        return self._clients

    async def close_all(self):
        await asyncio.gather(
            *(client.close() for client in self._clients.values()),
            return_exceptions=True,
        )
