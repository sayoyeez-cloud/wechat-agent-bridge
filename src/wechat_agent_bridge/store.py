from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

MAX_SEEN_IDS = 500


class JsonStore:
    """Tiny JSON state file: session token, poll cursor, contacts, dedupe.

    Writes are atomic (temp file + rename) and the file is created with
    0600 permissions because it holds the bot token. Keep it out of git.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()
        self.data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        try:
            with self.path.open(encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, ensure_ascii=False)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # -- session ---------------------------------------------------------
    @property
    def bot_token(self) -> str | None:
        return self.data.get("bot_token") or None

    def save_session(self, payload: dict[str, Any]) -> None:
        for key in ("bot_token", "ilink_bot_id", "ilink_user_id"):
            if payload.get(key):
                self.data[key] = payload[key]
        self.data["login_at"] = int(time.time())
        self.save()

    # -- poll cursor -----------------------------------------------------
    @property
    def cursor(self) -> str:
        return self.data.get("get_updates_buf") or ""

    def save_cursor(self, cursor: str) -> None:
        if cursor and cursor != self.cursor:
            self.data["get_updates_buf"] = cursor
            self.save()

    # -- contacts (context_token cache for proactive push) ---------------
    def remember_contact(self, user_id: str, context_token: str | None) -> None:
        if not user_id or not context_token:
            return
        contacts = self.data.setdefault("contacts", {})
        contacts[user_id] = {
            "context_token": context_token,
            "updated_at": int(time.time()),
        }
        self.save()

    def context_token_for(self, user_id: str) -> str | None:
        entry = (self.data.get("contacts") or {}).get(user_id) or {}
        return entry.get("context_token")

    def known_contacts(self) -> list[str]:
        return list((self.data.get("contacts") or {}).keys())

    # -- inbound dedupe --------------------------------------------------
    def seen_before(self, message_id: str) -> bool:
        if not message_id:
            return False
        return message_id in (self.data.get("seen_ids") or [])

    def mark_seen(self, message_id: str) -> None:
        if not message_id:
            return
        seen = self.data.setdefault("seen_ids", [])
        if message_id not in seen:
            seen.append(message_id)
            del seen[:-MAX_SEEN_IDS]
            self.save()
