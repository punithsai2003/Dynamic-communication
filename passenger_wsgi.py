"""
passenger_wsgi.py — Phusion Passenger entry point for Vodien cPanel hosting
Place this file in your public_html/ folder (same level as website.py)

Vodien cPanel uses Phusion Passenger to run Python/Flask apps.
This file tells Passenger how to start your Flask app.
"""

import sys
import os

# ── Tell Python where your app lives ──────────────────────────────────────────
# This should be the full path to your app folder on the Vodien server.
# Replace 'yourusername' with your actual cPanel username (from Vodien welcome email).
INTERP = os.path.join(os.environ['HOME'], 'public_html', 'venv', 'bin', 'python3')

if sys.executable != INTERP:
    os.execl(INTERP, INTERP, *sys.argv)

# ── Add app directory to Python path ──────────────────────────────────────────
sys.path.insert(0, os.path.dirname(__file__))

# ── Load environment variables from .env file (if present) ────────────────────
env_file = os.path.join(os.path.dirname(__file__), '.env')
if os.path.exists(env_file):
    with open(env_file) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, val = line.split('=', 1)
                os.environ.setdefault(key.strip(), val.strip())

# ── Import your Flask app ──────────────────────────────────────────────────────
from website import app as application

# ── Passenger requires the app to be named 'application' ──────────────────────
# That's it! Passenger will now serve your Flask app.
