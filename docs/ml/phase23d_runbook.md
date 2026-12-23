# Phase 2.3D · 复现与审计手册

先读[冻结协议](phase23d_protocol.md)、[数据使用边界](data_sources.md)、[验证与确认结果](phase23d_results.md)和[选型记录](final_model_selection.md)。从仓库根目录运行。所有训练、向量和用户级评估只限本机研究。生产引擎、应用、前端和共享契约均无需变更。

## 环境与输入

沿用 [2.3C 本地研究环境](phase23c_runbook.md) 和 `ml/requirements-multistage.txt`。Windows 11 x64、Python 3.13.15、PyTorch 2.11.0+cu128、implicit 0.7.3、LightGBM 4.6.0、MLflow 3.19.0。没有新增依赖。普通测试仅使用合成数据和内存编码器，CLI 的合成模式用本地缓存或已批准的离线 BGE。

- 已批准的 `ml/raw/ml-32m/movies.csv` 与 `ratings.csv` 沿用 2.2 完整摘要、主键、顺序和计数校验。不要重新运行 2.2 的真实测试命令。开发、全量均在构造验证样本前剔除原测试桶。训练、开发与历史建模的用户和时间限制见协议。
- 对应模式的 `ml/raw/phase23c/<mode>/vectors.sqlite` 以只读方式附加，按修订、模型、维数、设备配方和内容摘要匹配。未命中文本仅允许本机固定 BAAI/bge-m3 修订 `5617a9f61b028005a4858fdac845db406aefb181`。无网络回退。不同设备、向量缓存和库版本可能有浮点差异。
- 全量需要 ML 与 backend 源码干净、可用 RAM 至少 8 GiB 和可用 CUDA 显存至少 4 GiB。开发先做资源估算。使用 CPU 单线程 BLAS、ALS 八线程、LightGBM 训练四线程和单线程预测。无 GPU 时合成测试可在 CPU 上运行，禁止为全量静默换模型。

## 命令

按顺序检查，每步成功后再继续。常规回归到范围检查为止。三个实验命令列出首次执行顺序，完整选型在本机已经执行一次。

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
python -m unittest discover -s tests/ml/selection -v
python scripts/check_scope.py
& $py -u -m ml.selection --mode synthetic
& $py -u -m ml.selection --mode development
nvidia-smi --query-gpu=name,memory.free,utilization.gpu --format=csv
& $py -c "import psutil; print(psutil.virtual_memory())"
# 首次全量执行记录。已有锁或报告时只读核对。
& $py -u -m ml.selection --mode full
```

默认输出目录 `ml/raw/phase23d` 被 Git 忽略。合成和开发可通过 `--output` 指向新研究目录。全量只接受默认目录，独占创建 `phase_2_3d_v1.lock`，不覆盖原实验。保留失败状态和锁。训练或流程异常先审计本地 MLflow 的失败阶段，不能以改名、换目录或删除锁重复查看真实选型与确认结果。

## 单次选型和确认

1. 历史基础只使用 2018 年前的训练用户。排序用户首次评分不早于 2018 年，180 天标签窗口须在 2020 年前结束。先构造候选和特征再取标签交集。复用 2.3C 主树，跳过旧版特征消融。重建 T 前验证模型，拟合稀疏 ItemKNN，不重训原 32 维 ALS。
2. 只对完整验证运行一次决策。在构造确认请求前，将参数、Git 版本、全部验证行和决策写入 `full/<run_id>/selection.json`，并把文件及其 SHA-256 记录到本机 MLflow。只复用已冻结的模型与目录，不重新拟合。
3. 确认仅取符合协议的新用户。检查与 T 前任何事件、排序用户、验证用户、原测试桶的交集。无有效人群则标 pending，隔离断言失败直接停止。只评主档选定方案、调参 ALS 和热度，名称去重。确认记录在同一运行的独立 confirmation 节点，不混入选型表。
4. 报告路径为 `<mode>/<run_id>/benchmark_report.json`，MLflow 制品为 `artifacts/<run_id>/artifacts/`。数据库 `tracking.db` 中的实验为 `prism-selection-2.3d`。数值指标用 `<model>.<field>`，确认额外加 `confirmation.` 前缀，step 等于反馈预算。检查 runs 状态、metrics 与 JSON 一致，制品副本字节一致。以下只读命令校验封存。

```powershell
@"
import hashlib, json, pathlib
root = pathlib.Path("ml/raw/phase23d")
p, = (root / "full").glob("*/benchmark_report.json")
report = json.loads(p.read_bytes())
copy = root / "artifacts" / report["run_id"] / "artifacts"
assert p.read_bytes() == (copy / p.name).read_bytes()
sealed = (p.parent / "selection.json").read_bytes()
assert sealed == (copy / "selection.json").read_bytes()
assert hashlib.sha256(sealed).hexdigest() == report["selection_sha256"]
source = report.get("source_run_id", report["run_id"])
for k, v in json.loads(sealed).items():
    assert (source if k == "run_id" else report[k]) == v
