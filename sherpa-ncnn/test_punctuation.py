#!/usr/bin/env python3

"""
标点恢复功能测试脚本
用于验证标点恢复模型是否正常工作
"""

import sys
import os

# 添加当前目录到Python路径
sys.path.append(os.path.dirname(__file__))

# 导入我们的标点恢复类
from web_asr_service import PunctuationRestorer
import sherpa_ncnn

def test_punctuation_restoration():
    """测试标点恢复功能"""
    print("🧪 开始测试标点恢复功能...")
    print("=" * 50)
    
    # 初始化标点恢复器
    punct_restorer = PunctuationRestorer()
    
    # 测试用例
    test_cases = [
        "今天天气很好我想出去散步",
        "你好吗我很好谢谢你",
        "从小我有个梦想这个梦想是我想当一个科学家",
        "中国的首都是北京我爱我的祖国",
        "早上起来穿衣吃饭后我就上学了在路上碰见了许久不见的一个朋友",
        "你叫什么名字你来自哪里",
        "这是一个测试句子看看效果怎么样",
        "我今天要去超市买菜然后回家做饭"
    ]
    
    print("📝 测试结果:")
    print("-" * 50)
    
    for i, text in enumerate(test_cases, 1):
        try:
            result = punct_restorer.restore_punctuation(text)
            print(f"{i}. 原文: {text}")
            print(f"   结果: {result}")
            print()
        except Exception as e:
            print(f"{i}. 原文: {text}")
            print(f"   错误: {e}")
            print()
    
    print("✅ 标点恢复测试完成!")

def test_asr_endpoint_detection():
    """测试ASR的endpoint detection功能"""
    print("\n🔍 开始测试ASR endpoint detection功能...")
    print("=" * 50)
    
    # 检查模型文件是否存在
    model_dir = "./sherpa-ncnn-streaming-zipformer-bilingual-zh-en-2023-02-13"
    if not os.path.exists(model_dir):
        print(f"❌ 模型目录不存在: {model_dir}")
        print("   请下载模型文件后再测试endpoint detection功能")
        return
    
    try:
        # 创建带endpoint detection的识别器
        recognizer = sherpa_ncnn.Recognizer(
            tokens=f"{model_dir}/tokens.txt",
            encoder_param=f"{model_dir}/encoder_jit_trace-pnnx.ncnn.param",
            encoder_bin=f"{model_dir}/encoder_jit_trace-pnnx.ncnn.bin",
            decoder_param=f"{model_dir}/decoder_jit_trace-pnnx.ncnn.param",
            decoder_bin=f"{model_dir}/decoder_jit_trace-pnnx.ncnn.bin",
            joiner_param=f"{model_dir}/joiner_jit_trace-pnnx.ncnn.param",
            joiner_bin=f"{model_dir}/joiner_jit_trace-pnnx.ncnn.bin",
            num_threads=4,
            decoding_method="greedy_search",
            enable_endpoint_detection=True,
            rule1_min_trailing_silence=1.0,
            rule2_min_trailing_silence=0.8,
            rule3_min_utterance_length=20.0,
            hotwords_file="",
            hotwords_score=1.5,
        )
        
        print("✅ 带endpoint detection的ASR模型加载成功!")
        print(f"📊 采样率: {recognizer.sample_rate} Hz")
        print("📝 Endpoint detection 配置:")
        print("   - Rule1 静音超时: 1.0秒")
        print("   - Rule2 识别后静音: 0.8秒")
        print("   - Rule3 最大utterance: 20.0秒")
        
        # 测试基本功能
        print("\n🧪 测试基本endpoint detection接口...")
        print(f"   - is_endpoint 属性可用: {hasattr(recognizer, 'is_endpoint')}")
        print(f"   - reset 方法可用: {hasattr(recognizer, 'reset')}")
        
        if hasattr(recognizer, 'is_endpoint'):
            initial_endpoint = recognizer.is_endpoint
            print(f"   - 初始endpoint状态: {initial_endpoint}")
        
    except Exception as e:
        print(f"❌ ASR endpoint detection测试失败: {e}")
        return
    
    print("✅ ASR endpoint detection功能测试完成!")

if __name__ == "__main__":
    test_punctuation_restoration()
    test_asr_endpoint_detection() 