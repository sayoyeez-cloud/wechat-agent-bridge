"""Answer WeChat messages with any OpenAI-compatible LLM endpoint.

Works with OpenAI, DeepSeek, Gemini's OpenAI-compatible endpoint, Ollama,
etc. Configure via environment — never hard-code keys:

    export LLM_BASE_URL="https://api.openai.com/v1"
    export LLM_API_KEY="..."
    export LLM_MODEL="gpt-4o-mini"
    PYTHONPATH=src python3 examples/llm_bot.py
"""

import json
import os
import urllib.request

from wechat_agent_bridge import IncomingMessage, WeChatAgentBridge

BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
API_KEY = os.environ["LLM_API_KEY"]
MODEL = os.environ.get("LLM_MODEL", "gpt-4o-mini")
SYSTEM_PROMPT = os.environ.get(
    "LLM_SYSTEM_PROMPT", "You are a helpful assistant replying inside WeChat. Be brief."
)

# Tiny per-user memory so follow-ups make sense. Swap for your own store.
history: dict[str, list[dict]] = {}


def ask_llm(user_id: str, text: str) -> str:
    turns = history.setdefault(user_id, [])
    turns.append({"role": "user", "content": text})
    body = json.dumps({
        "model": MODEL,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *turns[-20:]],
    }).encode()
    req = urllib.request.Request(
        f"{BASE_URL}/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {API_KEY}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        payload = json.loads(resp.read().decode())
    answer = payload["choices"][0]["message"]["content"].strip()
    turns.append({"role": "assistant", "content": answer})
    return answer


def handler(msg: IncomingMessage) -> str | None:
    if not msg.text:
        return None
    return ask_llm(msg.from_user_id, msg.text)


bridge = WeChatAgentBridge(
    os.environ.get("WECHAT_BRIDGE_STATE", "~/.wechat-agent-bridge/state.json"),
    allowlist=None,  # TODO: set to {your_user_id} before real use
)
if not bridge.logged_in:
    bridge.login(on_qrcode=lambda qr: print("Scan to log in:", qr))
bridge.run_forever(handler)
