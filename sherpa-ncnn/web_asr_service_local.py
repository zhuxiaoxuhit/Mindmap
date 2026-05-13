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
import wave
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
        self.punct_backend = "simple"
        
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
                self.punct_backend = "zhpr"
                print("✅ zhpr 标点恢复模型加载成功!")
                
            except ImportError:
                print("⚠️  zhpr包未安装，将直接使用 transformers 标点模型")
                self.use_zhpr = False
            except Exception as e:
                print(f"⚠️  标点恢复模型加载失败: {e}")
                print("   将尝试直接使用 transformers 标点模型")
                self.use_zhpr = False

        if not self.use_zhpr:
            self._setup_transformers_model()

    def _setup_transformers_model(self):
        try:
            from transformers import AutoModelForTokenClassification, AutoTokenizer
            import torch

            model_name = os.getenv("PUNCT_MODEL_NAME", "p208p2002/zh-wiki-punctuation-restore")
            self.torch = torch
            self.punct_model = AutoModelForTokenClassification.from_pretrained(model_name)
            self.punct_tokenizer = AutoTokenizer.from_pretrained(model_name, use_fast=True)
            self.punct_model.eval()
            self.punct_backend = "transformers"
            print(f"✅ transformers 标点恢复模型加载成功: {model_name}")
        except Exception as e:
            print(f"⚠️  transformers 标点恢复模型加载失败: {e}")
            print("   将使用简单规则进行标点恢复")
    
    def restore_punctuation(self, text):
        """恢复文本的标点符号"""
        if not text or not text.strip():
            return text
            
        if self.punct_backend == "zhpr" and self.punct_model:
            try:
                return self._zhpr_restore(text)
            except Exception as e:
                print(f"zhpr 标点恢复出错，尝试 transformers: {e}")

        if self.punct_backend == "transformers" and self.punct_model:
            try:
                return self._transformers_restore(text)
            except Exception as e:
                print(f"transformers 标点恢复出错，使用简单规则: {e}")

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

    def _transformers_restore(self, text):
        """直接使用 transformers token classification 模型恢复标点。"""
        import re

        text = re.sub(r"\s+", "", text)
        if not text:
            return text

        chunks = [text[i:i + 240] for i in range(0, len(text), 240)]
        restored_chunks = [self._restore_chunk_with_transformers(chunk) for chunk in chunks]
        return "".join(restored_chunks)

    def _restore_chunk_with_transformers(self, text):
        encoded = self.punct_tokenizer(
            text,
            return_tensors="pt",
            return_offsets_mapping=True,
            truncation=True,
            max_length=512,
        )
        offsets = encoded.pop("offset_mapping")[0].tolist()

        with self.torch.no_grad():
            outputs = self.punct_model(**encoded)
            predicted_ids = outputs.logits.argmax(-1)[0].tolist()

        punct_by_index = {}
        for label_id, offset in zip(predicted_ids, offsets):
            start, end = offset
            if start == end:
                continue
            label = self.punct_model.config.id2label.get(label_id, str(label_id))
            punct = self._label_to_punctuation(label)
            if punct:
                punct_by_index[end - 1] = punct

        result = []
        for index, char in enumerate(text):
            result.append(char)
            punct = punct_by_index.get(index)
            if punct and char not in "，。！？、；：,.!?":
                result.append(punct)

        restored = "".join(result)
        if restored and restored[-1] not in "。！？!?":
            restored += "。"
        return restored

    def _label_to_punctuation(self, label):
        label = str(label).strip()
        lowered = label.lower()
        if "，" in label or label in {","} or "comma" in lowered or "douhao" in lowered:
            return "，"
        if "。" in label or label in {"."} or "period" in lowered or "fullstop" in lowered or "juhao" in lowered:
            return "。"
        if "？" in label or label in {"?"} or "question" in lowered or "wenhao" in lowered:
            return "？"
        if "！" in label or label in {"!"} or "exclamation" in lowered or "tanhao" in lowered:
            return "！"
        if "、" in label or "pause" in lowered or "dunhao" in lowered:
            return "、"
        if "；" in label or label in {";"} or "semicolon" in lowered:
            return "；"
        return ""
    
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
        self.recognizer_lock = threading.Lock()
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

    def _restore_punctuation(self, text):
        if self.enable_punctuation and self.punct_restorer:
            try:
                return self.punct_restorer.restore_punctuation(text)
            except Exception as e:
                print(f"标点恢复失败: {e}")
        return text

    def _read_wav_float32(self, wav_path):
        with wave.open(wav_path, "rb") as f:
            sample_rate = f.getframerate()
            num_channels = f.getnchannels()
            sample_width = f.getsampwidth()
            num_samples = f.getnframes()
            samples = f.readframes(num_samples)

        if sample_width != 2:
            raise ValueError(f"仅支持 16-bit PCM WAV，当前 sampwidth={sample_width}")

        samples_int16 = np.frombuffer(samples, dtype=np.int16)
        if num_channels > 1:
            samples_int16 = samples_int16.reshape(-1, num_channels)[:, 0]
        return sample_rate, samples_int16.astype(np.float32) / 32768.0

    def transcribe_wav_file(self, wav_path):
        """识别本地 WAV 文件，返回原始文本和带标点文本。"""
        raw_segments = []
        punctuated_segments = []
        for raw_segment, punctuated_segment in self.transcribe_wav_file_stream(wav_path):
            raw_segments.append(raw_segment)
            punctuated_segments.append(punctuated_segment)

        raw_text = " ".join(raw_segments).strip()
        punctuated_text = "".join(punctuated_segments).strip()
        return {
            "text": raw_text,
            "text_with_punctuation": punctuated_text,
            "segments": raw_segments,
        }

    def transcribe_wav_file_stream(self, wav_path):
        """流式识别本地 WAV 文件，每检测到一个句段就产出一次。"""
        if not os.path.exists(wav_path):
            raise FileNotFoundError(f"音频文件不存在: {wav_path}")

        sample_rate, samples_float32 = self._read_wav_float32(wav_path)
        chunk_size = max(1, int(0.2 * sample_rate))

        with self.recognizer_lock:
            self.recognizer.reset()
            last_result = ""
            current_segment_text = ""
            start = 0
            while start < samples_float32.shape[0]:
                end = min(start + chunk_size, samples_float32.shape[0])
                self.recognizer.accept_waveform(sample_rate, samples_float32[start:end])
                start = end

                current_result = self.recognizer.text
                if current_result:
                    last_result = current_result
                    current_segment_text = current_result

                if self.recognizer.is_endpoint and current_segment_text.strip():
                    raw_segment = current_segment_text.strip()
                    yield raw_segment, self._restore_punctuation(raw_segment)
                    self.recognizer.reset()
                    last_result = ""
                    current_segment_text = ""

            tail_paddings = np.zeros(int(sample_rate * 0.5), dtype=np.float32)
            self.recognizer.accept_waveform(sample_rate, tail_paddings)
            self.recognizer.input_finished()
            final_result = self.recognizer.text
            if final_result and final_result != last_result:
                current_segment_text = final_result
            if current_segment_text.strip():
                raw_segment = current_segment_text.strip()
                yield raw_segment, self._restore_punctuation(raw_segment)
            self.recognizer.reset()

    #async def handle_client(self, websocket, path):
    async def handle_client(self, websocket):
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

    async def start_websocket_server(self, host="127.0.0.1", port=9554):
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

    def start_http_server(self, host="127.0.0.1", port=9553):
        """启动HTTP服务器"""
        print(f"🌐 HTTP服务器启动中... (http://{host}:{port})")
        service = self
        
        class CustomHTTPRequestHandler(SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory='.', **kwargs)
            
            def do_GET(self):
                if self.path == "/health":
                    body = json.dumps({"status": "ok"}, ensure_ascii=False).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                # 处理根路径
                if self.path == '/':
                    self.path = '/asr_web_client.html'
                return super().do_GET()

            def do_POST(self):
                if self.path not in {"/transcribe", "/transcribe_stream"}:
                    self.send_error(404, "Not found")
                    return

                try:
                    content_length = int(self.headers.get("Content-Length", "0"))
                    payload = self.rfile.read(content_length).decode("utf-8")
                    data = json.loads(payload or "{}")
                    wav_path = data.get("path")
                    if not wav_path:
                        raise ValueError("缺少 path 参数")

                    if self.path == "/transcribe_stream":
                        self.send_response(200)
                        self.send_header("Content-Type", "text/plain; charset=utf-8")
                        self.end_headers()
                        for _, punctuated_segment in service.transcribe_wav_file_stream(wav_path):
                            chunk = (punctuated_segment.strip() + "\n").encode("utf-8")
                            self.wfile.write(chunk)
                            self.wfile.flush()
                        return

                    result = service.transcribe_wav_file(wav_path)
                    body = json.dumps(result, ensure_ascii=False).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except Exception as e:
                    body = json.dumps({"error": str(e)}, ensure_ascii=False).encode("utf-8")
                    self.send_response(500)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            def do_HEAD(self):
                if self.path == "/health":
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.end_headers()
                    return
                return super().do_HEAD()
            
            def end_headers(self):
                # 添加CORS头
                self.send_header('Access-Control-Allow-Origin', '*')
                self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
                self.send_header('Access-Control-Allow-Headers', 'Content-Type')
                super().end_headers()
        
        class ReusableTCPServer(socketserver.TCPServer):
            allow_reuse_address = True

        # 创建HTTP服务器
        with ReusableTCPServer((host, port), CustomHTTPRequestHandler) as httpd:
            print(f"✅ HTTP服务器已启动，监听 {host}:{port}")
            print(f"💡 请在浏览器中访问: http://{host}:{port}")
            httpd.serve_forever()

    async def start_services(self, host="127.0.0.1", http_port=9553, ws_port=9554):
        """同时启动HTTP和WebSocket服务"""
        print("=" * 70)
        print("🌐 Web版流式语音识别服务启动")
        print("📝 支持中文和英文实时识别")
        if self.enable_punctuation:
            print("📝 已启用标点符号恢复功能")
        print(f"🌐 HTTP服务地址: http://{host}:{http_port}")
        print(f"🔗 WebSocket地址: ws://{host}:{ws_port}")
        if host == "localhost":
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
