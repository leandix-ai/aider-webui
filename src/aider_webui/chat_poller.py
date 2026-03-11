"""
Chat history file poller.
Polls .aider.chat.history.md for changes and dispatches new messages.
"""

import asyncio
import logging
import os
from pathlib import Path
from typing import Callable, Optional

from .chat_parser import ChatMessage, parse_history

logger = logging.getLogger(__name__)


class ChatPoller:
    """
    Async task that polls .aider.chat.history.md every 500ms.
    When new content is detected, parses delta and calls the callback.

    Handles the edge case where Aider truncates and rewrites the file
    by tracking _last_msg_count instead of relying on content prefix matching.
    """

    POLL_INTERVAL = 0.5  # seconds

    def __init__(
        self,
        history_file: str,
        on_new_messages: Callable[[list[ChatMessage]], None],
    ):
        self._file_path = Path(history_file)
        self._on_new_messages = on_new_messages
        self._task: Optional[asyncio.Task] = None
        self._last_mtime: float = 0
        self._last_size: int = 0
        self._last_msg_count: int = 0
        self._last_messages: list[ChatMessage] = []

    def start(self):
        """Start the polling asyncio task."""
        if self._task and not self._task.done():
            logger.warning("Poller already running")
            return

        self._task = asyncio.create_task(self._poll_loop())
        logger.info(f"Chat poller started: {self._file_path}")

    def stop(self):
        """Stop the polling task."""
        if self._task and not self._task.done():
            self._task.cancel()
            logger.info("Chat poller stopped")

    async def _poll_loop(self):
        """Main polling loop."""
        try:
            while True:
                await self._check_file()
                await asyncio.sleep(self.POLL_INTERVAL)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Chat poller error: {e}", exc_info=True)

    async def _check_file(self):
        """Check if the history file has changed.

        Always re-parses the full file and uses index-based tracking
        to determine truly new messages. This avoids ordering bugs
        caused by delta-only parsing of partial/growing responses.
        """
        if not self._file_path.exists():
            return

        try:
            stat = self._file_path.stat()
            mtime = stat.st_mtime
            size = stat.st_size

            # Skip if no change
            if mtime == self._last_mtime and size == self._last_size:
                return

            self._last_mtime = mtime
            self._last_size = size

            # Read and parse the FULL file every time
            content = await asyncio.to_thread(
                self._file_path.read_text, "utf-8"
            )
            all_messages = parse_history(content)

            new_messages: list[ChatMessage] = []

            if len(all_messages) > self._last_msg_count:
                # New messages were added
                new_messages = all_messages[self._last_msg_count:]
            elif len(all_messages) < self._last_msg_count:
                # File was truncated — reset tracking
                logger.warning(
                    f"History file shrank: {self._last_msg_count} → "
                    f"{len(all_messages)} messages, resetting count"
                )
                self._last_msg_count = len(all_messages)
                self._last_messages = list(all_messages)
                return
            elif (
                all_messages
                and self._last_messages
                and all_messages[-1] != self._last_messages[-1]
            ):
                # Same count but last message content changed (still growing)
                # Send as an update so the UI can refresh it in-place
                new_messages = [all_messages[-1]]
                # Don't increment _last_msg_count — count hasn't changed
                self._last_messages = list(all_messages)
                if new_messages:
                    self._on_new_messages(new_messages)
                return

            self._last_msg_count = len(all_messages)
            self._last_messages = list(all_messages)

            if new_messages:
                self._on_new_messages(new_messages)

        except Exception as e:
            logger.error(f"Error reading history file: {e}")

