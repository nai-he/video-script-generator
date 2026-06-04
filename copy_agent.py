from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from typing import Any

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    import urllib.error
    import urllib.request
    HAS_REQUESTS = False


class CopyAgentError(RuntimeError):
    """Raised when the copywriting agent cannot complete a generation."""


DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4.1-mini"
DEFAULT_WIRE_API = "chat_completions"


@dataclass(frozen=True)
class GenerateOptions:
    seconds_per_segment: float = 5.0
    segment_count: int | None = None
    chars_per_second: float = 4.5
    platform: str = "抖音"
    style: str = "多个短动漫视频"
    tone: str = "清晰、有吸引力"
    audience: str = "普通观众"
    image_label_prefix: str = "图"
    image_start_index: int = 1
    tail_frame_prefix: str = "图finally"
    video_requirement: str = "生成无背景音乐的16：9视频。"


@dataclass(frozen=True)
class ApiConfig:
    base_url: str
    api_key: str
    model: str
    wire_api: str = DEFAULT_WIRE_API
    timeout: float = 60.0


def options_from_payload(payload: dict[str, Any]) -> GenerateOptions:
    seconds = _positive_float(payload.get("seconds_per_segment"), 5.0)
    chars_per_second = _positive_float(payload.get("chars_per_second"), 4.5)
    raw_count = payload.get("segment_count")
    segment_count = None
    if raw_count not in (None, ""):
        segment_count = max(1, int(float(raw_count)))

    return GenerateOptions(
        seconds_per_segment=seconds,
        segment_count=segment_count,
        chars_per_second=chars_per_second,
        platform=str(payload.get("platform") or "抖音").strip(),
        style=str(payload.get("style") or "多个短动漫视频").strip(),
        tone=str(payload.get("tone") or "清晰、有吸引力").strip(),
        audience=str(payload.get("audience") or "普通观众").strip(),
        image_label_prefix=str(payload.get("image_label_prefix") or "图").strip(),
        image_start_index=max(1, int(float(payload.get("image_start_index") or 1))),
        tail_frame_prefix=str(payload.get("tail_frame_prefix") or "图finally").strip(),
        video_requirement=str(payload.get("video_requirement") or "生成无背景音乐的16：9视频。").strip(),
    )


def api_config_from_payload(payload: dict[str, Any]) -> ApiConfig | None:
    base_url = str(payload.get("base_url") or os.getenv("OPENAI_BASE_URL") or DEFAULT_BASE_URL).strip()
    api_key = str(payload.get("api_key") or os.getenv("OPENAI_API_KEY") or "").strip()
    model = str(payload.get("model") or os.getenv("OPENAI_MODEL") or DEFAULT_MODEL).strip()
    wire_api = str(payload.get("wire_api") or os.getenv("OPENAI_WIRE_API") or DEFAULT_WIRE_API).strip()
    if not (base_url and api_key):
        return None
    return ApiConfig(base_url=base_url, api_key=api_key, model=model, wire_api=wire_api)


def generate_copy(
    source_text: str,
    options: GenerateOptions,
    api_config: ApiConfig | None = None,
    use_ai: bool = True,
) -> dict[str, Any]:
    clean_source = normalize_text(source_text)
    if not clean_source:
        raise CopyAgentError("请输入需要生成文案的原始文字。")

    # 如果用户勾选了 AI 润色但没有配置 API，直接报错
    if use_ai and not api_config:
        raise CopyAgentError("❌ AI 润色需要配置 API Key。\n\n请在 .env 文件中添加：\nOPENAI_BASE_URL=你的API地址\nOPENAI_API_KEY=你的密钥\nOPENAI_MODEL=模型名称\n\n然后重启服务器。")

    # 如果不使用 AI，返回本地脚本
    if not use_ai:
        draft = build_local_script(clean_source, options)
        return draft

    # 使用 AI 生成
    try:
        draft = build_local_script(clean_source, options)
        generated = call_openai_compatible(api_config, clean_source, options, draft)
        generated["mode"] = "ai"
        generated["source_text"] = clean_source
        generated["settings"] = _settings_dict(options)
        return generated
    except Exception as exc:
        # AI 失败时直接报错
        raise CopyAgentError(f"AI 生成失败：{str(exc)}")


