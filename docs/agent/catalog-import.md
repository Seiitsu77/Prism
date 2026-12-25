# 作品目录导入

更新于 2026-12-22，分支 `feature/agent-backend`。格式版本 `schema_version = 1`。

把整理好的 JSON 记录校验后写入 `media_items`、`media_sources` 和 `media_relations`。**导入的作品不会直接出现在推荐里**，需要先审核，见 [model-serving.md](model-serving.md#作品怎样才能被推荐)。

## 使用

先按 [database.md](database.md#本地启动windows-powershell) 启动数据库并建表。文件是 UTF-8 的 JSON Lines，每行一条记录。

**来源要先登记许可**，否则整批不写。同时审核还需要 `display`，见 [source-permissions.md](source-permissions.md)：

```powershell
app\.venv\Scripts\python -m app.db allow --source synthetic --use store display --basis "自编数据" --decided-by "项目"
```

```powershell
app\.venv\Scripts\python -m app.db import .\records.jsonl
```

加上 `--strict` 后，只要有一条记录不合格就全部不写：

```powershell
app\.venv\Scripts\python -m app.db import .\records.jsonl --strict
```

在同一个事务里导入并审核，引号里写依据：

```powershell
app\.venv\Scripts\python -m app.db import .\records.jsonl --approve "自编数据"
```

加上 `--sha256` 后，文件的 SHA-256 与给出的不同就全部不写。先检查、后导入的文件要用它，以免中间被改动。`import-presentations` 也有这个选项。

在代码中调用 `app.catalog.importer.import_records(engine, lines, strict=False, approve=None)`，返回同样的报告。

最小的记录：

```json
{"schema_version": 1, "item_key": "movie:synthetic:8", "title": "光之匣", "provenance": {"snapshot": "fixture-1"}}
```

## 记录格式

只校验，不修正。类型必须准确，`"12"` 不能代替 `12`。出现表中没有的字段，整条记录不通过。

| 字段 | 要求 |
|---|---|
| `schema_version` | **必填**，整数 1 |
| `item_key` | **必填**，`domain:source:id`，最多 128 个字符。`domain` 为 `anime`、`movie`、`tv` 或 `game`；`source` 用小写字母、数字、`_`、`-`；`id` 不含空白和冒号 |
| `domain` `source` `external_id` | 可省略。写了就必须与 `item_key` 一致 |
| `title` | **必填**，不能为空白 |
| `original_title` `description` | 非空白文本或 `null` |
| `alternative_titles` `genres` `themes` `tags` `studios` `platforms` | 文本数组，每项非空白，最多 200 个字符 |
| `creators` | JSON 数组，元素可以是文本或对象 |
| `release_year` | 1 至 9999 的整数或 `null` |
| `family_id` | 最多 200 个字符的文本或 `null` |
| `quality_prior` | 0 至 1 的数字或 `null` |
| `popularity` | 不小于 0 的数字或 `null` |
| `rating_count` | 不小于 0 的整数或 `null` |
| `episodes` `minutes` | **正整数或 `null`**。0 不通过，未知请写 `null` |
| `metadata_json` | JSON 对象，不能是字符串或 `null` |
| `relations` | 见[作品关系](#作品关系) |
| `provenance` | **必填**，JSON 对象，见下表 |
| `research_only` | 可省略。只允许 `false`，其他任何值都按研究数据拒绝 |

`provenance` 的内容原样存入 `media_items.provenance`，包括下表以外的键，但[不能夹带网址、图片或不使用的来源](#没有获准的内容)。

| 键 | 要求 |
|---|---|
| `snapshot` | **必填**，来源快照的标识，非空白文本 |
| `retrieved_at` | 获取时间，ISO 8601，必须带时区 |
| `url` `license` `content_hash` | 非空白文本。只有 `url` 和 `license` 可以是网址 |

有 `retrieved_at` 时，还会在 `media_sources` 写一行来源记录。没有时不写，因为该表要求填获取时间，而导入时间不是获取时间。

## 未知值

- 省略或 `null` 表示**未知**，数据库存 `NULL`，不会填 0 或其他默认值。
- 数组和 `metadata_json` 不接受 `null`，未知时省略即可。数据库的这些列不允许 `NULL`，所以存为空数组或空对象。
- 因此，**空数组只表示“没有记录”，不表示“确实没有”**。读取方不要把空的 `genres` 当成“无类型”。目前无法表达“已确认没有”。

## 写入规则

- **一批一个事务。** 先校验全部记录，再打开事务写入。数据库报任何错误时整批回滚，并返回错误。
- **不合格的记录逐条拒绝**，其余照常写入。需要“全部合格才写入”时用 `--strict`。
- **重复导入不改变任何数据**，`updated_at` 也不变。
- **以最后一次导入为准，整条替换。** 新记录省略的字段会变回未知，避免把旧快照的值记在新快照名下。程序无法判断快照的新旧，请按顺序导入。
- **不会删除作品。** 文件里没有提到的作品保持不变。
- 同一文件里有相同的 `item_key` 时，采用第一条合格的，其余报告为重复。

## 研究数据

满足任一条件就拒绝，`--strict` 与否都一样：

- 记录或 `provenance` 带有 `research_only`，且值不是 `false`。
- `item_key`、`source` 或 `provenance` 顶层的任一文本值以 `movielens`、`myanimelist`、`mal` 或 `anime compass` 开头，不分大小写。`mal` 要求是完整的词，所以 `mal-2024` 会被拒绝，`malta` 不会。

这只能拦住有标记的记录。去掉标记后改名的数据无法识别，授权审核仍由数据提供方负责。其他来源能否导入，只看有没有人[登记过许可](source-permissions.md)，不看记录自己的说法。

## 没有获准的内容

来源获准，不等于记录里夹带的东西也获准。所以在第一次写入之前，会查**整条原始记录**，包括程序不认识、只是原样保存的键，不论嵌套多深。发现以下任何一种，就以 `not_cleared` 拒绝整条记录，不会只去掉那一处：

- **网址**，也包括 `//host/…`、`data:` 和转义过的写法，写在值里或键名里都算。只有两处例外：`provenance` 顶层的 `url` 和 `license`，必须是**一个**完整的 `http(s)` 网址。它要有主机名，不带用户名和反斜杠，里面不再夹带别的网址，不指向图片文件，也不指向不使用的来源。转义过的部分先还原再查。
- **图片**：名为 `poster`、`image`、`backdrop`、`cover` 等的字段（可带 `_url`、`_path` 等），以及以图片扩展名结尾的路径。
- **不使用的来源**：TMDB、MovieLens、MAL、MyAnimeList 和 Anime Compass，出现在键、值、关系目标或系列编号里都算。

标题、简介、类型、人名等给人看的文字只查网址、图片路径和 `tmdb`、`themoviedb`，所以《Mal》《.hack//SIGN》和“MAL：起源”照常通过。空格后面直接跟 `//` 的不行，例如“A // B”，因为推荐模块的 `Media` 也不接受。片名文件里的片名、展示资料也按同样的规则检查。

- **审核时再查一次**，所以加上这项检查之前就导入的记录不能上架。已经上架的不会自动撤下：再审核一次，报告会把它们列为被拒绝，然后用 `withdraw` 撤下。
- 报告只写是哪个字段、哪一类问题，不重复网址或键名。
- 程序只认得出“写明了自己是什么”的内容。没有标记的图片或文字是否获准，仍由数据提供方和审核人负责。
- 真实的转换结果用 `python -m app.catalog verify-converted` 检查，它用同一套规则，不需要数据库。

## 作品关系

```json
"relations": [{"relation": "sequel_of", "item_key": "anime:synthetic:1"}]
```

读作“本作品是 `anime:synthetic:1` 的续作”。目前只接受 `sequel_of`（续作）和 `adaptation_of`（改编自）。词表在 `app/catalog/records.py` 的 `RELATION_TYPES`，含义约定后加一行即可。

以下关系**不写入，只报告**，作品本身照常导入。程序不会猜测类型，也不会为缺失的作品建占位记录。

| 原因 | 情况 |
|---|---|
| `no_type` | 只给了作品键，没有类型 |
| `unknown_type` | 类型不在词表里 |
| `unknown_target` | 目标作品既不在库里，也不在本批里 |
| `self` | 指向自己 |

未写入的关系不会保存在数据库里。目标作品入库或词表扩充后，重新导入同一文件即可补上。

重新导入时，会删除该来源以前写入、但新记录不再提到的关系。其他来源写入的关系不受影响。

## 报告

命令输出一个 JSON 对象。全部合格时退出码为 0，有记录被拒绝或审核没通过时为 1。数据库出错时退出码也是 1，但输出的是 `Nothing was written: …`，没有报告。

| 字段 | 含义 |
|---|---|
| `total` `written` | 记录总数，是否已写入 |
| `inserted` `updated` `unchanged` | 新增、有变化、无变化的作品数 |
| `relations_added` `relations_removed` | 新增和删除的关系数 |
| `rejected` | 被拒绝的记录：行号、键、原因、具体问题。原因为 `invalid_json`、`invalid`、`research_only`、[`not_cleared`](#没有获准的内容) 或 `duplicate` |
| `skipped_relations` | 未写入的关系：行号、键、类型、目标、原因 |
| `approval` | 使用 `--approve` 时的审核结果：目录版本，新增、更新、不变的数量，以及被拒绝的作品和原因。否则为 `null` |

问题说明只写字段和规则，不重复数据内容。

## 与推荐模块的导出配合

推荐模块的导出可以直接导入。`<来源>` 不能是 `movielens`，它会拒绝导出研究数据：

```powershell
$env:PYTHONUTF8 = '1'; cmd /c "app\.venv\Scripts\python -m ml.ingest <来源> .\raw.jsonl --snapshot <快照> --database > records.jsonl"
```

这里通过 `cmd` 重定向，因为 Windows PowerShell 的 `>` 会写成 UTF-16，无法导入。

不带 `--database` 的输出不能导入：`metadata_json` 是字符串，长度可能是 0，还多一个 `semantic_text` 字段。

导出的关系没有类型，保存在 `provenance.untyped_relations`。它们不写入 `media_relations`，但审核后会作为 `Media.relations` 交给推荐模块。

`provenance.semantic_fields` 只作为声明保存，是否可用由审核人决定。

导出里没有 `retrieved_at`、`url` 和 `license`，因为 `Media` 没有存放它们的地方。没有 `retrieved_at` 就不会写入 `media_sources`。Wikidata 的转换程序会补上，见 [wikidata-adapter-handoff.md](wikidata-adapter-handoff.md#输出一catalogjsonl)。

**待推荐模块确认**：

1. 关系词表，以及哪些来源能提供类型。
2. 是否需要区分“未知”和“已确认没有”。需要的话要改格式版本和表结构。
3. 作品从来源撤回时如何通知。后端已有[撤下和彻底删除](model-serving.md#彻底删除)的办法，但要有人发起。
