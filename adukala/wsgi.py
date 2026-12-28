"""WSGI entry point. Vercel loads this through api/index.py."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "adukala.settings")
application = get_wsgi_application()

# On Vercel, create or update the database tables when a new server starts.
if os.environ.get("VERCEL") and os.environ.get("AUTO_MIGRATE", "1") == "1":
    from django.core.management import call_command
    call_command("migrate", interactive=False, verbosity=0)

app = application
