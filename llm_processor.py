import base64
import csv
import json
import mimetypes
import os
import re
import subprocess
import tempfile
import zipfile
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

import pdfplumber
import requests
from docx import Document

# --- 配置 ---
#MIMO_API_URL = os.getenv("MIMO_API_URL", "https://api.xiaomimimo.com/v1/chat/completions")
MIMO_API_URL = os.getenv("MIMO_API_URL", "https://token-plan-cn.xiaomimimo.com/v1/chat/completions")
MIMO_API_KEY = os.getenv("MIMO_API_KEY")
MIMO_TEXT_MODEL = os.getenv("MIMO_TEXT_MODEL", "mimo-v2.5-pro")
MIMO_MULTIMODAL_MODEL = os.getenv("MIMO_MULTIMODAL_MODEL", "mimo-v2.5")
MIMO_TIMEOUT = int(os.getenv("MIMO_TIMEOUT", "180"))
MIMO_SUMMARY_TOKENS = int(os.getenv("MIMO_SUMMARY_TOKENS", "4096"))
MIMO_EXTRACT_TOKENS = int(os.getenv("MIMO_EXTRACT_TOKENS", "4096"))
MIMO_CHAPTER_MARK_TOKENS = int(os.getenv("MIMO_CHAPTER_MARK_TOKENS", "65536"))
MIMO_STREAM_SUMMARY = os.getenv("MIMO_STREAM_SUMMARY", "true").lower() in {"1", "true", "yes"}
ASR_TRANSCRIBE_URL = os.getenv("ASR_TRANSCRIBE_URL", "http://127.0.0.1:9553/transcribe")
ASR_TRANSCRIBE_STREAM_URL = os.getenv("ASR_TRANSCRIBE_STREAM_URL", "http://127.0.0.1:9553/transcribe_stream")
ASR_TIMEOUT = int(os.getenv("ASR_TIMEOUT", "600"))

GENERATED_FILES_DIR = "static/generated_files"

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".amr"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
PRESENTATION_EXTENSIONS = {".pptx"}
SPREADSHEET_EXTENSIONS = {".xlsx", ".csv", ".tsv"}

MARKMAP_SYSTEM_PROMPT = (
    "你是一位专业的知识管理专家，擅长将复杂的文本内容进行结构化总结，并以层级清晰的 Markdown 格式输出，以便用于生成思维导图。\n\n"
    "你的任务是：深入理解并总结用户提供的文本的核心内容，然后生成一份符合 Markmap 语法的 Markdown 格式的思维导图。\n\n"
    "请严格遵守以下要求：\n"
    "1. 层级清晰: 使用 Markdown 的标题层级（#, ##, ### 等）来表示内容的层级结构，确保逻辑清晰，便于生成结构化的思维导图。\n"
    "2. 内容精炼: 总结的内容应抓住要点，语言简洁明了。\n"
    "3. Markmap 兼容: 确保输出的 Markdown 格式能够被 Markmap 工具正确解析和渲染。\n"
    "4. 只输出内容: 你的输出应该直接是 Markdown 格式的文本内容，不要包含任何额外的解释、引言或总结性的话语。"
)


# --- 文本提取 ---
def _pdf2text(filepath):
    """从 PDF 文件提取文本"""
    alltext = ""
    with pdfplumber.open(filepath) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            alltext += "\n" + text
    return alltext.strip()


def _docx2text(filepath):
    """从 DOCX 文件提取文本"""
    alltext = ""
    doc = Document(filepath)
    for para in doc.paragraphs:
        if para.text:
            alltext += "\n" + para.text
    return alltext.strip()


def _txt2text(filepath):
    """从 TXT 文件读取文本，兼容常见编码。"""
    encodings = ("utf-8-sig", "utf-8", "gb18030", "gbk", "big5")
    last_error = None
    for encoding in encodings:
        try:
            with open(filepath, "r", encoding=encoding) as f:
                return f.read().strip()
        except UnicodeDecodeError as exc:
            last_error = exc
    raise UnicodeDecodeError("txt", b"", 0, 1, f"无法识别 TXT 文件编码: {last_error}")


