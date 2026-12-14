import os


class BaseConfig:
    """Shared defaults for all environments."""

    # Security
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-only-insecure-key')

    # Upload limits
    MAX_CONTENT_LENGTH = 50 * 1024 * 1024   # 50 MB — enforced by Flask/Werkzeug
    MAX_FILE_SIZE      = 10 * 1024 * 1024   # 10 MB per individual file
    MAX_TOTAL_SIZE     = 50 * 1024 * 1024   # 50 MB total for multi-upload

    # Storage paths (resolved relative to the project root)
    _BASE_DIR      = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    UPLOAD_FOLDER  = os.path.join(_BASE_DIR, 'uploads')
    RESULT_FOLDER  = os.path.join(_BASE_DIR, 'results')

    # Background cleanup
    CLEANUP_MAX_AGE_SECONDS   = 600   # Delete files older than 10 minutes
    CLEANUP_INTERVAL_MINUTES  = 5     # Run cleanup every 5 minutes
