"""
Minimal multimodal LLM wrapper for the hackathon project.

Goal:
- Maintain a History object (conversation context).
- Maintain an LLMChat object that sends History to the OpenAI Responses API.
- Model: "gpt-5.2"
- Support local uploaded images under /uploads/* by sending them as input_image (data URL).

Note:
This file is intentionally self-contained for quick experimentation.
Later we can move this into a dedicated module and add a proper FastAPI endpoint.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from pathlib import Path
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Union

from openai import OpenAI
from dotenv import dotenv_values


BASE_DIR = Path(__file__).resolve().parent


FENCED_JSON_RE = re.compile(r"```(?:\s*json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)


def extract_fenced_json(text: str) -> Dict[str, Any]:
    """
    Extract the first fenced JSON block from an LLM output.

    Supports:
    - ```json ... ``` / ```JSON ... ``` / ``` ... ```
    - multi-line blocks

    Returns the parsed JSON object (dict).
    """
    m = FENCED_JSON_RE.search(text or "")
    if not m:
        raise ValueError("No fenced JSON block found")

    payload = (m.group(1) or "").strip()
    # Be tolerant of stray text in the fenced block; only parse the first {...} object.
    l = payload.find("{")
    r = payload.rfind("}")
    if l == -1 or r == -1 or r <= l:
        raise ValueError("No JSON object found inside fenced block")
    payload = payload[l : r + 1]
    return json.loads(payload)


def chat_parts_to_input_parts(parts: Any, *, allow_images: bool) -> List[Dict[str, Any]]:
    """
    Convert our web chat parts into Responses API user content items.

    If allow_images is False, image parts are converted to text placeholders to reduce cost.
    """
    if not isinstance(parts, list):
        return []
    out: List[Dict[str, Any]] = []
    for p in parts:
        if not isinstance(p, dict):
            continue
        if p.get("type") == "text" and isinstance(p.get("data"), str):
            out.append({"type": "input_text", "text": p["data"]})
            continue
        if p.get("type") == "image" and isinstance(p.get("data"), str):
            if allow_images:
                out.append(_normalize_image_ref(p["data"]))
            else:
                out.append({"type": "input_text", "text": f"[image: {p['data']}]" })
            continue
    return out


def _guess_mime(path: Union[str, Path]) -> str:
    suffix = str(path).lower()
    if suffix.endswith(".png"):
        return "image/png"
    if suffix.endswith(".webp"):
        return "image/webp"
    # Default to jpeg for .jpg/.jpeg and unknowns
    return "image/jpeg"


def _to_data_url_from_file(path: Path) -> str:
    mime = _guess_mime(path)
    data = path.read_bytes()
    b64 = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _normalize_image_ref(image_ref: str) -> Dict[str, Any]:
    """
    Convert an image reference to a Responses API content item:
      {"type":"input_image","image_url":"..."}

    Supported refs:
    - "/uploads/xxx.jpg" (local file)
    - "uploads/xxx.jpg" (local file)
    - absolute/relative local paths (if exists)
    - "https://..." (remote URL)
    - "data:image/...;base64,..." (data URL)
    """
    ref = image_ref.strip()
    if ref.startswith("data:image/"):
        return {"type": "input_image", "image_url": ref}

    if ref.startswith("http://") or ref.startswith("https://"):
        return {"type": "input_image", "image_url": ref}

    # Map web path to local path (this project serves /uploads as static)
    local_path: Optional[Path] = None
    if ref.startswith("/uploads/"):
        local_path = BASE_DIR / ref.lstrip("/")
    elif ref.startswith("uploads/"):
        local_path = BASE_DIR / ref
    else:
        p = Path(ref)
        if p.is_absolute():
            local_path = p
        else:
            # Try relative to project root
            local_path = (BASE_DIR / p).resolve()

    if not local_path.exists() or not local_path.is_file():
        raise FileNotFoundError(f"Image file not found: {image_ref} -> {local_path}")

    return {"type": "input_image", "image_url": _to_data_url_from_file(local_path)}


def _normalize_content_parts(
    content: Union[str, List[Any], None],
    *,
    role: Optional[str] = None,
    speaker_prefix: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Normalize "content" into Responses API content items:
      [{"type":"input_text","text":"..."}, {"type":"input_image","image_url":"..."}]

    Accepted input shapes:
    - string
    - our chat format: [{"type":"text","data":"..."}, {"type":"image","data":"/uploads/x.jpg"}]
    - Responses format: [{"type":"input_text","text":"..."}, {"type":"input_image","image_url":"..."}]
    """
    text_type = "output_text" if role == "assistant" else "input_text"

    if content is None:
        return []

    if isinstance(content, str):
        text = content
        if speaker_prefix:
            text = f"{speaker_prefix}: {text}"
        return [{"type": text_type, "text": text}]

    if not isinstance(content, list):
        return []

    out: List[Dict[str, Any]] = []
    for part in content:
        if not isinstance(part, dict):
            continue

        # Already in Responses API format
        if part.get("type") in ("input_text", "output_text") and isinstance(part.get("text"), str):
            txt = part["text"]
            if speaker_prefix:
                txt = f"{speaker_prefix}: {txt}"
                speaker_prefix = None  # prefix only once per message
            out.append({"type": text_type, "text": txt})
            continue
        if part.get("type") == "input_image" and isinstance(part.get("image_url"), str):
            # Assistant messages must not include input_image.
            if role == "assistant":
                continue
            out.append({"type": "input_image", "image_url": part["image_url"]})
            continue

        # Our web chat format
        if part.get("type") == "text" and isinstance(part.get("data"), str):
            txt = part["data"]
            if speaker_prefix:
                txt = f"{speaker_prefix}: {txt}"
                speaker_prefix = None
            out.append({"type": text_type, "text": txt})
            continue
        if part.get("type") == "image" and isinstance(part.get("data"), str):
            if role == "assistant":
                continue
            out.append(_normalize_image_ref(part["data"]))
            continue

    return out


