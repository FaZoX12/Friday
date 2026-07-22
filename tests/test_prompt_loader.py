"""Tests du Prompt Loader."""

import pytest
import tempfile
from pathlib import Path

from friday.llm.prompt_loader import PromptLoader


class TestPromptLoader:
    """Tests du chargement des prompts."""

    def test_load_prompt(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            prompt_file = Path(tmpdir) / "test.md"
            prompt_file.write_text("# Test Prompt\n\nCeci est un test.")

            loader = PromptLoader(Path(tmpdir))
            prompt = loader.get("test")

            assert "Ceci est un test" in prompt

    def test_get_with_context(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            prompt_file = Path(tmpdir) / "greeting.md"
            prompt_file.write_text("Bonjour {name}!")

            loader = PromptLoader(Path(tmpdir))
            prompt = loader.get_with_context("greeting", {"name": "Friday"})

            assert prompt == "Bonjour Friday!"

    def test_missing_prompt(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            loader = PromptLoader(Path(tmpdir))

            with pytest.raises(KeyError):
                loader.get("missing")

    def test_metadata(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            prompt_file = Path(tmpdir) / "system.md"
            prompt_file.write_text("Version : 2.0\nTemperature : 0.5\n\nSystem prompt.")

            loader = PromptLoader(Path(tmpdir))
            meta = loader.get_metadata("system")

            assert meta["version"] == "2.0"
            assert meta["temperature"] == 0.5
