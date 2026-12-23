# 给 Claude 的离线向量交接 · Phase 2.6A

[选型、接口边界和后续评估](phase26a_semantic.md) · [后端约定](../agent/semantic-retrieval.md) · [许可](../agent/source-permissions.md)

**仅限自编 synthetic 导出。** 输入来自后端审核过的 export-texts，另从可信导出报告取得 SHA-256。文件中自称的许可、调用方自行计算的摘要都不能证实数据权属。工具没有数据库连接，无法知道离线期间的许可撤回。不可将真实数据改名为 synthetic，禁止读取研究向量库或真实目录。当前命令不提供绕过来源限制的选项。

## 无网络复验

在仓库根目录运行。编码环境只需 NumPy 即可跑接口替身。实际本地 E5 请按目标 CPU 或 CUDA 安装 PyTorch，版本见 [requirements-semantic.txt](../../ml/requirements-semantic.txt)。推荐用独立离线环境，本次复用已有解释器。测试使用临时目录，两套 Python 分别运行编码工具及后端解析器。无需服务或数据库。

```powershell
$py = '.\ml\raw\v23\Scripts\python.exe'
$appPy = '.\ml\.venv\Scripts\python.exe'
$env:HF_HUB_OFFLINE = '1'
$env:PYTHONIOENCODING = 'utf-8'
& $appPy -m tests.ml.check_semantic_pipeline --encoder-python $py
& $py -m pytest -q -p no:cacheprovider tests/ml/semantic
```

[联调脚本](../../tests/ml/check_semantic_pipeline.py)让四条原创中英日样例经过后端 `ApprovedText → _line`、新 CLI、后端 `_check_space → parse`。覆盖 movie、anime、tv、game。32 维 SHA-256 替身仅验证格式，首次编码 4 条，再跑编码 0 条、复用 4 条。两次输出 SHA-256 均为 `356ac3089fa439ded6c3c55c8f7bd9a51527bfb4713bd363b25a3beab99194ed`。未执行 PostgreSQL 导出、导入、权限变更或索引构建。

## 本地批处理

仅在已有获批的自编导出和导出报告时使用。以下为 PowerShell 示例，输出必须指向新文件。替身与 E5 是两个独立空间。

```powershell
$py = '.\ml\raw\v23\Scripts\python.exe'
$env:HF_HUB_OFFLINE = '1'
$texts = '.\ml\raw\semantic\texts.jsonl'
$sha = (Get-Content -Raw '.\ml\raw\semantic\export-report.json' | ConvertFrom-Json).sha256
$cache = '.\ml\raw\semantic\cache'
& $py -m ml.semantic_pipeline $texts --sha256 $sha --encoder fixture --batch-size 2 --cache-dir $cache --output .\ml\raw\semantic\fixture.jsonl
```

预训练插件需要提前在可信的纯本地目录放入[固定修订](https://huggingface.co/intfloat/multilingual-e5-small/tree/fd1525a9fd15316a2d503bf26ab031a61d056e98)的 `config.json`、[tokenizer.json](https://huggingface.co/intfloat/multilingual-e5-small/blob/fd1525a9fd15316a2d503bf26ab031a61d056e98/tokenizer.json) 和 [model.safetensors](https://huggingface.co/intfloat/multilingual-e5-small/blob/fd1525a9fd15316a2d503bf26ab031a61d056e98/model.safetensors)。不随代码分发。本地插件在首次加载时验证权重和分词器的固定 SHA-256，配置文件字节摘要进入配方。不得混放适配器或使用未经审查的配置。只从本地加载，不使用远程推理或回退下载，参见 [Transformers 离线说明](https://huggingface.co/docs/transformers/v4.57.0/en/installation)。

```powershell
$model = '.\ml\raw\semantic\e5-small-fd1525a'
& $py -m ml.semantic_pipeline $texts --sha256 $sha --encoder e5-small --model-dir $model --device cuda --batch-size 32 --cache-dir $cache --output .\ml\raw\semantic\e5-cuda.jsonl
```

- 按[E5 官方对称相似度配方](https://huggingface.co/intfloat/multilingual-e5-small)，两端都在模型内部加 `query: `，不改变原始 content_hash。含前缀和特殊符号最多 512 tokens，超出截断。依据 attention_mask 做 FP32 均值池化，统一输出 384 维 L2 单位向量。长简介尾部可能丢失，截断策略变化须新版本。
- CPU 换用 `--device cpu --batch-size 8` 和新输出文件。CUDA 使用 FP16，CPU 使用 FP32，两者隔离。离线测试使用临时随机初始化的单层 BERT 和自编分词器，验证输入前缀、池化、截断和跨设备余弦误差。正式预训练文件尚未实跑，不承诺跨硬件逐字节相同。
- 命令成功后标准输出为 JSON 报告，含输入和输出摘要、行数、新计算的不同文本数、复用行数、编码配方、模型名、版本和维度。保留报告和导出批次对应关系。将 embedding_model、model_version、dimension 分别与获批空间的 `--model`、`--model-version`、`--dimension` 核对。不得仅取权重修订号作为版本。将来经授权的导入仍须经过后端许可和当前文本一致性检查。

## 版本、缓存和恢复

1. 输入严格遵守 JSONL 1.0 的十个字段，采用 `semantic-text-1`。在缓存和模型前校验文件摘要、来源和键、审核版本、允许字段、正文顺序和摘要。内容哈希只覆盖未经改写的 semantic_text UTF-8 字节，不加 BOM 或行尾换行。未知来源、重复键、空文本、不符或混合批次整批拒绝。
2. 输出沿用七个字段 schema_version、item_key、embedding_model、model_version、dimension、content_hash、embedding。插件遵守 [Encoder](../../ml/research/embedding.py) 协议，提供 name、revision、dimension、recipe 与 `encode(list[str])`，返回按行排列的数值矩阵。Python 接口是 `ml.semantic_pipeline.encode_export(path, sha256=..., output=..., cache_dir=..., encoder=..., batch_size=32)`。只接入经过审查的本地插件。
3. 模型版本由不可变修订、文本格式、归一化版本和完整配方摘要组成。配方包含来源隔离、维度和插件配方。E5 另记前缀、池化、长度、设备精度、库版本与配置摘要。更换权重、分词、池化、截断或精度须另建空间，禁止用同模型名和版本覆盖旧维度。
4. 独立缓存 `prism-synthetic-v1.sqlite3` 按空间与文本 SHA-256 复用。重复输入、不同作品的同一文本和仅变审核版本都无需重算。同一批次内去重，分批提交，失败后重跑可复用已完成批次。每次交付当前快照的全量文件，增量只发生在编码环节，不能用文件行差判断撤回。未出现在当前导出的条目不再写出，旧缓存不自动清理。仅用专用缓存目录，按单写入者运行。
5. 保留输入文本用于完整预检，矩阵按至少 1,024 行的窗口分配，推理受 batch-size 限制。特别大的文本集需另评估内存或按上游授权分批导出。输出同目录临时文件写完并同步后用硬链接一次发布，拒绝覆盖。目标文件系统须支持硬链接。工作区中的输出和缓存仅允许 ml/raw/ 下的路径，不得提交。

[旧版交接命令及样例](https://github.com/Seiitsu77/Prism/blob/7ca4b5968dc82fcd893df9088476b81c26a2251a/docs/ml/embedding_handoff.md)仅供复现。旧版 `ml.research.fixture` 保留历史合成样例和研究复现用途。它直接构造 Media，版本不含完整配方。新交接统一用本页的导出文件入口。
