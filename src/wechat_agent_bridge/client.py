from __future__ import annotations

import asyncio
import inspect
import logging
import random
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Union
from urllib.parse import quote

from .errors import ApiError, LoginError, NotLoggedInError, TransportError
from .models import IncomingMessage
from .store import JsonStore
from .transport import HttpTransport, Transport

log = logging.getLogger("wechat_agent_bridge")

CHANNEL_VERSION = "1.0.0"
# A handler receives the message; returning a string replies with it.
# Sync and async handlers are both accepted.
Handler = Callable[[IncomingMessage], Union[str, None, Awaitable[Union[str, None]]]]


class WeChatAgentBridge:
    """Connect an AI agent (or any program) to WeChat via Tencent iLink.

    Minimal flow::

        bridge = WeChatAgentBridge("~/.wechat-agent-bridge/state.json",
                                   allowlist={"<your-wechat-user-id>"})
        bridge.login()                      # scan the QR code once
        bridge.run_forever(lambda m: f"echo: {m.text}")

    Proactive push (from another process sharing the state file)::

        bridge.push("<user-id>", "your build finished ✅")
    """

    def __init__(
        self,
        state_path: str | Path = "~/.wechat-agent-bridge/state.json",
        *,
        allowlist: set[str] | None = None,
        transport: Transport | None = None,
        poll_timeout: float = 35.0,
        max_backoff: float = 60.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.store = JsonStore(state_path)
        # None = accept everyone (dev only). An empty set accepts nobody.
        self.allowlist = allowlist
        self.transport = transport or HttpTransport()
        self.poll_timeout = poll_timeout
        self.max_backoff = max_backoff
        self._sleep = sleep
        self._typing_tickets: dict[str, tuple[str, float]] = {}

    # -- plumbing --------------------------------------------------------
    def _token(self) -> str:
        token = self.store.bot_token
        if not token:
            raise NotLoggedInError("no bot token stored; run login() first")
        return token

    def _call(self, method, path, body=None, *, auth=True, timeout=40.0):
        payload = self.transport.request(
            method, path, body,
            token=self._token() if auth else None, timeout=timeout,
        )
        ret = payload.get("ret")
        if ret not in (0, None):
            raise ApiError(
                f"{path} failed: ret={ret} {payload.get('errmsg', '')}".strip(),
                ret=ret, payload=payload,
            )
        return payload

    @staticmethod
    def _base_info() -> dict[str, Any]:
        return {"base_info": {"channel_version": CHANNEL_VERSION}}

    # -- login -----------------------------------------------------------
    def fetch_qrcode(self) -> dict[str, Any]:
        """Ask the server for a login QR code payload."""
        return self._call("GET", "ilink/bot/get_bot_qrcode?bot_type=3", auth=False)

    def login(
        self,
        *,
        on_qrcode: Callable[[dict[str, Any]], None] | None = None,
        timeout: float = 300.0,
        poll_interval: float = 2.0,
    ) -> dict[str, Any]:
        """QR login: show the code, wait for the scan, store the token.

        ``on_qrcode`` receives the raw QR payload (contains the code id and
        usually an image URL / content string) so you can render it your way.
        Expired codes are refreshed automatically, up to 3 times.
        """
        deadline = time.monotonic() + timeout
        refreshes = 0
        qr = self.fetch_qrcode()
        if on_qrcode:
            on_qrcode(qr)
        qrcode = str(qr.get("qrcode") or "")
        if not qrcode:
            raise LoginError(f"unexpected QR payload keys: {sorted(qr)}")

        while time.monotonic() < deadline:
            path = f"ilink/bot/get_qrcode_status?qrcode={quote(qrcode, safe='')}"
            try:
                status_payload = self._call("GET", path, auth=False, timeout=35.0)
            except TransportError:
                self._sleep(poll_interval)
                continue
            status = status_payload.get("status")
            if status == "confirmed" and status_payload.get("bot_token"):
                self.store.save_session(status_payload)
                log.info("login confirmed")
                return status_payload
            if status == "expired":
                refreshes += 1
                if refreshes > 3:
                    raise LoginError("QR code expired repeatedly")
                qr = self.fetch_qrcode()
                if on_qrcode:
                    on_qrcode(qr)
                qrcode = str(qr.get("qrcode") or "")
                continue
            if status in ("canceled", "cancelled"):
                raise LoginError("login cancelled on the phone")
            self._sleep(poll_interval)
        raise LoginError("login timed out")

    @property
    def logged_in(self) -> bool:
        return bool(self.store.bot_token)

    # -- sending ---------------------------------------------------------
    def send_text(
        self, to_user_id: str, text: str, *, context_token: str | None = None
    ) -> dict[str, Any]:
        """Send one text message. ``context_token`` ties it to a conversation."""
        msg: dict[str, Any] = {
            "from_user_id": "",
            "to_user_id": to_user_id,
            "client_id": f"wab-{secrets.token_hex(8)}",
            "message_type": 2,
            "message_state": 2,
            "item_list": [{"type": 1, "text_item": {"text": text}}],
        }
        if context_token:
            msg["context_token"] = context_token
        return self._call(
            "POST", "ilink/bot/sendmessage",
            {"msg": msg, **self._base_info()}, timeout=40.0,
        )

    def reply(self, message: IncomingMessage, text: str) -> dict[str, Any]:
        return self.send_text(
            message.from_user_id, text, context_token=message.context_token
        )

    def push(self, to_user_id: str, text: str) -> dict[str, Any]:
        """Proactively message a user who has talked to the bot before.

        Uses the cached ``context_token`` from their last inbound message.
        If the server explicitly rejects that token, retries once without
        it. Network-level failures are *not* retried: the message may
        already have landed, and a blind retry would double-send.
        """
        cached = self.store.context_token_for(to_user_id)
        try:
            return self.send_text(to_user_id, text, context_token=cached)
        except ApiError:
            if not cached:
                raise
            log.warning("cached context_token rejected; retrying without it")
            return self.send_text(to_user_id, text, context_token=None)

    def set_typing(self, to_user_id: str, *, on: bool = True) -> None:
        """Show/clear the "typing…" indicator. Best effort, never raises."""
        try:
            ticket = self._typing_ticket(to_user_id)
            if not ticket:
                return
            self._call(
                "POST", "ilink/bot/sendtyping",
                {
                    "ilink_user_id": to_user_id,
                    "typing_ticket": ticket,
                    "status": 1 if on else 2,
                    **self._base_info(),
                },
                timeout=10.0,
            )
        except Exception as exc:  # typing is cosmetic
            log.debug("set_typing failed: %s", exc)

    def _typing_ticket(self, user_id: str) -> str | None:
        cached = self._typing_tickets.get(user_id)
        if cached and cached[1] > time.monotonic():
            return cached[0]
        payload = self._call(
            "POST", "ilink/bot/getconfig",
            {
                "ilink_user_id": user_id,
                "context_token": self.store.context_token_for(user_id),
                **self._base_info(),
            },
            timeout=10.0,
        )
        ticket = payload.get("typing_ticket")
        if ticket:
            self._typing_tickets[user_id] = (ticket, time.monotonic() + 540)
        return ticket

    # -- receiving -------------------------------------------------------
    def poll_once(self) -> list[IncomingMessage]:
        """One long-poll round. Returns fresh, allowlisted messages."""
        payload = self._call(
            "POST", "ilink/bot/getupdates",
            {"get_updates_buf": self.store.cursor, **self._base_info()},
            timeout=self.poll_timeout + 5,
        )
        self.store.save_cursor(payload.get("get_updates_buf") or "")
        fresh: list[IncomingMessage] = []
        for raw in payload.get("msgs") or []:
            if not isinstance(raw, dict):
                continue
            message = IncomingMessage.from_payload(raw)
            if not message.from_user_id:
                continue
            self.store.remember_contact(message.from_user_id, message.context_token)
            if self.allowlist is not None and message.from_user_id not in self.allowlist:
                log.info("dropping message from non-allowlisted sender")
                continue
            if self.store.seen_before(message.message_id):
                continue
            self.store.mark_seen(message.message_id)
            fresh.append(message)
        return fresh

    def _dispatch(self, handler: Handler, message: IncomingMessage) -> None:
        self.set_typing(message.from_user_id, on=True)
        try:
            result = handler(message)
            if inspect.isawaitable(result):
                result = asyncio.run(result)
        finally:
            self.set_typing(message.from_user_id, on=False)
        if isinstance(result, str) and result:
            self.reply(message, result)

    def run_forever(
        self,
        handler: Handler,
        *,
        stop_event: threading.Event | None = None,
        on_heartbeat: Callable[[], None] | None = None,
    ) -> None:
        """Long-poll loop with exponential-backoff reconnect.

        Handler exceptions are logged and the loop continues; one bad
        message must not kill the bridge. ``on_heartbeat`` fires after
        every successful poll — wire it to your watchdog / health file.
        """
        failures = 0
        while stop_event is None or not stop_event.is_set():
            try:
                messages = self.poll_once()
                failures = 0
                if on_heartbeat:
                    on_heartbeat()
            except (TransportError, ApiError) as exc:
                failures += 1
                delay = min(self.max_backoff, 2 ** min(failures, 6))
                delay += random.uniform(0, delay * 0.25)  # jitter
                log.warning("poll failed (%s); reconnecting in %.1fs", exc, delay)
                self._sleep(delay)
                continue
            for message in messages:
                try:
                    self._dispatch(handler, message)
                except Exception:
                    log.exception("handler failed for message %s", message.message_id)

    # -- diagnostics -----------------------------------------------------
    def health(self) -> dict[str, Any]:
        return {
            "logged_in": self.logged_in,
            "login_at": self.store.data.get("login_at"),
            "known_contacts": len(self.store.known_contacts()),
            "has_cursor": bool(self.store.cursor),
        }
