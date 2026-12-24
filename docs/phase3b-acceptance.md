# Phase 3B 集成验收

2026-12-24。**保留 3A 主线，暂缓公开发布。** 此分支只含共享文档与验收脚本。功能代码分别保留在下表各提交中。首批真实电影文件、目标数据库许可、生产环境和恢复能力尚待验收。

## 版本与复现

核对 GitHub 后，原四个分支与交接记录完全一致。三个模块的原差异为 6、26、12 个文件，路径无交集。以下按顺序在独立副本中叠加差异，不产生合并提交。

| 用途 | 固定提交 | 范围 |
| --- | --- | --- |
| 3A 基线与回退点 | `738da657a932da2b952c1b7aa28caf124d1f25c6` | main |
| 推荐 | `9bbdec65f2e82fbd3e96b22157f73dbc40ecf751` | 动漫 IDF 与 Jaccard 离线试验，未接在线服务 |
| 后端及主题修复 | `771f2ec09acba5b44737bbc3969187b7513bad96` | 直接基于 `dda4cd61308a93f91ef894b88494e9b0fc3b4166`，包含原 3B 后端 |
| 前端 | `81f2cf5f08ee647378e6447783ca1891db1024eb` | HTTP 新会话电影优先、相关标签、仅模拟的 AI 设置 |

从完整克隆运行下列 PowerShell。需要已获取的新分支和上表对象。使用全新临时目录，将三个模块的变更应用在验收分支基础上，不改当前工作树、远端引用或已有分支。

```powershell
git fetch origin
if ($LASTEXITCODE) { throw "fetch failed" }
$base = '738da657a932da2b952c1b7aa28caf124d1f25c6'
$qa = Join-Path ([IO.Path]::GetTempPath()) ("prism-" + [guid]::NewGuid())
git worktree add --detach $qa origin/integration/phase-3b-acceptance
if ($LASTEXITCODE) { throw "worktree failed" }
Set-Location -LiteralPath $qa -ErrorAction Stop
foreach ($sha in @('9bbdec65f2e82fbd3e96b22157f73dbc40ecf751', '771f2ec09acba5b44737bbc3969187b7513bad96', '81f2cf5f08ee647378e6447783ca1891db1024eb')) {
    $patch = Join-Path $qa "$sha.patch"
    git diff --binary --output="$patch" $base $sha
    if ($LASTEXITCODE) { throw "diff failed" }
    git apply --index "$patch"
    if ($LASTEXITCODE) { throw "apply failed" }
    Remove-Item -LiteralPath $patch
}
git diff --cached --check
git diff --cached --stat
```

下列命令在候选目录、隔离 Python 环境运行。测试实例必须独立、支持 pgvector、允许创建和删除临时库。先确认 `PRISM_TEST_DATABASE_URL` 指向该实例，勿使用生产库或复用生产凭据。脚本只向临时库写入自编作品和测试许可。浏览器从本机 Vite 预览代理访问 FastAPI。已安装 Chromium 时可把 `PRISM_TEST_CHROMIUM` 设为其可执行文件路径，省去浏览器安装命令。

```powershell
python -m pip install -r app/requirements-dev.txt
python -m pip install playwright
python -m playwright install chromium
python -B -m pytest -q scripts/test_http_contract.py scripts/test_movie_bundle.py
python -B -m pytest -q tests/agent tests/api tests/integration
python -B -S -m unittest discover -s tests/ml -p 'test_anime*.py'
python -B -S -m ml.anime_pilot demo
npm --prefix frontend ci
npm --prefix frontend run typecheck
npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1
$env:VITE_PRISM_API_MODE = 'http'
npm --prefix frontend run build
python -B -m pytest -q scripts/smoke_web.py
python -B -m scripts.measure_structured
```

## 功能验证

三个功能分支分别通过 `python scripts/check_scope.py` 和差异检查。该脚本只接受登记过的功能分支，集成分支按 `docs/integration.md` 单独核对根说明、架构、契约及脚本清单。没有修改权限映射。

Linux、Python 3.12.16、PostgreSQL 16.2、Node 24.24.0、Chromium 158。无真实 AI 调用。后端保持 rules 默认值。独立分支的检查与候选集成检查有重叠，不能相加。

