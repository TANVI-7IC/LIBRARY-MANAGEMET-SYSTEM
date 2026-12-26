import atexit
import os
import threading
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from modules.database_management import get_email_settings
from modules.email_notifications import run_daily_notifications

IST = ZoneInfo("Asia/Kolkata")
JOB_ID = "daily_email_notifications"

_scheduler_lock = threading.Lock()
_scheduler = None


def _run_scheduled_job():
    try:
        run_daily_notifications(force=False)
    except Exception as error:
        print(f"Scheduled email notification job failed: {error}")


def start_notification_scheduler(app=None):
    """Start the APScheduler background job in Asia/Kolkata without blocking Flask."""
    global _scheduler

    if os.environ.get("DISABLE_SCHEDULER", "").strip().lower() == "true":
        return None

    if app is not None:
        if app.config.get("TESTING"):
            return None
        if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
            return None

    with _scheduler_lock:
        if _scheduler is not None and _scheduler.running:
            return _scheduler

        settings = get_email_settings()
        hour = int(settings.get("daily_reminder_hour", "09"))
        minute = int(settings.get("daily_reminder_minute", "00"))

        scheduler = BackgroundScheduler(timezone=IST, daemon=True)
        scheduler.add_job(
            _run_scheduled_job,
            trigger=CronTrigger(hour=hour, minute=minute, timezone=IST),
            id=JOB_ID,
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=3600,
        )
        scheduler.start()
        _scheduler = scheduler
        atexit.register(stop_notification_scheduler)
        return _scheduler


def reschedule_notification_job():
    """Update the daily cron trigger after Admin modifies schedule settings."""
    with _scheduler_lock:
        if _scheduler is None or not _scheduler.running:
            return False

        settings = get_email_settings()
        hour = int(settings.get("daily_reminder_hour", "09"))
        minute = int(settings.get("daily_reminder_minute", "00"))

        _scheduler.reschedule_job(
            JOB_ID,
            trigger=CronTrigger(hour=hour, minute=minute, timezone=IST),
        )
        return True


def stop_notification_scheduler():
    """Gracefully shut down the background scheduler."""
    global _scheduler

    with _scheduler_lock:
        if _scheduler is not None and _scheduler.running:
            _scheduler.shutdown(wait=False)
        _scheduler = None


def get_scheduler_status():
    """Return current scheduler state and next scheduled run in IST."""
    settings = get_email_settings()
    with _scheduler_lock:
        running = bool(_scheduler is not None and _scheduler.running)
        next_run = None
        if running:
            job = _scheduler.get_job(JOB_ID)
            if job and job.next_run_time:
                next_run = job.next_run_time.astimezone(IST).strftime(
                    "%Y-%m-%d %H:%M:%S %Z"
                )

    return {
        "running": running,
        "next_run": next_run,
        "timezone": "Asia/Kolkata",
        "hour": settings.get("daily_reminder_hour", "09"),
        "minute": settings.get("daily_reminder_minute", "00"),
    }
