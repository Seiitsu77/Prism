# Prism 项目交接文档 · 后端与对话

核对于 2026-12-24，代码 `dda4cd6`，分支 `feature/agent-backend`。路径都相对仓库根目录。文中的状态来自当天的代码、Git 和测试，没有核实的都写明。

**这份文档覆盖整个 APP 的上线缺口，细节以后端为主。** 另外两个模块各写了一份，写本文时还是各自工作区里未提交的文件：

| 模块 | 工作区 | 交接文档 |
|---|---|---|
| 推荐与数据 | `C:\Study\Toy project\Prism\prism-codex` | 该工作区的 `docs/ml/HANDOFF.md` |
| 前端 | `C:\Study\Toy project\Prism\prism-gemini` | 该工作区的 `docs/frontend/HANDOFF.md` |

那两份写的 `PRISM_INTENT_MODE` 只有 `rules` 和 `hybrid`，本分支又加了 `llm_first` 和 `agent`，以 `app/config.py` 为准。

> **2026-12-27：本文写在 Phase 4 和 Phase 5 之前。** `agent` 模式、提问、比较和成文的理由见 [phase5-agent.md](phase5-agent.md)，最新进度见 [progress.md](progress.md)。

## 1. 当前阶段与核心目标

### 阶段

**功能开发接近完成，还没有进入生产部署。** 三个功能分支各有未合并的 Phase 3B 提交，`main` 停在 Phase 3A：

| 分支 | 远端提交 | 比 `origin/main`（`738da65`）多 |
|---|---|---|
| `feature/agent-backend` | `dda4cd6` | 2 个提交：可选的 `llm_first` 模式和文档 |
| `feature/recommendation` | `9bbdec6` | 1 个提交：离线的动漫排序 `anime-idf-1`，**没有接入服务** |
| `feature/frontend` | `81f2cf5` | 1 个提交：电影优先的首次引导 |

- **三个分支可以无冲突合并。** 交接时用 `git merge-tree` 在临时副本里试过，没有改动任何分支。
- `prism-main` 工作区的本地 `main` 停在 `3808810`，落后远端 148 个提交，**不要在那里判断现状**。
- 根目录 `README.md` 和 `docs/kickoff.md` 写的还是 Phase 0。现状看各模块的 `progress.md`。

### 距离上线还差什么

1. 合并三个分支，并用真实服务做一次完整联调。
2. 部署方案。仓库里**没有**后端镜像、CI、反向代理或生产配置，`app/infra/compose.yaml` 只供本机开发。
3. 运行保护：没有限流，数据库里的过期会话不会清理，多进程偶尔不响应的原因没有查明。
4. 正式导入目录并演练回滚。真实电影只进过本机的数据库。
5. 首发范围：**真实目录里没有动漫**，动漫频道基本是空的。
6. 推荐质量没有评估过。

### 已完成并验证的功能

“本次重跑”指写这份文档时在 Python 3.13.15 上重新执行过。`app/` 和 `tests/` 自 `f0e7d91` 起没有变化。