def build_local_script(source_text: str, options: GenerateOptions) -> dict[str, Any]:
    clean_source = normalize_text(source_text)
    count = options.segment_count or estimate_segment_count(
        clean_source,
        options.seconds_per_segment,
        options.chars_per_second,
    )
    chunks = split_text_into_segments(clean_source, count)
    segments: list[dict[str, Any]] = []

    for index, chunk in enumerate(chunks, start=1):
        start = (index - 1) * options.seconds_per_segment
        end = index * options.seconds_per_segment
        copy = polish_local_line(chunk, index, len(chunks), options)
        visual = local_visual_hint(index, len(chunks), options)
        environment = local_environment_hint(index, len(chunks), options)
        audio = local_audio_hint(index, len(chunks))
        doubao_prompt = build_doubao_prompt(
            index=index,
            total=len(chunks),
            copy=copy,
            visual=visual,
            environment=environment,
            options=options,
        )
        segments.append(
            {
                "index": index,
                "start": format_time(start),
                "end": format_time(end),
                "duration_seconds": options.seconds_per_segment,
                "source": chunk,
                "copy": copy,
                "subtitle": compact_subtitle(copy),
                "visual": visual,
                "environment": environment,
                "audio": audio,
                "image_label": image_label_for_segment(index, options),
                "previous_tail_frame_label": previous_tail_frame_label(index, options),
                "output_tail_frame_label": tail_frame_label_for_segment(index, options),
                "continuity": continuity_hint(index, options),
                "doubao_prompt": doubao_prompt,
            }
        )

    return {
        "mode": "local",
        "source_text": clean_source,
        "settings": _settings_dict(options),
        "total_duration_seconds": round(len(segments) * options.seconds_per_segment, 2),
        "segments": segments,
        "full_script": "\n".join(item["copy"] for item in segments),
        "full_doubao_prompts": "\n\n".join(item["doubao_prompt"] for item in segments),
    }


def call_openai_compatible(
    config: ApiConfig,
    source_text: str,
    options: GenerateOptions,
    draft: dict[str, Any],
) -> dict[str, Any]:
    url = build_chat_completions_url(config.base_url)
    wire_api = normalize_wire_api(config.wire_api)
    payload = {
        "model": config.model,
        "temperature": 0.75,
        "messages": [
            {
                "role": "system",
                "content": (
                    "你是一个短视频剪辑文案和豆包视频提示词生成智能体。你必须输出严格 JSON，"
                    "不要 Markdown，不要代码块。你的任务是把用户给定文字改写成可剪辑的分段脚本，"
                    "并为每段生成适合豆包视频生成的提示词。"
                ),
            },
            {
                "role": "user",
                "content": build_prompt(source_text, options, draft),
            },
        ],
    }
    if wire_api == "responses":
        url = build_responses_url(config.base_url)
        payload = {
            "model": config.model,
            "temperature": 0.75,
            "instructions": payload["messages"][0]["content"],
            "input": payload["messages"][1]["content"],
        }

    # 使用 requests 库（更好的编码处理）
    if HAS_REQUESTS:
        try:
            response = requests.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {config.api_key}",
                    "Content-Type": "application/json",
                },
                timeout=config.timeout,
            )
            response.raise_for_status()
            data = response.json()
            content = extract_model_text(data, wire_api)
            parsed = extract_json_object(content)
            return normalize_ai_result(parsed, options)
        except requests.exceptions.HTTPError as exc:
            raise CopyAgentError(f"API HTTP {exc.response.status_code}: {exc.response.text[:300]}") from exc
        except requests.exceptions.RequestException as exc:
            raise CopyAgentError(f"API 连接失败: {str(exc)}") from exc
        except json.JSONDecodeError as exc:
            raise CopyAgentError(f"API 返回的不是有效 JSON: {str(exc)}") from exc

    # 降级使用 urllib（如果 requests 不可用）
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {config.api_key}",
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=config.timeout) as response:
            raw_response = response.read()
            response_text = raw_response.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="ignore")
        raise CopyAgentError(f"API HTTP {exc.code}: {details[:300]}") from exc
    except urllib.error.URLError as exc:
        raise CopyAgentError(f"API 连接失败: {exc.reason}") from exc

    data = json.loads(response_text)
    content = extract_model_text(data, wire_api)
    parsed = extract_json_object(content)
    return normalize_ai_result(parsed, options)


