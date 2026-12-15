from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone


MIGRATION_VERSION = "execution-v1"


def migrate(db: sqlite3.Connection) -> None:
    """Apply additive execution tables; safe to call on every process start."""
    db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, checksum TEXT NOT NULL, applied_at TEXT NOT NULL)")
    checksum = hashlib.sha256(MIGRATION_VERSION.encode("utf-8")).hexdigest()
    if db.execute("SELECT 1 FROM schema_migrations WHERE version=?", (MIGRATION_VERSION,)).fetchone():
        return
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS provider_executions (
            id TEXT PRIMARY KEY,
            command_id TEXT NOT NULL,
            step_key TEXT NOT NULL,
            task_kind TEXT NOT NULL,
            role TEXT NOT NULL,
            provider TEXT NOT NULL,
            profile_key TEXT NOT NULL,
            route_version TEXT NOT NULL,
            attempt INTEGER NOT NULL,
            input_hash TEXT NOT NULL,
            request_json TEXT NOT NULL,
            state TEXT NOT NULL,
            external_ref TEXT,
            lease_owner TEXT,
            lease_epoch INTEGER NOT NULL DEFAULT 0,
            lease_until TEXT,
            deadline_at TEXT,
            next_attempt_at TEXT,
            output_json TEXT,
            output_hash TEXT,
            completion_json TEXT,
            usage_json TEXT,
            artifact_ids_json TEXT NOT NULL DEFAULT '[]',
            failure_code TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(command_id, step_key, input_hash, attempt)
        );
        CREATE TABLE IF NOT EXISTS execution_outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            execution_id TEXT NOT NULL UNIQUE,
            request_hash TEXT NOT NULL,
            state TEXT NOT NULL,
            created_at TEXT NOT NULL,
            acknowledged_at TEXT
        );
        CREATE TABLE IF NOT EXISTS chat_instances (
            id TEXT PRIMARY KEY,
            command_id TEXT NOT NULL,
            role TEXT NOT NULL,
            topic_revision TEXT NOT NULL,
            conversation_ref TEXT,
            profile_key TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(command_id, role, topic_revision)
        );
        CREATE TABLE IF NOT EXISTS chat_turns (
            id TEXT PRIMARY KEY,
            execution_id TEXT NOT NULL UNIQUE,
            instance_id TEXT NOT NULL,
            request_marker TEXT NOT NULL UNIQUE,
            submit_state TEXT NOT NULL,
            user_message_ref TEXT,
            response_ref TEXT,
            response_hash TEXT,
            evidence_ref TEXT,
            sent_at TEXT,
            completed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS artifacts (
            id TEXT PRIMARY KEY,
            command_id TEXT NOT NULL,
            execution_id TEXT,
            kind TEXT NOT NULL,
            private_path TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            mime TEXT,
            byte_size INTEGER,
            width INTEGER,
            height INTEGER,
            parent_id TEXT,
            provenance_json TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS artifact_reviews (
            id TEXT PRIMARY KEY,
            artifact_id TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            brief_hash TEXT NOT NULL,
            content_revision_hash TEXT NOT NULL,
            reviewer_execution_id TEXT NOT NULL,
            verdict TEXT NOT NULL,
            scores_json TEXT NOT NULL,
            findings_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS publication_manifests (
            id TEXT PRIMARY KEY,
            command_id TEXT NOT NULL,
            article_id TEXT,
            revision_id TEXT,
            content_hash TEXT NOT NULL,
            image_refs_json TEXT NOT NULL,
            review_refs_json TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(command_id, content_hash)
        );
        CREATE TABLE IF NOT EXISTS provider_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            execution_id TEXT NOT NULL,
            type TEXT NOT NULL,
            sanitized_payload TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    db.execute(
        "INSERT INTO schema_migrations(version, checksum, applied_at) VALUES (?, ?, ?)",
        (MIGRATION_VERSION, checksum, datetime.now(timezone.utc).isoformat()),
    )
    db.commit()
