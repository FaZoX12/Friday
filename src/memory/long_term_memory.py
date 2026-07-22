"""Long Term Memory - Mémoire persistante SQLite."""

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..agent.interfaces import MemoryRepository

logger = logging.getLogger(__name__)


class LongTermMemory(MemoryRepository):
    """Mémoire persistante dans SQLite.

    Contient: préférences utilisateur, faits mémorisés, paramètres.
    """

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        """Initialise le schéma de la base de données."""
        with sqlite3.connect(self._db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key TEXT UNIQUE NOT NULL,
                    value TEXT NOT NULL,
                    category TEXT DEFAULT 'general',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    importance INTEGER DEFAULT 5
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.commit()
        logger.info("Base de données mémoire initialisée")

    def get(self, key: str) -> Optional[Any]:
        """Récupère une valeur."""
        with sqlite3.connect(self._db_path) as conn:
            cursor = conn.execute(
                "SELECT value FROM memories WHERE key = ?", (key,)
            )
            row = cursor.fetchone()
            if row:
                return json.loads(row[0])
        return None

    def set(self, key: str, value: Any) -> None:
        """Définit une valeur."""
        import time
        json_value = json.dumps(value, ensure_ascii=False)

        with sqlite3.connect(self._db_path) as conn:
            conn.execute("""
                INSERT INTO memories (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
            """, (key, json_value, time.time()))
            conn.commit()
        logger.debug(f"LTM set: {key}")

    def delete(self, key: str) -> None:
        """Supprime une valeur."""
        with sqlite3.connect(self._db_path) as conn:
            conn.execute("DELETE FROM memories WHERE key = ?", (key,))
            conn.commit()

    def search(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Recherche dans la mémoire long terme."""
        with sqlite3.connect(self._db_path) as conn:
            cursor = conn.execute("""
                SELECT key, value, category, created_at, importance
                FROM memories
                WHERE key LIKE ? OR value LIKE ?
                ORDER BY importance DESC, updated_at DESC
                LIMIT ?
            """, (f"%{query}%", f"%{query}%", limit))

            results = []
            for row in cursor.fetchall():
                results.append({
                    "key": row[0],
                    "value": json.loads(row[1]),
                    "category": row[2],
                    "created_at": row[3],
                    "importance": row[4],
                })
            return results

    def save_conversation(self, session_id: str, role: str, content: str) -> None:
        """Sauvegarde un message de conversation."""
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                "INSERT INTO conversations (session_id, role, content) VALUES (?, ?, ?)",
                (session_id, role, content)
            )
            conn.commit()

    def get_conversation(self, session_id: str, limit: int = 100) -> List[Dict[str, Any]]:
        """Récupère l'historique d'une conversation."""
        with sqlite3.connect(self._db_path) as conn:
            cursor = conn.execute(
                "SELECT role, content, timestamp FROM conversations "
                "WHERE session_id = ? ORDER BY timestamp DESC LIMIT ?",
                (session_id, limit)
            )
            return [
                {"role": row[0], "content": row[1], "timestamp": row[2]}
                for row in cursor.fetchall()
            ]