def build_prompt(source_text: str, options: GenerateOptions, draft: dict[str, Any]) -> str:
    schema = {
        "title": "一个适合短视频的标题",
        "summary": "一句话概括成片内容",
        "total_duration_seconds": len(draft["segments"]) * options.seconds_per_segment,
        "segments": [
            {
                "index": 1,
                "start": "00:00",
                "end": "00:05",
                "duration_seconds": options.seconds_per_segment,
                "source": "原文对应片段",
                "copy": "口播文案，适合直接配音",
                "subtitle": "更短的屏幕字幕",
                "visual": "画面/镜头建议",
                "environment": "重新描绘本段场景环境、光线、构图、人物位置",
                "audio": "无背景音乐，仅保留必要环境声或人物对白",
                "image_label": "图1",
                "previous_tail_frame_label": "",
                "output_tail_frame_label": "图finally1",
                "continuity": "与上一段尾帧的衔接说明",
                "doubao_prompt": "可直接复制给豆包的视频生成提示词，末尾单独一行写生成无背景音乐的16：9视频。",
            }
        ],
        "full_script": "把所有 copy 按顺序合并",
        "full_doubao_prompts": "把所有 doubao_prompt 按顺序合并，用空行分隔",
    }
    return (
        "请基于以下要求生成剪辑文案。\n\n"
        f"平台：{options.platform}\n"
        f"文案类型：{options.style}\n"
        f"语气：{options.tone}\n"
        f"目标观众：{options.audience}\n"
        f"每段时长：{options.seconds_per_segment} 秒\n"
        f"段数：{len(draft['segments'])} 段，必须保持这个段数\n\n"
        "豆包提示词规则：\n"
        f"1. 每段人物引用必须写成“{options.image_label_prefix}数字中的人物”，例如“{image_label_for_segment(1, options)}中的人物”。\n"
        f"2. 第 2 段开始必须引用上一段尾帧，例如“参考上一段尾帧{tail_frame_label_for_segment(1, options)}”。\n"
        f"3. 尾帧是上一段视频的结尾，要重新描绘环境、人物位置、光线、景别、构图，并说明哪些内容保持一致、哪些动作自然变化。\n"
        f"4. 每段都要声明本段结尾尾帧名称，例如“本段结尾尾帧命名为{tail_frame_label_for_segment(1, options)}”。\n"
        f"5. 每段 doubao_prompt 末尾必须单独一行写：{options.video_requirement}\n\n"
        "生成规则：\n"
        "1. 每段 copy 要适合口播，不要过长，能在对应秒数内念完。\n"
        "2. 第一段要有钩子，最后一段要有收束或行动引导。\n"
        "3. 保留原文核心事实，不要编造具体数据、人物、时间。\n"
        "4. subtitle 要比 copy 更短，适合屏幕显示。\n"
        "5. visual 要给剪辑师可执行的镜头建议。\n"
        "6. audio 不要建议背景音乐，只能写无背景音乐、环境声、对白、必要音效。\n"
        "7. 只输出 JSON，字段结构必须接近这个 schema：\n"
        f"{json.dumps(schema, ensure_ascii=False, indent=2)}\n\n"
        "原始文字：\n"
        f"{source_text}\n\n"
        "本地预拆分参考，模型可以润色但不要改变段数和时间码：\n"
        f"{json.dumps(draft['segments'], ensure_ascii=False, indent=2)}"
    )