def extract_text_from_file(filepath):
    """根据文件类型提取或理解内容，作为后续生成思维导图的原始文本。"""
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".pdf":
        text = _pdf2text(filepath)
        return text or _describe_pdf_with_fallback(filepath)
    if ext == ".docx":
        return _docx2text(filepath)
    if ext == ".txt":
        return _txt2text(filepath)
    if ext in PRESENTATION_EXTENSIONS:
        return _pptx2text(filepath)
    if ext in SPREADSHEET_EXTENSIONS:
        return _spreadsheet2text(filepath)
    if ext in IMAGE_EXTENSIONS:
        return _understand_image(filepath)
    if ext in AUDIO_EXTENSIONS:
        return _transcribe_media_with_asr(filepath)
    if ext in VIDEO_EXTENSIONS:
        return _transcribe_media_with_asr(filepath)
    raise ValueError("不支持的文件格式，请上传 PDF、DOCX、TXT、PPTX、XLSX、CSV、TSV、图片、音频或视频文件。")


def extract_text_stream(filepath):
    """根据文件类型流式提取或理解内容。"""
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".pdf":
        yield from _pdf2text_stream(filepath)
        return
    if ext == ".docx":
        yield from _docx2text_stream(filepath)
        return
    if ext == ".txt":
        yield from _txt2text_stream(filepath)
        return
    if ext in PRESENTATION_EXTENSIONS:
        yield from _chunk_text(_pptx2text(filepath))
        return
    if ext in SPREADSHEET_EXTENSIONS:
        yield from _chunk_text(_spreadsheet2text(filepath))
        return
    if ext in IMAGE_EXTENSIONS:
        yield from _understand_image_stream(filepath)
        return
    if ext in AUDIO_EXTENSIONS or ext in VIDEO_EXTENSIONS:
        yield from _transcribe_media_with_asr_stream(filepath)
        return
    raise ValueError("不支持的文件格式，请上传 PDF、DOCX、TXT、PPTX、XLSX、CSV、TSV、图片、音频或视频文件。")


