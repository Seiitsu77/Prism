# Phase 2.1.1 · 主题匹配与媒体导出兼容性

起点为 `feature/recommendation` 的 `b9855bd`，工作区干净。修改前用两条自建记录复现了 Bangumi 标签和 TMDB 类型查询均返回空列表，以及零分钟、缺失元数据不能直接入库的问题。

## 修复与集成

- `backend/domains/ranking.py` 新增共享函数 `match_themes`。查询和目录采用相同的 NFC 与空白规范化。区分大小写，在独立存储的 themes、genres、tags 中任一精确命中即可入选。有主题时只展示实际命中的筛选词，没有主题时验证评分器所给的证据。没有语义扩展或模型调用。
- `backend/domains/media.py` 的 `Media.to_database_record()` 与 `ml/ingest.py` 的 `--database` 按迁移 0001 输出 media_items 列值。零时长转空，零评分次数保留。元数据和创建者分别导出为对象和列表。保留来源、修订号、原始零时长与未分类关联键，不推断关系或写关联表。原始记录不变，MovieLens 拒绝数据库导出。
- `backend/domains/__init__.py` 暴露 `MODEL_VERSION = "prism-prior-2.1.1"` 供快照记录，v2 items 不加字段。API 团队按[模式说明](schema.md)接入版本和导出结果。当前没有共享契约修改请求。
- `tests/ml/test_compatibility.py` 增加 8 项回归测试，包含从两个真实适配器到公开 recommend 的合成记录、限制条件、证据、版本、导出列、命令行及研究记录隔离。另更新 `docs/ml/schema.md` 和本报告。

## 复现记录

```powershell
git status -sb
git branch --show-current
git fetch --no-tags --no-recurse-submodules origin main:refs/remotes/origin/main feature/recommendation:refs/remotes/origin/feature/recommendation
git fetch --no-write-fetch-head --no-tags --no-recurse-submodules --refmap= origin 6421fb2f34a56ad159f56d0e20e7ab09da38f2af
git show 6421fb2f34a56ad159f56d0e20e7ab09da38f2af:app/migrations/versions/0001_initial.py
$env:Path = "$PWD\ml\.venv\Scripts;$env:Path"
$env:PYTHONDONTWRITEBYTECODE = '1'
python -S -c "import hashlib,subprocess,sys; data=subprocess.check_output([sys.executable,'-S','-m','ml.evaluate']); print(len(data),hashlib.sha256(data).hexdigest())"
git show 6421fb2f34a56ad159f56d0e20e7ab09da38f2af:app/migrations/versions/0001_initial.py | python -S -c "import sys; from backend.domains.catalog import CATALOG; block=sys.stdin.read().split('CREATE TABLE media_items (',1)[1].split('CONSTRAINT',1)[0]; columns={line.split()[0] for line in block.splitlines() if line.strip()}-{'created_at','updated_at'}; assert columns and all(set(item.to_database_record())==columns for item in CATALOG); print(len(columns),'columns match')"
python -S -m unittest discover -s tests/ml -p test_compatibility.py -v
python -S -m unittest discover -s tests/ml -v
python -m pytest -q -p no:cacheprovider tests/ml tests/agent tests/api tests/integration
python scripts/check_scope.py
git diff --cached --check
git diff --cached --stat
git diff --check origin/main...HEAD
```

35 项 ML 测试在禁用 site 加载后通过。完整 Python 套件 466 项和 59 个子测试通过，含既有 Phase 1 契约与跨频道流程。范围检查通过。改动前后本机基准输出均为 4146 字节，SHA-256 均为 `a666007d7cc2f0520a3e1df42e8ecdcb6e8f475cef1e7eb2f11897c9bd90e1a8`。

首次沙箱启动 PowerShell 出现 CreateProcessWithLogonW 错误 3，获准在沙箱外重试。无测试失败。保留既有 Starlette TestClient 关于 httpx 的弃用警告。当前 main 尚无 PostgreSQL 迁移。只读对照 API 已提交的 `6421fb2`，三个合成作品的 24 个导出列名均与 media_items 一致，两个自动时间戳列由数据库生成。没有连接或写入实际数据库。下一步由集成方在迁移环境用合成数据验证插入及快照版本回读。

