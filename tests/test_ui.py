from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.dispatcher import build_default_dispatcher, build_menu_categories
from core.ui import (
    FALCON_LOGO,
    Spinner,
    configure_readline,
    format_ai_response,
    parse_key_sequence,
    print_grouped_help,
    render_banner,
    run_interactive_menu,
    save_readline_history,
)


class TestTerminalUI(unittest.TestCase):
    """Tests for Falcon logo, grouped help, spinner, readline, and arrow menu."""

    def test_banner_includes_falcon_logo_and_metadata(self) -> None:
        banner = render_banner("openrouter/free", "1.0.0")
        self.assertIn("Z S S F A L C O N", FALCON_LOGO)
        self.assertIn("Z S S F A L C O N", banner)
        self.assertIn("Your Intelligence. Your Terminal.", banner)
        self.assertIn("openrouter/free", banner)
        self.assertIn("'menu'", banner)
        self.assertIn("'chat'", banner)
        self.assertIn("'setup'", banner)
        self.assertIn("'help'", banner)

        with patch("shutil.get_terminal_size", return_value=os.terminal_size((120, 30))):
            wide_banner = render_banner("openrouter/free", "1.0.0")
            box_lines = [line for line in wide_banner.splitlines() if line.strip()]
            # Verify horizontal centering margin on wide terminal (> 10 spaces each side)
            self.assertTrue(all(line.startswith(" " * 15) for line in box_lines))

    def test_grouped_help_displays_sections(self) -> None:
        dispatcher = build_default_dispatcher()
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_grouped_help(dispatcher.list_commands())

        output = buf.getvalue()
        self.assertIn("Available Commands:", output)
        self.assertIn("Setup & Navigation", output)
        self.assertIn("Free AI & Files", output)
        self.assertIn("Conversation History", output)
        self.assertIn("Persistent Memory", output)
        self.assertIn("Users & Info", output)
        self.assertIn("ask-file <path>", output)

    def test_parse_key_sequence_supports_arrows_and_controls(self) -> None:
        self.assertEqual(parse_key_sequence("\x1b[A"), "UP")
        self.assertEqual(parse_key_sequence("\x1b[B"), "DOWN")
        self.assertEqual(parse_key_sequence("\x1b[C"), "RIGHT")
        self.assertEqual(parse_key_sequence("\x1b[D"), "LEFT")
        self.assertEqual(parse_key_sequence("\r"), "ENTER")
        self.assertEqual(parse_key_sequence("\t"), "TAB")
        self.assertEqual(parse_key_sequence("q"), "QUIT")
        self.assertEqual(parse_key_sequence("\x1b"), "QUIT")
        self.assertEqual(parse_key_sequence("2"), "NUM:2")

    def test_format_ai_response_non_tty_preserves_text(self) -> None:
        sample = "### Heading\nUse `print()` for **output**."
        with patch("core.ui.is_interactive_tty", return_value=False):
            self.assertEqual(format_ai_response(sample), sample)
        with patch("core.ui.is_interactive_tty", return_value=True):
            styled = format_ai_response(sample)
            self.assertIn("Heading", styled)
            self.assertIn("print()", styled)
            self.assertIn("output", styled)

    def test_menu_non_tty_falls_back_to_grouped_help(self) -> None:
        dispatcher = build_default_dispatcher()
        categories = build_menu_categories(dispatcher)
        buf = io.StringIO()
        with redirect_stdout(buf):
            run_interactive_menu(categories, dispatcher.dispatch)
        self.assertIn("Available Commands:", buf.getvalue())

    def test_menu_arrow_navigation_front_and_back_selects_command(self) -> None:
        dispatcher = build_default_dispatcher()
        categories = build_menu_categories(dispatcher)
        selected: list[str] = []

        def _capture(cmd: str) -> bool:
            selected.append(cmd)
            return True

        class _FakeTTYStream(io.StringIO):
            def isatty(self) -> bool:
                return True

        mock_termios = MagicMock()
        mock_termios.tcgetattr.return_value = []
        mock_tty = MagicMock()
        fake_stdout = _FakeTTYStream()

        # Start on page 0 ("AI & Files": chat, ask, ask-file, ai-status),
        # move RIGHT to page 1, move LEFT back to page 0, move DOWN twice to "ask-file", press ENTER.
        key_sequence = ["RIGHT", "LEFT", "DOWN", "DOWN", "ENTER"]
        with patch("core.ui._termios", mock_termios):
            with patch("core.ui._tty", mock_tty):
                with patch("core.ui.sys.stdin.isatty", return_value=True):
                    with patch("core.ui.sys.stdin.fileno", return_value=0):
                        with patch("core.ui.sys.stdout", fake_stdout):
                            with patch("core.ui._read_raw_key", side_effect=key_sequence):
                                run_interactive_menu(categories, _capture)

        self.assertEqual(selected, ["ask-file"])

    def test_spinner_and_readline_run_safely(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            with Spinner("Testing..."):
                pass

        with tempfile.TemporaryDirectory() as tmp_dir:
            hist_path = Path(tmp_dir) / ".zssfalcon_history"
            with patch("core.ui.sys.stdin.isatty", return_value=False):
                self.assertIsNone(configure_readline(["about", "ask", "help"], hist_path))
                save_readline_history(hist_path)

            with patch("core.ui.sys.stdin.isatty", return_value=True):
                result = configure_readline(["about", "ask", "help"], hist_path)
                save_readline_history(result)
                self.assertEqual(result, hist_path)


if __name__ == "__main__":
    unittest.main()
