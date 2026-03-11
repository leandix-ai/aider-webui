"""
Application callbacks and state management.
Handles PTY output processing, chat message rendering, busy state, and input events.
"""

import logging
import re
from typing import Callable

from nicegui import app, ui

from .chat_parser import ChatMessage
from .file_picker import PICKER_COMMANDS

logger = logging.getLogger(__name__)

# ── Max input length (security) ──────────────────────────────
MAX_INPUT_LENGTH = 10_000

# ── ANSI / terminal escape stripper ─────────────────────────
_ansi_re = re.compile(
    r"\x1b\[[\x20-\x3f]*[\x40-\x7e]"   # CSI sequences (covers ?;0-9 params)
    r"|\x1b\][^\x07]*\x07"               # OSC sequences
    r"|\x1b[^[\]]"                        # Other ESC + single char
    r"|\x08"                              # Backspace (from spinner)
)

# ── Aider prompt pattern ────────────────────────────────────
_AIDER_PROMPT_RE = re.compile(
    r"(?:aider|repo|ask|code|architect|diff|udiff|whole|help)"
    r"(?:\s*\([^)]*\))?\s*>\s*$"
)

# ── Control-character stripper (security) ────────────────────
_CTRL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class AppCallbacks:
    """
    Encapsulates all UI callbacks for one page session.

    Parameters
    ----------
    state : dict   – mutable page state (is_busy, messages, qa_mode, pty_buffer …)
    refs  : dict   – mutable dict of UI element references
    get_session : callable – returns the current Session or None
    """

    def __init__(
        self,
        state: dict,
        refs: dict,
        get_session: Callable,
    ):
        self.state = state
        self.refs = refs
        self.get_session = get_session
        # Prompt history for arrow-up/down cycling
        self.state.setdefault("prompt_history", [])
        self.state.setdefault("prompt_history_idx", -1)
        self.state.setdefault("prompt_history_saved", "")

    # ── Send to PTY ──────────────────────────────────────────
    def send_to_pty(self, text: str):
        """Send the given text to the PTY and set busy state."""
        session = self.get_session()
        if not session:
            logger.warning("[SEND_TO_PTY] No session found!")
            return

        self.state["pty_buffer"] = ""
        self.set_busy(True)
        session.pty.write(text + "\n")
        logger.info(f"[SEND_TO_PTY] Written to PTY: {text!r}")

    # ── User send ────────────────────────────────────────────
    def on_send(self):
        """Handle user sending a message from chat input."""
        input_el = self.refs["chat_input"]
        if not input_el or not input_el.value or not input_el.value.strip():
            return

        text = input_el.value.strip()
        input_el.value = ""

        # Save to prompt history (avoid consecutive duplicates)
        history = self.state["prompt_history"]
        if not history or history[-1] != text:
            history.append(text)
        self.state["prompt_history_idx"] = -1
        self.state["prompt_history_saved"] = ""

        # ── Security: strip control chars & limit length ─────
        text = _CTRL_CHAR_RE.sub("", text)
        if len(text) > MAX_INPUT_LENGTH:
            text = text[:MAX_INPUT_LENGTH]
            logger.warning("[ON_SEND] Input truncated to %d chars", MAX_INPUT_LENGTH)

        # In Q&A mode, prefix with /ask (unless user already typed a slash command)
        if self.state["qa_mode"] and not text.startswith("/"):
            text = f"/ask {text}"

        # ── Check for picker commands (/add, /read-only, /run) ──
        first_word = text.split()[0] if text.split() else ""
        if first_word in PICKER_COMMANDS:
            self.state["pending_picker_cmd"] = first_word
            picker_dialog = self.refs.get(f"picker_{first_word}")
            if picker_dialog:
                picker_dialog.open()
            return

        logger.info(f"[ON_SEND] User sent: {text!r}")
        self.send_to_pty(text)

    # ── Arrow Up / Down – prompt history ──────────────────────
    def on_input_arrow_up(self):
        """Cycle to the previous (older) prompt in history."""
        history = self.state["prompt_history"]
        if not history:
            return
        input_el = self.refs["chat_input"]
        if not input_el:
            return

        idx = self.state["prompt_history_idx"]
        if idx == -1:
            # First press: save current input and start from most recent
            self.state["prompt_history_saved"] = input_el.value or ""
            idx = len(history) - 1
        else:
            idx = max(0, idx - 1)

        self.state["prompt_history_idx"] = idx
        input_el.value = history[idx]

    def on_input_arrow_down(self):
        """Cycle to the next (newer) prompt in history."""
        history = self.state["prompt_history"]
        idx = self.state["prompt_history_idx"]
        if idx == -1:
            return  # Not browsing history
        input_el = self.refs["chat_input"]
        if not input_el:
            return

        if idx >= len(history) - 1:
            # Past end: restore saved input
            self.state["prompt_history_idx"] = -1
            input_el.value = self.state["prompt_history_saved"]
        else:
            idx += 1
            self.state["prompt_history_idx"] = idx
            input_el.value = history[idx]

    # ── Space triggers picker ────────────────────────────────
    def on_input_space(self):
        """Open file picker when user presses Space right after a picker command."""
        input_el = self.refs["chat_input"]
        if not input_el or not input_el.value:
            return
        text = input_el.value.strip()
        if text in PICKER_COMMANDS:
            input_el.value = ""
            self.state["pending_picker_cmd"] = text
            picker_dialog = self.refs.get(f"picker_{text}")
            if picker_dialog:
                picker_dialog.open()

    # ── "@" triggers file picker ─────────────────────────────
    def on_input_at(self, event_args=None):
        """Open /add file picker when user presses '@'."""
        # e.args may be {"key": "@"} or just "@" depending on NiceGUI version
        if isinstance(event_args, dict):
            key = event_args.get("key", "")
        else:
            key = event_args
        logger.info(f"[ON_INPUT_AT] key={key!r} event_args={event_args!r}")
        if key != "@":
            return
        # Clear the "@" character from input
        input_el = self.refs["chat_input"]
        if input_el:
            val = input_el.value or ""
            input_el.value = val.replace("@", "")
        self.state["pending_picker_cmd"] = "/add"
        picker_dialog = self.refs.get("picker_/add")
        if picker_dialog:
            logger.info("[ON_INPUT_AT] Opening file picker dialog")
            picker_dialog.open()

    # ── "/" triggers Command Palette ──────────────────────────
    def on_input_slash(self, event_args=None):
        """Open Command Palette when user types '/' at the start of input."""
        input_el = self.refs["chat_input"]
        if not input_el:
            return
        val = input_el.value or ""
        # Only trigger when '/' is the first character (just typed)
        if val.strip() not in ("", "/"):
            return
        # Clear the slash so it doesn't stay in the input
        input_el.value = ""
        palette = self.refs.get("command_palette")
        if palette:
            logger.info("[ON_INPUT_SLASH] Opening Command Palette")
            palette.open()

    def on_command_selected(self, cmd: str):
        """Handle user selecting a command from the Command Palette."""
        logger.info(f"[CMD_PALETTE] Selected: {cmd!r}")
        # For picker commands, open file picker directly
        if cmd in PICKER_COMMANDS:
            self.state["pending_picker_cmd"] = cmd
            picker_dialog = self.refs.get(f"picker_{cmd}")
            if picker_dialog:
                picker_dialog.open()
            return
        # For other commands, put command in input and auto-send
        input_el = self.refs["chat_input"]
        if input_el:
            input_el.value = cmd + " "
            input_el.run_method("focus")

    # ── Busy state toggle ────────────────────────────────────
    def set_busy(self, busy: bool):
        """Toggle busy/idle state across all relevant UI elements."""
        if self.state["is_busy"] == busy:
            return
        self.state["is_busy"] = busy
        logger.info(f"set_busy({busy})")

        input_el = self.refs["chat_input"]
        typing_el = self.refs["typing_el"]
        send_btn = self.refs["send_btn"]
        header_dot = self.refs["header_dot"]
        status_label = self.refs["status_label"]

        # Disable/enable chat input
        if input_el:
            if busy:
                input_el.props("disable")
            else:
                input_el.props(remove="disable")
                input_el.run_method("focus")
            try:
                input_el.update()
            except Exception as e:
                logger.debug("UI update skipped (chat_input): %s", e)

        # Disable/enable send button
        if send_btn:
            if busy:
                send_btn.props("disable")
            else:
                send_btn.props(remove="disable")
            try:
                send_btn.update()
            except Exception as e:
                logger.debug("UI update skipped (send_btn): %s", e)

        # Show/hide typing indicator
        if typing_el:
            typing_el.set_visibility(busy)
            try:
                typing_el.update()
            except Exception as e:
                logger.debug("UI update skipped (typing_el): %s", e)

        # Update header status
        if status_label:
            status_label.text = "Processing..." if busy else "Ready"
            try:
                status_label.update()
            except Exception as e:
                logger.debug("UI update skipped (status_label): %s", e)

        # Update header dot color
        if header_dot:
            if busy:
                header_dot.classes(add="busy", remove="")
            else:
                header_dot.classes(remove="busy")
            try:
                header_dot.update()
            except Exception as e:
                logger.debug("UI update skipped (header_dot): %s", e)

    # ── Chat message rendering ───────────────────────────────
    def add_chat_message(self, msg: ChatMessage):
        """Add a chat message to the UI."""
        container = self.refs["chat_container"]
        if not container:
            return

        role_class = "user" if msg.role == "user" else "assistant"
        role_label = "You" if msg.role == "user" else "Aider"

        with container:
            msg_div = ui.element("div").classes(f"chat-msg {role_class}")
            with msg_div:
                ui.html(f'<div class="msg-role">{role_label}</div>')
                ui.markdown(msg.content).classes("w-full")

        self.refs["last_msg_div"] = msg_div
        self.refs["last_msg_obj"] = msg

        if self.refs["empty_state"]:
            self.refs["empty_state"].set_visibility(False)

        if self.refs["scroll_area"]:
            self.refs["scroll_area"].scroll_to(percent=1.0)

    def update_last_chat_message(self, msg: ChatMessage):
        """Update the last chat message in-place (for growing responses)."""
        old_div = self.refs.get("last_msg_div")
        if not old_div:
            self.add_chat_message(msg)
            return

        container = self.refs["chat_container"]
        if not container:
            return

        role_class = "user" if msg.role == "user" else "assistant"
        role_label = "You" if msg.role == "user" else "Aider"

        try:
            old_div.delete()
        except Exception as e:
            logger.debug("Failed to delete old message div: %s", e)

        with container:
            msg_div = ui.element("div").classes(f"chat-msg {role_class}")
            with msg_div:
                ui.html(f'<div class="msg-role">{role_label}</div>')
                ui.markdown(msg.content).classes("w-full")

        self.refs["last_msg_div"] = msg_div
        self.refs["last_msg_obj"] = msg

        if self.refs["scroll_area"]:
            self.refs["scroll_area"].scroll_to(percent=1.0)

    # ── PTY output handler ───────────────────────────────────
    def on_pty_output(self, data: str):
        """Handle PTY output — write to xterm and detect prompts."""
        xterm = self.refs["xterm"]
        if xterm:
            xterm.write(data)

        # Accumulate recent output for prompt detection
        self.state["pty_buffer"] = (self.state.get("pty_buffer", "") + data)[-512:]
        buf = self.state["pty_buffer"]

        # Strip ALL escape sequences and control chars
        clean = _ansi_re.sub("", buf)
        clean = clean.replace("\r", "\n")
        lines = [l.strip() for l in clean.split("\n") if l.strip()]
        last_line = lines[-1] if lines else ""

        # Detect aider prompt to unlock input
        is_prompt = bool(_AIDER_PROMPT_RE.search(last_line))

        # Fallback: bare ">" at end of a SHORT line (≤30 chars)
        if not is_prompt and len(last_line) <= 30 and last_line.endswith(">"):
            is_prompt = True

        # Also match confirmation prompts
        if not is_prompt:
            if last_line.endswith("]:") or last_line.endswith("]: "):
                is_prompt = True
            elif last_line.endswith(": ") and ("(Y)" in last_line or "(N)" in last_line):
                is_prompt = True

        if self.state.get("is_busy", False):
            logger.info(f"[PTY] last_line={last_line!r}  is_prompt={is_prompt}")

        if is_prompt:
            logger.info(f">>> PROMPT DETECTED: {last_line!r}")
            self.set_busy(False)

    # ── Chat poller callback ─────────────────────────────────
    def on_chat_messages(self, messages: list[ChatMessage]):
        """Handle new chat messages from file poller/watcher."""
        logger.info(f"[CHAT] Received {len(messages)} message(s)")
        for msg in messages:
            last_obj = self.refs.get("last_msg_obj")
            if (
                last_obj
                and msg.role == last_obj.role
                and msg.role == "assistant"
                and msg.content != last_obj.content
                and msg not in self.state["messages"]
            ):
                logger.info("[CHAT] Updating last assistant message in-place")
                self.state["messages"][-1] = msg
                self.update_last_chat_message(msg)
            elif msg not in self.state["messages"]:
                logger.info(f"[CHAT] New message: {msg!r}")
                self.state["messages"].append(msg)
                self.add_chat_message(msg)

            if msg.role == "assistant":
                logger.info("[CHAT] Assistant message → calling set_busy(False)")
                self.set_busy(False)

    # ── File picker callback ─────────────────────────────────
    def on_picker_confirm(self, selected_files: list[str]):
        """Callback when user confirms file selection."""
        cmd = self.state.get("pending_picker_cmd", "/add")
        full_command = cmd + " " + " ".join(selected_files)
        logger.info(f"[PICKER] Confirmed: {full_command!r}")
        self.send_to_pty(full_command)

    # ── xterm data handler ───────────────────────────────────
    def on_xterm_data(self, e):
        """Forward xterm keystrokes to PTY."""
        if self.state["is_busy"]:
            return
        session = self.get_session()
        if session and session.pty.is_alive():
            session.pty.write(e.args)
            if e.args == "\r" or e.args == "\n":
                self.state["pty_buffer"] = ""
                self.set_busy(True)
