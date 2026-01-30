import os
import time
import argparse
import base64
import json
import hashlib
import hmac
from datetime import datetime, timezone
from urllib.parse import quote, urlparse

import requests

from openai import OpenAI
from openai import RateLimitError, OpenAIError


# ==================== 配置参数 ====================
# 1) GPT（用于生成脚本/提示词；可选）
API_KEY = ...
BASE_URL = ...

# 2) 即梦 3.0 Pro（火山引擎）—— 用于真正生成视频
#   注意：即梦鉴权是 AK/SK 签名，不是 Bearer。
VOLC_AK = ...
VOLC_SK = ...
JIMENG_ENDPOINT = ... # 文档固定
JIMENG_REGION = "cn-north-1"                          # 文档固定
JIMENG_SERVICE = "cv"                                 # 文档固定
JIMENG_REQ_KEY = "jimeng_ti2v_v30_pro"                # 文档固定
JIMENG_VERSION = "2022-08-31"                         # 文档固定

DEFAULT_OUTPUT = "funny_video.mp4"


# ==================== 工具函数 ====================
def infer_aspect_ratio(size: str) -> str:
    """从 1280x720 推断最接近的枚举比例"""
    w, h = map(int, size.lower().split("x"))
    r = w / h
    cands = {
        "21:9": 21 / 9,
        "16:9": 16 / 9,
        "4:3": 4 / 3,
        "1:1": 1.0,
        "3:4": 3 / 4,
        "9:16": 9 / 16,
    }
    return min(cands.keys(), key=lambda k: abs(cands[k] - r))


def seconds_to_frames(seconds: int) -> int:
    """即梦 3.0 Pro：frames = 24*n + 1，仅支持 5s/10s -> 121/241"""
    if seconds == 5:
        return 121
    if seconds == 10:
        return 241
    raise ValueError("即梦 3.0 Pro 仅支持 seconds=5 或 10")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _rfc3986_encode(s: str) -> str:
    return quote(s, safe="-_.~")


def _canonical_query_string(params: dict) -> str:
    items = sorted((k, str(v)) for k, v in params.items())
    return "&".join(f"{_rfc3986_encode(k)}={_rfc3986_encode(v)}" for k, v in items)


def _derive_signing_key(secret_key: str, date_yyyymmdd: str, region: str, service: str) -> bytes:
    # 火山引擎：kDate -> kRegion -> kService -> kSigning("request")
    k_secret = secret_key.encode("utf-8")
    k_date = _hmac_sha256(k_secret, date_yyyymmdd)
    k_region = hmac.new(k_date, region.encode("utf-8"), hashlib.sha256).digest()
    k_service = hmac.new(k_region, service.encode("utf-8"), hashlib.sha256).digest()
    k_signing = hmac.new(k_service, b"request", hashlib.sha256).digest()
    return k_signing


def volc_sign_request(method: str, url: str, query_params: dict, body_bytes: bytes) -> dict:
    """火山引擎 OpenAPI：Authorization=HMAC-SHA256 .../request"""
    u = urlparse(url)
    host = u.netloc
    canonical_uri = "/"

    now = datetime.now(timezone.utc)
    x_date = now.strftime("%Y%m%dT%H%M%SZ")
    short_date = now.strftime("%Y%m%d")

    payload_hash = _sha256_hex(body_bytes)

    # 仅签这四个头，避免不一致
    headers_lc = {
        "content-type": "application/json",
        "host": host,
        "x-date": x_date,
        "x-content-sha256": payload_hash,
    }
    signed_headers = ["content-type", "host", "x-content-sha256", "x-date"]
    canonical_headers = "".join([f"{h}:{headers_lc[h]}\n" for h in signed_headers])
    canonical_qs = _canonical_query_string(query_params)

    canonical_request = (
        f"{method.upper()}\n"
        f"{canonical_uri}\n"
        f"{canonical_qs}\n"
        f"{canonical_headers}\n"
        f"{';'.join(signed_headers)}\n"
        f"{payload_hash}"
    )

    algorithm = "HMAC-SHA256"
    credential_scope = f"{short_date}/{JIMENG_REGION}/{JIMENG_SERVICE}/request"
    string_to_sign = (
        f"{algorithm}\n"
        f"{x_date}\n"
        f"{credential_scope}\n"
        f"{_sha256_hex(canonical_request.encode('utf-8'))}"
    )

    k_signing = _derive_signing_key(VOLC_SK, short_date, JIMENG_REGION, JIMENG_SERVICE)
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    authorization = (
        f"{algorithm} "
        f"Credential={VOLC_AK}/{credential_scope}, "
        f"SignedHeaders={';'.join(signed_headers)}, "
        f"Signature={signature}"
    )

    # 发送时用正常大小写即可
    return {
        "Content-Type": "application/json",
        "Host": host,
        "X-Date": x_date,
        "X-Content-Sha256": payload_hash,
        "Authorization": authorization,
    }
