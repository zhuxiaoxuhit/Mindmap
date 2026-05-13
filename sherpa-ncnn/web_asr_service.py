#!/usr/bin/env python3

"""
Web版实时流式语音识别服务
基于 Sherpa-NCNN 的中英双语语音识别 + WebSocket + 标点恢复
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


# 标点恢复功能
class PunctuationRestorer:
    def __init__(self, use_zhpr=True):
        self.use_zhpr = use_zhpr
        self.punct_model = None
        self.punct_tokenizer = None
        
        if use_zhpr:
            try:
                # 尝试导入zhpr包
                from zhpr.predict import DocumentDataset, merge_stride, decode_pred
                from transformers import AutoModelForTokenClassification, AutoTokenizer
                from torch.utils.data import DataLoader
                
                self.DocumentDataset = DocumentDataset
                self.merge_stride = merge_stride
                self.decode_pred = decode_pred
                self.DataLoader = DataLoader
                
                # 加载模型
                model_name = 'p208p2002/zh-wiki-punctuation-restore'
                self.punct_model = AutoModelForTokenClassification.from_pretrained(model_name)
                self.punct_tokenizer = AutoTokenizer.from_pretrained(model_name)
                print("✅ 标点恢复模型加载成功!")
                
            except ImportError:
                print("⚠️  zhpr包未安装，将使用简单规则进行标点恢复")
                print("   可通过 'pip install zhpr' 安装以获得更好效果")
                self.use_zhpr = False
            except Exception as e:
                print(f"⚠️  标点恢复模型加载失败: {e}")
                print("   将使用简单规则进行标点恢复")
                self.use_zhpr = False
    
    def restore_punctuation(self, text):
        """恢复文本的标点符号"""
        if not text or not text.strip():
            return text
            
        if self.use_zhpr and self.punct_model:
            try:
                return self._zhpr_restore(text)
            except Exception as e:
                print(f"标点恢复出错，使用简单规则: {e}")
                return self._simple_restore(text)
        else:
            return self._simple_restore(text)
    
    def _zhpr_restore(self, text):
        """使用zhpr模型恢复标点"""
        window_size = 256
        step = 200
        
        dataset = self.DocumentDataset(text, window_size=window_size, step=step)
        dataloader = self.DataLoader(dataset=dataset, shuffle=False, batch_size=5)
        
        model_pred_out = []
        for batch in dataloader:
            batch_out = self._predict_step(batch)
            for out in batch_out:
                model_pred_out.append(out)
        
        merge_pred_result = self.merge_stride(model_pred_out, step)
        merge_pred_result_decode = self.decode_pred(merge_pred_result)
        result = ''.join(merge_pred_result_decode)
        
        return result
    
    def _predict_step(self, batch):
        """执行模型预测"""
        batch_out = []
        batch_input_ids = batch
        
        encodings = {'input_ids': batch_input_ids}
        output = self.punct_model(**encodings)
        
        predicted_token_class_id_batch = output['logits'].argmax(-1)
        for predicted_token_class_ids, input_ids in zip(predicted_token_class_id_batch, batch_input_ids):
            out = []
            tokens = self.punct_tokenizer.convert_ids_to_tokens(input_ids)
            
            input_ids = input_ids.tolist()
            try:
                input_id_pad_start = input_ids.index(self.punct_tokenizer.pad_token_id)
            except:
                input_id_pad_start = len(input_ids)
            input_ids = input_ids[:input_id_pad_start]
            tokens = tokens[:input_id_pad_start]
            
            predicted_tokens_classes = [self.punct_model.config.id2label[t.item()] for t in predicted_token_class_ids]
            predicted_tokens_classes = predicted_tokens_classes[:input_id_pad_start]
            
            for token, ner in zip(tokens, predicted_tokens_classes):
                out.append((token, ner))
            batch_out.append(out)
        return batch_out
    
    def _simple_restore(self, text):
        """简单规则恢复标点"""
        import re
        
        # 去除多余空格
        text = re.sub(r'\s+', '', text)
        
        # 简单的标点恢复规则
        # 这里只是基本规则，实际效果有限
        text = re.sub(r'(然后|接着|后来)', r'，\1', text)
        text = re.sub(r'(但是|不过|可是)', r'，\1', text)
        text = re.sub(r'(因为|由于|所以)', r'，\1', text)
        text = re.sub(r'(什么|怎么|为什么|哪里|谁)', r'\1？', text)
        
        # 在句子末尾添加句号（如果没有标点）
        if text and not text[-1] in '。！？，、；':
            text += '。'
            
        return text


class ASRWebService:
    def __init__(self, enable_punctuation=True):
        self.recognizer = None
        self.clients = set()
        self.audio_queue = queue.Queue()
        self.enable_punctuation = enable_punctuation
        
        # 初始化标点恢复器
        if enable_punctuation:
            self.punct_restorer = PunctuationRestorer()
        else:
            self.punct_restorer = None
            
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
            # 启用endpoint detection (VAD功能)
            enable_endpoint_detection=True,
            rule1_min_trailing_silence=1.0,    # 1秒静音后触发endpoint
            rule2_min_trailing_silence=0.8,    # 识别到内容后0.8秒静音触发
            rule3_min_utterance_length=20.0,   # 最大20秒utterance
            hotwords_file="",
            hotwords_score=1.5,
        )
        print("✅ ASR模型加载成功!")
        print("📝 已启用endpoint detection (VAD功能)")

    async def handle_client(self, websocket, path):
        """处理WebSocket客户端连接"""
        print(f"🔗 新客户端连接: {websocket.remote_address}")
        self.clients.add(websocket)
        
        last_result = ""
        current_segment_text = ""  # 当前句段的累积文本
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
                            
                            # 检查是否有endpoint检测到（语音结束）
                            is_endpoint = self.recognizer.is_endpoint
                            
                            # 获取当前识别结果
                            current_result = self.recognizer.text
                            
                            # 实时显示当前识别结果（不加标点）
                            if current_result and last_result != current_result:
                                last_result = current_result
                                current_segment_text = current_result
                                
                                # 发送实时识别结果（不加标点）
                                response = {
                                    "type": "recognition_result",
                                    "text": current_result,
                                    "text_with_punctuation": current_result,  # 实时不加标点
                                    "is_final": False,
                                    "segment_id": segment_id
                                }
                                await websocket.send(json.dumps(response, ensure_ascii=False))
                                print(f"🗣️  实时识别: {current_result}")
                            
                            # 检测到endpoint - 一句话说完了
                            if is_endpoint and current_segment_text.strip():
                                print(f"🔚 检测到语音结束 (segment {segment_id})")
                                
                                # 对完整句子进行标点恢复
                                if self.enable_punctuation and self.punct_restorer:
                                    try:
                                        final_text_with_punct = self.punct_restorer.restore_punctuation(current_segment_text)
                                        print(f"📝 标点恢复: {current_segment_text} -> {final_text_with_punct}")
                                    except Exception as e:
                                        print(f"标点恢复失败: {e}")
                                        final_text_with_punct = current_segment_text
                                else:
                                    final_text_with_punct = current_segment_text
                                
                                # 发送最终结果（带标点）
                                response = {
                                    "type": "recognition_result", 
                                    "text": current_segment_text,
                                    "text_with_punctuation": final_text_with_punct,
                                    "is_final": True,
                                    "segment_id": segment_id
                                }
                                await websocket.send(json.dumps(response, ensure_ascii=False))
                                print(f"✅ 完成句段 {segment_id}: {final_text_with_punct}")
                                
                                # 重置状态，开始新的句段
                                self.recognizer.reset()
                                last_result = ""
                                current_segment_text = ""
                                segment_id += 1
                                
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
                            current_segment_text = ""
                            segment_id = 0
                            print("🔄 识别器已重置，开始新的会话")
                            
                        elif data.get("type") == "end":
                            # 强制结束当前句段
                            if current_segment_text.strip():
                                # 对剩余文本进行标点恢复
                                if self.enable_punctuation and self.punct_restorer:
                                    try:
                                        final_text_with_punct = self.punct_restorer.restore_punctuation(current_segment_text)
                                    except Exception as e:
                                        print(f"标点恢复失败: {e}")
                                        final_text_with_punct = current_segment_text
                                else:
                                    final_text_with_punct = current_segment_text
                                
                                response = {
                                    "type": "recognition_result",
                                    "text": current_segment_text,
                                    "text_with_punctuation": final_text_with_punct,
                                    "is_final": True,
                                    "segment_id": segment_id
                                }
                                await websocket.send(json.dumps(response, ensure_ascii=False))
                                print(f"🏁 强制结束句段 {segment_id}: {final_text_with_punct}")
                            
                    except json.JSONDecodeError:
                        print("收到无效的JSON消息")
                        
        except websockets.exceptions.ConnectionClosed:
            print(f"📴 客户端断开连接: {websocket.remote_address}")
        except Exception as e:
            print(f"处理客户端时出错: {e}")
        finally:
            self.clients.discard(websocket)

    async def start_websocket_server(self, host="0.0.0.0", port=9554):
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

    def start_http_server(self, host="0.0.0.0", port=9553):
        """启动HTTP服务器"""
        print(f"🌐 HTTP服务器启动中... (http://{host}:{port})")
        
        class CustomHTTPRequestHandler(SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory='.', **kwargs)
            
            def do_GET(self):
                # 处理根路径
                if self.path == '/':
                    self.path = '/asr_web_client.html'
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

    async def start_services(self, host="0.0.0.0", http_port=9553, ws_port=9554):
        """同时启动HTTP和WebSocket服务"""
        print("=" * 70)
        print("🌐 Web版流式语音识别服务启动")
        print("📝 支持中文和英文实时识别")
        if self.enable_punctuation:
            print("📝 已启用标点符号恢复功能")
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
    service = ASRWebService(enable_punctuation=True)  # 启用标点恢复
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
