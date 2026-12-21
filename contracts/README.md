# v2 · 首轮契约
[flow.json](flow.json) 是按顺序调用的合成示例，所有标题、ID、评分均为虚构。ID 仅用于关联，真实系统不得硬编码示例编号。根路径 /api/v2，JSON，成功 200。空会话从版本 0 开始，身份由服务端会话决定。

| 方法与路径 | 请求 | 响应 |
| --- | --- | --- |
| POST /chat | request_id, state_version, domain, message, snapshot_id (可为空) | 状态 + reply，写入时附 event_id |
| POST /recommend | request_id, state_version, filters, limit (1–50) | 状态 |
| POST /feedback | event_id, state_version, action，常规操作传 item_key 与 snapshot_id，undo 传 target_event_id | 状态 + event_id |
| GET /session | 无 | 当前状态 |

状态为 state_version (非负整数)、snapshot_id (字符串或 null)、filters、items (按显示顺序)。初始为 anime、空 themes、空 items、无快照。filters 含 domain、themes 字符串列表，可选正整数上限 anime.max_episodes 或 movie.max_minutes，字段平铺如示例。项目键格式 domain:source:id，标题非空，score 有限，evidence 为字符串列表，episodes 或 minutes 可空。存在上限时未知值不入选。

## Python 引擎接口
从 backend.domains 导入同步函数 recommend(*, filters, limit, excluded)。其中 filters 为上述字典，limit 为整数，excluded 为作品键字符串列表。返回 list[dict]，结构与 items 一致。稳定排序，分数相同按 item_key 升序，去重后截断。首轮使用示例中的三部作品。用户身份、会话及快照由 API 保管。下一版再引入个人向量。

## 一致性约束
- request_id 或 event_id 在同一会话内幂等，先检查重放再检查版本。同键同载荷返回原响应，同键不同载荷返回 409。客户端忽略比当前状态更旧的响应。
- action 支持 watched、save、like、skip、undo。按不可变快照中的一基序号解析。撤销仅针对本会话仍有效事件。修改成功增加一次版本，澄清不修改版本。
- 失败格式 {"error":{"code":"STALE_STATE","message":"请刷新当前列表"}}。409 重新读取会话，422 参数不合法，404 快照不存在或不属于当前会话，503 服务不可用。任何失败均不得部分写入。