def create_openai_client():
    """创建OpenAI客户端"""
    return OpenAI(
        api_key=API_KEY,
        base_url=BASE_URL
    )



def generate_content_with_gpt(client, script_model: str, seconds: int):
    """
    用 GPT 生成“单人 + 时长匹配”的视频脚本（中文）。
    """
    print("\n=== 步骤1: 使用 GPT 生成视频内容 ===")
    try:
        response = client.chat.completions.create(
            model=script_model,
            messages=[
                {"role": "system", "content": "你是一个专业的短视频编剧，擅长创作幽默但不冒犯、适合公开发布的短视频内容。"},
                {"role": "user", "content": (
                    f"请为“单一人物”生成一个短视频分镜脚本，时长严格约 {seconds} 秒。\n"
                    "核心主题必须非常明确：这个人正在为“刚刚做错的一件小事”真诚道歉（例如：忘记回消息/迟到/把咖啡洒了/不小心说话太冲）。\n"
                    "要求：\n"
                    "1) 全程只有一个人物出镜，不出现第二人、不出现第二张脸。\n"
                    "3) 必须包含3个“可爱又搞笑”的道歉梗\n"
                    "4) 氛围：轻松搞笑但情感真诚。\n"
                    "5) 镜头语言要简单：以中景/中近景为主，不要快速切换。\n"
                    "6) 如果提供了参考图：强调同一张脸、同一发型、同一服装风格。\n"
                    "7) 姿态要突出认错态度。\n"
                    "8) 用中文输出，格式严格为：\n"
                    "【错误点】一句话说明做错了什么（具体到一件小事）\n"
                    "【分镜】按秒写 0-2s / 2-5s / 5-8s...（覆盖到整个时长）\n"
                    "【搞笑梗】列出你使用的梗）\n"
                    "【道歉方式】一句话总结道歉方式（搞笑）\n"
                    "【镜头】(可选，1-2句)\n"
                )}
            ],
            temperature=0.7,
        )
        content = response.choices[0].message.content
        content = (content or "").strip()
        if not content:
            print("✗ GPT 返回为空")
            return None

        print("✓ GPT 生成成功！脚本如下：\n")
        print(content)
        return content

    except RateLimitError:
        print("✗ GPT 调用频率/额度超出")
        return None
    except OpenAIError as e:
        print(f"✗ GPT 调用失败：{e}")
        return None
    except Exception as e:
        print(f"✗ GPT 发生未知错误：{e}")
        return None


def build_identity_lock_prompt(script_text: str):
    """
    给脚本加“主人公一致性”约束，防止跑脸/换装。
    """
    lock = (
        "\n\n【一致性约束】\n"
        "1) Photorealistic, live-action look. NOT sketch/illustration/cartoon.\n"
        "2) 主人公在全片中保持同一张脸、同一发型、同一服装风格，不要换人。\n"
        "3) 镜头以中景为主，避免极近特写导致脸部漂移。\n"
        "4) 画面为真实摄影质感：自然光照、真实阴影、真实皮肤纹理、正常景深与镜头呼吸。\n"
        "5) 动作幅度不要过于夸张，保持自然流畅。\n"
        "6) No text, no watermark.\n"
    )
    return (script_text or "").strip() + lock


