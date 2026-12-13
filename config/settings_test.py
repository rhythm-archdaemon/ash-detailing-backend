"""Settings for the test suite: works without a .env file."""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("DEBUG", "True")  # keeps the HTTPS redirect and secure cookies off

from .settings import *  # noqa: E402, F403