def _normalize_message(msg: Any) -> Optional[Dict[str, Any]]:
    """
    Normalize a message into Responses API message shape:
      {"role":"user"|"assistant"|"system", "content":[...]}
    """
    if msg is None:
        return None

    # Allow passing raw text as a user message
    if isinstance(msg, str):
        return {"role": "user", "content": [{"type": "input_text", "text": msg}]}

    if not isinstance(msg, dict):
        return None

    # Already in Responses-like role/content form
    role = msg.get("role")
    if isinstance(role, str) and role in ("user", "assistant", "system"):
        content = msg.get("content")
        parts = _normalize_content_parts(content, role=role)
        if not parts:
            return None
        return {"role": role, "content": parts}

    # Our websocket message shape: {from_id, from_name, content:[{type,data}...]}
    content = msg.get("content")
    speaker = msg.get("from_name")
    speaker_prefix = speaker if isinstance(speaker, str) and speaker else None
    parts = _normalize_content_parts(content, speaker_prefix=speaker_prefix)
    if not parts:
        return None
    return {"role": "user", "content": parts}


@dataclass
class History:
    """
    Stores the conversation messages (context). It is *not* responsible for calling the model.
    """

    messages: List[Dict[str, Any]] = field(default_factory=list)

    def extend(self, new_messages: Iterable[Any]) -> None:
        for m in new_messages:
            nm = _normalize_message(m)
            if nm:
                self.messages.append(nm)

    def build_input(self, instruct: Optional[str]) -> List[Dict[str, Any]]:
        def _sanitize_msg(m: Dict[str, Any]) -> Dict[str, Any]:
            role = m.get("role")
            content = m.get("content") or []
            if role not in ("user", "assistant", "system"):
                role = "user"

            # Enforce Responses API content types:
            # - user/system: input_text, input_image
            # - assistant: output_text/refusal only
            out_parts: List[Dict[str, Any]] = []
            for p in content:
                if not isinstance(p, dict):
                    continue

                t = p.get("type")
                if t in ("input_text", "output_text") and isinstance(p.get("text"), str):
                    if role == "assistant":
                        out_parts.append({"type": "output_text", "text": p["text"]})
                    else:
                        out_parts.append({"type": "input_text", "text": p["text"]})
                    continue

                if t == "refusal" and role == "assistant":
                    out_parts.append({"type": "refusal", "refusal": p.get("refusal", "")})
                    continue

                if t == "input_image" and role != "assistant" and isinstance(p.get("image_url"), str):
                    out_parts.append({"type": "input_image", "image_url": p["image_url"]})
                    continue

            return {"role": role, "content": out_parts}

        input_msgs: List[Dict[str, Any]] = []
        if instruct:
            input_msgs.append(
                {"role": "system", "content": [{"type": "input_text", "text": instruct}]}
            )
        input_msgs.extend([_sanitize_msg(m) for m in self.messages])
        return input_msgs