def create_video_with_jimeng(prompt: str, seconds: int, size: str, image_path: str | None):
    """替换原 sora-2：调用即梦 3.0 Pro SubmitTask，返回 task_id"""
    print("\n=== 步骤2: 使用 即梦 3.0 Pro 创建视频 ===")

    if not prompt or not prompt.strip():
        print("✗ prompt 为空，无法创建视频")
        return None

    query = {"Action": "CVSync2AsyncSubmitTask", "Version": JIMENG_VERSION}
    url = f"{JIMENG_ENDPOINT}/?{_canonical_query_string(query)}"

    body: dict = {
        "req_key": JIMENG_REQ_KEY,
        "prompt": prompt,
        "seed": -1,
        "frames": seconds_to_frames(seconds),
        "aspect_ratio": infer_aspect_ratio(size),
    }

    if image_path:
        if not os.path.exists(image_path):
            print(f"✗ 参考图不存在：{image_path}")
            return None
        with open(image_path, "rb") as f:
            body["binary_data_base64"] = [base64.b64encode(f.read()).decode("utf-8")]

    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = volc_sign_request("POST", url, query, payload)

    r = requests.post(url, headers=headers, data=payload, timeout=120)
    if r.status_code != 200:
        print("HTTP", r.status_code)
        print("Resp text:", r.text[:2000])
        r.raise_for_status()

    data = r.json()
    # 业务成功码：code==10000
    if data.get("code") != 10000:
        raise RuntimeError(f"SubmitTask failed: {data}")

    task_id = (data.get("data") or {}).get("task_id")
    if not task_id:
        raise RuntimeError(f"SubmitTask missing task_id: {data}")
    print(f"[create] task_id={task_id}")
    return task_id



def wait_for_jimeng_completion(task_id: str, timeout_s: int = 1800, base_interval_s: float = 6.0) -> str:
    """轮询 CVSync2AsyncGetResult，返回 video_url（有效期 1 小时）"""
    print("\n=== 步骤3: 等待视频生成完成（即梦） ===")

    query = {"Action": "CVSync2AsyncGetResult", "Version": JIMENG_VERSION}
    url = f"{JIMENG_ENDPOINT}/?{_canonical_query_string(query)}"

    t0 = time.time()
    interval = base_interval_s
    last_status = None

    while True:
        body = {"req_key": JIMENG_REQ_KEY, "task_id": task_id}
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = volc_sign_request("POST", url, query, payload)

        r = requests.post(url, headers=headers, data=payload, timeout=120)
        if r.status_code != 200:
            print("HTTP", r.status_code)
            print("Resp text:", r.text[:2000])
            r.raise_for_status()

        data = r.json()
        code = data.get("code")
        d = data.get("data") or {}
        status = d.get("status")

        if status != last_status:
            print(f"[poll] task_id={task_id} status={status} code={code} msg={data.get('message')}")
            last_status = status

        # 文档建议：先判断 code==10000，再判断 status
        if code == 10000 and status == "done":
            video_url = d.get("video_url")
            if not video_url:
                raise RuntimeError(f"done but no video_url: {data}")
            print("✓ 视频生成完成！")
            return video_url

        if status in ("not_found", "expired"):
            raise RuntimeError(f"task {status}: {data}")

        if code != 10000 and status == "done":
            raise RuntimeError(f"task failed: {data}")

        if time.time() - t0 > timeout_s:
            raise TimeoutError(f"Timed out after {timeout_s}s waiting task_id={task_id}. last_status={status}")

        time.sleep(interval)
        interval = min(interval * 1.2, 15.0)


