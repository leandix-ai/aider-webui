"""
Unit tests for chat_parser.parse_history().
"""

from aider_webui.chat_parser import ChatMessage, parse_history


class TestParseHistory:
    """Tests for the parse_history() function."""

    def test_empty_input(self):
        """Empty string produces no messages."""
        assert parse_history("") == []

    def test_single_user_message(self):
        """A single #### line yields one user message (no assistant)."""
        text = "#### Hello world\n"
        result = parse_history(text)
        assert len(result) == 1
        assert result[0] == ChatMessage(role="user", content="Hello world")

    def test_user_and_assistant(self):
        """#### user line followed by assistant text."""
        text = (
            "#### What is Python?\n"
            "\n"
            "Python is a programming language.\n"
            "\n"
            "> Tokens: 100 Cost: $0.01\n"
        )
        result = parse_history(text)
        assert len(result) == 2
        assert result[0] == ChatMessage(role="user", content="What is Python?")
        assert result[1] == ChatMessage(role="assistant", content="Python is a programming language.")

    def test_meta_lines_skipped(self):
        """Lines starting with > are excluded from assistant content."""
        text = (
            "#### Hi\n"
            "\n"
            "Hello there!\n"
            "> Tokens: 50 Cost: $0.005\n"
            "> Some other meta\n"
        )
        result = parse_history(text)
        assert len(result) == 2
        assert result[1].content == "Hello there!"

    def test_session_markers_skipped(self):
        """Session start markers (# aider chat started) are ignored."""
        text = (
            "# aider chat started at 2024-01-01\n"
            "\n"
            "#### Hi\n"
            "\n"
            "Hello!\n"
        )
        result = parse_history(text)
        assert len(result) == 2
        assert result[0].content == "Hi"
        assert result[1].content == "Hello!"

    def test_slash_commands_skipped(self):
        """User messages that start with / are skipped."""
        text = (
            "#### /ask What is Python?\n"
            "\n"
            "#### What is Python?\n"
            "\n"
            "Python is a language.\n"
        )
        result = parse_history(text)
        # /ask line is skipped, only the processed version appears
        assert len(result) == 2
        assert result[0].content == "What is Python?"
        assert result[1].content == "Python is a language."

    def test_multiple_conversations(self):
        """Multiple user/assistant pairs parsed correctly."""
        text = (
            "#### Question 1\n"
            "\n"
            "Answer 1\n"
            "\n"
            "> Tokens: 50\n"
            "\n"
            "#### Question 2\n"
            "\n"
            "Answer 2\n"
            "\n"
            "> Tokens: 60\n"
        )
        result = parse_history(text)
        assert len(result) == 4
        assert result[0].content == "Question 1"
        assert result[1].content == "Answer 1"
        assert result[2].content == "Question 2"
        assert result[3].content == "Answer 2"

    def test_multiline_assistant_response(self):
        """Assistant responses with multiple lines and blank lines."""
        text = (
            "#### Explain lists\n"
            "\n"
            "Lists are ordered collections.\n"
            "\n"
            "Example:\n"
            "```python\n"
            "x = [1, 2, 3]\n"
            "```\n"
            "\n"
            "> Tokens: 120\n"
        )
        result = parse_history(text)
        assert len(result) == 2
        assert "Lists are ordered collections." in result[1].content
        assert "```python" in result[1].content
        assert "x = [1, 2, 3]" in result[1].content

    def test_user_message_only_no_response(self):
        """A user message with no assistant response."""
        text = "#### hello\n\n> Tokens: 5\n"
        result = parse_history(text)
        assert len(result) == 1
        assert result[0].role == "user"

    def test_chat_message_equality(self):
        """ChatMessage __eq__ and __hash__."""
        m1 = ChatMessage(role="user", content="hi")
        m2 = ChatMessage(role="user", content="hi")
        m3 = ChatMessage(role="assistant", content="hi")

        assert m1 == m2
        assert m1 != m3
        assert hash(m1) == hash(m2)
        assert hash(m1) != hash(m3)

    def test_chat_message_repr(self):
        """ChatMessage __repr__ shows truncated content."""
        msg = ChatMessage(role="user", content="a" * 100)
        r = repr(msg)
        assert "user" in r
        assert len(r) < 200  # Truncated

    def test_chat_message_not_equal_to_other_types(self):
        """ChatMessage != non-ChatMessage returns NotImplemented."""
        msg = ChatMessage(role="user", content="hi")
        assert msg != "not a message"
        assert msg != 42
