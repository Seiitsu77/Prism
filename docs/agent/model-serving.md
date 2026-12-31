# 推荐服务

更新于 2026-12-24，分支 `feature/agent-backend`。

推荐可以来自 PostgreSQL 里**经过审核的作品目录**。排序仍由推荐模块的 `backend.domains.recommend_from` 完成，后端只负责准备候选、记录版本和处理故障。

表结构与迁移见 [database.md](database.md)，记录格式见 [catalog-import.md](catalog-import.md)，性能数据见 [performance.md](performance.md)。

## 配置

| 环境变量 | 可选值 | 默认 |
|---|---|---|
| `PRISM_ENGINE` | `fake`、`domains` | `fake` |
| `PRISM_CATALOG` | `bundled`：引擎自带的作品；`postgres`：审核过的目录 | `bundled` |
| `PRISM_STORAGE` | `memory`、`postgres` | `memory` |
| `PRISM_PERSONALIZATION` | `off`、`labels`、`labels_cold_start`、`structured`、`structured_mmr`、`semantic`，除 `off` 以外都要求数据库目录。见 [personalization.md](personalization.md#开启) | `off` |
| `PRISM_INTENT_MODE` | `rules`、`hybrid`：规则没有完全读懂的搜索再问本机的 Ollama、`llm_first`：[模型先读，程序核对](llm-first.md)。超时和并发的设置见 [hybrid-intents.md](hybrid-intents.md#启用和关闭) | `rules` |

| 引擎 | 目录 | 会话 | 结果 |
|---|---|---|---|
| `fake` | `bundled` | 任意 | 可用，三部示例作品 |
| `domains` | `bundled` | 任意 | 可用，推荐模块自带的三部作品，与以前相同 |
| `domains` | `postgres` | 任意 | 可用，数据库目录 |
| `fake` | `postgres` | 任意 | **拒绝启动**：假引擎只认识自己的三部作品 |

只要有一项是 `postgres`，就必须设置 `PRISM_DATABASE_URL`。取值拼错、组合不对、数据库连不上或表结构版本不符时，服务都拒绝启动并说明原因。没有设置 `PRISM_CATALOG` 的旧配置行为不变。

## 作品怎样才能被推荐

```
JSON 记录 ──import──▶ media_items ──approve──▶ catalog_entries ──▶ 推荐
             格式校验      待审核        审核并校验       已审核，内容不可变
```

**导入不等于可用。** 只有审核过的内容会进入 `catalog_entries`，推荐只读这张表，从不读 `media_items`。

- **资格由服务器一侧的操作决定。** 记录自称 `approved`、`eligible` 或在 `provenance` 里写任何授权，都不起作用。写在顶层会因字段未知而被拒绝，写在 `provenance` 或 `metadata_json` 里只会原样保存。夹带网址、图片或不使用的来源时整条拒绝，见[没有获准的内容](catalog-import.md#没有获准的内容)。
- **审核的是当时的内容。** 之后重新导入了新版本，推荐仍用审核过的旧版本，直到再次审核。
- **来源要先登记许可。** 审核需要 `store` 和 `display`，放行语义字段还需要 `embed`，允许导出还需要 `redistribute`。缺一项就整批拒绝，见 [source-permissions.md](source-permissions.md)。
- **每次审核都要写明依据**（`--basis`），与时间一起保存在 `catalog_revisions`。
- **研究数据永远不能通过。** 导入、审核、`Media` 类和数据库约束各查一次。来源或 `provenance` 指向 MovieLens、MAL 或 Anime Compass，或带有 `research_only` 标记的记录都会被拒绝。去掉标记后改名的数据程序认不出来，仍要靠审核人把关。
- **合成数据没有特权**，同样要审核，依据写“自编数据”即可。
- **不合格的逐条拒绝**并说明原因，其余照常通过。

| 操作 | 命令（前面加 `app\.venv\Scripts\python -m app.db`） |
|---|---|
| 审核一个来源的全部作品 | `approve --source synthetic --basis "自编数据"` |
| 只审核某个快照 | `approve --source synthetic --snapshot demo-1 --basis "…"` |
| 审核指定作品 | `approve --item movie:synthetic:101 --basis "…"` |
| 导入并同时审核 | `import .\records.jsonl --approve "…"` |
| 撤下 | `withdraw --item movie:synthetic:101 --basis "…"` 或 `withdraw --source …` |
| 撤销一次撤下 | `approve --withdrawn-in 7 --basis "…"`，7 是那次 `withdraw` 输出的 `revision` |
| 查看导入数、在用数和当前版本 | `catalog` |

命令都输出 JSON。有记录被拒绝时退出码为 1。

更新已审核的作品时，建议用 `import --approve`：导入和审核在同一个事务里，要么全部生效，要么全部不生效。

**撤下的作品不会被批量审核带回来。** 按来源审核或 `import --approve` 遇到撤下过的作品会拒绝，需要用 `--item` 点名恢复。整批撤下之后要恢复时，用 `--withdrawn-in` 指明是哪一次撤下：只恢复那一次的作品，在别的时候单独撤下的不受影响。

**带复核标记的作品也不会随批量审核上线。** 记录的 `provenance.review` 有内容时，例如[取数时发现的敏感题材](wikidata-acquisition.md#色情片和敏感题材)，结果里会列出原因，要由人看过再用 `--item` 点名。内容更新后需要重新点名，在那之前继续使用上次审核过的版本。

### 彻底删除

撤下只是停止推荐，旧版本留在 `catalog_entries` 里，用来复现以前的列表。来源条款要求删除数据时，**先登记为不允许**，这样会话里的旧片名也会立即停用，再撤下，然后执行：

```sql
BEGIN;
SET LOCAL prism.allow_purge = 'on';
DELETE FROM catalog_entries WHERE split_part(item_key, ':', 2) = :source;
DELETE FROM media_items WHERE source = :source;
DELETE FROM media_presentations WHERE source = :source;
COMMIT;
```

- 然后重启服务，清掉进程内存里的副本。
- **会话记录里仍有片名**：`snapshot_items`、`search_hits`、`interaction_events`、`idempotency_records` 的旧回复，以及 `sessions.offer`。登记为不允许之后它们不再显示，但仍在库里。是否也要删除，由条款决定。现在只能删除[整个会话](persistence.md#保留与删除)，用户的反馈会一起丢掉。
- 没有先登记为不允许就删除的话，旧列表仍会显示，直到会话失效。
- 直接删除 `media_items` 里审核过的作品会被外键拒绝。

## 字段映射

`app/catalog/media.py` 把一行 `media_items` 转成推荐模块的 `Media`。审核时做一次，读入内存时再做一次，同一段代码。不能准确表示的记录会被拒绝，不会猜测或补值。

| 数据库 | `Media` | 说明 |
|---|---|---|
| `item_key` | 同名 | 用推荐模块的 `split_key` 校验，三段须与各列一致 |
| `title` 等文本 | 同名 | 由 `Media` 统一为 NFC 并合并空白 |
| 空值 | `None` | 未知就是未知。缺失的 `quality_prior` 由推荐模块按 0 排序，记录里仍为空 |
| `genres` `themes` `tags` 等数组 | 元组 | 三类标签分开保存。另外把三者的并集存入 `catalog_entries.labels`，供 SQL 筛选 |
| `episodes` `minutes` | 同名 | 未知为 `None`。有长度上限时不入选 |
| `quality_prior` `family_id` | 同名 | 原值。系列号只在同频道、同来源内有意义 |
| `creators`（JSONB） | 姓名元组 | 接受文本或带 `name` 的对象。`Media` 没有职务字段，职务只保留在记录里。没有姓名的元素会让整条被拒绝 |
| `metadata_json`（JSONB） | 规范化的 JSON 文本 | 空对象对应 `None` |
| `media_relations` 与 `provenance.untyped_relations` | `relations` | `Media` 只有一个不分类型的列表，两者合并。类型保留在审核记录里 |
| `provenance.snapshot` | `provenance.snapshot` | 来源修订号、许可和网址等保留在审核记录里 |
| `provenance.semantic_fields` | **不采用** | 见下 |

**语义字段的授权由审核人决定。** 记录自带的 `semantic_fields` 只是声明，不会生效。默认不授权任何字段，所以 `semantic_text` 为空。需要时用 `approve … --semantic-fields title themes` 明确放行。审核时会保存这段文本的哈希，内部的[语义检索](semantic-retrieval.md)据此判断向量是否可用。推荐本身不使用语义文本。

再加上 `--allow-export`，这段文本才可以[导出](semantic-retrieval.md#导出审核过的文本)给生成向量的程序。**每次审核都重新决定这两项**，没写就是收回，`import --approve` 也一样。各字段是否适合放行见 [metadata-readiness.md](metadata-readiness.md)。

推荐模块 `Media.to_database_record()` 或 `ml.ingest --database` 的输出可以直接导入，已有测试覆盖前者的往返。

作品编号不能再含冒号，例如 `game:x:a:b`。推荐模块的键规则不允许，导入时就会拒绝。

## 一次推荐

1. 一个只读事务（`REPEATABLE READ`）里做两次查询：当前目录版本，以及符合条件的作品键和版本。开启个性化时，第一次查询顺带取得喜欢的作品的版本，不增加次数。
2. 内存里没有的记录用**一次**查询补齐，与数量无关。
3. 把全部候选交给 `recommend_from`，由它复查条件、匹配主题、打分和排序。
4. 后端按契约检查结果，再写入快照。

SQL 筛选频道、长度上限、排除项和主题。这些条件只是为了少读数据，推荐模块会全部重查一遍。用户[排除的电影类型](movie-genres.md#哪些电影会被去掉)也在这里去掉，推荐模块不知道这一项。主题按推荐模块的 `clean` 规范化后，与 `labels` 精确匹配。

**打分前不截断候选。** 按 `quality_prior` 取前若干条会更快，但等于在 SQL 里重写一遍排序，换了打分策略就会出错。

### 刷新规则

**审核或撤下提交后，下一次请求就生效**，不需要重启，也没有过期时间。已经发出的列表不变。

进程内只缓存转换好的记录。每次请求由 PostgreSQL 决定哪些作品的哪个版本入选，缓存只在版本完全一致时使用，而审核过的版本不会改变，所以不会读到旧内容。多个进程各自缓存，互不影响结果。

**启动时先读入一遍**：两个频道审核过的作品读完，服务才接受请求，所以第 1 个用户不用等。读不出来时照常启动，并记一条警告，由之后的请求再读。

**缓存容量**：任何时刻都不超过 `PostgresCatalog(max_kept=…)`，默认 20 万条，每条约 2 KB。

- 放不下时先清掉本次请求用不到的，最早读入的优先。新版本读入后，同一作品的旧版本随即清掉。
- 一次请求的候选超过容量时，**全部候选照样参与排序**，只是缓存一部分，其余用完即弃。之后每次请求都要重新读入放不下的部分，会慢很多，见 [performance.md](performance.md#候选超过缓存容量)。
- 读入由一把锁逐个进行，不会同时读入同一批作品。

**不改动 Python 的垃圾回收策略**，包括冻结对象、强制回收和调整阈值。这些设置影响整个进程，不该由一次目录读取决定。由此产生的停顿见 [performance.md](performance.md#垃圾回收停顿)。

### 故障

| 情况 | 结果 |
|---|---|
| 数据库不可用、锁等待或语句超时 | 503 `SERVICE_UNAVAILABLE` |
| 查询出错、记录无法转换、引擎结果违反契约 | 503 `SERVICE_UNAVAILABLE` |
| 目录为空或没有匹配 | 200，空列表 |

任何情况都**不会**退回自带的示例作品。失败不写入，可以用同一个编号重试。启动时如果目录是空的，会记一条警告。

## 版本与复现

每份快照记录是什么产生了它。这些字段只在服务器内部，不出现在接口里。

| 列（`recommendation_snapshots`） | 内容 |
|---|---|
| `engine` | `domains` 或 `fake` |
| `model_version` | 推荐模块的 `MODEL_VERSION`。列表受用户偏好影响时后面加上 `+taste-2` 等，见 [personalization.md](personalization.md#版本与复现) |
| `catalog_revision` | 审核目录的版本。为空表示用的是引擎自带的作品，由 `model_version` 确定 |
| `config_revision` | 影响结果的配置，默认只有 `skip_ttl_seconds=…`，开启个性化时加上 `liked=hidden` 和相应的设置 |
| `ranked_at` | 计算时的应用时间，决定哪些跳过仍有效 |

加上原有的 `filters`、`item_limit` 和事件历史，就能重新算出任何一份列表：

- 目录：`catalog_entries` 保留每个审核版本的起止目录版本。`PostgresCatalog.candidates(revision=…)` 读取当时的样子。
- 排除项：由该版本时仍有效的事件、`config_revision` 和 `ranked_at` 算出。
- 排序：需要 `model_version` 对应的代码。

集成测试会跨越三个目录版本重算一整个会话的列表，逐项一致。迁移以前的快照没有后三项，保持为空，不会补填。

**目录更新不影响已发出的列表。** 快照里存的是当时的标题、分数和依据。重复请求返回原来的内容，“第二个”也仍按用户看到的列表解析。

审核过的版本由触发器保护，唯一允许的修改是结束它一次。

## 观测

每次真正计算推荐的请求写一行 JSON，记录器是 `prism.metrics`。重放、反问和版本过期不计入。启动时加上日志配置就能看到：

```powershell
app\.venv\Scripts\python -m uvicorn app.main:app --port 8000 --log-config app/logging.json
```

| 字段 | 含义 |
|---|---|
| `event` | `recommendation`，数据库故障时的 `database_failure`，以及下面的 `search` 和 `explanation` |
| `route` `outcome` `domain` | 接口、`OK` 或错误码、频道 |
| `total_ms` | 从进入处理到生成响应，含会话读写。不含 `queued_ms` |
| `queued_ms` | 从服务收到请求到开始处理，即等工作线程的时间。`search` 和 `explanation` 也有 |
| `load_ms` `save_ms` | 读取会话、保存结果的耗时 |
| `rights_ms` | 核对会话里的旧内容现在能否展示的耗时，见 [source-permissions.md](source-permissions.md#改为不允许之后) |
| `started_over` | 只有处理途中有许可失效、整个请求重做过一次时才有，值为 `true` |
| `pool_ms` `db_ms` `commit_ms` | 取得连接、查询和提交的耗时，已包含在其他各段里。只有用到数据库时才有 |
| `cpu_ms` `pid` | 占用处理器的时间，以及处理它的进程的编号 |
| `engine_ms` | 引擎调用总耗时。自带目录时就是排序耗时 |
| `catalog_ms` `rank_ms` `candidates` | 读取目录、排序的耗时和候选数。只有数据库目录才有 |
| `returned` `empty` | 返回条数，是否为空 |
| `engine` `model_version` `catalog_revision` `config_revision` | 版本 |
| `locale` `display_policy` `title_revision` | 展示语言、规则版本和片名版本。只有指定过语言时才有 |
| `totals` | 本进程启动以来的推荐次数、空结果数、失败数、数据库故障数，以及空结果率 `empty_rate` |

开启个性化时还有 `strategy`、`fallback` 等字段，见 [personalization.md](personalization.md#观测)。每个耗时包含什么，见 [ranking-strategies.md](ranking-strategies.md#记录什么)。

[搜索和解释](phase4-api-proposal.md)各写一行，不计入 `totals`：`search` 有 `outcome`、`total_ms`、`domain`、`locale`、`returned`、`more`，`explanation` 有 `outcome`、`total_ms`、`category`。失败时只有前两项。

日志不含用户说的话、搜索词、片名、筛选主题、作品键、搜索凭据、Cookie 和密码，有测试检查。SQL 错误里的参数也已隐藏，因为参数里有用户看过的作品。多进程部署时，`totals` 需要由日志系统相加。

## 以后接入训练好的模型

**只是设计，没有实现。** 现在不加载任何模型文件，也没有调用外部模型。

**产物**：一个目录，含 `manifest.json` 和权重文件，放在 Git 之外。清单至少写明：

| 内容 | 用途 |
|---|---|
| 名称、版本、类型（ALS、混合等）、格式版本 | 标识，写入快照 |
| 每个文件的 SHA-256 | 发现损坏或替换 |
| 向量维度、作品数、`item_key` 列表 | 检查形状和覆盖率 |
| 训练数据的来源、快照、许可，以及 `research_only` | 判断能否用于公开服务 |
| 训练代码版本、评估结果、适用的 `MODEL_VERSION` | 追溯 |

**加载**：启动时一次读入，之后只读。只接受 `safetensors` 或禁用 pickle 的 `npz`。pickle 和 joblib 能执行任意代码，不接受。

**启用前的检查**，任何一项不过就拒绝启动，不悄悄改用别的模型：

1. 哈希、格式版本、维度正确，数值都是有限数。
2. `research_only` 必须是 `false`，且有审核依据。**用 MovieLens 训练的模型及其衍生物不能进入公开应用。**
3. 与当前目录的重合率达到约定的下限。
4. 一组固定的合成请求得到预期结果。

**接入点**：`recommend_from` 的 `score`、`retrieve` 和 `rerank`，都由推荐模块实现。没有因子的新作品怎样打分，是混合模型的一部分，也由推荐模块决定。`SELECT` 和缓存不用改。`score` 和 `rerank` 现在可以作为[排序策略](ranking-strategies.md)接入，不用改引擎。

**用户因子**：从会话当前有效的事件临时算出，不入库。撤销后重算即可更正。[个性化推荐](personalization.md)已经这样做，可以沿用它的 `Signals`。

**版本与回滚**：

- 模型版本写入 `model_version`，例如 `als-1.0.0+<哈希前 8 位>`。权重和混合比例等配置写入 `config_revision`。
- 切换和回滚都是改一项配置后重启，旧产物至少保留到下一次切换。不涉及数据库迁移，也不改动已有快照。
- 上线前，可以用已记录的快照离线重算，比较新旧模型的列表。

**需要推荐模块提供**：清单和加载函数、固定请求与预期结果、无因子作品的规则。

## 本地演示

以下命令在 Windows PowerShell 中从仓库根目录执行。作品全部是自编的，见 `app/infra/demo-catalog.jsonl`。

**1. 启动 PostgreSQL**，并把配置读入当前窗口。首次使用先按 [database.md](database.md#本地启动windows-powershell) 第 1、2 步安装依赖和设置密码。

```powershell
docker compose -f app/infra/compose.yaml up -d --wait
```

```powershell
Get-Content app\infra\.env | Where-Object { $_ -match '^\w+=' } | ForEach-Object { $name, $value = $_ -split '=', 2; Set-Item "env:$name" $value }
```

**2. 迁移**

```powershell
app\.venv\Scripts\python -m alembic -c app/alembic.ini upgrade head
```

**3. 登记许可，导入并审核合成作品。** 导入之后、审核之前，`served` 是 0。

```powershell
app\.venv\Scripts\python -m app.db allow --source synthetic --use store display --basis "original demo data" --decided-by "项目"
```

```powershell
app\.venv\Scripts\python -m app.db import app\infra\demo-catalog.jsonl
```

```powershell
app\.venv\Scripts\python -m app.db catalog
```

```powershell
app\.venv\Scripts\python -m app.db approve --source synthetic --basis "original demo data"
```

**4. 启动服务。** 在第二个窗口里先重复第 1 步的读取配置，再执行：

```powershell
$env:PRISM_ENGINE = 'domains'; $env:PRISM_CATALOG = 'postgres'; app\.venv\Scripts\python -m uvicorn app.main:app --port 8000 --log-config app/logging.json
```

**5. 请求推荐。** 回到第一个窗口，先定义一个小函数。它保留 Cookie，并按 UTF-8 解码。

```powershell
$web = New-Object Microsoft.PowerShell.Commands.WebRequestSession
function Send-Prism($Path, $Body) {
    $options = @{ Uri = "http://127.0.0.1:8000/api/v2/$Path"; WebSession = $web; UseBasicParsing = $true }
    if ($Body) { $options += @{ Method = 'Post'; ContentType = 'application/json; charset=utf-8'; Body = ($Body | ConvertTo-Json -Depth 5) } }
    [Text.Encoding]::UTF8.GetString((Invoke-WebRequest @options).RawContentStream.ToArray()) | ConvertFrom-Json
}
```

```powershell
$list = Send-Prism 'recommend' @{ request_id = 'demo-1'; state_version = 0; limit = 10; filters = @{ domain = 'movie'; themes = @('悬疑'); max_minutes = 125 } }; $list.items | Format-Table item_key, title, minutes, score
```

应得到三部，依次是 101《雾港第九夜》、102《倒数的棋手》和 106《银色潮汐》。它们的“悬疑”分别来自主题、类型和标签。103 超过 125 分钟，105 片长未知，都不入选。

**6. 提交反馈**：把第一部标为看过。

```powershell
$after = Send-Prism 'feedback?include=feedback' @{ event_id = 'demo-w'; state_version = 1; action = 'watched'; item_key = 'movie:synthetic:101'; snapshot_id = $list.snapshot_id }; $after.items | Format-Table item_key, title
```

剩下 102 和 106。

**7. 重启服务**：在第二个窗口按 Ctrl+C，再执行一次第 4 步的命令。

**8. 检查重启后的状态。** Cookie 还在 `$web` 里，会话应该原样恢复。

```powershell
$again = Send-Prism 'session?include=feedback'; $again.state_version; $again.items | Format-Table item_key, title; $again.feedback.active_events | Format-Table action, title
```

版本是 2，列表仍是 102 和 106，“看过”仍然有效。再撤销，101 会回到第一位：

```powershell
(Send-Prism 'feedback' @{ event_id = 'demo-u'; state_version = 2; action = 'undo'; target_event_id = 'demo-w' }).items | Format-Table item_key, title
```

不重启也能更新目录。撤下 102 后重新请求，它就不再出现：

```powershell
app\.venv\Scripts\python -m app.db withdraw --item movie:synthetic:102 --basis "demo"
```

```powershell
(Send-Prism 'recommend' @{ request_id = 'demo-2'; state_version = 3; limit = 10; filters = @{ domain = 'movie'; themes = @('悬疑'); max_minutes = 125 } }).items | Format-Table item_key, title
```

## 已知限制

- 审核依据只是一段文字。命令不核实审核人身份，权限取决于谁能连接数据库。
- 主题匹配区分大小写，也不认同义词。这是推荐模块的规则，两种目录一致。
- 默认排序只看 `quality_prior`，个性化要[主动开启](personalization.md#开启)。不同来源的先验没有校准过。
- 旧的审核版本会一直保留，需要时按[彻底删除](#彻底删除)清理。
- 接口只提供动漫和电影。剧集和游戏可以导入和审核，但不会被推荐。
