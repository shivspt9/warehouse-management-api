"""WSGI config for Warehouse Management System API."""

import logging
import os

from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.db import DatabaseError, connection

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_wsgi_application()

logger = logging.getLogger(__name__)


def _ensure_vercel_database_initialized() -> None:
    """Run migrations and idempotent demo seeding once on a fresh Vercel Postgres DB."""
    if not os.getenv("VERCEL"):
        return
    if not (os.getenv("DATABASE_URL_POOLED") or os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")):
        return

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM warehouse_warehouselocation LIMIT 1")
            if cursor.fetchone():
                return
    except DatabaseError:
        pass

    lock_id = 72839104
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_lock(%s)", [lock_id])
        try:
            with connection.cursor() as cursor:
                try:
                    cursor.execute("SELECT 1 FROM warehouse_warehouselocation LIMIT 1")
                    if cursor.fetchone():
                        return
                except DatabaseError:
                    pass
            call_command("migrate", interactive=False, verbosity=1)
            if (
                os.getenv("SEED_ADMIN_PASSWORD")
                and os.getenv("SEED_TECH_PASSWORD")
                and os.getenv("SEED_AUDITOR_PASSWORD")
            ):
                call_command("seed_wms", verbosity=1)
        finally:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [lock_id])
    except Exception:
        logger.exception("Failed to auto-initialize Vercel PostgreSQL database.")
        raise


_ensure_vercel_database_initialized()
