"""
Session manager.
Maps NiceGUI client connections to PTY processes and chat pollers.
"""

import asyncio
import logging
import os
from dataclasses import dataclass, field
from typing import Optional, Callable

from .pty_manager import PtyManager
from .chat_parser import ChatMessage
from .config_manager import ConfigManager

# Prefer watchdog-based watcher; fall back to polling
try:
    from .chat_watcher import ChatWatcher as _WatcherClass
    _USE_WATCHDOG = True
except ImportError:
    from .chat_poller import ChatPoller as _WatcherClass
    _USE_WATCHDOG = False

logger = logging.getLogger(__name__)


@dataclass
class Session:
    """Represents a single user session with its own PTY and watcher."""
    session_id: str
    pty: PtyManager
    watcher: object = None  # ChatWatcher or ChatPoller
    _read_task: Optional[asyncio.Task] = field(default=None, repr=False)


class SessionManager:
    """
    Singleton managing all active sessions.

    Singleton is intentional: all browser tabs share one ConfigManager
    (loaded once from .env), but each tab gets its own Session keyed
    by session_id, with an independent PTY process and ChatPoller.

    Busy-state is managed exclusively on the UI side (main.py).
    """

    _instance: Optional["SessionManager"] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._sessions = {}
            cls._instance._config = ConfigManager()
        return cls._instance

    @property
    def config(self) -> ConfigManager:
        return self._config

    async def create_session(
        self,
        session_id: str,
        on_pty_output: Callable[[str], None],
        on_chat_messages: Callable[[list[ChatMessage]], None],
        cols: int = 120,
        rows: int = 30,
    ) -> Session:
        """Create a new session with PTY and chat poller.

        If a session with the same session_id already exists (browser refresh),
        it is destroyed first, then a fresh session is created.
        """
        if session_id in self._sessions:
            logger.info(f"Session already exists for {session_id}, destroying old (refresh)")
            await self.destroy_session(session_id)

        # Create PTY
        pty = PtyManager()
        aider_cmd = self._config.aider_command
        cwd = self._config.working_dir
        env = self._config.get_env_dict()

        await pty.start(aider_cmd, env=env, cwd=cwd, cols=cols, rows=rows)

        # Create session
        session = Session(session_id=session_id, pty=pty)

        # Start PTY output reader
        session._read_task = asyncio.create_task(
            self._read_pty_loop(session, on_pty_output)
        )

        # Create and start chat history watcher
        history_file = os.path.join(cwd, ".aider.chat.history.md")
        session.watcher = _WatcherClass(history_file, on_chat_messages)
        session.watcher.start()
        if _USE_WATCHDOG:
            logger.info(f"Using watchdog file watcher for {session_id}")
        else:
            logger.info(f"Using polling watcher for {session_id} (watchdog not installed)")

        self._sessions[session_id] = session
        logger.info(f"Session created: {session_id}")
        return session

    async def destroy_session(self, session_id: str):
        """Destroy a session: kill PTY, stop poller, cleanup."""
        session = self._sessions.pop(session_id, None)
        if not session:
            logger.warning(f"No session found for {session_id}")
            return

        # Stop PTY reader
        if session._read_task and not session._read_task.done():
            session._read_task.cancel()
            try:
                await session._read_task
            except asyncio.CancelledError:
                pass

        # Stop watcher
        if session.watcher:
            session.watcher.stop()

        # Stop PTY
        await session.pty.stop()

        logger.info(f"Session destroyed: {session_id}")

    def get_session(self, session_id: str) -> Optional[Session]:
        """Get session by session ID."""
        return self._sessions.get(session_id)

    async def destroy_all(self):
        """Destroy all sessions (for shutdown)."""
        session_ids = list(self._sessions.keys())
        for sid in session_ids:
            await self.destroy_session(sid)

    async def _read_pty_loop(
        self,
        session: Session,
        on_output: Callable[[str], None],
    ):
        """Continuously read PTY output and dispatch to UI callback.

        Prompt detection and busy-state management are handled
        exclusively by the UI layer (main.py on_pty_output).
        """
        try:
            while session.pty.is_alive():
                data = await asyncio.to_thread(session.pty.read, 4096)
                if data:
                    on_output(data)
                else:
                    await asyncio.sleep(0.01)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"PTY read loop error: {e}", exc_info=True)
