"""
Command Palette — Shows a filterable popup of all Aider commands.

Triggered when the user types '/' at the start of the chat input.
Displays a searchable list of commands with descriptions; selecting
one fills the input box (or opens the file picker for /add etc.).
"""

import logging
from typing import Callable

from nicegui import ui

logger = logging.getLogger(__name__)

# ── All recognised Aider slash-commands ──────────────────────
AIDER_COMMANDS: list[dict] = [
    {"cmd": "/ask",       "desc": "Ask without editing files",    "icon": "❓"},
    {"cmd": "/add",       "desc": "Add files to context",        "icon": "📂"},
    {"cmd": "/drop",      "desc": "Remove files from context",   "icon": "🗑️"},
    {"cmd": "/clear",     "desc": "Clear chat history",          "icon": "🧹"},
    {"cmd": "/model",     "desc": "Switch model",                "icon": "🤖"},
    {"cmd": "/undo",      "desc": "Undo last change",            "icon": "↩️"},
    {"cmd": "/diff",      "desc": "Show last diff",              "icon": "📝"},
    {"cmd": "/run",       "desc": "Run shell command",           "icon": "▶️"},
    {"cmd": "/read-only", "desc": "Add read-only files",         "icon": "🔒"},
    {"cmd": "/help",      "desc": "Show help",                   "icon": "📖"},
    {"cmd": "/commit",    "desc": "Commit changes",              "icon": "💾"},
    {"cmd": "/lint",      "desc": "Lint and fix files",          "icon": "🔍"},
    {"cmd": "/test",      "desc": "Run tests",                   "icon": "🧪"},
    {"cmd": "/reset",     "desc": "Reset chat + files",          "icon": "🔄"},
    {"cmd": "/map",       "desc": "Show repo map",               "icon": "🗺️"},
    {"cmd": "/settings",  "desc": "Show settings",               "icon": "⚙️"},
    {"cmd": "/tokens",    "desc": "Show token usage",            "icon": "🪙"},
    {"cmd": "/copy",      "desc": "Copy last response",          "icon": "📋"},
    {"cmd": "/paste",     "desc": "Paste from clipboard",        "icon": "📌"},
    {"cmd": "/voice",     "desc": "Toggle voice mode",           "icon": "🎙️"},
    {"cmd": "/editor",    "desc": "Open editor",                 "icon": "✏️"},
    {"cmd": "/quit",      "desc": "Quit Aider",                  "icon": "🚪"},
]


def create_command_palette(
    on_select: Callable[[str], None],
) -> ui.dialog:
    """
    Build the Command Palette dialog.

    Parameters
    ----------
    on_select : callable
        Called with the chosen command string (e.g. "/ask") when the user
        clicks an item or presses Enter on the highlighted item.

    Returns
    -------
    dialog : ui.dialog
    """
    palette_state = {"active_idx": 0, "visible_cmds": list(range(len(AIDER_COMMANDS)))}

    with ui.dialog().props("position=top") as dialog:
        with ui.card().classes("cmd-palette").style("min-width: 480px; max-width: 480px;"):
            # ── Filter input ──
            filter_input = (
                ui.input(placeholder="🔍 Filter commands...")
                .classes("cmd-palette-filter")
                .props("outlined dense dark autofocus")
            )

            # ── Scrollable command list ──
            list_container = (
                ui.column()
                .classes("cmd-palette-list")
                .style("gap: 0;")
            )

    # Keep references to item elements
    item_els: list[dict] = []

    with list_container:
        for i, entry in enumerate(AIDER_COMMANDS):
            cmd_str = entry["cmd"]
            desc = entry["desc"]
            icon = entry["icon"]

            def make_click(c=cmd_str):
                def handler():
                    on_select(c)
                    dialog.close()
                return handler

            item = (
                ui.element("div")
                .classes("cmd-palette-item")
                .on("click", make_click())
            )
            with item:
                ui.html(
                    f'<span class="cmd-palette-icon">{icon}</span>'
                    f'<span class="cmd-palette-cmd">{cmd_str}</span>'
                    f'<span class="cmd-palette-desc">{desc}</span>'
                )

            item_els.append({
                "el": item,
                "cmd": cmd_str,
                "desc": desc,
                "idx": i,
            })

    def _get_visible():
        """Return ordered list of indices of currently visible items."""
        return palette_state["visible_cmds"]

    def _update_highlight():
        """Apply .active class to the item at active_idx, remove from others."""
        visible = _get_visible()
        active = palette_state["active_idx"]
        for vi, item_idx in enumerate(visible):
            if vi == active:
                item_els[item_idx]["el"].classes(add="active")
            else:
                item_els[item_idx]["el"].classes(remove="active")
        # Also remove from items not visible
        visible_set = set(visible)
        for i, info in enumerate(item_els):
            if i not in visible_set:
                info["el"].classes(remove="active")

    def do_filter():
        """Filter items based on current input value."""
        q = (filter_input.value or "").lower().lstrip("/")
        visible = []
        for i, info in enumerate(item_els):
            match = (
                q == ""
                or q in info["cmd"].lower()
                or q in info["desc"].lower()
            )
            info["el"].set_visibility(match)
            if match:
                visible.append(i)
        palette_state["visible_cmds"] = visible
        palette_state["active_idx"] = 0
        _update_highlight()

    def on_keydown(e):
        """Handle keyboard navigation: ArrowUp, ArrowDown, Enter, Escape."""
        key = e.args.get("key", "") if isinstance(e.args, dict) else e.args

        if key == "Escape":
            dialog.close()
            return

        visible = _get_visible()
        if not visible:
            return

        if key == "ArrowDown":
            palette_state["active_idx"] = min(
                palette_state["active_idx"] + 1, len(visible) - 1
            )
            _update_highlight()
            return

        if key == "ArrowUp":
            palette_state["active_idx"] = max(
                palette_state["active_idx"] - 1, 0
            )
            _update_highlight()
            return

        if key == "Enter":
            active = palette_state["active_idx"]
            if 0 <= active < len(visible):
                chosen = item_els[visible[active]]["cmd"]
                on_select(chosen)
                dialog.close()
            return

    filter_input.on("update:model-value", lambda: do_filter())
    filter_input.on(
        "keydown",
        on_keydown,
        args=["key"],
        throttle=0.05,
    )

    # Reset state when dialog opens
    def on_open():
        filter_input.value = ""
        palette_state["visible_cmds"] = list(range(len(AIDER_COMMANDS)))
        palette_state["active_idx"] = 0
        for info in item_els:
            info["el"].set_visibility(True)
        _update_highlight()

    dialog.on("show", on_open)

    return dialog