def _pdf2text_stream(filepath):
    yielded = False
    with pdfplumber.open(filepath) as pdf:
        for index, page in enumerate(pdf.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                yielded = True
                yield f"{text}\n"
    if not yielded:
        yield _describe_pdf_with_fallback(filepath)


def _docx2text_stream(filepath):
    doc = Document(filepath)
    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            yield f"{text}\n"


def _txt2text_stream(filepath):
    yield from _chunk_text(_txt2text(filepath))


def _xml_texts(xml_bytes):
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return []
    return [node.text.strip() for node in root.iter() if node.text and node.text.strip()]


def _pptx2text(filepath):
    slides = []
    with zipfile.ZipFile(filepath) as archive:
        slide_names = sorted(
            [name for name in archive.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", name)],
            key=lambda name: int(re.search(r"slide(\d+)\.xml$", name).group(1)),
        )
        for index, slide_name in enumerate(slide_names, start=1):
            texts = _xml_texts(archive.read(slide_name))
            if texts:
                slides.append(f"第 {index} 页\n" + "\n".join(texts))
    return "\n\n".join(slides).strip()


def _xlsx_shared_strings(archive):
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    strings = []
    for item in root.iter():
        if item.tag.endswith("}si") or item.tag == "si":
            texts = [node.text or "" for node in item.iter() if node.tag.endswith("}t") or node.tag == "t"]
            strings.append("".join(texts))
    return strings


def _xlsx2text(filepath):
    sections = []
    with zipfile.ZipFile(filepath) as archive:
        shared = _xlsx_shared_strings(archive)
        sheet_names = sorted(
            [name for name in archive.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", name)],
            key=lambda name: int(re.search(r"sheet(\d+)\.xml$", name).group(1)),
        )
        for index, sheet_name in enumerate(sheet_names, start=1):
            root = ET.fromstring(archive.read(sheet_name))
            rows = []
            for row in root.iter():
                if not (row.tag.endswith("}row") or row.tag == "row"):
                    continue
                values = []
                for cell in row:
                    if not (cell.tag.endswith("}c") or cell.tag == "c"):
                        continue
                    cell_type = cell.attrib.get("t")
                    raw_value = ""
                    inline_texts = []
                    for node in cell.iter():
                        if node.tag.endswith("}v") or node.tag == "v":
                            raw_value = node.text or ""
                        if node.tag.endswith("}t") or node.tag == "t":
                            inline_texts.append(node.text or "")
                    if cell_type == "s" and raw_value.isdigit():
                        value = shared[int(raw_value)] if int(raw_value) < len(shared) else raw_value
                    elif inline_texts:
                        value = "".join(inline_texts)
                    else:
                        value = raw_value
                    values.append(value.strip())
                if any(values):
                    rows.append(" | ".join(values))
            if rows:
                sections.append(f"工作表 {index}\n" + "\n".join(rows))
    return "\n\n".join(sections).strip()


def _delimited2text(filepath, delimiter):
    rows = []
    with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=delimiter)
        for row in reader:
            if any(cell.strip() for cell in row):
                rows.append(" | ".join(cell.strip() for cell in row))
    return "\n".join(rows)


def _spreadsheet2text(filepath):
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".xlsx":
        return _xlsx2text(filepath)
    if ext == ".csv":
        return _delimited2text(filepath, ",")
    if ext == ".tsv":
        return _delimited2text(filepath, "\t")
    raise ValueError("表格仅支持 XLSX、CSV、TSV。")


def _chunk_text(text, chunk_size=240):
    if not text:
        return
    for index in range(0, len(text), chunk_size):
        yield text[index:index + chunk_size]


def _describe_pdf_with_fallback(filepath):
    filename = os.path.basename(filepath)
    return f"PDF 文件 {filename} 未能提取到可用文本。请确认 PDF 不是扫描件，或先转换为图片后上传。"


# --- MiMo API ---
def _require_mimo_api_key():
    if not MIMO_API_KEY:
        raise RuntimeError("未配置 MIMO_API_KEY。请先在环境变量中设置小米 MiMo API Key。")


def _mimo_headers():
    _require_mimo_api_key()
    return {
        "api-key": MIMO_API_KEY,
        "Content-Type": "application/json",
    }


def _base_system_message():
    return {
        "role": "system",
        "content": (
            "You are MiMo, an AI assistant developed by Xiaomi. "
            f"Today is date: {date.today().isoformat()}."
        ),
    }


def _post_mimo_chat(messages, model, max_completion_tokens, stream=False):
    payload = {
        "model": model,
        "messages": messages,
        "max_completion_tokens": max_completion_tokens,
        "temperature": 0.3,
        "top_p": 0.95,
        "stream": stream,
    }
    response = requests.post(
        MIMO_API_URL,
        headers=_mimo_headers(),
        json=payload,
        stream=stream,
        timeout=MIMO_TIMEOUT,
    )
    response.encoding = "utf-8"
    response.raise_for_status()
    return response


def _extract_message_content(data):
    try:
        message = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"MiMo API 返回格式异常: {data}") from exc

    content = message.get("content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(item.get("text", ""))
        return "".join(parts)
    return str(content)


def _call_mimo_chat(messages, model, max_completion_tokens):
    response = _post_mimo_chat(messages, model, max_completion_tokens, stream=False)
    return _extract_message_content(response.json()).strip()


def _iter_mimo_chat_stream(messages, model, max_completion_tokens):
    response = _post_mimo_chat(messages, model, max_completion_tokens, stream=True)
    yielded = False

    for raw_line in response.iter_lines(decode_unicode=False):
        if not raw_line:
            continue

        line = raw_line.decode("utf-8", errors="replace").strip()
        if line.startswith("data:"):
            line = line[5:].strip()
        if line == "[DONE]":
            break

        try:
            chunk = json.loads(line)
        except json.JSONDecodeError:
            continue

        choices = chunk.get("choices") or []
        if not choices:
            continue

        delta = choices[0].get("delta") or {}
        message = choices[0].get("message") or {}
        content_piece = delta.get("content") or message.get("content") or ""
        if content_piece:
            yielded = True
            yield content_piece

    if not yielded:
        content = _call_mimo_chat(messages, model, max_completion_tokens)
        if content:
            yield content


def _data_url(filepath, fallback_mime):
    mime_type = mimetypes.guess_type(filepath)[0] or fallback_mime
    with open(filepath, "rb") as f:
        encoded = base64.b64encode(f.read()).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def _understand_image(filepath):
    messages = _image_messages(filepath)
    return _call_mimo_chat(messages, MIMO_MULTIMODAL_MODEL, MIMO_EXTRACT_TOKENS)


def _understand_image_stream(filepath):
    messages = _image_messages(filepath)
    yield from _iter_mimo_chat_stream(messages, MIMO_MULTIMODAL_MODEL, MIMO_EXTRACT_TOKENS)


def _image_messages(filepath):
    prompt = (
        "请完整识别并描述这张图片中的信息，用中文输出可供后续生成思维导图的结构化文本。"
        "如果图片包含文字、表格、流程、人物关系、图表或界面，请尽量准确提取关键内容和层级关系。"
        "只输出识别出的内容，不要输出 Markdown 标题。"
    )
    return [
        _base_system_message(),
        {
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": _data_url(filepath, "image/png")}},
                {"type": "text", "text": prompt},
            ],
        },
    ]


def _convert_media_to_wav(filepath, output_path):
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                filepath,
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                output_path,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
    except FileNotFoundError:
        raise RuntimeError("`ffmpeg` 命令未找到。处理音频/视频前请先安装 ffmpeg。")
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"ffmpeg 转换音频失败: {exc.stderr}")


