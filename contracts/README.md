# Prism Web API v2

浏览器只访问同源 `/api/v2`，请求与响应均为 JSON。应用按服务端 Cookie `prism_session` 识别会话，不接受客户端指定用户。Cookie 仅在 `/api/v2` 发送，带 HttpOnly、SameSite=Lax，HTTPS 环境应配置 Secure。成功返回 200，状态和展示查询响应均为 `Cache-Control: no-store`。

## 会话与推荐

| 方法与路径 | 请求 | 响应 |
| --- | --- | --- |
| GET /session | 无 | 读取或创建会话，返回当前状态 |
| POST /recommend | request_id, state_version, filters, limit（整数 1–50） | 状态 |
| POST /chat | request_id, state_version, domain, message（1–1000 字）, snapshot_id（必传，可为 null） | 状态与 reply，仅写入反馈时附 event_id |
| POST /feedback | event_id, state_version, action。普通操作另传 item_key、snapshot_id，undo 另传 target_event_id | 状态与 event_id |

状态包括非负整数 `state_version`、字符串或 null 的 `snapshot_id`、`filters`、按展示顺序排列的 `items`。新会话为版本 0、无快照、anime、空主题和空列表。3B 前端的 HTTP 首访引导可以在跳过时发起一次电影推荐，已有快照仍按服务端恢复。

- 频道为 `anime` 或 `movie`。筛选仅含 domain、themes 和可选的正整数上限，动漫用 max_episodes，电影用 max_minutes。切换频道不换算长度，电影排除类型由服务端单独保存。
- themes 最多提交 20 项，每项去除两端空白后 1–50 字，按首次出现去重，多项任一命中。直接提交 21 项返回 422。3B 上限补丁要求聊天追加时按去重、删除后的数量判断，超限追问且保留整个状态。
- 作品键 `domain:source:id` 是唯一关联依据。每项还含非空 title、有限 score、字符串数组 evidence 及 episodes 或 minutes。长度未知可为 null，有上限时必须排除。分数只在本次排序中有意义。标签可能仅来自筛选，不能单独说明个性化原因。

## 可选反馈状态

以上四个接口都支持 `?include=feedback`。省略时响应没有 feedback，未知取值忽略。带上时额外返回与该版本一致、覆盖两个频道的完整对象。客户端整体替换，不能把旧记录合并进来。下例对应 [flow.json](flow.json) 第三步。

```json
{
  "feedback": {
    "saved_item_keys": [],
    "liked_item_keys": [],
    "active_events": [
      {"event_id":"e1","action":"watched","item_key":"movie:demo:2","title":"弈局尽头","state_version":3}
    ]
  }
}
```

- 收藏键与喜欢键各自去重。有效事件按发生顺序排列，title 是反馈时的标题，state_version 为该次写入后的版本。撤销目标与撤销事件本身均不进入有效列表。所有列表为空时均返回 `[]`。
- 只有显式 like 进入偏好。同一作品的多次喜欢要全部撤销才失效。启用个性化后隐藏已喜欢作品。save 只收藏，watched 持续排除，skip 限时隐藏，默认 24 小时，过期不会删除该事件。
- 聊天里的“第二部”按指定快照的一基序号解析。点按反馈、手动切频道直接请求服务端，不调用模型。含糊指代应追问，不写反馈也不递增版本。

## 片名展示查询

`POST /presentations/lookup` 不读写会话，也不创建 Cookie。请求仅含 item_keys，数组长 1–50，键匹配 `^movie:wikidata:Q[1-9][0-9]{0,111}$`。服务端按首次请求顺序去重，省略无法展示的键。未使用 PostgreSQL 目录时返回 `{"items":[]}`。以下均为合成示例。

```json
{"item_keys":["movie:wikidata:Q900001"]}
```

```json
{"items":[{"item_key":"movie:wikidata:Q900001","title_zh_cn":"深空来信","title_en":"Letters from Orbit","poster_url":null}]}
```

按界面语言优先展示 zh-CN 或 en，缺一时使用另一种。匹配记录两名皆 null 才显示片名待补。缺少匹配记录或查询失败时保留推荐卡片原名，不能改变排序、反馈或版本。poster_url 当前恒为 null。

## 并发和错误

聊天与推荐共用 request_id 的幂等空间，反馈独用 event_id。会话内先查重放再核对版本，成功修改仅增加一次版本。同键同载荷返回首次处理时的结果，include 不参与幂等比较。网络中断后重试须复用标识与完整载荷。客户端忽略落后版本。

错误体示例为 `{"error":{"code":"STALE_STATE","message":"请刷新当前列表"}}`。失败不允许部分写入。

| 状态 | 含义与客户端处理 |
| --- | --- |
| 404 | SNAPSHOT_NOT_FOUND 表示快照未知或不可见。EVENT_NOT_FOUND 表示目标未知、属于其他会话或已撤销 |
| 409 | STALE_STATE 或 IDEMPOTENCY_CONFLICT。重新读取会话，让用户看清新列表后决定操作，禁止自动在新列表重放旧序号 |
| 422 | 参数或操作不合法，先修正输入 |
| 503 | 暂时不可用，允许复用原请求重试 |

## 运行边界与验收

[六步示例](flow.json) 使用合成目录。随机快照及聊天事件 ID 仅按引用关系匹配，客户端提供的事件 ID 必须原样返回。执行 `python -B -m pytest -q scripts/test_http_contract.py`，分别在 fake 和 domains 引擎上用真实 HTTP 验证，内存会话、bundled 目录、rules 解析、个性化关闭。首轮 Python 同步入口仍为 `backend.domains.recommend(*, filters, limit, excluded)`，服务端持有身份、快照和策略选择。

3A 主线有 rules 和可选 hybrid，3B 后端再提供可选 llm_first。默认始终为 rules。模型只能提议意图，服务端负责核对和写入。BYOK 能力查询、外部模型密钥、语音、剧集和游戏均未列入以上契约。`GET /healthz` 在 API 前缀之外，只检查基础服务与已配置存储可用性，不能证明目录非空或延迟达标。
