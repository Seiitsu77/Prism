# Agent 与 API · 进展

更新于 2026-12-21，分支 `feature/agent-backend`。

四个 v2 接口已用假引擎和固定规则解析器跑通，`contracts/flow.json` 的六步响应逐字一致。尚未接入真实推荐引擎、真实 Gemini 和前端，以下结果都是模拟验证。

## Phase 1.1：修复误写

**问题**：集成评审发现“怎么撤销？”“别把第二部标成看过”等六句话会真的执行操作。

**原因**：解析器看到关键词就当成命令，只排除了少数例外。频道、主题和长度条件有同样的问题，例如“别换成动漫”会切换频道，“讨厌恐怖片”会去搜恐怖片。

**修复**：

- **反馈和撤销**：关键词所在的分句必须每个成分都能识别才执行，出现“别”“怎么”“朋友”“快”等未知成分就反问。
- **频道、主题和长度**：先逐句判断语气，提问、否定、假设和转述都不算要求。否定的对象不会被当成想看的内容。
- **撤销可以点名**：“撤销刚才的收藏”只在最近一次反馈确实是收藏时执行，否则反问。
- **顺带修复**：点名不在屏幕上的作品时，不再误标列表里仅有的那一部。

“可以推荐悬疑电影吗？”“有没有科幻动漫？”仍按请求处理，因为用户要的就是推荐。“可以换成动漫吗？”会反问。

## 反馈状态同步

契约扩展提案已接受，后端已实现，详见 [contract-proposal-feedback.md](contract-proposal-feedback.md)。

- 四个接口带 `?include=feedback` 时，附加收藏、喜欢和有效反馈。不带时响应不变，`flow.json` 仍逐字一致。
- 撤销目标无效改为 404 `EVENT_NOT_FOUND`，与前端已有的处理一致。
- `contracts/README.md` 的更新文字已备好，待契约负责人并入。前端尚未接入。

## 已完成功能

- `POST /chat`、`POST /recommend`、`POST /feedback`、`GET /session`，统一错误格式。
- 跨频道对话：“换成电影，两小时以内”会保留主题并移除集数上限。
- 按快照解析“第二个”“最后一个”“这部”和《标题》，指代不清时反问且不写入。
- 看过、收藏、喜欢、跳过、撤销。电影标记看过后，同编号的动漫仍可见。
- 请求去重、版本冲突检查、会话隔离，以及失败时不留部分写入。
- 空结果会说明可以放宽哪一条限制。
- 可选返回收藏、喜欢和有效反馈，供前端刷新后恢复状态。
- 可替换的引擎与解析器接口。目前接的是假引擎和固定规则解析器。

## 运行

在仓库根目录执行，需要 Python 3.10+。

```powershell
python -m venv app\.venv
app\.venv\Scripts\python -m pip install -r app\requirements-dev.txt
app\.venv\Scripts\python -m pytest tests\agent tests\api tests\integration
app\.venv\Scripts\python -m uvicorn app.main:app --port 8000
python scripts\check_scope.py
```

| 环境变量 | 默认 | 作用 |
|---|---|---|
| `PRISM_ENGINE` | `fake` | 设为 `domains` 时加载 `backend.domains.recommend`。加载不到就拒绝启动，不会悄悄退回假数据 |
| `PRISM_COOKIE_SECURE` | `0` | HTTPS 环境必须设为 `1` |

只能单进程运行。会话在内存里，重启即丢失。

## 结构

```
HTTP 路由 main.py
  └ PrismService service.py      加锁 → 查重放 → 查版本 → 计算 → 一次提交
      ├ Agent agent/orchestrator.py   解析 → 校验 → 指代消解 → 选工具 → 回复
      │   └ IntentParser agent/rules.py   固定规则，日后换成 Gemini
      └ Toolbox agent/tools.py        recommend · record_feedback · undo_feedback
          └ EngineAdapter engine/adapter.py   调用引擎并检查返回
              └ fake.py 或 backend.domains
```

