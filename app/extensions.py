"""
extensions.py
~~~~~~~~~~~~~
Flask extension instances are created here (import-time) to avoid
circular imports. The app factory calls init_app() on each one.
"""

from apscheduler.schedulers.background import BackgroundScheduler

scheduler = BackgroundScheduler(daemon=True)
