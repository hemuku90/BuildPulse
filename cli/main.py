"""CLI client for the AIOps Jenkins diagnosis system."""

from __future__ import annotations

import httpx
import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.prompt import Prompt

app = typer.Typer(name="aiops", help="AIOps Jenkins Build Failure Diagnosis CLI")
console = Console()

API_BASE = "http://localhost:8000"
_token: str | None = None


def _headers() -> dict:
    if _token:
        return {"Authorization": f"Bearer {_token}"}
    return {}


@app.command()
def login(
    username: str = typer.Option("admin", prompt=True),
    password: str = typer.Option(..., prompt=True, hide_input=True),
    api_url: str = typer.Option("http://localhost:8000", envvar="AIOPS_API_URL"),
):
    """Authenticate with the AIOps API."""
    global _token, API_BASE
    API_BASE = api_url

    response = httpx.post(
        f"{API_BASE}/auth/token",
        json={"username": username, "password": password},
    )
    if response.status_code == 200:
        _token = response.json()["access_token"]
        console.print("[green]Authenticated successfully[/green]")
    else:
        console.print(f"[red]Authentication failed: {response.text}[/red]")
        raise typer.Exit(1)


@app.command()
def diagnose(
    job_name: str = typer.Argument(help="Jenkins job name"),
    build_number: int = typer.Argument(help="Build number"),
):
    """Run AI diagnosis on a failed build."""
    with console.status("Running AI diagnosis..."):
        response = httpx.post(
            f"{API_BASE}/api/v1/diagnosis/analyze",
            json={"job_name": job_name, "build_number": build_number},
            headers=_headers(),
            timeout=120,
        )

    if response.status_code != 200:
        console.print(f"[red]Error: {response.text}[/red]")
        raise typer.Exit(1)

    result = response.json()

    panel = Panel.fit(
        f"[bold]Root Cause:[/bold] {result['root_cause']}\n\n"
        f"[bold]Explanation:[/bold] {result['explanation']}\n\n"
        f"[bold]Suggested Fix:[/bold]\n{result['suggested_fix']}\n\n"
        f"[bold]Confidence:[/bold] {result['confidence']}\n"
        f"[bold]Category:[/bold] {result['error_category']}",
        title=f"Diagnosis: {job_name} #{build_number}",
        border_style="blue",
    )
    console.print(panel)


@app.command()
def failures(
    job_name: str = typer.Argument(help="Jenkins job name"),
    limit: int = typer.Option(10, help="Max results"),
):
    """List recent failed builds."""
    response = httpx.get(
        f"{API_BASE}/api/v1/builds/{job_name}/failures",
        params={"limit": limit},
        headers=_headers(),
    )

    if response.status_code != 200:
        console.print(f"[red]Error: {response.text}[/red]")
        raise typer.Exit(1)

    builds = response.json()

    table = Table(title=f"Failed Builds: {job_name}")
    table.add_column("Build #", style="cyan")
    table.add_column("Status", style="red")
    table.add_column("Timestamp")
    table.add_column("Duration")

    for b in builds:
        table.add_row(
            str(b["build_number"]),
            b["status"],
            b.get("timestamp", ""),
            f"{b.get('duration_ms', 0) / 1000:.1f}s",
        )

    console.print(table)


@app.command()
def chat(
    job_name: str = typer.Option(None, help="Optional job context"),
    build_number: int = typer.Option(None, help="Optional build context"),
):
    """Interactive debugging chat."""
    import uuid

    session_id = str(uuid.uuid4())
    console.print("[bold]AIOps Chat[/bold] — type 'quit' to exit\n")

    if job_name:
        console.print(f"Context: {job_name} #{build_number}\n")

    while True:
        message = Prompt.ask("[bold cyan]You[/bold cyan]")
        if message.lower() in ("quit", "exit", "q"):
            break

        response = httpx.post(
            f"{API_BASE}/api/v1/chat/",
            json={
                "message": message,
                "job_name": job_name,
                "build_number": build_number,
                "session_id": session_id,
            },
            headers=_headers(),
            timeout=60,
        )

        if response.status_code == 200:
            data = response.json()
            console.print(f"\n[bold green]AI[/bold green]: {data['response']}\n")
        else:
            console.print(f"[red]Error: {response.text}[/red]")


@app.command()
def collect(
    job_name: str = typer.Argument(help="Jenkins job name"),
    build_number: int = typer.Argument(help="Build number"),
):
    """Trigger log collection for a build."""
    response = httpx.post(
        f"{API_BASE}/api/v1/builds/{job_name}/{build_number}/collect",
        headers=_headers(),
    )

    if response.status_code == 200:
        console.print("[green]Log collection queued[/green]")
    else:
        console.print(f"[red]Error: {response.text}[/red]")


@app.command()
def search(
    query: str = typer.Argument(help="Search query"),
    limit: int = typer.Option(5, help="Max results"),
):
    """Search for similar historical failures."""
    response = httpx.get(
        f"{API_BASE}/api/v1/diagnosis/search",
        params={"query": query, "limit": limit},
        headers=_headers(),
    )

    if response.status_code == 200:
        results = response.json()["results"]
        for r in results:
            console.print(
                Panel(
                    f"[bold]Category:[/bold] {r.get('error_category', 'N/A')}\n"
                    f"[bold]Root Cause:[/bold] {r.get('root_cause', 'N/A')}\n"
                    f"[bold]Resolution:[/bold] {r.get('resolution', 'N/A')}\n"
                    f"[bold]Score:[/bold] {r.get('score', 0):.3f}",
                    border_style="dim",
                )
            )
    else:
        console.print(f"[red]Error: {response.text}[/red]")


if __name__ == "__main__":
    app()
