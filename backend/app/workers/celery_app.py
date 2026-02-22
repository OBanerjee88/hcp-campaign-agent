"""
Celery Application — task queue for agent execution and background jobs.

Queues:
  agents      — campaign pipeline runs (research, content, compliance, deploy)
  deployments — email sends and programmatic ad pushes
  analytics   — engagement ingestion and metric aggregation
  scheduled   — consent expiry, reconsent reminders, rep stat rollups
"""
import asyncio
from typing import Any

import structlog
from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

log = structlog.get_logger()

# ── App ───────────────────────────────────────────────────────────────────────
celery_app = Celery(
    "hcp_agent",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,                        # re-queue on worker crash
    worker_prefetch_multiplier=1,               # one task at a time per worker (agents are heavy)
    task_routes={
        "app.workers.tasks.run_campaign_pipeline": {"queue": "agents"},
        "app.workers.tasks.send_campaign_emails":  {"queue": "deployments"},
        "app.workers.tasks.push_programmatic_ads": {"queue": "deployments"},
        "app.workers.tasks.ingest_engagement":     {"queue": "analytics"},
        "app.workers.tasks.process_consent_expiry": {"queue": "scheduled"},
        "app.workers.tasks.send_reconsent_reminders": {"queue": "scheduled"},
        "app.workers.tasks.rollup_rep_stats":      {"queue": "scheduled"},
    },
    beat_schedule={
        # Check for expiring consents — runs daily at 02:00 UTC
        "consent-expiry-check": {
            "task": "app.workers.tasks.process_consent_expiry",
            "schedule": crontab(hour=2, minute=0),
        },
        # Send re-consent reminder emails — runs daily at 09:00 UTC
        "reconsent-reminders": {
            "task": "app.workers.tasks.send_reconsent_reminders",
            "schedule": crontab(hour=9, minute=0),
        },
        # Roll up rep performance stats — runs on the 1st of each month
        "rep-stat-rollup": {
            "task": "app.workers.tasks.rollup_rep_stats",
            "schedule": crontab(day_of_month=1, hour=3, minute=0),
        },
        # Ingest analytics from deployed campaigns — every 30 minutes
        "analytics-ingest": {
            "task": "app.workers.tasks.ingest_engagement",
            "schedule": crontab(minute="*/30"),
        },
    },
)


