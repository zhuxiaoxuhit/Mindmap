#!/usr/bin/env python3

"""
Web版实时流式语音识别服务（无VAD分句和标点恢复）
基于 Sherpa-NCNN 的中英双语语音识别 + WebSocket
"""

import sys
import os
import asyncio
import websockets
import json
import numpy as np
import threading
import queue
import struct
from pathlib import Path
import mimetypes
from http.server import HTTPServer, SimpleHTTPRequestHandler
import socketserver

try:
    import sherpa_ncnn
except ImportError as e:
    print("请先安装 sherpa-ncnn:")
    print("pip install sherpa-ncnn")
    sys.exit(-1)


class ASRWebService:
    def __init__(self):
        self.recognizer = None
        self.clients = set()
        self.audio_queue = queue.Queue()
        self.setup_recognizer()
    
    def setup_recognizer(self):
        """创建语音识别器，使用中英双语模型"""
        model_dir = "./sherpa-ncnn-streaming-zipformer-bilingual-zh-en-2023-02-13"
        
        print(f"加载模型文件从: {model_dir}")
        print("模型支持中文和英文识别")
        
        if not os.path.exists(model_dir):
            print(f"❌ 错误: 模型目录不存在: {model_dir}")
            print("请确保已下载并解压模型文件")
            sys.exit(-1)
        
        self.recognizer = sherpa_ncnn.Recognizer(
            tokens=f"{model_dir}/tokens.txt",
            encoder_param=f"{model_dir}/encoder_jit_trace-pnnx.ncnn.param",
            encoder_bin=f"{model_dir}/encoder_jit_trace-pnnx.ncnn.bin",
            decoder_param=f"{model_dir}/decoder_jit_trace-pnnx.ncnn.param",
            decoder_bin=f"{model_dir}/decoder_jit_trace-pnnx.ncnn.bin",
            joiner_param=f"{model_dir}/joiner_jit_trace-pnnx.ncnn.param",
            joiner_bin=f"{model_dir}/joiner_jit_trace-pnnx.ncnn.bin",
            num_threads=4,
            decoding_method="greedy_search",
            # 禁用endpoint detection
            enable_endpoint_detection=False,
            hotwords_file="",
            hotwords_score=1.5,
        )
        print("✅ ASR模型加载成功!")

    async def handle_client(self, websocket, path):
        """处理WebSocket客户端连接"""
        print(f"🔗 新客户端连接: {websocket.remote_address}")
        self.clients.add(websocket)
        
        last_result = ""
        segment_id = 0
        
        try:
            async for message in websocket:
                if isinstance(message, bytes):
                    # 接收音频数据
                    try:
                        # 假设接收的是16位PCM数据
                        audio_data = np.frombuffer(message, dtype=np.float32)
                        
                        if len(audio_data) > 0:
                            # 发送音频数据到识别器
                            sample_rate = self.recognizer.sample_rate
                            self.recognizer.accept_waveform(sample_rate, audio_data)
                            
                            # 获取当前识别结果
                            current_result = self.recognizer.text
                            
                            # 实时显示当前识别结果
                            if current_result and last_result != current_result:
                                last_result = current_result
                                
                                # 发送实时识别结果
                                response = {
                                    "type": "recognition_result",
                                    "text": current_result,
                                    "text_with_punctuation": current_result,  # 保持接口一致，但不加标点
                                    "is_final": False,
                                    "segment_id": segment_id
                                }
                                await websocket.send(json.dumps(response, ensure_ascii=False))
                                print(f"🗣️  实时识别: {current_result}")
                                
                    except Exception as e:
                        print(f"处理音频数据时出错: {e}")
                        
                elif isinstance(message, str):
                    # 处理文本消息
                    try:
                        data = json.loads(message)
                        if data.get("type") == "start":
                            # 重置识别器和状态
                            self.recognizer.reset()
                            last_result = ""
                            segment_id = 0
                            print("🔄 识别器已重置，开始新的会话")
                            
                        elif data.get("type") == "end":
                            # 强制结束当前识别
                            if last_result.strip():
                                response = {
                                    "type": "recognition_result",
                                    "text": last_result,
                                    "text_with_punctuation": last_result,  # 保持接口一致，但不加标点
                                    "is_final": True,
                                    "segment_id": segment_id
                                }
                                await websocket.send(json.dumps(response, ensure_ascii=False))
                                print(f"🏁 强制结束识别: {last_result}")
                            
                    except json.JSONDecodeError:
                        print("收到无效的JSON消息")
                        
        except websockets.exceptions.ConnectionClosed:
            print(f"📴 客户端断开连接: {websocket.remote_address}")
        except Exception as e:
            print(f"处理客户端时出错: {e}")
        finally:
            self.clients.discard(websocket)

    async def start_websocket_server(self, host="0.0.0.0", port=9556):
        """启动WebSocket服务器"""
        print(f"🔗 WebSocket服务器启动中... (ws://{host}:{port})")
        
        server = await websockets.serve(
            self.handle_client,
            host,
            port,
            max_size=1024*1024*10  # 10MB max message size
        )
        
        print(f"✅ WebSocket服务器已启动，监听 {host}:{port}")
        return server

    def start_http_server(self, host="0.0.0.0", port=9555):
        """启动HTTP服务器"""
        print(f"🌐 HTTP服务器启动中... (http://{host}:{port})")
        
        class CustomHTTPRequestHandler(SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory='.', **kwargs)
            
            def do_GET(self):
                # 处理根路径
                if self.path == '/':
                    self.path = '/asr_web_client_no_punc.html'
                return super().do_GET()
            
            def end_headers(self):
                # 添加CORS头
                self.send_header('Access-Control-Allow-Origin', '*')
                self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
                self.send_header('Access-Control-Allow-Headers', 'Content-Type')
                super().end_headers()
        
        # 创建HTTP服务器
        with socketserver.TCPServer((host, port), CustomHTTPRequestHandler) as httpd:
            print(f"✅ HTTP服务器已启动，监听 {host}:{port}")
            print(f"💡 请在浏览器中访问: http://{host}:{port}")
            httpd.serve_forever()

    async def start_services(self, host="0.0.0.0", http_port=9555, ws_port=9556):
        """同时启动HTTP和WebSocket服务"""
        print("=" * 70)
        print("🌐 Web版流式语音识别服务启动（无VAD分句和标点恢复）")
        print("📝 支持中文和英文实时识别")
        print(f"🌐 HTTP服务地址: http://{host}:{http_port}")
        print(f"🔗 WebSocket地址: ws://{host}:{ws_port}")
        if host == "0.0.0.0":
            print("🌐 服务器绑定到所有网络接口，支持外部访问")
        print("🛑 按 Ctrl+C 停止服务")
        print("=" * 70)
        
        # 启动WebSocket服务器
        ws_server = await self.start_websocket_server(host, ws_port)
        
        # 在新线程中启动HTTP服务器
        def run_http_server():
            self.start_http_server(host, http_port)
        
        http_thread = threading.Thread(target=run_http_server, daemon=True)
        http_thread.start()
        
        return ws_server


async def main():
    service = ASRWebService()
    ws_server = await service.start_services()
    
    try:
        await ws_server.wait_closed()
    except KeyboardInterrupt:
        print("\n👋 服务已停止")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n👋 服务已停止")
    except Exception as e:
        print(f"❌ 启动失败: {e}") 