- 原问题先由 HTTP 回归复现。两个旧模式返回 503，模型替身仅作泛化追问。修复后 17 个用例分别在内存和 PostgreSQL 会话与目录、structured 排序下通过。直接提交 21 项仍为 422。聊天超限保持版本、快照、列表和有效事件，删除再加、重复添加仍可用。
- 后端分支 Agent 与 API 共 2,322 项通过。无模型 hybrid 与模拟 llm_first 的 API 复跑各 349 项。模拟上下文评测每组 100 题，仅验证流程。候选环境的 PostgreSQL 模型优先专项 12 项通过。
- `tests/agent tests/api tests/integration` 一次收集 4,015 项。在没有 Git 元数据的导出目录，4,014 项通过，另 1 项依赖 `git check-ignore`，无法验证输出路径。在真实 Git 工作树按相同顺序叠加三个分支，逐个核对 487 个文件内容完全相同，复跑 `python -B -m pytest -q tests/integration/test_title_review.py`，含该用例的 173 项全部通过。没有跳过校验或修改测试。另有测试夹具将 SQLAlchemy URL 隐式转换为字符串的警告。
- 推荐分支的动漫测试 14 项与演示通过。完整 `python -B -m pytest -q tests/ml` 在带 Git 历史的推荐工作树、已有离线研究依赖下通过 228 项，另有 1,627 个子测试。首次收集缺少 NumPy 等依赖，补齐后在无 Git 元数据的导出目录有 5 个报告测试无法读取 HEAD，改在真实工作树复跑。
- 前端全新安装后通过类型检查、19 文件 118 项测试和 HTTP 构建。RecommendationLab 的独立块约 582 kB，仍有构建提示。后端 TestClient 有 httpx 弃用提示。
- `scripts/test_http_contract.py` 在实际 Uvicorn 进程上回放原六步契约，共 6 项。覆盖两种引擎、反馈扩展的有无、动态 ID 关联、幂等重放、同键异载荷与无会话片名查询。宿主若配置 SOCKS 代理，httpx 还需 socksio。
- `scripts/smoke_web.py` 使用 5 部自编双语电影和 1 部自编动漫。空会话跳过首步只发一次电影推荐，不调用聊天。中英文切换生效，既有动漫会话刷新后保留。模拟反馈已提交但响应超时，重试使用相同载荷。跨会话快照返回 404。过期操作返回 409，界面要求点击刷新，未自动重放。最初测试误以为会自动刷新，核对现有交互后改为验证用户点击刷新。
- 两个独立浏览器会话分别喜欢时长 125 分钟的科幻和喜剧作品，再限制到 100 分钟。两人候选均为相同的 3 部 88 分钟电影，榜首分别匹配各自的喜欢。取消时长保留喜欢，重启 API 和代理后刷新可恢复。撤销后再加上限恢复初始次序，数据库恰有 2 条 like 与 2 条 undo。
- 自编电影下架后，新列表与片名查询均不再返回该键。按键重新批准后，同条件恢复原序。片名查询按首次请求的顺序去重。

## 结构化推荐压力测试

**30 会话场景未达到 P95 ≤300 ms。** 保持排序策略和部署设置不变。下表来自 `scripts/measure_structured.py`，使用 `app.synthetic.films(5000)` 模拟首批电影的字段缺失情况。每个会话先从前 50 部中喜欢 3 部。预热 2 秒，计时 15 秒，测量客户端请求 `POST /api/v2/recommend` 返回 10 条无筛选电影的完整耗时。单人连续请求，30 人平均每次响应后等待 2 秒。单元格为独立服务进程组，全部使用同一台开发机上的临时数据库。两轮均不含模型推理。

| 轮次 | 会话数 | 进程数 | 请求数 | P50（ms） | P95（ms） | 错误率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 同步跑回归 | 1 | 1 | 178 | 70.97 | 161.99 | 0.00% |
| 同步跑回归 | 30 | 1 | 147 | 754.42 | 1614.94 | 0.00% |
| 同步跑回归 | 30 | 4 | 184 | 180.44 | 1284.51 | 0.00% |
| 单独复测 | 1 | 1 | 171 | 66.08 | 191.39 | 0.00% |
| 单独复测 | 30 | 1 | 140 | 1116.65 | 2566.17 | 0.00% |
| 单独复测 | 30 | 4 | 210 | 103.87 | 325.91 | 0.00% |

两轮还各用 2 个服务进程和同一会话执行 30 轮并发写入。每轮两次不同的喜欢争用同一版本，结果恰为一次 200 和一次 409。两次相同的撤销得到相同响应，库内最终各 30 个喜欢和撤销，未出现超时。这是短时回归，不能排除历史长时卡死。

单独复测时，30 人单进程的目录读取 P95 约 616 ms，排序 P95 约 478 ms。各阶段的分位数不能直接相加，也不能凭此确定瓶颈。下一轮先在固定资源和独立预发布库对照请求排队、数据库连接等待、目录读取和排序耗时。沿用相同负载与样本重新测量，检查结果一致性、并发撤销和错误率。以上只描述合成数据的开发机测试，不能推算生产性能。

## 真实目录与发布条件

在集成目录执行 `python -B -S scripts/check_movie_bundle.py ..\prism-codex\ml\raw`，最后一个参数按实际目录调整。此工具只读取[交接记录](agent/local-real-catalog.md)指定的三个文件，按字节核对 SHA-256，缺失、不可读或内容不符时返回非零。不会下载、打印原文、授权或写数据库。`scripts/test_movie_bundle.py` 的两项测试覆盖清单、缺件、变更和不可读路径。本轮实际预检三份文件均缺失，未尝试取数。

1. 核对 `catalog-5000-v4/catalog.jsonl`、`catalog-5000-v4/presentations.jsonl`、`phase26b/titles-v1.json`，保留受控备份。即使字节核对通过，仍须按[正式导入方案](agent/wikidata-import-plan.md)核对原始快照、词表和目标库许可，仅批准 store 与 display。独立预发布库验收准确的 5,000 个键，排除待复核 141 部和演示条目，验证双语查询、撤回、回滚与恢复。
2. 生产入口须核验 HTTPS、Secure Cookie、同源代理、日志脱敏、限流、过期清理、监控与实际备份恢复。健康检查之后发起真实推荐，记录可回滚制品与版本。多进程先做持续冲突、撤销和资源占用测试。
3. 本轮未修改默认模型、排序权重、数据库迁移或模型使用许可。未使用真实片库，未合并或部署。两条新分支各自独立评审。后端补丁以原 3B 后端为比较基线，公共验收以 3A 主线为比较基线。
