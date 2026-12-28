"""Vercel runs this file. It hands every request to Django."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from adukala.wsgi import app  # noqa: E402,F401
