# 来源许可与展示资料

更新于 2026-12-31，分支 `feature/agent-backend`。需要数据库迁移 `0005`。

- **许可登记**：每个来源可以用来做什么，由人逐项决定并留下依据。**没有登记的用途一律拒绝。**
- **哪些地方真的会检查、哪些只是记录**，见 [Phase 6A 的审计](phase6a-permissions.md#一现有许可在哪里执行)。
- **展示资料**：原名、原始语言和年份，只给人看，不参与推荐。每个来源分开存放，可以一次全部删除。

目前没有接口返回展示资料，[元数据契约](movie-catalog-integration.md#五元数据契约提案)还在评审。电影的[中英文片名](bilingual-titles.md)是另一张表，有自己的导入命令和查询接口。登记表里也没有任何真实来源，程序不替人做决定。Wikidata 的 `store` 和 `display` 已由产品负责人批准（2026-12-23），[导入时登记](wikidata-import-plan.md#最小许可登记)。

## 许可登记

| 用途 | 在 Prism 里是什么 | 哪些操作要先查它 |
|---|---|---|
| `store` | 写入数据库和备份 | `import`、`approve`、`import-presentations`、`import-titles`，以及**每次读取** |
| `display` | 出现在推荐列表或卡片里 | `approve`、`import-presentations`、`import-titles`，以及**每次读取** |
| `embed` | 文本用来生成向量 | `approve --semantic-fields`、`export-texts`、`import-embeddings`，以及每次向量检索 |
| `redistribute` | 数据离开数据库 | `approve --allow-export`、`export-texts` |
| `train` | 训练模型 | 只登记。Prism 的后端不训练模型 |
| `image` | 海报等图片 | 只登记。目前不处理图片 |

**把片名交给语言模型不在这六种之内**，允许其中任何一种都不代表可以。它分为本机处理和外部服务，[单独登记](title-review.md#1-模型用途的许可)。

六种用途互不包含，允许一种不会带来另一种。导出文本要求同时有 `embed` 和 `redistribute`：文件一旦写出，程序就不知道它去了哪里，也收不回来。

### 登记

```powershell
app\.venv\Scripts\python -m app.db allow --source synthetic --use store display --basis "自编数据" --decided-by "项目"
```

```powershell
app\.venv\Scripts\python -m app.db deny --source synthetic --use train --basis "用不到" --decided-by "项目"
```

```powershell
app\.venv\Scripts\python -m app.db permissions
```

| 参数 | 含义 |
|---|---|
| `--source` | 作品键中间那一段，如 `wikidata` |
| `--use` | 一个或多个用途 |
| `--basis` | **必填**，为什么可以或不可以 |
| `--decided-by` | **必填**，由哪个职责决定，如“产品负责人”。不要写人名 |
| `--terms-url` `--terms-dated` | 条款链接，以及条款的日期，例如页面的最后编辑日期 |
| `--valid-until` | 只用于 `allow`。最后有效的一天（UTC），过后自动失效 |
| `--max-age-days` `--notice` | 只用于 `allow`。最长保存天数，以及必须原样显示的声明。**登记后这项用途仍会被拒绝**，见下文 |

- **以最新的决定为准。** 以前的决定保留，不能修改或删除。内容与当前决定相同时不重复记录。
- **附带条件的许可暂时等于不允许。** 现在没有程序按期限删除数据，也没有界面显示声明。照常放行就等于违反条件，所以先拒绝，等这两项做好再放开。
- **研究来源只能登记为不允许。** MovieLens、MAL、MyAnimeList 和 Anime Compass 由程序和数据库约束各拦一次。
- **TMDB 也只能登记为不允许**，由程序拦截。以后若要使用，须先改 `app/catalog/records.py`，不是加一行许可就行。许可针对来源，不针对记录里夹带的网址和图片，[导入和审核会另外检查](catalog-import.md#没有获准的内容)。
- 记录自己写的 `license` 或授权不起作用。

### 被拒绝时

`import`、`approve`、`import-presentations` 和 `import-titles` 遇到没有许可的来源时**整批不写**，并说明是哪个来源、哪种用途、为什么。这与格式不合格不同，后者只拒绝那一条。

`export-texts` 跳过该来源的作品，原因是 `source_not_permitted`，退出码为 1。`import-embeddings` 逐条拒绝，原因是 `not_permitted`。

程序按作品键里的来源查登记。**一条记录若混入了别的来源的内容，程序看不出来**，要靠转换程序和审核人保证。

### 改为不允许之后

**从下一次请求起，这个来源的内容全部停用，不用重启。** 明确拒绝、已经到期、从未登记，三种情况一样处理。读不到登记时，用到片库的请求返回 503，不写入任何内容，也不沿用上一次的结果。

| 哪里 | 停用后 |
|---|---|
| 推荐、搜索、助手查资料、推断口味 | 不再出现，不论是否带语言。作品和片名分别查各自的来源 |
| 推荐理由 | 404 `ITEM_UNAVAILABLE`。理由参照的那部停用时，不再给出个性化理由 |
| 向量，只有 `embed` 失效时 | 不参与检索，也不代表用户的口味。作品仍可以按标签等其他方式推荐 |
| 会话里的旧列表 | 只要有一部停用，整份显示为空。编号和版本不变，读取不写入 |
| 收藏、喜欢和看过 | 记录、计数和编号都保留，仍可撤销，片名为空 |
| 助手的旧回复和记忆 | 提到过它的回复换成中性提示，“刚才那部”不再指向它 |

导入、审核、导出和写入向量照旧被拒绝。

**怎样保证一致：**

- 每个请求读一次登记，整个请求都用这一份。超过 1 秒（例如在等模型）就重新读，不跨请求保存。
- 写入前在同一个事务里再读一次。有内容在这期间停用时，什么都不写，整个请求重做一次。再次遇到变化就返回 503，用户可以重试。
- 等模型时不占用数据库连接。模型写的推荐理由，返回前也再查一次。
- 把会话里的片名交给模型之前，重新读登记，发送前再读一次。来源已经停用就不问模型，整个请求重做。
- 只读的请求以它读到登记的那一刻为准。在那之后才记下的拒绝，从下一次请求起生效。

**重新允许后**，旧列表和片名会恢复，但只限作品、快照和片名都与当时完全相同的。停用期间被删除、撤下或换过内容的，继续隐藏。用户已经撤销的反馈不会回来。许可没有中断过时，旧列表保持原样，不因为改名或撤下而变化。

**数据不会自动删除**，因为该怎么处理取决于条款。`permissions` 会在 `not_permitted` 里列出还留着哪些内容，这时退出码为 1，可以用来定期检查。服务启动时，如果目录里有来源不能展示，日志会写明有几个。然后由人决定：

| 要做的 | 命令 |
|---|---|
| 停止推荐 | `withdraw --source … --basis "…"` |
| 删除展示资料 | `remove-presentations --source …` |
| 删除中英文片名 | `remove-titles --source …` |
| 删除全部内容 | [彻底删除](model-serving.md#彻底删除) |

这几步都不需要许可。正在进行的写入会先完成，决定随后生效，所以不会有决定之后才提交的旧写入。

### 从旧版本升级

**2026-12-31 起，没有登记的来源升级后会立即停用**，列表可能变空，收藏的片名会消失。登记之后恢复。迁移不会替以前的数据补登记，因为没有人问过。

升级前先做[只读核验](permission-enforcement-plan.md#升级前的只读核验)：`permissions` 的退出码必须是 0，再查只留在旧会话里的来源。发现问题就停止升级，由有权决定的人登记，或者接受它们停用。**这两步还没有在任何真实数据库上运行过。**

升级前的聊天没有记录回复提到了哪些作品。用户重发那时的请求，会得到中性提示，助手也会忘掉“刚才那部”。

**不要在有来源停用时直接换回旧版本**，旧片名会立即重新出现，见[回退风险](permission-enforcement-plan.md#回退风险)。

## 展示资料

每行一条 JSON，UTF-8。作品必须已经导入，是否审核过不影响。

```json
{"schema_version": 1, "item_key": "movie:synthetic:101", "source": "synthetic", "original_title": "The Ninth Night", "original_language": "en", "release_year": 2019, "provenance": {"snapshot": "demo-1", "retrieved_at": "2026-12-22T08:00:00Z"}}
```

| 字段 | 要求 |
|---|---|
| `schema_version` | **必填**，整数 1 |
| `item_key` | **必填**，已导入的作品 |
| `source` | **必填**，资料来自哪里。可以与作品键里的来源不同 |
| `original_title` | 1 至 300 个字符，或 `null` |
| `original_language` | 语言代码，如 `en`、`zh-CN`、`zh-Hant`，或 `null` |
| `release_year` | 1870 至明年，或 `null` |
| `provenance` | **必填**，`snapshot` 和带时区的 `retrieved_at` 都不能少，其余键原样保存 |

原名、语言和年份至少要有一项。出现其他字段（如简介、海报地址）时整条拒绝：它们的许可要另外判断，加入时需要新的迁移。

```powershell
app\.venv\Scripts\python -m app.db import-presentations .\shown.jsonl
```

```powershell
app\.venv\Scripts\python -m app.db remove-presentations --source synthetic
```

- 同一作品、同一来源的新记录整条替换旧的。新记录没写的字段变为未知，不保留旧值。
- 重复导入同一文件不产生任何写入。加 `--strict` 后，有一条不合格就全部不写。加 `--sha256` 后，文件与给出的摘要不同就全部不写。
- 删除一个来源只删它自己的行，同一作品来自其他来源的资料不受影响。备份里的副本要另外处理。
- 推荐、语义文本和向量都不读这张表，导入前后的推荐结果和文本哈希相同。

作品记录里原有的 `original_title` 和 `release_year` 仍然保留，它们是推荐模块的输入，随作品一起审核。**`remove-presentations` 不会删除那两列**，需要时用[彻底删除](model-serving.md#彻底删除)。所以来自可能要求删除的来源的资料，只应写进展示资料，不要写进作品记录。Wikidata 是 CC0，两边都可以写，见[转换程序的格式](wikidata-adapter-handoff.md#输出二presentationsjsonl)。

## 在代码中

| 函数 | 作用 |
|---|---|
| `app.catalog.permissions.decide(engine, source, uses, allowed=…, basis=…, decided_by=…, terms=Terms(…))` | 记录决定 |
| `app.catalog.permissions.overview(engine)` | 与 `permissions` 命令相同 |
| `app.catalog.permissions.Permissions(db).require(source, *uses)` | 写入时用。没有许可时抛出 `NotPermitted`，并让新的决定等到本事务结束 |
| `app.catalog.rights.current(engine, db)` | 读取时用。这个请求已经读过登记时直接用，读不到时 503 |
| `app.catalog.shown.Shown(engine).hidden(references)` | 给用户看过的作品里，哪些现在不能再展示 |
| `app.catalog.presentations.import_presentations(engine, lines, strict=False)` | 导入展示资料 |
| `app.catalog.presentations.remove_presentations(engine, source)` | 删除一个来源的展示资料 |

以后新增使用外部数据的操作时，在 `permissions.NEEDS` 里写明需要哪些用途。写入时在同一事务里先调用 `require`，读取时用 `rights.current`。助手的新回答要把用到的作品记进 `_Turn.used`，否则重发请求时无法判断能否展示。

## 已知限制

- 程序不核实是谁做的决定，权限取决于谁能连接数据库。
- 已经打开的页面收不回来，要等它刷新或发出下一次请求。
- 会话存在内存里时，写入前的复核和写入不在同一个事务里，中间有不到一次请求的空隙。下一次读取会再次过滤。
- 没有到期提醒，要定期运行 `permissions`。
- 直接写 SQL 可以绕过登记检查，只有研究来源另有数据库约束。
