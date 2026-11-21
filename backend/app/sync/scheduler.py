from datetime import datetime, timezone
import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.auth.keychain import get_imap_credentials, get_refresh_token
from app.sync.sync_engine import sync_engine

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()
POLL_INTERVAL_MINUTES = 10


async def scheduled_poll_job():
    """Periodic job executed every 10 minutes to poll for new emails via IMAP or Gmail API."""
    logger.info("Executing scheduled 10-minute incremental sync job...")
    try:
        _, imap_user, _, _, _, _ = get_imap_credentials()
        if imap_user:
            await sync_engine.run_imap_sync()
        elif get_refresh_token():
            await sync_engine.run_incremental_poll()
    except Exception as e:
        logger.exception(f"Scheduled sync job failed: {e}")
    finally:
        # Update next scheduled run time
        job = scheduler.get_job("gmail_incremental_poll")
        if job and job.next_run_time:
            sync_engine.next_poll_at = job.next_run_time


def start_sync_scheduler():
    """Start the in-process AsyncIOScheduler for periodic sync."""
    if not scheduler.running:
        scheduler.add_job(
            scheduled_poll_job,
            trigger=IntervalTrigger(minutes=POLL_INTERVAL_MINUTES),
            id="gmail_incremental_poll",
            name="10-minute Gmail incremental poll",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
        )
        scheduler.start()
        logger.info(f"In-process sync scheduler started (polling every {POLL_INTERVAL_MINUTES} minutes).")

        job = scheduler.get_job("gmail_incremental_poll")
        if job and job.next_run_time:
            sync_engine.next_poll_at = job.next_run_time


def stop_sync_scheduler():
    """Stop the in-process scheduler cleanly."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("In-process sync scheduler shut down.")
