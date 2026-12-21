# Agent 与 API · 第一轮进展

更新于 2026-12-21，分支 `feature/agent-backend`。

四个 v2 接口已用假引擎和固定规则解析器跑通，`contracts/flow.json` 的六步响应逐字一致。尚未接入真实推荐引擎、真实 Gemini 和前端，以下结果都是模拟验证。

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
- **不确定就反问。** 下限、一次多部、否定、疑问句、“不喜欢”和未支持的频道都无法用契约准确表达，一律澄清且不改版本。
- **主题跨频道，长度上限不跨。** 切走再切回时，原来的集数上限不会恢复。
- **不信任引擎输出。** 频道、数量、重复、排除项、排序和长度上限逐项检查，违反契约返回 503。
- **身份只来自服务端 Cookie。** `prism_session` 为 HttpOnly、SameSite=Lax，路径 `/api/v2`。未知 Cookie 会换发新会话，不会沿用客户端的值。
- **失败不占用编号。** 409 或 503 之后可以用同一个 `request_id` 重试。

## 测试

| 范围 | 结果 |
|---|---|
| Python 3.13，FastAPI 0.168.4 | 184 通过，7 跳过 |
| Python 3.10.0，FastAPI 0.162.5 | 184 通过，7 跳过 |

跳过的 7 项是跨频道流程对真实引擎的版本。`backend.domains.recommend` 合并后会自动运行。

覆盖了重复请求、并发重复点击、跨用户访问、过期快照、模型不可用、引擎不可用和非法模型输出。另外故意破坏 11 处关键逻辑（如去掉锁或版本检查），测试全部能发现。

已知警告：Starlette 提示 `TestClient` 将不再支持 `httpx`，目前不影响结果。

## 限制

- 规则解析器只认识 18 个主题和常见句式。句子里认不出的部分会被忽略，例如“评分 8 分以上的电影”只会切到电影。
- 一句话只处理一件事。“第二个看过了，换成动漫”会请用户分两步说。
- 模型和引擎调用没有超时。接入 Gemini 前必须补上，否则慢调用会占住该会话的锁和工作线程。
- 收藏和喜欢只记录，不影响排序。还没有延迟与错误率统计。
- 匿名会话闲置 24 小时后清除，总数上限 10000，超出时先清最久未用的。没有限流。

## 待契约负责人确认

以下是契约没写明之处和当前做法。都没有改动 `contracts/`。

| 问题 | 当前做法 | 建议 |
|---|---|---|
| 会话如何传递 | Cookie `prism_session`，前端须同源访问或经 5173 代理 | 写入契约，并注明应用启动先调 `GET /session` |
| 编号冲突的错误码 | 409 `IDEMPOTENCY_CONFLICT`，与 `STALE_STATE` 区分 | 写入契约。前端遇到它应换新编号，不应原样重试 |
| 撤销目标无效 | 422，未知、已撤销和他人的事件返回相同内容 | 写入契约 |
| 版本最新但快照较旧 | 按该旧快照解析序号 | 确认是否符合预期 |
| `chat.domain` 与会话频道不同 | 以请求为准，视为用户已手动切换 | 写入契约 |
| 对话推荐的数量 | 沿用上次 `/recommend` 的 `limit`，初始为 10 | 确认默认值 |
| 未预期错误 | 500 `INTERNAL_ERROR`，格式不变 | 补入状态码列表 |

给 ML：多个主题是满足任一还是全部？假引擎按任一匹配。引擎返回须为 `list`，且与契约的排序、去重和上限规则一致，否则会被适配层拒绝。

## 下一步

1. ML 引擎合并后，用 `PRISM_ENGINE=domains` 跑集成测试。
2. 与前端联调 Cookie、代理和 409 处理。
3. 实现 Gemini 版 `IntentParser`，加超时和回退到规则解析器，再用 100 个对话案例评估。
4. 多实例部署前把会话迁到持久化存储。