def run_async(coro):
    """Run an async function synchronously inside a Celery task."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# ── Tasks ─────────────────────────────────────────────────────────────────────

@celery_app.task(
    bind=True,
    name="app.workers.tasks.run_campaign_pipeline",
    max_retries=3,
    default_retry_delay=60,
    soft_time_limit=1800,   # 30 min soft limit
    time_limit=2100,        # 35 min hard limit
)
def run_campaign_pipeline(
    self,
    campaign_id: str,
    org_id: str,
    resume: bool = False,
    start_node: str | None = None,
):
    """
    Execute the full LangGraph campaign pipeline for a campaign.
    Runs all 6 agents sequentially — Research → Segmentation → Content →
    Compliance → Deploy → Analytics.

    State is persisted to Redis at every node transition — if this task
    crashes, it can be resumed from the last checkpoint.
    """
    log.info("task.run_campaign_pipeline.start", campaign_id=campaign_id)

    async def _run():
        from app.core.database import AsyncSessionFactory
        from app.db.repositories.campaign_repository import CampaignRepository
        from app.agents.orchestrator.graph import run_campaign
        from app.services.campaign_service import CampaignService

        async with AsyncSessionFactory() as db:
            campaign_repo = CampaignRepository(db)
            campaign = await campaign_repo.get_by_id(campaign_id)

            if not campaign:
                log.error("task.run_campaign_pipeline.campaign_not_found", campaign_id=campaign_id)
                return

            # Build initial state from campaign record
            initial_state = {
                "campaign_id": campaign_id,
                "org_id": org_id,
                "messages": [],
                "brief": campaign.brief or {},
                "brand": campaign.brand_data or {},
                "hcp_profiles": [],
                "research_sources": [],
                "research_complete": False,
                "segments": [],
                "total_contactable_hcps": 0,
                "consent_coverage_by_channel": {},
                "segmentation_complete": False,
                "generated_assets": [],
                "content_complete": False,
                "compliance_score": 0.0,
                "compliance_passed": False,
                "compliance_issues": [],
                "compliance_retry_count": 0,
                "compliance_complete": False,
                "deployment_id": None,
                "deployed_channels": [],
                "export_package_path": None,
                "deploy_complete": False,
                "insights": [],
                "analytics_complete": False,
                "current_agent": "supervisor",
                "error": None,
                "requires_human_review": False,
                "human_review_reason": None,
                "is_paused": False,
            }

            # Update campaign status
            service = CampaignService(db)
            await service.update_status(campaign_id, "running")

            try:
                final_state = await run_campaign(
                    campaign_id=campaign_id,
                    org_id=org_id,
                    initial_state=initial_state,
                    resume=resume,
                    start_node=start_node,
                )
                # Update campaign with final state
                await service.save_agent_state(campaign_id, final_state)
                if final_state.get("deploy_complete"):
                    await service.update_status(campaign_id, "completed")
                elif final_state.get("requires_human_review"):
                    await service.update_status(campaign_id, "human_review_required")
                elif final_state.get("is_paused"):
                    await service.update_status(campaign_id, "paused")

            except Exception as e:
                log.error("task.run_campaign_pipeline.failed", campaign_id=campaign_id, error=str(e))
                await service.update_status(campaign_id, "failed", error=str(e))
                raise

    try:
        run_async(_run())
    except Exception as exc:
        log.error("task.run_campaign_pipeline.exception", campaign_id=campaign_id, exc=str(exc))
        raise self.retry(exc=exc)


@celery_app.task(name="app.workers.tasks.process_consent_expiry")
def process_consent_expiry():
    """Daily job — finds expiring consents and triggers re-consent workflow."""
    async def _run():
        from app.core.database import AsyncSessionFactory
        from app.services.consent_service import ConsentService
        async with AsyncSessionFactory() as db:
            service = ConsentService(db)
            processed = await service.process_expiry_queue()
            log.info("task.consent_expiry.complete", processed=processed)

    run_async(_run())


@celery_app.task(name="app.workers.tasks.send_reconsent_reminders")
def send_reconsent_reminders():
    """Daily job — sends 30-day and 7-day re-consent reminder emails."""
    async def _run():
        from app.core.database import AsyncSessionFactory
        from app.services.consent_service import ConsentService
        async with AsyncSessionFactory() as db:
            service = ConsentService(db)
            sent = await service.send_reconsent_reminders()
            log.info("task.reconsent_reminders.complete", sent=sent)

    run_async(_run())


@celery_app.task(name="app.workers.tasks.rollup_rep_stats")
def rollup_rep_stats():
    """Monthly job — computes rep performance statistics."""
    async def _run():
        from app.core.database import AsyncSessionFactory
        from app.services.rep_portal_service import RepPortalService
        async with AsyncSessionFactory() as db:
            service = RepPortalService(db)
            updated = await service.rollup_monthly_stats()
            log.info("task.rep_stats_rollup.complete", reps_updated=updated)

    run_async(_run())


@celery_app.task(name="app.workers.tasks.ingest_engagement")
def ingest_engagement():
    """Periodic job — pulls engagement events from all deployed channels."""
    async def _run():
        from app.core.database import AsyncSessionFactory
        from app.agents.analytics.agent import AnalyticsAgent
        async with AsyncSessionFactory() as db:
            agent = AnalyticsAgent(org_id="*")  # ingest for all orgs
            count = await agent.ingest_all_pending()
            log.info("task.engagement_ingest.complete", events_ingested=count)

    run_async(_run())
