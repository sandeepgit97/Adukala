"""WSGI entry point. Vercel loads this through api/index.py."""

import logging
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "adukala.settings")
application = get_wsgi_application()


def _auto_migrate():
    """Create or update the database tables when a new server starts on Vercel.

    Several servers can start at the same moment, so on PostgreSQL we take a lock first:
    one server runs the migrations and the others wait, then find nothing left to do.
    A failure is logged instead of stopping the site.
    """
    from django.core.management import call_command
    from django.db import connection

    try:
        if connection.vendor == "postgresql":
            with connection.cursor() as cur:
                cur.execute("SELECT pg_advisory_lock(726201)")
            try:
                call_command("migrate", interactive=False, verbosity=0)
            finally:
                with connection.cursor() as cur:
                    cur.execute("SELECT pg_advisory_unlock(726201)")
        else:
            call_command("migrate", interactive=False, verbosity=0)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("Automatic migrate failed")
    finally:
        connection.close()


if os.environ.get("VERCEL") and os.environ.get("AUTO_MIGRATE", "1") == "1":
    _auto_migrate()

app = application