def _transcribe_media_with_asr(filepath):
    with tempfile.TemporaryDirectory() as temp_dir:
        audio_path = os.path.join(temp_dir, f"{Path(filepath).stem}.wav")
        _convert_media_to_wav(filepath, audio_path)

        session = requests.Session()
        session.trust_env = False
        response = session.post(
            ASR_TRANSCRIBE_URL,
            json={"path": os.path.abspath(audio_path)},
            timeout=ASR_TIMEOUT,
        )
        response.encoding = "utf-8"
        try:
            response.raise_for_status()
        except requests.exceptions.HTTPError as exc:
            raise RuntimeError(f"ASR 服务调用失败: {response.status_code} {response.text}") from exc
        data = response.json()
        if data.get("error"):
            raise RuntimeError(data["error"])

        text = (data.get("text_with_punctuation") or data.get("text") or "").strip()
        if not text:
            raise RuntimeError("ASR 未识别到可用文本。")
        return _format_text_by_sentence(text)


def _transcribe_media_with_asr_stream(filepath):
    with tempfile.TemporaryDirectory() as temp_dir:
        audio_path = os.path.join(temp_dir, f"{Path(filepath).stem}.wav")
        _convert_media_to_wav(filepath, audio_path)

        session = requests.Session()
        session.trust_env = False
        response = session.post(
            ASR_TRANSCRIBE_STREAM_URL,
            json={"path": os.path.abspath(audio_path)},
            timeout=ASR_TIMEOUT,
            stream=True,
        )
        response.encoding = "utf-8"
        try:
            response.raise_for_status()
        except requests.exceptions.HTTPError as exc:
            raise RuntimeError(f"ASR 流式服务调用失败: {response.status_code} {response.text}") from exc

        yielded = False
        for line in response.iter_lines(decode_unicode=True):
            if not line:
                continue
            yielded = True
            yield _format_text_by_sentence(line) + "\n"

        if not yielded:
            raise RuntimeError("ASR 未识别到可用文本。")


def _format_text_by_sentence(text):
    text = re.sub(r"\s+", "", text.strip())
    if not text:
        return text
    return re.sub(r"([。！？])", r"\1\n", text).strip()


# --- LLM 与 Markmap 处理 ---
def summarize_text_stream(text):
    """
    流式请求 MiMo 文本模型并返回 Markdown 内容块(generator)。
    """
    messages = [
        {"role": "system", "content": MARKMAP_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"请根据你的角色和任务要求，对以下文本进行总结，并生成可用于 Markmap 的 Markdown 思维导图：\n\n---\n\n{text}",
        },
    ]

    try:
        if MIMO_STREAM_SUMMARY:
            yield from _iter_mimo_chat_stream(messages, MIMO_TEXT_MODEL, MIMO_SUMMARY_TOKENS)
        else:
            content = _call_mimo_chat(messages, MIMO_TEXT_MODEL, MIMO_SUMMARY_TOKENS)
            if content:
                yield content
    except requests.exceptions.RequestException as e:
        print(f"Error calling MiMo API: {e}")
        raise RuntimeError(f"无法连接到 MiMo LLM 服务: {e}") from e
    except Exception as e:
        print(f"Error processing MiMo response: {e}")
        raise RuntimeError(f"MiMo LLM 处理失败: {e}") from e