if source != report["run_id"]:
    assert sealed == (root / "full" / source / "selection.json").read_bytes()
print(report["selection"]["selected"], report["confirmation"]["status"])
"@ | & $py -
```

## 本轮写入故障与只读复核

计算运行 `36b10a36cec04911add28ad28350ef6f` 已封存选型，完成确认并成功记录 113 个确认数值。随后旧跟踪函数尝试新建已存在的封存目录，触发 FileExistsError。该运行保留 FAILED 状态。现用 `ml/selection/report.py` 接受已存在的目录，聚合文件仍独占新建。封存文件不可覆盖。合成测试覆盖了这个场景。

已执行一次 `& $py -m ml.selection.recover --source 36b10a36cec04911add28ad28350ef6f`。该命令只整理原始聚合量，不导入评分数据、不训练、不重新选择、不再打开确认人群。它校验封存 SHA-256 和 MLflow 副本，从原记录逐键取确认数值，缺必要指标时失败。独立的汇总运行 `882e3e7ff53344488930b542afa88eef` 标记 report_only，source_run_id 指向原计算。请读取此报告，勿再次执行恢复。验证行、选型和模型版本与原封存相同，确认数值与原记录逐项一致。

未持久化的全程 RSS、全程显存、纯运行和预处理耗时为 null。source_elapsed_seconds 是原始 MLflow 起止时间之差，包含写入失败开销。封存保留每条路径的构建时间、大小、阶段峰值和延迟。环境与划分详情未写入原最终 JSON，恢复时不从其他运行补值。研究环境、控制台人口核对和结果限制见实测报告。下节描述正常流程，恢复报告不含 training、inference_resources、详细确认阶段计时等未落盘节点。

## 如何解释报告

- [schema 1.0](benchmark_report.md) 顶层使用 `protocol_id=phase_2_3d_v1`、`evaluation_split=validation`、`evaluation_mode=full_catalog`、`reference_model=als_tuned`。验证 results 为 6 × 5 行，模型与预算是联合键。原 ALS 未评估，旧版 `ndcg_delta_vs_als` 与 `delta_ci_*` 为 null。调参 ALS 用 `ndcg_delta_vs_reference` 和 `delta_vs_reference_ci_*`。分类见 model_family、personalized 和 uses_population_interactions。热度依赖人群统计且不读个人偏好。
- `ndcg_at_10`、`ndcg_delta_vs_popularity` 使用全体有标签用户。错配比较只用有至少一个有效供体的用户。按预算生成五次盲置换，不因碰撞改派。先按目标正例否决冲突，再在每人内部平均。正预算的 shuffle_pairs 与 vetoed_pairs 之和为 5 × n_labeled。matched_ndcg_at_10 与 shuffled_ndcg_at_10 共用 shuffle_users。personalization_gain 是前者减后者，personalization_relative 以乱序均值为分母。零反馈相关字段为 null，抽样相对分母为零时不报该区间。
- 复用供体的原始通道预测，所有通道按接收者重算掩码、排名、融合和树特征。无画像随机回退重置为接收者 ID。只在内存里保存用户级观测。tail_users 与 tail_positives 记录尾部相关性分母和目标量。shared_pairs 和 disjoint_pairs 依据真实可见集合划分，不依赖目标。零反馈不按兴趣交集分层。
- retrieval 与 latency 分别给出候选、完整路径的实测串行 P50/P95，单位毫秒。计时不含离线指标、读取与日志。单路取 200 后直接取前十，树需额外计算均值和双兴趣分、构造特征并重排。training_seconds 逐路径计算，不能跨预算相加。training 节点单列历史拟合、样本构建、树模型。一次性预处理、全量验证阶段与确认耗时分列。
- model_size_mb 是主要推理状态估算。树路径含当前协同模型、热度、TF-IDF、BGE 矩阵、类型列表紧凑 JSON 和树文本。省略训练用户向量、历史模型、通用目录、框架和离线编码器。peak_memory_mb 为构建阶段绝对进程 RSS 峰值，约 25 ms 采样，受同时存活对象影响。peak_vram_mb 使用 PyTorch 已分配峰值，CPU 阶段为 null。inference_resources 给出联合评估峰值。peak_rss_mib 是系统记录的进程高水位。MB 为十进制，MiB 为二进制。