---

# Phase 2.1 · 统一媒体记录、离线适配与评估

分支 `feature/recommendation` 从 `8c00b14` 干净快进至 `origin/main` 的 `7d3029e`。已确认集成提交在当前历史中。本阶段只推送本功能分支。

## 完成功能与架构

- 冻结并校验 Media，统一四个内部频道的来源键、可选字段、版本和来源快照。v2 仍只公开动漫和电影，演示三部作品与排除行为不变。运行时不导入离线包，没有数据库或训练依赖。
- 提供四个本地适配器、坏行和重复键诊断、同一文件的断点重放。外部字段默认不生成语义文本。MovieLens 仅接受研究电影表，拒绝个人记录，不接入应用目录。
- 将目录、召回、硬约束、评分和重排分开。默认按先验分数排序，可独立选择结构化标签相似度与系列去重。统一语义检索是可选候选来源。保留独立的内容、ALS、稠密检索、在线学习及混合实验，不预设赢家或权重。
- 两个频道各用 20 个合成候选和 4 个合成案例，对固定先验、Jaccard、仅标签消融分别回放 0/1/3/5/10 条可见反馈。检测支持集泄漏、重复输出和越界候选，输出 NDCG@10、Recall@10、覆盖率和空结果率。

## 变更文件

| 目录 | 文件 |
| --- | --- |
| backend/domains/ | `media.py`、`catalog.py`、`ranking.py`、`__init__.py` |
| ml/ | `__init__.py`、`adapters.py`、`ingest.py`、`evaluate.py`、`requirements.txt` |
| tests/ml/ | `test_media.py`、`test_adapters.py`、`test_evaluate.py`、`test_recommend.py` |
| docs/ml/ | `schema.md`、`data_sources.md`、`offline-experiments.md`、`progress.md` |

## 复现与验证

环境为 Windows PowerShell 下的独立 `ml/.venv`，Python 3.13.15。已有环境未带 pip，只有集成测试需安装 API 开发依赖。以下同步命令仅记录开始时的操作，验收测试无需再次快进。

```powershell
git status -sb
git branch --show-current
git fetch --no-tags --no-recurse-submodules origin main:refs/remotes/origin/main feature/recommendation:refs/remotes/origin/feature/recommendation
git merge-base --is-ancestor HEAD origin/main
git merge-base --is-ancestor origin/feature/recommendation origin/main
git merge-base --is-ancestor 7d3029e origin/main
git merge --ff-only origin/main
git merge-base --is-ancestor 7d3029e HEAD
$env:Path = "$PWD\ml\.venv\Scripts;$env:Path"
python -m ensurepip
python -m pip install --disable-pip-version-check -r app/requirements-dev.txt
$env:PYTHONDONTWRITEBYTECODE = '1'
python -S -m unittest discover -s tests/ml -v
python -m pytest -q -p no:cacheprovider tests/agent tests/api tests/integration
python -m pytest -q -p no:cacheprovider tests/ml tests/agent tests/api tests/integration
$first = python -S -m ml.evaluate
$second = python -S -m ml.evaluate
if ($LASTEXITCODE -ne 0 -or !$first -or $first -cne $second) { throw 'Benchmark failed' }
python scripts/check_scope.py
git diff --cached --check
git diff --cached --stat
git diff --check origin/main...HEAD
```

- 禁用 site 加载后 27 项 ML 单测通过，包含原有六步推荐结果与新增本地 CLI 进程测试。助手、API、跨频道集成测试独立运行 431 项通过。合并测试集共 458 项和 54 个子测试通过，包含模拟与本地 domains 引擎。没有运行浏览器或外部模型。
- 两个独立 Python 进程的基准 JSON 完全相同。范围检查通过。实际差异仍由集成负责人复核。
- 异常与警告：首次沙箱启动 PowerShell 出现 CreateProcessWithLogonW 错误 3，获准在沙箱外执行。FastAPI 的 TestClient 引入 Starlette 关于 httpx 的弃用警告，依赖调整交给 API 团队。测试未失败。TMDB 完整条款页面未能访问，未据此推断许可。

