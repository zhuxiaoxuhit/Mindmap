#!/usr/bin/env python3

"""
实时流式语音识别服务
基于 Sherpa-NCNN 的中英双语语音识别
"""

import sys
import os

try:
    import sounddevice as sd
except ImportError as e:
    print("请先安装 sounddevice:")
    print("pip install sounddevice")
    sys.exit(-1)

import sherpa_ncnn


def create_recognizer():
    """创建语音识别器，使用中英双语模型"""
    model_dir = "./sherpa-ncnn-streaming-zipformer-bilingual-zh-en-2023-02-13"
    
    print(f"加载模型文件从: {model_dir}")
    print("模型支持中文和英文识别")
    
    recognizer = sherpa_ncnn.Recognizer(
        tokens=f"{model_dir}/tokens.txt",
        encoder_param=f"{model_dir}/encoder_jit_trace-pnnx.ncnn.param",
        encoder_bin=f"{model_dir}/encoder_jit_trace-pnnx.ncnn.bin",
        decoder_param=f"{model_dir}/decoder_jit_trace-pnnx.ncnn.param",
        decoder_bin=f"{model_dir}/decoder_jit_trace-pnnx.ncnn.bin",
        joiner_param=f"{model_dir}/joiner_jit_trace-pnnx.ncnn.param",
        joiner_bin=f"{model_dir}/joiner_jit_trace-pnnx.ncnn.bin",
        num_threads=4,
        hotwords_file="",
        hotwords_score=1.5,
    )
    return recognizer


def main():
    """主函数：启动流式语音识别服务"""
    print("=" * 60)
    print("🎤 流式语音识别服务启动")
    print("📝 支持中文和英文实时识别")
    print("🛑 按 Ctrl+C 停止服务")
    print("=" * 60)
    
    # 检查模型文件是否存在
    model_dir = "./sherpa-ncnn-streaming-zipformer-bilingual-zh-en-2023-02-13"
    if not os.path.exists(model_dir):
        print(f"❌ 错误: 模型目录不存在: {model_dir}")
        print("请确保已下载并解压模型文件")
        sys.exit(-1)
    
    try:
        recognizer = create_recognizer()
        print("✅ 模型加载成功!")
        
        sample_rate = recognizer.sample_rate
        samples_per_read = int(0.1 * sample_rate)  # 100ms
        
        print(f"📊 采样率: {sample_rate} Hz")
        print(f"🔄 处理间隔: 100ms")
        print("\n🎙️  请开始说话...")
        
        last_result = ""
        
        with sd.InputStream(channels=1, dtype="float32", samplerate=sample_rate) as stream:
            while True:
                samples, _ = stream.read(samples_per_read)
                samples = samples.reshape(-1)
                recognizer.accept_waveform(sample_rate, samples)
                
                result = recognizer.text
                if last_result != result:
                    last_result = result
                    if result.strip():  # 只显示非空结果
                        print(f"\r🗣️  识别结果: {result}", end="", flush=True)
                    
    except Exception as e:
        print(f"\n❌ 错误: {e}")
        sys.exit(-1)


if __name__ == "__main__":
    # 显示可用的音频设备
    devices = sd.query_devices()
    print("🎵 可用音频设备:")
    for i, device in enumerate(devices):
        print(f"  {i}: {device['name']}")
    
    default_input_device_idx = sd.default.device[0]
    print(f"\n🎯 使用默认输入设备: {devices[default_input_device_idx]['name']}")
    print()
    
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n👋 服务已停止")
    except Exception as e:
        print(f"\n❌ 启动失败: {e}") 