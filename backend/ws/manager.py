"""
WebSocket connection manager.
"""

from typing import Dict
from fastapi import WebSocket


class ConnectionManager:
    """Manages WebSocket connections and message broadcasting."""

    def __init__(self) -> None:
        self.active_connections: Dict[str, WebSocket] = {}
        self.user_names: Dict[str, str] = {}

    async def connect(self, websocket: WebSocket, user_id: str, user_name: str) -> None:
        """Accept a new WebSocket connection."""
        await websocket.accept()
        self.active_connections[user_id] = websocket
        self.user_names[user_id] = user_name

    def disconnect(self, user_id: str) -> None:
        """Remove a disconnected user."""
        self.active_connections.pop(user_id, None)
        self.user_names.pop(user_id, None)

    def get_user_name(self, user_id: str) -> str:
        """Get the display name for a user."""
        return self.user_names.get(user_id, "")

    def is_connected(self, user_id: str) -> bool:
        """Check if a user is currently connected."""
        return user_id in self.active_connections

    async def broadcast(self, message: dict) -> None:
        """Send a message to all connected users."""
        for connection in list(self.active_connections.values()):
            try:
                await connection.send_json(message)
            except Exception:
                # Best-effort broadcast; stale sockets get cleaned up on disconnect.
                pass

    async def send_to_user(self, user_id: str, message: dict) -> None:
        """Send a message to a specific user."""
        if user_id in self.active_connections:
            try:
                await self.active_connections[user_id].send_json(message)
            except Exception:
                pass

    async def send_to_users(self, user_ids: list, message: dict) -> None:
        """Send a message to multiple specific users."""
        for user_id in user_ids:
            await self.send_to_user(user_id, message)
