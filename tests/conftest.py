"""Configuration pytest pour Friday V2."""

import pytest
import tempfile
from pathlib import Path


@pytest.fixture
def temp_db():
    """Fournit une base de données temporaire."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        yield Path(tmp.name)
