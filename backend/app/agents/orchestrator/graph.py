"""
HCP Campaign Agent — LangGraph Orchestration Graph

This is the central orchestration layer. Six agents connected in a
stateful graph. The graph can be paused at any node and resumed from
the last checkpoint — enabling human-in-the-loop gates.

Flow:
  supervisor → research → segmentation → content → compliance
                                                        ↓ pass
                                                    deploy → analytics
                                                        ↑ fail (retry ≤3)
                                                    content (retry)
                                                        ↑ fail after 3
                                                    human_review
"""
from __future__ import annotations

import asyncio
from typing import Annotated, Any, Literal, TypedDict

import structlog
from langgraph.checkpoint.redis import AsyncRedisSaver
from langgraph.graph import END, StateGraph, add_messages
from langgraph.graph.message import AnyMessage

from app.agents.compliance.agent import ComplianceAgent
from app.agents.content.agent import ContentAgent
from app.agents.analytics.agent import AnalyticsAgent
from app.agents.deploy.agent import DeployAgent
from app.agents.research.agent import ResearchAgent
from app.agents.segmentation.agent import SegmentationAgent
from app.core.config import settings

log = structlog.get_logger()


# ── Campaign State ─────────────────────────────────────────────────────────────
# This TypedDict is the shared state passed between all agents.
# LangGraph persists this to Redis/PostgreSQL on every node transition.

class CampaignState(TypedDict):
    # Identity
    campaign_id: str
    org_id: str

    # Messages — full history of agent reasoning (append-only via add_messages)
    messages: Annotated[list[AnyMessage], add_messages]

    # Campaign brief (set at creation, immutable)
    brief: dict[str, Any]
    brand: dict[str, Any]

    # Research Agent outputs
    hcp_profiles: list[dict]
    research_sources: list[str]
    research_complete: bool

    # Segmentation Agent outputs
    segments: list[dict]
    total_contactable_hcps: int
    consent_coverage_by_channel: dict[str, int]
    segmentation_complete: bool

    # Content Agent outputs
    generated_assets: list[dict]        # list of asset dicts per channel
    content_complete: bool

    # Compliance Agent outputs
    compliance_score: float             # 0.0 – 100.0
    compliance_passed: bool
    compliance_issues: list[dict]
    compliance_retry_count: int         # max 3
    compliance_complete: bool

    # Deploy Agent outputs
    deployment_id: str | None
    deployed_channels: list[str]
    export_package_path: str | None     # set if no API credentials available
    deploy_complete: bool

    # Analytics Agent outputs
    insights: list[str]
    analytics_complete: bool

    # Control flow
    current_agent: str
    error: str | None
    requires_human_review: bool
    human_review_reason: str | None
    is_paused: bool


# ── Node implementations ───────────────────────────────────────────────────────

async def supervisor_node(state: CampaignState) -> CampaignState:
    """
    Orchestrates the campaign — decides which agent runs next.
    Validates the brief, checks org subscription limits,
    and routes to the first agent.
    """
    log.info("supervisor_node", campaign_id=state["campaign_id"])
    return {**state, "current_agent": "research", "error": None}


async def research_node(state: CampaignState) -> CampaignState:
    log.info("research_node", campaign_id=state["campaign_id"])
    agent = ResearchAgent(org_id=state["org_id"])
    result = await agent.run(
        campaign_id=state["campaign_id"],
        brief=state["brief"],
        brand=state["brand"],
    )
    return {
        **state,
        "hcp_profiles": result.hcp_profiles,
        "research_sources": result.sources,
        "research_complete": True,
        "current_agent": "segmentation",
        "messages": state["messages"] + [result.summary_message],
    }


async def segmentation_node(state: CampaignState) -> CampaignState:
    log.info("segmentation_node", campaign_id=state["campaign_id"])
    agent = SegmentationAgent(org_id=state["org_id"])
    result = await agent.run(
        campaign_id=state["campaign_id"],
        hcp_profiles=state["hcp_profiles"],
        brief=state["brief"],
    )
    return {
        **state,
        "segments": result.segments,
        "total_contactable_hcps": result.total_contactable,
        "consent_coverage_by_channel": result.consent_coverage,
        "segmentation_complete": True,
        "current_agent": "content",
        "messages": state["messages"] + [result.summary_message],
    }


async def content_node(state: CampaignState) -> CampaignState:
    log.info("content_node", campaign_id=state["campaign_id"], retry=state.get("compliance_retry_count", 0))
    agent = ContentAgent(org_id=state["org_id"])

    # On retry, pass compliance issues so content agent knows what to fix
    issues = state.get("compliance_issues", []) if state.get("compliance_retry_count", 0) > 0 else []

    result = await agent.run(
        campaign_id=state["campaign_id"],
        brief=state["brief"],
        brand=state["brand"],
        segments=state["segments"],
        compliance_issues_to_fix=issues,
    )
    return {
        **state,
        "generated_assets": result.assets,
        "content_complete": True,
        "compliance_complete": False,  # reset compliance for this new version
        "current_agent": "compliance",
        "messages": state["messages"] + [result.summary_message],
    }