## 限制、集成要求与下一步

1. 当前无需改动共享契约。API 继续调用原入口，负责用户身份、已看排除、撤销与去重。系列筛选默认关闭。请集成负责人确认未来多主题规则、来源授权清单和重排时的顺序契约。
2. [内部模式和本地转换命令](schema.md)列出 PostgreSQL 表与 pgvector 接口建议。数据库由 Claude Code 团队负责。断点需调用方验证不可变文件与快照，当前不保存进度，不做数据库写入。
3. [来源台账](data_sources.md)按用途列出权限和未知项。只用合成输入验证格式，未验证全量上游文件、真实相关性和生产性能。无外部数据、模型权重或凭据进入提交。
4. 下一步先做字段和用途审查，冻结用户、时间、候选及反馈预算，再按[实验设计](offline-experiments.md)逐通道比较、逐路消融，验证跨域迁移，在验证集确定权重并独立报告测试结果。本轮没有生成向量、训练 ALS、更新真实用户偏好或部署模型。

---

# Phase 1 · 推荐引擎进展

分支 `feature/recommendation`，起始 HEAD 与 `origin/main` 均为 `3808810`，初始工作区干净。只改动本分支负责的四个目录。未下载数据、读取旧模型、训练或调用外部模型。

## 已完成功能

实现同步入口 `backend.domains.recommend(*, filters, limit, excluded)`。动漫与电影共用筛选、排序和证据生成流程，分别输出 `episodes` 和 `minutes`。已验证排除第二部电影后，同编号的动漫仍可见，撤销排除后电影可重新入选。

## 变更文件

| 路径 | 用途 |
| --- | --- |
| `backend/__init__.py` | 声明本地运行时包 |
| `backend/domains/__init__.py` | 统一入口及参数校验 |
| `backend/domains/catalog.py` | 不可变作品记录和三部合成作品 |
| `backend/domains/ranking.py` | 硬约束、证据、评分、去重与截断 |
| `ml/requirements.txt` | 记录标准库依赖边界 |
| `tests/ml/test_recommend.py` | 契约示例和边界测试 |
| `docs/ml/offline-experiments.md` | 个人反馈与群体历史分离的实验设计 |
| `docs/ml/progress.md` | 交付、复现和集成记录 |

## 集成要求

```python
from backend.domains import recommend

items = recommend(
    filters={"domain": "movie", "themes": ["心理博弈"], "max_minutes": 120},
    limit=10,
    excluded=["movie:demo:2"],
)
```

示例仅返回《倒数第七步》。调用方在每次请求中提供当前排除列表。已看、撤销、快照、幂等与版本管理均归 API 负责。引擎不保留请求状态。

API 应传入频道、字符串主题列表、1 到 50 的整数条数和完整作品键列表。切换频道时保留共享主题，移除旧频道的上限。把返回列表按原顺序写入快照，按快照解析“第二个”。空列表时询问用户愿意放宽哪项条件。

## 架构决策

- 只使用契约示例的三部合成作品。小目录直接扫描，按频道和完整作品键过滤，避免不同来源或频道的同号作品互相影响。上限含边界，有上限时排除未知长度。频道不符的上限、非正整数上限及越界 limit 触发 `ValueError`，调用方应先校验请求。
- 主题列表为空时不限主题，证据为空。否则按精确交集召回，证据只含命中的目录标签，去重后按字典序排列。无结果返回空列表，由调用方决定如何询问放宽条件。
- 默认分数是合成目录中预设的频道内排序值，不代表概率或用户偏好。先过滤再评分，拒绝非有限分数。同一完整键保留最高分，若同键同分则保留首条。按分数降序、完整键升序截断。候选来源和评分函数可以独立替换。

## 验证记录

在仓库根目录使用 PowerShell 与独立的 Python 3.13.15 环境。运行时和测试只需 Python 3.10+ 标准库，依赖清单见 `ml/requirements.txt`。

