import os
import json
import uuid
import subprocess
import sys
import time
import urllib.request
import re
import atexit
import socket
import mimetypes
import tempfile
import shutil
from html.parser import HTMLParser
from urllib.parse import urlparse, unquote
from flask import Flask, request, render_template, jsonify, Response, stream_with_context
from werkzeug.utils import secure_filename
import llm_processor

# --- 配置 ---
UPLOAD_FOLDER = 'uploads'
GENERATED_FILES_DIR = 'static/generated_files'
METADATA_FILE = 'data.json'
ASR_HEALTH_URL = os.getenv("ASR_HEALTH_URL", "http://127.0.0.1:9553/health")
ASR_SERVICE_SCRIPT = os.path.join('sherpa-ncnn', 'web_asr_service_local.py')
ASR_SERVICE_PROCESS = None
ALLOWED_EXTENSIONS = {
    'pdf', 'docx', 'txt', 'pptx', 'xlsx', 'csv', 'tsv',
    'jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'tif', 'tiff',
    'wav', 'mp3', 'm4a', 'aac', 'flac', 'ogg', 'opus', 'amr',
    'mp4', 'mov', 'm4v', 'avi', 'mkv', 'webm'
}

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.json.ensure_ascii = False

# --- 辅助函数 ---
def ensure_dirs_exist():
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    os.makedirs(GENERATED_FILES_DIR, exist_ok=True)

def is_asr_service_ready():
    try:
        host = os.getenv("ASR_HOST", "127.0.0.1")
        port = int(os.getenv("ASR_HTTP_PORT", "9553"))
        with socket.create_connection((host, port), timeout=1):
            return True
    except Exception:
        return False

def start_asr_service():
    global ASR_SERVICE_PROCESS
    if is_asr_service_ready():
        return

    script_path = os.path.abspath(ASR_SERVICE_SCRIPT)
    if not os.path.exists(script_path):
        raise RuntimeError(f"ASR 服务脚本不存在: {script_path}")

    ASR_SERVICE_PROCESS = subprocess.Popen(
        [sys.executable, script_path],
        cwd=os.path.abspath('sherpa-ncnn'),
    )
    for _ in range(60):
        if is_asr_service_ready():
            return
        if ASR_SERVICE_PROCESS.poll() is not None:
            raise RuntimeError("ASR 服务启动失败，请检查 sherpa-ncnn 依赖和模型文件。")
        time.sleep(1)
    raise RuntimeError("ASR 服务启动超时。")

def stop_asr_service():
    if ASR_SERVICE_PROCESS and ASR_SERVICE_PROCESS.poll() is None:
        ASR_SERVICE_PROCESS.terminate()

atexit.register(stop_asr_service)

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def safe_upload_filename(filename):
    stem, ext = os.path.splitext(filename)
    ext = ext.lower()
    safe_stem = secure_filename(stem) or "uploaded"
    return f"{safe_stem}{ext}"

