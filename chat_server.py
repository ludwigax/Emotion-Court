from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import hashlib
import io
import asyncio
from datetime import datetime, timezone
from pathlib import Path
import uuid
from typing import Dict, Optional

from dotenv import dotenv_values

from storage import AI_USER_ID, AI_USER_NAME, PUBLIC_CONVERSATION_ID, SqliteStore


BASE_DIR = Path(__file__).resolve().parent
UPLOADS_DIR = BASE_DIR / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = BASE_DIR / "chat.db"
store = SqliteStore(DB_PATH)

app = FastAPI()
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")

HISTORY_LIMIT_DEFAULT = 100
HISTORY_LIMIT_MAX = 500
AI_HISTORY_LIMIT = 30
ENABLE_AI_TEST_SESSION = True
DEFAULT_AI_INSTRUCT = "你是一个简洁的人工智能助手，为用户提供各种问题的解答。"


def _load_local_env() -> Dict[str, str]:
    # Read .env without mutating os.environ (matches project policy).
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return {}
    data = dotenv_values(env_path)
    out: Dict[str, str] = {}
    for k, v in data.items():
        if isinstance(k, str) and isinstance(v, str):
            out[k] = v
    return out


def _env_bool(env: Dict[str, str], key: str, default: bool) -> bool:
    v = (env.get(key) or "").strip().lower()
    if not v:
        return default
    return v in ("1", "true", "yes", "y", "on")


def _env_int(env: Dict[str, str], key: str, default: int) -> int:
    try:
        return int((env.get(key) or "").strip())
    except Exception:
        return default


_ENV = _load_local_env()
COURT_JUDGE_ENABLED = _env_bool(_ENV, "COURT_JUDGE_ENABLED", True)
# Cost switch: allow turning off multimodal for court judge calls.
COURT_JUDGE_USE_IMAGES = _env_bool(_ENV, "COURT_JUDGE_USE_IMAGES", True)
COURT_JUDGE_HISTORY_ROUNDS = max(0, min(3, _env_int(_ENV, "COURT_JUDGE_HISTORY_ROUNDS", 3)))
COURT_JUDGE_MAX_CONCURRENCY = max(1, _env_int(_ENV, "COURT_JUDGE_MAX_CONCURRENCY", 2))
COURT_END_THRESHOLD = 80  # >=80% triggers case closure

# Concurrency: keep judge calls bounded.
_COURT_JUDGE_SEM = asyncio.Semaphore(COURT_JUDGE_MAX_CONCURRENCY)
_court_judge_locks: Dict[str, asyncio.Lock] = {}
_prompt_cache: Dict[str, str] = {}
PROMPTS_DIR = BASE_DIR / "prompts"


def _read_prompt(filename: str) -> str:
    """
    Read a prompt file from ./prompts. Cached for process lifetime.
    """
    if filename in _prompt_cache:
        return _prompt_cache[filename]
    p = PROMPTS_DIR / filename
    try:
        text = p.read_text(encoding="utf-8")
    except Exception:
        text = ""
    _prompt_cache[filename] = text
    return text

def generate_connect_hash(user_id: str) -> str:
    """Generate a short, stable connect hash for a given user id."""
    return hashlib.sha256(f"{user_id}_secret_salt".encode()).hexdigest()[:12]

def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

def _normalize_content(data: dict) -> list:
    """
    Accept either legacy {text: "..."} or new {content: [...]} and return a safe content list.
    """
    content = data.get("content")
    if isinstance(content, list):
        out = []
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


def _court_state_for_user(conversation_id: str, user_id: str) -> Optional[dict]:
    cs = store.get_court_session(conversation_id) or store.ensure_court_session(conversation_id)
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


def _extract_text_from_parts(parts: list) -> str:
    out: list[str] = []
    for p in parts or []:
        if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("data"), str):
            out.append(p["data"])
    return "\n".join(out).strip()


async def _broadcast_court_state(conversation_id: str) -> None:
    cs = store.get_court_session(conversation_id) or store.ensure_court_session(conversation_id)
    if not cs:
        return
    for uid in (cs["red_user_id"], cs["blue_user_id"]):
        msg = _court_state_for_user(conversation_id, uid)
        if msg:
            await manager.send_to_user(uid, msg)


def _get_court_lock(conversation_id: str) -> asyncio.Lock:
    lock = _court_judge_locks.get(conversation_id)
    if lock is None:
        lock = asyncio.Lock()
        _court_judge_locks[conversation_id] = lock
    return lock


