"""Push a notification from any script/cron job (no polling loop needed).

The recipient must have messaged the bot at least once, so a
context_token is cached in the shared state file.

    PYTHONPATH=src python3 examples/proactive_push.py <user-id> "build done ✅"
"""

import os
import sys

from wechat_agent_bridge import WeChatAgentBridge

bridge = WeChatAgentBridge(
    os.environ.get("WECHAT_BRIDGE_STATE", "~/.wechat-agent-bridge/state.json")
)
bridge.push(sys.argv[1], " ".join(sys.argv[2:]))
print("SENT")