def file_kind(filename):
    ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else ''
    if ext in {'pdf', 'docx', 'txt', 'pptx', 'xlsx', 'csv', 'tsv'}:
        return 'document'
    if ext in {'jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'tif', 'tiff'}:
        return 'image'
    if ext in {'wav', 'mp3', 'm4a', 'aac', 'flac', 'ogg', 'opus', 'amr'}:
        return 'audio'
    if ext in {'mp4', 'mov', 'm4v', 'avi', 'mkv', 'webm'}:
        return 'video'
    return 'file'

def load_metadata():
    if not os.path.exists(METADATA_FILE):
        return {}
    with open(METADATA_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)

def save_metadata(data):
    with open(METADATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def sse_event(data):
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

def stream_text_chunks(text, chunk_size=240):
    """按行和长度切分文本，让前端能渐进渲染提取内容。"""
    if not text:
        return

    for line in text.splitlines(keepends=True):
        if not line:
            continue
        if len(line) <= chunk_size:
            yield line
            continue
        for index in range(0, len(line), chunk_size):
            yield line[index:index + chunk_size]

class WechatArticleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_content = False
        self.content_depth = 0
        self.skip_depth = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        if tag in {"script", "style"}:
            self.skip_depth += 1
            return

        if attrs_dict.get("id") == "js_content":
            self.in_content = True
            self.content_depth = 1
            return

        if self.in_content:
            self.content_depth += 1
            if tag in {"p", "div", "section", "br", "li", "h1", "h2", "h3", "h4"}:
                self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.skip_depth and tag in {"script", "style"}:
            self.skip_depth -= 1
            return

        if self.in_content:
            if tag in {"p", "div", "section", "li", "h1", "h2", "h3", "h4"}:
                self.parts.append("\n")
            self.content_depth -= 1
            if self.content_depth <= 0:
                self.in_content = False

    def handle_data(self, data):
        if self.in_content and not self.skip_depth:
            text = data.strip()
            if text:
                self.parts.append(text)

    def text(self):
        lines = []
        for line in "".join(self.parts).splitlines():
            cleaned = re.sub(r"\s+", " ", line).strip()
            if cleaned:
                lines.append(cleaned)
        return "\n".join(lines)

class GenericArticleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.title = ""
        self.in_title = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "svg"}:
            self.skip_depth += 1
            return
        if tag == "title":
            self.in_title = True
        if tag in {"p", "article", "section", "div", "br", "li", "h1", "h2", "h3", "h4"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.skip_depth and tag in {"script", "style", "noscript", "svg"}:
            self.skip_depth -= 1
            return
        if tag == "title":
            self.in_title = False
        if tag in {"p", "article", "section", "div", "li", "h1", "h2", "h3", "h4"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.skip_depth:
            return
        text = data.strip()
        if not text:
            return
        if self.in_title:
            self.title += text
        self.parts.append(text)

    def text(self):
        lines = []
        previous = ""
        for line in "".join(self.parts).splitlines():
            cleaned = re.sub(r"\s+", " ", line).strip()
            if cleaned and cleaned != previous:
                lines.append(cleaned)
                previous = cleaned
        return "\n".join(lines)

def is_wechat_article_url(text):
    if "\n" in text or "\r" in text:
        return False
    candidate = text.strip()
    if not re.fullmatch(r"https?://[^\s]+", candidate):
        return False
    parsed = urlparse(candidate)
    return parsed.netloc.lower() == "mp.weixin.qq.com" and parsed.path.startswith("/s")

def is_single_url(text):
    candidate = text.strip()
    return "\n" not in candidate and "\r" not in candidate and re.fullmatch(r"https?://[^\s]+", candidate)

def browser_headers(referer=None):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Connection": "close",
    }
    if referer:
        headers["Referer"] = referer
    return headers

def extract_wechat_title(html):
    patterns = [
        r'var\s+msg_title\s*=\s*"([^"]+)"',
        r'<meta\s+property=["\']og:title["\']\s+content=["\']([^"\']+)["\']',
        r'<title>(.*?)</title>',
    ]
    for pattern in patterns:
        match = re.search(pattern, html, re.S)
        if match:
            return re.sub(r"\s+", " ", match.group(1)).strip()
    return "微信公众号文章"

def fetch_wechat_article(url):
    req = urllib.request.Request(url, headers=browser_headers("https://mp.weixin.qq.com/"))
    with urllib.request.urlopen(req, timeout=20) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        html = response.read().decode(charset, errors="replace")

    parser = WechatArticleParser()
    parser.feed(html)
    text = parser.text()
    if not text:
        raise RuntimeError("未能从微信公众号页面提取到正文，可能页面需要验证或链接不可访问。")

    title = extract_wechat_title(html)
    return title, f"{title}\n\n{text}"

def fetch_web_article(url):
    req = urllib.request.Request(url, headers=browser_headers())
    with urllib.request.urlopen(req, timeout=30) as response:
        content_type = response.headers.get_content_type()
        if not content_type.startswith("text/html"):
            raise RuntimeError(f"网页链接返回的不是 HTML 内容: {content_type}")
        charset = response.headers.get_content_charset() or "utf-8"
        html = response.read().decode(charset, errors="replace")
    parser = GenericArticleParser()
    parser.feed(html)
    text = parser.text()
    if not text:
        raise RuntimeError("未能从网页中提取到可用文本。")
    title = parser.title.strip() or urlparse(url).netloc or "网页内容"
    return title, f"{title}\n\n{text}"

def guess_filename_from_url(url, fallback_ext=""):
    parsed = urlparse(url)
    name = os.path.basename(unquote(parsed.path)).strip()
    if not name:
        name = f"linked-file{fallback_ext}"
    if "." not in name and fallback_ext:
        name = f"{name}{fallback_ext}"
    return secure_filename(name)

def download_linked_file(url, uid, allowed_exts, default_ext=""):
    req = urllib.request.Request(url, headers=browser_headers())
    with urllib.request.urlopen(req, timeout=60) as response:
        content_type = response.headers.get_content_type()
        ext = os.path.splitext(urlparse(url).path)[1].lower()
        if not ext:
            ext = mimetypes.guess_extension(content_type) or default_ext
        ext = ext.lower()
        if ext.startswith("."):
            ext_name = ext[1:]
        else:
            ext_name = ext
            ext = f".{ext}"
        if ext_name not in allowed_exts:
            raise RuntimeError(f"链接文件格式不支持: {ext_name or content_type}")
        filename = guess_filename_from_url(url, ext)
        if not filename.lower().endswith(ext):
            filename = f"{filename}{ext}"
        filepath = os.path.join(UPLOAD_FOLDER, f"{uid}_{filename}")
        with open(filepath, "wb") as f:
            shutil.copyfileobj(response, f)
    return filename, filepath

def download_media_with_ytdlp(url, uid):
    if not shutil.which("yt-dlp"):
        raise RuntimeError("未安装 yt-dlp，暂不能处理音视频链接。")
    output_tpl = os.path.abspath(os.path.join(UPLOAD_FOLDER, f"{uid}_media.%(ext)s"))
    try:
        subprocess.run(
            ["yt-dlp", "--no-playlist", "-f", "bestaudio/best", "-o", output_tpl, url],
            capture_output=True,
            text=True,
            check=True,
            timeout=600,
        )
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"音视频链接下载失败: {exc.stderr or exc.stdout}") from exc
    matches = [path for path in os.listdir(UPLOAD_FOLDER) if path.startswith(f"{uid}_media.")]
    if not matches:
        raise RuntimeError("音视频链接下载完成后未找到文件。")
    filename = matches[0].replace(f"{uid}_", "", 1)
    return filename, os.path.join(UPLOAD_FOLDER, matches[0])

def extraction_steps(meta):
    source_type = meta.get("source_type")
    filename = meta.get("original_filename", "输入内容")
    if source_type == "manual":
        return ["用户手动输入文本", "正在准备文本内容"]
    if source_type == "wechat":
        return [f"用户粘贴微信公众号链接 {filename}", "正在读取公众号文章正文"]
    if source_type == "web":
        return [f"用户粘贴网页链接 {filename}", "正在抓取网页正文"]
    if source_type == "video":
        return [
            f"用户上传视频 {filename}",
            "正在进行视频转音频",
            "正在进行音频重采样",
            "正在进行流式 ASR",
        ]
    if source_type == "audio":
        return [
            f"用户上传音频 {filename}",
            "正在进行音频重采样",
            "正在进行流式 ASR",
        ]
    if source_type == "image":
        return [
            f"用户提供图片 {filename}",
            "正在进行图片理解",
        ]
    if source_type == "long_book":
        return [
            f"用户上传超长书籍 {filename}",
            "正在提取全书文本",
            "正在一次性生成整本书 Markdown",
            "正在按 Markdown 二级标题拆分脑图",
        ]
    return [
        f"用户上传文档 {filename}",
        "正在提取文档文本",
    ]

# --- 路由 ---
@app.route('/')
def index():
    """主页，加载已处理文件列表"""
    metadata = load_metadata()
    # 按时间倒序排列文件
    sorted_files = sorted(metadata.values(), key=lambda x: x.get('timestamp', 0), reverse=True)
    return render_template('index.html', files=sorted_files)

@app.route('/upload', methods=['POST'])
def upload_document():
    uid = str(uuid.uuid4())
    manual_text = (request.form.get('manual_text') or '').strip()
    input_mode = (request.form.get('input_mode') or 'home').strip()
    file = request.files.get('file')
    has_uploaded_file = bool(file and file.filename)

    try:
        user_dir = os.path.join(GENERATED_FILES_DIR, uid)
        os.makedirs(user_dir, exist_ok=True)

        if manual_text and not has_uploaded_file and is_single_url(manual_text) and input_mode == "wechat":
            filepath = ""
            if not is_wechat_article_url(manual_text):
                return jsonify({"error": "请粘贴有效的微信公众号文章链接"}), 400
            title, manual_text = fetch_wechat_article(manual_text)
            filename = title or "微信公众号文章"
            source_type = "wechat"
            with open(os.path.join(user_dir, "content.txt"), "w", encoding="utf-8") as f:
                f.write(manual_text)
            timestamp = time.time()
        elif manual_text and not has_uploaded_file and is_single_url(manual_text) and input_mode == "web":
            filepath = ""
            title, manual_text = fetch_web_article(manual_text)
            filename = title or "网页内容"
            source_type = "web"
            with open(os.path.join(user_dir, "content.txt"), "w", encoding="utf-8") as f:
                f.write(manual_text)
            timestamp = time.time()
        elif manual_text and not has_uploaded_file and is_single_url(manual_text) and input_mode == "image-link":
            filename, filepath = download_linked_file(
                manual_text,
                uid,
                {'jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'tif', 'tiff'},
                ".png",
            )
            source_type = "image"
            timestamp = os.path.getmtime(filepath)
        elif manual_text and not has_uploaded_file and is_single_url(manual_text) and input_mode == "media-link":
            filename, filepath = download_media_with_ytdlp(manual_text, uid)
            source_type = file_kind(filename)
            if source_type not in {"audio", "video"}:
                source_type = "audio"
            timestamp = os.path.getmtime(filepath)
        elif manual_text:
            filepath = ""
            if not has_uploaded_file and is_wechat_article_url(manual_text):
                title, manual_text = fetch_wechat_article(manual_text)
                filename = title or "微信公众号文章"
                source_type = "wechat"
            else:
                filename = "手动输入文本"
                source_type = "manual"
            with open(os.path.join(user_dir, "content.txt"), "w", encoding="utf-8") as f:
                f.write(manual_text)
            timestamp = time.time()
        else:
            if not has_uploaded_file or not allowed_file(file.filename):
                return jsonify({"error": "请上传支持的文件，或输入文本内容"}), 400

            filename = safe_upload_filename(file.filename)
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], f"{uid}_{filename}")
            file.save(filepath)
            source_type = "long_book" if input_mode == "ebook" else file_kind(filename)
            if source_type == "long_book" and os.path.splitext(filename)[1].lower().lstrip(".") not in {"pdf", "docx", "txt"}:
                return jsonify({"error": "超长书籍仅支持 PDF、DOCX 或 TXT 文件"}), 400
            timestamp = os.path.getmtime(filepath)

        metadata = load_metadata()
        metadata[uid] = {
            "uid": uid,
            "original_filename": filename,
            "filepath": filepath,
            "source_type": source_type,
            "status": "processing",
            "timestamp": timestamp
        }
        save_metadata(metadata)
        
        return jsonify({"success": True, "uid": uid})

    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/update_mindmap/<uid>', methods=['POST'])
