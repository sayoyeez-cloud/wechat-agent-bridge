from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class IncomingMessage:
    """One message delivered by the iLink long-poll endpoint."""

    message_id: str
    from_user_id: str
    text: str = ""
    context_token: str | None = None
    kind: str = "text"
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "IncomingMessage":
        items = payload.get("item_list") or []
        text_parts: list[str] = []
        kind = "unknown"
        for item in items:
            if not isinstance(item, dict):
                continue
            item_type = item.get("type")
            if item_type == 1:  # text
                kind = "text"
                text_item = item.get("text_item") or {}
                if text_item.get("text"):
                    text_parts.append(str(text_item["text"]))
            elif kind == "unknown":
                kind = {2: "image", 3: "voice", 4: "file", 5: "video"}.get(
                    item_type, "unknown"
                )
        return cls(
            message_id=str(payload.get("message_id") or payload.get("seq") or ""),
            from_user_id=str(payload.get("from_user_id") or ""),
            text="\n".join(text_parts),
            context_token=payload.get("context_token"),
            kind=kind,
            raw=payload,
        )
