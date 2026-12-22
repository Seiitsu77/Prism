# 给 Claude 的合成目录向量交接

仅供应用接口联调。不改 v2 契约，不连接数据库。接入时先在授权环境读取已审核目录，重新构造 `Media`。语义字段许可来自审核配置。不要相信输入 JSON 自带的许可声明、预生成的文本或扩展元数据。

## 本地生成

在[研究环境](phase23_runbook.md)中从仓库根目录运行。输出必须是新文件。前者不访问模型，后者需要本地已校验的模型。

```powershell
$py = ".\ml\raw\v23\Scripts\python.exe"
& $py -m ml.research.fixture --output ml/raw/phase23/fixture.jsonl
& $py -m ml.research.fixture --bge --output ml/raw/phase23/bge-demo.jsonl
```

两份文件中仅有三个自建合成示例，键为 movie:synthetic:101、movie:synthetic:102、anime:synthetic:204。文本对应 demo-1 目录审核放行 `title themes` 后的快照。用于测试的 32 维 SHA-256 派生向量只有格式意义，不能用于语义质量评估。真实编码器的合成示例为 1024 维，仍不是电影研究数据。两个模型不能混用。默认生成器的同一输入多次输出字节相同。

## JSONL 1.0

每行一个 UTF-8 对象，以下仅用两维单位向量展示格式。实际交接使用生成器。示例的哈希由指定两行文本计算。

```json
{"schema_version":"1.0","item_key":"movie:synthetic:101","embedding_model":"illustration","model_version":"example-v1","dimension":2,"content_hash":"fbdb9d80a2f4d985822c41dc44353d448ef3239813c025dcf9bd695f6a48c5f6","embedding":[0.6,0.8]}
```

1. 只接受预期版本、模型及不可变修订。使用 `(item_key, embedding_model, model_version, content_hash)` 判断是否已处理，同一文件禁止重复键。检查 `dimension` 为约定正整数、数组长度相等、每个元素为有限实数且范数接近 1。拒绝 NaN、Infinity 和布尔值。示例模型名不在导入许可清单内。
2. 按完整键查找当前在用、已获许可的 synthetic 记录。示例 101 的 `Media.semantic_text` 等于 Python 字符串 `"title: 雾港第九夜\nthemes: 悬疑"`。直接计算 `hashlib.sha256(media.semantic_text.encode("utf-8")).hexdigest()`，不加行尾换行、BOM、JSON 引号或额外清洗。使用它与行内摘要比对。文本为空则不输出，不得用零向量补一条。
3. 向量文件没有审批或来源修订字段，不能替代授权依据。消费方须在当前审核版本内校验，再自行关联来源修订与目录版本。撤回、授权变化或失配使旧向量失效。只对新增或变化的内容重新编码。维度、模型或配方变化时重建独立索引。
4. 调用 `ml.research.fixture.records(approved_media, encoder)` 可交接另一组已审核合成记录。入口先校验整批类型、来源与键，拒绝混入 ResearchMovie 或非合成来源。它不读取研究向量缓存。禁止把 MovieLens 数据、任何派生向量、协同因子或研究缓存交给应用导入器。

## 生成机制

实现 `ml.research.embedding.Encoder` 的插件提供名称、固定修订、维度、配方和批量编码函数。`vectors` 保留输入顺序，空文本对应全零占位，按内容去重，验证矩阵形状和有限性，归一化后写入独立 SQLite 缓存。键包含模型、修订、配方、维度和内容 SHA-256。每批事务提交，失败重跑可复用已完成批次。文本处理、池化、精度或截断规则变化时须更新配方并隔离缓存。BGE 在 GPU 使用 FP16，CPU 使用 FP32，输出为 float32。相同权重跨设备、驱动和填充长度可能有小幅数值差异。

应用数据库尚无本轮约定的向量导入流程。请由 API 团队决定审核失败处置、版本关联和失效策略。不要从本轮实验推导上线权重。
