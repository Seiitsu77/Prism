# Phase 2.6A · 多语言语义检索准备

**先用 multilingual-e5-small 验证跨语言作品相似检索，保留 BGE-M3 作为质量对照。** 保持 2.5A 结构化排序和权重冻结。语义相似度仅是未来候选通道之一。线上可使用喜欢过的作品已有向量查询，无需部署编码模型或 GPU。当前真实目录不具备编码许可，本轮没有生成真实作品向量。

## 三个候选

以下是模型卡和论文的比较。仅考虑单条稠密向量。权重文件体积为发布页约数，不能直接用作显存或常驻内存预测。许可列按发布者标记，单独审查模型分发及依赖条款，不能据此认定目录文本有向量化许可。

| 候选 | 许可 / 单个权重文件 | 输出维度 / 上下文 | 本地批处理与 CPU 取舍 |
|---|---|---|---|
| [intfloat/multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) | MIT，[约 471 MB](https://huggingface.co/intfloat/multilingual-e5-small/tree/main) | 384 / 512 tokens | 双向编码器，短元数据成本低，首选 CPU 备用路径。长简介有截断风险 |
| [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) | MIT，[约 2.27 GB](https://huggingface.co/BAAI/bge-m3/tree/main) | 1024 / 8192 tokens | 复用已有本地 BGE 插件，原配方只取 128 tokens。长文可另建版本，CPU 与索引压力更高 |
| [Qwen/Qwen3-Embedding-0.6B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) | Apache-2.0，[约 1.19 GB](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B/tree/main) | 最多 1024，可缩至 32 / 32K tokens | 支持多语言、指令与可变维度。当前短字段不需要长窗口，缩短向量不等于降低整次推理开销。暂不实现 |

中、英、日均须分别验证。[E5 技术报告表 6](https://arxiv.org/pdf/2402.05672#page=5)在 MIRACL 开发集的 nDCG@10 百分制依次为 **45.9 / 48.0 / 63.6**，[BGE-M3 论文表 1](https://arxiv.org/pdf/2402.03216#page=6)稠密通道为 **62.7 / 56.9 / 72.8**。这些是各自论文里的单语言文档检索结果，不能换算为跨语言电影匹配或推荐收益。Qwen 模型卡声明支持 100 多种语言，本轮未采用同口径三语分数。首选 E5 的依据是轻量和部署成本，中文等检索指标的差距值得保留 BGE 对照。

| 完整 float32 向量 | 5,000 部 | 50,000 部 | 100 万部 |
|---|---:|---:|---:|
| 384 维 | 7.32 MiB | 73.24 MiB | 1.43 GiB |
| 1024 维 | 19.53 MiB | 195.31 MiB | 3.81 GiB |

计算取 4 × 维度 × 作品数。384 维节省 62.5% 的纯向量空间。表外还有行、键、JSONL、缓存、备份和索引开销。[现有后端自编基准](../agent/semantic-retrieval.md)中 10,000 条 384 / 1024 维向量实际约为 22 / 58 MB，仅电影部分的索引约为 6 / 14 MB。不能将这些数字视为预训练模型实测。

面向 24 GB 以上显存、32 GB 内存的目标机器，建议先用 CUDA FP16、批量 32，按长短文本分别记录峰值显存和吞吐再增加批量。CPU FP32 从批量 8 开始，优先用于离线补算。不同精度分空间，CPU 补算不能直接混入 CUDA 空间。当前 PyTorch 报告 RTX 5080 Laptop GPU、16,275 MiB，本轮仅验证微型自编模型的 CPU 和 CUDA 路径，没有实测 E5 权重的吞吐、显存或质量。未下载预训练权重。

## 现有链路和复用位置

1. [来源登记](../../app/catalog/permissions.py)分别约束存储、展示、向量化、再分发等用途。[文本导出](../../app/catalog/texts.py)重建获批 Media，复核文本哈希、来源和当前审核，不读取展示资料。字段次序由 [TEXT_FIELDS](../../backend/domains/media.py) 决定，格式由 [semantic-text-1](../../app/catalog/media.py) 固定。只有 embed、redistribute、具体字段和允许导出全部放行，才可将文本交给编码工具。不得自行从 catalog.jsonl 拼接。
2. [本地工具](../../ml/semantic_pipeline.py)直接消费上述格式。本阶段额外限定 synthetic，复用 [Encoder、vectors 和 SQLite 缓存机制](../../ml/research/embedding.py)，同一份研究代码不代表共享任何研究缓存、训练数据或权重。新版把配方写入空间版本。操作方法见[交接说明](embedding_handoff.md)。
3. [导入器](../../app/catalog/embeddings.py)依据指定模型、版本和维度校验格式，数据库阶段再检查当前批准状态、embed 许可和文本摘要。重复向量可幂等，冲突向量拒绝。每作品每空间仅保留一条向量，历史重放存在缺失风险。新文件不含撤回作品不会自动删除库内旧向量，须按[来源许可](../agent/source-permissions.md)另行撤回、清理导出物、缓存、备份及数据库副本。
4. [pgvector](../../app/db/embeddings.py) 按空间分离。[SemanticRetrieval](../../app/catalog/semantic.py) 仅查询通过同版本审核且语义哈希一致的作品，沿用频道、标签、时长、排除规则。5,000 部建议先精确余弦计算。可选每频道 halfvec HNSW，最多 4,000 维。无索引、候选不超过 2,000 或索引召回不足时走精确回退。近似结果重算相似度仍可能漏候选，扩容前需对精确前 K 复测召回。
5. [应用策略](../../app/personalization/engine.py)已有基于喜欢向量的同频道查询，使用最近至多五个兴趣，每个至多 100 邻居，再交给 [semantic 标签策略](../../app/personalization/strategies.py)。这条路径不自动替换 Structured V2。Movie、Anime、TV、Game 可复用同一配方和获批文本格式，键中游戏写作 game。现有对外推荐和语义筛选只覆盖 movie、anime。统一坐标不等于开放跨域查询。自然语言在线查询还需要另行批准查询编码或预计算主题原型。

## 现有 Wikidata 能回答什么

本轮仅参考[已验收汇总](phase24d_results.md)、[目录诊断](../agent/real-catalog-validation.md)、[适配器](../../ml/adapters.py)和[结构化字段统计](phase25a_protocol.md)，没有读取真实逐片内容、生成向量或向模型发送数据。

- 5,000 部都有展示名，4,202 部有中文展示名。标题、原名和别名有助于同名、译名或词面近似检索，但也容易混淆翻拍和同名作品，不能证明故事接近。
- 4,458 部有获批类型，542 部没有。全目录仅 310 种类型组合，4,881 部的组合与其他电影重复。若仅编码规范化类型，同组合必然使用同一输入，无类型没有文本。向量化不能凭空增加组内信息。
- 导演、公司、系列、年份与时长可交给已有结构化策略。它们没有进入当前语义文本白名单。P921 仍暂缓，适配器不提供剧情简介或自由标签。不得把导演、年代等转述成推测剧情，也不使用 LLM 补全题材。现有字段不足以可靠验证情节、主题、氛围或游戏玩法相似度。
- 当前 Wikidata 仅获批 store、display。若未来需要简介，先按来源、语言、字段、用途记录权利、修订、期限和回收办法，再评审 embed、redistribute、字段和导出。即使以后补齐上游许可，本阶段命令仍拒绝真实来源，需单独评审放开。

## 下一次评估

先用自编且有人审阅的三语样本，分别建立同作品异译、同名不同故事、同类型不同叙事及跨媒体相似设定的正反例。按作品和系列隔离测试，分别报告中英日单语和跨语言 Recall@K、nDCG@K、缺字段分组、截断率、CPU/GPU 吞吐与峰值资源。按固定候选集比较标题、标题加类型、获准简介的增量。只有取得适用许可和独立反馈标签后，才对照冻结的结构化基线评估新增召回、重排和冷启动效果，再决定是否融合。索引召回、语义匹配和推荐相关性分别验收。
