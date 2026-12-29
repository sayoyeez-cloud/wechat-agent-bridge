class BridgeError(Exception):
    """Base error for wechat-agent-bridge."""


class NotLoggedInError(BridgeError):
    """Raised when an operation needs a bot token but none is stored."""


class ApiError(BridgeError):
    """The iLink server answered, but reported a failure."""

    def __init__(self, message, *, ret=None, payload=None):
        super().__init__(message)
        self.ret = ret
        self.payload = payload or {}


class TransportError(BridgeError):
    """The request never got a usable answer (network, timeout, bad JSON).

    Sends that fail this way are ambiguous: the server may or may not have
    received the message, so callers must not blindly retry them.
    """


class LoginError(BridgeError):
    """QR login did not complete (expired, cancelled, or timed out)."""