| 功能 | 证据 | 状态 |
|---|---|---|
| 四个 v2 接口、幂等、版本冲突、撤销、会话隔离 | `tests/api` 332 项 | 已测试，**本次重跑**，内存存储，`rules` 和 `llm_first` 各一遍 |
| 规则、混合、模型先读三种解析 | `tests/agent` 1,973 项 | 已测试，**本次重跑** |
| 目录、片名、许可和译名审核的文件格式，跨频道流程 | 其余集成测试 582 项 | 已测试，**本次重跑** |
| Wikidata 取数命令 | `tests/integration/wikidata` 530 项 | 已测试，**本次重跑**，不联网 |
| PostgreSQL 会话、目录、迁移、并发和多进程 | `tests/integration/postgres` 581 项，`tests/api` 在 12 种设置下各 332 项 | 已测试，当天在 `f0e7d91` 提交前用真实 PostgreSQL 16 运行。本次没有重跑 |
| 三个分支合并后的后端 | 临时副本里 `tests/agent`、`tests/api` 和其余集成测试 | 已测试。只有一项失败：`test_the_usual_folder_is_one_that_git_ignores`，因为副本不是 Git 仓库，在仓库里通过 |
| `llm_first` 用真实模型 | 冻结的 100 条合成题：只给本句 85，加上下文 88，核对后错误写入 0 | 已测试一次，见 [llm-first.md](llm-first.md#结果2026-12-24) |
| `hybrid` 用真实模型 | 同一题库 72/100，搜索 32/60 | 以前在 `5b1d60f` 测过一次 |
| 真实的 5,000 部电影 | 导入、撤下、恢复备份、排序和延迟，在临时数据库上 | 以前测过，见 [real-catalog-validation.md](real-catalog-validation.md) |

### 没有测试的

- 三个分支合并后的前端、数据库测试和浏览器操作。
- 真实前端连接 `llm_first`，真实用户的说法，多人同时使用模型。
- Docker 容器、Linux、HTTPS、远程数据库、长时间运行。
- Phase 3B 的代码在 Python 3.10 上只检查了语法。Phase 3A 时 3.10 上没有跑 Wikidata 取数命令，另有 1 项因本机依赖版本偏旧而失败，见 [progress.md](progress.md#测试结果)。
- 本机正在使用的数据库。交接时它没有运行，**表结构版本没有核实**。

## 2. 关键架构与不可违背的决策（防回退）

### 数据流

```
浏览器（同源 /api/v2，Cookie prism_session）
  └ app/main.py          路由、Cookie、指标
     └ PrismService      app/service.py：读取 → 查重放 → 查版本 → 计算 → 一次提交
        ├ Agent          app/agent/orchestrator.py：解析意图、核对、选工具
        │  └ IntentParser  rules / hybrid / llm_first / agent，只能提议
        ├ Toolbox        app/agent/tools.py：recommend、record_feedback、undo_feedback，只返回 Proposal
        │  └ EngineAdapter  app/engine/adapter.py：检查引擎的每一项输出
        │     └ backend.domains  推荐模块，排序和硬条件
        └ SessionStore   app/storage/：内存或 PostgreSQL
```

### 不能改的决策

| 决策 | 为什么 |
|---|---|
| **会话状态只经 `PrismService._once` 改变**，对话和按钮共用同一组工具。`GET /api/v2/session` 只会新建空会话 | 模型或引擎中途失败时，不会留下一半的写入 |
| **先查重放，再查版本**，`load` 和 `commit` 之间不持有锁或事务，`commit` 锁住会话行后把检查重做一遍 | 等模型要几秒，持有事务会拖垮数据库。顺序反了，重试就会变成 409 |
| **意图里没有作品键和事件编号**，只有“第几个”或标题，由后端对照用户当时看到的快照解析 | 模型无法指定数据库里的对象，也不会误指新列表里的作品 |
| **模型不能单独造成写入**：`verify._write` 要求规则独立读出同一动作、同一部作品，返回的也是规则读出的结果 | 对照中模型提议过 4 条和 7 条错误写入，全靠这一步挡住 |
| **模型不可用时不写反馈**，只执行规则完全读懂的搜索 | 误写比多问一句代价高 |
| 时长由服务端从原话另读一遍，与模型一致才采纳，最终上限由服务端计算 | 避免模型编造或算错上限 |
| **不确定就反问**，反问不改变 `state_version` | 契约规定澄清不写入 |
| **喜欢才算偏好**。收藏、看过、跳过都不算 | 产品决策，`Signals` 里只有 `liked` |
| 看过永久隐藏，跳过隐藏 24 小时，喜欢只在开启个性化时隐藏 | 产品决策，在 `Exclusions.keys` |
| 偏好不另存，每次从反馈事件计算 | 撤销、重放和重启都不需要额外处理 |
| 主题跨频道保留，集数和片长上限不跨 | 契约规定，在 `switch_domain` |
| 时长或类型未知的作品，在有上限或排除类型时**不入选** | 不能确认符合就不展示 |
| 引擎输出违反契约就返回 503，**没有备用引擎** | 不能悄悄给出假数据 |
| 只推荐审核过的 `catalog_entries`，**不直接读 `media_items`** | 导入和上架是两步，未审核的不会露出 |
| 来源没有登记许可就拒绝导入和上架 | `store`、`display`、`embed`、`redistribute`、`train`、`image` 分开登记，**批准一种不代表另一种** |
| 服务不会自动迁移数据库，版本不符就拒绝启动 | 改表结构要由人决定。唯一例外是 `0006`，只缺片名查询 |
| 日志只有时长、数量、版本和固定的词 | **不得记录原话、片名、筛选条件、作品键、Cookie 和密钥** |

### 默认值和参数

| 项目 | 值 | 位置 |
|---|---|---|
| 服务默认 | `PRISM_ENGINE=fake`、`PRISM_STORAGE=memory`、`PRISM_CATALOG=bundled`、`PRISM_PERSONALIZATION=off`、`PRISM_INTENT_MODE=rules` | `app/config.py` |
| 本机真实电影 | `domains`、`postgres`、`postgres`、`structured`、`rules` | [local-real-catalog.md](local-real-catalog.md#四启动后端) |
| 跳过的有效期 | `PRISM_SKIP_TTL_HOURS=24`，1 至 8760 | `app/config.py` |
| 模型超时和并发 | `PRISM_INTENT_TIMEOUT_SECONDS=8`（1 至 60）、`PRISM_INTENT_CONCURRENCY=1`（1 至 8）。没有空位时立刻放弃，不排队 | `app/config.py`、`app/agent/local_model.py` |
| 模型 | `qwen3.5:9b`，`127.0.0.1:11434`，temperature 0，seed 0，从不下载 | `app/agent/local_model.py` |
| 模型上下文 | `hybrid` 4096，`llm_first` 和 `agent` 8192。切换模式会重新加载模型 | `_CONTEXT`、`MODEL_CONTEXT` |
| 发给模型的内容 | 原话最长 300 字，标题最多 20 个、每个 40 字，不含作品键、会话和反馈 | `app/agent/reading.py` |
| 电影排序 | `structured-movie-2`、`mmr-1`，冷启动 `cold-start-1`，标签 `taste-2` | `backend/domains/structured.py`、`app/personalization/` |
| 会话有效期 | 内存 24 小时、最多 10,000 个。PostgreSQL 闲置 30 天 | `app/storage/` |
| 数据库限制 | 连接池 10 加 10，语句 10 秒，锁 5 秒，空闲事务 15 秒 | `app/db/connection.py` |
| 列表数量 | 默认 10，最多 50 | `app/session.py`、`app/schemas.py` |

- 权重是工程默认值，**没有评估过，不要说成最优**，也不要自行调整。
- **改变排序结果时必须换版本号**。每份快照都记录版本，用来重算以前的列表。
- `rules` 保持默认是产品决定。冻结题库的成绩只用于回归，**不能据此切换默认，也不能针对题目调参**。

## 3. 核心文件与接口契约

### HTTP 接口

契约在 `contracts/README.md` 和 `contracts/flow.json`，由集成负责人维护。实际模型在 `app/schemas.py`。

| 接口 | 请求 | 响应 |
|---|---|---|
| `GET /api/v2/session` | 无 | `state_version`、`snapshot_id`、`filters`、`items` |
| `POST /api/v2/chat` | `request_id`、`state_version`、`domain`、`message`、`snapshot_id`（可为 `null`，不能省略） | 状态加 `reply`，写入反馈时有 `event_id` |
| `POST /api/v2/recommend` | `request_id`、`state_version`、`filters`、`limit` | 状态 |
| `POST /api/v2/feedback` | `event_id`、`state_version`、`action`，加上 `item_key` 和 `snapshot_id`，撤销时改为 `target_event_id` | 状态加 `event_id` |
| `POST /api/v2/presentations/lookup` | `item_keys`，1 至 50 个 `movie:wikidata:Q…` | `items`：`item_key`、`title_zh_cn`、`title_en`、`poster_url`（总是 `null`） |
| `GET /healthz` | 无 | `{"status": "ok"}`，不在契约里 |

- 前四个接口可以加 `?include=feedback`，附带 `saved_item_keys`、`liked_item_keys` 和 `active_events`。
- `filters` 含 `domain`、`themes`，动漫可加 `max_episodes`，电影可加 `max_minutes`。多余字段返回 422。
- 错误码：409 `STALE_STATE` 和 `IDEMPOTENCY_CONFLICT`，404 `SNAPSHOT_NOT_FOUND` 和 `EVENT_NOT_FOUND`，422 `INVALID_REQUEST`，503 `SERVICE_UNAVAILABLE`。
- **契约还没有写入 `include=feedback` 和片名查询**，两者都已实现。片名查询的补丁在仓库外的 `C:\Study\Toy project\Prism\Prism-26B-review\Prism-26B-review\contract.patch`，交接时检查过仍可直接应用。

### 关键代码

| 文件 | 内容 | 状态和耦合 |
|---|---|---|
| `app/main.py` | `create_app`、`make_parser`、`lifespan` | **Phase 3B 改过**。组装所有模块 |
| `app/config.py` | `Settings.from_env`、`Settings.validate` | **Phase 3B 改过**。`PERSONALIZATION` 要和 `STRATEGIES` 一致 |
| `app/service.py`、`app/session.py` | `PrismService._once`、`SessionState`、`Snapshot`、`Exclusions`、`Signals` | 稳定，**写入的核心** |
| `app/storage/base.py` | `SessionStore`、`RequestKey`、`Write` | 稳定。内存版和 PostgreSQL 版必须行为一致，同一套测试跑两遍 |
| `app/engine/adapter.py` | `EngineAdapter`、`load_engine` | 稳定，依赖 `backend.domains.recommend` 和 `MODEL_VERSION` |
| `app/agent/intents.py` | `SearchIntent`、`FeedbackIntent`、`UndoIntent`、`ClarifyIntent`、`IntentContext` | 稳定，三种解析共用 |
| `app/agent/rules.py` | `RuleIntentParser` | 稳定但脆弱，见第 4 节 |
| `app/agent/hybrid.py` | `HybridIntentParser` | 稳定，`llm_first` 也用它做无模型时的退路 |
| `app/agent/llm_first.py` | `LlmFirstIntentParser` | **Phase 3B 新增**，已完成，可选 |
| `app/agent/reading.py` | `Reading`、`PROMPT`、`SCHEMA`、`EXAMPLES`、`request`、`read` | **Phase 3B 新增**，提示词已定稿 |
| `app/agent/verify.py` | `verified`、`meant`、`_write` | **Phase 3B 新增**，写入保护在这里 |
| `app/agent/providers.py` | `Provider`、`Request`、`Unavailable` | **Phase 3B 新增**，将来接其他模型的接口 |
| `app/agent/local_model.py` | `LocalModel` | **Phase 3B 改过**，两种模式共用地址限制、超时和并发 |
| `app/personalization/engine.py`、`app/personalization/strategies.py` | `PersonalizedEngine`、`STRATEGIES`、`Plan` | 稳定，与 `backend/domains/structured.py`、`backend/domains/cold_start.py` 强耦合 |
| `app/catalog/serving.py` | `PostgresCatalog`、`qualifying` | 稳定。SQL 预筛规则必须和 `backend/domains/ranking.py` 的 `match_themes` 一致，否则会漏作品 |
| `app/telemetry.py` | `request`、`intent`、`note` | **Phase 3B 改过** |
| `app/db/__main__.py` | `python -m app.db`：`allow`、`import`、`approve`、`withdraw`、`import-titles`、`catalog` 等 | 稳定，目录的管理命令 |

**没有半成品代码。** 有意留空的有两处：`impressions` 表已建好但没有接口写入，`poster_url` 固定为 `null`。

### 数据库

定义在 `app/db/tables.py`，迁移在 `app/migrations/versions/`，最新是 `0007_localized_titles.py`。

| 组 | 表 | 要点 |
|---|---|---|
| 会话 | `sessions`、`recommendation_snapshots`、`snapshot_items`、`interaction_events`、`idempotency_records`、`impressions` | Cookie 只存 SHA-256。`(session_id, state_version)` 唯一。一个事件最多撤销一次。幂等记录只存请求的哈希 |
| 目录 | `media_items`、`media_sources`、`media_relations`、`catalog_revisions`、`catalog_entries` | 每次上架或撤下增加一个 revision，以前的版本保留 |
| 展示与许可 | `media_presentations`、`localized_titles`、`source_permissions` | 按来源整批删除。许可以最近一次决定为准 |
| 向量 | `embedding_spaces`、`media_embeddings` | 没有真实向量 |

### 只在本机、不在 Git 里的数据

| 路径 | 内容 |
|---|---|
| `app/infra/.env` | 数据库密码，**不要显示或提交** |
| `data/postgres/` | 本机正在使用的数据库，**不要重建或删除** |
| `data/catalog-5000.jsonl` 及同名文件 | 取回的 5,000 部和隔离的 141 部。推荐模块转换后的文件在 `prism-codex` 的 `ml/raw/`，交接时核对过 SHA-256，与导入说明一致 |
| `data/title-review/model-use.jsonl` | 批准本机模型处理片名的记录 |
| `data/local/` | 启动和停止本机服务的脚本 |
| `tests/ml/.cache/3b-run1/` | Phase 3B 的对照结果。**只看 `summary.json`**，其余是逐题记录 |

## 4. 已知坑点、边界条件与技术债

### 没有查明或暂时绕过的问题

| 问题 | 影响 | 现状 |
|---|---|---|
| **2 个服务进程时，有 3 次请求一直没有回应** | 不能认为多进程可靠 | 重复约 4 万次没有重现，产品负责人决定先放一放。都在 Windows 上，见 [记录](real-catalog-validation.md#没有查明的问题) |
| 前端请求没有超时 | 遇到上一条时页面会一直等 | `frontend/src/api/client.ts` 没有设置，需要前端处理 |
| 重启后第 1 次推荐约 460 毫秒（5,000 部） | 超过 300 毫秒的目标，`/healthz` 不等目录读完 | 第一个小任务，见第 6 节 |
| `rules` 和 `hybrid` 已有 20 个主题时再加一个 | 返回 503，不会写入 | 没有改，`llm_first` 会反问 |
| `structured` 的“剧情”冲淡小众兴趣、同一导演偏多、年代变窄 | 推荐质量 | 交给推荐模块，**后端不要自行调权** |

### 性能

- 300 毫秒的 P95 是拟定的目标，没有正式确认。
- 有偏好时逐个候选在 Python 里打分。1 万部时一个进程每秒约 27 次，**5 万部时不能开启个性化**，见 [serving-readiness.md](serving-readiness.md#阻碍)。
- 过载时没有保护，测到等待 5 秒。
- `llm_first` 每条消息约等 1 秒，一个进程同时只处理一条。

### 合规和环境限制

- **141 部待复核的电影必须继续隔离。**
- Wikidata 只批准了 `store` 和 `display`。**不能**生成向量、训练或对外提供。
- 真实片名只批准给本机 Ollama 处理。**外部模型（`external_llm`，例如 Gemini）没有批准。** `docs/architecture.md` 里写的 Gemini 是最初的设想，没有接入。
- 不得使用 MovieLens、MAL 和 Anime Compass 的数据或模型。
- **真实电影的文件只有这台电脑上的一份**，重新取不会得到相同的文件。
- 部署后 `127.0.0.1` 是服务器自己，**不是网页用户的电脑**。
- PowerShell 5.1 没有 `&&`。本机没有 Docker 和 `gh`。

### 不要轻易改动的代码

1. `app/agent/rules.py`、`app/agent/evidence.py`、`app/agent/genres.py`、`app/agent/doubt.py`、`app/agent/instruction.py`：大量互相牵连的正则，**三种模式都依赖它们**，改一处会影响写入保护。改之前先加测试，改之后跑完整的 `tests/agent` 和三种模式的 `tests/api`。
2. `app/agent/verify.py` 的 `_write`、`app/agent/checks.py` 的 `check_write`：最后一道写入保护。
3. `app/service.py` 的 `_once`、`app/storage/postgres.py` 的 `load` 和 `commit`：检查的顺序和隔离级别都有原因。
4. `app/agent/local_model.py` 的 `_check_model`、`_is_remote`：保证内容不离开本机。
5. `app/migrations/versions/` 里已有的迁移：只能新增，不能修改。
6. `tests/ml/fixtures/cases.jsonl` 和 `tests/ml/dialog_eval.py`：冻结的题库和评分器。**不要打开题目来改提示词或规则。**

### 技术债

- `/docs`、`/redoc` 和 `/openapi.json` 默认公开，上线前要决定是否关闭。
- PostgreSQL 的过期会话只是失效，不会删除。
- 指标只在各进程内累计，需要日志系统汇总。
- 读写耗时随单个会话的有效反馈数增长，521 条时写入约 28 毫秒。
- `docs/agent/progress.md` 的“测试结果”表是 Phase 3A 的数字，Phase 3B 的在该文件开头。
- `python -m tests.agent.compare_context --help` 把设置名写成了 `PRISM_INTENT_TIMEOUT`，正确的是 `PRISM_INTENT_TIMEOUT_SECONDS`。

## 5. 生产上线前的剩余待办（按优先级排序）

顺序是建议，**没有经过产品负责人批准**。标“决定”的要先问。

### P0：上线前必须完成

| # | 任务 | 负责 | 验收标准 |
|---|---|---|---|
| 1 | 合并三个 Phase 3B 分支 | 集成负责人，**决定** | 用户明确说合并后才做。`main` 上后端各项测试通过，数量不少于第 1 节，前端 118 项和推荐模块 163 项通过，三个工作区都快进到新的 `main` |
| 2 | 真实 HTTP 联调 | 前后端 | 隔离的数据库、`PRISM_PERSONALIZATION=structured`、`VITE_PRISM_API_MODE=http`。跑通首次引导、喜欢后列表改变、撤销恢复、「最多 100 分钟」接「取消时长，其他照旧」只去掉上限、假设的说法不写入、重启后状态还在。直接查 `interaction_events`，没有多出的事件 |
| 3 | 启动时读入目录 | 后端 | 见第 6 节 |
| 4 | 确定首发范围 | 产品，**决定** | 写明动漫频道是隐藏、保留示例还是等真实来源。前后端与之一致，页面不承诺没有的内容 |
| 5 | 部署方案 | 集成负责人，**决定** | 选定平台，不得擅自产生费用。有后端镜像、同源代理、HTTPS、`PRISM_COOKIE_SECURE=1`、密钥管理和数据库最小权限。在隔离环境里从空库部署成功，并回滚一次 |
| 6 | CI | 集成负责人 | 每个 PR 在 Linux 上自动运行三个模块的测试和范围检查，数据库测试使用真实 PostgreSQL，**没有被跳过** |
| 7 | 多进程的可靠性 | 后端 | 在目标系统上用 2 个以上进程连续运行至少 1 小时，没有不回应的请求。否则只部署 1 个进程，并写明容量 |
| 8 | 限流和过载保护 | 后端，**决定**限额 | 超过限额时按契约评审过的错误快速返回，不会无限等待。正常用户不受影响，有测试 |
| 9 | 正式导入目录 | 数据负责人，**决定** | 按 [wikidata-import-plan.md](wikidata-import-plan.md) 执行。5,000 部上架，拒绝 0，隔离的 141 部不在其中。备份、恢复和整批撤下各演练一次。真实文件另有一份安全的备份 |

### P1：上线前后尽快完成

| # | 任务 | 验收标准 |
|---|---|---|
| 10 | 更新契约（集成负责人） | `contracts/README.md` 写入 `include=feedback`、片名查询和 409 的两种错误码。待确认的其他项目见 [progress.md](progress.md#待契约负责人确认) |
| 11 | 会话清理和数据保留（**决定**期限） | 有可重复执行的清理命令，只删除过期会话及其记录，有测试，不影响正在使用的会话 |
| 12 | 监控 | 日志集中收集，能看到 P95、503 比例、`fallback` 和空列表比例，并设置告警。日志中没有原话和片名 |
| 13 | 推荐质量评估（推荐模块） | 由真人评估，有事先写好的标准。之后才决定是否默认开启 `structured` |
| 14 | 是否开放 `llm_first`（**决定**） | 先用一批没有参与过开发、由别人写的新说法评测。错误写入为 0，并且搜索明显优于 `rules`。服务器上要有可用的本机模型 |

### P2：之后再做

- 网页用户使用自己的模型密钥，见[提案](web-byok-proposal.md#需要的决定)。
- 曝光上报，见[提案](persistence.md#契约提案曝光上报)。
- 动漫的真实来源、海报、语义检索，都要先取得许可。

## 6. 给下一任 Agent 的第一条指令

### 先读

1. `CLAUDE.md`、`AGENTS.md`、`docs/ownership.json`：只能改 `app/`、`tests/api/`、`tests/agent/`、`tests/integration/`、`docs/agent/`。
2. 本文第 2 节和第 4 节。
3. `contracts/README.md`、`app/schemas.py`。
4. `app/main.py`、`app/service.py`、`app/session.py`。
5. `app/agent/orchestrator.py`、`app/agent/verify.py`。
6. [progress.md](progress.md) 开头的 Phase 3B，以及 [llm-first.md](llm-first.md)。

### 确认基线（只读）

```powershell
git fetch origin; git status -sb; git log --oneline -3; git rev-parse origin/main
```

```powershell
app\.venv\Scripts\python -m pytest -q tests\agent tests\api
```

```powershell
python scripts\check_scope.py
```

预期工作区干净，或只有本文；测试 2,305 项通过；显示 `Scope OK: feature/agent-backend`。分支、基线或结果不符时先报告，**不要重置、清理或强推**。`main` 若已前进，说明分支已经合并，只用 `git merge --ff-only origin/main` 同步。

### 第一个要动手的最小任务：启动时读入目录

现在 `lifespan` 只检查目录是否为空，第 1 个用户要等目录读进内存。

1. 在 `app/catalog/serving.py` 的 `PostgresCatalog` 增加一个方法，用现有的 `candidates` 把两个频道的审核记录读一遍。
2. 在 `app/main.py` 的 `lifespan` 里，紧跟 `catalog.warn_if_empty` 之后调用它，同样通过 `run_in_threadpool`。
3. 在 `tests/integration/postgres/test_pg_serving.py` 加测试。

验收标准：

- 启动后的第 1 次推荐不再调用 `PostgresCatalog._load`，结果与没有预读时完全相同。
- 启动后新上架的作品仍在下一次请求出现，撤下的仍立即消失。
- 目录为空时照常启动并保留现有警告，内存目录不受影响。
- 数据库测试全部通过，**没有被跳过**（需要设置 `PRISM_TEST_DATABASE_URL`，方法见 [database.md](database.md#测试)）。
- 不改接口、契约、排序和默认设置。

完成后更新 [progress.md](progress.md)，提交并普通推送到 `feature/agent-backend`。**没有用户明确的“合并到main”，不要合并或部署。**