def normalize_ai_result(result: dict[str, Any], options: GenerateOptions) -> dict[str, Any]:
    raw_segments = result.get("segments")
    if not isinstance(raw_segments, list) or not raw_segments:
        raise CopyAgentError("模型返回内容缺少 segments。")

    segments: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_segments, start=1):
        if not isinstance(raw, dict):
            raise CopyAgentError("模型返回的 segments 格式不正确。")
        start = (index - 1) * options.seconds_per_segment
        end = index * options.seconds_per_segment
        copy = str(raw.get("copy") or raw.get("text") or raw.get("subtitle") or "").strip()
        if not copy:
            raise CopyAgentError(f"第 {index} 段缺少 copy。")
        visual = str(raw.get("visual") or "根据口播内容匹配相关画面。").strip()
        environment = str(raw.get("environment") or local_environment_hint(index, len(raw_segments), options)).strip()
        audio = str(raw.get("audio") or "无背景音乐，仅保留必要环境声和人物对白。").strip()
        prompt = str(raw.get("doubao_prompt") or "").strip()
        if not prompt:
            prompt = build_doubao_prompt(
                index=index,
                total=len(raw_segments),
                copy=copy,
                visual=visual,
                environment=environment,
                options=options,
            )
        prompt = enforce_doubao_prompt_contract(
            prompt=prompt,
            index=index,
            total=len(raw_segments),
            copy=copy,
            visual=visual,
            environment=environment,
            options=options,
        )
        segments.append(
            {
                "index": index,
                "start": str(raw.get("start") or format_time(start)),
                "end": str(raw.get("end") or format_time(end)),
                "duration_seconds": _positive_float(
                    raw.get("duration_seconds"),
                    options.seconds_per_segment,
                ),
                "source": str(raw.get("source") or "").strip(),
                "copy": copy,
                "subtitle": str(raw.get("subtitle") or compact_subtitle(copy)).strip(),
                "visual": visual,
                "environment": environment,
                "audio": audio,
                "image_label": image_label_for_segment(index, options),
                "previous_tail_frame_label": previous_tail_frame_label(index, options),
                "output_tail_frame_label": tail_frame_label_for_segment(index, options),
                "continuity": str(raw.get("continuity") or continuity_hint(index, options)).strip(),
                "doubao_prompt": prompt,
            }
        )

    return {
        "title": str(result.get("title") or "剪辑文案").strip(),
        "summary": str(result.get("summary") or "").strip(),
        "total_duration_seconds": round(len(segments) * options.seconds_per_segment, 2),
        "segments": segments,
        "full_script": str(result.get("full_script") or "\n".join(s["copy"] for s in segments)).strip(),
        "full_doubao_prompts": "\n\n".join(s["doubao_prompt"] for s in segments).strip(),
    }


