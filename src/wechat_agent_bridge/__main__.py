from __future__ import annotations

import argparse
import json
import logging
import os
import sys

from .client import WeChatAgentBridge

DEFAULT_STATE = os.environ.get(
    "WECHAT_BRIDGE_STATE", "~/.wechat-agent-bridge/state.json"
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wechat-agent-bridge")
    parser.add_argument("--state", default=DEFAULT_STATE, help="state file path")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("login", help="QR-code login")
    sub.add_parser("health", help="print local state summary")

    echo = sub.add_parser("echo", help="run an echo bot (smoke test)")
    echo.add_argument("--allow", action="append", default=[],
                      help="allowlisted user id (repeatable)")

    send = sub.add_parser("send", help="proactively push a text message")
    send.add_argument("to_user_id")
    send.add_argument("text")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    bridge = WeChatAgentBridge(args.state)

    if args.command == "login":
        def show_qr(payload):
            # The payload carries the QR content/URL; print it so the user
            # can render or open it. Never print tokens.
            safe = {k: v for k, v in payload.items() if "token" not in k.lower()}
            print("Scan this QR code with WeChat:")
            print(json.dumps(safe, ensure_ascii=False, indent=2))
        bridge.login(on_qrcode=show_qr)
        print("LOGIN_OK")
        return 0
    if args.command == "health":
        print(json.dumps(bridge.health(), ensure_ascii=False, indent=2))
        return 0 if bridge.logged_in else 1
    if args.command == "echo":
        if args.allow:
            bridge.allowlist = set(args.allow)
        print("Echo bot running. Ctrl-C to stop.")
        bridge.run_forever(lambda m: f"echo: {m.text}" if m.text else None)
        return 0
    if args.command == "send":
        bridge.push(args.to_user_id, args.text)
        print("SENT")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
