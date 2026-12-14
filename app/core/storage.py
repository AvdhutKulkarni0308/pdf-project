"""
storage.py
~~~~~~~~~~
Abstraction layer for file I/O.

Currently backed by the local filesystem.
To add S3 support in the future, subclass StorageService and override
save_upload / save_result / delete — the rest of the codebase stays unchanged.
"""

import os
import logging

logger = logging.getLogger(__name__)


class StorageService:
    def __init__(self, upload_folder: str, result_folder: str) -> None:
        self.upload_folder = upload_folder
        self.result_folder = result_folder
        os.makedirs(upload_folder, exist_ok=True)
        os.makedirs(result_folder, exist_ok=True)

    # ------------------------------------------------------------------ #
    #  Uploads                                                             #
    # ------------------------------------------------------------------ #

    def save_upload(self, file, filename: str) -> str:
        """Save a Werkzeug FileStorage to the upload folder. Returns the full path."""
        path = os.path.join(self.upload_folder, filename)
        file.save(path)
        logger.debug("Saved upload: %s", path)
        return path

    # ------------------------------------------------------------------ #
    #  Results                                                             #
    # ------------------------------------------------------------------ #

    def result_path(self, filename: str) -> str:
        """Return the absolute path where a result file should be written."""
        return os.path.join(self.result_folder, filename)

    def result_size(self, filename: str) -> int:
        """Return the byte size of a result file (0 if it does not exist)."""
        path = self.result_path(filename)
        return os.path.getsize(path) if os.path.exists(path) else 0

    # ------------------------------------------------------------------ #
    #  Cleanup                                                             #
    # ------------------------------------------------------------------ #

    def delete(self, path: str) -> None:
        """Delete a file; log errors instead of raising so callers stay clean."""
        try:
            if os.path.exists(path):
                os.remove(path)
                logger.debug("Deleted: %s", path)
        except OSError as exc:
            logger.error("Failed to delete %s: %s", path, exc)
