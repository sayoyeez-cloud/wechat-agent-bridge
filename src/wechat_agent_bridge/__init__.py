"""wechat-agent-bridge: connect an AI agent to WeChat via Tencent iLink."""

from .client import Handler, WeChatAgentBridge
from .errors import (
    ApiError,
    BridgeError,
    LoginError,
    NotLoggedInError,
    TransportError,
)
from .models import IncomingMessage
from .store import JsonStore
from .transport import HttpTransport, Transport

__version__ = "0.1.0"
__all__ = [
    "WeChatAgentBridge",
    "IncomingMessage",
    "Handler",
    "JsonStore",
    "HttpTransport",
    "Transport",
    "BridgeError",
    "ApiError",
    "TransportError",
    "LoginError",
    "NotLoggedInError",
    "__version__",
]
