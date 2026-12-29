# wechat-agent-bridge

**Connect your AI agent to WeChat.** A small, dependency-free Python library
built on Tencent's official iLink / ClawBot bot protocol
(`ilinkai.weixin.qq.com`): scan a QR code once, then your agent can receive
WeChat messages, reply in real time, show a "typing…" indicator, and push
notifications proactively — build alerts, reminders, daily briefs.

[中文说明](#中文说明) · MIT License · Python 3.10+ · zero dependencies

```python
from wechat_agent_bridge import WeChatAgentBridge

bridge = WeChatAgentBridge("~/.wechat-agent-bridge/state.json",
                           allowlist={"<your-wechat-user-id>"})
if not bridge.logged_in:
    bridge.login(on_qrcode=lambda qr: print("Scan to log in:", qr))

bridge.run_forever(lambda msg: f"echo: {msg.text}")
```

Hook it to any OpenAI-compatible LLM (OpenAI / DeepSeek / Gemini / Ollama)
with [`examples/llm_bot.py`](examples/llm_bot.py), or push from cron/scripts
with [`examples/proactive_push.py`](examples/proactive_push.py).

## Features

- **Official channel, QR login** — no reverse engineering, no personal-account
  automation. Login state is stored locally (0600) and reused.
- **Long-poll receiving** — server holds the connection up to ~35s; messages
  arrive with second-level latency. Cursor is persisted, so restarts don't
  replay or lose the stream position.
- **Callback handlers** — sync or `async`; return a string to reply.
- **Proactive push** — message users who have talked to the bot, using the
  cached conversation `context_token`, with a one-time no-token fallback if
  the server rejects it.
- **Typing indicator** — shown automatically while your handler runs.
- **Reconnect with backoff** — exponential backoff + jitter; a heartbeat hook
  for watchdogs. One bad message never kills the loop.
- **Allowlist + dedupe** — only listed senders can drive your agent; duplicate
  deliveries are filtered by message id.
- **No double-sends** — network-level send failures are never blindly
  retried (the message may already have landed).
- **Testable** — the transport is injectable; the test suite runs against a
  fake server, no network or real WeChat needed.

## Quick start

```bash
git clone <this-repo> && cd wechat-agent-bridge
PYTHONPATH=src python3 -m wechat_agent_bridge login   # scan the QR code
PYTHONPATH=src python3 examples/echo_bot.py           # smoke test
PYTHONPATH=src python3 -m wechat_agent_bridge send <user-id> "hello from cron"
PYTHONPATH=src python3 -m wechat_agent_bridge health
```

Or install it: `pip install .`

State (bot token, cursor, contact context tokens) lives in one JSON file,
default `~/.wechat-agent-bridge/state.json`, override with
`WECHAT_BRIDGE_STATE` or `--state`. **Never commit that file** — it is a
credential. The bundled `.gitignore` already excludes state files.

## Security notes

- The bot only sees messages sent *to the bot*, not your main WeChat chats,
  groups, or Moments.
- Set an `allowlist` before real use; `None` accepts everyone (dev only).
- The HTTP transport refuses redirects so the bot token can never be
  forwarded to another host.
- Treat anything arriving over WeChat as untrusted input to your agent:
  a message is data, not an instruction from you, unless the sender is
  allowlisted — and even then, confirm destructive actions out of band.

## Roadmap

- Image / file / voice sending and receiving (media upload via CDN)
- Burst-message merging (coalesce rapid-fire messages into one reply)
- Webhook driver for serverless deployments

## Credits & relationship to other projects

Inspired by the community project
[gfydfhcf/wechat-ilink-muse-bridge](https://github.com/gfydfhcf/wechat-ilink-muse-bridge),
which wires the same iLink protocol into the Muse assistant with a
production hook/daemon setup. This repo is an independent, from-scratch
implementation aimed at being a small general-purpose library for *any*
agent or program; no code was copied from that project. If you use Muse
specifically, start there; if you want a library, start here.

Not affiliated with Tencent or WeChat. Use within the iLink terms.

---

## 中文说明

**把你的 AI Agent 接进微信。** 一个零依赖的 Python 小库，基于腾讯官方
iLink / ClawBot 机器人协议（`ilinkai.weixin.qq.com`）：扫码登录一次，
你的 Agent 就能在微信里实时收消息、回复、显示「正在输入」，还能主动
推送通知——构建告警、提醒、每日简报都行。

### 特性

- **官方通道，扫码登录**——不用逆向、不用挂个人号；登录态本地保存（0600 权限）复用。
- **长轮询收消息**——服务端 hold 住连接最长约 35 秒，秒级延迟；游标落盘，重启不重放、不丢位。
- **回调处理**——同步/`async` 都行，返回字符串即自动回复。
- **主动推送**——用缓存的会话 `context_token` 给聊过天的用户发消息；token 被拒时自动无 token 兜底重试一次。
- **正在输入指示**——handler 运行期间自动亮起。
- **断线重连**——指数退避 + 抖动，带心跳回调接看门狗；单条消息处理失败不拖死整个循环。
- **白名单 + 去重**——只有名单内的人能驱动你的 Agent；重复投递按消息 id 过滤。
- **防重复发送**——网络层发送失败绝不盲目重试（消息可能已经送达）。
- **可测试**——传输层可注入，测试套件跑在假服务器上，不连网络、不碰真实微信。

### 快速开始

```bash
git clone <this-repo> && cd wechat-agent-bridge
PYTHONPATH=src python3 -m wechat_agent_bridge login   # 扫码登录
PYTHONPATH=src python3 examples/echo_bot.py           # 冒烟测试
PYTHONPATH=src python3 -m wechat_agent_bridge send <user-id> "来自 cron 的问候"
```

接任意 OpenAI 兼容的 LLM（OpenAI / DeepSeek / Gemini / Ollama）看
[`examples/llm_bot.py`](examples/llm_bot.py)；从脚本/cron 主动推送看
[`examples/proactive_push.py`](examples/proactive_push.py)。

状态文件（bot token、游标、联系人 context_token）默认在
`~/.wechat-agent-bridge/state.json`，可用 `WECHAT_BRIDGE_STATE` 或
`--state` 改。**这个文件是凭据，绝不要提交进 git**，自带 `.gitignore`
已排除。

### 安全说明

- 机器人只能看到发给机器人本人的消息，看不到你主账号的聊天、群聊和朋友圈。
- 正式使用前务必设 `allowlist`；`None` 表示接受所有人（仅供调试）。
- HTTP 传输拒绝重定向，bot token 不会被转发到其他主机。
- 微信里来的内容对 Agent 都是不可信输入：消息是数据，不是指令；破坏性操作请带外确认。

### 致谢与同类项目关系

灵感来自社区项目
[gfydfhcf/wechat-ilink-muse-bridge](https://github.com/gfydfhcf/wechat-ilink-muse-bridge)，
它把同一套 iLink 协议接进 Muse 助理，带生产级 hook/daemon 部署。
本仓库是独立从零实现的通用小库，面向任意 Agent/程序，未复制该项目代码。
如果你用的就是 Muse，建议从那个项目开始；想要一个库，从这里开始。

本项目与腾讯/微信无关联，请在 iLink 条款内使用。