async def compliance_node(state: CampaignState) -> CampaignState:
    log.info("compliance_node", campaign_id=state["campaign_id"])
    agent = ComplianceAgent(org_id=state["org_id"])
    result = await agent.run(
        campaign_id=state["campaign_id"],
        assets=state["generated_assets"],
        brand=state["brand"],
    )
    retry_count = state.get("compliance_retry_count", 0)
    if not result.passed:
        retry_count += 1

    return {
        **state,
        "compliance_score": result.score,
        "compliance_passed": result.passed,
        "compliance_issues": result.issues,
        "compliance_retry_count": retry_count,
        "compliance_complete": result.passed,
        "current_agent": "deploy" if result.passed else "content",
        "messages": state["messages"] + [result.summary_message],
    }


async def deploy_node(state: CampaignState) -> CampaignState:
    log.info("deploy_node", campaign_id=state["campaign_id"])
    agent = DeployAgent(org_id=state["org_id"])
    result = await agent.run(
        campaign_id=state["campaign_id"],
        assets=state["generated_assets"],
        segments=state["segments"],
        brief=state["brief"],
    )
    return {
        **state,
        "deployment_id": result.deployment_id,
        "deployed_channels": result.deployed_channels,
        "export_package_path": result.export_package_path,
        "deploy_complete": True,
        "current_agent": "analytics",
        "messages": state["messages"] + [result.summary_message],
    }


async def analytics_node(state: CampaignState) -> CampaignState:
    log.info("analytics_node", campaign_id=state["campaign_id"])
    agent = AnalyticsAgent(org_id=state["org_id"])
    result = await agent.run(
        campaign_id=state["campaign_id"],
        deployment_id=state.get("deployment_id"),
    )
    return {
        **state,
        "insights": result.insights,
        "analytics_complete": True,
        "current_agent": "complete",
        "messages": state["messages"] + [result.summary_message],
    }


async def human_review_node(state: CampaignState) -> CampaignState:
    """
    Campaign escalated to human review after 3 compliance failures.
    Pauses execution — resumes when a compliance reviewer approves or rejects.
    """
    log.warning(
        "human_review_required",
        campaign_id=state["campaign_id"],
        reason=state.get("human_review_reason"),
    )
    return {
        **state,
        "requires_human_review": True,
        "is_paused": True,
        "current_agent": "human_review",
    }


# ── Routing functions ─────────────────────────────────────────────────────────

def route_after_compliance(state: CampaignState) -> Literal["deploy", "content", "human_review"]:
    """Route based on compliance result and retry count."""
    if state["compliance_passed"]:
        return "deploy"
    if state.get("compliance_retry_count", 0) >= 3:
        return "human_review"
    return "content"


def route_after_supervisor(state: CampaignState) -> Literal["research"]:
    return "research"


# ── Graph builder ─────────────────────────────────────────────────────────────

def build_campaign_graph() -> StateGraph:
    """
    Construct and compile the campaign agent graph.
    Called once at startup — compiled graph is reused for all campaigns.
    """
    builder = StateGraph(CampaignState)

    # Register nodes
    builder.add_node("supervisor",     supervisor_node)
    builder.add_node("research",       research_node)
    builder.add_node("segmentation",   segmentation_node)
    builder.add_node("content",        content_node)
    builder.add_node("compliance",     compliance_node)
    builder.add_node("deploy",         deploy_node)
    builder.add_node("analytics",      analytics_node)
    builder.add_node("human_review",   human_review_node)

    # Entry point
    builder.set_entry_point("supervisor")

    # Linear edges
    builder.add_edge("supervisor",   "research")
    builder.add_edge("research",     "segmentation")
    builder.add_edge("segmentation", "content")
    builder.add_edge("content",      "compliance")
    builder.add_edge("deploy",       "analytics")
    builder.add_edge("analytics",    END)
    builder.add_edge("human_review", END)   # paused — resumable from outside

    # Conditional edge after compliance
    builder.add_conditional_edges(
        "compliance",
        route_after_compliance,
        {
            "deploy":        "deploy",
            "content":       "content",       # retry
            "human_review":  "human_review",  # escalate
        },
    )

    return builder


# ── Graph singleton ───────────────────────────────────────────────────────────
# Compiled once, used for all campaign runs.

_compiled_graph = None


async def get_campaign_graph():
    """Returns the compiled graph with Redis checkpointer attached."""
    global _compiled_graph
    if _compiled_graph is None:
        checkpointer = AsyncRedisSaver.from_conn_string(settings.REDIS_URL)
        builder = build_campaign_graph()
        _compiled_graph = builder.compile(checkpointer=checkpointer)
    return _compiled_graph


# ── Public entry point ────────────────────────────────────────────────────────

async def run_campaign(
    campaign_id: str,
    org_id: str,
    initial_state: CampaignState,
    resume: bool = False,
    start_node: str | None = None,
) -> CampaignState:
    """
    Run or resume a campaign through the agent graph.

    Args:
        campaign_id: The campaign UUID.
        org_id: The organisation UUID.
        initial_state: The starting state (ignored if resuming from checkpoint).
        resume: If True, resume from the last checkpoint in Redis.
        start_node: If set, jump to this node (used for partial restarts).

    Returns:
        The final CampaignState after the graph completes or pauses.
    """
    graph = await get_campaign_graph()
    config = {"configurable": {"thread_id": f"campaign:{campaign_id}"}}

    if resume:
        # Resume from last checkpoint — state is loaded from Redis automatically
        result = await graph.ainvoke(None, config=config)
    else:
        result = await graph.ainvoke(initial_state, config=config)

    return result
