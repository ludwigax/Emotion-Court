"""
SQLite storage layer for the court chat application.

This module is moved from the root storage.py file.
"""

import json
import sqlite3
import threading
import uuid
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


PUBLIC_CONVERSATION_ID = "all"
AI_USER_ID = "ai_judge"
AI_USER_NAME = "AI 法官"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ai_conversation_id_for_user(user_id: str) -> str:
    # Deterministic, short, stable id per user (easy to delete later).
    return "ai_" + hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:16]


class SqliteStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        # Better concurrency for multiple connections/processes.
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")
        self._init_schema()

    def _table_exists(self, name: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (name,),
        ).fetchone()
        return row is not None

    def _table_columns(self, name: str) -> List[str]:
        rows = self._conn.execute(f"PRAGMA table_info({name})").fetchall()
        return [r["name"] for r in rows]

    def _init_schema(self) -> None:
        with self._lock:
            # Base tables
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    session_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    connect_hash TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL, -- e.g. 'public', 'dm', 'ai'
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversation_participants (
                    conversation_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(conversation_id, user_id),
                    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
                    FOREIGN KEY(user_id) REFERENCES users(session_id) ON DELETE CASCADE
                )
                """
            )

            # Court (debate) state for 1:1 conversations.
            # "red" is the share-link initiator (creator) and speaks first each round.
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS court_sessions (
                    conversation_id TEXT PRIMARY KEY,
                    red_user_id TEXT NOT NULL,
                    blue_user_id TEXT NOT NULL,
                    round_no INTEGER NOT NULL DEFAULT 1,
                    awaiting TEXT NOT NULL DEFAULT 'red', -- 'red' | 'blue' | 'judge'
                    score_red INTEGER NOT NULL DEFAULT 50,
                    score_blue INTEGER NOT NULL DEFAULT 50,
                    status TEXT NOT NULL DEFAULT 'open', -- 'open' | 'closed'
                    ended_reason TEXT,
                    ended_at TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
                    FOREIGN KEY(red_user_id) REFERENCES users(session_id) ON DELETE CASCADE,
                    FOREIGN KEY(blue_user_id) REFERENCES users(session_id) ON DELETE CASCADE
                )
                """
            )

            # If the table existed from an earlier version, ensure newly-added columns exist.
            if self._table_exists("court_sessions"):
                cols = set(self._table_columns("court_sessions"))
                if "status" not in cols:
                    self._conn.execute(
                        "ALTER TABLE court_sessions ADD COLUMN status TEXT NOT NULL DEFAULT 'open'"
                    )
                if "ended_reason" not in cols:
                    self._conn.execute("ALTER TABLE court_sessions ADD COLUMN ended_reason TEXT")
                if "ended_at" not in cols:
                    self._conn.execute("ALTER TABLE court_sessions ADD COLUMN ended_at TEXT")

            # Migrate old schema if needed (messages table with "to" column).
            if self._table_exists("messages"):
                cols = set(self._table_columns("messages"))
                if "to" in cols and "conversation_id" not in cols:
                    legacy = f"messages_legacy_{datetime.now().strftime('%Y%m%d%H%M%S')}"
                    self._conn.execute(f'ALTER TABLE messages RENAME TO "{legacy}"')
                    self._create_messages_table()
                    # Best-effort migrate only the public chat history.
                    rows = self._conn.execute(
                        f'SELECT from_user_id, content, timestamp FROM "{legacy}" WHERE "to" = ? ORDER BY timestamp ASC',
                        (PUBLIC_CONVERSATION_ID,),
                    ).fetchall()
                    for r in rows:
                        self._conn.execute(
                            'INSERT INTO messages(conversation_id, from_user_id, content, timestamp) VALUES(?,?,?,?)',
                            (PUBLIC_CONVERSATION_ID, r["from_user_id"], r["content"], r["timestamp"]),
                        )
            else:
                self._create_messages_table()

            # Indexes
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_conv_participants_user ON conversation_participants(user_id, conversation_id)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_conv_ts ON messages(conversation_id, timestamp)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_from_ts ON messages(from_user_id, timestamp)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_court_sessions_red ON court_sessions(red_user_id, conversation_id)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_court_sessions_blue ON court_sessions(blue_user_id, conversation_id)"
            )

            # Ensure public conversation exists.
            self._conn.execute(
                "INSERT OR IGNORE INTO conversations(id, kind, created_at) VALUES(?,?,?)",
                (PUBLIC_CONVERSATION_ID, "public", _utc_now_iso()),
            )

            # Ensure the AI user exists (so messages can FK to users).
            self._conn.execute(
                "INSERT OR IGNORE INTO users(session_id, name, connect_hash, created_at) VALUES(?,?,?,?)",
                (
                    AI_USER_ID,
                    AI_USER_NAME,
                    hashlib.sha256(f"{AI_USER_ID}_secret_salt".encode("utf-8")).hexdigest()[:12],
                    _utc_now_iso(),
                ),
            )

            self._conn.commit()

    def _create_messages_table(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                from_user_id TEXT NOT NULL,
                content TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
                FOREIGN KEY(from_user_id) REFERENCES users(session_id) ON DELETE CASCADE
            )
            """
        )

    def upsert_user(self, session_id: str, name: str, connect_hash: str) -> None:
        with self._lock:
            row = self._conn.execute(
                "SELECT session_id FROM users WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if row:
                self._conn.execute(
                    "UPDATE users SET name = ? WHERE session_id = ?",
                    (name, session_id),
                )
            else:
                self._conn.execute(
                    "INSERT INTO users(session_id, name, connect_hash, created_at) VALUES(?,?,?,?)",
                    (session_id, name, connect_hash, _utc_now_iso()),
                )
            self._conn.commit()

    def get_user_by_connect_hash(self, connect_hash: str) -> Optional[Tuple[str, str]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT session_id, name FROM users WHERE connect_hash = ?",
                (connect_hash,),
            ).fetchone()
        if not row:
            return None
        return row["session_id"], row["name"]

    def get_user_name(self, user_id: str) -> Optional[str]:
        with self._lock:
            row = self._conn.execute(
                "SELECT name FROM users WHERE session_id = ?",
                (user_id,),
            ).fetchone()
        return row["name"] if row else None

    def create_dm_conversation_by_connect_hash(
        self, creator_id: str, connect_hash: str
    ) -> Dict[str, Any]:
        target = self.get_user_by_connect_hash(connect_hash)
        if not target:
            raise ValueError("Unknown connect hash")
        target_id, target_name = target
        if target_id == creator_id:
            raise ValueError("Cannot create a DM with yourself")
        if target_id == AI_USER_ID:
            raise ValueError("AI user cannot be used to create a DM")

        conversation_id = uuid.uuid4().hex
        now = _utc_now_iso()
        with self._lock:
            self._conn.execute(
                "INSERT INTO conversations(id, kind, created_at) VALUES(?,?,?)",
                (conversation_id, "dm", now),
            )
            self._conn.execute(
                "INSERT INTO conversation_participants(conversation_id, user_id, created_at) VALUES(?,?,?)",
                (conversation_id, creator_id, now),
            )
            self._conn.execute(
                "INSERT INTO conversation_participants(conversation_id, user_id, created_at) VALUES(?,?,?)",
                (conversation_id, target_id, now),
            )
            # Court state: creator is red and always speaks first each round.
            self._conn.execute(
                """
                INSERT INTO court_sessions(
                    conversation_id, red_user_id, blue_user_id, round_no, awaiting, score_red, score_blue, created_at
                )
                VALUES(?,?,?,?,?,?,?,?)
                """,
                (conversation_id, creator_id, target_id, 1, "red", 50, 50, now),
            )
            self._conn.commit()

        return {"id": conversation_id, "kind": "dm", "target_user_id": target_id, "target_name": target_name}

    def get_court_session(self, conversation_id: str) -> Optional[Dict[str, Any]]:
        if not conversation_id or conversation_id == PUBLIC_CONVERSATION_ID:
            return None
        with self._lock:
            row = self._conn.execute(
                """
                SELECT conversation_id, red_user_id, blue_user_id, round_no, awaiting,
                       score_red, score_blue, status, ended_reason, ended_at, created_at
                FROM court_sessions
                WHERE conversation_id = ?
                """,
                (conversation_id,),
            ).fetchone()
        return dict(row) if row else None

    def ensure_court_session(self, conversation_id: str) -> Optional[Dict[str, Any]]:
        """
        Backfill for older DBs where dm conversations exist but court_sessions is missing.
        Chooses a deterministic red/blue based on participant insertion order (created_at then user_id).
        """
        kind = self.get_conversation_kind(conversation_id)
        if kind != "dm":
            return None
        existing = self.get_court_session(conversation_id)
        if existing:
            return existing

        with self._lock:
            rows = self._conn.execute(
                """
                SELECT user_id, created_at
                FROM conversation_participants
                WHERE conversation_id = ?
                ORDER BY created_at ASC, user_id ASC
                """,
                (conversation_id,),
            ).fetchall()
            if len(rows) != 2:
                return None
            red_id = rows[0]["user_id"]
            blue_id = rows[1]["user_id"]
            now = _utc_now_iso()
            self._conn.execute(
                """
                INSERT OR IGNORE INTO court_sessions(
                    conversation_id, red_user_id, blue_user_id, round_no, awaiting, score_red, score_blue, created_at
                )
                VALUES(?,?,?,?,?,?,?,?)
                """,
                (conversation_id, red_id, blue_id, 1, "red", 50, 50, now),
            )
            self._conn.commit()
        return self.get_court_session(conversation_id)

    def get_court_side(self, conversation_id: str, user_id: str) -> Optional[str]:
        cs = self.get_court_session(conversation_id) or self.ensure_court_session(conversation_id)
        if not cs:
            return None
        if user_id == cs["red_user_id"]:
            return "red"
        if user_id == cs["blue_user_id"]:
            return "blue"
        return None

    def set_court_awaiting(self, conversation_id: str, awaiting: str) -> Optional[Dict[str, Any]]:
        if awaiting not in ("red", "blue", "judge"):
            raise ValueError("invalid awaiting")
        with self._lock:
            self._conn.execute(
                "UPDATE court_sessions SET awaiting = ? WHERE conversation_id = ?",
                (awaiting, conversation_id),
            )
            self._conn.commit()
        return self.get_court_session(conversation_id)

    def apply_court_verdict(
        self,
        conversation_id: str,
        *,
        score_red: int,
        score_blue: int,
        advance_round: bool = True,
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            if advance_round:
                self._conn.execute(
                    """
                    UPDATE court_sessions
                    SET score_red = ?, score_blue = ?, round_no = round_no + 1, awaiting = 'red'
                    WHERE conversation_id = ?
                    """,
                    (int(score_red), int(score_blue), conversation_id),
                )
            else:
                self._conn.execute(
                    """
                    UPDATE court_sessions
                    SET score_red = ?, score_blue = ?
                    WHERE conversation_id = ?
                    """,
                    (int(score_red), int(score_blue), conversation_id),
                )
            self._conn.commit()
        return self.get_court_session(conversation_id)

    def close_court_session(
        self,
        conversation_id: str,
        *,
        ended_reason: str,
        ended_at: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        if ended_at is None:
            ended_at = _utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                UPDATE court_sessions
                SET status = 'closed', ended_reason = ?, ended_at = ?
                WHERE conversation_id = ?
                """,
                (ended_reason, ended_at, conversation_id),
            )
            self._conn.commit()
        return self.get_court_session(conversation_id)

    def ensure_ai_conversation_for_user(self, user_id: str) -> Dict[str, Any]:
        """
        Create (or return) a per-user AI test conversation.
        Participants: user_id + AI_USER_ID.
        """
        conversation_id = _ai_conversation_id_for_user(user_id)
        now = _utc_now_iso()
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO conversations(id, kind, created_at) VALUES(?,?,?)",
                (conversation_id, "ai", now),
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO conversation_participants(conversation_id, user_id, created_at) VALUES(?,?,?)",
                (conversation_id, user_id, now),
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO conversation_participants(conversation_id, user_id, created_at) VALUES(?,?,?)",
                (conversation_id, AI_USER_ID, now),
            )
            self._conn.commit()
        return {"id": conversation_id, "kind": "ai", "title": AI_USER_NAME}

    def list_conversations_for_user(self, user_id: str) -> List[Dict[str, Any]]:
        # Always include the public chat at the top.
        conversations: List[Dict[str, Any]] = [
            {"id": PUBLIC_CONVERSATION_ID, "kind": "public", "title": "Public Chat"}
        ]
        # Include per-user AI test session (if present).
        with self._lock:
            ai_rows = self._conn.execute(
                """
                SELECT
                    c.id AS conversation_id,
                    (
                        SELECT MAX(m.timestamp)
                        FROM messages m
                        WHERE m.conversation_id = c.id
                    ) AS last_ts
                FROM conversations c
                JOIN conversation_participants p
                    ON p.conversation_id = c.id AND p.user_id = ?
                WHERE c.kind = 'ai'
                ORDER BY COALESCE(last_ts, c.created_at) DESC
                """,
                (user_id,),
            ).fetchall()
        for r in ai_rows:
            conversations.append(
                {
                    "id": r["conversation_id"],
                    "kind": "ai",
                    "title": "AI 测试",
                    "last_ts": r["last_ts"],
                }
            )

        with self._lock:
            rows = self._conn.execute(
                """
                SELECT
                    c.id AS conversation_id,
                    c.created_at AS created_at,
                    u.session_id AS other_user_id,
                    u.name AS other_name,
                    cs.red_user_id AS red_user_id,
                    cs.blue_user_id AS blue_user_id,
                    u_red.name AS red_name,
                    u_blue.name AS blue_name,
                    cs.round_no AS round_no,
                    cs.awaiting AS awaiting,
                    cs.score_red AS score_red,
                    cs.score_blue AS score_blue,
                    cs.status AS status,
                    cs.ended_reason AS ended_reason,
                    cs.ended_at AS ended_at,
                    (
                        SELECT MAX(m.timestamp)
                        FROM messages m
                        WHERE m.conversation_id = c.id
                    ) AS last_ts
                FROM conversations c
                JOIN conversation_participants p1
                    ON p1.conversation_id = c.id AND p1.user_id = ?
                JOIN conversation_participants p2
                    ON p2.conversation_id = c.id AND p2.user_id <> ?
                JOIN users u
                    ON u.session_id = p2.user_id
                LEFT JOIN court_sessions cs
                    ON cs.conversation_id = c.id
                LEFT JOIN users u_red
                    ON u_red.session_id = cs.red_user_id
                LEFT JOIN users u_blue
                    ON u_blue.session_id = cs.blue_user_id
                WHERE c.kind = 'dm'
                ORDER BY COALESCE(last_ts, c.created_at) DESC
                """,
                (user_id, user_id),
            ).fetchall()

        for r in rows:
            my_side = None
            if r["red_user_id"] == user_id:
                my_side = "red"
            elif r["blue_user_id"] == user_id:
                my_side = "blue"
            conversations.append(
                {
                    "id": r["conversation_id"],
                    "kind": "dm",
                    "other_user_id": r["other_user_id"],
                    "title": r["other_name"],
                    "red_name": r["red_name"],
                    "blue_name": r["blue_name"],
                    "last_ts": r["last_ts"],
                    "my_side": my_side,
                    "round_no": r["round_no"],
                    "awaiting": r["awaiting"],
                    "score_red": r["score_red"],
                    "score_blue": r["score_blue"],
                    "status": r["status"],
                    "ended_reason": r["ended_reason"],
                    "ended_at": r["ended_at"],
                }
            )
        return conversations

    def get_participants(self, conversation_id: str) -> List[str]:
        if conversation_id == PUBLIC_CONVERSATION_ID:
            return []
        with self._lock:
            rows = self._conn.execute(
                "SELECT user_id FROM conversation_participants WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchall()
        return [r["user_id"] for r in rows]

    def get_conversation_kind(self, conversation_id: str) -> Optional[str]:
        with self._lock:
            row = self._conn.execute(
                "SELECT kind FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
        return row["kind"] if row else None

    def insert_message(
        self, conversation_id: str, from_user_id: str, content: List[Dict[str, Any]], timestamp: str
    ) -> None:
        content_json = json.dumps(content, ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                "INSERT INTO messages(conversation_id, from_user_id, content, timestamp) VALUES(?,?,?,?)",
                (conversation_id, from_user_id, content_json, timestamp),
            )
            self._conn.commit()

    def get_history(self, conversation_id: str, limit: int) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT m.from_user_id, u.name AS from_name, m.conversation_id, m.content, m.timestamp
                FROM messages m
                JOIN users u ON u.session_id = m.from_user_id
                WHERE m.conversation_id = ?
                ORDER BY m.timestamp DESC
                LIMIT ?
                """,
                (conversation_id, limit),
            ).fetchall()
        msgs = [self._row_to_message(r) for r in rows]
        msgs.reverse()
        return msgs

    @staticmethod
    def _row_to_message(r: sqlite3.Row) -> Dict[str, Any]:
        try:
            content = json.loads(r["content"])
        except Exception:
            content = [{"type": "text", "data": str(r["content"])}]
        return {
            "from_id": r["from_user_id"],
            "from_name": r["from_name"],
            "conversation_id": r["conversation_id"],
            "content": content,
            "timestamp": r["timestamp"],
        }
