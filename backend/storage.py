"""Local SQLite history with AES-256-GCM encrypted payloads."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from security import hmac_sha256_hex

VENDOR_PATH = Path(__file__).resolve().parent / "vendor"
if str(VENDOR_PATH) not in sys.path:
    sys.path.insert(0, str(VENDOR_PATH))

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:
    # The checked-in vendor wheel can target a different CPython minor
    # version than the runtime used on a developer machine.  Retry with the
    # environment package instead of failing during the API import; the
    # vendor path remains the first choice for compatible offline installs.
    if str(VENDOR_PATH) in sys.path:
        sys.path.remove(str(VENDOR_PATH))
    for module_name in list(sys.modules):
        if module_name == "cryptography" or module_name.startswith("cryptography."):
            del sys.modules[module_name]
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM


DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_SETTINGS = {
    "active_bazi_version": "bazi-ziping-0.2.0",
    "active_meihua_version": "meihua-0.2.0",
    "active_qimen_version": "qimen-0.1.0",
    "active_liuren_version": "xiaoliuren-0.1.0",
    "active_liuyao_version": "liuyao-0.1.0",
}


class LocalStore:
    def __init__(self, data_dir: str | None = None):
        self.data_dir = Path(data_dir or os.environ.get("QIGUA_DATA_DIR", DEFAULT_DATA_DIR))
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "qigua.sqlite3"
        self.key_path = self.data_dir / ".device.key"
        self._key = self._load_key()
        # The device key is the default root for HMAC fingerprints.  A stable
        # deployment secret can be supplied for a multi-process/multi-host
        # deployment; the legacy key remains accepted for records created
        # before that secret was configured.  HMAC is deliberately separate
        # from AES-GCM below: hashes cannot be decrypted.
        self._legacy_hash_key = hmac.new(self._key, b"qigua-hmac-sha256-v1", "sha256").digest()
        configured_hash_secret = os.environ.get("QIGUA_HASH_SECRET", "").strip()
        self._hash_key = hashlib.sha256(configured_hash_secret.encode("utf-8")).digest() if configured_hash_secret else self._legacy_hash_key
        self._init_db()

    def _load_key(self) -> bytes:
        if self.key_path.exists():
            key = self.key_path.read_bytes()
            if len(key) == 32:
                return key
        key = secrets.token_bytes(32)
        self.key_path.write_bytes(key)
        try:
            self.key_path.chmod(0o600)
        except OSError:
            pass
        return key

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=15.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute("PRAGMA busy_timeout=15000")
        connection.execute("PRAGMA temp_store=MEMORY")
        return connection

    @staticmethod
    def _ensure_column(connection: sqlite3.Connection, table: str, column: str, declaration: str) -> None:
        columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in columns:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS history (
                    id TEXT PRIMARY KEY,
                    domain TEXT NOT NULL,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    payload BLOB NOT NULL,
                    payload_hash TEXT NOT NULL DEFAULT ''
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS annotations (
                    target_key TEXT PRIMARY KEY,
                    target_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    payload BLOB NOT NULL,
                    payload_hash TEXT NOT NULL DEFAULT ''
                )
            """)
            # Existing local databases predate the integrity digest columns.
            # Add them in place and backfill from the encrypted bytes; no
            # plaintext is written to the database during migration.
            self._ensure_column(conn, "history", "payload_hash", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "annotations", "payload_hash", "TEXT NOT NULL DEFAULT ''")
            for row in conn.execute("SELECT id, payload FROM history WHERE payload_hash = ''").fetchall():
                conn.execute("UPDATE history SET payload_hash = ? WHERE id = ?", (self._encrypted_hash(row["payload"], "history"), row["id"]))
            for row in conn.execute("SELECT target_key, payload FROM annotations WHERE payload_hash = ''").fetchall():
                conn.execute("UPDATE annotations SET payload_hash = ? WHERE target_key = ?", (self._encrypted_hash(row["payload"], "annotation"), row["target_key"]))

    def _encrypted_hash(self, payload: bytes, purpose: str) -> str:
        return hmac_sha256_hex(payload, self._hash_key, f"{purpose}-ciphertext")

    def hash_payload(self, value: Any, purpose: str = "request") -> str:
        """Return a keyed, non-reversible digest for cache keys and logs."""
        from security import canonical_json

        return hmac_sha256_hex(canonical_json(value), self._hash_key, purpose)

    def _verify_encrypted_hash(self, payload: bytes, stored_hash: str, purpose: str) -> None:
        current = self._encrypted_hash(payload, purpose)
        legacy = hmac_sha256_hex(payload, self._legacy_hash_key, f"{purpose}-ciphertext")
        if stored_hash and not (hmac.compare_digest(stored_hash, current) or hmac.compare_digest(stored_hash, legacy)):
            raise ValueError("本地数据完整性校验失败")

    def _encrypt(self, value: dict[str, Any]) -> bytes:
        nonce = secrets.token_bytes(12)
        ciphertext = AESGCM(self._key).encrypt(nonce, json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8"), None)
        return nonce + ciphertext

    def _decrypt(self, payload: bytes) -> dict[str, Any]:
        plaintext = AESGCM(self._key).decrypt(payload[:12], payload[12:], None)
        return json.loads(plaintext.decode("utf-8"))

    def save_history(self, domain: str, title: str, payload: dict[str, Any], record_id: str | None = None, created_at: str | None = None) -> dict[str, Any]:
        record_id = record_id or secrets.token_hex(12)
        created_at = created_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
        encrypted = self._encrypt(payload)
        with self._connect() as conn:
            conn.execute("INSERT INTO history(id, domain, title, created_at, payload, payload_hash) VALUES (?, ?, ?, ?, ?, ?)", (record_id, domain, title, created_at, encrypted, self._encrypted_hash(encrypted, "history")))
        return {"id": record_id, "domain": domain, "title": title, "created_at": created_at}

    def list_history(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT id, domain, title, created_at FROM history ORDER BY created_at DESC").fetchall()
        return [dict(row) for row in rows]

    def get_history(self, record_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT id, domain, title, created_at, payload, payload_hash FROM history WHERE id = ?", (record_id,)).fetchone()
        if not row:
            return None
        self._verify_encrypted_hash(row["payload"], row["payload_hash"], "history")
        return {"id": row["id"], "domain": row["domain"], "title": row["title"], "created_at": row["created_at"], "payload": self._decrypt(row["payload"])}

    def get_settings(self) -> dict[str, Any]:
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        settings = DEFAULT_SETTINGS.copy()
        settings.update({row["key"]: json.loads(row["value"]) for row in rows})
        return settings

    def set_settings(self, settings: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            for key, value in settings.items():
                conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value, ensure_ascii=False)))
        return self.get_settings()

    def list_annotations(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT target_key, target_type, status, updated_at, payload, payload_hash FROM annotations ORDER BY updated_at ASC").fetchall()
        return [
            {
                "target_key": row["target_key"],
                "target_type": row["target_type"],
                "status": row["status"],
                "updated_at": row["updated_at"],
                "payload": self._decrypt_verified(row["payload"], row["payload_hash"], "annotation"),
            }
            for row in rows
        ]

    def get_annotation(self, target_key: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT target_key, target_type, status, updated_at, payload, payload_hash FROM annotations WHERE target_key = ?", (target_key,)).fetchone()
        if not row:
            return None
        return {
            "target_key": row["target_key"],
            "target_type": row["target_type"],
            "status": row["status"],
            "updated_at": row["updated_at"],
            "payload": self._decrypt_verified(row["payload"], row["payload_hash"], "annotation"),
        }

    def _decrypt_verified(self, payload: bytes, stored_hash: str, purpose: str) -> dict[str, Any]:
        self._verify_encrypted_hash(payload, stored_hash, purpose)
        return self._decrypt(payload)

    def save_annotation(self, target_key: str, target_type: str, status: str, payload: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        stored_payload = {**payload, "target_key": target_key, "target_type": target_type, "status": status, "updated_at": now}
        encrypted = self._encrypt(stored_payload)
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO annotations(target_key, target_type, status, updated_at, payload, payload_hash)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(target_key) DO UPDATE SET target_type=excluded.target_type, status=excluded.status, updated_at=excluded.updated_at, payload=excluded.payload, payload_hash=excluded.payload_hash""",
                (target_key, target_type, status, now, encrypted, self._encrypted_hash(encrypted, "annotation")),
            )
        return {"target_key": target_key, "target_type": target_type, "status": status, "updated_at": now, "payload": stored_payload}
