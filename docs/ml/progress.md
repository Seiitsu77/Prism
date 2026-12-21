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
