# 首批 5,000 部电影：导入方案

更新于 2026-12-23，分支 `feature/agent-backend`。

**状态：已用真实的 5,000 部在临时数据库里[演练过一次](#真实的-5000-部)，用后已删除。正式导入尚未执行**，也没有改动任何现有数据库。[下面的命令](#二导入)已用自编数据在独立的临时 PostgreSQL 上演练过。测试 `tests/integration/postgres/test_pg_import_plan.py` 会从本文读出后端的命令、迁移和 SQL 再执行一遍，所以命令和程序不会不一致。

- 范围只有 [`catalog-5000.jsonl`](catalog-5000-plan.md#给推荐模块的数据) 的 5,000 部，包括负责人确认保留的 3 部。
- **`catalog-5000.review.jsonl` 的 141 部不转换、不导入。** 误放进来时，第 3 步会发现。即使导入了，按来源审核也会拒绝它们。
- 许可只登记 `store` 和 `display`。不生成向量，不导出，不训练，没有图片。

## 一、开始之前

缺任何一项都不要开始：

| 条件 | 现状 | 由谁解决 |
|---|---|---|
| 转换程序和签核过的词表合并进 `main` | **已完成**（[#17](https://github.com/Seiitsu77/Prism/pull/17)） | — |
| 本分支合并进 `main` | **已完成**（`4270ee5`），包括迁移 `0006`、接收检查和 `--sha256` | — |
| 13 个电影类型逐项签核，另存为**第 4 版**词表 | **已完成**。`10490bb` 记录产品负责人批准了全部 13 项，见推荐模块的 [genre_signoff.md](../ml/genre_signoff.md) | — |
| 正式转换，并通过[接收检查](#3-接收) | **已完成**，结果只在本机 | — |
| 产品负责人批准 Wikidata 的 `store` 和 `display` | **已批准**（2026-12-23），导入时在[第 6 步](#6-登记许可)登记 | — |
| ~~决定新用户的列表按什么排列~~ **已决定用冷启动**，见 [structured-ranking.md](structured-ranking.md)，上线时要设置 `PRISM_PERSONALIZATION` | 没有评分时全部并列，按作品编号排列。[演练](#真实的-5000-部)证实所有新用户看到同一份列表 | 推荐模块提出，产品负责人确认 |
| 决定上线时怎样处理示例作品 | 见[第 9 步](#9-撤下示例作品)。**撤下后动漫频道是空的** | 产品负责人 |
| 数据文件有备份 | **只有取数那台电脑上的一份**，重新取不会得到相同的文件 | 产品负责人 |

**最后三项还没有解决。** 在那之前可以演练，但不要导入正式使用的数据库。词表再改的话，5,000 部都要重新转换、导入和审核。

### 最小许可登记

产品负责人在 2026-12-23 批准了 `store` 和 `display`，**只有这两种**。其余四种没有批准，也不登记。**没有登记就是不允许**，不需要再写一条拒绝。

| 用途 | 登记 | 依据 |
|---|---|---|
| `store` | 允许 | Wikidata 的结构化数据以 CC0 1.0 发布，见其[许可说明](https://www.wikidata.org/wiki/Wikidata:Licensing) |
| `display` | 允许 | 同上。CC0 不要求署名，所以不填 `--notice`。界面仍建议注明来源 |
| `embed` | 不登记 | 本阶段不生成向量 |
| `redistribute` | 不登记 | 不导出，也不对外提供数据包 |
| `train` `image` | 不登记 | 不训练，不使用图片 |

**CC0 只覆盖结构化数据。** 转换程序只读结构化声明、标签和别名，不读维基百科正文，也不读图片。评分虽然在 Wikidata 里，但往往出自第三方网站，它只保留在 `metadata_json` 里供诊断，不展示，也不参与排序。

以上是工程上的整理，不是法律意见。2026-12-23 打开条款页面核对过，上面写明结构化数据以 CC0 发布。当时的版本是 [2548950862](https://www.wikidata.org/w/index.php?title=Wikidata:Licensing&oldid=2548950862)，最后编辑于 2026-09-24。

## 二、导入

在仓库根目录的 PowerShell 里执行。先按 [database.md](database.md#本地启动windows-powershell) 第 4 步读入 `PRISM_DATABASE_URL`。

**先在一个单独的数据库里完整做一遍，再做正式的。** 新建一个，并让当前窗口指向它，把 `CHANGE_ME` 换成 `app\infra\.env` 里的密码：

```powershell
docker compose -f app/infra/compose.yaml exec db createdb -U prism prism_rehearsal
```

```powershell
$env:PRISM_DATABASE_URL = "postgresql://prism:CHANGE_ME@127.0.0.1:15432/prism_rehearsal"
```

每条 `app.db` 命令成功时退出码为 0，用 `$LASTEXITCODE` 查看。**不是 0 就停下**，先看输出，不要接着做下一步。

### 1. 核对文件

```powershell
app\.venv\Scripts\python -m app.wikidata verify .\data\catalog-5000.jsonl .\data\catalog-5000.review.jsonl
```

校验值要与[记录的](catalog-5000-plan.md#给推荐模块的数据)一致。

### 2. 转换

**首批已由推荐模块在 2026-12-23 转换完成，直接从[第 3 步](#3-接收)开始。** 要重新转换时才执行这一步，并换一个新的目录，不要覆盖已交接的文件。

由推荐模块的 `ml.catalog_5000 convert` 完成，不联网，不连数据库，说明见他们的 `docs/ml/phase24d_results.md`。**只能用签核完成的第 4 版或更新的词表。** 两份草案都会被拒绝：第 2 版 `ml/wikidata_vocabulary.json` 和第 3 版 `ml/catalog_5000_vocabulary.json`。

```powershell
$signed = ".\ml\catalog_5000_approved_v4.json"; $converted = ".\ml\raw\catalog-5000-v4"
```

上级目录必须存在，目标目录必须还不存在：

```powershell
New-Item -ItemType Directory -Force .\ml\raw | Out-Null
```

```powershell
app\.venv\Scripts\python -m ml.catalog_5000 convert .\data\catalog-5000.jsonl --signed $signed --output-dir $converted
```

预期退出码 0，`catalog` 和 `presentations` 都是 5000，`rejected` 和 `orphans` 都是 0。失败时不会留下目标目录。然后由转换的一方算出两份文件的校验值，与文件一起交接：

```powershell
Get-FileHash -Algorithm SHA256 "$converted\catalog.jsonl", "$converted\presentations.jsonl"
```

`raw` 目录不进入 Git，所以转换结果只在本机。**导入完成后也要保留**，[换回上一份](#e-换回上一份转换结果)时要用。

### 3. 接收

转换结果留在推荐模块的目录里，后端直接从那里读，不复制。重新转换过的话，`$converted` 改成新的目录：

```powershell
$signed = ".\ml\catalog_5000_approved_v4.json"; $converted = "..\prism-codex\ml\raw\catalog-5000-v4"
```

填入**交接时收到的**两个校验值，不要自己重新算，否则发现不了文件被换过。下面是推荐模块在 `10490bb` 的 `docs/ml/phase24d_results.md` 里给出的，重新转换过就换成新的：

```powershell
$catalogSha = "4c8361373f026852f0a35a120edef1e36efd2a5bc128740f3fae3c573b8a06a2"
```

```powershell
$shownSha = "3607324de09cfeb8798c8a802c75b565a770da4a3fe05fa802366fc441ebc9c4"
```

```powershell
app\.venv\Scripts\python -m app.catalog verify-converted $converted --acquired .\data\catalog-5000.jsonl --vocabulary $signed --catalog-sha256 $catalogSha --presentations-sha256 $shownSha
```

这条命令只读文件，不连数据库，也不重做转换。**`usable` 必须为 `true`**，否则退出码不是 0，`problems` 列出每种问题的条数和第一条的位置。它检查：

| 方面 | 要求 |
|---|---|
| 摘要 | 两份文件与交接的校验值相同，取数文件与它的清单相同 |
| 版本 | 词表是第 4 版或更新，正好是助手认识的 13 个类型，每项都有审核人，没有主题。每条记录的 `provenance.adapter` 都带有**这份词表**的版本和摘要，两份文件由同一版转换程序生成 |
| 数量 | 两份文件的作品都与取数文件一一对应，不多，不少，不重复 |
| 完整 | 每条都能通过导入的校验。除了转换程序加上的几项，来源信息与取数文件里的同一部电影完全相同 |
| 范围 | 没有 `review` 标记，没有词表以外的类型，没有主题、标签和评分 |

**待复核的 141 部混进来会被发现**：它们不在取数文件里。这一步不需要打开那份文件。

输出的 `genres`、`without_genre` 和 `without_length` 要与[已核对的结果](#真实的转换结果)一致。

### 4. 备份

单独的演练库可以跳过。备份写在容器里再复制出来，因为 PowerShell 5.1 的 `>` 会改坏二进制文件。

```powershell
docker compose -f app/infra/compose.yaml exec db pg_dump -U prism -d prism -Fc -f /tmp/before-wikidata.dump
```

```powershell
docker compose -f app/infra/compose.yaml cp db:/tmp/before-wikidata.dump .\data\before-wikidata.dump
```

用 `pg_restore --list` 确认能读，再继续：

```powershell
docker compose -f app/infra/compose.yaml exec db pg_restore --list /tmp/before-wikidata.dump
```

### 5. 升级表结构

```powershell
app\.venv\Scripts\python -m alembic -c app/alembic.ini upgrade head
```

```powershell
app\.venv\Scripts\python -m app.db check
```

预期 `Database is ready.`。新迁移 `0006` 只加一列，`0007` 只加一张[片名表](bilingual-titles.md)，`0008` 给片名加上版本并支持[展示语言](display-language.md)和搜索，都保留已有内容。旧版本的服务与新表结构不兼容，要和新版本一起更换。

### 6. 登记许可

**登记只对当前这个数据库有效**，演练用的和正式的要各执行一次。`--terms-dated` 是条款页面的最后编辑日期。执行前再看一眼页面底部，如果又编辑过，先确认仍是 CC0，再换成新的日期：

```powershell
app\.venv\Scripts\python -m app.db allow --source wikidata --use store display --basis "产品负责人 2026-12-23 批准。Wikidata 结构化数据以 CC0 1.0 发布，只用于存储和展示" --decided-by "产品负责人" --terms-url https://www.wikidata.org/wiki/Wikidata:Licensing --terms-dated 2026-09-24
```

```powershell
app\.venv\Scripts\python -m app.db permissions
```

预期 `wikidata` 的 `store` 和 `display` 为 `true`，其余四种为 `false`，`not_permitted` 为空。

### 7. 导入，仍不可推荐

```powershell
app\.venv\Scripts\python -m app.db import $converted\catalog.jsonl --sha256 $catalogSha --strict
```

预期 `inserted` 为 5000，`rejected` 和 `skipped_relations` 为空，`approval` 为 `null`。**`--sha256` 保证导入的就是第 3 步检查过的文件**，之后改动过就全部不写。`--strict` 保证有一条不合格就全部不写。不要加 `--approve`。

```powershell
app\.venv\Scripts\python -m app.db catalog
```

预期 `wikidata` 的 `imported` 为 5000，`served` 为 0。

### 8. 审核

先核对导入的内容。打开数据库：

```powershell
docker compose -f app/infra/compose.yaml exec db psql -U prism -d prism
```

```sql
SELECT count(*) AS films,
       count(*) FILTER (WHERE provenance ? 'review') AS marked,
       count(*) FILTER (WHERE provenance ->> 'snapshot' <> 'wikidata-2026-12-23') AS other_snapshot,
       count(DISTINCT provenance ->> 'adapter') AS adapters,
       count(*) FILTER (WHERE genres = '{}') AS without_genre,
       count(*) FILTER (WHERE minutes IS NULL) AS without_length
  FROM media_items WHERE source = 'wikidata';
```

`films` 要是 5000，**`marked` 和 `other_snapshot` 必须是 0**，`adapters` 必须是 1。`without_genre` 和 `without_length` 要与第 3 步的输出相同。如果 13 个类型都按现在的提案通过，分别是 542 和 249。`without_genre` 接近 5000 说明词表没有生效，停下来，重新核对转换结果。

再看各类型的数量，应该只有词表里的词：

```sql
SELECT genre, count(*) FROM media_items, unnest(genres) AS genre
 WHERE source = 'wikidata' GROUP BY genre ORDER BY count(*) DESC, genre;
```

人工抽看若干部之后，审核这一份快照：

```powershell
app\.venv\Scripts\python -m app.db approve --source wikidata --snapshot wikidata-2026-12-23 --basis "首批 5,000 部，按取数验收标准和词表第 4 版批准，catalog.jsonl 的 SHA-256 为 $catalogSha"
```

预期 `added` 为 5000，`refused` 为空。**提交后，用这个数据库的服务下一次请求就会推荐它们。** 记下 `revision`。不要加 `--semantic-fields` 或 `--allow-export`，没有登记相应的许可，会被拒绝。

### 9. 撤下示例作品

同一个数据库里如果审核过自编的示例作品，它们会和真实电影混在一起。`catalog` 里 `served` 不为 0 的其他来源都要处理：

```powershell
app\.venv\Scripts\python -m app.db withdraw --source demo --basis "真实目录上线，不再推荐示例作品"
```

`synthetic` 等其他自编来源同样处理。**示例作品是目前仅有的动漫，撤下后动漫频道没有内容**，要由产品负责人先决定。

### 10. 写入展示资料

```powershell
app\.venv\Scripts\python -m app.db import-presentations $converted\presentations.jsonl --sha256 $shownSha --strict
```

预期 `inserted` 为 5000，`rejected` 为空。目前没有接口返回这些内容，所以界面上看不到变化。

### 11. 启动并验证

```powershell
$env:PRISM_ENGINE = "domains"; $env:PRISM_CATALOG = "postgres"; $env:PRISM_STORAGE = "postgres"
```

```powershell
app\.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

在界面上，或直接调用接口，逐项确认：

| 做什么 | 预期 |
|---|---|
| 13 个类型各查一次 | 都有结果，作品键都以 `movie:wikidata:` 开头 |
| “想看爱情片” | `filters.themes` 为 `["恋爱"]` |
| “不要恐怖片” | 回复以“恐怖已经避开了。”开头，列表里没有恐怖片 |
| 加上 120 分钟以内 | 每部的 `minutes` 都有值，且不超过 120 |
| 标记看过、收藏、跳过，再撤销 | 列表相应变化，撤销后恢复 |
| 停止服务再启动，刷新页面 | 列表、反馈和排除的类型都还在 |
| 再执行一次第 7、8、10 步 | 全部是 `unchanged`，`revision` 不变 |

```powershell
app\.venv\Scripts\python -m app.db permissions
```

预期退出码 0，每个来源的 `not_permitted` 都为空。

## 三、回滚

按影响从小到大选，能用上面的就不用下面的。

| 情况 | 做法 | 影响 |
|---|---|---|
| 某一步报错 | 不需要回滚。导入、审核和展示资料各在一个事务里，失败时什么都没有写入，进程被强制结束也一样。改正后重新执行 | 无 |
| 个别电影有问题 | `withdraw --item movie:wikidata:Q… --basis "…"` | 下一次请求起不再推荐。以后按来源审核也不会把它带回来 |
| 整批有问题 | [A](#a-停止推荐整批) | 下一次请求起不再推荐，数据还在 |
| 撤下错了 | [B](#b-撤销一次撤下) | 恢复那一次撤下的作品 |
| 新的转换结果有问题，要用以前的 | [E](#e-换回上一份转换结果) | 作品的内容换回以前的，反馈和会话不受影响 |
| 要删除全部内容 | [C](#c-删除全部内容) | 作品和展示资料都删除。会话历史保留 |
| 数据库本身有问题 | [D](#d-恢复备份) | 备份之后的会话和反馈都会丢失 |

### A. 停止推荐整批

```powershell
app\.venv\Scripts\python -m app.db withdraw --source wikidata --basis "首批目录有问题，先停止推荐"
```

记下输出的 `revision`。用户已经看到的列表不变，下一次请求起为空或只有其他来源的作品。回复会说明电影频道现在没有可以展示的作品，不会报错。

### B. 撤销一次撤下

撤下过的作品，按来源审核时会被拒绝，以免误把下架的作品带回来。所以要指明撤销的是哪一次，把 `2` 换成 A 输出的 `revision`：

```powershell
app\.venv\Scripts\python -m app.db approve --withdrawn-in 2 --basis "核对后恢复"
```

只恢复那一次撤下的作品。在别的时候单独撤下的不受影响。恢复的是**现在导入表里的内容**，中间如果重新导入过，就是新的内容。

### C. 删除全部内容

先执行 A 和[第 4 步的备份](#4-备份)，再在 `psql` 里执行。**删除后不能恢复，只能重新导入。**

```sql
BEGIN;
SET LOCAL prism.allow_purge = 'on';
DELETE FROM catalog_entries WHERE split_part(item_key, ':', 2) = 'wikidata';
DELETE FROM media_items WHERE source = 'wikidata';
DELETE FROM media_presentations WHERE source = 'wikidata';
COMMIT;
```

然后重启服务，清掉进程内存里的副本。会话历史里仍有当时显示的片名。CC0 不要求删除，所以这一步只在有别的理由时才需要。

如果是许可的结论变了，再登记为不允许，这样以后也导入不了：

```powershell
app\.venv\Scripts\python -m app.db deny --source wikidata --use store display --basis "许可结论改变" --decided-by "产品负责人"
```

### D. 恢复备份

恢复到一个**新的**数据库，不覆盖现有的。确认内容正确之后，再把 `PRISM_DATABASE_URL` 改过去，然后重启服务。

```powershell
docker compose -f app/infra/compose.yaml exec db createdb -U prism prism_restored
```

```powershell
docker compose -f app/infra/compose.yaml exec db pg_restore -U prism -d prism_restored --exit-on-error /tmp/before-wikidata.dump
```

容器重建过的话，`/tmp` 里的文件已经不在，先用 `docker compose … cp` 把备份复制回去。备份是在升级表结构之前做的，所以要先再执行一次第 5 步，新版本的服务才能启动。

### E. 换回上一份转换结果

词表以后会有第 5 版，每次都重做第 2、3、7、8、10 步，作品键不变，所以是更新，不是新增。要换回以前的，把 `$converted`、`$signed` 和两个校验值改成那一次的，再执行第 3、7、8、10 步。预期每一步的 `updated` 都是 5000，因为每条记录都写明所用的词表，`inserted` 和 `added` 为 0。**导入之后、审核之前，用户看到的仍是原来审核过的内容。**

## 四、演练结果

2026-12-23，临时 PostgreSQL 16.15，只监听本机，用后已删除。

### 真实的 5,000 部

2026-12-23，许可批准后，按[第二节](#二导入)的命令在新建的数据库里做了一遍，再逐项[回滚](#三回滚)。与正式执行只有两点不同：`docker compose` 的命令直接执行同样的工具，词表从推荐模块的工作区读取，因为当时还没有合并。合并后用 `main` 里的词表重新做过接收检查，结果相同。

| 步骤 | 结果 | 用时 |
|---|---|---|
| 核对文件、接收检查 | 5,000 部，没有问题 | 11、12 秒 |
| 没有登记许可时导入 | 被拒绝，什么都没有写入 | |
| 导入 | `inserted` 5,000，`rejected` 为空 | 3.4 秒 |
| 第 8 步的两条 SQL | 没有类型 542，没有片长 249，13 个类型的数量都与接收检查相同 | |
| 审核 | `added` 5,000，`refused` 为空 | 2.5 秒 |
| 写入展示资料 | `inserted` 5,000，其中 4,689 部有原名 | 1.8 秒 |
| 三步各重复一次 | 全部 `unchanged`，`revision` 不变 | |

- **第 11 步逐项通过**：13 个类型、“想看爱情片”、“不要恐怖片”、120 分钟以内、看过、跳过、收藏、撤销和重启。服务日志里没有错误，也没有片名。
- **回滚逐项通过**：单部撤下、A、B、C、登记为不允许、D。服务一直开着，下一次请求就生效。删除全部内容后，用户的收藏记录还在。导入后的备份恢复到新数据库，给出的列表相同。迁移 `0006` 之前的备份恢复后能升级。
- 数据库大小 25 MB，备份 2.2 MB。

**真实数据才能看出的情况**：

| 情况 | 影响 |
|---|---|
| 所有电影的分数都是 0，新用户看到的是**同一份固定的列表**，按作品键的文字顺序排列 | 不影响导入，**但不应这样上线**。前 50 部里有 6 部没有类型 |
| 排除恐怖后，动作、奇幻、科幻、惊悚的前 10 部里各有 1 部是恐怖的细分类型 | 见[要推荐模块处理的](#要推荐模块处理的)第 2 项 |
| 808 部的片名里没有汉字，大多是英文名 | 符合[片名规则](wikidata-adapter-handoff.md#片名怎样选)，不翻译 |
| 51 部与别的电影同名，年份都不同 | 接口还不返回年份，用户分不清是哪一部，见[元数据契约](movie-catalog-integration.md#五元数据契约提案) |
| 1 部的片名里有看不见的控制符 `U+200E` | 显示正常，但按片名完全匹配时会找不到 |
| 片长最长的是 14,400 分钟，超过 300 分钟的有 8 部 | 没有核实。设了时长上限时不会出现 |

### 自编的 5,000 部

用推荐模块 `d597eb1` 的转换程序，按上面的顺序用真实的进程执行。这个程序在 `10490bb` 没有变化。签核过的词表是自编的，编号也是自编的，没有冒用真实的提案。各步用时只说明在这台电脑上的量级：

| 步骤 | 用时 |
|---|---|
| 转换 | 2.7 秒 |
| 接收检查 | 2.3 秒。真实的取数文件大得多，光读取就要 12 秒 |
| 导入、审核、写入展示资料 | 3.5、2.4、1.9 秒 |

- **三步各在写到一半时强制结束进程**，数据库里都没有留下任何一行，重新执行即成功。
- 三步各重复一次，5,000 条全部是 `unchanged`。
- 没有登记许可时，导入被拒绝。
- 13 个类型都能通过对话查到。排除恐怖和惊悚后，列表里没有这两类，也没有类型未知的电影。
- **强制结束服务再启动**，列表、收藏、看过和排除的类型都还在。
- 整批撤下后下一次请求即为空，撤销后列表与之前相同。
- **迁移 `0006` 之前的备份**能恢复到新数据库，升级后可以使用。

自动测试另外覆盖：检查之后文件被改动、词表不对、两份文件不配套、少了或多了电影、混进待复核的电影、换成第 5 版词表再换回第 4 版，以及只删除一个来源。

没有演练到的：

- `docker compose` 的各条命令。这台电脑没有 Docker，`pg_dump` 和 `pg_restore` 是直接执行的。
- 在前端界面上查看真实电影。演练只调用了接口。

### 真实的转换结果

2026-12-23 用[第 3 步](#3-接收)的命令检查了推荐模块交接的两份文件，**`usable` 为 `true`，没有任何问题**，用时 13 秒。只读文件，没有连接数据库：

| 项目 | 结果 |
|---|---|
| `catalog.jsonl` | 5,722,631 字节，SHA-256 与交接的相同 |
| `presentations.jsonl` | 2,283,099 字节，SHA-256 与交接的相同 |
| 作品记录、展示资料 | 5,000、5,000，与取数文件一一对应 |
| 词表 | 第 4 版，13 个类型，没有主题 |
| `provenance.adapter` | `wikidata-movie-3+v4+a9c077102d509218153c657a9fe090a3039518842e1f5367c4a00ae552d4ceb9`，全部相同 |
| 没有类型 | 542 |
| 没有片长 | 249 |

各类型的数量：剧情 2,517、喜剧 959、动作 919、惊悚 634、犯罪 480、冒险 452、恐怖 447、科幻 443、恋爱 417、奇幻 407、战争 264、历史 127、纪录 96。一部电影可以有多个类型。

**用错的输入会被拒绝**：两个校验值对调，或把词表换成第 3 版草案，接收检查都不通过。对真实文件执行 `convert` 时给出第 2 版或第 3 版，也都被拒绝，没有留下任何文件。

### 要推荐模块处理的

1. **惊悚已经支持**，对应 `Q2484376`，在签核过的第 4 版词表里。后端没有另外实现。
2. **有 80 部电影属于恐怖的细分类型，却没有“恐怖”本身的编号**，如喜剧恐怖 38 部、血浆片 13 部、吸血鬼片 11 部、砍杀片 9 部。其中约 30 部没有任何类型，排除恐怖时本来就会去掉，**剩下约 50 部仍可能出现**。推荐模块决定首批不包括细分类型，以后单独评审。只按英文名称统计，换一种统计方法会差几部，也可能有遗漏。
3. 5,000 部都没有质量先验，这是预期的。默认排序因此只剩作品编号，见[开始之前](#一开始之前)。
4. 建议转换时去掉片名里的 `U+200E` 这类看不见的控制符，目前有 1 部。不急，可以留到下一次转换。
