"""
Unit tests for config_manager.ConfigManager.
"""

import os
import tempfile
from pathlib import Path

from aider_webui.config_manager import ConfigManager


class TestConfigManager:
    """Tests for ConfigManager."""

    def test_default_values_no_env_file(self):
        """Without a .env file, defaults are used."""
        # Use a path that does not exist
        cm = ConfigManager(env_file="__nonexistent__.env")
        assert cm.aider_command == "aider"
        # working_dir resolves to absolute
        assert Path(cm.working_dir).is_absolute()

    def test_load_from_env_file(self, tmp_path):
        """Values loaded from a .env file override defaults."""
        env_file = tmp_path / ".env"
        env_file.write_text(
            "AIDER_COMMAND=my-aider\n"
            "WORKING_DIR=/tmp/workdir\n"
        )
        cm = ConfigManager(env_file=str(env_file))
        assert cm.aider_command == "my-aider"

    def test_passthrough_keys(self, tmp_path):
        """API keys in .env are included in get_env_dict()."""
        env_file = tmp_path / ".env"
        env_file.write_text("ANTHROPIC_API_KEY=sk-test-123\n")
        cm = ConfigManager(env_file=str(env_file))
        env_dict = cm.get_env_dict()
        assert env_dict["ANTHROPIC_API_KEY"] == "sk-test-123"

    def test_passthrough_keys_not_set(self):
        """When API keys are not set, they are NOT in config."""
        # Clear any existing env vars to avoid interference
        for key in ConfigManager.PASSTHROUGH_KEYS:
            os.environ.pop(key, None)

        cm = ConfigManager(env_file="__nonexistent__.env")
        env_dict = cm.get_env_dict()
        # The keys may exist in os.environ from other sources;
        # but they should not be in _config
        for key in ConfigManager.PASSTHROUGH_KEYS:
            assert key not in cm._config

    def test_get_env_dict_inherits_os_environ(self):
        """get_env_dict() includes the current process environment."""
        cm = ConfigManager(env_file="__nonexistent__.env")
        env_dict = cm.get_env_dict()
        # Should contain standard env vars
        assert "PATH" in env_dict or "Path" in env_dict

    def test_reload(self, tmp_path):
        """reload() picks up changes in .env file."""
        env_file = tmp_path / ".env"
        env_file.write_text("AIDER_COMMAND=aider-v1\n")
        cm = ConfigManager(env_file=str(env_file))
        assert cm.aider_command == "aider-v1"

        env_file.write_text("AIDER_COMMAND=aider-v2\n")
        cm.reload()
        assert cm.aider_command == "aider-v2"

    def test_aider_flags_appended(self, tmp_path):
        """AIDER_FLAGS are appended to aider_command."""
        env_file = tmp_path / ".env"
        env_file.write_text(
            "AIDER_COMMAND=aider\n"
            "AIDER_FLAGS=--no-pretty --no-auto-commits\n"
        )
        cm = ConfigManager(env_file=str(env_file))
        assert cm.aider_command == "aider --no-pretty --no-auto-commits"

    def test_aider_flags_empty(self, tmp_path):
        """Empty AIDER_FLAGS produces bare command."""
        env_file = tmp_path / ".env"
        env_file.write_text("AIDER_COMMAND=aider\nAIDER_FLAGS=\n")
        cm = ConfigManager(env_file=str(env_file))
        assert cm.aider_command == "aider"
