"""Offscreen PyQt5 unit tests for tonytak Control Center v2 ChatView & Markdown."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import Qt  # noqa: E402
from PyQt5.QtGui import QKeyEvent  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from tonytak_cc.core.interfaces import (  # noqa: E402
    EFFORT_HINTS,
    ChatMessage,
    WorkerStatus,
)
from tonytak_cc.ui.chat_view import (  # noqa: E402
    AI_CHANNEL_ID,
    ALL_CHANNEL_ID,
    ChatView,
    _CollapsibleDetails,
    render_markdown_to_html,
    split_markdown_segments,
)

_APP: QApplication | None = None


def _get_app() -> QApplication:
    global _APP
    existing = QApplication.instance()
    if existing is not None:
        _APP = existing  # type: ignore[assignment]
        return _APP
    _APP = QApplication([])
    return _APP


class TestMarkdownEngine(unittest.TestCase):
    """Tests for split_markdown_segments and render_markdown_to_html."""

    def test_split_empty_and_prose_only(self) -> None:
        self.assertEqual(split_markdown_segments(""), [])
        self.assertEqual(split_markdown_segments("   \n  "), [])
        segs = split_markdown_segments("Hello **world**\nLine two")
        self.assertEqual(len(segs), 1)
        self.assertEqual(segs[0]["type"], "text")
        self.assertIn("Hello **world**", segs[0]["content"])

    def test_split_fenced_code_with_language(self) -> None:
        md = "Intro text\n\n```python\ndef add(a, b):\n    return a + b\n```\n\nDone."
        segs = split_markdown_segments(md)
        self.assertEqual(len(segs), 3)
        self.assertEqual(segs[0], {"type": "text", "content": "Intro text"})
        self.assertEqual(segs[1]["type"], "code")
        self.assertEqual(segs[1]["language"], "python")
        self.assertEqual(segs[1]["content"], "def add(a, b):\n    return a + b")
        self.assertEqual(segs[2], {"type": "text", "content": "Done."})

    def test_split_multiple_code_blocks_and_bare_fence(self) -> None:
        md = "```bash\nls -la\n```\nMiddle\n```\nplain text\n```"
        segs = split_markdown_segments(md)
        self.assertEqual([s["type"] for s in segs], ["code", "text", "code"])
        self.assertEqual(segs[0]["language"], "bash")
        self.assertEqual(segs[0]["content"], "ls -la")
        self.assertEqual(segs[1]["content"], "Middle")
        self.assertEqual(segs[2]["language"], "")
        self.assertEqual(segs[2]["content"], "plain text")

    def test_split_unclosed_streaming_fence(self) -> None:
        md = "Streaming reply:\n```json\n{\"status\": \"running\""
        segs = split_markdown_segments(md)
        self.assertEqual(len(segs), 2)
        self.assertEqual(segs[0]["type"], "text")
        self.assertEqual(segs[1]["type"], "code")
        self.assertEqual(segs[1]["language"], "json")
        self.assertEqual(segs[1]["content"], '{"status": "running"')

    def test_render_headings_emphasis_lists_blockquote_hr(self) -> None:
        md = (
            "# Title\n"
            "## Subtitle\n"
            "Some **bold**, *italic*, ~~strike~~, and `code_val`.\n\n"
            "> A quote line\n\n"
            "- Item one\n"
            "- Item two\n\n"
            "1. First\n"
            "2. Second\n\n"
            "---"
        )
        out = render_markdown_to_html(md, theme="dark")
        self.assertIn("<h1", out)
        self.assertIn("<h2", out)
        self.assertIn("<b>bold</b>", out)
        self.assertIn("<i>italic</i>", out)
        self.assertIn("<s>strike</s>", out)
        self.assertIn("code_val", out)
        self.assertIn("<blockquote", out)
        self.assertIn("<ul", out)
        self.assertIn("<ol", out)
        self.assertIn("<hr", out)

    def test_render_gfm_table(self) -> None:
        md = "| Role | Quota | State |\n| :--- | ---: | :---: |\n| architect | 82% | ok |\n"
        out = render_markdown_to_html(md, theme="light")
        self.assertIn("<table", out)
        self.assertIn("<th", out)
        self.assertIn('align="right"', out)
        self.assertIn('align="center"', out)
        self.assertIn("architect", out)
        self.assertIn("82%", out)

    def test_render_links_and_file_urls(self) -> None:
        md = (
            "Open [Contract](file:///tmp/my_contract.md) or visit "
            "https://example.com/docs and file:///home/demo/report_v2.log"
        )
        out = render_markdown_to_html(md, theme="dark")
        self.assertIn('href="file:///tmp/my_contract.md"', out)
        self.assertIn('href="https://example.com/docs"', out)
        self.assertIn('href="file:///home/demo/report_v2.log"', out)
        # Snake_case inside file URLs must not become italic tags.
        self.assertNotIn("<i>contract</i>", out)

    def test_render_escapes_xss_and_blocks_javascript_urls(self) -> None:
        md = (
            "<script>alert(1)</script> "
            '<img src=x onerror="alert(2)"> '
            "[bad](javascript:alert(3))"
        )
        out = render_markdown_to_html(md, theme="dark")
        self.assertNotIn("<script>", out)
        self.assertNotIn("<img ", out)
        self.assertNotIn('href="javascript:', out)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", out)

    def test_render_redacts_secrets_and_highlights_code(self) -> None:
        md = "Token: ya29.a0AfH6SMFakeSecretToken123\n\n```python\ndef hi():\n    return 42\n```"
        out = render_markdown_to_html(md, theme="dark")
        self.assertNotIn("ya29.a0AfH6SMFakeSecretToken123", out)
        self.assertIn("[REDACTED_OAUTH_TOKEN]", out)
        self.assertIn("PYTHON", out)
        self.assertIn("return", out)


class TestChatView(unittest.TestCase):
    """Comprehensive offscreen widget tests for ChatView."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = _get_app()

    def setUp(self) -> None:
        self.view = ChatView()
        self.view.resize(1200, 800)

    def tearDown(self) -> None:
        self.view.composer.completer().popup().hide()
        self.view.set_thinking(False)
        self.view.deleteLater()
        self.app.processEvents()

    def test_initial_state_and_channel_switching(self) -> None:
        self.assertEqual(self.view.current_channel(), AI_CHANNEL_ID)
        self.assertFalse(self.view._ai_controls.isHidden())
        self.assertTrue(self.view._team_controls.isHidden())
        self.assertTrue(self.view._team_meta_bar.isHidden())

        changed_events: list[str] = []
        self.view.channel_changed.connect(changed_events.append)

        self.view.set_active_channel(ALL_CHANNEL_ID)
        self.assertEqual(self.view.current_channel(), ALL_CHANNEL_ID)
        self.assertTrue(self.view._ai_controls.isHidden())
        self.assertFalse(self.view._team_controls.isHidden())
        self.assertFalse(self.view._team_meta_bar.isHidden())
        self.assertEqual(self.view.header_title.text(), "All-Team Feed")

        self.view.set_active_channel("squad_1")
        self.assertEqual(self.view.current_channel(), "squad_1")
        self.assertIn("Squad 1", self.view.header_title.text())

        self.view.set_active_channel("architect")
        self.assertEqual(self.view.current_channel(), "architect")
        self.assertEqual(self.view.header_title.text(), "@architect")
        self.assertEqual(self.view.recipient_combo.currentText(), "architect")

        self.assertEqual(changed_events, [ALL_CHANNEL_ID, "squad_1", "architect"])

    def test_available_models_and_effort_tooltips(self) -> None:
        self.view.set_available_models(
            ["Gemini Hydrogen", "Gemini Neon", "Claude Sonnet 5.5"],
            selected_model="Gemini Neon",
            selected_effort="XHigh",
        )
        items = [self.view.model_combo.itemText(i) for i in range(self.view.model_combo.count())]
        self.assertEqual(items, ["Gemini Hydrogen", "Gemini Neon", "Claude Sonnet 5.5"])
        self.assertEqual(self.view.model_combo.currentText(), "Gemini Neon")
        self.assertEqual(self.view.effort_combo.currentText(), "XHigh")
        self.assertEqual(self.view.effort_combo.toolTip(), EFFORT_HINTS["XHigh"])

    def test_enter_sends_ai_and_shift_enter_inserts_newline(self) -> None:
        captured: list[tuple[str, str, str, bool]] = []
        self.view.send_ai_requested.connect(
            lambda p, m, e, c: captured.append((p, m, e, c))
        )
        self.view.set_available_models(["Gemini Hydrogen"], "Gemini Hydrogen", "Medium")
        self.view.continue_checkbox.setChecked(True)

        self.view.composer.setPlainText("Line 1")
        cursor = self.view.composer.textCursor()
        cursor.movePosition(cursor.End)
        self.view.composer.setTextCursor(cursor)

        shift_enter = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Return, Qt.ShiftModifier, "\n")
        self.view.composer.keyPressEvent(shift_enter)
        self.assertEqual(captured, [])
        self.assertIn("\n", self.view.composer.toPlainText())

        QTest.keyClicks(self.view.composer, "Line 2")
        plain_enter = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Return, Qt.NoModifier, "\r")
        self.view.composer.keyPressEvent(plain_enter)

        self.assertEqual(len(captured), 1)
        prompt, model, effort, cont = captured[0]
        self.assertEqual(prompt, "Line 1\nLine 2")
        self.assertEqual(model, "Gemini Hydrogen")
        self.assertEqual(effort, "Medium")
        self.assertTrue(cont)
        self.assertEqual(self.view.composer.toPlainText(), "")

    def test_send_team_message_with_type_and_parent_id(self) -> None:
        captured: list[tuple[str, str, str, str, str, object]] = []
        self.view.send_team_requested.connect(
            lambda s, r, ch, t, c, pid: captured.append((s, r, ch, t, c, pid))
        )
        self.view.set_active_channel("squad_2")
        self.view.set_messages(
            [
                ChatMessage(
                    id=42,
                    ts="2026-12-28T19:00:00",
                    sender="frontend",
                    recipient="all",
                    channel="squad_2",
                    msg_type="bug_report",
                    content="Button alignment bug on narrow screens",
                )
            ]
        )
        card = self.view.message_cards()[0]
        self.assertIsNotNone(card._reply_btn)
        card._reply_btn.click()  # type: ignore[union-attr]
        self.assertFalse(self.view._reply_banner.isHidden())
        self.assertIn("#42", self.view.reply_label.text())

        self.view.sender_combo.setCurrentText("admin")
        self.view.recipient_combo.setCurrentText("frontend")
        self.view.msg_type_combo.setCurrentText("task")
        self.view.composer.setPlainText("Please fix padding in header")
        self.view.send_btn.click()

        self.assertEqual(
            captured,
            [("admin", "frontend", "squad_2", "task", "Please fix padding in header", 42)],
        )
        self.assertTrue(self.view._reply_banner.isHidden())

    def test_role_autocomplete_suggestions_and_completion(self) -> None:
        suggestions = self.view.composer.mention_suggestions()
        expected_mentions = (
            "@all",
            "@architect",
            "@docs",
            "@frontend",
            "@media_qa",
            "@worker_1",
            "@worker_10",
            "@admin",
            "@server",
        )
        for expected in expected_mentions:
            self.assertIn(expected, suggestions)

        self.view.composer.setPlainText("Ping @arch")
        cursor = self.view.composer.textCursor()
        cursor.movePosition(cursor.End)
        self.view.composer.setTextCursor(cursor)
        self.view.composer._update_completer_popup()
        self.assertEqual(self.view.composer.completer().currentCompletion(), "@architect")

        self.view.composer._insert_completion("@architect")
        self.assertEqual(self.view.composer.toPlainText(), "Ping @architect ")

    def test_streaming_ai_chunks_and_finalize(self) -> None:
        self.view.append_ai_stream_chunk("Hello ")
        self.view.append_ai_stream_chunk("world!\n```python\nprint('hi')")
        cards = self.view.message_cards()
        self.assertEqual(len(cards), 1)
        self.assertFalse(cards[0]._streaming_pill.isHidden())
        self.assertEqual(len(cards[0].code_blocks()), 1)

        final_md = "Hello world!\n```python\nprint('hi')\n```"
        self.view.finalize_ai_response(final_md, metadata={"duration_s": 1.8, "returncode": 0})
        self.assertEqual(len(self.view.message_cards()), 1)
        self.assertTrue(cards[0]._streaming_pill.isHidden())
        self.assertIsNotNone(cards[0].details_widget())

    def test_code_block_copy_button_clipboard(self) -> None:
        snippet = "def greet(name):\n    return f'hi {name}'"
        self.view.append_message(
            {
                "id": 7,
                "sender": "architect",
                "channel": "ai_commander",
                "content": f"Here is code:\n```python\n{snippet}\n```",
            }
        )
        blocks = self.view.message_cards()[0].code_blocks()
        self.assertEqual(len(blocks), 1)
        blocks[0].copy_btn.click()
        self.assertEqual(QApplication.clipboard().text(), snippet)
        self.assertEqual(blocks[0].copy_btn.text(), "Copied ✓")

    def test_collapsible_details_toggle_and_secret_redaction(self) -> None:
        meta = {
            "command": "agy -p test",
            "returncode": 1,
            "duration_s": 2.5,
            "stderr": "Authorization: Bearer ya29.superSecretToken999 sk-abcdefghijklmnop1234",
            "worker_output": "line1\nline2",
        }
        self.assertTrue(_CollapsibleDetails.has_details(meta))
        self.view.set_messages(
            [
                ChatMessage(
                    id=10,
                    sender="worker_2",
                    channel="squad_2",
                    msg_type="status",
                    content="Finished with error",
                    metadata=meta,
                )
            ]
        )
        details = self.view.message_cards()[0].details_widget()
        self.assertIsNotNone(details)
        assert details is not None
        self.assertFalse(details.is_expanded())
        self.assertTrue(details.body_label.isHidden())
        body_text = details.body_label.text()
        self.assertNotIn("ya29.superSecretToken999", body_text)
        self.assertNotIn("sk-abcdefghijklmnop1234", body_text)
        self.assertIn("[REDACTED", body_text)

        details.toggle_btn.click()
        self.assertTrue(details.is_expanded())
        self.assertFalse(details.body_label.isHidden())
        self.assertTrue(details.toggle_btn.text().startswith("▾"))

    def test_worker_status_thinking_cancel_and_channel_counts(self) -> None:
        self.view.set_worker_status(
            WorkerStatus(
                busy=True,
                role="frontend",
                model="Gemini Hydrogen",
                started_at="19:15:00",
            )
        )
        self.assertIn("frontend", self.view.worker_status_label.text())
        self.assertIn("Gemini Hydrogen", self.view.worker_status_detail.text())

        self.view.set_worker_status({"busy": False})
        self.assertEqual(self.view.worker_status_label.text(), "Workers Idle")

        cancels: list[bool] = []
        self.view.cancel_ai_requested.connect(lambda: cancels.append(True))
        self.view.set_thinking(True, "Running agy")
        self.assertFalse(self.view._thinking_banner.isHidden())
        self.assertIn("Running agy", self.view.thinking_label.text())
        self.view.cancel_btn.click()
        self.assertEqual(cancels, [True])
        self.view.set_thinking(False)
        self.assertTrue(self.view._thinking_banner.isHidden())

        self.view.set_channel_counts({"all": 12, "squad_1": 150, "architect": 0})
        self.assertEqual(self.view._channel_buttons["all"].count(), 12)
        self.assertFalse(self.view._channel_buttons["all"]._badge.isHidden())
        self.assertEqual(self.view._channel_buttons["squad_1"]._badge.text(), "99+")
        self.assertTrue(self.view._channel_buttons["architect"]._badge.isHidden())

    def test_theme_switching_and_file_link_signal(self) -> None:
        self.view.set_messages(
            [
                ChatMessage(
                    id=3,
                    sender="architect",
                    channel="all",
                    content="See [spec](file:///tmp/spec.md)\n```bash\necho ok\n```",
                )
            ]
        )
        self.view.apply_theme("light")
        self.assertEqual(self.view._theme, "light")
        self.assertIn("#f8fafc", self.view.styleSheet())
        self.view.apply_theme("dark")
        self.assertEqual(self.view._theme, "dark")
        self.assertIn("#0b1120", self.view.styleSheet())

        clicked: list[str] = []
        self.view.file_link_clicked.connect(clicked.append)
        self.view.message_cards()[0]._on_link_activated("file:///tmp/spec.md")
        self.assertEqual(clicked, ["file:///tmp/spec.md"])

    def test_team_message_type_and_search_filters(self) -> None:
        self.view.set_active_channel(ALL_CHANNEL_ID)
        self.view.set_messages(
            [
                ChatMessage(id=1, sender="architect", channel="all", msg_type="task", content="Build API"),
                ChatMessage(id=2, sender="frontend", channel="all", msg_type="bug_report", content="Crash on save"),
            ]
        )
        self.view._filter_buttons["bug_report"].click()
        self.assertTrue(self.view.message_cards()[0].isHidden())
        self.assertFalse(self.view.message_cards()[1].isHidden())

        self.view._filter_buttons["all"].click()
        self.view.team_search_edit.setText("build")
        self.assertFalse(self.view.message_cards()[0].isHidden())
        self.assertTrue(self.view.message_cards()[1].isHidden())


if __name__ == "__main__":
    unittest.main()
