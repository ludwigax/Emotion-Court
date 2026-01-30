"""
Court service for handling court/debate logic.
"""

import asyncio
import logging
from typing import Any, Dict, Optional, TYPE_CHECKING

from ..config import config, read_prompt

logger = logging.getLogger(__name__)
from ..storage.database import AI_USER_ID, AI_USER_NAME, SqliteStore
from ..models.schemas import extract_text_from_parts
from .ai_service import ai_service
from .video_service import is_video_ready, get_video_url

if TYPE_CHECKING:
    from ..ws.manager import ConnectionManager


# Concurrency control
_court_judge_sem: Optional[asyncio.Semaphore] = None
_court_judge_locks: Dict[str, asyncio.Lock] = {}


def _get_court_judge_sem() -> asyncio.Semaphore:
    """Get or create the court judge semaphore."""
    global _court_judge_sem
    if _court_judge_sem is None:
        _court_judge_sem = asyncio.Semaphore(config.court_judge_max_concurrency)
    return _court_judge_sem


def _get_court_lock(conversation_id: str) -> asyncio.Lock:
    """Get or create a lock for a specific court session."""
    lock = _court_judge_locks.get(conversation_id)
    if lock is None:
        lock = asyncio.Lock()
        _court_judge_locks[conversation_id] = lock
    return lock


def _utc_now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


