"""Tests de la mémoire."""

import pytest
import tempfile
from pathlib import Path

from friday.memory.working_memory import WorkingMemory
from friday.memory.long_term_memory import LongTermMemory


class TestWorkingMemory:
    """Tests de la mémoire temporaire."""

    def test_set_get(self):
        wm = WorkingMemory()
        wm.set("key", "value")

        assert wm.get("key") == "value"

    def test_search(self):
        wm = WorkingMemory()
        wm.set("goal", "Ouvrir Discord")
        wm.set("plan", ["step1", "step2"])

        results = wm.search("Discord")
        assert len(results) == 1
        assert results[0]["key"] == "goal"

    def test_clear(self):
        wm = WorkingMemory()
        wm.set("key", "value")
        wm.clear()

        assert wm.get("key") is None


class TestLongTermMemory:
    """Tests de la mémoire persistante."""

    def test_set_get(self):
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            ltm = LongTermMemory(Path(tmp.name))
            ltm.set("pref_language", "fr")

            assert ltm.get("pref_language") == "fr"

    def test_search(self):
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            ltm = LongTermMemory(Path(tmp.name))
            ltm.set("pref_theme", "dark")
            ltm.set("pref_language", "fr")

            results = ltm.search("pref")
            assert len(results) == 2

    def test_conversation(self):
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            ltm = LongTermMemory(Path(tmp.name))
            ltm.save_conversation("session1", "user", "Hello")
            ltm.save_conversation("session1", "assistant", "Hi")

            conv = ltm.get_conversation("session1")
            assert len(conv) == 2
            assert conv[1]["role"] == "user"  # DESC order
