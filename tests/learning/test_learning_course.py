import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from learning_curriculum import CHAPTERS
from learning_files import graph_output_folder, graph_path, list_attachments, read_attachment, save_attachment
from learning_memory import is_complete, read_progress, record_understanding, select_chapter
from learning_teacher import assess_topic, learning_func


class CourseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.account = Path(folder.name) / "accounts.json"
        self.enterContext(patch.dict(os.environ, FRANKE_ENGINEERING_DB=str(Path(folder.name) / "engineering.sqlite3")))

    def test_prologue_unlocks_independent_chapters_and_multiple_users_are_isolated(self):
        user = "student-a"
        self.assertEqual(read_progress(self.account, user), ("prologue", {}))
        with self.assertRaises(PermissionError):
            select_chapter(self.account, user, "applications")
        for topic in range(len(CHAPTERS["prologue"][2])):
            self.assertTrue(record_understanding(self.account, user, "prologue", topic))
            self.assertFalse(record_understanding(self.account, user, "prologue", topic))
        select_chapter(self.account, user, "applications")
        for topic in range(len(CHAPTERS["applications"][2])):
            self.assertTrue(record_understanding(self.account, user, "applications", topic))
        chapter, positions = read_progress(self.account, user)
        self.assertEqual(chapter, "applications")
        self.assertTrue(is_complete("applications", positions))
        self.assertTrue(all(not is_complete(key, positions) for key in ("history", "transistors", "digital", "memory")))
        self.assertEqual(read_progress(self.account, "student-b"), ("prologue", {}))
        self.assertFalse(self.account.exists())

    def test_frank_modes_and_assessment_validation(self):
        with patch("learning_llm.ask_llm", return_value="Frank's answer") as llm:
            self.assertEqual(learning_func("What is a semiconductor?")["explanation"], "Frank's answer")
            self.assertIn("Do not quiz", llm.call_args.args[0])
            learning_func("Why is silicon used?", chapter="prologue", topic_index=1)
            self.assertIn("为什么我们的世界需要半导体", llm.call_args.args[0])
            self.assertIn("Answer interruptions fully", llm.call_args.args[0])
        with patch("learning_llm.ask_llm", side_effect=['{"understood":"true"}', '{"understood":true}', 'bad']) as llm:
            self.assertFalse(assess_topic("prologue", 0, "Explain the distinction.", "I don't know."))
            self.assertTrue(assess_topic("prologue", 0, "Explain the distinction.", "Here is why they differ."))
            self.assertFalse(assess_topic("prologue", 0, "Explain the distinction.", "Next."))
            self.assertFalse(llm.call_args.kwargs["use_tools"])

    def test_private_learning_attachments_are_inaccessible_and_have_no_chat_controls(self):
        selected = save_attachment(self.account, "learner", "notes.txt", b"Silicon notes")
        second = save_attachment(self.account, "learner", "notes.txt", b"Other notes")
        self.assertNotEqual(selected, second)
        self.assertFalse(list_attachments(self.account, "another-user"))
        with self.assertRaises(FileNotFoundError):
            read_attachment(self.account, "another-user", selected)
        with self.assertRaises(ValueError):
            read_attachment(self.account, "learner", "../notes.txt")
        with self.assertRaises(ValueError):
            save_attachment(self.account, "learner", "bad.txt", b"\xff")
        program = (
            "import streamlit as st\n"
            "from learning_ui import render_frank\n"
            "st.session_state.setdefault('messages', [])\n"
            f"render_frank('learner', {str(self.account)!r}, lambda m, i: st.write(m['content']))"
        )
        with patch("learning_ui.learning_func", return_value={"explanation": "Summary"}) as answer:
            app = AppTest.from_string(program).run()
            self.assertFalse(app.get("file_uploader"))
            self.assertFalse(app.selectbox)
            app.chat_input[0].set_value("Explain silicon.").run()
            self.assertFalse(app.exception, list(app.exception))
            self.assertNotIn("attachment", answer.call_args.kwargs)

    def test_graph_tool_exports_into_the_current_learners_storage(self):
        def generate_content(*, config, **_):
            plot = next(tool for tool in config.tools if tool.__name__ == "plot_material")
            result = plot(["AlN"], "Temperature_K", "Band_Gap_eV", "scatter", "AlN band gap")
            self.assertEqual(result["status"], "success")
            self.assertNotIn("file_path", result)
            return SimpleNamespace(text="This graph shows the modeled gap versus temperature.")

        provider = SimpleNamespace(model="test", client=SimpleNamespace(
            models=SimpleNamespace(generate_content=generate_content),
        ))
        with (
            patch.dict(sys.modules, {"blankpage_shared.gemini": provider}),
            patch("blankpage_shared.material_lookup.load_material_training_data",
                  return_value=pd.DataFrame(columns=["formula"])),
        ):
            reply = learning_func("Plot the modeled AlN gap.", graph_output_dir=graph_output_folder(self.account, "a"))
        artifact, = reply["graphs"]
        self.assertEqual(graph_path(self.account, "a", artifact).read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertFalse(graph_path(self.account, "b", artifact).exists())

    def test_chat_opens_course_and_preserves_topic_after_interruption_and_mode_switch(self):
        program = (
            "import streamlit as st\n"
            "from learning_ui import render_frank\n"
            "st.session_state.setdefault('messages', [])\n"
            f"render_frank('learner', {str(self.account)!r}, lambda m, i: st.write(m['content']))"
        )
        with (
            patch("learning_ui.learning_func", side_effect=lambda question, **kwargs: {
                "explanation": f"Frank topic {kwargs.get('topic_index')}: {question}",
            }) as answer,
            patch("learning_ui.assess_topic", side_effect=[False, True]) as assess,
        ):
            app = AppTest.from_string(program).run()
            self.assertFalse(app.exception, list(app.exception))
            self.assertFalse(answer.called)
            app.sidebar.radio[0].set_value("Learning Mode").run()
            self.assertFalse(app.exception, list(app.exception))
            self.assertIn("序章", app.title[0].value)
            self.assertTrue(app.button(key="frank_chapter_applications").disabled)
            self.assertEqual(answer.call_args.kwargs["chapter"], "prologue")
            app.chat_input[0].set_value("为什么硅可以制造芯片？").run()
            self.assertFalse(app.exception, list(app.exception))
            self.assertEqual(answer.call_args.kwargs["topic_index"], 0)
            self.assertEqual(read_progress(self.account, "learner"), ("prologue", {}))
            app.chat_input[0].set_value("导电性可以改变。").run()
            self.assertFalse(app.exception, list(app.exception))
            self.assertEqual(read_progress(self.account, "learner"), ("prologue", {"prologue": 1}))
            app.sidebar.radio[0].set_value("Conversation Mode").run()
            app.chat_input[0].set_value("What is an LED?").run()
            self.assertFalse(app.exception, list(app.exception))
            self.assertIsNone(answer.call_args.kwargs["chapter"])
            self.assertEqual(assess.call_count, 2)
            app.sidebar.radio[0].set_value("Learning Mode").run()
            self.assertTrue(any("我们的世界需要半导体" in item.value for item in app.caption))
