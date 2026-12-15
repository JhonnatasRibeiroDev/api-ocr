from celery import Celery
from celery.schedules import crontab

from app.core.config import settings


def build_beat_schedule(
    collector_enabled: bool,
    schedule_enabled: bool,
    *,
    backfill_enabled: bool = False,
    reconcile_enabled: bool = False,
    revalidate_enabled: bool = False,
) -> dict:
    if not (collector_enabled and schedule_enabled):
        return {}
    schedule = {
        "collector-discover-weekday-08": {
            "task": "collector.discover_source",
            "schedule": crontab(hour=8, minute=0, day_of_week="1-5"),
            "args": ("alepi",),
            "options": {"queue": "collect"},
        },
        "collector-discover-weekday-14": {
            "task": "collector.discover_source",
            "schedule": crontab(hour=14, minute=0, day_of_week="1-5"),
            "args": ("alepi",),
            "options": {"queue": "collect"},
        },
        "collector-discover-weekday-20": {
            "task": "collector.discover_source",
            "schedule": crontab(hour=20, minute=0, day_of_week="1-5"),
            "args": ("alepi",),
            "options": {"queue": "collect"},
        },
    }
    if backfill_enabled:
        schedule["collector-backfill-nightly"] = {
            "task": "collector.backfill_source",
            "schedule": crontab(hour=1, minute=0),
            "args": ("alepi",),
            "options": {"queue": "collect"},
        }
    if reconcile_enabled:
        schedule["collector-reconcile-nightly"] = {
            "task": "collector.reconcile_source",
            "schedule": crontab(hour=2, minute=0),
            "args": ("alepi",),
            "options": {"queue": "collect"},
        }
    if revalidate_enabled:
        schedule["collector-revalidate-no-file-weekly"] = {
            "task": "collector.revalidate_no_file",
            "schedule": crontab(hour=3, minute=0, day_of_week="0"),
            "args": ("alepi",),
            "options": {"queue": "collect"},
        }
    return schedule


celery_app = Celery(
    "argos",
    broker=settings.REDIS_URL,
    backend=None,
    include=["app.workers.maintenance", "app.workers.collector"],
)
celery_app.conf.update(
    task_default_queue="maintenance",
    task_routes={
        "maintenance.ping": {"queue": "maintenance"},
        "collector.discover_source": {"queue": "collect"},
        "collector.fetch_document": {"queue": "collect"},
        "collector.reconcile_source": {"queue": "collect"},
        "collector.backfill_source": {"queue": "collect"},
        "collector.revalidate_no_file": {"queue": "collect"},
    },
    timezone="America/Fortaleza",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_transport_options={"visibility_timeout": 7_200},
    task_annotations={
        "collector.discover_source": {"soft_time_limit": 180, "time_limit": 210},
        "collector.fetch_document": {"soft_time_limit": 240, "time_limit": 270},
        "collector.reconcile_source": {"soft_time_limit": 180, "time_limit": 210},
        "collector.backfill_source": {"soft_time_limit": 180, "time_limit": 210},
        "collector.revalidate_no_file": {"soft_time_limit": 180, "time_limit": 210},
    },
    beat_schedule=build_beat_schedule(
        settings.COLLECTOR_ENABLED,
        settings.COLLECTOR_SCHEDULE_ENABLED,
        backfill_enabled=settings.COLLECTOR_BACKFILL_ENABLED,
        reconcile_enabled=settings.COLLECTOR_RECONCILE_ENABLED,
        revalidate_enabled=settings.COLLECTOR_REVALIDATE_ENABLED,
    ),
)