## 架构决策

- **只有一条写入路径。** 对话和按钮操作共用同一组工具。工具只返回 `Proposal`，由服务层在会话锁内一次提交，所以模型或引擎出错时不会留下一半的写入。
- **解析器只能提议。** 意图里没有作品键和事件编号，只有“第几个”或标题，由后端对照用户当时看到的快照解析。模型输出不合格式按服务不可用处理。
- **不确定就反问。** 下限、一次多部、“不喜欢”和未支持的频道都无法用契约准确表达，一律澄清且不改版本。
- **写事件要求完全听懂。** 误写一条反馈比多问一句代价高，所以反馈和撤销采用白名单。条件类改动不产生事件，只排除非要求的语气，允许句中有听不懂的描述。
- **主题跨频道，长度上限不跨。** 切走再切回时，原来的集数上限不会恢复。
- **不信任引擎输出。** 频道、数量、重复、排除项、排序和长度上限逐项检查，违反契约返回 503。
- **身份只来自服务端 Cookie。** `prism_session` 为 HttpOnly、SameSite=Lax，路径 `/api/v2`。未知 Cookie 会换发新会话，不会沿用客户端的值。
- **失败不占用编号。** 409 或 503 之后可以用同一个 `request_id` 重试。

## 变更文件

均在 `docs/ownership.json` 分配给本分支的目录内。没有改动 `contracts/`、`backend/`、`ml/`、`frontend/` 或根目录文件。

| 路径 | 内容 |
|---|---|
| `app/main.py`、`app/config.py`、`app/errors.py` | 应用入口与路由、环境变量、错误格式 |
| `app/schemas.py` | v2 契约的 Pydantic 模型 |
| `app/service.py`、`app/session.py` | 写入流程、内存会话、快照与事件 |
| `app/agent/` | 意图定义、规则解析器、工具、编排、回复模板。Phase 1.1 新增 `mood.py`（语气判断）和 `lexicon.py`（词表），重写 `rules.py` |
| `app/engine/` | 引擎适配与校验、假引擎 |
| `app/requirements.txt`、`app/requirements-dev.txt` | 运行与测试依赖 |
| `tests/api/`、`tests/agent/`、`tests/integration/` | 接口、单元与跨频道测试。Phase 1.1 新增 `tests/api/test_non_actions.py` 和 `tests/api/test_feedback_state.py` |
| `docs/agent/` | 本文档与契约扩展提案 |

## 测试结果

| 范围 | 结果 |
|---|---|
| Python 3.13，FastAPI 0.168.4 | 417 通过，7 跳过 |
| Python 3.10.0，FastAPI 0.162.5 | 417 通过，7 跳过 |

跳过的 7 项是跨频道流程对真实引擎的版本。`backend.domains.recommend` 合并后会自动运行。

非命令消息的回归测试分两层：

- **HTTP 层**：74 句逐句检查，发送前后的会话响应（含 `state_version`）、事件记录和引擎调用次数必须完全相同。该文件共 76 项测试，旧代码有 59 项失败。
- **解析器层**：38 种提问、否定、假设或转述句式与 17 条命令两两组合，在两个频道下都必须反问；同样的命令单独说时必须执行。

还覆盖了重复请求、并发重复点击、跨用户访问、过期快照、模型不可用、引擎不可用和非法模型输出。三轮共故意破坏 30 处关键逻辑（如去掉锁、忽略未知成分、重放返回最新反馈），测试全部能发现。

已知警告：Starlette 提示 `TestClient` 将不再支持 `httpx`，目前不影响结果。

## 已知问题

