"""
WebSocket message protocol definitions.
"""

from typing import Any, Dict, List, Optional


class MessageType:
    """WebSocket message type constants."""

    # Client -> Server
    LIST_CONVERSATIONS = "list_conversations"
    CREATE_CONVERSATION = "create_conversation"
    LOAD_HISTORY = "load_history"
    CHAT_MESSAGE = "chat_message"
    COURT_CONCEDE = "court_concede"

    # Server -> Client
    MY_INFO = "my_info"
    CONVERSATION_LIST = "conversation_list"
    CONVERSATION_CREATED = "conversation_created"
    HISTORY = "history"
    COURT_STATE = "court_state"
    USER_JOINED = "user_joined"
    USER_LEFT = "user_left"
    ERROR = "error"


def build_message(msg_type: str, **kwargs: Any) -> Dict[str, Any]:
    """Build a WebSocket message with the given type and fields."""
    return {"type": msg_type, **kwargs}


def build_my_info(user_id: str, connect_hash: str) -> Dict[str, Any]:
    """Build a my_info message."""
    return build_message(MessageType.MY_INFO, user_id=user_id, connect_hash=connect_hash)


def build_conversation_list(conversations: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build a conversation_list message."""
    return build_message(MessageType.CONVERSATION_LIST, conversations=conversations)


def build_conversation_created(
    conversation: Dict[str, Any],
    auto_open: bool = False
) -> Dict[str, Any]:
    """Build a conversation_created message."""
    return build_message(
        MessageType.CONVERSATION_CREATED,
        conversation=conversation,
        auto_open=auto_open
    )


def build_history(conversation_id: str, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build a history message."""
    return build_message(MessageType.HISTORY, conversation_id=conversation_id, messages=messages)


def build_chat_message(
    from_id: str,
    from_name: str,
    conversation_id: str,
    content: List[Dict[str, Any]],
    timestamp: str
) -> Dict[str, Any]:
    """Build a chat_message message."""
    return build_message(
        MessageType.CHAT_MESSAGE,
        from_id=from_id,
        from_name=from_name,
        conversation_id=conversation_id,
        content=content,
        timestamp=timestamp
    )


def build_court_state(
    conversation_id: str,
    my_side: str,
    round_no: int,
    awaiting: str,
    score_red: int,
    score_blue: int,
    status: str = "open",
    ended_reason: Optional[str] = None,
    ended_at: Optional[str] = None
) -> Dict[str, Any]:
    """Build a court_state message."""
    return build_message(
        MessageType.COURT_STATE,
        conversation_id=conversation_id,
        my_side=my_side,
        round_no=round_no,
        awaiting=awaiting,
        score_red=score_red,
        score_blue=score_blue,
        status=status,
        ended_reason=ended_reason,
        ended_at=ended_at
    )


def build_user_joined(user_id: str, user_name: str) -> Dict[str, Any]:
    """Build a user_joined message."""
    return build_message(MessageType.USER_JOINED, user_id=user_id, user_name=user_name)


def build_user_left(user_id: str, user_name: str) -> Dict[str, Any]:
    """Build a user_left message."""
    return build_message(MessageType.USER_LEFT, user_id=user_id, user_name=user_name)


def build_error(message: str) -> Dict[str, Any]:
    """Build an error message."""
    return build_message(MessageType.ERROR, message=message)
