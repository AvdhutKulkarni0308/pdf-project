from .base import BaseConfig


class TestingConfig(BaseConfig):
    DEBUG = False
    TESTING = True