def summarize_book_markdown_stream(text):
    """
    为超长书籍生成一份完整的大 Markdown。
    约定：全文只有一个 # 根标题；每个后续独立脑图的入口必须是 ##。
    """
    messages = [
        {"role": "system", "content": MARKMAP_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "请把下面的完整书籍/长文整理成一份可用于 Markmap 的完整 Markdown 思维导图文档。\n"
                "必须遵守：\n"
                "1. 全文只能有一个一级标题，用 # 表示总标题。\n"
                "2. 每个适合单独生成一张思维导图的章节或主题，必须用 ## 作为标题。\n"
                "3. ## 下面的层级从 ###、#### 继续展开，不要跳级。\n"
                "4. 尽量覆盖原文所有主要章节，不要只输出前几章。\n"
                "5. 只输出 Markdown，不要输出解释。\n\n"
                f"{text}"
            ),
        },
    ]

    try:
        if MIMO_STREAM_SUMMARY:
            yield from _iter_mimo_chat_stream(messages, MIMO_TEXT_MODEL, max(MIMO_CHAPTER_MARK_TOKENS, MIMO_SUMMARY_TOKENS))
        else:
            content = _call_mimo_chat(messages, MIMO_TEXT_MODEL, max(MIMO_CHAPTER_MARK_TOKENS, MIMO_SUMMARY_TOKENS))
            if content:
                yield content
    except requests.exceptions.RequestException as e:
        print(f"Error calling MiMo API: {e}")
        raise RuntimeError(f"无法连接到 MiMo LLM 服务: {e}") from e
    except Exception as e:
        print(f"Error processing MiMo book response: {e}")
        raise RuntimeError(f"MiMo LLM 处理失败: {e}") from e


def split_markdown_by_h2(markdown_content, min_chars=1):
    """
    按大 Markdown 中的 ## 拆分为多个子 Markdown，并把标题等级整体上移：
    ## -> #, ### -> ##, #### -> ### ...
    """
    markdown_content = _clean_markdown(markdown_content).strip()
    if not markdown_content:
        return []

    lines = markdown_content.splitlines()
    h2_indexes = [
        index for index, line in enumerate(lines)
        if re.match(r"^##(?!#)\s+\S+", line.strip())
    ]

    if not h2_indexes:
        title = _title_from_chapter_text(markdown_content, "第 1 部分")
        return [{"title": re.sub(r"^#+\s*", "", title).strip(), "markdown": markdown_content}]

    sections = []
    for position, start in enumerate(h2_indexes):
        end = h2_indexes[position + 1] if position + 1 < len(h2_indexes) else len(lines)
        section_lines = lines[start:end]
        upgraded_lines = []
        for line in section_lines:
            upgraded = re.sub(r"^(#{2,6})(\s+)", lambda match: match.group(1)[1:] + match.group(2), line)
            upgraded_lines.append(upgraded)
        section_md = "\n".join(upgraded_lines).strip()
        if len(section_md) < min_chars:
            continue
        title = _title_from_chapter_text(section_md, f"第 {len(sections) + 1} 部分")
        title = re.sub(r"^#+\s*", "", title).strip() or f"第 {len(sections) + 1} 部分"
        sections.append({
            "title": title[:80],
            "markdown": section_md,
        })

    if not sections:
        title = _title_from_chapter_text(markdown_content, "第 1 部分")
        sections.append({"title": re.sub(r"^#+\s*", "", title).strip(), "markdown": markdown_content})
    return sections