def download_video_from_url(video_url: str, output_path: str):
    print("\n=== 步骤4: 下载生成的视频 ===")
    with requests.get(video_url, stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(output_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)

    print(f"[ok] saved: {output_path}")
    print(f"保存路径: {os.path.abspath(output_path)}")
    return True


# ==================== 主函数 ====================

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=str, default="./person.jpg", help="主人公参考图路径（可选）")
    parser.add_argument("--no-image", action="store_true", help="不使用参考图")
    parser.add_argument("--seconds", type=int, default=5, choices=[5, 10], help="视频时长（即梦 3.0 Pro 仅支持 5/10）")
    parser.add_argument("--size", type=str, default="1280x720", help="视频分辨率，如 1280x720")
    parser.add_argument("--out", type=str, default=DEFAULT_OUTPUT, help="输出 mp4 文件名")
    parser.add_argument("--script-model", type=str, default="gpt-5.2", help="用于生成脚本的模型")
    parser.add_argument("--no-script", action="store_true", help="不调用 GPT 生成脚本（直接用 --prompt）")
    parser.add_argument("--prompt", type=str, default="", help="手写 prompt（配合 --no-script）")
    parser.add_argument("--timeout", type=int, default=1800, help="等待视频完成的超时时间（秒）")
    args = parser.parse_args()

    print("=" * 60)
    print("        视频生成流程开始（最终可运行版）")
    print("=" * 60)

    # GPT client（可选）：只影响脚本生成，不影响即梦视频生成
    client = None
    if not args.no_script:
        client = create_openai_client()
        print("✓ GPT 客户端创建成功")
    else:
        print("✓ 跳过 GPT 客户端（--no-script）")

    # 参考图
    image_path = None
    if not args.no_image:
        if os.path.exists(args.image):
            image_path = args.image
        else:
            print(f"⚠️ 未找到参考图：{args.image}，将不使用参考图（主人公一致性可能变差）")

    # 脚本/提示词
    if args.no_script:
        prompt = args.prompt.strip()
        if not prompt:
            raise RuntimeError("你选择了 --no-script，但没有提供 --prompt")
    else:
        script = generate_content_with_gpt(client, args.script_model, args.seconds)
        if not script:
            raise RuntimeError("脚本生成失败：请检查 key/额度/网络，或使用 --no-script + --prompt 手写")
        prompt = build_identity_lock_prompt(script)

    # 创建视频（即梦）
    task_id = create_video_with_jimeng(
        prompt=prompt,
        seconds=args.seconds,
        size=args.size,
        image_path=image_path,
    )
    if not task_id:
        raise RuntimeError("无法创建视频任务")

    # 等待完成并获取下载链接
    video_url = wait_for_jimeng_completion(task_id, timeout_s=args.timeout, base_interval_s=6.0)
    print(f"[done] task_id={task_id} video_url={video_url}")

    # 下载
    download_video_from_url(video_url, args.out)

    print("\n🎉 所有步骤完成！")
    print("=" * 60)

def generate_video_jimeng(
    prompt: str,
    image_path: str | None = None,
    seconds: int = 5,
    size: str = "1280x720",
    out_path: str = "jimeng_out.mp4",
    *,
    volc_ak: str | None = ...,
    volc_sk: str | None = ...,
    timeout_s: int = 1800,
) -> dict:
    """
    对外封装：输入 prompt + (可选)参考图 -> 生成视频 -> 下载到 out_path
    返回：{"task_id": ..., "video_url": ..., "output_path": ...}

    参数说明：
    - prompt: 即梦提示词（建议你外面已经拼好一致性约束）
    - image_path: 图生视频首帧（可选；传则 i2v，不传则 t2v）
    - seconds: 仅支持 5 或 10
    - size: 用于推断 aspect_ratio（例如 1280x720）
    - out_path: 保存 mp4 的路径
    - volc_ak/volc_sk: 建议调用方传入；不传则使用文件里全局 VOLC_AK/VOLC_SK
    """
    if not prompt or not prompt.strip():
        raise ValueError("prompt 不能为空")
    if seconds not in (5, 10):
        raise ValueError("seconds 仅支持 5 或 10（即梦 3.0 Pro）")

    # 允许调用方覆盖 AK/SK（更像库）
    global VOLC_AK, VOLC_SK
    if volc_ak:
        VOLC_AK = volc_ak
    if volc_sk:
        VOLC_SK = volc_sk
    if not VOLC_AK or not VOLC_SK:
        raise RuntimeError("缺少 VOLC_AK / VOLC_SK（请在代码里配置或调用时传入）")

    # 1) Submit
    task_id = create_video_with_jimeng(
        prompt=prompt,
        seconds=seconds,
        size=size,
        image_path=image_path,
    )
    if not task_id:
        raise RuntimeError("SubmitTask 失败，未返回 task_id")

    # 2) Poll result
    video_url = wait_for_jimeng_completion(
        task_id=task_id,
        timeout_s=timeout_s,
        base_interval_s=6.0,
    )

    # 3) Download
    download_video_from_url(video_url, out_path)

    return {
        "task_id": task_id,
        "video_url": video_url,
        "output_path": os.path.abspath(out_path),
    }

if __name__ == "__main__":

    main()