@dataclass(frozen=True)
class OpenAIConfig:
    api_key: str
    base_url: Optional[str]
    model: str


def load_openai_config(env_path: Optional[Union[str, Path]] = None) -> OpenAIConfig:
    """
    Load OpenAI config from .env without requiring global environment variables.

    Expected keys:
      - OPENAI_API_KEY
      - OPENAI_BASE_URL (optional)
      - OPENAI_MODEL (optional; default "gpt-5.2")
    """
    if env_path is None:
        env_path = BASE_DIR / ".env"
    env_path = Path(env_path)

    data: Dict[str, Optional[str]] = {}
    if env_path.exists():
        # Does NOT mutate os.environ (no "pollution")
        data = {k: v for k, v in dotenv_values(env_path).items() if isinstance(k, str)}

    api_key = (data.get("OPENAI_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError(f"Missing OPENAI_API_KEY in {env_path}.")

    base_url = (data.get("OPENAI_BASE_URL") or "").strip() or None
    model = (data.get("OPENAI_MODEL") or "").strip() or "gpt-5.2"

    return OpenAIConfig(api_key=api_key, base_url=base_url, model=model)


class LLMChat:
    """
    Thin wrapper around OpenAI Responses API.
    """

    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        base_url: Optional[str] = None,
    ) -> None:
        self.model = model
        self._api_key = api_key
        self._base_url = base_url
        self._client: Optional[OpenAI] = None

    def _get_client(self) -> OpenAI:
        if self._client is not None:
            return self._client
        self._client = OpenAI(api_key=self._api_key, base_url=self._base_url)
        return self._client

    def chat_once(self, *, history: History, instruct: Optional[str] = None) -> Dict[str, Any]:
        """
        Sends history (plus optional new instruct) once and returns:
          {"text": "...", "response": <raw_response_object>}
        """
        input_msgs = history.build_input(instruct)
        resp = self._get_client().responses.create(
            model=self.model,
            input=input_msgs,
        )
        # Convenience property provided by the SDK
        text = getattr(resp, "output_text", None) or ""
        return {"text": text, "response": resp}


# Global instances for quick testing / later reuse by an API endpoint
history = History()
_cfg = load_openai_config()
llm_chat = LLMChat(model=_cfg.model, api_key=_cfg.api_key, base_url=_cfg.base_url)


def call_llm_once(
    new_messages: List[Any],
    *,
    instruct: Optional[str] = None,
) -> str:
    """
    Public function (demo):
    - extend() new messages into the global history
    - call the LLM once with (history + instruct)
    - return assistant text
    """
    history.extend(new_messages)
    result = llm_chat.chat_once(history=history, instruct=instruct)
    return result["text"]


if __name__ == "__main__":
    # Example usage (requires OPENAI_API_KEY).
    demo_instruct = "You are a helpful judge. Respond concisely."
    demo_msgs: List[Any] = [
        {"role": "user", "content": "Hello, can you see images?"},
    ]
    print(call_llm_once(demo_msgs, instruct=demo_instruct))