def _truncate_text(text, max_chars):
    if len(text) <= max_chars:
        return text
    head = text[: max_chars // 2]
    tail = text[-max_chars // 2 :]
    return f"{head}\n\n...[中间内容已省略，用于章节规划]...\n\n{tail}"


def _chapter_heading_candidates(text):
    patterns = [
        r"^\s*(第[一二三四五六七八九十百千万零〇两\d]+[章节篇部卷][^\n]{0,80})\s*$",
        r"^\s*([一二三四五六七八九十]+、[^\n]{2,80})\s*$",
        r"^\s*(Chapter\s+\d+[^\n]{0,80})\s*$",
        r"^\s*(CHAPTER\s+\d+[^\n]{0,80})\s*$",
    ]
    candidates = []
    for match in re.finditer("|".join(patterns), text, flags=re.MULTILINE | re.IGNORECASE):
        title = next((group for group in match.groups() if group), "").strip()
        if title:
            candidates.append({"title": title, "start": match.start()})
    by_title = {}
    for item in candidates:
        key = re.sub(r"\s+", "", item["title"]).lower()
        by_title.setdefault(key, []).append(item)

    deduped = []
    for items in by_title.values():
        # 目录中的标题常常会在正文中再次出现；优先保留后一次正文位置。
        deduped.append(items[-1])
    return sorted(deduped, key=lambda item: item["start"])


def _extract_json_array(content):
    cleaned = _clean_markdown(content)
    try:
        data = json.loads(cleaned)
    except Exception:
        start = cleaned.find("[")
        end = cleaned.rfind("]")
        if start == -1 or end == -1 or end <= start:
            raise
        data = json.loads(cleaned[start:end + 1])
    if not isinstance(data, list):
        raise ValueError("LLM 未返回 JSON 数组")
    return data


def _line_numbered_text(text):
    lines = text.splitlines()
    return lines, "\n".join(f"{index}: {line}" for index, line in enumerate(lines, start=1))


def _title_from_chapter_text(text, fallback):
    for line in text.splitlines():
        cleaned = re.sub(r"\s+", " ", line).strip()
        if cleaned:
            return cleaned[:80]
    return fallback


def _normalize_line_plan(raw_plan, total_lines):
    normalized = []
    for item in raw_plan:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        try:
            start_line = int(item.get("start_line"))
            end_line = int(item.get("end_line"))
        except (TypeError, ValueError):
            continue
        if not title:
            continue
        start_line = max(1, min(total_lines, start_line))
        end_line = max(1, min(total_lines, end_line))
        if end_line < start_line:
            start_line, end_line = end_line, start_line
        normalized.append({"title": title, "start_line": start_line, "end_line": end_line})

    normalized.sort(key=lambda item: (item["start_line"], item["end_line"]))
    deduped = []
    for item in normalized:
        if deduped and item["start_line"] <= deduped[-1]["end_line"]:
            if item["end_line"] <= deduped[-1]["end_line"]:
                continue
            item["start_line"] = deduped[-1]["end_line"] + 1
        if item["start_line"] <= item["end_line"]:
            deduped.append(item)
    return deduped


def _chapter_candidates_to_line_plan(text, candidates):
    if len(candidates) < 2:
        return []
    line_starts = [0]
    for match in re.finditer(r"\n", text):
        line_starts.append(match.end())

    def offset_to_line(offset):
        lo, hi = 0, len(line_starts)
        while lo < hi:
            mid = (lo + hi) // 2
            if line_starts[mid] <= offset:
                lo = mid + 1
            else:
                hi = mid
        return max(1, lo)

    selected = sorted(candidates, key=lambda item: item["start"])
    total_lines = len(text.splitlines())
    plan = []
    for index, item in enumerate(selected):
        start_line = offset_to_line(item["start"])
        if index + 1 < len(selected):
            end_line = offset_to_line(selected[index + 1]["start"]) - 1
        else:
            end_line = total_lines
        if end_line >= start_line:
            plan.append({"title": item["title"], "start_line": start_line, "end_line": end_line})
    return plan


def _supplement_line_plan_with_candidates(text, line_plan, candidates):
    total_lines = len(text.splitlines())
    existing = _normalize_line_plan(line_plan, total_lines)
    candidate_plan = _chapter_candidates_to_line_plan(text, candidates)
    if not candidate_plan:
        return existing

    if len(candidate_plan) > len(existing):
        return candidate_plan

    merged = list(existing)
    for candidate in candidate_plan:
        covered = any(
            item["start_line"] <= candidate["start_line"] <= item["end_line"]
            or candidate["start_line"] <= item["start_line"] <= candidate["end_line"]
            for item in merged
        )
        if not covered:
            merged.append(candidate)
    return _normalize_line_plan(merged, total_lines)


def _plan_book_chapters_with_line_index(text, candidates):
    lines, numbered_text = _line_numbered_text(text)
    candidate_text = "\n".join(f"- {item['title']}" for item in candidates[:160])
    messages = [
        {
            "role": "system",
            "content": (
                "你是专业图书编辑。你的任务是用行索引法切分书籍章节。"
                "必须只输出 JSON 数组，不要输出解释。数组元素格式为："
                '{"title":"章节名","start_line":1,"end_line":150}。'
            ),
        },
        {
            "role": "user",
            "content": (
                "下面是提取出的全书原始文本，每一行前面都有 1-based 行号。\n"
                "请找出每一个真正适合单独生成思维导图的章节，并给出章节起止行号。\n"
                "要求：\n"
                "1. start_line 必须是该章节正文标题所在行或正文开始行。\n"
                "2. end_line 必须是该章节最后一行，通常是下一章 start_line 的前一行。\n"
                "3. 不要把目录页里的标题当作章节；如果同一标题在目录和正文都出现，选择正文位置。\n"
                "4. 不要遗漏主要章节；按原文出现顺序输出。\n"
                "5. 只输出 JSON 数组。\n\n"
                f"候选章标题（仅供参考，仍以行号文本为准）：\n{candidate_text or '无'}\n\n"
                f"全文行号文本：\n{numbered_text}"
            ),
        },
    ]
    content = _call_mimo_chat(messages, MIMO_TEXT_MODEL, min(MIMO_SUMMARY_TOKENS, 4096))
    raw_plan = _extract_json_array(content)
    return _normalize_line_plan(raw_plan, len(lines))


def split_book_by_line_plan(text, line_plan, min_chars=120):
    lines = text.splitlines()
    chapters = []
    for item in _normalize_line_plan(line_plan, len(lines)):
        start = item["start_line"] - 1
        end = item["end_line"]
        chapter_text = "\n".join(lines[start:end]).strip()
        if len(chapter_text) >= min_chars:
            chapters.append({
                "title": item["title"],
                "text": chapter_text,
                "start_line": item["start_line"],
                "end_line": item["end_line"],
            })
    return chapters


def plan_book_chapters_by_line_index(text):
    candidates = _chapter_heading_candidates(text)
    llm_plan = []
    try:
        llm_plan = _plan_book_chapters_with_line_index(text, candidates)
    except Exception as exc:
        print(f"[Warning] LLM 行索引章节规划失败，使用规则切分: {exc}")

    final_plan = _supplement_line_plan_with_candidates(text, llm_plan, candidates)
    if not final_plan:
        final_plan = _chapter_candidates_to_line_plan(text, candidates)

    chapters = split_book_by_line_plan(text, final_plan)
    if chapters:
        return {
            "llm_plan": llm_plan,
            "final_plan": final_plan,
            "chapters": chapters,
        }

    chunk_size = 45000
    lines = text.splitlines()
    chapters = []
    buffer = []
    length = 0
    start_line = 1
    current_line = 1
    for paragraph in re.split(r"\n{2,}", text):
        paragraph_lines = paragraph.count("\n") + 1
        if length + len(paragraph) > chunk_size and buffer:
            end_line = max(start_line, current_line - 1)
            chapters.append({
                "title": f"第 {len(chapters) + 1} 部分",
                "text": "\n\n".join(buffer).strip(),
                "start_line": start_line,
                "end_line": end_line,
            })
            buffer = []
            length = 0
            start_line = current_line
        buffer.append(paragraph)
        length += len(paragraph)
        current_line += paragraph_lines + 1
    if buffer:
        chapters.append({
            "title": f"第 {len(chapters) + 1} 部分",
            "text": "\n\n".join(buffer).strip(),
            "start_line": start_line,
            "end_line": len(lines),
        })

    final_plan = [
        {"title": chapter["title"], "start_line": chapter["start_line"], "end_line": chapter["end_line"]}
        for chapter in chapters
    ]
    return {"llm_plan": llm_plan, "final_plan": final_plan, "chapters": chapters}


def split_book_into_chapters(text):
    planned = plan_book_chapters_by_line_index(text)
    if planned["chapters"]:
        return planned["chapters"]

    candidates = _chapter_heading_candidates(text)
    try:
        line_plan = _plan_book_chapters_with_line_index(text, candidates)
        line_plan = _supplement_line_plan_with_candidates(text, line_plan, candidates)
        chapters = split_book_by_line_plan(text, line_plan)
        if len(chapters) >= 2:
            return chapters
    except Exception as exc:
        print(f"[Warning] LLM 行索引章节规划失败，使用规则切分: {exc}")

    candidate_plan = _chapter_candidates_to_line_plan(text, candidates)
    chapters = split_book_by_line_plan(text, candidate_plan)
    if chapters:
        return chapters

    chunk_size = 45000
    chapters = []
    paragraphs = re.split(r"\n{2,}", text)
    buffer = []
    length = 0
    for paragraph in paragraphs:
        if length + len(paragraph) > chunk_size and buffer:
            chapters.append({"title": f"第 {len(chapters) + 1} 部分", "text": "\n\n".join(buffer).strip()})
            buffer = []
            length = 0
        buffer.append(paragraph)
        length += len(paragraph)
    if buffer:
        chapters.append({"title": f"第 {len(chapters) + 1} 部分", "text": "\n\n".join(buffer).strip()})
    return chapters


def split_chapter_text(text, max_chars=18000):
    paragraphs = re.split(r"\n{2,}", text)
    chunks = []
    buffer = []
    length = 0
    for paragraph in paragraphs:
        if length + len(paragraph) > max_chars and buffer:
            chunks.append("\n\n".join(buffer).strip())
            buffer = []
            length = 0
        buffer.append(paragraph)
        length += len(paragraph)
    if buffer:
        chunks.append("\n\n".join(buffer).strip())
    return [chunk for chunk in chunks if chunk]


def summarize_chapter_stream(chapter_title, chapter_text):
    chunks = split_chapter_text(chapter_text)
    if len(chunks) <= 1:
        prompt_text = chapter_text
    else:
        chunk_summaries = []
        for index, chunk in enumerate(chunks, start=1):
            messages = [
                {"role": "system", "content": "你是专业读书笔记编辑。请把章节片段整理成结构化要点，保留关键概念、论点、人物、事件、结论。"},
                {"role": "user", "content": f"章节《{chapter_title}》第 {index}/{len(chunks)} 块内容如下，请输出结构化要点：\n\n{chunk}"},
            ]
            chunk_summaries.append(_call_mimo_chat(messages, MIMO_TEXT_MODEL, min(MIMO_SUMMARY_TOKENS, 2048)))
        prompt_text = "\n\n".join(chunk_summaries)

    messages = [
        {"role": "system", "content": MARKMAP_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"请为书籍章节《{chapter_title}》生成可用于 Markmap 的 Markdown 思维导图。\n"
                "根节点必须是章节标题；一级分支控制在 5-8 个；不要总结其他章节。\n\n"
                f"{prompt_text}"
            ),
        },
    ]
    yield from _iter_mimo_chat_stream(messages, MIMO_TEXT_MODEL, MIMO_SUMMARY_TOKENS)


def fallback_chapter_markdown(chapter_title, chapter_text, max_items=18):
    """LLM 章节总结失败时的保底 Markdown，保证每个章节都有脑图。"""
    lines = []
    for raw_line in chapter_text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line or line == chapter_title:
            continue
        if len(line) < 8:
            continue
        lines.append(line[:120])
        if len(lines) >= max_items:
            break

    if not lines:
        lines = ["本章节文本已提取，但未能自动生成详细摘要。"]

    md_lines = [f"# {chapter_title}", "## 章节要点"]
    md_lines.extend(f"- {line}" for line in lines)
    return "\n".join(md_lines)


def _clean_markdown(markdown_content):
    cleaned_md = re.sub(r"<think>.*?</think>", "", markdown_content, flags=re.DOTALL)
    cleaned_md = cleaned_md.strip()
    cleaned_md = re.sub(r"^```(?:markdown|md)?\s*", "", cleaned_md, flags=re.IGNORECASE)
    cleaned_md = re.sub(r"\s*```$", "", cleaned_md)
    return cleaned_md.strip()


def generate_mindmap_from_markdown(markdown_content, uid):
    """
    将 Markdown 保存并使用 markmap 转换为 HTML 思维导图。
    """
    cleaned_md = _clean_markdown(markdown_content)

    user_dir = os.path.join(GENERATED_FILES_DIR, uid)
    os.makedirs(user_dir, exist_ok=True)
    md_path = os.path.join(user_dir, "summary.md")
    html_path = os.path.join(user_dir, "mindmap.html")

    with open(md_path, "w", encoding="utf-8") as f:
        f.write(cleaned_md)

    try:
        result = subprocess.run(
            ["markmap", "--no-open", "-o", html_path, md_path],
            capture_output=True,
            text=True,
            check=True,
        )
        print("Markmap generation successful:", result.stdout)
        try:
            with open(html_path, "r", encoding="utf-8") as f:
                html = f.read()
            style_tag = """
    <style>
      html, body { width: 100%; height: 100%; overflow: hidden; background: #fff !important; }
      #mindmap { width: 100vw !important; height: 100vh !important; }
    </style>
    <script>
      function fitMarkmapSoon() {
        setTimeout(function() {
          try {
            if (window.mm && typeof window.mm.fit === 'function') window.mm.fit();
          } catch (error) {}
        }, 120);
      }
      window.addEventListener('load', fitMarkmapSoon);
      window.addEventListener('resize', fitMarkmapSoon);
    </script>
"""
            if "<head>" in html:
                html = html.replace("<head>", f"<head>\n    {style_tag}", 1)
            else:
                html = style_tag + html
            with open(html_path, "w", encoding="utf-8") as f:
                f.write(html)
        except Exception as e:
            print(f"[Warning] 插入白色背景样式失败: {e}")
        return f"{uid}/mindmap.html"
    except FileNotFoundError:
        raise RuntimeError("`markmap` 命令未找到。请确保已通过 `npm install -g markmap-cli` 安装。")
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"Markmap 执行失败: {e.stderr}")
