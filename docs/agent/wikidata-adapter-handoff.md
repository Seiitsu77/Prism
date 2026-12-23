# Wikidata 转换程序的输入与输出

更新于 2026-12-23，分支 `feature/agent-backend`。写给实现 `WikidataMovieAdapter` 的推荐模块（Codex）。

- **输入**：[取数命令](wikidata-acquisition.md)写出的 `entities.jsonl`，每行一部电影。
- **输出**：`catalog.jsonl`（作品记录）和 `presentations.jsonl`（展示资料），由后端导入。
- `Media`、`to_database_record()` 和 `normalize(row, *, snapshot)` 都**不需要改动**，已有测试锁定。
- 取数命令已完成，并经批准取过 [500 部](wikidata-acquisition.md#试运行结果)，数据只在本机。Wikidata 的许可还没有登记。文中的影片、人名和 Q 编号都是占位，与真实条目无关。
- **2026-12-22 更新**：片名保留全部语言，语言条目增加 `P424`，来源信息可能带有 `review`，[片名规则](#片名怎样选)改写。都是只增加内容，外层格式仍是版本 1。
- **同日再次更新**，为首批 5,000 部作准备，外层格式不变：[`referenced` 不再包含演员](#相关条目)，只保留演员的编号；[带 `review` 的电影另成一份文件](#待复核的文件)。

格式依据：[Wikibase JSON 说明](https://doc.wikimedia.org/Wikibase/master/php/docs_topics_json.html)、[`wbgetentities` 说明](https://www.wikidata.org/w/api.php?action=help&modules=wbgetentities)和[电影属性表](https://www.wikidata.org/wiki/Wikidata:WikiProject_Movies/Properties)，查阅于 2026-12-22。

## 分工

已由产品负责人决定（2026-12-22）：

| 推荐模块（Codex） | 后端（Claude） |
|---|---|
| `WikidataMovieAdapter`，放在 `ml/adapters.py` | 取数程序：选片、限流、重试、断点、`entities.jsonl` |
| 类型规范化和词表 | 导入时的格式校验 |
| 主题映射 | 写入数据库 |
| 推荐特征 | 展示资料的存储 |
| 评分覆盖分析 | 来源许可的登记与检查 |

后端不写第二个转换程序，也不维护类型词表。

```
Wikidata ─取数（后端）─▶ entities.jsonl ─转换（推荐模块）─┬─▶ catalog.jsonl       ─▶ import ─▶ approve
                                                           └─▶ presentations.jsonl ─▶ import-presentations
```

## 三个文件的共同要求

- UTF-8 的 JSON Lines，每行一个对象，没有空行。空行会被当作坏记录。
- 不含 `NaN`、`Infinity` 和 NUL 字符（`\u0000`）。
- 未知写 `null`，列表写 `[]`。**不填默认值，不猜，也不从别的字段推。**
- 同样的输入得到逐字节相同的输出。记录按输入的顺序，列表排序去重（`Media` 已经这样做）。
- 真实数据的文件不进仓库。测试只用自编记录。

## 输入：entities.jsonl

每行是一个外层对象，直接作为 `row` 传给 `normalize`：

```json
{
  "schema_version": 1,
  "item_id": "Q900001",
  "entity": {
    "id": "Q900001",
    "type": "item",
    "lastrevid": 1234567890,
    "modified": "2027-01-10T08:00:00Z",
    "labels": {
      "zh-hans": {"language": "zh-hans", "value": "灯塔里的钟"},
      "en": {"language": "en", "value": "The Lighthouse Clock"}
    },
    "aliases": {"zh-hans": [{"language": "zh-hans", "value": "灯塔钟声"}]},
    "claims": {
      "P1476": [{"type": "statement", "rank": "normal", "mainsnak": {"snaktype": "value", "property": "P1476", "datatype": "monolingualtext", "datavalue": {"type": "monolingualtext", "value": {"text": "The Lighthouse Clock", "language": "en"}}}}],
      "P577": [
        {"type": "statement", "rank": "normal", "mainsnak": {"snaktype": "value", "property": "P577", "datatype": "time", "datavalue": {"type": "time", "value": {"time": "+2020-03-00T00:00:00Z", "timezone": 0, "before": 0, "after": 0, "precision": 10, "calendarmodel": "http://www.wikidata.org/entity/Q1985727"}}}},
        {"type": "statement", "rank": "normal", "mainsnak": {"snaktype": "value", "property": "P577", "datatype": "time", "datavalue": {"type": "time", "value": {"time": "+2019-00-00T00:00:00Z", "timezone": 0, "before": 0, "after": 0, "precision": 9, "calendarmodel": "http://www.wikidata.org/entity/Q1985727"}}}}
      ],
      "P2047": [{"type": "statement", "rank": "normal", "mainsnak": {"snaktype": "value", "property": "P2047", "datatype": "quantity", "datavalue": {"type": "quantity", "value": {"amount": "+6210", "unit": "http://www.wikidata.org/entity/Q11574"}}}}],
      "P136": [
        {"type": "statement", "rank": "normal", "mainsnak": {"snaktype": "value", "property": "P136", "datatype": "wikibase-item", "datavalue": {"type": "wikibase-entityid", "value": {"entity-type": "item", "id": "Q900200", "numeric-id": 900200}}}},
        {"type": "statement", "rank": "normal", "mainsnak": {"snaktype": "somevalue", "property": "P136", "datatype": "wikibase-item"}}
      ],
      "P57": [{"type": "statement", "rank": "normal", "mainsnak": {"snaktype": "value", "property": "P57", "datatype": "wikibase-item", "datavalue": {"type": "wikibase-entityid", "value": {"entity-type": "item", "id": "Q900300", "numeric-id": 900300}}}}],
      "P179": [{"type": "statement", "rank": "normal", "mainsnak": {"snaktype": "value", "property": "P179", "datatype": "wikibase-item", "datavalue": {"type": "wikibase-entityid", "value": {"entity-type": "item", "id": "Q900400", "numeric-id": 900400}}}}],
      "P364": [{"type": "statement", "rank": "normal", "mainsnak": {"snaktype": "value", "property": "P364", "datatype": "wikibase-item", "datavalue": {"type": "wikibase-entityid", "value": {"entity-type": "item", "id": "Q900500", "numeric-id": 900500}}}}]
    },
    "sitelinks": {"zhwiki": {"site": "zhwiki", "title": "灯塔里的钟", "badges": []}}
  },
  "referenced": {
    "Q900200": {"labels": {"zh": {"language": "zh", "value": "悬疑片"}}},
    "Q900300": {"labels": {"zh-hans": {"language": "zh-hans", "value": "林远"}, "mul": {"language": "mul", "value": "Lin Yuan"}}},
    "Q900400": {"labels": {"en": {"language": "en", "value": "Lighthouse series"}}},
    "Q900500": {"labels": {"zh": {"language": "zh", "value": "英语"}}, "claims": {"P305": [{"type": "statement", "rank": "normal", "mainsnak": {"snaktype": "value", "property": "P305", "datatype": "external-id", "datavalue": {"type": "string", "value": "en"}}}]}}
  },
  "provenance": {
    "snapshot": "wikidata-2027-01-15",
    "retrieved_at": "2027-01-15T03:00:00Z",
    "url": "https://www.wikidata.org/wiki/Q900001",
    "license": "CC0-1.0",
    "revision": "1234567890"
  }
}
```

| 字段 | 内容 |
|---|---|
| `schema_version` | 外层格式的版本，整数 1 |
| `item_id` | **用来组成作品键的编号** |
| `entity` | `wbgetentities` 返回的条目，只有上例中的八个键，每个都在。`claims` 和 `sitelinks` 不裁剪，限定词、等级、引用和顺序都保留；**标签和别名保留全部语言**；不含 `descriptions` |
| `referenced` | 按编号索引的相关条目，见[下表](#相关条目)。有 `labels`，默认只保留中文各变体、`mul` 和 `en`。语言条目另有 `claims`，只含 `P305`、`P218`、`P424`，没有的不出现。取不到的编号不出现 |
| `provenance` | 来源信息，**原样抄进两份输出**，包括下面的 `review` |
| `provenance.review` | **不一定有。** 需要人工复核的原因，文本列表，例如 `["P921 Q900601 suicide"]`。后端靠它阻止这部作品随批量审核上线，所以不能丢掉 |

取数程序保证：

- `item_id` 和 `entity.id` 都不重复，所有记录的 `snapshot` 相同。文件要么完整，要么不存在，可以用 `python -m app.wikidata verify` 检查。
- 新选的每一行都已确认是上映过的电影，转换程序不需要判断子类关系。用 `--previous` 保留的旧作品不再核对，条目可能已经改变。
- **条目被合并后，`item_id` 仍是我们以前用的编号**，`entity.id` 才是新编号。两者可能不同，所以作品键只能用 `item_id`。
- 已删除的条目不会出现，列在取数清单的 `missing` 里。
- 明确的色情片不会出现，除非是 `--previous` 保留的旧作品，那时一定带有 `review`。
- **不保证有中文或英文片名。** 可能只有其他语言的标签，只有 `P1476`，或两者都没有。

### 相关条目

条目里的值大多只是编号。为了能读懂它们，`referenced` 附上这些属性所指条目的名称，各种等级都包括：

| 属性 | 含义 |
|---|---|
| `P136` `P921` | 类型、主题 |
| `P57` `P272` | 导演、制作公司 |
| `P179` `P364` `P166` | 系列、原始语言、奖项 |
| `P444` 和 `P7887` 的限定词 `P447`、`P459` | 评分由谁给出、用什么方法 |

`P921`、`P166` 和评分的限定词是 2026-12-22 新增的，只增加内容，按原来的约定写的程序不受影响。限定词 `P585`（时间）和 `P345`（IMDb 编号）本身就有值，直接在 `claims` 里。

**演员（`P161`）只有编号，没有姓名**，由产品负责人决定（2026-12-22）：

- 全部演员的声明仍原样保留在 `entity.claims.P161` 里，包括编号、等级和限定词。判断有没有演员、有几位，或按编号比较，都不受影响。
- `referenced` 不为演员收录条目。演员同时是导演等上表所列的人物时，仍会因那个身份出现，**请不要据此推断其他演员缺失**。
- 五部试取和 500 部试运行的文件是在此之前写的，里面还有演员姓名。请不要依赖它们。
- `feature/recommendation` 的 `ef05128` 只用演员的编号，不需要修改。去掉演员姓名后，试运行 500 部的输出完全相同。以后要显示姓名时可以按编号补取。

### 待复核的文件

按[计划](catalog-5000-plan.md)取数时会写出两份文件，格式完全相同：

| 文件 | 内容 |
|---|---|
| `catalog-5000.jsonl` | 没有任何一行带 `review` |
| `catalog-5000.review.jsonl` | 每一行都带 `review`，等待人工复核。可能是空文件 |

两份没有相同的电影，请**分别转换，不要合并**。第二份在复核之前不能进入推荐。没有使用计划时仍只有一份文件，标记写在行内。

### 读取时容易出错的地方

| 情况 | 处理 |
|---|---|
| `rank` | 忽略 `deprecated`。有 `preferred` 时只用 `preferred`，否则用全部 `normal` |
| `snaktype` 为 `somevalue` 或 `novalue` | 没有 `datavalue`，按未知处理 |
| 时间 `+2019-00-00T00:00:00Z` | 月和日可以是 `00`，`date.fromisoformat` 会报错，所以现有的 `_year` 不能直接用。只取年份，`precision` 小于 9 时按未知处理 |
| 数量 `"+6210"` | 是带符号的小数文本，不是数字，要按 `unit` 换算 |
| 评分 `P444` | 是文本，如 `"87%"` 或 `"7.4/10"`，不同来源不能直接比较。**小数点可能是逗号**，如 `"2,5/5"`。也有字母和文字评语。来源、方法和时间在限定词里，试运行的 363 条中有 307 条带日期 |
| 评分声明的引用 | 引用里的 `P813` 是查阅日期，不是评分日期 |
| 语言代码 | 标签用 `zh-hans`、`mul` 这类小写代码，不是 BCP 47 的大小写 |
| [`mul`](https://www.wikidata.org/wiki/Help:Default_values_for_labels_and_aliases) | “多语言默认值”。人名常常只有它，没有 `zh` 或 `en` |

### 片名怎样选

**原则：不因为没有中文或英文片名就丢掉作品，不翻译，也不拼接。** 规则由推荐模块实现，后端只保证所需的内容都在输入里。

推荐模块已在 `feature/recommendation` 实现下面的顺序（`4f4c5c2`，`wikidata-movie-2`），又在 `d2cf097`（`wikidata-movie-3`）补上了[后来提出的三处](#已补上的三处)，都尚未合并。**以他们的实现为准**，取第一个有的作为 `title`：

1. 中文标签：`zh-hans`、`zh-cn`、`zh-sg`、`zh-my`、`zh`、`zh-hant`、`zh-tw`、`zh-hk`、`zh-mo`，再是其他 `zh-*`。
2. 英文标签：`en`，再是其他 `en-*`。
3. `original_title`，即唯一的 `P1476`。
4. 原始语言（`P364`）的标签，先用完整代码，再用不带地区的代码。
5. `mul` 标签。
6. 其余语言的标签，按语言代码排序。

`original_title` 只取自 `P1476`。有多个不同的值时写 `null`，但**不影响 `title`**，也不能因此丢掉作品。

| 输入（都是虚构的） | `title` | `original_title` |
|---|---|---|
| 标签 `zh-hant` 燈塔、`en` Lighthouse，`P1476` Le Phare | 燈塔 | Le Phare |
| 标签 `en` Lighthouse，没有 `P1476` | Lighthouse | `null` |
| 没有标签，`P1476` 是泰卢固语 దీపం | దీపం | దీపం |
| 只有卡纳达语标签 ದೀಪ，原始语言是卡纳达语 | ದೀಪ | `null` |
| 标签 `kn` ದೀಪ、`fr` Phare，两种语言的 `P1476`，原始语言是卡纳达语 | ದೀಪ | `null` |
| 只有 `mul` 标签 Phare | Phare | `null` |

2026-12-22 用取数命令写出的 12 部自编电影试过这个转换程序：格式兼容，上表各行结果一致，`review` 也带到了输出里，导入程序全部接受。

#### 已补上的三处

推荐模块在 `d2cf097` 按建议实现：

| 情况 | 以前的结果 | 现在的规则 |
|---|---|---|
| **没有任何标签，`P1476` 有多个不同的值** | 跳过，作品丢失 | 取语言与 `P364` 相符的那个，没有就取语言代码最靠前的。`original_title` 仍为 `null` |
| 没有中文标签，但 `P1476` 是中文 | 显示英文标签 | 中文原名排在英文标签之前 |
| 原始语言没有 `P305` 和 `P218`，或标签用的代码与它们不同 | 找不到原始语言的标签，用后面的规则 | 找标签时也查 `P424`，它就是标签使用的代码。`original_language` 的规则不变 |

片名和 `P1476` 都没有的作品无法显示，继续跳过。取数清单的 `titles.none` 写明有多少部。

## 输出一：catalog.jsonl

一行就是 `Media.to_database_record()` 的结果，再并入输入的 `provenance`：

```python
row = media.to_database_record()
row["provenance"] = {**source["provenance"], "adapter": ADAPTER_VERSION, **row["provenance"]}
```

顺序不能反：`Media` 写出的键要覆盖输入里的同名键。`Media` 没有存放获取时间的地方，这一步必须由写文件的代码完成。

上例的输出：

```json
{
  "schema_version": 1,
  "item_key": "movie:wikidata:Q900001",
  "domain": "movie",
  "source": "wikidata",
  "external_id": "Q900001",
  "title": "灯塔里的钟",
  "original_title": "The Lighthouse Clock",
  "alternative_titles": ["灯塔钟声"],
  "description": null,
  "genres": ["悬疑"],
  "themes": [],
  "tags": [],
  "creators": ["林远"],
  "studios": [],
  "platforms": [],
  "release_year": 2019,
  "family_id": "Q900400",
  "quality_prior": null,
  "popularity": null,
  "rating_count": null,
  "episodes": null,
  "minutes": 104,
  "metadata_json": {},
  "provenance": {
    "snapshot": "wikidata-2027-01-15",
    "retrieved_at": "2027-01-15T03:00:00Z",
    "url": "https://www.wikidata.org/wiki/Q900001",
    "license": "CC0-1.0",
    "revision": "1234567890",
    "adapter": "wikidata-movie-1",
    "dataset": "wikidata",
    "source_revision": "wikidata-2027-01-15",
    "semantic_fields": []
  }
}
```

| 字段 | 来自 | 要求 |
|---|---|---|
| `item_key` | `item_id` | `movie:wikidata:` 加编号，`Q` 大写。现有的 `_id` 只接受数字，不能直接用 |
| `title` | 标签和 `P1476` | **必填**，见[片名怎样选](#片名怎样选) |
| `original_title` | `P1476` | 多个不同的值时写 `null`，作品照常收录 |
| `alternative_titles` | 中文别名 | 可选，每项最多 200 个字符 |
| `description` | — | 始终 `null`，Wikidata 没有剧情简介 |
| `genres` | `P136` 的编号，经词表映射 | 只写词表里的词，每项最多 50 个字符，最多 20 项。没有映射的不写，计入报告 |
| `themes` | 主题映射 | 同上。没有获准的依据时写 `[]` |
| `tags` `platforms` | — | `[]`。不要把没有映射的类型名放进 `tags`，否则会被当作可筛选的词 |
| `creators` `studios` | `P57`、`P272` 在 `referenced` 里的名字 | 按[片名](#片名怎样选)里的中文顺序，再 `mul`、`en`。没有名字的跳过，不写编号。`studios` 每项最多 200 个字符 |
| `minutes` | `P2047` | 正整数。秒 `Q11574`、分 `Q7727`、时 `Q25235` 换算后向上取整，其他单位按未知处理。0 按未知处理 |
| `release_year` | `P577` | 取最早的年份 |
| `family_id` | `P179` | 系列的编号。多个不同的值时写 `null` |
| `quality_prior` `rating_count` | — | **目前写 `null`**。Wikidata 有可选的评分声明（`P444`、`P7887`），[估计只有一成多的电影有评分](wikidata-acquisition.md#各项内容的覆盖率)，而且集中在知名电影。**产品负责人已决定只用于诊断** |
| `popularity` | — | `null`，直到推荐模块决定用什么信号。它目前不影响排序 |
| `episodes` | — | `null`，电影不允许有值 |
| `metadata_json` | — | `{}`，或一个 JSON 对象。不放原始响应 |
| `provenance.adapter` | 转换程序的版本，加上词表的版本和 SHA-256 | 规则或词表变化时要换，以便追查。例如 `wikidata-movie-3+v4+…`，摘要是 `json.dumps(词表, sort_keys=True)` 的 SHA-256。接收检查靠它确认用的是哪一份词表 |

- **片长有多个不同的值**（不同版本、不同剪辑）时，取舍由转换程序决定，但要固定并写进 `docs/ml`。建议取最大值：设了片长上限的用户不会拿到超时的版本。
- **不写 `relations`。** `to_database_record()` 会把 `Media.relations` 放进 `provenance.untyped_relations`，第一批留空即可。
- `semantic_fields` 留空。哪些字段能生成向量由审核人决定，记录自己写的不算数。

### `Media` 允许但导入会拒绝的值

`Media` 的检查比导入宽。以下值能构造出 `Media`，但那一行会被拒绝：

| 值 | 导入的上限 |
|---|---|
| `alternative_titles`、`genres`、`themes`、`tags`、`studios`、`platforms` 的任一项，或 `family_id` | 200 个字符 |
| `minutes`、`episodes` | 2³¹ − 1 |
| `rating_count` | 2⁶³ − 1 |
| 任何文本里的 NUL 字符 | 不允许 |
| `snapshot` 等来源信息以 `mal`、`movielens` 等研究来源的名字开头 | 不允许 |

反过来没有问题：导入接受 `to_database_record()` 的全部键。导入格式另有 `relations` 和 `research_only`，都可以省略。

## 输出二：presentations.jsonl

给用户看的原名、语言和年份，字段定义见 [source-permissions.md](source-permissions.md#展示资料)。上例的输出：

```json
{
  "schema_version": 1,
  "item_key": "movie:wikidata:Q900001",
  "source": "wikidata",
  "original_title": "The Lighthouse Clock",
  "original_language": "en",
  "release_year": 2019,
  "provenance": {
    "snapshot": "wikidata-2027-01-15",
    "retrieved_at": "2027-01-15T03:00:00Z",
    "url": "https://www.wikidata.org/wiki/Q900001",
    "license": "CC0-1.0",
    "revision": "1234567890",
    "adapter": "wikidata-movie-1"
  }
}
```

| 字段 | 要求 |
|---|---|
| `item_key` | 与 `catalog.jsonl` 里的相同。没有写进 `catalog.jsonl` 的作品不写 |
| `source` | 始终是 `wikidata` |
| `original_title` | 取 `media.original_title`，不取原始文本：`Media` 会合并空白并规范成 NFC。超过 300 个字符时写 `null` |
| `original_language` | `P364` 指向的语言在 `referenced` 里的 `P305`，没有则用 `P218`。只接受“语言-文字-地区”这几段，如 `en`、`zh-Hant`、`es-419`，不符合时写 `null`。多个不同的值，或默片使用的“不适用”，都写 `null` |
| `release_year` | 取 `media.release_year`，但只接受 1870 至明年，超出时写 `null` |
| `provenance` | 输入的 `provenance` 加上 `adapter`。`snapshot` 和带时区的 `retrieved_at` **必填** |

- 三项全是 `null` 时**不写这一行**，否则会被拒绝。
- 不能有其他字段。写了 `description`、`poster_url` 或 `genres`，整行会被拒绝。
- 一个字段超出范围会让**整行**被拒绝，所以要先改成 `null` 再写。

**为什么两份文件都有原名和年份**：作品记录供计算使用，推荐特征和语义文本都从那里读；展示资料只给人看。`catalog.jsonl` 只能写 Wikidata 自己的资料。以后若有其他来源补充原名等，只写进它自己的展示资料，这样才能单独删除。

## 与现有代码的衔接

### `normalize` 的返回值

沿用 `Adapter` 协议，`row` 是上面的外层对象：

| 结果 | 何时 | `ml.ingest` 的计数 |
|---|---|---|
| `Media` | 正常 | `accepted` |
| `None` | 记录没有错，但不收录，例如没有任何可用的片名 | `skipped` |
| `ValueError` | 结构不对，例如缺少 `item_id` 或 `entity`，或 `provenance.snapshot` 与参数 `snapshot` 不同 | `malformed`，退出码 1 |

个别字段有问题时，该字段按未知处理，不要丢掉整部作品。

### 正式转换的命令

首批 5,000 部**只用 `ml.catalog_5000 convert`**（`10490bb`，尚未合并），不再用 `ml.ingest wikidata --vocabulary ml/wikidata_vocabulary.json`。前者只接受固定的取数文件和签核过的新版本词表，写完后逐条检查，全部合格才留下结果。准确的命令和顺序见[导入方案](wikidata-import-plan.md#2-转换)。

`ml.ingest` 仍用于自编数据和试验。它不要求词表经过签核，**所以它的结果不能导入正式的目录**，[接收检查](#交付前的检查)会拒绝没有按签核词表生成的文件。

### 类型词表

主题筛选要求文字完全相同，在 `genres`、`themes` 和 `tags` 里查找，不认同义词。所以词表要与用户能说出的词一致。对话助手目前认识这 18 个：

> 心理博弈、悬疑、推理、科幻、奇幻、冒险、热血、治愈、恋爱、喜剧、日常、校园、运动、音乐、历史、战争、犯罪、恐怖

电影另外认识 4 个：

> 剧情、纪录、动作、惊悚

- 首批的 13 个目标类型是：剧情、喜剧、纪录、恐怖、动作、冒险、奇幻、犯罪、恋爱、科幻、历史、战争、惊悚。对话助手和前端 `60b0046` 都已支持，写法与 `docs/ml/genre_review.md` 的提案相同。
- **意思相同时请用上面的写法**，例如“恋爱”而不是“爱情”，“悬疑”而不是“悬疑片”。否则用户说“恋爱”会一部都找不到。用户说“爱情”“搞笑”等同义词时，由[对话助手换成上面的词](movie-genres.md)，数据里不需要同义词。
- **词表的三个版本**：第 2 版 `ml/wikidata_vocabulary.json` 只供试点复现，第 3 版 `ml/catalog_5000_vocabulary.json` 是 13 个类型的提案，都不能用于正式转换。逐项签核后另存为第 4 版，即 `ml/catalog_5000_approved_v4.json`（`10490bb`，记录为产品负责人批准）。
- “惊悚”已由推荐模块在 `d597eb1` 支持，对应 `Q2484376`，与恐怖、悬疑互不推出。
- **恐怖的细分类型不包括在首批里**，例如喜剧恐怖、砍杀片、吸血鬼片。有 80 部只有这些编号，用户排除恐怖时仍可能看到它们，以后单独评审。
- 以后还要增加新词时，请在交付时给出完整词表，后端据此扩充对话助手。

### 试运行中的常见类型

500 部中出现的次数，供核对词表时参考。两组的抽样都放大了知名电影，**不是真实比例**。名称是 Wikidata 的英文标签，中文写法由推荐模块决定：

| 编号 | 名称 | 次数 | 编号 | 名称 | 次数 |
|---|---|---|---|---|---|
| `Q130232` | drama film | 156 | `Q471839` | science fiction film | 20 |
| `Q157443` | comedy film | 62 | `Q1054574` | romance film | 20 |
| `Q93204` | documentary film | 58 | `Q1200678` | mystery film | 15 |
| `Q200092` | horror film | 37 | `Q842256` | musical film | 13 |
| `Q188473` | action film | 36 | `Q645928` | biographical film | 13 |
| `Q2484376` | thriller film | 33 | `Q859369` | comedy drama | 12 |
| `Q319221` | adventure film | 28 | `Q369747` | war film | 10 |
| `Q959790` | crime film | 26 | `Q17013749` | historical film | 10 |
| `Q157394` | fantasy film | 26 | `Q1146335` | teen film | 10 |

## 交付前的检查

**首批 5,000 部的正式结果**用 `python -m app.catalog verify-converted` 检查，不需要数据库。它从推荐模块的输出目录直接读取，核对摘要、词表版本、数量和完整性，见[导入方案的第 3 步](wikidata-import-plan.md#3-接收)。交接时请提供：

- 输出目录的路径，里面有 `catalog.jsonl` 和 `presentations.jsonl`。不要改名，也不要复制进仓库。
- 两份文件的 SHA-256，**在转换完成时算出**。
- 签核过的词表文件，与转换时用的完全相同。

**首批的结果已交接并通过检查**（2026-12-23），见[核对结果](wikidata-import-plan.md#真实的转换结果)。

**其他情况**，例如自编数据，用下面两条命令分别检查两份输出，列出每条被拒绝的记录和原因：

```powershell
app\.venv\Scripts\python -c "import sys; from app.catalog.records import parse_records as p; ok, bad = p(open(sys.argv[1], 'rb')); print(len(ok), 'accepted'); [print(r) for r in bad]" .\catalog.jsonl
```

```powershell
app\.venv\Scripts\python -c "import sys; from app.catalog.records import parse; from app.catalog.presentations import PresentationRecord as P; ok, bad = parse(open(sys.argv[1], 'rb'), P, lambda r: (r.item_key, r.source)); print(len(ok), 'accepted'); [print(r) for r in bad]" .\presentations.jsonl
```

交付时请附上：

- 两份输出的行数，以及 `accepted`、`skipped`、`malformed` 的数量。
- 没有映射的类型：编号和出现次数，不需要片名。
- 完整的类型和主题词表。

之后由后端导入，**先作品，后展示资料**：

```powershell
app\.venv\Scripts\python -m app.db import .\catalog.jsonl --strict
```

```powershell
app\.venv\Scripts\python -m app.db import-presentations .\presentations.jsonl --strict
```

## 还有哪些阻碍

| 阻碍 | 影响 | 由谁解决 |
|---|---|---|
| `WikidataMovieAdapter`、`ml.catalog_5000` 和签核过的词表已在 `feature/recommendation` 完成（`10490bb`），**还没有合并** | 主分支上不能重新转换，也没有接收检查要用的词表 | 推荐模块提交，负责人合并 |
| 带 `review` 标记的作品（首批 5,000 部之外有 141 部）由谁复核还没有定 | 这些作品不能上线 | 产品负责人 |
| Wikidata 的许可还没有写入数据库 | `store` 和 `display` 已由产品负责人批准（2026-12-23），[导入时登记](wikidata-import-plan.md#6-登记许可)。在那之前导入会被拒绝，这是有意的。`embed` 没有批准，不能生成向量 | 执行导入的人 |
| 没有质量先验。评分只用于诊断，知名度也不能代替质量 | 新用户的列表会按作品编号排列。可以导入，**但不应上线** | 推荐模块 |
| 作品键 `movie:wikidata:Q…` 没有正式确认 | 发布后不能再改，因为反馈和快照会一直引用它 | 产品负责人、契约负责人 |
| `include=metadata` 还没有评审 | 展示资料能存，但用户看不到 | 契约负责人、前端 |
| 前端的 13 个电影类型在 `feature/frontend`（`60b0046`），还没有合并 | 用户在界面上选不到真实电影的类型 | 前端提交，负责人合并 |

第一项合并后，就能用自编的 `entities.jsonl` 在测试数据库里走通全流程，不需要联网。
