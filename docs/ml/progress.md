# Phase 1 · 推荐引擎进展

分支 `feature/recommendation`，起始 HEAD 与 `origin/main` 均为 `3808810`，初始工作区干净。只改动本分支负责的四个目录。未下载数据、读取旧模型、训练或调用外部模型。

## 接入与算法

```python
from backend.domains import recommend

items = recommend(
    filters={"domain": "movie", "themes": ["心理博弈"], "max_minutes": 120},
    limit=10,
    excluded=["movie:demo:2"],
)
```

示例仅返回《倒数第七步》。调用方在每次请求中提供当前排除列表。已看、撤销、快照、幂等与版本管理均归 API 负责。引擎不保留请求状态。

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
```

- 9 项单元测试通过，包括逐步核对 `contracts/flow.json` 六个状态中的 items。测试直接使用结构化筛选条件和模拟的排除列表，未执行聊天解析、真实 API 或前端联调。
- 关闭 site 加载后导入成功，电影查询返回 2 条。范围检查输出 `Scope OK: feature/recommendation`。范围检查仅作提示，实际差异由集成负责人复核。
- 环境故障记录：沙箱启动 PowerShell 时出现 `CreateProcessWithLogonW` 错误 1920 和 3，涉及初始检查、读取文档、创建环境与首次启动测试。经授权在沙箱外重试成功。没有模块测试失败。为遵守引用边界，先只读检查远端 main 已同步，再以空 refmap 获取 main，不写 FETCH_HEAD 或更新引用。

## 待确认与限制

无需修改现有契约。请集成负责人确认多主题是否沿用“任一命中”，例如输入 `["心理博弈", "太空"]` 时，只有“心理博弈”的作品仍入选，证据仅含该项。若需要全部命中，只需调整内部过滤规则与测试，字段保持兼容。

本轮未验证真实相关性、个性化收益、跨域迁移效果或生产性能。后续个人向量、反馈更新、探索日志均待独立评审。详见[离线实验设计](offline-experiments.md)。
