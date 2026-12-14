import os
from .base import BaseConfig


class ProductionConfig(BaseConfig):
    DEBUG = False
    TESTING = False
    # SECRET_KEY must be provided via environment variable.
    # Validation happens in create_app() so that the import doesn't fail.
    SECRET_KEY = os.environ.get("SECRET_KEY")  # None if not set

