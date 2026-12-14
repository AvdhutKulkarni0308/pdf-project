import os
from .base import BaseConfig
from .development import DevelopmentConfig
from .production import ProductionConfig
from .testing import TestingConfig

_config_map = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig,
}


def get_config(name: str = None) -> type:
    """Return the config class for the given environment name.

    Falls back to the FLASK_ENV environment variable, then 'development'.
    """
    if name is None:
        name = os.environ.get('FLASK_ENV', 'development')
    return _config_map.get(name, DevelopmentConfig)
