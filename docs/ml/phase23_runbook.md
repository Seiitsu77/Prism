# Phase 2.3A · 复现与交付

先读[冻结方案](phase23_protocol.md)、[来源边界](data_sources.md)和[合成交接](embedding_handoff.md)。研究代码不依赖 API，生产引擎也不导入研究代码。2.2 的命令、结果与测试集保持独立。本轮不要对真实数据调用 `ml.benchmark run`。

## 一次性准备

在根目录的 PowerShell 使用 Python 3.13 x64。以下为本次 Windows CUDA 12.8 环境。没有 CUDA 时可在另一个环境安装对应 CPU 发行版并使用相同入口，未测量 CPU 全量成本。依赖、权重、研究向量、MLflow 和报告均在 Git 忽略的 `ml/raw/`。运行时不需要联网。准备阶段仅从官方包索引和固定 Hugging Face 版本下载软件与模型。

```powershell
python -m venv ml/raw/v23
$py = ".\ml\raw\v23\Scripts\python.exe"
& $py -m pip install -r ml/requirements-research.txt
& $py -m pip install torch==2.11.0+cu128 --index-url https://download.pytorch.org/whl/cu128
& $py -m pip check
$env:HF_HOME = "$PWD\ml\raw\hf"
& $py -m ml.research.download
```

[模型卡](https://huggingface.co/BAAI/bge-m3)注明 MIT。[固定版本](https://huggingface.co/BAAI/bge-m3/tree/5617a9f61b028005a4858fdac845db406aefb181)提供的 dense 模型文件为 `pytorch_model.bin`，SHA-256 为 `b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38`。下载与首次装入均校验。只用本地文件和 PyTorch 的 weights_only 加载，不执行模型仓库代码。未加载稀疏或多向量头。授权边界仅覆盖本轮本地实验，不能代替对输入数据和派生物的审核。

## 测试与实验

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:HF_HUB_OFFLINE = "1"
$env:MLFLOW_DISABLE_AGENT_HINT = "1"
$env:OMP_NUM_THREADS = "1"
$env:OPENBLAS_NUM_THREADS = "1"
$env:MKL_NUM_THREADS = "1"
& $py -S -m unittest discover -s tests/ml
& $py -m unittest discover -s tests/ml/benchmark -v
& $py -m unittest discover -s tests/ml/research -v
& $py -m ml.research --mode synthetic
& $py -m ml.research --mode development
& $py -m ml.research --mode full
& $py scripts/check_scope.py
```

普通测试使用合成数据和替代编码器，无须下载权重。三次研究 CLI 运行使用本地 BGE。后两条实验命令要求已获准、已校验的本地 `ml/raw/ml-32m/{movies,ratings}.csv`，可用 `--data-dir` 指向同版原始文件。没有自动数据下载。先看开发时耗与可用 RAM、显存再决定是否全量。若要重新计量冷缓存，指定全新私有 `--output ml/raw/phase23-replica`，不要删除已有制品。每个模式独立缓存。固定数据与种子，GPU 上开启确定性算法。比较数值时考虑平台、库版本、浮点和缓存命中差异。

## 报告结构与核对

默认输出 `ml/raw/phase23/<mode>/<run_id>/benchmark_report.json`，副本在 `artifacts/<run_id>/artifacts/`，本地 MLflow 实验名为 `prism-validation-2.3a`，跟踪库为同一输出根的 `tracking.db`。数值行字段按模型命名，step 为预算。另记录搜索试次与 RecVAE 验证曲线。训练中的最佳参数仅保存在内存，恢复后评估，不导出用户级观测、检查点或评分。

- 沿用[报告 v1.0](benchmark_report.md)基础字段，顶层增加 `protocol_id=phase_2_3a_v1`、`evaluation_split=validation`、`reference_model=als_tuned`。用户数取 `split.validation`。所有模式都为 full_catalog，必须同时展示 data_mode。旧面板可识别 30 行，但尚未保留新增字段。不要仅凭 full_catalog 相同将新旧报告混排。
- `popularity` 属 popularity，`als`、`als_tuned`、`recvae` 属 collaborative。这四者的 `uses_population_interactions` 为 true。`tfidf_title_genres` 和 `semantic_embedding` 属 content，该值为 false。共用的候选资格与评估热度偏差不作为内容模型的输入。
- 老字段 `ndcg_delta_vs_als`、`delta_ci_low/high` 始终以原始 ALS 为基线。新字段 `ndcg_delta_vs_reference`、`delta_vs_reference_ci_low/high` 使用同档调参 ALS。均为当前方法减基线。区间基于同一用户的逐人差值。不可用数值为 null。
- `training_seconds` 含模型初始化。调参 ALS 单行给出所选模型训练时间，新增搜索总时间在 `als_search_seconds`，含所有试次验证，不含原 ALS 训练。RecVAE 包含验证、检查点和早停。语义模型只做离线编码，时间含加载、内容哈希与缓存处理。`embedding.newly_encoded` 是新计算的不同文本数。
- `model_size_mb` 是在线评分所需的主要数组或网络参数的十进制 MB 估计，排除 Python 对象、临时工作区、隐式求解缓存、训练用户因子、优化器和已卸载的 BGE。语义模型计入候选向量表。该字段不代表下载体积。
- `peak_memory_mb` 是各阶段每 25 ms 采样的**绝对进程工作集**，含库、公共稀疏数据和分配器保留空间，可能漏掉瞬时峰值。调参阶段包含搜索。不可跨行相加。`peak_rss_mib` 是进程级 OS 高水位，使用 MiB。`peak_vram_mb` 是该阶段 PyTorch CUDA 最大已分配量，不含驱动、保留池或其他进程。CPU 行为 null。BLAS 单线程，调参 ALS 使用 8 个原生训练线程。
- `latency_p50_ms` 和 `latency_p95_ms` 为计算用户画像至返回屏蔽后前十的单用户耗时，含 GPU 返回 CPU，同一档内按用户取分位数。排除离线建表、指标、数据库、HTTP 和前端。零反馈测的是回退路径。
