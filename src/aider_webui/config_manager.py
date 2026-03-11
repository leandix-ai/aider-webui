"""
Environment configuration manager.
Loads settings from .env file and provides them to PTY processes.
"""

import os
from pathlib import Path
from dotenv import load_dotenv


class ConfigManager:
    """Manages environment configuration for Aider CLI sessions."""

    # Keys that will be passed to PTY environment
    PASSTHROUGH_KEYS = [
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_BASE_URL",
        "OPENAI_API_KEY",
        "OPENAI_BASE_URL",
    ]

    def __init__(self, env_file: str = ".env"):
        self._env_file = Path(env_file)
        self._config: dict[str, str] = {}
        self._load()

    def _load(self):
        """Load configuration from .env file."""
        if self._env_file.exists():
            load_dotenv(self._env_file, override=True)

        self._config = {
            "AIDER_COMMAND": os.getenv("AIDER_COMMAND", "aider"),
            "AIDER_FLAGS": os.getenv("AIDER_FLAGS", ""),
            "WORKING_DIR": os.getenv("WORKING_DIR", "."),
        }

        # Load API keys / base URLs if set
        for key in self.PASSTHROUGH_KEYS:
            value = os.getenv(key)
            if value:
                self._config[key] = value

    @property
    def aider_command(self) -> str:
        cmd = self._config["AIDER_COMMAND"]
        flags = self._config["AIDER_FLAGS"].strip()
        if flags:
            cmd = f"{cmd} {flags}"
        return cmd

    @property
    def working_dir(self) -> str:
        return str(Path(self._config["WORKING_DIR"]).resolve())

    def get_env_dict(self) -> dict[str, str]:
        """Return environment variables dict to pass to PTY process."""
        env = os.environ.copy()
        for key in self.PASSTHROUGH_KEYS:
            if key in self._config:
                env[key] = self._config[key]
        return env

    def reload(self):
        """Reload configuration from .env file."""
        self._load()
