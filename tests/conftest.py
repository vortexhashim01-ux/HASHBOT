"""Shared pytest fixtures.

Tests never touch the real ``.env`` or the real database: every fixture builds
its own SQLite file in pytest's temporary directory and its own Settings object
with ``_env_file=None``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from hashbot.config.settings import EnvSettings, Settings
from hashbot.db.repositories import Repositories
from hashbot.db.schema import init_db


@pytest.fixture
def repos(tmp_path: Path) -> Repositories:
    return Repositories(init_db(tmp_path / "test.db"))


@pytest.fixture
def settings_factory(tmp_path: Path):
    token_key = Fernet.generate_key().decode("ascii")

    def factory(**kwargs) -> Settings:
        base = {
            "llm_provider": "gemini",
            "gemini_api_key": "test-key",
            "anthropic_api_key": "test-key",
            "timezone": "Asia/Kolkata",
            "db_path": str(tmp_path / "test.db"),
            # Never let a test touch the real Google login or key file next to app.py.
            "google_credentials_file": str(tmp_path / "no-credentials.json"),
            "google_token_file": str(tmp_path / "no-token.json"),
            "hashbot_token_encryption_key": token_key,
            "hashbot_public_url": "http://localhost:8501",
        }
        base.update(kwargs)
        env = EnvSettings(_env_file=None, **base)
        return Settings(env=env, overrides={}, env_file_values={})

    return factory


@pytest.fixture
def settings(settings_factory) -> Settings:
    return settings_factory()
