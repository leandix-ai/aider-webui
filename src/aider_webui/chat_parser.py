"""
Chat history parser.
Parses Aider's .aider.chat.history.md file into structured messages.

Aider's actual format:
    #### <user message text>

    <assistant response text>

    > Tokens: ... Cost: ...

Lines starting with '>' are aider system/meta lines (costs, prompts, etc.)
Lines starting with '# aider chat started' are session markers.
Lines starting with '####' are user messages.
Everything else (non-blank, non-meta) after a user message is the assistant response.
"""

import re
from dataclasses import dataclass


@dataclass
class ChatMessage:
    """Represents a single chat message."""
    role: str       # "user" or "assistant"
    content: str    # Markdown content

    def __eq__(self, other):
        if not isinstance(other, ChatMessage):
            return NotImplemented
        return self.role == other.role and self.content == other.content

    def __hash__(self):
        return hash((self.role, self.content))

    def __repr__(self):
        preview = self.content[:50].replace("\n", "\\n")
        return f"ChatMessage(role={self.role!r}, content={preview!r}...)"


# Matches user prompt lines: #### <message>
_USER_PROMPT_RE = re.compile(r"^####\s+(.+)$", re.MULTILINE)

# Matches aider meta/system lines (starting with >)
_META_LINE_RE = re.compile(r"^>\s+", re.MULTILINE)

# Matches session start markers
_SESSION_RE = re.compile(r"^#\s+aider chat started", re.MULTILINE)


def parse_history(text: str) -> list[ChatMessage]:
    """
    Parse the full chat history text into a list of ChatMessages.

    Aider writes chat history in this format:
        #### <user message>

        <assistant response lines>

        > Tokens: ... Cost: ...
    """
    messages: list[ChatMessage] = []
    user_matches = list(_USER_PROMPT_RE.finditer(text))

    for i, match in enumerate(user_matches):
        # User message is the text after ####
        user_content = match.group(1).strip()
        # Skip raw slash-command entries (e.g. "/ask how are you").
        # Aider writes both the raw command and the processed text;
        # we only want the processed version.
        if user_content and not user_content.startswith("/"):
            messages.append(ChatMessage(role="user", content=user_content))

        # Assistant response is everything between this user prompt
        # and the next user prompt (or end of text),
        # excluding meta lines (>) and session markers (#)
        resp_start = match.end()
        resp_end = user_matches[i + 1].start() if i + 1 < len(user_matches) else len(text)
        resp_block = text[resp_start:resp_end]

        # Extract assistant lines: skip blank, meta (>), and session (#) lines
        assistant_lines = []
        for line in resp_block.split("\n"):
            stripped = line.strip()
            if not stripped:
                # Keep blank lines within a response block (for formatting)
                if assistant_lines:
                    assistant_lines.append("")
                continue
            if stripped.startswith(">"):
                continue
            if stripped.startswith("# aider chat"):
                continue
            assistant_lines.append(line.rstrip())

        # Strip trailing blank lines
        while assistant_lines and not assistant_lines[-1].strip():
            assistant_lines.pop()

        assistant_content = "\n".join(assistant_lines).strip()
        if assistant_content:
            messages.append(ChatMessage(role="assistant", content=assistant_content))

    return messages
