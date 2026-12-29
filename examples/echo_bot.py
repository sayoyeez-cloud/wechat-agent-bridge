"""Smallest possible bot: log in once, then echo every text back.

    PYTHONPATH=src python3 examples/echo_bot.py
"""

import os

from wechat_agent_bridge import WeChatAgentBridge

bridge = WeChatAgentBridge(
    os.environ.get("WECHAT_BRIDGE_STATE", "~/.wechat-agent-bridge/state.json"),
    # Put your own WeChat user id here so strangers can't drive your bot.
    # Leave empty while testing, then lock it down.
    allowlist=None,
)

if not bridge.logged_in:
    bridge.login(on_qrcode=lambda qr: print("Scan to log in:", qr))

bridge.run_forever(lambda msg: f"echo: {msg.text}" if msg.text else None)
