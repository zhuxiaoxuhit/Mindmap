import os
import json
import uuid
from flask import Flask, request, render_template, jsonify, Response, stream_with_context
from werkzeug.utils import secure_filename
import llm_processor

# --- 配置 ---
UPLOAD_FOLDER = 'uploads'
GENERATED_FILES_DIR = 'static/generated_files'
METADATA_FILE = 'data.json'
ALLOWED_EXTENSIONS = {'pdf', 'docx', 'wav', 'mp4'}

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# --- 辅助函数 ---
def ensure_dirs_exist():
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    os.makedirs(GENERATED_FILES_DIR, exist_ok=True)

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def load_metadata():
    if not os.path.exists(METADATA_FILE):
        return {}
    with open(METADATA_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)

def save_metadata(data):
    with open(METADATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4)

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
    """处理文件上传，提取文本，并返回uid和文本内容"""
    if 'file' not in request.files:
        return jsonify({"error": "没有文件部分"}), 400
    
    file = request.files['file']
    if file.filename == '' or not allowed_file(file.filename):
        return jsonify({"error": "文件类型不支持或未选择文件"}), 400

    filename = secure_filename(file.filename)
    uid = str(uuid.uuid4())
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], f"{uid}_{filename}")
    file.save(filepath)

    try:
        # 提取文本
        extracted_text = llm_processor.extract_text_from_file(filepath)
        
        # 保存提取的文本 (用于区域C)
        user_dir = os.path.join(GENERATED_FILES_DIR, uid)
        os.makedirs(user_dir, exist_ok=True)
        with open(os.path.join(user_dir, "content.txt"), "w", encoding="utf-8") as f:
            f.write(extracted_text)
            
        # 更新元数据
        metadata = load_metadata()
        metadata[uid] = {
            "uid": uid,
            "original_filename": filename,
            "status": "processing",
            "timestamp": os.path.getmtime(filepath)
        }
        save_metadata(metadata)
        
        return jsonify({"success": True, "uid": uid, "text_content": extracted_text})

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
    """流式返回 LLM 的总结，并在结束后通知前端思维导图路径"""
    metadata = load_metadata()
    if uid not in metadata:
        return Response("Invalid UID", status=404)

    text_path = os.path.join(GENERATED_FILES_DIR, uid, "content.txt")
    if not os.path.exists(text_path):
        return Response("Text content not found for UID", status=404)
        
    with open(text_path, "r", encoding="utf-8") as f:
        text_content = f.read()

    def generate():
        full_summary = ""
        # 使用生成器进行流式处理
        for chunk in llm_processor.summarize_text_stream(text_content):
            full_summary += chunk
            # 发送给前端的 SSE 事件
            yield f"data: {json.dumps({'content': chunk})}\n\n"
        
        # 流结束后，生成最终的md和html
        try:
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
            yield f"data: {json.dumps(end_event_data)}\n\n"

        except Exception as e:
            # 错误处理保持不变
            error_event_data = {
                'event': 'error',
                'message': str(e)
            }
            yield f"data: {json.dumps(error_event_data)}\n\n"
            
    return Response(stream_with_context(generate()), mimetype='text/event-stream')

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
    app.run(debug=True, host='0.0.0.0', port=9527, threaded=True) # threaded=True 对流式处理有益
