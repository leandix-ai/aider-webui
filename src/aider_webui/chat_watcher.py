"""
Chat history watcher using filesystem events (watchdog).
Watches .aider.chat.history.md for changes and dispatches new messages.

Falls back to polling-based ChatPoller if watchdog is not available.
"""

import asyncio
import logging
import time
from pathlib import Path
from typing import Callable, Optional

from .chat_parser import ChatMessage, parse_history

logger = logging.getLogger(__name__)

# Debounce interval — avoids duplicate events from rapid writes
_DEBOUNCE_SECONDS = 0.3


class ChatWatcher:
    """
    Watches .aider.chat.history.md for changes using watchdog filesystem events.

    When the file is modified, parses the full content and dispatches
    only new messages via the callback. Uses debouncing (300ms) to
    avoid redundant re-parses from rapid sequential writes.
    """

    def __init__(
        self,
        history_file: str,
        on_new_messages: Callable[[list[ChatMessage]], None],
    ):
        self._file_path = Path(history_file)
        self._on_new_messages = on_new_messages
        self._observer = None
        self._last_msg_count: int = 0
        self._last_messages: list[ChatMessage] = []
        self._last_process_time: float = 0
        self._debounce_task: Optional[asyncio.Task] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def start(self):
        """Start watching the history file for changes."""
        from watchdog.observers import Observer
        from watchdog.events import FileSystemEventHandler

        self._loop = asyncio.get_event_loop()

        watcher = self

        class _Handler(FileSystemEventHandler):
            def on_modified(self, event):
                if event.is_directory:
                    return
                src = Path(event.src_path)
                if src.name == watcher._file_path.name:
                    watcher._schedule_process()

        watch_dir = str(self._file_path.parent)
        self._observer = Observer()
        self._observer.schedule(_Handler(), watch_dir, recursive=False)
        self._observer.daemon = True
        self._observer.start()
        logger.info(f"Chat watcher started: {self._file_path}")

        # Load existing messages immediately so the UI shows history on init
        self._schedule_process()

    def _schedule_process(self):
        """Thread-safe: schedule debounced processing on the event loop."""
        if self._loop is None:
            return
        self._loop.call_soon_threadsafe(self._enqueue_debounced)

    def _enqueue_debounced(self):
        """Cancel any pending debounce and schedule a new one."""
        if self._debounce_task and not self._debounce_task.done():
            self._debounce_task.cancel()
        self._debounce_task = asyncio.ensure_future(self._debounced_process())

    async def _debounced_process(self):
        """Wait for debounce interval, then process the file."""
        await asyncio.sleep(_DEBOUNCE_SECONDS)
        await self._process_file()

    async def _process_file(self):
        """Read and parse the history file, dispatching new messages."""
        if not self._file_path.exists():
            return

        try:
            content = await asyncio.to_thread(
                self._file_path.read_text, "utf-8"
            )
            all_messages = parse_history(content)

            new_messages: list[ChatMessage] = []

            if len(all_messages) > self._last_msg_count:
                new_messages = all_messages[self._last_msg_count:]
            elif len(all_messages) < self._last_msg_count:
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
                new_messages = [all_messages[-1]]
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

    def stop(self):
        """Stop the filesystem observer."""
        if self._observer:
            self._observer.stop()
            self._observer.join(timeout=2)
            logger.info("Chat watcher stopped")
        if self._debounce_task and not self._debounce_task.done():
            self._debounce_task.cancel()