- 规则解析器只认识 18 个主题和常见句式。搜索条件里认不出的部分会被忽略，例如“评分 8 分以上的电影”只会切到电影。
- 条件类改动仍可能误读没见过的委婉说法。后果限于筛选条件变化，不会写入反馈。反馈和撤销要求整个分句都能识别，误写的可能性低得多，但不能保证为零；代价是说法太特别时会多问一句。
- 问“怎么换频道”只会得到用法提示，不会真正解释功能。
- 一句话只处理一件事。“第二个看过了，换成动漫”会请用户分两步说。
- 模型和引擎调用没有超时。接入 Gemini 前必须补上，否则慢调用会占住该会话的锁和工作线程。
- 收藏和喜欢只记录和返回，不影响排序。还没有延迟与错误率统计。
- 匿名会话闲置 24 小时后清除，总数上限 10000，超出时先清最久未用的。没有限流。

## 集成要求

**推荐引擎（feature/recommendation）**

- 提供 `backend.domains.recommend(*, filters, limit, excluded)`，同步函数，返回 `list[dict]`，字段与契约的 `items` 一致。
- 按分数降序、`item_key` 升序排列，先去重再截断。设了长度上限时不返回时长未知的作品。违反任一条，适配层返回 503。
- `excluded` 只含当前频道的作品键。
- 集成测试的 `domains` 组要求引擎包含 `contracts/flow.json` 中的三部示例作品。
- 请确认：多个主题是满足任一还是全部？假引擎按任一匹配。

**前端（feature/frontend）**

- 浏览器须同源访问 `/api/v2`。开发时由 5173 代理到 8000，后端没有开放 CORS。
- 启动时先调 `GET /session` 取得 Cookie 和当前状态，再发送其他请求。
- `chat` 请求必须带 `snapshot_id` 字段，没有列表时传 `null`。多余字段会返回 422。
- 网络重试须原样重发同一个编号和内容。收到 409 `STALE_STATE` 时先重新读取会话。
- 手动切换频道调用 `/recommend`，不经过对话。
- 建议所有请求都带 `?include=feedback`，并用返回的 `feedback` 整体替换本地的收藏、喜欢和操作记录。只有 `active_events` 里的事件才显示“撤销”按钮。

**部署**

- 从仓库根目录启动，单进程。HTTPS 环境设置 `PRISM_COOKIE_SECURE=1`。

## 待契约负责人确认

以下是契约没写明之处和当前做法。都没有改动 `contracts/`。

| 问题 | 当前做法 | 建议 |
|---|---|---|
| 会话如何传递 | Cookie `prism_session`，前端须同源访问或经 5173 代理 | 写入契约，并注明应用启动先调 `GET /session` |
| 编号冲突的错误码 | 409 `IDEMPOTENCY_CONFLICT`，与 `STALE_STATE` 区分 | 写入契约。前端遇到它应换新编号，不应原样重试 |
| 撤销目标无效（已决定） | 404 `EVENT_NOT_FOUND`，未知、已撤销和他人的事件返回相同内容 | [备好的文字](contract-proposal-feedback.md)待并入契约 |
| 反馈状态同步（已决定） | 可选参数 `include=feedback` | 同上 |
| 版本最新但快照较旧 | 按该旧快照解析序号 | 确认是否符合预期 |
| `chat.domain` 与会话频道不同 | 以请求为准，视为用户已手动切换 | 写入契约 |
| 对话推荐的数量 | 沿用上次 `/recommend` 的 `limit`，初始为 10 | 确认默认值 |
| 未预期错误 | 500 `INTERNAL_ERROR`，格式不变 | 补入状态码列表 |

## 建议的下一步

1. ML 引擎合并后，用 `PRISM_ENGINE=domains` 跑集成测试。
2. 与前端联调 Cookie、代理和 409 处理。
3. 实现 Gemini 版 `IntentParser`，加超时和回退到规则解析器，再用 100 个对话案例评估。Phase 1.1 的非命令语料应一并作为评估集，模型同样可能把提问当成命令。
4. 多实例部署前把会话迁到持久化存储。
