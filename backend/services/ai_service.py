"""
AI service for LLM interactions.

Wraps the test.py module for LLM calls.
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional

from ..config import config

# Configure logger
logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)


class AIService:
    """Service for AI/LLM interactions."""

    def __init__(self) -> None:
        self._llm_chat = None
        self._history_class = None
        self._chat_parts_to_input_parts = None
        self._extract_fenced_json = None

    def _ensure_loaded(self) -> None:
        """Lazy load the LLM module to avoid import errors if not configured."""
        if self._llm_chat is not None:
            return
        from test import History, chat_parts_to_input_parts, extract_fenced_json, llm_chat
        self._llm_chat = llm_chat
        self._history_class = History
        self._chat_parts_to_input_parts = chat_parts_to_input_parts
        self._extract_fenced_json = extract_fenced_json

    def create_history(self) -> Any:
        """Create a new History instance."""
        self._ensure_loaded()
        return self._history_class()

    def chat_parts_to_input_parts(self, parts: Any, *, allow_images: bool) -> List[Dict[str, Any]]:
        """Convert chat parts to LLM input parts."""
        self._ensure_loaded()
        return self._chat_parts_to_input_parts(parts, allow_images=allow_images)

    def extract_fenced_json(self, text: str) -> Dict[str, Any]:
        """Extract JSON from fenced code block."""
        self._ensure_loaded()
        return self._extract_fenced_json(text)

    async def chat_once(
        self,
        history: Any,
        instruct: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Send a chat request to the LLM.

        Args:
            history: History object with conversation context
            instruct: Optional system instruction

        Returns:
            Dict with 'text' key containing the response
        """
        self._ensure_loaded()

        # Log input
        logger.debug("=" * 60)
        logger.debug("[LLM INPUT] instruct: %s", instruct[:200] if instruct else None)
        logger.debug("[LLM INPUT] history messages count: %d", len(history.messages) if hasattr(history, 'messages') else 0)
        if hasattr(history, 'messages'):
            for i, msg in enumerate(history.messages):
                role = msg.get('role', 'unknown')
                content = msg.get('content', '')
                content_preview = str(content)[:300] if content else ''
                logger.debug("[LLM INPUT] msg[%d] role=%s content=%s...", i, role, content_preview)

        result = await asyncio.to_thread(
            self._llm_chat.chat_once,
            history=history,
            instruct=instruct
        )

        # Log output
        logger.debug("-" * 60)
        logger.debug("[LLM OUTPUT] result keys: %s", list(result.keys()) if isinstance(result, dict) else type(result))
        logger.debug("[LLM OUTPUT] text: %s", result.get('text', '')[:500] if isinstance(result, dict) else str(result)[:500])
        logger.debug("=" * 60)

        return result

    async def get_ai_response(
        self,
        messages: List[Dict[str, Any]],
        instruct: Optional[str] = None
    ) -> str:
        """
        Get an AI response for a list of messages.

        Args:
            messages: List of message dicts with 'role' and 'content'
            instruct: Optional system instruction

        Returns:
            The AI response text
        """
        self._ensure_loaded()
        h = self._history_class()
        h.extend(messages)
        result = await self.chat_once(history=h, instruct=instruct)
        return (result.get("text") or "").strip() or "(no output)"


# Global service instance
ai_service = AIService()