def update_mindmap(uid):
    """保存手动编辑后的 Markdown，并重新生成当前 UID 的脑图。"""
    metadata = load_metadata()
    if uid not in metadata:
        return jsonify({"error": "文件未找到"}), 404

    data = request.get_json(silent=True) or {}
    markdown_content = data.get("markdown", "")
    if not markdown_content.strip():
        return jsonify({"error": "Markdown 内容不能为空"}), 400

    try:
        html_relative_path = llm_processor.generate_mindmap_from_markdown(markdown_content, uid)
        metadata[uid]['status'] = 'processed'
        save_metadata(metadata)
        return jsonify({
            "success": True,
            "md_content": markdown_content,
            "html_path": f"/static/generated_files/{html_relative_path}"
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

#@app.route('/stream/<uid>')
#def stream_summary(uid):
#    """流式返回 LLM 的总结"""
#    metadata = load_metadata()
#    if uid not in metadata:
#        return Response("Invalid UID", status=404)
#
#    text_path = os.path.join(GENERATED_FILES_DIR, uid, "content.txt")
#    with open(text_path, "r", encoding="utf-8") as f:
#        text_content = f.read()
#
#    def generate():
#        full_summary = ""
#        # 使用生成器进行流式处理
#        for chunk in llm_processor.summarize_text_stream(text_content):
#            full_summary += chunk
#            # 发送给前端的 SSE 事件
#            yield f"data: {json.dumps({'content': chunk})}\n\n"
#        
#        # 流结束后，生成最终的md和html
#        try:
#            llm_processor.generate_mindmap_from_markdown(full_summary, uid)
#            metadata[uid]['status'] = 'processed'
#            save_metadata(metadata)
#            yield f"data: {json.dumps({'event': 'end'})}\n\n"
#        except Exception as e:
#            yield f"data: {json.dumps({'event': 'error', 'message': str(e)})}\n\n"
#            
#    return Response(stream_with_context(generate()), mimetype='text/event-stream')

@app.route('/stream/<uid>')
def stream_summary(uid):
    """流式返回内容提取结果、LLM Markdown，并在结束后通知前端思维导图路径"""
    metadata = load_metadata()
    if uid not in metadata:
        return Response("Invalid UID", status=404)

    text_path = os.path.join(GENERATED_FILES_DIR, uid, "content.txt")

    def generate():
        text_content = ""
        full_summary = ""

        try:
            for step in extraction_steps(metadata[uid]):
                yield sse_event({'event': 'step', 'message': step})

            yield sse_event({'event': 'text_start'})
            streamed_during_extraction = False

            if os.path.exists(text_path):
                with open(text_path, "r", encoding="utf-8") as f:
                    text_content = f.read()
            else:
                filepath = metadata[uid].get("filepath")
                if not filepath or not os.path.exists(filepath):
                    raise RuntimeError("原始文件不存在，无法提取内容。")

                text_chunks = []
                user_dir = os.path.join(GENERATED_FILES_DIR, uid)
                os.makedirs(user_dir, exist_ok=True)
                with open(text_path, "w", encoding="utf-8") as f:
                    for chunk in llm_processor.extract_text_stream(filepath):
                        if not chunk:
                            continue
                        text_chunks.append(chunk)
                        f.write(chunk)
                        f.flush()
                        yield sse_event({'event': 'text', 'content': chunk})
                text_content = "".join(text_chunks)
                streamed_during_extraction = True

            if not streamed_during_extraction and text_content:
                for chunk in stream_text_chunks(text_content):
                    yield sse_event({'event': 'text', 'content': chunk})
            yield sse_event({'event': 'text_end'})
        except Exception as e:
            yield sse_event({'event': 'error', 'message': str(e)})
            return

        try:
            yield sse_event({'event': 'step', 'message': '正在进行 md 生成'})
            if metadata[uid].get("source_type") == "long_book":
                user_dir = os.path.join(GENERATED_FILES_DIR, uid)
                os.makedirs(user_dir, exist_ok=True)
                yield sse_event({'event': 'step', 'message': '正在一次性生成整本书 Markdown'})
                yield sse_event({'event': 'summary_start'})
                book_markdown = ""
                for chunk in llm_processor.summarize_book_markdown_stream(text_content):
                    book_markdown += chunk
                    yield sse_event({'event': 'summary', 'content': chunk})
                yield sse_event({'event': 'summary_end'})

                with open(os.path.join(user_dir, "summary.md"), "w", encoding="utf-8") as f:
                    f.write(book_markdown)

                yield sse_event({'event': 'step', 'message': '正在按 Markdown 二级标题拆分脑图'})
                chapters = llm_processor.split_markdown_by_h2(book_markdown)
                with open(os.path.join(user_dir, "chapter_split_meta.json"), "w", encoding="utf-8") as f:
                    json.dump({
                        "split_by": "markdown_h2",
                        "chapters": [{"index": i, "title": chapter["title"]} for i, chapter in enumerate(chapters, start=1)],
                    }, f, ensure_ascii=False, indent=2)
                if not chapters:
                    raise RuntimeError("未能根据 Markdown 二级标题拆分出有效章节。")
                yield sse_event({'event': 'book_plan', 'chapters': [chapter["title"] for chapter in chapters]})

                html_urls = []
                for index, chapter in enumerate(chapters, start=1):
                    chapter_uid = f"{uid}/chapter-{index:03d}"
                    chapter_title = chapter["title"] or f"第 {index} 章"
                    chapter_dir = os.path.join(GENERATED_FILES_DIR, chapter_uid)
                    os.makedirs(chapter_dir, exist_ok=True)
                    chapter_summary = chapter["markdown"]
                    with open(os.path.join(chapter_dir, "summary.md"), "w", encoding="utf-8") as f:
                        f.write(chapter_summary)
                    yield sse_event({
                        'event': 'chapter_start',
                        'index': index,
                        'title': chapter_title,
                        'chunks': 1,
                    })
                    for chunk in stream_text_chunks(chapter_summary):
                        yield sse_event({
                            'event': 'chapter_summary',
                            'index': index,
                            'content': chunk,
                        })
                    yield sse_event({'event': 'chapter_summary_end', 'index': index})

                    yield sse_event({'event': 'step', 'message': f'正在生成《{chapter_title}》思维导图'})
                    try:
                        html_relative_path = llm_processor.generate_mindmap_from_markdown(chapter_summary, chapter_uid)
                        html_url = f"/static/generated_files/{html_relative_path}"
                        html_urls.append({"index": index, "title": chapter_title, "url": html_url})
                        yield sse_event({
                            'event': 'chapter_mindmap',
                            'index': index,
                            'title': chapter_title,
                            'html_url': html_url,
                        })
                    except Exception as exc:
                        yield sse_event({'event': 'chapter_error', 'index': index, 'title': chapter_title, 'message': str(exc)})

                metadata[uid]['status'] = 'processed'
                metadata[uid]['chapters'] = html_urls
                save_metadata(metadata)
                yield sse_event({'event': 'end', 'html_urls': html_urls})
                return

            yield sse_event({'event': 'summary_start'})
            for chunk in llm_processor.summarize_text_stream(text_content):
                full_summary += chunk
                yield sse_event({'event': 'summary', 'content': chunk})
            yield sse_event({'event': 'summary_end'})
        except Exception as e:
            error_event_data = {
                'event': 'error',
                'message': str(e)
            }
            yield sse_event(error_event_data)
            return
        
        # 流结束后，生成最终的md和html
        try:
            yield sse_event({'event': 'step', 'message': '正在进行思维导图生成'})
            # 【核心修改点 1】: 接收 generate_mindmap_from_markdown 返回的 html 相对路径
            html_relative_path = llm_processor.generate_mindmap_from_markdown(full_summary, uid)
            
            # 更新元数据
            metadata[uid]['status'] = 'processed'
            save_metadata(metadata)
            
            # 【核心修改点 2】: 在'end'事件中，将 html 路径发送给前端
            #html_url = url_for('static', filename=f'generated_files/{html_relative_path}')
            html_url = f"/static/generated_files/{html_relative_path}"
            end_event_data = {
                'event': 'end',
                'html_url': html_url 
            }
            yield sse_event(end_event_data)

        except Exception as e:
            # 错误处理保持不变
            error_event_data = {
                'event': 'error',
                'message': str(e)
            }
            yield sse_event(error_event_data)
            
    return Response(stream_with_context(generate()), mimetype='text/event-stream; charset=utf-8')

#@app.route('/stream/<uid>')
#def stream_summary(uid):
#    """流式返回 LLM 的总结，并在结束后通知前端思维导图路径"""
#    metadata = load_metadata()
#    if uid not in metadata:
#        return Response("Invalid UID", status=404)
#
#    text_path = os.path.join(GENERATED_FILES_DIR, uid, "content.txt")
#    if not os.path.exists(text_path):
#        return Response("Text content not found for UID", status=404)
#        
#    with open(text_path, "r", encoding="utf-8") as f:
#        text_content = f.read()
#
#    # 【核心修复】: 在这里定义一个内部函数，它会在请求上下文中执行
#    def generate_with_context():
#        full_summary = ""
#        # 流式处理
#        for chunk in llm_processor.summarize_text_stream(text_content):
#            full_summary += chunk
#            yield f"data: {json.dumps({'content': chunk})}\n\n"
#        
#        # 流结束后
#        try:
#            html_relative_path = llm_processor.generate_mindmap_from_markdown(full_summary, uid)
#            
#            # 【核心修复】: 在请求上下文中调用 url_for
#            html_url = url_for('static', filename=f'generated_files/{html_relative_path}')
#            
#            metadata[uid]['status'] = 'processed'
#            save_metadata(metadata)
#            
#            end_event_data = {
#                'event': 'end',
#                'html_url': html_url 
#            }
#            yield f"data: {json.dumps(end_event_data)}\n\n"
#
#        except Exception as e:
#            error_event_data = {
#                'event': 'error',
#                'message': str(e)
#            }
#            yield f"data: {json.dumps(error_event_data)}\n\n"
#            
#    # 使用 stream_with_context 来确保生成器在执行时能访问请求上下文
#    return Response(stream_with_context(generate_with_context()), mimetype='text/event-stream')

@app.route('/get_file_data/<uid>')
def get_file_data(uid):
    """获取已处理文件的所有数据 (text, md, html_path)"""
    metadata = load_metadata()
    if uid not in metadata or metadata[uid]['status'] != 'processed':
        return jsonify({"error": "文件未找到或仍在处理中"}), 404

    user_dir = os.path.join(GENERATED_FILES_DIR, uid)
    try:
        with open(os.path.join(user_dir, "content.txt"), 'r', encoding='utf-8') as f:
            text_content = f.read()
        if metadata[uid].get("source_type") == "long_book":
            chapters = metadata[uid].get("chapters", [])
            chapter_payload = []
            for index, chapter in enumerate(chapters, start=1):
                chapter_dir = os.path.join(user_dir, f"chapter-{index:03d}")
                md_path = os.path.join(chapter_dir, "summary.md")
                text_path = os.path.join(chapter_dir, "content.txt")
                md_content = ""
                chapter_text = ""
                if os.path.exists(text_path):
                    with open(text_path, "r", encoding="utf-8") as f:
                        chapter_text = f.read()
                if os.path.exists(md_path):
                    with open(md_path, "r", encoding="utf-8") as f:
                        md_content = f.read()
                chapter_payload.append({
                    "index": index,
                    "title": chapter.get("title", f"章节 {index}"),
                    "text_content": chapter_text,
                    "md_content": md_content,
                    "html_path": chapter.get("url", f"/static/generated_files/{uid}/chapter-{index:03d}/mindmap.html"),
                })
            return jsonify({
                "text_content": text_content,
                "chapters": chapter_payload,
            })

        with open(os.path.join(user_dir, "summary.md"), 'r', encoding='utf-8') as f:
            md_content = f.read()
        
        return jsonify({
            "text_content": text_content,
            "md_content": md_content,
            "html_path": f"/static/generated_files/{uid}/mindmap.html"
        })
    except FileNotFoundError:
        return jsonify({"error": "文件数据不完整"}), 404

@app.route('/api/files')
def get_file_list():
    """API 端点，用于获取文件列表的 JSON 数据"""
    metadata = load_metadata()
    # 按时间戳倒序返回文件列表
    sorted_files = sorted(metadata.values(), key=lambda x: x.get('timestamp', 0), reverse=True)
    return jsonify(sorted_files)

if __name__ == '__main__':
    ensure_dirs_exist()
    start_asr_service()
    app.run(debug=False, host='0.0.0.0', port=9527, threaded=True) # threaded=True 对流式处理有益
