# 本地基准与聚合报告 v1.0

在 Prism 根目录运行。Python 3.13 x64 的 Windows CPU 环境已验证。运行时和早期合成基线仍只需标准库。研究依赖单独安装，不加入 app 或 backend。授权边界见[数据台账](data_sources.md)，选择规则见[预注册协议](benchmark_protocol.md)。

## 复现命令

```powershell
python -m venv ml/raw/.venv
$py = ".\ml\raw\.venv\Scripts\python.exe"
& $py -m pip install -r ml/requirements-benchmark.txt
& $py -m pip check
& $py -m unittest discover -s tests/ml/benchmark -v
& $py -m ml.benchmark run --mode synthetic
```

仅在确认可用作本地研究后执行下一组。只有 download 命令请求网络。已有解压文件可跳过下载，把 `--data-dir` 指向同时含 movies.csv 和 ratings.csv 的目录。默认不接受其他版本、删节文件或重排的 CSV。下载时用临时目录，校验官方文件摘要后才发布这两个文件与 checksums.json，不覆盖现存目录。

```powershell
$env:SSL_CERT_FILE = & $py -c "from pip._vendor import certifi;print(certifi.where())"
& $py -m ml.benchmark.download --data-dir ml/raw/ml-32m
& $py -m ml.benchmark validate --mode full --data-dir ml/raw/ml-32m
& $py -m ml.benchmark run --mode development --data-dir ml/raw/ml-32m
& $py -m ml.benchmark run --mode full --data-dir ml/raw/ml-32m
```

首行是本机 Python 缺少可信根时使用的进程级 CA 配置，证书校验正常可省略。真实模式均校验完整源文件，开发模式缩减用户数，仍排序该模式下的全体合格作品。每 500,000 行读取一次，按官方 userId、movieId 排序检查重复键，检查跨块边界。只构建紧凑事件列、稀疏训练矩阵、稀疏内容向量及单用户候选分数。模型因子仅在内存中存在。不要把研究数据交给应用的导入器。

## 本机跟踪与交接

默认输出根目录 `ml/raw/benchmark/`，可用 `--output` 改为私有目录。每次成功运行打印报告路径。MLflow 使用该目录下的 SQLite tracking.db 和本地 artifacts，实验名为 `prism-movielens-2.2`。每次比较对应一个 run，指标名为 `<model>.<metric>`，step 为反馈量，曲线包含 5 个点。只跟踪配置、摘要、聚合指标与聚合 JSON，不记录单用户得分、用户编号、历史、原始表或模型。以下命令只供本机预览，运行实验无需 UI。

```powershell
$db = (Resolve-Path ml/raw/benchmark/tracking.db).Path.Replace('\','/')
.\ml\raw\.venv\Scripts\mlflow.exe server --backend-store-uri "sqlite:///$db" --host 127.0.0.1 --port 5000 --no-serve-artifacts
```

[MLflow CLI](https://mlflow.org/docs/latest/api_reference/cli.html) 提供跟踪页面。UI 只在用户选择启动时可用，使用完毕 Ctrl+C 停止。不要将服务暴露到外网。

## 前端读取约定

文件路径为 `<output>/<data_mode>/<run_id>/benchmark_report.json`。UTF-8 JSON，禁止 NaN 和 Infinity。只移交选定 run 的这一个聚合文件。Git 不跟踪它，报告不可用于还原个人画像。

| 顶层字段 | 含义 |
| --- | --- |
| schema_version、dataset | 字符串 1.0、MovieLens 32M。必须同时展示 data_mode，避免将合成结果误作真实测量 |
| data_mode、evaluation_mode | synthetic、development、full 三者之一。本轮只生成 full_catalog。未来 sampled_negatives 需要分开展示 |
| run_id、experiment、params | MLflow 标识、实验名、代码 SHA、脏工作区标志、模型版本、随机种子、参数、预算与源文件摘要 |
| environment、dataset_stats、split | 软件、硬件、数据统计、候选及分组计数。split.test.selected 含无标签用户 |
| als_validation、als_factors | 两次验证的维度、时间、NDCG@10 与所选维度 |
| preprocessing_seconds、runtime_seconds、peak_rss_mib | 预处理、截至评估完成的墙钟时间和整个 Python 进程截至该点的峰值工作集。耗时不含启动、最终写报告与上传本地制品 |
| results | 6 个模型 × 5 个预算共 30 行，按 model 与 feedback_budget 联合定位，不依赖顺序 |

| 行字段 | 含义 |
| --- | --- |
| model | random、popularity、jaccard、tfidf_genres、tfidf_title_genres、als |
| feedback_budget、n_users、n_labeled、without_labels | 0/1/3/5/10 条正反馈、匹配总人数、相关性分母和无合格标签人数 |
| ndcg_at_10、recall_at_10、hit_rate_at_10 | 有标签用户宏平均 |
| coverage_at_10、diversity_at_10、popularity_bias | 候选覆盖率、列表内类型距离和相对候选池的对数热度差。后者可为负 |
| empty_result_rate、unknown_item_fallback_rate、profile_fallback_rate | 空结果比例、无对应表示而忽略的可见支持项比例、整列回退比例。非个性化或零反馈时未知支持项比例无定义 |
| latency_p50_ms、latency_p95_ms、training_seconds | 单请求毫秒分位数和该模型一次训练耗时。相同模型各档复用训练时间，不能跨档求和。无训练模型只测初始化 |
| ndcg_ci_low、ndcg_ci_high | 单模型 NDCG@10 的 95% bootstrap 区间 |
| ndcg_delta_vs_als、delta_ci_low、delta_ci_high | 同档、同用户、该方法减 ALS 的差值及配对 95% 区间。与零反馈的比较反映回退策略 |

不可得的指标用 null，展示为空缺，不补成 0。运行 ID、资源测量与耗时会变化。复现关注固定数据、软件、划分和数值结果。
