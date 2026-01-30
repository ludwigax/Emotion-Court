# zgc_hackathon - Development Progress

Last updated: 2026-01-28

This document records what has been implemented so far, the current architecture, and the next steps.

## 1. Current Product Shape

- One Public Chat conversation (`conversation_id = "all"`) shown as classic chat bubbles.
- Multiple 1:1 conversations created only via share link; DM UI is "法庭" (Court Mode):
  - Opponent = Red side (left panel), you = Blue side (right panel).
  - Layout mimics a 3-column court room: left messages, center stage (VS), right messages.
  - Send button is labeled "提交证据"; "请求仲裁" is a placeholder (no behavior yet).
- Optional per-user AI session (for model performance testing):
  - Each user automatically gets an "AI 测试" session in the sidebar.
  - Messages are persisted in SQLite like normal conversations.
  - Server replies once per user message by calling the configured model (multimodal supported for uploaded images).

## 2. Frontend / Backend Decoupling

Previously HTML/CSS/JS/Python lived in one file. Now separated:

- Backend: `chat_server.py`
- Storage/DB: `storage.py`
- HTML: `templates/index.html`
- CSS: `static/styles.css`
- JS: `static/app.js`
- Uploads: `uploads/` (served as static)

## 3. Persistence & Media

- Database: SQLite (single file): `chat.db`
- Images: stored in local `uploads/` directory; DB stores the path.
- Image compression: Pillow; max(h, w) <= 512; saved as JPEG.
- Mixed message content format (stored as JSON):

```json
[
  {"type": "text", "data": "look at this"},
  {"type": "image", "data": "/uploads/xxx.jpg"},
  {"type": "text", "data": "thoughts?"}
]
```

HTTP endpoint:
- `POST /api/upload` -> `{"path": "/uploads/<uuid>.jpg"}`

## 4. Conversation Model (DB + Protocol)

We moved from "to=user_id" messaging to conversation-based messaging.

- Public conversation id is constant: `PUBLIC_CONVERSATION_ID = "all"`
- DM conversations are normal conversations with `kind = "dm"` and 2 participants.

Typical schema (high level):
- `users(session_id, name, connect_hash, created_at)`
- `conversations(id, kind, created_at)`
- `conversation_participants(conversation_id, user_id, created_at)`
- `messages(id, conversation_id, from_user_id, content(JSON), timestamp)`

## 5. Share Link (DM Creation Gate)

Goal: by default users cannot browse or start DMs. A DM exists only after someone uses a share link.

- Each user has a stable `connect_hash` derived from `user_id` (demo-level).
- Frontend shows a copyable link: `/?connect=<connect_hash>`
- Any use of this link creates a new DM conversation (no reuse).
- Offline DM supported: B can create a session and send messages even if A is offline; A sees it after reconnect.

## 6. WebSocket Protocol (Current)

WebSocket path:
- `GET /ws/{user_id}/{user_name}`

Server -> client:
- `my_info { user_id, connect_hash }`
- `conversation_list { conversations: [...] }`
- `conversation_created { auto_open, conversation }`
- `history { conversation_id, messages }`
- `chat_message { from_id, from_name, conversation_id, content, timestamp }`
- `error { message }`

Client -> server:
- `list_conversations`
- `create_conversation { connect_hash }`
- `load_history { conversation_id, limit }`
- `chat_message { conversation_id, content, timestamp }`

## 7. UI Notes

Sidebar:
- Shows conversation sessions (ChatGPT-like), not an "online user list".
- DM titles are displayed as "<name> 法庭" to reflect court mode.

Chat zone:
- Public: bubble chat layout.
- DM: court room layout (left/right panels + center stage with "VS").

## 8. How To Run

Install:
- `pip install -r requirements.txt`

Run:
- `python chat_server.py`

Default URL:
- `http://localhost:7004`

## 9. Known Pitfalls / Migration Notes

- If you see SQLite errors like `no such column: m.to`, it usually means old DB schema is being used with new code.
  - For a demo environment, simplest recovery: delete `chat.db`, `chat.db-wal`, `chat.db-shm` and restart.
  - If we need to preserve data, add a one-time migration script.

## 10. Next Steps (Proposed)

- Court center-stage polishing (visual): round indicator, win-rate chart, better "VS" presentation.
- UX: better new-session flow (validate/paste link + preview).
- Ops: DB schema versioning and automatic migrations.
- AI judge: move from hardcoded placeholders to backend-provided round/win-rate and arbitration endpoints.
