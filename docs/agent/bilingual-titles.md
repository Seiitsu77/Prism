# 电影的中英文片名

更新于 2026-12-25，分支 `feature/agent-backend`。需要数据库迁移 `0008`。

每部电影最多有两个展示名：**中国大陆译名** `title_zh_cn` 和**英文名** `title_en`。它们单独存放，**不参与打分、文本和向量**，也不改动已有的 `title`、快照和反馈。后端不翻译，也不从别的字段猜测片名。从 Phase 4 起，用户选了语言时，它们还决定[哪些电影可以展示](display-language.md)，并可以按名字[搜索](phase4-api-proposal.md#片名搜索)。

导入和查询已合并到 `main`（`74e0f0d`），Phase 4 的部分没有合并。都没有部署。

## 导入

一份 UTF-8 的 JSON 文件，由推荐模块导出。下面是自编的例子：

```json
{
  "schema_version": 1,
  "source": "wikidata",
  "snapshot": "synthetic-bilingual-1",
  "items": [
    {"item_key": "movie:wikidata:Q900001", "title_zh_cn": "回声之城", "title_en": "City of Echoes"},
    {"item_key": "movie:wikidata:Q900004", "title_zh_cn": null, "title_en": null}
  ]
}
```

```powershell
app\.venv\Scripts\python -m app.db import-titles .\titles-v1.json --sha256 文件的SHA-256
```

| 检查 | 要求 |
|---|---|
| 格式 | 只能有上面这些字段。每部电影的两个片名都要写出来，没有就写 `null`，表示**已确认没有**。漏写会被拒绝 |
| 片名 | 1 至 300 个字符，首尾没有空白，中间没有控制字符。不合格就拒绝，不自动修正 |
| 作品键 | `movie:wikidata:Q…`，1 至 5,000 部，不能重复 |
| 作品范围 | 必须与该来源、该快照**当前审核通过的电影完全一致**，多一部或少一部都拒绝，并列出前几个键 |
| 许可 | 来源同时有 `store` 和 `display` |
| 文件 | 加上 `--sha256` 后，必须是检查过的那一份 |

任何一项不合格，**整份都不写入**。成功后输出新增、更新和未变的数量，以及 `both`、`cn_only`、`en_only`、`missing` 四项统计，可与导出方的数字核对。重复导入同一份文件不产生写入。导入改正过的文件会替换片名，旧的一行[作为历史保留](display-language.md#片名也有版本)，用来重算以前的列表。

**撤下过作品或只更新过部分作品之后**，旧文件的范围不再一致，要由推荐模块按现在的目录重新导出。已经导入的片名不受影响。

## 查询

这个接口还没有写入公共契约，见[待并入的文字](#待并入契约的文字)。

```
POST /api/v2/presentations/lookup
{"item_keys": ["movie:wikidata:Q900001", "movie:wikidata:Q1"]}

200
{"items": [{"item_key": "movie:wikidata:Q900001", "title_zh_cn": "回声之城", "title_en": "City of Echoes", "poster_url": null}]}
```

| 情况 | 结果 |
|---|---|
| 1 至 50 个键，可以重复 | 200，按首次出现的顺序，每部一条 |
| 未知、未审核、已撤下、没有导入片名，或来源现在没有许可 | 省略，不说明是哪一种 |
| 两个片名都是 `null` | 已确认没有，界面显示“片名待补” |
| 0 个或超过 50 个键（重复的也算）、键的格式不对、多余的字段 | 422 `INVALID_REQUEST`，只指出位置，不重复内容 |
| 数据库不可用或超过时限 | 503 `SERVICE_UNAVAILABLE`。界面沿用旧卡片 |
| 后端没有使用 PostgreSQL 目录 | 200，`items` 为空 |

- **每次都重新核对**审核状态和许可，撤下作品或收回许可后，下一次查询就不再返回。响应带 `Cache-Control: no-store`。
- **不涉及会话**：不读取也不设置 Cookie，不改变 `state_version`、快照和反馈。
- **不拖慢推荐**：每次请求只读一次片名。每个进程最多同时处理 5 个查询，每条语句最多 2 秒，超出就返回 503，数据库连接留给推荐接口。
- 日志不记录作品键和片名。

## 许可与删除

规则与其他内容相同，见[来源许可](source-permissions.md)。`python -m app.db permissions` 的 `titles` 是已存入的数量，没有许可时列在 `not_permitted` 里。

收回许可会立即停止显示，但**不会删除已存的片名**，要由人执行。删除不需要许可，旧版本的片名也一起删除：

```powershell
app\.venv\Scripts\python -m app.db remove-titles --source wikidata
```

[彻底删除](model-serving.md#彻底删除)作品时，片名随作品一起删除。备份里的副本要另外处理。

## 升级与回滚

迁移 `0007` 新增表 `localized_titles`，`0008` 给它加上版本。**现在的服务需要 `0008`，在更早的数据库上不能启动**，包括以前可以启动的 `0006`。`0008` 的内容、升级和回滚见 [display-language.md](display-language.md#升级与回滚)。

不想显示片名时，执行上面的 `remove-titles` 就够了，不需要回滚数据库。但用户选了语言时，没有片名的电影不会出现，所以全部删除后电影列表是空的。

要退到还没有片名的版本，先删除片名，再执行：

```powershell
app\.venv\Scripts\python -m alembic -c app/alembic.ini downgrade 0006
```

表里还有片名时会拒绝执行，因为其中可能有人工改正过的译名。推荐、会话和反馈不受影响。

## 海报与以后接入 TMDB

**目前 `poster_url` 总是 `null`。** 没有申请密钥，没有请求第三方，没有登记图片许可。即使登记了 `image` 许可也不会返回图片。导入文件里出现 `poster_url` 会被拒绝。

以后接入图片时：

1. **先核对条款，再写代码**：能否展示、怎样署名、能缓存多久。TMDB 的情况见[已有的调研](movie-catalog-integration.md#一许可)，它限制机器学习应用使用其内容，需要先得到书面答复。
2. **单独登记来源和用途**：图片要有该来源的 `image` 许可。需要显示声明或按期删除的许可现在会被拒绝，这两项做好才能放开。
3. **单独存放**：新表和新迁移，记录来源、取得时间和图片引用。不写进片名表和作品记录，可以按来源一次删除。
4. **密钥只在服务端**，由取数命令使用，见[密钥](movie-catalog-integration.md#密钥)。接口服务和前端都不读取它，也不在用户请求时访问第三方。
5. `poster_url` 才从 `null` 改为地址或 `null`。这是契约变更，要先评审。浏览器直接加载外部图片会暴露用户的 IP，也要先决定。

## 待并入契约的文字

`contracts/` 没有改动。建议契约负责人把下面的内容写入 `contracts/README.md`：

> | 方法与路径 | 请求 | 响应 |
> | --- | --- | --- |
> | POST /presentations/lookup | item_keys，1–50 个 movie:wikidata:Q… | items，每项为 item_key、title_zh_cn、title_en、poster_url |
>
> 只读，独立于会话，可以失败。按首次出现的顺序去重。不能展示的作品省略。片名为 null 表示已确认没有。poster_url 目前总是 null。格式错误返回 422，不可用返回 503，客户端沿用 items 里的 title。

## 验证结果

- **自编数据**：`tests/integration/postgres/test_pg_titles.py`、`tests/integration/test_title_files.py`、`tests/api/test_title_lookup.py`，迁移和新旧版本在 `test_pg_schema.py`。
- **真实的 5,000 部**：2026-12-23 在单独的临时数据库里做过一遍，用后已删除。四项统计为 814、186、3,726 和 274，与推荐模块交接的数字相同。分 100 次查询，结果与文件逐条一致。待复核的 141 部都不返回。导入约 2 秒，查询 50 部的中位数约 6 毫秒，只代表这台开发机。
- 同一次里，从合并前的版本升级、收回再恢复许可、删除片名、回滚，再用合并前的版本启动，原有会话、喜欢和列表都没有变化。

**没有验证**：与真实前端页面的联调，译名本身是否正确。

## 已知限制

- 每次导入的旧片名会一直保留，直到删除这个来源的片名。
- 只有电影和 Wikidata 一个来源。动漫没有双语片名。
- 每部电影只存一个大陆译名，不保存港澳台等地区的译名。
- 人工改正在推荐模块的导出步骤里完成，后端没有单独修改一部的命令。模型建议的译名要先经过[逐部审核](title-review.md)，才能写进改正文件。
