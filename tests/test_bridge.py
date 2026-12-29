"""Core-logic tests against a fake transport. No network, no real WeChat."""

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wechat_agent_bridge import TransportError, WeChatAgentBridge  # noqa: E402


class FakeTransport:
    """Scripted iLink server. Records every request."""

    def __init__(self):
        self.calls = []
        self.updates = []          # queue of getupdates payloads / exceptions
        self.send_failures = []    # queue of sendmessage payloads / exceptions
        self.qr_status = [{"status": "wait"}, {"status": "confirmed",
                                                "bot_token": "test-token",
                                                "ilink_bot_id": "bot-1"}]

    def request(self, method, path, body=None, *, token=None, timeout=40.0):
        self.calls.append((method, path, body, token))
        if path.startswith("ilink/bot/get_bot_qrcode"):
            return {"qrcode": "qr-123", "qrcode_img_content": "https://example/qr"}
        if path.startswith("ilink/bot/get_qrcode_status"):
            return self.qr_status.pop(0)
        if path == "ilink/bot/getupdates":
            item = self.updates.pop(0) if self.updates else {"msgs": []}
            if isinstance(item, Exception):
                raise item
            return item
        if path == "ilink/bot/sendmessage":
            if self.send_failures:
                item = self.send_failures.pop(0)
                if isinstance(item, Exception):
                    raise item
                return item
            return {"ret": 0}
        if path == "ilink/bot/getconfig":
            return {"ret": 0, "typing_ticket": "ticket-1"}
        if path == "ilink/bot/sendtyping":
            return {"ret": 0}
        raise AssertionError(f"unexpected path {path}")

    def sent_texts(self):
        return [
            body["msg"]["item_list"][0]["text_item"]["text"]
            for _, path, body, _ in self.calls
            if path == "ilink/bot/sendmessage"
        ]


def make_bridge(tmp_path, fake, **kwargs):
    kwargs.setdefault("sleep", lambda _: None)
    return WeChatAgentBridge(tmp_path / "state.json", transport=fake, **kwargs)


def msg(mid, user="user-a", text="hello", ctx="ctx-a"):
    return {
        "message_id": mid,
        "from_user_id": user,
        "context_token": ctx,
        "item_list": [{"type": 1, "text_item": {"text": text}}],
    }


def test_login_stores_token(tmp_path):
    fake = FakeTransport()
    bridge = make_bridge(tmp_path, fake)
    seen_qr = []
    bridge.login(on_qrcode=seen_qr.append, poll_interval=0)
    assert bridge.logged_in
    assert seen_qr and seen_qr[0]["qrcode"] == "qr-123"
    # State file holds the token and is owner-only.
    mode = (tmp_path / "state.json").stat().st_mode & 0o777
    assert mode == 0o600


def test_poll_dispatch_reply_dedupe_allowlist(tmp_path):
    fake = FakeTransport()
    bridge = make_bridge(tmp_path, fake, allowlist={"user-a"})
    bridge.store.save_session({"bot_token": "t"})
    fake.updates = [{
        "get_updates_buf": "cursor-1",
        "msgs": [msg("m1"), msg("m1"), msg("m2", user="stranger", ctx="ctx-x")],
    }]
    stop = threading.Event()

    def handler(m):
        stop.set()
        return f"echo: {m.text}"

    # One loop round is enough: handler sets stop, but run_forever checks
    # stop before the next poll; feed an empty round after the first.
    fake.updates.append({"msgs": []})
    bridge.run_forever(handler, stop_event=stop)
    assert fake.sent_texts() == ["echo: hello"]      # deduped, stranger dropped
    assert bridge.store.cursor == "cursor-1"
    assert bridge.store.context_token_for("user-a") == "ctx-a"


def test_push_uses_cached_context_and_falls_back_once(tmp_path):
    fake = FakeTransport()
    bridge = make_bridge(tmp_path, fake)
    bridge.store.save_session({"bot_token": "t"})
    bridge.store.remember_contact("user-a", "ctx-old")
    fake.send_failures = [{"ret": -1, "errmsg": "context_token expired"}]
    bridge.push("user-a", "build done")
    sends = [b for _, p, b, _ in fake.calls if p == "ilink/bot/sendmessage"]
    assert sends[0]["msg"]["context_token"] == "ctx-old"
    assert "context_token" not in sends[1]["msg"]    # fell back without it


def test_push_never_retries_network_failure(tmp_path):
    fake = FakeTransport()
    bridge = make_bridge(tmp_path, fake)
    bridge.store.save_session({"bot_token": "t"})
    bridge.store.remember_contact("user-a", "ctx-a")
    fake.send_failures = [TransportError("connection reset")]
    try:
        bridge.push("user-a", "hi")
        raise AssertionError("should have raised")
    except TransportError:
        pass
    assert len(fake.sent_texts()) == 1               # no blind retry = no doubles


def test_reconnect_backoff_then_recover(tmp_path):
    fake = FakeTransport()
    delays = []
    bridge = make_bridge(tmp_path, fake, sleep=delays.append)
    bridge.store.save_session({"bot_token": "t"})
    fake.updates = [
        TransportError("down"),
        TransportError("still down"),
        {"msgs": [msg("m9", text="back")]},
        {"msgs": []},
    ]
    stop = threading.Event()
    bridge.run_forever(lambda m: stop.set() or "ok", stop_event=stop)
    assert len(delays) == 2
    assert delays[1] > delays[0]                     # exponential backoff
    assert fake.sent_texts() == ["ok"]


def test_async_handler(tmp_path):
    fake = FakeTransport()
    bridge = make_bridge(tmp_path, fake)
    bridge.store.save_session({"bot_token": "t"})
    fake.updates = [{"msgs": [msg("m1", text="ping")]}, {"msgs": []}]
    stop = threading.Event()

    async def handler(m):
        stop.set()
        return "pong"

    bridge.run_forever(handler, stop_event=stop)
    assert fake.sent_texts() == ["pong"]
