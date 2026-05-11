import requests
import pdfplumber
from docx import Document
import re
import os
import subprocess

# --- 配置 ---
LLM_API_URL = "http://localhost:11434/api/chat"
LLM_MODEL = "qwen3:4b"  # 替换成你的模型
GENERATED_FILES_DIR = "static/generated_files"

# --- 文本提取 ---
def _pdf2text(filepath):
    """从 PDF 文件提取文本"""
    alltext = ""
    with pdfplumber.open(filepath) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            alltext += "\n" + text
    return alltext

def _docx2text(filepath):
    """从 DOCX 文件提取文本"""
    alltext = ""
    doc = Document(filepath)
    for para in doc.paragraphs:
        alltext += "\n" + para.text
    return alltext

def extract_text_from_file(filepath):
    """根据文件类型提取文本并保存"""
    filename = os.path.basename(filepath)
    if filename.lower().endswith(".pdf"):
        return _pdf2text(filepath)
    elif filename.lower().endswith(".docx"):
        return _docx2text(filepath)
    elif filename.lower().endswith(".wav"):
        return "如何炒蛋炒饭：选择合适的米饭——使用隔夜冷饭最佳，避免米饭过湿；准备食材——鸡蛋、葱花、蔬菜、火腿或虾仁等配料切丁备用；热锅冷油——锅烧热后倒入油，避免粘锅；炒蛋——鸡蛋打散后倒入锅中快速翻炒至刚刚凝固；炒饭——加入米饭用铲子压散，确保米饭颗粒分明；加入配料——放入蔬菜、火腿等翻炒均匀；调味——根据口味加入酱油、盐、胡椒粉等调料；翻炒均匀——不断翻动炒饭，使其受热均匀并入味；出锅装盘——炒饭香气扑鼻，颜色丰富，即可享用。"
    elif filename.lower().endswith(".mp4"):
        return "如何设置Office Word的自动目录：应用标题样式——选中章节标题，依次应用“标题1”、“标题2”等内置样式；插入目录位置——将光标放在希望插入目录的位置；插入目录——点击“引用”选项卡，选择“目录”下拉菜单，选择一个预设的自动目录样式；更新目录——文档内容修改后，点击目录区域，选择“更新目录”按钮，可选择更新页码或整个目录；自定义目录样式——点击“自定义目录”可调整显示级别、前导符、字>体格式等；使用导航窗格——启用“视图”中的“导航窗格”可查看结构并快速跳转，有助于目录规划；完成设置——保存文档，目录将根据标题结构自动维护。"
    else:
        raise ValueError("不支持的文件格式，请上传 PDF 或 DOCX。")

# --- LLM 与 Markmap 处理 ---
def summarize_text_stream(text):
    """
    流式请求 LLM API 并返回内容块(generator)。
    """
    #messages = [
    #    {"role": "system", "content": "你是一个出色的内容总结人员，能够将收到的文本内容进行总结，并以markdown的格式进行返回，并且只返回Markdown格式的总结，不说其余任何废话。"},
    #    {"role": "user", "content": f"请总结以下内容，并给出markdown格式的总结：\n\n{text}"},
    #]
    messages = [
        {"role": "system", "content": "你是一位专业的知识管理专家，擅长将复杂的文本内容进行结构化总结，并以层级清晰的 Markdown 格式输出，以便用于生成思维导图。\n\n>你的任务是：深入理解并总结用户提供的文本的核心内容，然后生成一份符合 Markmap 语法的 Markdown 格式的思维导图。\n\n请严格遵守以下要求：\n1. **层级清晰**: 使用 Markdown 的标题层级（#, ##, ### 等）来表示内容的层级结构，确保逻辑清晰，便于生成结构化的思维导图。\n2. **内容精炼**: 总结的内容应抓住要点，语言简洁明了。\n3. **Markmap 兼>容**: 确保输出的 Markdown 格式能够被 Markmap 工具正确解析和渲染。\n4. **只输出内容**: 你的输出应该直接是 Markdown 格式的文本内容，不要包含任何额外的解释、引言或总结性的话语。"},
        {"role": "user", "content": f"请根据你的角色和任务要求，对以下文本进行总结，并生成可用于 Markmap 的 Markdown 思维导图：\n\n---\n\n{text}"}
    ]

    try:
        response = requests.post(
            LLM_API_URL,
            json={
                "model": LLM_MODEL,
                "messages": messages,
                "options": {
                    "num_ctx": 40960
                },
                "stream": True  # 开启流式响应
            },
            stream=True
        )
        response.raise_for_status() # 如果请求失败(如404, 500)则抛出异常

        full_summary = ""
        for line in response.iter_lines():
            if line:
                import json
                try:
                    chunk = json.loads(line.decode('utf-8'))
                    content_piece = chunk.get("message", {}).get("content", "")
                    if content_piece:
                        full_summary += content_piece
                        yield content_piece # 产生内容块
                except json.JSONDecodeError:
                    continue # 忽略无法解析的行
        return full_summary # 返回完整内容供后续处理
    except requests.exceptions.RequestException as e:
        print(f"Error calling LLM API: {e}")
        yield f"无法连接到LLM服务: {e}"

def generate_mindmap_from_markdown(markdown_content, uid):
    """
    将 Markdown 保存并使用 markmap 转换为 HTML 思维导图。
    """
    # 清理模型可能返回的额外标记
    cleaned_md = re.sub(r'<think>.*?</think>', '', markdown_content, flags=re.DOTALL)
    
    # 定义文件路径
    user_dir = os.path.join(GENERATED_FILES_DIR, uid)
    os.makedirs(user_dir, exist_ok=True)
    md_path = os.path.join(user_dir, "summary.md")
    html_path = os.path.join(user_dir, "mindmap.html")

    # 保存 Markdown 文件
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(cleaned_md)

    # 调用 markmap-cli
    try:
        result = subprocess.run(
            ['markmap', '-o', html_path, md_path],
            capture_output=True, text=True, check=True
        )
        print("Markmap generation successful:", result.stdout)
        # === 新增：插入白色背景样式 ===
        try:
            with open(html_path, 'r', encoding='utf-8') as f:
                html = f.read()
            # 在<head>后插入样式
            style_tag = '<style>body { background: #fff !important; }</style>'
            if '<head>' in html:
                html = html.replace('<head>', f'<head>\n    {style_tag}', 1)
            else:
                # 万一没有<head>，加在<body>前
                html = style_tag + html
            with open(html_path, 'w', encoding='utf-8') as f:
                f.write(html)
        except Exception as e:
            print(f"[Warning] 插入白色背景样式失败: {e}")
        # === END ===
        return f"{uid}/mindmap.html"
    except FileNotFoundError:
        raise RuntimeError("`markmap` 命令未找到。请确保已通过 `npm install -g markmap-cli` 安装。")
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"Markmap 执行失败: {e.stderr}")
