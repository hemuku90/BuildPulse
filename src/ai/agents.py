"""Specialized AI agents using LangGraph for multi-agent orchestration."""

from __future__ import annotations

import json
import operator
from typing import Annotated, Any, TypedDict

import structlog
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, StateGraph

from src.ai.engine import _get_llm
from src.ai.prompts import (
    BUILD_AGENT_PROMPT,
    DEPENDENCY_AGENT_PROMPT,
    INFRASTRUCTURE_AGENT_PROMPT,
    LOG_ANALYSIS_AGENT_PROMPT,
    SYSTEM_PROMPT,
    TEST_FAILURE_AGENT_PROMPT,
)

logger = structlog.get_logger()


class AgentState(TypedDict):
    """Shared state across all agents in the graph."""
    log_chunks: str
    job_name: str
    build_number: int
    log_analysis: str
    infrastructure_analysis: str
    dependency_analysis: str
    test_analysis: str
    build_analysis: str
    final_diagnosis: str
    error_category: str


class SpecializedAgents:
    """Multi-agent system using LangGraph for parallel failure analysis."""

    def __init__(self):
        self.llm = _get_llm()
        self.graph = self._build_graph()

    def _build_graph(self) -> StateGraph:
        """Build the LangGraph agent workflow."""
        workflow = StateGraph(AgentState)

        # Add agent nodes
        workflow.add_node("log_analysis", self._log_analysis_agent)
        workflow.add_node("infrastructure", self._infrastructure_agent)
        workflow.add_node("dependency", self._dependency_agent)
        workflow.add_node("test_failure", self._test_failure_agent)
        workflow.add_node("build_errors", self._build_agent)
        workflow.add_node("synthesizer", self._synthesizer)

        # All specialist agents run in parallel from entry
        workflow.set_entry_point("log_analysis")

        # Fan-out: run all specialists, then synthesize
        workflow.add_edge("log_analysis", "infrastructure")
        workflow.add_edge("infrastructure", "dependency")
        workflow.add_edge("dependency", "test_failure")
        workflow.add_edge("test_failure", "build_errors")
        workflow.add_edge("build_errors", "synthesizer")
        workflow.add_edge("synthesizer", END)

        return workflow.compile()

    async def _call_agent(self, prompt_template: str, state: AgentState) -> str:
        """Call the LLM with a specialized prompt."""
        prompt = prompt_template.format(log_chunks=state["log_chunks"])
        response = await self.llm.ainvoke(
            [
                SystemMessage(content=SYSTEM_PROMPT),
                HumanMessage(content=prompt),
            ]
        )
        return response.content

    async def _log_analysis_agent(self, state: AgentState) -> dict:
        logger.info("running_agent", agent="log_analysis")
        analysis = await self._call_agent(LOG_ANALYSIS_AGENT_PROMPT, state)
        return {"log_analysis": analysis}

    async def _infrastructure_agent(self, state: AgentState) -> dict:
        logger.info("running_agent", agent="infrastructure")
        analysis = await self._call_agent(INFRASTRUCTURE_AGENT_PROMPT, state)
        return {"infrastructure_analysis": analysis}

    async def _dependency_agent(self, state: AgentState) -> dict:
        logger.info("running_agent", agent="dependency")
        analysis = await self._call_agent(DEPENDENCY_AGENT_PROMPT, state)
        return {"dependency_analysis": analysis}

    async def _test_failure_agent(self, state: AgentState) -> dict:
        logger.info("running_agent", agent="test_failure")
        analysis = await self._call_agent(TEST_FAILURE_AGENT_PROMPT, state)
        return {"test_analysis": analysis}

    async def _build_agent(self, state: AgentState) -> dict:
        logger.info("running_agent", agent="build_errors")
        analysis = await self._call_agent(BUILD_AGENT_PROMPT, state)
        return {"build_analysis": analysis}

    async def _synthesizer(self, state: AgentState) -> dict:
        """Combine all agent analyses into a final diagnosis."""
        logger.info("running_agent", agent="synthesizer")

        synthesis_prompt = f"""You are combining analyses from multiple specialist agents to produce a final diagnosis.

## Log Analysis Agent
{state.get('log_analysis', 'No analysis')}

## Infrastructure Agent
{state.get('infrastructure_analysis', 'No analysis')}

## Dependency Agent
{state.get('dependency_analysis', 'No analysis')}

## Test Failure Agent
{state.get('test_analysis', 'No analysis')}

## Build Error Agent
{state.get('build_analysis', 'No analysis')}

Synthesize these analyses into a single coherent diagnosis. Identify which agent found the most relevant issue.

Determine the primary error category: compilation, test_failure, dependency, docker, kubernetes, infrastructure, git, timeout, configuration, unknown

Respond in JSON:
```json
{{
    "final_diagnosis": "...",
    "error_category": "...",
    "primary_agent": "..."
}}
```"""

        response = await self.llm.ainvoke(
            [
                SystemMessage(content=SYSTEM_PROMPT),
                HumanMessage(content=synthesis_prompt),
            ]
        )

        # Parse response
        import re
        json_match = re.search(r"```json\s*(.*?)\s*```", response.content, re.DOTALL)
        if json_match:
            try:
                data = json.loads(json_match.group(1))
                return {
                    "final_diagnosis": data.get("final_diagnosis", response.content),
                    "error_category": data.get("error_category", "unknown"),
                }
            except json.JSONDecodeError:
                pass

        return {
            "final_diagnosis": response.content,
            "error_category": "unknown",
        }

    async def run(
        self,
        log_chunks_text: str,
        job_name: str,
        build_number: int,
    ) -> dict[str, str]:
        """Execute the full multi-agent analysis pipeline."""
        initial_state: AgentState = {
            "log_chunks": log_chunks_text,
            "job_name": job_name,
            "build_number": build_number,
            "log_analysis": "",
            "infrastructure_analysis": "",
            "dependency_analysis": "",
            "test_analysis": "",
            "build_analysis": "",
            "final_diagnosis": "",
            "error_category": "",
        }

        result = await self.graph.ainvoke(initial_state)

        return {
            "log_analysis": result.get("log_analysis", ""),
            "infrastructure_analysis": result.get("infrastructure_analysis", ""),
            "dependency_analysis": result.get("dependency_analysis", ""),
            "test_analysis": result.get("test_analysis", ""),
            "build_analysis": result.get("build_analysis", ""),
            "final_diagnosis": result.get("final_diagnosis", ""),
            "error_category": result.get("error_category", "unknown"),
        }
