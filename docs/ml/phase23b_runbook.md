# Phase 2.3B · 本机复现

从 Prism 仓库根目录的 PowerShell 执行。先看[冻结协议](phase23b_protocol.md)、[数据许可与隔离边界](data_sources.md)和[结果](phase23b_results.md)。生产 API 不导入本模块。无须数据库服务、外部 API、网页抓取或任何应用目录。不要运行旧版真实测试命令。

## 环境与输入

使用 [2.3A 的既有环境](phase23_runbook.md)，Windows x64、Python 3.13.15、PyTorch 2.11.0+cu128、Transformers 4.57.6。依赖清单为 `ml/requirements-research.txt` 与其中引用的 benchmark 文件，PyTorch 单独安装。普通回归测试用自建样本和内存编码器，研究 CLI 的 synthetic 模式使用本地真实编码器处理合成文本。

- 输入为已批准的 `ml/raw/ml-32m/movies.csv` 与 `ratings.csv`，校验沿用 2.2 的摘要、行数和主键检查。禁止替换为其他来源。
- 仅用本地 `ml/raw/5617a9f61b028005a4858fdac845db406aefb181/` 下的 BAAI/bge-m3，沿用 2.3A 的 SHA-256 校验、CLS 池化、128 tokens、GPU FP16 或 CPU FP32、float32 输出与 L2 归一化。缺少可用向量和模型时应停止。CLI 不下载任何内容。
- 2.3A 同模式的 `vectors.sqlite` 以只读方式附加到独立的 2.3B 缓存。全量再复用本轮开发缓存，旧全量条目优先。键由模型、不可变修订、含设备的配方、维度与输入文本摘要组成。仅对未命中且非空的不同文本编码。没有评分、目标、用户标识或人群权重进入编码器。先开发再全量，保持相同填充批次和缓存复用顺序。跨设备、库版本和浮点精度可能有小差异。

## 命令

默认 pytest 收集与下列四组 unittest 命令均可独立运行。使用 pytest 时，若研究环境中尚未安装，可先执行 `& $py -m pip install pytest==9.2.0`。仅做回归检查时无需运行实验。

```powershell
$py = ".\ml\raw\v23\Scripts\python.exe"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:HF_HUB_OFFLINE = "1"
$env:HF_HOME = "$PWD\ml\raw\hf"
$env:MLFLOW_DISABLE_AGENT_HINT = "1"
$env:OMP_NUM_THREADS = "1"
$env:OPENBLAS_NUM_THREADS = "1"
$env:MKL_NUM_THREADS = "1"
& $py -m pip check
& $py -m pytest -q tests/ml
& $py -S -m unittest discover -s tests/ml
& $py -m unittest discover -s tests/ml/benchmark -v
& $py -m unittest discover -s tests/ml/research -v
& $py -m unittest discover -s tests/ml/diagnostics -v
& $py -m ml.diagnostics --mode synthetic
& $py -m ml.diagnostics --mode development
& $py -m ml.diagnostics --mode full
& $py scripts/check_scope.py
```

每一步成功后再继续。全量前检查可用内存和显存，参考本次开发峰值和全量目录规模。可用 `--output ml/raw/phase23b-replica` 为三次调用指定同一个新目录复现首次运行，不删除既有制品。默认根目录 `ml/raw/phase23b/` 内的 `tracking.db` 为本地 MLflow，实验 `prism-validation-2.3b`。各模式分别保存内容缓存和按 run ID 分开的聚合文件。自动化测试不需要 2.3A 缓存、真实评分或权重。

## 输出与口径

只交接 `<根目录>/<mode>/<run_id>/benchmark_report.json`。MLflow 副本为 `<根目录>/artifacts/<run_id>/artifacts/benchmark_report.json`。数值行指标的 MLflow 键为 `<model>.<field>`，step 等于反馈量。只比较相同协议、划分和模式。不要把五个预算或各模型的用户数相加。

- 沿用 [1.0 行结构](benchmark_report.md)和 [2.3A 双参考字段](phase23_runbook.md)。顶层 `protocol_id=phase_2_3b_v1`、`evaluation_split=validation`、`reference_model=als_tuned`、`evaluation_mode=full_catalog`。旧 ALS 差值仍相对原版 32 维 ALS。调参 ALS 固定上轮胜出配置，本轮没有搜索 ALS。不可得数值为 null。
- 共 19 × 5 行。每行增补 `recall_at_K`、`hit_rate_at_K`、`oracle_ndcg_at_10_from_K` 和 `ranking_gap_from_K`，K 为 50、100、200。主档 gap 附 `_ci_low` 与 `_ci_high`。无标签用户不进入这些指标。只对实际前十计算原版列表指标。
- `primary_comparisons` 是主档相同有标签用户的配对 NDCG 差值与区间。`popularity_groups[model]` 给出 head、middle、tail 三档正例数、组内微平均 Recall 和曝光率。`fusion_validation` 含热度、纯语义和四个加权配置，`selected_fusion` 为主档分数最高者。RRF 独立比较，不参加选权重。
- `representations` 记录各 BGE 输入的不同非空文本数与新编码数，`embedding` 保留原合并字段元数据。`model_family=content` 包括两种表示的纯内容 RRF。只有这些行的 `uses_population_interactions` 为 false。混合行均使用训练人群热度。零反馈时纯内容回退到固定随机序，协同和混合回退到热度。
- P50/P95 毫秒从模型单用户打分计至返回屏蔽后的前十，包含 RRF 的全目录排名成本，排除单独计算前 200、指标、数据库与网络。每个共享表示只建一次，行内 `training_seconds` 复用对应的建表耗时，组合时包含所需两侧初始化，不能跨行累加。`preprocessing_seconds` 包含缓存准备。BGE 缓存命中耗时不能当成冷编码成本。
- `model_size_mb` 是推理数组的十进制 MB，不含 BGE 离线权重、ALS 训练用户因子或框架。阶段 `peak_memory_mb` 为建模和查询期间绝对 RSS 采样峰值的较大者，含公共数据，约 25 ms 采样可能漏峰。`peak_vram_mb` 为同阶段 PyTorch 已分配峰值，不含驱动、保留池和其他应用。进程 `peak_rss_mib` 由操作系统提供。未把计时结果解释为生产延迟。