class CourtService:
    """Service for court/debate business logic."""

    def __init__(self, store: SqliteStore, manager: "ConnectionManager") -> None:
        self.store = store
        self.manager = manager

    def get_court_state_for_user(self, conversation_id: str, user_id: str) -> Optional[dict]:
        """Get the court state from the perspective of a specific user."""
        cs = self.store.get_court_session(conversation_id) or self.store.ensure_court_session(conversation_id)
        if not cs:
            return None
        if user_id == cs["red_user_id"]:
            my_side = "red"
        elif user_id == cs["blue_user_id"]:
            my_side = "blue"
        else:
            return None
        return {
            "type": "court_state",
            "conversation_id": conversation_id,
            "my_side": my_side,
            "round_no": cs["round_no"],
            "awaiting": cs["awaiting"],
            "score_red": cs["score_red"],
            "score_blue": cs["score_blue"],
            "status": cs.get("status") or "open",
            "ended_reason": cs.get("ended_reason"),
            "ended_at": cs.get("ended_at"),
        }

    async def broadcast_court_state(self, conversation_id: str) -> None:
        """Broadcast court state to both participants."""
        cs = self.store.get_court_session(conversation_id) or self.store.ensure_court_session(conversation_id)
        if not cs:
            return
        for uid in (cs["red_user_id"], cs["blue_user_id"]):
            msg = self.get_court_state_for_user(conversation_id, uid)
            if msg:
                await self.manager.send_to_user(uid, msg)

    async def run_court_judge(self, conversation_id: str) -> None:
        """
        Called when both sides submitted the current round (awaiting == 'judge').
        Inserts a judge message (AI_USER_ID) and advances the court state.
        """
        lock = _get_court_lock(conversation_id)
        async with lock:
            cs = self.store.get_court_session(conversation_id) or self.store.ensure_court_session(conversation_id)
            if not cs or cs.get("awaiting") != "judge":
                return
            if (cs.get("status") or "open") != "open":
                return

            red_id = cs["red_user_id"]
            blue_id = cs["blue_user_id"]
            round_no = int(cs["round_no"])

            red_name = self.store.get_user_name(red_id) or "红方"
            blue_name = self.store.get_user_name(blue_id) or "蓝方"

            if not config.court_judge_enabled:
                verdict_obj = {
                    "verdict": {"score_red": int(cs["score_red"]), "score_blue": int(cs["score_blue"]), "winner": "draw"},
                    "profile": "（仲裁已关闭）",
                    "analysis": "（仲裁已关闭）",
                }
                verdict_text = (
                    f"【第 {round_no} 回合判决】\n"
                    f"概要：{verdict_obj.get('profile','')}\n"
                    f"胜率：红方 {verdict_obj['verdict']['score_red']}% vs 蓝方 {verdict_obj['verdict']['score_blue']}%\n"
                    f"判决综述：{verdict_obj['analysis']}"
                )
            else:
                async with _get_court_judge_sem():
                    try:
                        # Fetch enough messages to cover the last few rounds.
                        raw_msgs = self.store.get_history(conversation_id, 200)
                        # Keep only red/blue + judge messages for grouping.
                        raw_msgs = [
                            m
                            for m in raw_msgs
                            if m.get("from_id") in (red_id, blue_id, AI_USER_ID)
                        ]

                        # Group: (red -> blue) pairs are rounds; AI_USER_ID attaches to the previous round.
                        rounds = []
                        pending_red = None
                        pending_blue = None
                        for m in raw_msgs:
                            fid = m.get("from_id")
                            if fid == AI_USER_ID:
                                if rounds and rounds[-1].get("judge") is None:
                                    rounds[-1]["judge"] = m
                                continue
                            if fid == red_id:
                                pending_red = m
                                continue
                            if fid == blue_id:
                                pending_blue = m
                            if pending_red and pending_blue:
                                rounds.append({"red": pending_red, "blue": pending_blue, "judge": None})
                                pending_red = None
                                pending_blue = None

                        if not rounds:
                            # Shouldn't happen; unblock.
                            verdict_obj = {
                                "verdict": {"score_red": 50, "score_blue": 50, "winner": "draw"},
                                "analysis": "（未找到本回合信息）",
                            }
                        else:
                            current = rounds[-1]
                            judged_history = [r for r in rounds[:-1] if r.get("judge")]
                            judged_history = judged_history[-config.court_judge_history_rounds:]

                            def build_round_user_content(r: dict, rno: int) -> list:
                                parts: list = []
                                parts.append(
                                    {"type": "input_text", "text": f"【Round {rno}】红方 {red_name} 举证："}
                                )
                                parts.extend(
                                    ai_service.chat_parts_to_input_parts(
                                        r["red"].get("content"),
                                        allow_images=config.court_judge_use_images
                                    )
                                )
                                parts.append(
                                    {"type": "input_text", "text": f"蓝方 {blue_name} 举证："}
                                )
                                parts.extend(
                                    ai_service.chat_parts_to_input_parts(
                                        r["blue"].get("content"),
                                        allow_images=config.court_judge_use_images
                                    )
                                )
                                return parts

                            h = ai_service.create_history()
                            # Historical rounds: user (双方举证) + assistant (上回合判决文本)
                            for idx, r in enumerate(judged_history, start=max(1, round_no - len(judged_history))):
                                h.extend(
                                    [
                                        {"role": "user", "content": build_round_user_content(r, idx)},
                                        {
                                            "role": "assistant",
                                            "content": [
                                                {
                                                    "type": "output_text",
                                                    "text": extract_text_from_parts(r["judge"].get("content") or []),
                                                }
                                            ],
                                        },
                                    ]
                                )

                            # Current round (no assistant yet)
                            h.extend([{"role": "user", "content": build_round_user_content(current, round_no)}])

                        dev = read_prompt("court_developer_prompt.txt").strip()
                        ins = read_prompt("court_instruct.txt").strip()
                        instruct = "\n\n".join([x for x in (dev, ins) if x])

                        logger.info("[COURT JUDGE] Round %d - Calling LLM for verdict", round_no)
                        result = await ai_service.chat_once(history=h, instruct=instruct)
                        out_text = (result.get("text") or "").strip()
                        logger.info("[COURT JUDGE] Raw LLM output:\n%s", out_text)
                        try:
                            verdict_obj = ai_service.extract_fenced_json(out_text)
                            logger.info("[COURT JUDGE] Extracted verdict_obj: %s", verdict_obj)
                        except Exception as json_err:
                            logger.error("[COURT JUDGE] JSON parse failed: %s\nRaw text was:\n%s", json_err, out_text)
                            raise
                    except Exception as e:
                        logger.error("[COURT JUDGE] Exception: %s", e, exc_info=True)
                        verdict_obj = {
                            "verdict": {"score_red": 50, "score_blue": 50, "winner": "draw"},
                            "profile": "（判决失败）",
                            "analysis": f"（判决失败：{e}）",
                        }

                # Normalize verdict object variants (support score_1/score_2 for compatibility).
                v = verdict_obj.get("verdict") if isinstance(verdict_obj, dict) else None
                if not isinstance(v, dict):
                    v = {}
                sr = v.get("score_red", v.get("score_1", 50))
                sb = v.get("score_blue", v.get("score_2", 50))
                try:
                    sr = int(sr)
                    sb = int(sb)
                except Exception:
                    sr, sb = 50, 50
                if sr < 0 or sb < 0 or sr + sb != 100:
                    sr, sb = 50, 50
                winner = v.get("winner")
                if winner not in ("red", "blue", "draw"):
                    winner = "red" if sr > sb else ("blue" if sb > sr else "draw")

                profile = verdict_obj.get("profile") if isinstance(verdict_obj, dict) else None
                profile = str(profile or "").strip() or "（无概要）"
                analysis = verdict_obj.get("analysis") if isinstance(verdict_obj, dict) else None
                analysis = str(analysis or "").strip() or "（无）"

                verdict_text = (
                    f"【第 {round_no} 回合判决】\n"
                    f"概要：{profile}\n"
                    f"胜率：红方 {sr}% vs 蓝方 {sb}%\n"
                    f"胜方：{'红方' if winner=='red' else ('蓝方' if winner=='blue' else '平局')}\n"
                    f"判决综述：{analysis}"
                )
                verdict_obj = {
                    "verdict": {"score_red": sr, "score_blue": sb, "winner": winner},
                    "profile": profile,
                    "analysis": analysis,
                }

            # Persist judge message.
            ts = _utc_now_iso()
            self.store.insert_message(conversation_id, AI_USER_ID, [{"type": "text", "data": verdict_text}], ts)

            sr = int(verdict_obj["verdict"]["score_red"])
            sb = int(verdict_obj["verdict"]["score_blue"])
            should_end = max(sr, sb) >= config.court_end_threshold

            # Update scoreboard. Only advance to next round when the case stays open.
            cs2 = self.store.apply_court_verdict(conversation_id, score_red=sr, score_blue=sb, advance_round=not should_end)

            # Broadcast judge message and updated state to both participants (if online).
            for uid in (red_id, blue_id):
                await self.manager.send_to_user(
                    uid,
                    {
                        "type": "chat_message",
                        "from_id": AI_USER_ID,
                        "from_name": AI_USER_NAME,
                        "conversation_id": conversation_id,
                        "content": [{"type": "text", "data": verdict_text}],
                        "timestamp": ts,
                    },
                )
            if should_end:
                self.store.set_court_awaiting(conversation_id, "judge")
                self.store.close_court_session(conversation_id, ended_reason="score_threshold")
            if cs2:
                await self.broadcast_court_state(conversation_id)
            if should_end:
                asyncio.create_task(self.run_court_end(conversation_id, ended_reason="score_threshold"))

    async def run_court_end(self, conversation_id: str, *, ended_reason: str) -> None:
        """
        Final summary. Triggered when score >= threshold OR one side concedes.
        Inserts one final judge message and marks the court session closed (already done by caller).
        """
        lock = _get_court_lock(conversation_id)
        async with lock:
            cs = self.store.get_court_session(conversation_id) or self.store.ensure_court_session(conversation_id)
            if not cs:
                return
            if (cs.get("status") or "open") != "closed":
                # Caller should have closed it first; be safe and do nothing.
                return

            red_id = cs["red_user_id"]
            blue_id = cs["blue_user_id"]
            red_name = self.store.get_user_name(red_id) or "红方"
            blue_name = self.store.get_user_name(blue_id) or "蓝方"

            async with _get_court_judge_sem():
                try:
                    db_msgs = self.store.get_history(conversation_id, 80)
                    db_msgs = [m for m in db_msgs if m.get("from_id") in (red_id, blue_id, AI_USER_ID)]

                    content: list = []
                    content.append({"type": "input_text", "text": f"【结案信息】原因：{ended_reason}"})
                    content.append(
                        {
                            "type": "input_text",
                            "text": f"当前胜率：红方 {cs.get('score_red', 50)}% vs 蓝方 {cs.get('score_blue', 50)}%",
                        }
                    )
                    content.append({"type": "input_text", "text": f"红方：{red_name}；蓝方：{blue_name}"})
                    content.append({"type": "input_text", "text": "以下是庭审记录（按时间顺序）："})

                    for m in db_msgs:
                        fid = m.get("from_id")
                        if fid == AI_USER_ID:
                            # Use plain text for previous verdicts to keep the final summary focused.
                            txt = extract_text_from_parts(m.get("content") or [])
                            if txt:
                                content.append({"type": "input_text", "text": f"法官：{txt}"})
                            continue

                        side = "红方" if fid == red_id else "蓝方"
                        name = red_name if fid == red_id else blue_name
                        content.append({"type": "input_text", "text": f"{side} {name} 举证："})
                        content.extend(
                            ai_service.chat_parts_to_input_parts(
                                m.get("content"),
                                allow_images=config.court_judge_use_images
                            )
                        )

                    h = ai_service.create_history()
                    h.extend([{"role": "user", "content": content}])

                    dev = read_prompt("court_developer_prompt.txt").strip()
                    endp = read_prompt("court_end.txt").strip()
                    instruct = "\n\n".join([x for x in (dev, endp) if x])

                    logger.info("[COURT END] Calling LLM for final summary")
                    result = await ai_service.chat_once(history=h, instruct=instruct)
                    end_text = (result.get("text") or "").strip()
                    logger.info("[COURT END] Raw LLM output:\n%s", end_text)
                except Exception as e:
                    end_text = f"（结案总结失败：{e}）"

            final_text = f"【结案总结】\n{end_text}".strip()
            ts = _utc_now_iso()
            self.store.insert_message(conversation_id, AI_USER_ID, [{"type": "text", "data": final_text}], ts)

            # Determine winner
            score_red = cs.get("score_red", 50)
            score_blue = cs.get("score_blue", 50)
            winner_id = None
            if score_red > score_blue:
                winner_id = red_id
            elif score_blue > score_red:
                winner_id = blue_id

            for uid in (red_id, blue_id):
                await self.manager.send_to_user(
                    uid,
                    {
                        "type": "chat_message",
                        "from_id": AI_USER_ID,
                        "from_name": AI_USER_NAME,
                        "conversation_id": conversation_id,
                        "content": [{"type": "text", "data": final_text}],
                        "timestamp": ts,
                    },
                )
            await self.broadcast_court_state(conversation_id)

            # Send video notification to winner
            if winner_id and is_video_ready():
                video_url = get_video_url()
                if video_url:
                    logger.info("[COURT END] Sending video to winner: %s", winner_id)
                    await self.manager.send_to_user(
                        winner_id,
                        {
                            "type": "video_ready",
                            "conversation_id": conversation_id,
                            "video_url": video_url,
                        },
                    )

    async def handle_concede(self, conversation_id: str, user_id: str) -> bool:
        """
        Handle a user conceding the case.

        Returns True if the concession was processed, False otherwise.
        """
        cs = self.store.get_court_session(conversation_id) or self.store.ensure_court_session(conversation_id)
        if not cs:
            return False
        if (cs.get("status") or "open") != "open":
            return False

        side = self.store.get_court_side(conversation_id, user_id)
        if side not in ("red", "blue"):
            return False

        # Concede: make the other side win decisively and close the case.
        if side == "red":
            sr, sb = 0, 100
            reason = "concede_red"
        else:
            sr, sb = 100, 0
            reason = "concede_blue"

        self.store.apply_court_verdict(conversation_id, score_red=sr, score_blue=sb, advance_round=False)
        self.store.set_court_awaiting(conversation_id, "judge")
        self.store.close_court_session(conversation_id, ended_reason=reason)
        await self.broadcast_court_state(conversation_id)
        asyncio.create_task(self.run_court_end(conversation_id, ended_reason=reason))
        return True
