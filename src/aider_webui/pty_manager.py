"""
PTY (Pseudo-Terminal) Manager.
Handles spawning and managing Aider CLI processes via pywinpty on Windows.
"""

import asyncio
import logging
import sys
from typing import Optional, Callable

logger = logging.getLogger(__name__)


class PtyManager:
    """
    Manages a single PTY process running Aider CLI.
    Uses pywinpty on Windows, pty module on Unix.
    """

    def __init__(self):
        self._process = None
        self._alive = False
        self._read_task: Optional[asyncio.Task] = None
        self._on_output: Optional[Callable[[str], None]] = None

    async def start(
        self,
        command: str,
        env: dict[str, str],
        cwd: str,
        cols: int = 120,
        rows: int = 30,
    ):
        """Spawn Aider CLI in a PTY."""
        if self._alive:
            logger.warning("PTY already running, stopping first")
            await self.stop()

        if sys.platform == "win32":
            await self._start_windows(command, env, cwd, cols, rows)
        else:
            await self._start_unix(command, env, cwd, cols, rows)

        self._alive = True
        logger.info(f"PTY started: {command} (cwd={cwd}, {cols}x{rows})")

    async def _start_windows(
        self, command: str, env: dict, cwd: str, cols: int, rows: int
    ):
        """Start PTY on Windows using pywinpty."""
        from winpty import PtyProcess

        try:
            self._process = PtyProcess.spawn(
                command,
                cwd=cwd,
                env=env,
                dimensions=(rows, cols),
            )
        except FileNotFoundError:
            raise RuntimeError(
                f"Command not found: {command!r}. "
                f"Is aider installed and in your PATH?"
            )
        except Exception as e:
            raise RuntimeError(f"Failed to spawn PTY process: {e}") from e

    async def _start_unix(
        self, command: str, env: dict, cwd: str, cols: int, rows: int
    ):
        """Start PTY on Unix using pty module."""
        import pty
        import os
        import fcntl
        import struct
        import termios

        # Create PTY pair
        master_fd, slave_fd = pty.openpty()

        # Set terminal size
        winsize = struct.pack("HHHH", rows, cols, 0, 0)
        fcntl.ioctl(slave_fd, termios.TIOCSWINSZ, winsize)

        # Spawn process
        import subprocess

        self._unix_master_fd = master_fd
        self._unix_process = subprocess.Popen(
            command.split(),
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            cwd=cwd,
            env=env,
            preexec_fn=os.setsid,
        )
        os.close(slave_fd)

    def write(self, data: str):
        """Send input to PTY stdin."""
        if not self._alive:
            logger.warning("Cannot write: PTY not running")
            return

        if sys.platform == "win32":
            self._process.write(data)
        else:
            import os
            os.write(self._unix_master_fd, data.encode())

    def read(self, size: int = 4096) -> str:
        """Read output from PTY stdout (blocking)."""
        if not self._alive:
            return ""

        try:
            if sys.platform == "win32":
                return self._process.read(size)
            else:
                import os
                data = os.read(self._unix_master_fd, size)
                return data.decode("utf-8", errors="replace")
        except EOFError:
            self._alive = False
            return ""
        except Exception as e:
            logger.error(f"PTY read error: {e}")
            return ""

    def resize(self, cols: int, rows: int):
        """Resize PTY terminal dimensions."""
        if not self._alive:
            return

        try:
            if sys.platform == "win32":
                self._process.setwinsize(rows, cols)
            else:
                import fcntl
                import struct
                import termios
                winsize = struct.pack("HHHH", rows, cols, 0, 0)
                fcntl.ioctl(
                    self._unix_master_fd, termios.TIOCSWINSZ, winsize
                )
        except Exception as e:
            logger.error(f"PTY resize error: {e}")

    async def stop(self):
        """Kill PTY process and cleanup."""
        if not self._alive:
            return

        self._alive = False
        logger.info("Stopping PTY process...")

        try:
            if sys.platform == "win32":
                self._process.terminate()
            else:
                import os
                import signal
                os.killpg(os.getpgid(self._unix_process.pid), signal.SIGTERM)
                os.close(self._unix_master_fd)
        except Exception as e:
            logger.error(f"PTY stop error: {e}")

    def is_alive(self) -> bool:
        """Check if PTY process is still running."""
        if not self._alive:
            return False

        try:
            if sys.platform == "win32":
                return self._process.isalive()
            else:
                return self._unix_process.poll() is None
        except Exception:
            self._alive = False
            return False