async def _run_court_judge(conversation_id: str) -> None:
    """
    Called when both sides submitted the current round (awaiting == 'judge').
    Inserts a judge message (AI_USER_ID) and advances the court state.
    """
    lock = _get_court_lock(conversation_id)
    async with lock:
        cs = store.get_court_session(conversation_id) or store.ensure_court_session(conversation_id)
        if not cs or cs.get("awaiting") != "judge":
            return
        if (cs.get("status") or "open") != "open":
            return

        red_id = cs["red_user_id"]
        blue_id = cs["blue_user_id"]
        round_no = int(cs["round_no"])

        red_name = store.get_user_name(red_id) or "红方"
        blue_name = store.get_user_name(blue_id) or "蓝方"

        if not COURT_JUDGE_ENABLED:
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
            async with _COURT_JUDGE_SEM:
                try:
                    from test import History, chat_parts_to_input_parts, extract_fenced_json, llm_chat

                    # Fetch enough messages to cover the last few rounds.
                    raw_msgs = store.get_history(conversation_id, 200)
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
                        judged_history = judged_history[-COURT_JUDGE_HISTORY_ROUNDS :]

                        def build_round_user_content(r: dict, rno: int) -> list[dict]:
                            parts: list[dict] = []
                            parts.append(
                                {"type": "input_text", "text": f"【Round {rno}】红方 {red_name} 举证："}
                            )
                            parts.extend(
                                chat_parts_to_input_parts(r["red"].get("content"), allow_images=COURT_JUDGE_USE_IMAGES)
                            )
                            parts.append(
                                {"type": "input_text", "text": f"蓝方 {blue_name} 举证："}
                            )
                            parts.extend(
                                chat_parts_to_input_parts(r["blue"].get("content"), allow_images=COURT_JUDGE_USE_IMAGES)
                            )
                            return parts

                        h = History()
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
                                                "text": _extract_text_from_parts(r["judge"].get("content") or []),
                                            }
                                        ],
                                    },
                                ]
                            )

                        # Current round (no assistant yet)
                        h.extend([{"role": "user", "content": build_round_user_content(current, round_no)}])

                    dev = _read_prompt("court_developer_prompt.txt").strip()
                    ins = _read_prompt("court_instruct.txt").strip()
                    instruct = "\n\n".join([x for x in (dev, ins) if x])

                    result = await asyncio.to_thread(llm_chat.chat_once, history=h, instruct=instruct)
                    out_text = (result.get("text") or "").strip()
                    verdict_obj = extract_fenced_json(out_text)
                except Exception as e:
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
        store.insert_message(conversation_id, AI_USER_ID, [{"type": "text", "data": verdict_text}], ts)

        sr = int(verdict_obj["verdict"]["score_red"])
        sb = int(verdict_obj["verdict"]["score_blue"])
        should_end = max(sr, sb) >= COURT_END_THRESHOLD

        # Update scoreboard. Only advance to next round when the case stays open.
        cs2 = store.apply_court_verdict(conversation_id, score_red=sr, score_blue=sb, advance_round=not should_end)

        # Broadcast judge message and updated state to both participants (if online).
        for uid in (red_id, blue_id):
            await manager.send_to_user(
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
            store.set_court_awaiting(conversation_id, "judge")
            store.close_court_session(conversation_id, ended_reason="score_threshold")
        if cs2:
            await _broadcast_court_state(conversation_id)
        if should_end:
            asyncio.create_task(_run_court_end(conversation_id, ended_reason="score_threshold"))


async def _run_court_end(conversation_id: str, *, ended_reason: str) -> None:
    """
    Final summary. Triggered when score >= threshold OR one side concedes.
    Inserts one final judge message and marks the court session closed (already done by caller).
    """
    lock = _get_court_lock(conversation_id)
    async with lock:
        cs = store.get_court_session(conversation_id) or store.ensure_court_session(conversation_id)
        if not cs:
            return
        if (cs.get("status") or "open") != "closed":
            # Caller should have closed it first; be safe and do nothing.
            return

        red_id = cs["red_user_id"]
        blue_id = cs["blue_user_id"]
        red_name = store.get_user_name(red_id) or "红方"
        blue_name = store.get_user_name(blue_id) or "蓝方"

        async with _COURT_JUDGE_SEM:
            try:
                from test import History, chat_parts_to_input_parts, llm_chat

                db_msgs = store.get_history(conversation_id, 80)
                db_msgs = [m for m in db_msgs if m.get("from_id") in (red_id, blue_id, AI_USER_ID)]

                content: list[dict] = []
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
                        txt = _extract_text_from_parts(m.get("content") or [])
                        if txt:
                            content.append({"type": "input_text", "text": f"法官：{txt}"})
                        continue

                    side = "红方" if fid == red_id else "蓝方"
                    name = red_name if fid == red_id else blue_name
                    content.append({"type": "input_text", "text": f"{side} {name} 举证："})
                    content.extend(
                        chat_parts_to_input_parts(
                            m.get("content"), allow_images=COURT_JUDGE_USE_IMAGES
                        )
                    )

                h = History()
                h.extend([{"role": "user", "content": content}])

                dev = _read_prompt("court_developer_prompt.txt").strip()
                endp = _read_prompt("court_end.txt").strip()
                instruct = "\n\n".join([x for x in (dev, endp) if x])
                result = await asyncio.to_thread(llm_chat.chat_once, history=h, instruct=instruct)
                end_text = (result.get("text") or "").strip()
            except Exception as e:
                end_text = f"（结案总结失败：{e}）"

        final_text = f"【结案总结】\n{end_text}".strip()
        ts = _utc_now_iso()
        store.insert_message(conversation_id, AI_USER_ID, [{"type": "text", "data": final_text}], ts)

        for uid in (red_id, blue_id):
            await manager.send_to_user(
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
        await _broadcast_court_state(conversation_id)

class ConnectionManager:
    def __init__(self) -> None:
        self.active_connections: Dict[str, WebSocket] = {}
        self.user_names: Dict[str, str] = {}

    async def connect(self, websocket: WebSocket, user_id: str, user_name: str) -> None:
        await websocket.accept()
        self.active_connections[user_id] = websocket
        self.user_names[user_id] = user_name

    def disconnect(self, user_id: str) -> None:
        self.active_connections.pop(user_id, None)
        self.user_names.pop(user_id, None)

    async def broadcast(self, message: dict) -> None:
        for connection in list(self.active_connections.values()):
            try:
                await connection.send_json(message)
            except Exception:
                # Best-effort broadcast; stale sockets get cleaned up on disconnect.
                pass

    async def send_to_user(self, user_id: str, message: dict) -> None:
        if user_id in self.active_connections:
            await self.active_connections[user_id].send_json(message)


manager = ConnectionManager()


@app.get("/")
async def index():
    return FileResponse(str(BASE_DIR / "templates" / "index.html"), media_type="text/html")

@app.post("/api/upload")
async def upload_image(file: UploadFile = File(...)):
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Only image uploads are supported.")

    raw = await file.read()
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Image too large (max 10MB).")

    try:
        from PIL import Image  # Pillow

        img = Image.open(io.BytesIO(raw))
        img.load()
    except Exception as e:
        raise HTTPException(status_code=400, detail="Invalid image.") from e

    # Downscale to max(w,h) <= 512
    img.thumbnail((512, 512))
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    elif img.mode == "L":
        img = img.convert("RGB")

    filename = f"{uuid.uuid4().hex}.jpg"
    out_path = UPLOADS_DIR / filename
    img.save(out_path, format="JPEG", quality=85, optimize=True)
    return {"path": f"/uploads/{filename}"}


@app.websocket("/ws/{user_id}/{user_name}")
async def websocket_endpoint(websocket: WebSocket, user_id: str, user_name: str):
    connect_hash = generate_connect_hash(user_id)
    store.upsert_user(user_id, user_name, connect_hash)
    if ENABLE_AI_TEST_SESSION:
        # Per-user AI test session. Easy to remove later by disabling this flag.
        store.ensure_ai_conversation_for_user(user_id)

    await manager.connect(websocket, user_id, user_name)

    # Send user's own info
    await websocket.send_json(
        {
            "type": "my_info",
            "user_id": user_id,
            "connect_hash": connect_hash,
        }
    )

    # Send conversation list (sidebar)
    convs = store.list_conversations_for_user(user_id)
    if not ENABLE_AI_TEST_SESSION:
        convs = [c for c in convs if c.get("kind") != "ai"]
    await websocket.send_json(
        {
            "type": "conversation_list",
            "conversations": convs,
        }
    )

    # Broadcast join
    await manager.broadcast({"type": "user_joined", "user_id": user_id, "user_name": user_name})

    try:
        while True:
            data = await websocket.receive_json()

            if data.get("type") == "list_conversations":
                convs = store.list_conversations_for_user(user_id)
                if not ENABLE_AI_TEST_SESSION:
                    convs = [c for c in convs if c.get("kind") != "ai"]
                await websocket.send_json(
                    {
                        "type": "conversation_list",
                        "conversations": convs,
                    }
                )
                continue

            if data.get("type") == "create_conversation":
                ch = data.get("connect_hash")
                if not isinstance(ch, str) or not ch:
                    continue
                try:
                    created = store.create_dm_conversation_by_connect_hash(user_id, ch)
                except ValueError as e:
                    await websocket.send_json({"type": "error", "message": str(e)})
                    continue

                target_id = created.get("target_user_id")
                if not isinstance(target_id, str) or not target_id:
                    continue

                creator_name = store.get_user_name(user_id) or user_name
                target_name = created.get("target_name") or "DM"

                # Notify creator and (if online) the other participant. Titles are per-recipient.
                cs = store.get_court_session(created["id"]) or store.ensure_court_session(created["id"]) or {}
                await websocket.send_json(
                    {
                        "type": "conversation_created",
                        "auto_open": True,
                        "conversation": {
                            "id": created["id"],
                            "kind": "dm",
                            "other_user_id": target_id,
                            "title": target_name,
                            "my_side": store.get_court_side(created["id"], user_id),
                            "round_no": cs.get("round_no"),
                            "awaiting": cs.get("awaiting"),
                            "score_red": cs.get("score_red"),
                            "score_blue": cs.get("score_blue"),
                            "status": cs.get("status") or "open",
                            "ended_reason": cs.get("ended_reason"),
                            "ended_at": cs.get("ended_at"),
                        },
                    }
                )
                await manager.send_to_user(
                    target_id,
                    {
                        "type": "conversation_created",
                        "auto_open": False,
                        "conversation": {
                            "id": created["id"],
                            "kind": "dm",
                            "other_user_id": user_id,
                            "title": creator_name,
                            "my_side": store.get_court_side(created["id"], target_id),
                            "round_no": cs.get("round_no"),
                            "awaiting": cs.get("awaiting"),
                            "score_red": cs.get("score_red"),
                            "score_blue": cs.get("score_blue"),
                            "status": cs.get("status") or "open",
                            "ended_reason": cs.get("ended_reason"),
                            "ended_at": cs.get("ended_at"),
                        },
                    },
                )
                continue

            if data.get("type") == "load_history":
                conversation_id = data.get("conversation_id", PUBLIC_CONVERSATION_ID)
                try:
                    limit = int(data.get("limit", HISTORY_LIMIT_DEFAULT))
                except Exception:
                    limit = HISTORY_LIMIT_DEFAULT
                limit = max(1, min(limit, HISTORY_LIMIT_MAX))

                if conversation_id != PUBLIC_CONVERSATION_ID:
                    participants = store.get_participants(conversation_id)
                    if user_id not in participants:
                        continue

                msgs = store.get_history(conversation_id, limit)
                await websocket.send_json(
                    {"type": "history", "conversation_id": conversation_id, "messages": msgs}
                )
                # Also send the court state (turn / round / scores) for dm conversations.
                if conversation_id != PUBLIC_CONVERSATION_ID:
                    kind = store.get_conversation_kind(conversation_id)
                    if kind == "dm":
                        st = _court_state_for_user(conversation_id, user_id)
                        if st:
                            await websocket.send_json(st)
                continue

            if data.get("type") == "court_concede":
                conversation_id = data.get("conversation_id")
                if not isinstance(conversation_id, str) or not conversation_id:
                    continue
                if conversation_id == PUBLIC_CONVERSATION_ID:
                    continue
                kind = store.get_conversation_kind(conversation_id)
                if kind != "dm":
                    continue
                participants = store.get_participants(conversation_id)
                if user_id not in participants:
                    continue

                cs = store.get_court_session(conversation_id) or store.ensure_court_session(conversation_id)
                if not cs:
                    continue
                if (cs.get("status") or "open") != "open":
                    continue

                side = store.get_court_side(conversation_id, user_id)
                if side not in ("red", "blue"):
                    continue

                # Concede: make the other side win decisively and close the case.
                if side == "red":
                    sr, sb = 0, 100
                    reason = "concede_red"
                else:
                    sr, sb = 100, 0
                    reason = "concede_blue"

                store.apply_court_verdict(conversation_id, score_red=sr, score_blue=sb, advance_round=False)
                store.set_court_awaiting(conversation_id, "judge")
                store.close_court_session(conversation_id, ended_reason=reason)
                await _broadcast_court_state(conversation_id)
                asyncio.create_task(_run_court_end(conversation_id, ended_reason=reason))
                continue

            if data.get("type") == "chat_message":
                conversation_id = data.get("conversation_id", PUBLIC_CONVERSATION_ID)
                content = _normalize_content(data)
                if not content:
                    continue

                ts = data.get("timestamp")
                if not isinstance(ts, str) or not ts:
                    ts = _utc_now_iso()

                from_name = manager.user_names.get(user_id, user_name)
                msg = {
                    "type": "chat_message",
                    "from_id": user_id,
                    "from_name": from_name,
                    "conversation_id": conversation_id,
                    "content": content,
                    "timestamp": ts,
                }

                if conversation_id != PUBLIC_CONVERSATION_ID:
                    participants = store.get_participants(conversation_id)
                    if user_id not in participants:
                        continue

                    kind = store.get_conversation_kind(conversation_id)
                    if kind == "dm":
                        cs = store.get_court_session(conversation_id) or store.ensure_court_session(conversation_id)
                        if not cs:
                            continue
                        if (cs.get("status") or "open") != "open":
                            await manager.send_to_user(
                                user_id, {"type": "error", "message": "本庭审已结案，无法继续发送。"}
                            )
                            continue
                        awaiting = cs.get("awaiting")
                        if awaiting == "judge":
                            await manager.send_to_user(
                                user_id, {"type": "error", "message": "请等待法官判决完成后再举证。"}
                            )
                            continue
                        expected_id = cs["red_user_id"] if awaiting == "red" else cs["blue_user_id"]
                        if user_id != expected_id:
                            await manager.send_to_user(
                                user_id, {"type": "error", "message": "当前回合未轮到你举证。"}
                            )
                            continue
                store.insert_message(conversation_id, user_id, content, ts)

                if conversation_id == PUBLIC_CONVERSATION_ID:
                    await manager.broadcast(msg)
                else:
                    participants = store.get_participants(conversation_id)
                    for pid in participants:
                        await manager.send_to_user(pid, msg)

                # Court (dm) mode: one message per side per round (red first), then judge once.
                if conversation_id != PUBLIC_CONVERSATION_ID:
                    kind = store.get_conversation_kind(conversation_id)
                    if kind == "dm":
                        cs = store.get_court_session(conversation_id) or store.ensure_court_session(conversation_id)
                        if cs:
                            awaiting = cs.get("awaiting")
                            if awaiting == "red":
                                store.set_court_awaiting(conversation_id, "blue")
                                await _broadcast_court_state(conversation_id)
                            elif awaiting == "blue":
                                store.set_court_awaiting(conversation_id, "judge")
                                await _broadcast_court_state(conversation_id)
                                asyncio.create_task(_run_court_judge(conversation_id))

                # Per-user AI session: respond once with the model.
                if ENABLE_AI_TEST_SESSION and conversation_id != PUBLIC_CONVERSATION_ID:
                    kind = store.get_conversation_kind(conversation_id)
                    if kind == "ai":
                        try:
                            # Local multimodal wrapper; reads config from .env (no global env needed).
                            from test import History, llm_chat

                            # Build history from DB to persist across reconnects.
                            db_msgs = store.get_history(conversation_id, AI_HISTORY_LIMIT)
                            role_msgs = []
                            for m in db_msgs:
                                role = "assistant" if m.get("from_id") == AI_USER_ID else "user"
                                role_msgs.append({"role": role, "content": m.get("content")})

                            h = History()
                            h.extend(role_msgs)
                            # Offload the blocking HTTP call to a thread to avoid blocking the event loop.
                            result = await asyncio.to_thread(
                                llm_chat.chat_once, history=h, instruct=DEFAULT_AI_INSTRUCT
                            )
                            ai_text = (result.get("text") or "").strip() or "(no output)"

                            ai_ts = _utc_now_iso()
                            ai_content = [{"type": "text", "data": ai_text}]
                            store.insert_message(conversation_id, AI_USER_ID, ai_content, ai_ts)
                            await manager.send_to_user(
                                user_id,
                                {
                                    "type": "chat_message",
                                    "from_id": AI_USER_ID,
                                    "from_name": AI_USER_NAME,
                                    "conversation_id": conversation_id,
                                    "content": ai_content,
                                    "timestamp": ai_ts,
                                },
                            )
                        except Exception as e:
                            await manager.send_to_user(
                                user_id, {"type": "error", "message": f"AI error: {e}"}
                            )

    except WebSocketDisconnect:
        manager.disconnect(user_id)
        await manager.broadcast({"type": "user_left", "user_id": user_id, "user_name": user_name})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=7004)
