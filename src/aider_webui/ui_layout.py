"""
UI layout builder for the Aider WebUI.
Constructs the NiceGUI page layout: header, splitter, terminal, chat panel,
file picker dialogs. Wires UI elements to the provided callbacks.
"""

import asyncio
import logging
from pathlib import Path

from nicegui import app, ui

from .file_picker import create_file_picker_dialog, PICKER_COMMANDS
from .command_palette import create_command_palette

logger = logging.getLogger(__name__)

_STATIC_DIR = Path(__file__).parent / "static"


def build_ui(refs: dict, state: dict, cb) -> ui.splitter:
    """
    Build the full page layout and populate *refs* with element handles.

    Parameters
    ----------
    refs : dict  – will be populated with UI element references
    state : dict – mutable page state
    cb   : AppCallbacks instance

    Returns
    -------
    splitter : the main splitter element (needed for resize wiring)
    """
    # Add custom CSS
    ui.add_css((_STATIC_DIR / "styles.css").read_text(encoding="utf-8"))

    with ui.column().classes("main-container"):
        # ── Header ───────────────────────────────────────
        with ui.row().classes("header-bar"):
            ui.label("AIDER WEBUI").classes("header-logo")
            header_dot = ui.element("div").classes("header-dot")
            refs["header_dot"] = header_dot
            status_label = ui.label("Connecting...").classes("header-status")
            refs["status_label"] = status_label

        # ── Splitter: Terminal (left) | Chat (right) ─────
        with ui.splitter(value=50).classes("w-full flex-grow") as splitter:

            # ── Left: Terminal Panel ─────────────────────
            with splitter.before:
                with ui.column().classes("terminal-panel w-full h-full").style("gap: 0"):
                    ui.html("""
                        <div class="terminal-header">
                            <div class="terminal-title">
                                ⬛ Terminal
                            </div>
                        </div>
                    """)

                    xterm = ui.xterm(
                        options={
                            "theme": {
                                "background": "#0d1117",
                                "foreground": "#e6edf3",
                                "cursor": "#58a6ff",
                                "cursorAccent": "#0d1117",
                                "selectionBackground": "rgba(88, 166, 255, 0.3)",
                                "black": "#484f58",
                                "red": "#ff7b72",
                                "green": "#3fb950",
                                "yellow": "#d29922",
                                "blue": "#58a6ff",
                                "magenta": "#bc8cff",
                                "cyan": "#39c5cf",
                                "white": "#b1bac4",
                                "brightBlack": "#6e7681",
                                "brightRed": "#ffa198",
                                "brightGreen": "#56d364",
                                "brightYellow": "#e3b341",
                                "brightBlue": "#79c0ff",
                                "brightMagenta": "#d2a8ff",
                                "brightCyan": "#56d4dd",
                                "brightWhite": "#f0f6fc",
                            },
                            "fontFamily": "'JetBrains Mono', 'Cascadia Code', Consolas, monospace",
                            "fontSize": 14,
                            "cursorBlink": True,
                            "scrollback": 10000,
                        }
                    ).style("flex: 1; width: 100%; overflow: hidden;")
                    refs["xterm"] = xterm

            # ── Right: Chat Panel ────────────────────────
            with splitter.after:
                with ui.column().classes("chat-panel w-full h-full"):
                    ui.html('<div class="chat-header">💬 Chat History</div>')

                    scroll_area = ui.scroll_area().classes("flex-grow")
                    refs["scroll_area"] = scroll_area
                    with scroll_area:
                        chat_container = ui.column().classes("w-full").style(
                            "padding: 16px; gap: 12px;"
                        )
                    refs["chat_container"] = chat_container

                    # Typing indicator
                    typing_el = ui.row().classes("typing-indicator")
                    with typing_el:
                        ui.html("""
                            <div class="typing-dots">
                                <span></span><span></span><span></span>
                            </div>
                        """)
                        ui.label("Aider is thinking...")
                    typing_el.set_visibility(False)
                    refs["typing_el"] = typing_el

                    # Empty state
                    empty_state = ui.html("""
                        <div class="chat-empty">
                            <div class="chat-empty-icon">🤖</div>
                            <div class="chat-empty-text">
                                Chat history will appear here
                            </div>
                            <div class="chat-empty-text" style="font-size: 11px;">
                                Interact with Aider via terminal or type below
                            </div>
                        </div>
                    """)
                    refs["empty_state"] = empty_state

                    # Input area
                    with ui.row().classes("chat-input-area w-full items-center"):
                        chat_input = (
                            ui.input(placeholder="Send a message to Aider...")
                            .classes("flex-grow")
                            .props('outlined dense dark')
                            .on("keydown.enter", lambda: cb.on_send())
                            .on("keydown.space", lambda: cb.on_input_space())
                            .on("keydown.up.prevent", lambda: cb.on_input_arrow_up())
                            .on("keydown.down.prevent", lambda: cb.on_input_arrow_down())
                        )
                        refs["chat_input"] = chat_input

                        # Detect "@" key to open file picker immediately
                        chat_input.on(
                            "keydown",
                            lambda e: cb.on_input_at(e.args),
                            args=["key"],
                            throttle=0.3,
                        )

                        # Detect "/" key to open Command Palette
                        chat_input.on(
                            "keydown./",
                            lambda: cb.on_input_slash(),
                            throttle=0.3,
                        )

                        # Q&A mode toggle
                        ui.checkbox(
                            "Q&A",
                            value=False,
                            on_change=lambda e: state.update({"qa_mode": e.value}),
                        ).tooltip("Enable Q&A mode (sends prompts as /ask)").props("dense color=cyan")

                        send_btn = ui.button(
                            icon="send",
                            on_click=lambda: cb.on_send(),
                        ).props("flat dense round color=primary")
                        refs["send_btn"] = send_btn

    # ── Command Palette ──────────────────────────────────────
    palette_dlg = create_command_palette(on_select=cb.on_command_selected)
    refs["command_palette"] = palette_dlg

    # ── File Picker Dialogs ──────────────────────────────────
    from .session_manager import SessionManager
    sm = SessionManager()
    cwd = sm.config.working_dir
    for cmd_name, cmd_cfg in PICKER_COMMANDS.items():
        dlg = create_file_picker_dialog(
            root_dir=cwd,
            on_confirm=cb.on_picker_confirm,
            multi=cmd_cfg.get("multi", True),
            filter_type=cmd_cfg.get("filter"),
        )
        refs[f"picker_{cmd_name}"] = dlg

    # Wire xterm data → PTY
    xterm.on("data", cb.on_xterm_data)

    return splitter