def normalize_text(text: str) -> str:
    text = str(text or "").replace("\u3000", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def estimate_segment_count(text: str, seconds_per_segment: float, chars_per_second: float) -> int:
    readable_chars = max(1, len(re.sub(r"\s+", "", text)))
    chars_per_segment = max(1, int(seconds_per_segment * chars_per_second))
    return max(1, math.ceil(readable_chars / chars_per_segment))


def split_text_into_segments(text: str, count: int) -> list[str]:
    count = max(1, count)
    if count == 1:
        return [text]

    sentences = split_sentences(text)
    if len(sentences) >= count:
        return split_sentences_balanced(sentences, count)
    return expand_sentences_to_count(sentences, count)


def split_sentences(text: str) -> list[str]:
    matches = re.findall(r"[^。！？!?；;\n]+[。！？!?；;]?", text)
    sentences = [item.strip() for item in matches if item.strip()]
    return sentences or [text]


def split_sentences_balanced(sentences: list[str], count: int) -> list[str]:
    total = sum(visible_length(item) for item in sentences)
    target = max(1, math.ceil(total / count))
    chunks: list[str] = []
    current: list[str] = []
    current_length = 0

    for sentence_index, sentence in enumerate(sentences):
        remaining_sentences = len(sentences) - sentence_index
        remaining_chunks = count - len(chunks)
        should_cut = (
            current
            and current_length + visible_length(sentence) > target
            and remaining_sentences >= remaining_chunks
        )
        if should_cut:
            chunks.append("".join(current).strip())
            current = []
            current_length = 0
        current.append(sentence)
        current_length += visible_length(sentence)

    if current:
        chunks.append("".join(current).strip())

    while len(chunks) < count:
        longest_index = max(range(len(chunks)), key=lambda idx: visible_length(chunks[idx]))
        first, second = split_one_chunk(chunks[longest_index])
        chunks[longest_index : longest_index + 1] = [first, second]

    return chunks[:count]


def expand_sentences_to_count(sentences: list[str], count: int) -> list[str]:
    chunks = [sentence.strip() for sentence in sentences if sentence.strip()]
    if not chunks:
        return []

    while len(chunks) < count:
        longest_index = max(range(len(chunks)), key=lambda idx: visible_length(chunks[idx]))
        first, second = split_one_chunk(chunks[longest_index])
        if first == chunks[longest_index] and second == chunks[longest_index]:
            break
        chunks[longest_index : longest_index + 1] = [first, second]

    if len(chunks) < count:
        fallback = split_by_character_count("".join(chunks), count)
        return fallback

    return chunks[:count]


def split_by_character_count(text: str, count: int) -> list[str]:
    compact = normalize_text(text)
    size = max(1, math.ceil(len(compact) / count))
    chunks = [compact[index : index + size].strip() for index in range(0, len(compact), size)]
    while len(chunks) < count:
        chunks.append("")
    return [chunk for chunk in chunks[:count] if chunk]


def split_one_chunk(chunk: str) -> tuple[str, str]:
    midpoint = max(1, len(chunk) // 2)
    punctuation_positions = [match.end() for match in re.finditer(r"[，,、 ]", chunk)]
    if punctuation_positions:
        midpoint = min(punctuation_positions, key=lambda pos: abs(pos - midpoint))
    first = chunk[:midpoint].strip(" ，,、")
    second = chunk[midpoint:].strip(" ，,、")
    return first or chunk, second or chunk


def visible_length(text: str) -> int:
    return len(re.sub(r"\s+", "", text))


def polish_local_line(chunk: str, index: int, total: int, options: GenerateOptions) -> str:
    chunk = chunk.strip()
    if index == 1 and total > 1:
        return f"先抓住重点：{chunk}"
    if index == total and total > 1:
        return f"最后记住这一点：{chunk}"
    return chunk


def compact_subtitle(copy: str, limit: int = 28) -> str:
    clean = re.sub(r"\s+", "", copy)
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1] + "…"


def local_visual_hint(index: int, total: int, options: GenerateOptions) -> str:
    if index == 1:
        return "开场用强信息画面或关键词大字，快速建立观看理由。"
    if index == total:
        return "收尾给结论画面，叠加重点字幕或行动提示。"
    if index % 2 == 0:
        return "切换到例子、数据、对比图或过程画面，避免单一口播。"
    return "使用近景口播搭配关键词字幕，保持节奏推进。"


def local_environment_hint(index: int, total: int, options: GenerateOptions) -> str:
    if index == 1:
        return "重新描绘开场环境：主体人物所在空间、背景元素、光线方向、画面比例、景别和构图都要写清楚。"
    previous_label = previous_tail_frame_label(index, options)
    return (
        f"重新描绘{previous_label}尾帧中的环境：人物位置、服装外观、背景陈设、光线、景别、构图需要与上一段结尾自然一致，"
        "再根据本段内容调整动作和镜头。"
    )


def local_audio_hint(index: int, total: int) -> str:
    if index == 1:
        return "无背景音乐，可保留人物对白和轻微环境声。"
    if index == total:
        return "无背景音乐，最后半秒保留自然停顿或环境声。"
    return "无背景音乐，段落切换处只使用必要环境声或动作声。"


def image_label_for_segment(index: int, options: GenerateOptions) -> str:
    return f"{options.image_label_prefix}{options.image_start_index + index - 1}"


def tail_frame_label_for_segment(index: int, options: GenerateOptions) -> str:
    return f"{options.tail_frame_prefix}{index}"


def previous_tail_frame_label(index: int, options: GenerateOptions) -> str:
    if index <= 1:
        return ""
    return tail_frame_label_for_segment(index - 1, options)


def continuity_hint(index: int, options: GenerateOptions) -> str:
    if index <= 1:
        return "本段为开场，不引用上一段尾帧；需要完整描绘人物、环境、光线、景别和构图。"
    previous_label = previous_tail_frame_label(index, options)
    return (
        f"参考上一段尾帧{previous_label}，它是上一段视频的结尾；本段开头要承接这个画面，"
        "重新描绘环境和人物状态，保持一致处明确写出，变化处要自然过渡。"
    )


def build_doubao_prompt(
    index: int,
    total: int,
    copy: str,
    visual: str,
    environment: str,
    options: GenerateOptions,
) -> str:
    image_label = image_label_for_segment(index, options)
    output_tail_label = tail_frame_label_for_segment(index, options)
    lines = [
        f"{image_label}中的人物：{copy}",
        f"场景环境：{environment}",
        f"动作与镜头：{visual}",
        f"衔接要求：{continuity_hint(index, options)}",
        f"本段结尾尾帧命名为{output_tail_label}，作为下一段视频的衔接参考。",
    ]
    return ensure_prompt_requirement("\n".join(lines), options.video_requirement)


def enforce_doubao_prompt_contract(
    prompt: str,
    index: int,
    total: int,
    copy: str,
    visual: str,
    environment: str,
    options: GenerateOptions,
) -> str:
    prompt = prompt.strip()
    image_label = image_label_for_segment(index, options)
    output_tail_label = tail_frame_label_for_segment(index, options)
    previous_tail_label = previous_tail_frame_label(index, options)
    lines = [line.rstrip() for line in prompt.splitlines() if line.strip()]

    if f"{image_label}中的人物" not in prompt:
        lines.insert(0, f"{image_label}中的人物：{copy}")
    if "场景环境：" not in prompt:
        lines.append(f"场景环境：{environment}")
    if "动作与镜头：" not in prompt:
        lines.append(f"动作与镜头：{visual}")
    if previous_tail_label and previous_tail_label not in prompt:
        lines.append(f"衔接要求：{continuity_hint(index, options)}")
    if output_tail_label not in prompt:
        lines.append(f"本段结尾尾帧命名为{output_tail_label}，作为下一段视频的衔接参考。")

    return ensure_prompt_requirement("\n".join(lines), options.video_requirement)


def ensure_prompt_requirement(prompt: str, requirement: str) -> str:
    prompt = prompt.strip()
    requirement = requirement.strip()
    if not requirement:
        return prompt
    lines = [line.rstrip() for line in prompt.splitlines() if line.strip()]
    while lines and lines[-1] == requirement:
        lines.pop()
    lines.append(requirement)
    return "\n".join(lines)


def build_chat_completions_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if not cleaned:
        raise CopyAgentError("Base URL 不能为空。")
    if cleaned.endswith("/chat/completions"):
        return cleaned
    if cleaned.endswith("/v1"):
        return f"{cleaned}/chat/completions"
    return f"{cleaned}/v1/chat/completions"


def build_responses_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if not cleaned:
        raise CopyAgentError("Base URL 不能为空。")
    if cleaned.endswith("/responses"):
        return cleaned
    if cleaned.endswith("/v1"):
        return f"{cleaned}/responses"
    return f"{cleaned}/v1/responses"


def normalize_wire_api(value: str) -> str:
    cleaned = value.strip().lower().replace("-", "_")
    if cleaned in ("responses", "response"):
        return "responses"
    return "chat_completions"


def extract_model_text(data: dict[str, Any], wire_api: str) -> str:
    if wire_api == "responses":
        output_text = data.get("output_text")
        if isinstance(output_text, str) and output_text.strip():
            return output_text

        chunks: list[str] = []
        for item in data.get("output", []):
            if not isinstance(item, dict):
                continue
            for content in item.get("content", []):
                if not isinstance(content, dict):
                    continue
                text = content.get("text")
                if isinstance(text, str):
                    chunks.append(text)
        if chunks:
            return "\n".join(chunks)
        raise CopyAgentError("模型没有返回可解析的文本。")

    return data["choices"][0]["message"]["content"]


def extract_json_object(content: str) -> dict[str, Any]:
    cleaned = content.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise CopyAgentError("模型没有返回可解析的 JSON。")
    return json.loads(cleaned[start : end + 1])


def format_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    minutes = int(seconds // 60)
    remaining = seconds - minutes * 60
    if remaining.is_integer():
        return f"{minutes:02d}:{int(remaining):02d}"
    return f"{minutes:02d}:{remaining:05.2f}"


def _positive_float(value: Any, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number <= 0:
        return default
    return number


def _settings_dict(options: GenerateOptions) -> dict[str, Any]:
    return {
        "seconds_per_segment": options.seconds_per_segment,
        "segment_count": options.segment_count,
        "chars_per_second": options.chars_per_second,
        "platform": options.platform,
        "style": options.style,
        "tone": options.tone,
        "audience": options.audience,
        "image_label_prefix": options.image_label_prefix,
        "image_start_index": options.image_start_index,
        "tail_frame_prefix": options.tail_frame_prefix,
        "video_requirement": options.video_requirement,
    }
