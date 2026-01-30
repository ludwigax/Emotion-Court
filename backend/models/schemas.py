"""
Data structure definitions for the court chat application.
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional, TypedDict


class ContentPart(TypedDict, total=False):
    """A single content part in a message."""
    type: Literal["text", "image"]
    data: str


class ChatMessage(TypedDict, total=False):
    """A chat message structure."""
    type: str
    from_id: str
    from_name: str
    conversation_id: str
    content: List[ContentPart]
    timestamp: str


class CourtState(TypedDict, total=False):
    """Court session state."""
    conversation_id: str
    my_side: Literal["red", "blue"]
    round_no: int
    awaiting: Literal["red", "blue", "judge"]
    score_red: int
    score_blue: int
    status: Literal["open", "closed"]
    ended_reason: Optional[str]
    ended_at: Optional[str]


class ConversationInfo(TypedDict, total=False):
    """Conversation metadata."""
    id: str
    kind: Literal["public", "dm", "ai"]
    title: str
    other_user_id: Optional[str]
    my_side: Optional[Literal["red", "blue"]]
    round_no: Optional[int]
    awaiting: Optional[Literal["red", "blue", "judge"]]
    score_red: Optional[int]
    score_blue: Optional[int]
    status: Optional[Literal["open", "closed"]]
    ended_reason: Optional[str]
    ended_at: Optional[str]
    last_ts: Optional[str]


def normalize_content(data: dict) -> List[ContentPart]:
    """
    Accept either legacy {text: "..."} or new {content: [...]} and return a safe content list.
    """
    content = data.get("content")
    if isinstance(content, list):
        out: List[ContentPart] = []
        for part in content:
            if not isinstance(part, dict):
                continue
            t = part.get("type")
            d = part.get("data")
            if t == "text" and isinstance(d, str):
                out.append({"type": "text", "data": d})
            elif t == "image" and isinstance(d, str) and d.startswith("/uploads/"):
                out.append({"type": "image", "data": d})
        return out

    text = data.get("text")
    if isinstance(text, str) and text.strip():
        return [{"type": "text", "data": text}]
    return []


def extract_text_from_parts(parts: List[ContentPart]) -> str:
    """Extract all text content from message parts."""
    out: List[str] = []
    for p in parts or []:
        if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("data"), str):
            out.append(p["data"])
    return "\n".join(out).strip()