```powershell
git status -sb
git branch --show-current
git rev-parse --short origin/main
git rev-parse --short HEAD
python -m venv --without-pip ml/.venv
$env:Path = "$PWD\ml\.venv\Scripts;$env:Path"
git fetch --dry-run --no-write-fetch-head --no-tags --no-recurse-submodules --verbose origin main
git fetch --no-write-fetch-head --no-tags --no-recurse-submodules --refmap= origin main
python -m unittest discover -s tests/ml -v
python -S -c "from backend.domains import recommend; print(len(recommend(filters=dict(domain='movie', themes=[]), limit=10, excluded=[])))"
python scripts/check_scope.py
git diff --cached --check
git diff --cached --stat
git ls-remote --heads origin refs/heads/main refs/heads/feature/recommendation
git log --format=%h --name-status origin/main..HEAD
git diff --numstat origin/main...HEAD
git diff --check origin/main...HEAD
git grep -IlE '(BEGIN [A-Z ]*PRIVATE KEY|AKIA[0-9A-Z]{16}|gh[pousr]_[[:alnum:]_]{20,}|[g]ithub_pat_|sk-[[:alnum:]_-]{20,}|(api[_-]?key|password|secret|token)[[:space:]]*[:=]|https?://[^/[:space:]]+@)' HEAD -- backend/ ml/ docs/ml/ tests/ml/
git grep --cached -IlE '(BEGIN [A-Z ]*PRIVATE KEY|AKIA[0-9A-Z]{16}|gh[pousr]_[[:alnum:]_]{20,}|[g]ithub_pat_|sk-[[:alnum:]_-]{20,}|(api[_-]?key|password|secret|token)[[:space:]]*[:=]|https?://[^/[:space:]]+@)' -- backend/ ml/ docs/ml/ tests/ml/
```

- 9 项单元测试通过，包括逐步核对 `contracts/flow.json` 六个状态中的 items。测试直接使用结构化筛选条件和模拟的排除列表，未执行聊天解析、真实 API 或前端联调。
- 关闭 site 加载后导入成功，电影查询返回 2 条。范围检查输出 `Scope OK: feature/recommendation`。范围检查仅作提示，实际差异由集成负责人复核。
- 环境故障记录：沙箱启动 PowerShell 时出现 `CreateProcessWithLogonW` 错误 1920 和 3，涉及初始检查、读取文档、创建环境与首次启动测试。经授权在沙箱外重试成功。没有模块测试失败。为遵守引用边界，先只读检查远端 main 已同步，再以空 refmap 获取 main，不写 FETCH_HEAD 或更新引用。
- 交付复查时重跑上述测试和范围检查，结果一致。用 `docs/ownership.json` 逐项核对提交清单，8 个文件均在授权目录。差异空白检查通过，凭据模式扫描无匹配（退出码 1）。复核内容及文件类型后，未发现私有数据、权重、虚拟环境、字节码或其他生成物进入提交。

暂存区扫描首次将 `--cached` 放在匹配表达式之后，Git 将其解析为版本号并报错。已将选项移至表达式前，按上方命令复查。此错误发生在启动测试之前。

## 已知限制与待确认事项

无需修改现有契约。请集成负责人确认多主题是否沿用“任一命中”，例如输入 `["心理博弈", "太空"]` 时，只有“心理博弈”的作品仍入选，证据仅含该项。若需要全部命中，只需调整内部过滤规则与测试，字段保持兼容。

本轮未验证真实相关性、个性化收益、跨域迁移效果或生产性能。后续个人向量、反馈更新、探索日志均待独立评审。详见[离线实验设计](offline-experiments.md)。

## 建议下一步

1. 集成负责人先复核 Python 入口和多主题语义，再由 API 团队替换模拟引擎，回放六步契约流程，重点验证快照顺序、已看排除、重复反馈和撤销。
2. 反馈去重、撤销与数据授权就绪后，冻结用户划分和候选集。在 1、3、5、10 条可见反馈下分频道比较内容排序、在线更新与 ALS，报告 NDCG@10、Recall@10、覆盖率和置信区间。
3. 先验证跨域主题迁移是否造成负迁移。具备合规的曝光与选择概率记录后，再评估上下文老虎机。
