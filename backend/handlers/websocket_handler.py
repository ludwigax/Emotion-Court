"""
WebSocket message handler.

Routes incoming WebSocket messages to appropriate handlers.
"""

import asyncio
import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import WebSocket, WebSocketDisconnect

from ..config import config
from ..storage.database import AI_USER_ID, AI_USER_NAME, PUBLIC_CONVERSATION_ID, SqliteStore
from ..models.schemas import normalize_content
from ..ws.manager import ConnectionManager
from ..ws.protocol import (
    build_chat_message,
    build_conversation_created,
    build_conversation_list,
    build_error,
    build_history,
    build_my_info,
    build_user_joined,
    build_user_left,
)
from ..services.court_service import CourtService
from ..services.ai_service import ai_service


def generate_connect_hash(user_id: str) -> str:
    """Generate a short, stable connect hash for a given user id."""
    return hashlib.sha256(f"{user_id}_secret_salt".encode()).hexdigest()[:12]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class WebSocketHandler:
    """Handles WebSocket connections and message routing."""

    def __init__(self, store: SqliteStore, manager: ConnectionManager) -> None:
        self.store = store
        self.manager = manager
        self.court_service = CourtService(store, manager)

    async def handle_connection(
        self,
        websocket: WebSocket,
        user_id: str,
        user_name: str
    ) -> None:
        """Handle a new WebSocket connection."""
        connect_hash = generate_connect_hash(user_id)
        self.store.upsert_user(user_id, user_name, connect_hash)

        if config.enable_ai_test_session:
            self.store.ensure_ai_conversation_for_user(user_id)

        await self.manager.connect(websocket, user_id, user_name)

        # Send user's own info
        await websocket.send_json(build_my_info(user_id, connect_hash))

        # Send conversation list (sidebar)
        convs = self.store.list_conversations_for_user(user_id)
        if not config.enable_ai_test_session:
            convs = [c for c in convs if c.get("kind") != "ai"]
        await websocket.send_json(build_conversation_list(convs))

        # Broadcast join
        await self.manager.broadcast(build_user_joined(user_id, user_name))

        try:
            while True:
                data = await websocket.receive_json()
                await self._route_message(websocket, user_id, user_name, data)
        except WebSocketDisconnect:
            self.manager.disconnect(user_id)
            await self.manager.broadcast(build_user_left(user_id, user_name))

    async def _route_message(
        self,
        websocket: WebSocket,
        user_id: str,
        user_name: str,
        data: Dict[str, Any]
    ) -> None:
        """Route an incoming message to the appropriate handler."""
        msg_type = data.get("type")

        if msg_type == "list_conversations":
            await self._handle_list_conversations(websocket, user_id)
        elif msg_type == "create_conversation":
            await self._handle_create_conversation(websocket, user_id, user_name, data)
        elif msg_type == "load_history":
            await self._handle_load_history(websocket, user_id, data)
        elif msg_type == "court_concede":
            await self._handle_court_concede(user_id, data)
        elif msg_type == "chat_message":
            await self._handle_chat_message(websocket, user_id, user_name, data)

    async def _handle_list_conversations(
        self,
        websocket: WebSocket,
        user_id: str
    ) -> None:
        """Handle list_conversations request."""
        convs = self.store.list_conversations_for_user(user_id)
        if not config.enable_ai_test_session:
            convs = [c for c in convs if c.get("kind") != "ai"]
        await websocket.send_json(build_conversation_list(convs))

    async def _handle_create_conversation(
        self,
        websocket: WebSocket,
        user_id: str,
        user_name: str,
        data: Dict[str, Any]
    ) -> None:
        """Handle create_conversation request."""
        ch = data.get("connect_hash")
        if not isinstance(ch, str) or not ch:
            return

        try:
            created = self.store.create_dm_conversation_by_connect_hash(user_id, ch)
        except ValueError as e:
            await websocket.send_json(build_error(str(e)))
            return

        target_id = created.get("target_user_id")
        if not isinstance(target_id, str) or not target_id:
            return

        creator_name = self.store.get_user_name(user_id) or user_name
        target_name = created.get("target_name") or "DM"

        # Get court session info
        cs = self.store.get_court_session(created["id"]) or self.store.ensure_court_session(created["id"]) or {}

        # Notify creator
        await websocket.send_json(
            build_conversation_created(
                {
                    "id": created["id"],
                    "kind": "dm",
                    "other_user_id": target_id,
                    "title": target_name,
                    "red_name": creator_name,
                    "blue_name": target_name,
                    "my_side": self.store.get_court_side(created["id"], user_id),
                    "round_no": cs.get("round_no"),
                    "awaiting": cs.get("awaiting"),
                    "score_red": cs.get("score_red"),
                    "score_blue": cs.get("score_blue"),
                    "status": cs.get("status") or "open",
                    "ended_reason": cs.get("ended_reason"),
                    "ended_at": cs.get("ended_at"),
                },
                auto_open=True
            )
        )

        # Notify target (if online)
        await self.manager.send_to_user(
            target_id,
            build_conversation_created(
                {
                    "id": created["id"],
                    "kind": "dm",
                    "other_user_id": user_id,
                    "title": creator_name,
                    "red_name": creator_name,
                    "blue_name": target_name,
                    "my_side": self.store.get_court_side(created["id"], target_id),
                    "round_no": cs.get("round_no"),
                    "awaiting": cs.get("awaiting"),
                    "score_red": cs.get("score_red"),
                    "score_blue": cs.get("score_blue"),
                    "status": cs.get("status") or "open",
                    "ended_reason": cs.get("ended_reason"),
                    "ended_at": cs.get("ended_at"),
                },
                auto_open=False
            )
        )

    async def _handle_load_history(
        self,
        websocket: WebSocket,
        user_id: str,
        data: Dict[str, Any]
    ) -> None:
        """Handle load_history request."""
        conversation_id = data.get("conversation_id", PUBLIC_CONVERSATION_ID)
        try:
            limit = int(data.get("limit", config.history_limit_default))
        except Exception:
            limit = config.history_limit_default
        limit = max(1, min(limit, config.history_limit_max))

        if conversation_id != PUBLIC_CONVERSATION_ID:
            participants = self.store.get_participants(conversation_id)
            if user_id not in participants:
                return

        msgs = self.store.get_history(conversation_id, limit)
        await websocket.send_json(build_history(conversation_id, msgs))

        # Also send the court state (turn / round / scores) for dm conversations.
        if conversation_id != PUBLIC_CONVERSATION_ID:
            kind = self.store.get_conversation_kind(conversation_id)
            if kind == "dm":
                st = self.court_service.get_court_state_for_user(conversation_id, user_id)
                if st:
                    await websocket.send_json(st)

    async def _handle_court_concede(
        self,
        user_id: str,
        data: Dict[str, Any]
    ) -> None:
        """Handle court_concede request."""
        conversation_id = data.get("conversation_id")
        if not isinstance(conversation_id, str) or not conversation_id:
            return
        if conversation_id == PUBLIC_CONVERSATION_ID:
            return

        kind = self.store.get_conversation_kind(conversation_id)
        if kind != "dm":
            return

        participants = self.store.get_participants(conversation_id)
        if user_id not in participants:
            return

        await self.court_service.handle_concede(conversation_id, user_id)

    async def _handle_chat_message(
        self,
        websocket: WebSocket,
        user_id: str,
        user_name: str,
        data: Dict[str, Any]
    ) -> None:
        """Handle chat_message request."""
        conversation_id = data.get("conversation_id", PUBLIC_CONVERSATION_ID)
        content = normalize_content(data)
        if not content:
            return

        ts = data.get("timestamp")
        if not isinstance(ts, str) or not ts:
            ts = _utc_now_iso()

        from_name = self.manager.get_user_name(user_id) or user_name
        msg = build_chat_message(user_id, from_name, conversation_id, content, ts)

        if conversation_id != PUBLIC_CONVERSATION_ID:
            participants = self.store.get_participants(conversation_id)
            if user_id not in participants:
                return

            kind = self.store.get_conversation_kind(conversation_id)
            if kind == "dm":
                cs = self.store.get_court_session(conversation_id) or self.store.ensure_court_session(conversation_id)
                if not cs:
                    return
                if (cs.get("status") or "open") != "open":
                    await self.manager.send_to_user(
                        user_id, build_error("本庭审已结案，无法继续发送。")
                    )
                    return
                awaiting = cs.get("awaiting")
                if awaiting == "judge":
                    await self.manager.send_to_user(
                        user_id, build_error("请等待法官判决完成后再举证。")
                    )
                    return
                expected_id = cs["red_user_id"] if awaiting == "red" else cs["blue_user_id"]
                if user_id != expected_id:
                    await self.manager.send_to_user(
                        user_id, build_error("当前回合未轮到你举证。")
                    )
                    return
            elif kind == "ai":
                # AI chat is disabled
                await self.manager.send_to_user(
                    user_id, build_error("AI 测试已结束，无法发送消息。")
                )
                return

        self.store.insert_message(conversation_id, user_id, content, ts)

        if conversation_id == PUBLIC_CONVERSATION_ID:
            await self.manager.broadcast(msg)
        else:
            participants = self.store.get_participants(conversation_id)
            for pid in participants:
                await self.manager.send_to_user(pid, msg)

        # Court (dm) mode: one message per side per round (red first), then judge once.
        if conversation_id != PUBLIC_CONVERSATION_ID:
            kind = self.store.get_conversation_kind(conversation_id)
            if kind == "dm":
                cs = self.store.get_court_session(conversation_id) or self.store.ensure_court_session(conversation_id)
                if cs:
                    awaiting = cs.get("awaiting")
                    if awaiting == "red":
                        self.store.set_court_awaiting(conversation_id, "blue")
                        await self.court_service.broadcast_court_state(conversation_id)
                    elif awaiting == "blue":
                        self.store.set_court_awaiting(conversation_id, "judge")
                        await self.court_service.broadcast_court_state(conversation_id)
                        asyncio.create_task(self.court_service.run_court_judge(conversation_id))

        # Per-user AI session: respond once with the model.
        if config.enable_ai_test_session and conversation_id != PUBLIC_CONVERSATION_ID:
            kind = self.store.get_conversation_kind(conversation_id)
            if kind == "ai":
                await self._handle_ai_response(user_id, conversation_id)

    async def _handle_ai_response(
        self,
        user_id: str,
        conversation_id: str
    ) -> None:
        """Generate and send an AI response for an AI conversation."""
        try:
            # Build history from DB to persist across reconnects.
            db_msgs = self.store.get_history(conversation_id, config.ai_history_limit)
            role_msgs = []
            for m in db_msgs:
                role = "assistant" if m.get("from_id") == AI_USER_ID else "user"
                role_msgs.append({"role": role, "content": m.get("content")})

            ai_text = await ai_service.get_ai_response(
                role_msgs,
                instruct=config.default_ai_instruct
            )

            ai_ts = _utc_now_iso()
            ai_content = [{"type": "text", "data": ai_text}]
            self.store.insert_message(conversation_id, AI_USER_ID, ai_content, ai_ts)

            await self.manager.send_to_user(
                user_id,
                build_chat_message(AI_USER_ID, AI_USER_NAME, conversation_id, ai_content, ai_ts)
            )
        except Exception as e:
            await self.manager.send_to_user(
                user_id, build_error(f"AI error: {e}")
            )
