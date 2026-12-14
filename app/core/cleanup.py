"""
cleanup.py
~~~~~~~~~~
Deletes stale files from upload and result directories.
Called on a schedule by APScheduler (see app/extensions.py).
"""

import os
import time
import logging

logger = logging.getLogger(__name__)


def cleanup_old_files(upload_folder: str, result_folder: str, max_age_seconds: int = 600) -> None:
    """Delete files older than *max_age_seconds* from both storage folders."""
    now = time.time()
    for folder in (upload_folder, result_folder):
        if not folder or not os.path.isdir(folder):
            continue
        for filename in os.listdir(folder):
            path = os.path.join(folder, filename)
            if not os.path.isfile(path):
                continue
            try:
                if now - os.path.getmtime(path) > max_age_seconds:
                    os.remove(path)
                    logger.info("Cleanup: removed %s", path)
            except OSError as exc:
                logger.error("Cleanup: could not remove %s: %s", path, exc)
