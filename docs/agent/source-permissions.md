# 来源许可与展示资料

更新于 2026-12-22，分支 `feature/agent-backend`。需要数据库迁移 `0005`。

- **许可登记**：每个来源可以用来做什么，由人逐项决定并留下依据。**没有登记的用途一律拒绝。**
- **哪些地方真的会检查、哪些只是记录**，见 [Phase 6A 的审计](phase6a-permissions.md#一现有许可在哪里执行)。
- **展示资料**：原名、原始语言和年份，只给人看，不参与推荐。每个来源分开存放，可以一次全部删除。

目前没有接口返回展示资料，[元数据契约](movie-catalog-integration.md#五元数据契约提案)还在评审。电影的[中英文片名](bilingual-titles.md)是另一张表，有自己的导入命令和查询接口。登记表里也没有任何真实来源，程序不替人做决定。Wikidata 的 `store` 和 `display` 已由产品负责人批准（2026-12-23），[导入时登记](wikidata-import-plan.md#最小许可登记)。

## 许可登记

| 用途 | 在 Prism 里是什么 | 哪些操作要先查它 |
|---|---|---|
| `store` | 写入数据库和备份 | `import`、`approve`、`import-presentations`、`import-titles`，以及每次片名查询 |
| `display` | 出现在推荐列表或卡片里 | `approve`、`import-presentations`、`import-titles`，以及每次片名查询 |
| `embed` | 文本用来生成向量 | `approve --semantic-fields`、`export-texts`、`import-embeddings` |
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

新的导入、审核、导出和向量立即被拒绝，[中英文片名](bilingual-titles.md#许可与删除)立即停止返回。**已有的内容不会自动撤下或删除**，因为该怎么处理取决于条款。`permissions` 会在 `not_permitted` 里列出还有哪些内容在用而没有许可，这时退出码为 1，可以用来定期检查。然后由人决定：

| 要做的 | 命令 |
|---|---|
| 停止推荐 | `withdraw --source … --basis "…"` |
| 删除展示资料 | `remove-presentations --source …` |
| 删除中英文片名 | `remove-titles --source …` |
| 删除全部内容 | [彻底删除](model-serving.md#彻底删除) |

这几步都不需要许可。正在进行的写入会先完成，决定随后生效，所以不会有决定之后才提交的旧写入。

许可到期也一样：新操作被拒绝，已有内容继续提供，直到有人处理。

### 从旧版本升级

迁移不会替以前的数据补登记，因为没有人问过。升级后：

- 已经审核过的作品**照常推荐**，已有向量照常可用。
- 再次导入、审核、导出或导入向量之前，要先登记。
- `permissions` 会列出这些内容都还没有许可。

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
| `app.catalog.permissions.Permissions(db).require(source, *uses)` | 没有许可时抛出 `NotPermitted`，并让新的决定等到本事务结束 |
| `app.catalog.presentations.import_presentations(engine, lines, strict=False)` | 导入展示资料 |
| `app.catalog.presentations.remove_presentations(engine, source)` | 删除一个来源的展示资料 |

以后新增使用外部数据的操作时，在 `permissions.NEEDS` 里写明需要哪些用途，并在写入的同一事务里先调用 `require`。

## 已知限制

- 程序不核实是谁做的决定，权限取决于谁能连接数据库。
- 推荐接口在每次请求时不查登记，只在审核时查。要立即停止展示，请撤下作品。只有片名查询每次都查。
- 没有到期提醒，要定期运行 `permissions`。
- 直接写 SQL 可以绕过登记检查，只有研究来源另有数据库约束。
