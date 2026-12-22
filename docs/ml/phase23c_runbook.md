# Phase 2.3C · 离线复现与验收

先读[冻结协议](phase23c_protocol.md)、[数据使用边界](data_sources.md)和[实测结果](phase23c_results.md)。仅在研究机运行。无需应用服务、生产数据库或其他功能分支。不要运行真实测试集命令，不将权重、向量、原始评分或单人预测写到应用。

## 本地准备

在仓库根目录用 PowerShell。沿用 [2.3A 环境](phase23_runbook.md) 和 [2.3B 缓存](phase23b_runbook.md)。本机为 Windows x64、Python 3.13.15、PyTorch 2.11.0+cu128、Transformers 4.57.6、implicit 0.7.3、MLflow 3.19.0、LightGBM 4.6.0。研究依赖清单为 `ml/requirements-multistage.txt`，PyTorch 按原环境单独安装，pytest 9.2.0 用于测试。已有研究环境只需在缺少 LightGBM 时执行 `& $py -m pip install --disable-pip-version-check --only-binary=:all: lightgbm==4.6.0`。

- 开发与全量模式读取已批准的 `ml/raw/ml-32m/movies.csv` 和 `ratings.csv`，沿用 2.2 校验。验证人群按 ID 先剔除测试桶再构造请求。历史流程另取训练桶。全量人口或训练矩阵规模不符时停止。
- 同模式下按 2.3A、2.3B 顺序只读附加旧 SQLite 缓存，复制到新根目录下的 `<mode>/vectors.sqlite`，已有键优先。只有模型、修订、含设备的配方、维数和文本摘要全匹配才复用。历史与验证目录的标题和类型编码可共享，IDF、热度和交互模型分别拟合。无缓存时仅允许既有的本地 BAAI/bge-m3 修订 `5617a9f61b028005a4858fdac845db406aefb181`，加载前核对权重摘要。未命中文本按原配方本地编码。跨设备、缓存、批次和库版本可能有浮点差异。
- 测试只使用合成数据和内存替身。CLI 的 synthetic 使用合成记录与本地 BGE 编码或其缓存。全量前检查可用 RAM ≥ 8 GiB、显存 ≥ 4 GiB。先运行开发模式评估成本。目录评分按请求进行，交互矩阵为 CSR，RecVAE 仅密集化当前批次。

## 执行顺序

```powershell
$py = ".\ml\raw\v23\Scripts\python.exe"
$env:Path = "$PWD\ml\raw\v23\Scripts;$env:Path"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:HF_HUB_OFFLINE = "1"
$env:HF_HOME = "$PWD\ml\raw\hf"
$env:MLFLOW_DISABLE_AGENT_HINT = "1"
$env:OMP_NUM_THREADS = "1"
$env:OPENBLAS_NUM_THREADS = "1"
$env:MKL_NUM_THREADS = "1"
& $py -m pip check
python -m pytest -q tests/ml
python -S -m unittest discover -s tests/ml
python -m unittest discover -s tests/ml/benchmark -v
python -m unittest discover -s tests/ml/research -v
python -m unittest discover -s tests/ml/diagnostics -v
python -m unittest discover -s tests/ml/multistage -v
python scripts/check_scope.py
& $py -u -m ml.multistage --mode synthetic
& $py -u -m ml.multistage --mode development
nvidia-smi --query-gpu=name,memory.free,utilization.gpu --format=csv
& $py -c "import psutil; print(psutil.virtual_memory())"
& $py -u -m ml.multistage --mode full
```

逐项确认通过。默认输出到 Git 忽略的 `ml/raw/phase23c`。每次运行创建新 ID。独立重现可在三个 CLI 命令均追加 `--output ml/raw/phase23c-replica`，选用未使用的目录。无需清除旧运行。若无 CUDA 或可用显存不足，真实实验自动切到 CPU，去掉 RecVAE 和对应消融，保留其他权重比例。也可显式指定 `--without-recvae`。查看 `environment.device` 与 `params.recvae_cycles`，降级结果单独报告。无有效组内正负对时只输出确定性方法。依赖缺失、缓存损坏、人口偏移或运行中内存不足应先排障，保留失败记录。

## 如何核对报告

本地 MLflow 实验 `prism-validation-2.3c`，数据库为输出根目录下的 `tracking.db`。检查 `runs` 表状态为 FINISHED，`<mode>/<run_id>/benchmark_report.json` 与 `artifacts/<run_id>/artifacts/benchmark_report.json` 逐字节相同。数值行指标记录为 `<model>.<field>`，step 为反馈预算。只使用聚合报告。完整配置有 28 × 5 行，包括 8 种纯内容策略。不同模型和预算共享验证人群，人数不能相加。

- [schema 1.0](benchmark_report.md) 保留双 ALS 对照、`protocol_id=phase_2_3c_v1`、`evaluation_split=validation`、`evaluation_mode=full_catalog`、`reference_model=als_tuned`。`delta_ci_*` 对原 ALS，`delta_vs_reference_ci_*` 对调参 ALS。`primary_comparisons` 按 model 减 baseline 计算，主档每对有 4 种 metric，需同时按指标名筛选。
- `recall_at_K`、`hit_rate_at_K`、`oracle_ndcg_at_10_from_K`、`ranking_gap_from_K` 的 K 为 50、100、200。对重排序行，50 和 100 指取 200 池重排后的前缀。比较同一候选池时看 200。按预算核对 ltr、同池各消融及 ltr_mmr 与 weighted 的这三项 200 指标相同。ltr_als_pool 对照 als_tuned。
- `overlap` 只看预算 5。jaccard 按用户平均，unique.count 是仅该通道召回的用户与目标影片对数，fraction 的分母为 target_pairs，retained 为同深度 weighted 输出保留数。前十和各深度的 top_10pct 包含 top_1pct，和 long_tail 互补。多样性为前十的平均类型 Jaccard 距离。
- `retrieval_p50_ms` / `retrieval_p95_ms` 为获得候选的串行耗时，`latency_p50_ms` / `latency_p95_ms` 另计请求所需的额外通道、特征、预测与多样化。共享阶段按每次实测相加后取分位数，排除加载、指标和网络。零反馈虽走回退，仍计已计算的依赖。模型初始化与缓存热身会影响时延。
- 各行 training_seconds 为验证时依赖的基础组件构建时间与单个排序器拟合时间之和。另查 ranker_training 的 base_cost、example_build_seconds（含历史拟合）、total_seconds（再含全部排序器）及 ranker_costs，避免重复累计。model_size_mb 为推理所需主要数组与树文本，共享 BGE 矩阵只计一次，不含离线编码器、训练用户向量、Python 对象或运行库。特征消融仍走完整特征提取。
- peak_memory_mb 与 peak_vram_mb 是依赖组件构建阶段峰值的最大值。RSS 为进程绝对值，阶段采样间隔 25 ms。显存按 PyTorch 已分配峰值计，无 GPU 的阶段为 null。另有 inference_resources 和全程 peak_rss_mib。MB 用十进制，MiB 用二进制。runtime_seconds 覆盖预处理、训练和评估，不含启动及 MLflow 写入。
