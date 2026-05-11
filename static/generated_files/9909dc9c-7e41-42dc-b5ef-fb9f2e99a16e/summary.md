

# 一种联合语种识别的新型大词汇量连续语音识别算法

## 摘要
- 提出一种联合语种识别的LVCSR算法
- 构建实时处理系统
- 利用音素识别假设进行语种识别
- 降低非目标语种引入的错误
- 实验表明：错误率降低91.76%，汉字识别错误率54.98%

## 关键词
- 语音识别
- 语种识别
- 集外语种问题
- 音素格重构

## 1 语音内容与语种联合识别算法
### 1.1 基本假设
- 将语音内容识别与语种识别融合
- 通过音素格重构算法消除目标语种偏置
- 提供更丰富的音素识别假设

### 1.2 算法步骤
1. Viterbi解码并收集音素识别假设
2. 在可能的语种转换点重构音素格
3. 利用重构音素格进行语种识别
4. 根据语种识别结果继续解码或重置语言模型
5. 回溯得到最佳词串和语种序列

## 2 音素格重构算法
### 2.1 原始音素格
- 通过词同步对齐方式生成
- 与词格严格对应
- 受发音字典和语言模型约束

### 2.2 时间点对齐
- 采用节点、边聚类方法
- 将非线性音素格转化为线性图
- 保持原始格的序关系
- 时间复杂度O(|A|³)

### 2.3 最优路径对齐
- 基于最优音素级候选路径划分时间段
- 从音素集合中选取最可能的音素假设
- 时间复杂度近似O(M·k)

### 2.4 简单音素拼接
- 完全抛弃时间点对齐
- 从音素集合中重建音素格
- 去除发音字典和语言模型约束
- 重构速度最快

## 3 VSM语种识别后端
### 3.1 方法原理
- 利用高维超向量描述音素序列
- 通过n元文法统计区分语种
- 采用SVM进行分类

### 3.2 实现步骤
1. 重构音素格
2. 进行n元文法统计
3. 计算超向量概率
4. 采用TFLLR归一化
5. 使用SVM分类

## 4 实验及结果分析
### 4.1 实验设置
- 使用CallHome数据库
- 汉语LVCSR引擎作为基线
- 9000段汉英语音作为训练数据
- 测试集语音长度分布

### 4.2 音素格重构性能比较
| 算法         | 系统整体计算时间 |
|--------------|------------------|
| 原始音素格   | 1.14             |
| 时间点对齐   | 1.15             |
| 最优路径对齐 | 1.18             |
| 简单拼接     | 1.08             |
| PRVSM        | 1.21             |

### 4.3 时间效率比较
- 简单拼接方法重构速度最快
- 音素格重构时间占总时间约38%
- 采用简单拼接可减少语种识别时间至38%

### 4.4 联合识别性能
- 字错误率：54.98%（联合识别） vs 90.17%（传统）
- 替代错误：30.66% vs 38.56%
- 插入错误：2.12% vs 40.43%
- 删除错误：22.21% vs 11.18%

### 4.5 实验结果分析
- 集外语种存在时字错误率上升38.35%
- 联合识别算法性能略优于传统算法
- 语种识别分数可作为语音识别置信度
- 采用人工分段时，联合识别性能接近传统算法

## 5 结论
- 提出三种音素格重构算法
- 有效解决多语种混杂问题
- 降低非目标语种引入的错误
- 系统整体时间效率优于传统方法
- 未来研究方向：改进短语音识别性能

## 参考文献
1. Lim D C Y, Lane I. Language identification for speech-to-speech translation
2. Motlicek P. Automatic out-of-language detection based on confidence measures
3. Li H Z, Ma B, Lee C H. A vectorspace modeling approach to spoken language identification
4. Gauvain J L, Messaoudi A, Schwenk H. Language recognition using phone lattices
5. Zissman M A. Comparison of four approaches to automatic language identification
6. Torres-Carrasquillo P A. Language Identification Using Gaussian Mixture Models
7. Mangu L, Brill E, Stolcke A. Finding consensus in speech recognition
8. Campbell W M, Campbell J P, Reynolds D A, Jones D A, Leek T R. Phonetic speaker recognition
9. Young S J, Russell N H, Thornton J H S. Token Passing: a Simple Conceptual Model
10. Motlicek P, Valente F. Application of out-of-language detection to spoken term detection
11. Li H Z, Ma B, Lee C H. A vectorspace modeling approach to spoken language identification
12. Povey D. Discriminative Training for Large Vocabulary Speech Recognition