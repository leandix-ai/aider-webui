"""
WebUI for Aider CLI — Main Application.
Split-view interface: Terminal (left) + Chat UI (right).
"""

import asyncio
import logging
import os
import secrets
import uuid

from nicegui import app, ui

from .session_manager import SessionManager
from .callbacks import AppCallbacks
from .ui_layout import build_ui

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger(__name__)

# Singleton session manager
sm = SessionManager()


@ui.page("/")
async def main_page():
    """Main application page."""

    # ── State ────────────────────────────────────────────
    state = {"is_busy": False, "messages": [], "qa_mode": False, "pty_buffer": ""}

    # ── References (populated by build_ui) ───────────────
    refs = {
        "chat_container": None,
        "chat_input": None,
        "typing_el": None,
        "empty_state": None,
        "xterm": None,
        "status_label": None,
        "send_btn": None,
        "header_dot": None,
        "scroll_area": None,
    }

    # ── Session helper ───────────────────────────────────
    def get_session():
        sid = str(app.storage.browser.get("session_id", ""))
        return sm.get_session(sid)

    # ── Callbacks ────────────────────────────────────────
    cb = AppCallbacks(state=state, refs=refs, get_session=get_session)

    # ── Build UI ─────────────────────────────────────────
    splitter = build_ui(refs, state, cb)

    # ── Lock input during Aider initialization ───────────
    cb.set_busy(True)
    refs["status_label"].text = "Initializing..."

    # ── Fit terminal helper ──────────────────────────────
    async def fit_terminal(*_args):
        xt = refs["xterm"]
        if not xt:
            return
        xt.fit()
        await asyncio.sleep(0.05)
        session = get_session()
        if session and session.pty.is_alive():
            try:
                cols = await xt.get_columns()
                rows = await xt.get_rows()
                if cols and rows:
                    session.pty.resize(cols, rows)
            except Exception as e:
                logger.debug("fit_terminal resize skipped: %s", e)

    splitter.on("update:model-value", fit_terminal)

    # ── Session lifecycle ────────────────────────────────
    session_id = app.storage.browser.get("session_id")
    if not session_id:
        session_id = str(uuid.uuid4())
        app.storage.browser["session_id"] = session_id
    app.storage.browser["client_id"] = session_id

    async def start_session():
        try:
            await sm.create_session(
                session_id=session_id,
                on_pty_output=cb.on_pty_output,
                on_chat_messages=cb.on_chat_messages,
            )
            logger.info(f"Session started for {session_id}")
            await asyncio.sleep(0.5)
            await fit_terminal()
            # Wait for initial chat history messages to be loaded and rendered,
            # then scroll to bottom so user sees the latest messages
            await asyncio.sleep(1.0)
            if refs["scroll_area"]:
                refs["scroll_area"].scroll_to(percent=1.0)
        except Exception as e:
            logger.error(f"Failed to start session: {e}", exc_info=True)
            refs["status_label"].text = f"Error: {e}"
            xterm = refs["xterm"]
            if xterm:
                xterm.write(f"\r\n\x1b[31mError starting Aider: {e}\x1b[0m\r\n")
                xterm.write(
                    "\x1b[33mMake sure 'aider' is installed and accessible.\x1b[0m\r\n"
                )

    asyncio.create_task(start_session())


# ── App shutdown ─────────────────────────────────────────────
async def shutdown():
    await sm.destroy_all()


app.on_shutdown(shutdown)


# ── Run ──────────────────────────────────────────────────────
def run():
    """Entry point for the aider-webui command."""
    ui.run(
        title="Aider WebUI",
        port=8080,
        dark=True,
        favicon="🤖",
        storage_secret=os.getenv("WEBUI_SECRET", secrets.token_hex(32)),
        reload=False,
    )


if __name__ == "__main__":
    run()
