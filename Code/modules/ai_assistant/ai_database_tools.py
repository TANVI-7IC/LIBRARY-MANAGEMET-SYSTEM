"""Parameterized SQLite storage helpers and schema migration for SmartLib AI."""

import json
import sqlite3
import uuid
from datetime import datetime, timedelta

from modules.database_management import connect_db


VALID_ASSISTANT_MODES = ("librarian", "study", "companion", "admin")
VALID_SENDERS = ("user", "assistant")
VALID_FEEDBACK_RATINGS = ("helpful", "not_helpful")


def initialize_ai_database():
    """Create additive SmartLib AI tables and indexes idempotently without touching existing records."""
    connection = connect_db()
    try:
        cursor = connection.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ai_chat_sessions (
                session_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                user_role TEXT NOT NULL,
                assistant_mode TEXT NOT NULL DEFAULT 'librarian'
                    CHECK(assistant_mode IN ('librarian', 'study', 'companion', 'admin')),
                ebook_id TEXT,
                title TEXT NOT NULL DEFAULT 'New Conversation',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                is_archived INTEGER NOT NULL DEFAULT 0 CHECK(is_archived IN (0, 1))
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ai_chat_messages (
                message_id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                sender TEXT NOT NULL CHECK(sender IN ('user', 'assistant')),
                content TEXT NOT NULL,
                citations_json TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(session_id)
                    REFERENCES ai_chat_sessions(session_id)
                    ON DELETE CASCADE
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ai_usage_logs (
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                user_role TEXT NOT NULL,
                assistant_mode TEXT NOT NULL,
                provider TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('ok', 'fallback', 'rate_limited', 'rejected', 'error')),
                latency_ms INTEGER NOT NULL DEFAULT 0 CHECK(latency_ms >= 0),
                created_at TEXT NOT NULL
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ai_feedback (
                feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id INTEGER NOT NULL,
                user_id TEXT NOT NULL,
                rating TEXT NOT NULL CHECK(rating IN ('helpful', 'not_helpful')),
                created_at TEXT NOT NULL,
                UNIQUE(message_id, user_id),
                FOREIGN KEY(message_id)
                    REFERENCES ai_chat_messages(message_id)
                    ON DELETE CASCADE
            )
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ai_sessions_user
            ON ai_chat_sessions(user_id, is_archived, updated_at)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ai_messages_session
            ON ai_chat_messages(session_id, message_id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ai_usage_user_time
            ON ai_usage_logs(user_id, created_at)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ai_feedback_msg_user
            ON ai_feedback(message_id, user_id)
        """)

        connection.commit()
        return True, "SmartLib AI tables initialized successfully."
    except sqlite3.Error as exc:
        connection.rollback()
        return False, f"AI database initialization failed: {exc}"
    finally:
        connection.close()


def _now_iso():
    return datetime.now().isoformat(timespec="seconds")


def create_ai_session(user_id, user_role, assistant_mode="librarian", ebook_id=None, title="New Conversation"):
    """Create a user-owned AI conversation session."""
    clean_user = (user_id or "").strip()
    clean_role = (user_role or "Member").strip() or "Member"
    mode = assistant_mode if assistant_mode in VALID_ASSISTANT_MODES else "librarian"
    clean_title = " ".join((title or "New Conversation").split())[:120] or "New Conversation"
    clean_ebook = (ebook_id or "").strip() or None
    session_id = f"AI_{uuid.uuid4().hex[:14].upper()}"
    now = _now_iso()

    connection = connect_db()
    try:
        connection.execute(
            """
            INSERT INTO ai_chat_sessions (
                session_id, user_id, user_role, assistant_mode,
                ebook_id, title, created_at, updated_at, is_archived
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (session_id, clean_user, clean_role, mode, clean_ebook, clean_title, now, now),
        )
        connection.commit()
        return {
            "session_id": session_id,
            "user_id": clean_user,
            "user_role": clean_role,
            "assistant_mode": mode,
            "ebook_id": clean_ebook,
            "title": clean_title,
            "created_at": now,
            "updated_at": now,
            "is_archived": 0,
        }
    finally:
        connection.close()


def get_user_ai_session(session_id, user_id):
    """Fetch a single AI session strictly owned by user_id."""
    clean_sid = (session_id or "").strip()
    clean_user = (user_id or "").strip()
    if not clean_sid or not clean_user:
        return None

    connection = connect_db()
    try:
        row = connection.execute(
            """
            SELECT session_id, user_id, user_role, assistant_mode, ebook_id,
                   title, created_at, updated_at, is_archived
            FROM ai_chat_sessions
            WHERE session_id = ? AND user_id = ? AND is_archived = 0
            """,
            (clean_sid, clean_user),
        ).fetchone()
        return dict(row) if row is not None else None
    finally:
        connection.close()


def list_user_ai_sessions(user_id, limit=15):
    """List recent non-archived AI sessions owned by user_id."""
    clean_user = (user_id or "").strip()
    if not clean_user:
        return []

    connection = connect_db()
    try:
        rows = connection.execute(
            """
            SELECT session_id, assistant_mode, ebook_id, title, created_at, updated_at
            FROM ai_chat_sessions
            WHERE user_id = ? AND is_archived = 0
            ORDER BY updated_at DESC, rowid DESC
            LIMIT ?
            """,
            (clean_user, max(int(limit), 1)),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        connection.close()


def save_ai_message(session_id, user_id, sender, content, citations=None, update_title=None):
    """Persist a user or assistant message cleanly for an owned active session."""
    if sender not in VALID_SENDERS:
        raise ValueError("Invalid message sender.")

    clean_user = (user_id or "").strip()
    clean_sid = (session_id or "").strip()
    citations_str = json.dumps(citations or [], ensure_ascii=False)
    now = _now_iso()

    connection = connect_db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        owned = connection.execute(
            """
            SELECT session_id, title
            FROM ai_chat_sessions
            WHERE session_id = ? AND user_id = ? AND is_archived = 0
            """,
            (clean_sid, clean_user),
        ).fetchone()
        if owned is None:
            connection.rollback()
            return None

        cursor = connection.execute(
            """
            INSERT INTO ai_chat_messages (session_id, user_id, sender, content, citations_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (clean_sid, clean_user, sender, content, citations_str, now),
        )
        msg_id = cursor.lastrowid

        next_title = owned["title"]
        if update_title and owned["title"] == "New Conversation":
            next_title = " ".join(str(update_title).split())[:72] or owned["title"]

        connection.execute(
            """
            UPDATE ai_chat_sessions
            SET updated_at = ?, title = ?
            WHERE session_id = ? AND user_id = ?
            """,
            (now, next_title, clean_sid, clean_user),
        )
        connection.commit()
        return {
            "message_id": msg_id,
            "session_id": clean_sid,
            "sender": sender,
            "content": content,
            "citations": citations or [],
            "created_at": now,
        }
    except sqlite3.Error:
        connection.rollback()
        return None
    finally:
        connection.close()


def get_session_messages(session_id, user_id, limit=60):
    """Return ordered messages for a session strictly owned by user_id."""
    clean_sid = (session_id or "").strip()
    clean_user = (user_id or "").strip()
    if not clean_sid or not clean_user:
        return None

    connection = connect_db()
    try:
        session_row = connection.execute(
            """
            SELECT session_id, assistant_mode, ebook_id, title, created_at, updated_at
            FROM ai_chat_sessions
            WHERE session_id = ? AND user_id = ? AND is_archived = 0
            """,
            (clean_sid, clean_user),
        ).fetchone()
        if session_row is None:
            return None

        rows = connection.execute(
            """
            SELECT m.message_id, m.session_id, m.sender, m.content,
                   m.citations_json, m.created_at,
                   f.rating AS user_feedback
            FROM ai_chat_messages m
            LEFT JOIN ai_feedback f
              ON f.message_id = m.message_id AND f.user_id = ?
            WHERE m.session_id = ? AND m.user_id = ?
            ORDER BY m.message_id ASC
            LIMIT ?
            """,
            (clean_user, clean_sid, clean_user, max(int(limit), 1)),
        ).fetchall()

        messages = []
        for r in rows:
            try:
                citations = json.loads(r["citations_json"] or "[]")
            except (TypeError, ValueError):
                citations = []
            messages.append({
                "message_id": r["message_id"],
                "session_id": r["session_id"],
                "sender": r["sender"],
                "content": r["content"],
                "citations": citations,
                "created_at": r["created_at"],
                "user_feedback": r["user_feedback"],
            })
        return messages
    finally:
        connection.close()


def clear_user_ai_session(session_id, user_id):
    """Archive/clear an AI session only when owned by user_id."""
    clean_sid = (session_id or "").strip()
    clean_user = (user_id or "").strip()
    if not clean_sid or not clean_user:
        return False

    connection = connect_db()
    try:
        now = _now_iso()
        cur = connection.execute(
            """
            UPDATE ai_chat_sessions
            SET is_archived = 1, updated_at = ?
            WHERE session_id = ? AND user_id = ? AND is_archived = 0
            """,
            (now, clean_sid, clean_user),
        )
        connection.commit()
        return cur.rowcount == 1
    finally:
        connection.close()


def record_ai_usage(user_id, user_role, assistant_mode, provider, status, latency_ms=0):
    """Record minimal operational usage metadata without storing sensitive payloads."""
    clean_user = (user_id or "").strip()
    clean_role = (user_role or "Member").strip() or "Member"
    mode = assistant_mode if assistant_mode in VALID_ASSISTANT_MODES else "librarian"
    clean_status = status if status in ("ok", "fallback", "rate_limited", "rejected", "error") else "error"
    now = _now_iso()

    connection = connect_db()
    try:
        connection.execute(
            """
            INSERT INTO ai_usage_logs (
                user_id, user_role, assistant_mode, provider, status, latency_ms, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (clean_user, clean_role, mode, (provider or "unknown")[:40], clean_status, max(int(latency_ms), 0), now),
        )
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
    finally:
        connection.close()


def count_recent_ai_requests(user_id, window_seconds=60):
    """Count successful/attempted chat turns by user_id within the trailing time window."""
    clean_user = (user_id or "").strip()
    if not clean_user:
        return 0

    cutoff = (datetime.now() - timedelta(seconds=max(int(window_seconds), 1))).isoformat(timespec="seconds")
    connection = connect_db()
    try:
        row = connection.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM ai_usage_logs
            WHERE user_id = ?
              AND created_at >= ?
              AND status IN ('ok', 'fallback', 'error')
            """,
            (clean_user, cutoff),
        ).fetchone()
        return int(row["cnt"] or 0) if row is not None else 0
    finally:
        connection.close()


def save_ai_feedback(message_id, user_id, rating):
    """Save or update helpful/not_helpful feedback strictly for an assistant message owned by user_id."""
    if rating not in VALID_FEEDBACK_RATINGS:
        return False, "Invalid feedback rating.", 400
    try:
        if isinstance(message_id, bool):
            raise ValueError
        mid = int(message_id)
    except (TypeError, ValueError):
        return False, "Invalid message identifier.", 400

    clean_user = (user_id or "").strip()
    if not clean_user:
        return False, "Authentication required.", 401

    now = _now_iso()
    connection = connect_db()
    try:
        msg = connection.execute(
            """
            SELECT m.message_id
            FROM ai_chat_messages m
            JOIN ai_chat_sessions s ON s.session_id = m.session_id
            WHERE m.message_id = ?
              AND m.user_id = ?
              AND m.sender = 'assistant'
              AND s.is_archived = 0
            """,
            (mid, clean_user),
        ).fetchone()
        if msg is None:
            return False, "Assistant message not found.", 404

        connection.execute(
            """
            INSERT INTO ai_feedback (message_id, user_id, rating, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(message_id, user_id)
            DO UPDATE SET rating = excluded.rating, created_at = excluded.created_at
            """,
            (mid, clean_user, rating, now),
        )
        connection.commit()
        return True, "Feedback recorded.", 200
    except sqlite3.Error:
        connection.rollback()
        return False, "Could not save feedback.", 500
    finally:
        connection.close()
