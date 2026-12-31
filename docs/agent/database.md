# 数据库设计

更新于 2026-12-23，分支 `feature/agent-backend`。PostgreSQL 16 + pgvector 0.8.7，SQLAlchemy 2（Core），Alembic。

会话如何读写见 [persistence.md](persistence.md)。

## 本地启动（Windows PowerShell）

需要 Docker Desktop，在仓库根目录执行。没有 Docker 时见 [local-real-catalog.md](local-real-catalog.md#没有-docker)。默认的内存模式不需要这些步骤。

1. 安装依赖。

```powershell
app\.venv\Scripts\python -m pip install -r app\requirements-dev.txt
```

2. 复制配置，把 `app\infra\.env` 里三处 `CHANGE_ME` 换成同一个密码，只用字母和数字。Git 会忽略这个文件。

```powershell
Copy-Item app\infra\.env.example app\infra\.env
```

3. 启动数据库，等到健康检查通过。

```powershell
docker compose -f app/infra/compose.yaml up -d --wait
```

4. 把配置读入当前窗口。每开一个新窗口都要执行一次。

```powershell
Get-Content app\infra\.env | Where-Object { $_ -match '^\w+=' } | ForEach-Object { $name, $value = $_ -split '=', 2; Set-Item "env:$name" $value }
```

5. 建表。

```powershell
app\.venv\Scripts\python -m alembic -c app/alembic.ini upgrade head
```

6. 启动服务。默认推荐示例作品，改用数据库目录见 [model-serving.md](model-serving.md)。

```powershell
app\.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

| 用途 | 命令 |
|---|---|
| 检查连接和表结构版本 | `app\.venv\Scripts\python -m app.db check` |
| 写入并审核三部合成作品（可重复执行） | `app\.venv\Scripts\python -m app.db seed` |
| 登记来源许可、查看登记，见 [source-permissions.md](source-permissions.md) | `… -m app.db allow`、`deny`、`permissions` |
| 导入、删除展示资料，格式见 [source-permissions.md](source-permissions.md#展示资料) | `… -m app.db import-presentations`、`remove-presentations` |
| 导入、删除电影的中英文片名，格式见 [bilingual-titles.md](bilingual-titles.md) | `… -m app.db import-titles`、`remove-titles` |
| 导入作品记录，格式见 [catalog-import.md](catalog-import.md) | `app\.venv\Scripts\python -m app.db import <文件>` |
| 审核、撤下、查看目录，见 [model-serving.md](model-serving.md#作品怎样才能被推荐) | `… -m app.db approve`、`withdraw`、`catalog` |
| 检查元数据是否适合语义用途，见 [metadata-readiness.md](metadata-readiness.md#质量诊断) | `… -m app.db metadata-quality` |
| 导出文本、导入向量、查看向量是否过期，见 [semantic-retrieval.md](semantic-retrieval.md) | `… -m app.db export-texts`、`import-embeddings`、`index-embeddings`、`embeddings` |
| 服务健康检查 | `GET http://127.0.0.1:8000/healthz`，正常 200，数据库不可用 503 |
| 停止数据库，保留数据 | `docker compose -f app/infra/compose.yaml stop` |

不要执行 `docker compose down -v`，它会删除数据卷。

数据库只监听本机 15432 端口。没有选 5432，是为了不与已安装的 PostgreSQL 冲突；没有选 49152 以上的端口，是因为 Windows 常把它们预留给系统。

## 迁移与回滚

- 服务**不会**自动建表或升级。版本不符时拒绝启动，并提示要执行的命令，没有例外。
- 每次迁移在一个事务内完成，失败时表结构保持原样。
- 迁移文件里的 SQL 是固定的。修改 `app/db/tables.py` 后要另写新迁移，测试会比对两者的列、约束和索引。
- 初始迁移会执行 `CREATE EXTENSION vector`，本地容器的账号有此权限。托管数据库可能要由管理员先启用。

| 迁移 | 内容 |
|---|---|
| `0001` | 全部业务表 |
| `0002` | 审核目录 `catalog_revisions`、`catalog_entries`，以及快照的 `catalog_revision`、`config_revision`、`ranked_at` |
| `0003` | `catalog_entries.semantic_hash`（放行文本的哈希），`media_embeddings.domain`（由键生成），以及拒绝研究数据向量的约束 |
| `0004` | `catalog_entries.semantic_export`（是否允许导出放行的文本），默认“否” |
| `0005` | `source_permissions`（来源许可登记）和 `media_presentations`（展示资料） |
| `0006` | `recommendation_snapshots.avoided`（用户在对话里排除的电影类型），默认为空 |
| `0007` | `localized_titles`（电影的中英文片名） |
| `0008` | 片名的版本 `title_revisions`，快照的展示语言，搜索 `searches`、`search_hits` 和事件的 `search_id`，会话的 `offer` |

从 `0001` 升级不影响已有会话。旧快照的三个新列保持为空，不补填。升级后目录是空的，需要审核后才有内容。

`0003` 不改动任何已有内容。之前审核时已放行语义字段的作品，哈希为空，要用同样的命令**重新审核一次**才能导入向量。文本由 Python 代码拼接，迁移不去猜它。没有放行过字段的不受影响。

`0004` 只加一列，不需要重新审核。以前没有问过审核人能否导出，所以已有的作品一律是“否”。单独加这一列，是因为导出与内部使用是两项许可，而审核记录里没有别的地方能保存它；它与审核过的内容一起成为不可修改的历史。

`0005` 只新增两张表，不改动已有内容，也不替以前的数据补登记。**没有登记的来源从 2026-12-31 的版本起不再推荐**，所以升级前要[先核对并登记许可](source-permissions.md#从旧版本升级)。

`0006` 只加一列，以前的列表都记为“没有排除”，因为那时还不能排除。规则见 [movie-genres.md](movie-genres.md#怎样保存)。

`0007` 只新增一张表，不改动已有内容。

`0008` 保留已有的片名、会话和反馈。`localized_titles` 的主键改为作品键加起始版本，去掉 `updated_at`。以前的列表不补填语言。升级与回滚见 [display-language.md](display-language.md#升级与回滚)。

回滚会删除数据，所以有数据时拒绝执行。`0008` 检查有没有来自搜索的喜欢、指定过语言的列表和改正过的片名。`0007` 检查有没有片名。`0006` 检查有没有用户排除过类型。`0005` 检查有没有许可决定和展示资料。`0004` 检查有没有导出许可。`0003` 只去掉可以重新算出的列和 HNSW 索引，向量保留，所以不检查。`0002` 检查审核目录和快照，`0001` 检查会话、作品目录和向量空间：

```powershell
app\.venv\Scripts\python -m alembic -c app/alembic.ini downgrade base
```

确认要删除时，先备份，再加上 `-x drop_data=yes`（放在 `downgrade` 之前）。

## 表

| 表 | 内容 | 现状 |
|---|---|---|
| `sessions` | 匿名会话：Cookie 的哈希、当前版本、最近使用时间，以及助手刚提出、等用户同意的搜索 `offer`（只有频道、主题和长度） | 使用中 |
| `recommendation_snapshots` | 每次生成的列表：筛选条件、排除的类型、数量、引擎和模型版本，展示语言和片名版本 | 使用中 |
| `snapshot_items` | 列表中的每部作品：位置、分数、理由 | 使用中 |
| `interaction_events` | 反馈与撤销的完整历史。每条反馈来自一份列表，或一次搜索（只限喜欢） | 使用中 |
| `searches` `search_hits` | 一次片名搜索的语言、有效期和找到的作品，供喜欢引用。**不存搜索词**。过期 1 小时后，会话下一次搜索时清理，被喜欢引用的保留 | 使用中 |
| `idempotency_records` | 已处理请求的指纹和原响应 | 使用中 |
| `impressions` | 客户端上报的实际曝光 | 已建表，**无写入方** |
| `media_items` `media_sources` `media_relations` | 导入的作品、来源、作品间关系 | 使用中，**待审核**，推荐不读取 |
| `media_presentations` | 只给人看的资料：原名、原始语言、年份。每个作品、每个来源一行 | 可导入和删除，**还没有接口读取** |
| `localized_titles` `title_revisions` | 电影的大陆译名和英文名，以及它们在哪些片名版本中有效 | 可导入和删除，由[片名查询](bilingual-titles.md#查询)、搜索和[指定了语言的列表](display-language.md)读取 |
| `source_permissions` | 每个来源、每种用途的许可决定，只增不改，以最新的为准 | 使用中，导入、审核、导出和向量导入都先查它 |
| `catalog_revisions` | 审核目录的每个版本：操作、依据、时间 | 使用中 |
| `catalog_entries` | 审核过的作品内容，以及它在哪些目录版本中有效 | 使用中，推荐只读这张表 |
| `embedding_spaces` `media_embeddings` | 向量空间登记、作品向量 | 使用中，只供内部的[语义检索](semantic-retrieval.md) |
| `users` `user_profiles` | 注册用户、长期偏好 | **未建**，见[后续扩展](#后续扩展) |

### 主要决定

- **当前列表不单独存指针。** 每次写入恰好产生一个版本和一份快照，所以当前列表就是版本号等于会话版本的那份。
- **单独的 `snapshot_items` 表。** 反馈和曝光都用外键指向它，因此数据库能保证：反馈的作品确实在该会话的那份列表里。它也让位置分析不必解析 JSON。
- **历史只增不改。** 快照、列表项、事件、曝光、目录版本、片名版本和许可决定有触发器，禁止修改、删除和清空。审核过的作品也一样，唯一允许的修改是结束一个版本。删除需要显式开启，步骤见 [persistence.md](persistence.md#保留与删除)。
- **普通列与 JSONB 的划分。** 会用来筛选的字段是普通列，`genres` 和 `themes` 是带 GIN 索引的文本数组。结构因来源或频道而异的内容用 JSONB：`creators`、`metadata_json`、`provenance`、快照的 `filters`，以及列表项的集数或片长。
- **`item_key` 必须等于 `domain:source:id`。** 数据库逐段检查，来源不能含冒号，所以只有一种拆法。`game:`、`tv:` 等新频道不需要改表。
- **推荐记录不外键到 `media_items`。** 引擎自带的作品不一定入库。使用数据库目录时，快照用外键指向目录版本。
- **审核目录与导入表分开。** `catalog_entries` 保存审核时的完整内容，重新导入不会改动它。每行有起止版本，所以能读出任何一个旧版本的目录。
- **研究数据由约束挡住。** 来源以 `movielens` 开头或带 `research_only` 的内容无法写入 `catalog_entries`，绕过程序直接写 SQL 也不行。来源以 `movielens`、`myanimelist`、`mal` 或 `anime-compass` 开头的作品，向量也无法写入 `media_embeddings`。
- **审核目录的索引只覆盖当前版本**：频道加长度的覆盖索引、标签的 GIN 索引。查询计划见 [performance.md](performance.md#查询计划)。

## 向量

导入、检索和索引的用法见 [semantic-retrieval.md](semantic-retrieval.md)，这里只说表。还没有选定模型，所以列类型是不限维度的 `vector`。

- `embedding_spaces` 登记每个 `(embedding_model, model_version)` 的维度，登记后不能改。换维度必须换版本号。
- `media_embeddings` 的主键是 `(item_key, embedding_model, model_version)`，新旧模型的向量可以并存，逐步切换后再删旧的。
- 外键和检查约束保证维度一致，零向量和 NaN 会被拒绝。
- 不同模型可能维度相同，数据库比较它们不会报错，但结果没有意义。所以 `app/db/embeddings.py` 的每个函数都要求指明空间。直接写 SQL 时必须同时按模型和版本筛选。
- `content_hash` 是生成向量所用文本的哈希。只有等于 `catalog_entries.semantic_hash` 时，这个向量才会被使用。失效的各种情况见[向量何时失效](semantic-retrieval.md#向量何时失效)。
- `domain` 由 `item_key` 生成，用来按频道划分索引。
- **HNSW 索引不在迁移里**，因为它们取决于用了哪些模型。用 `python -m app.db index-embeddings` 按空间和频道建立，名称以 `hnsw_` 开头。
- `app/db/embeddings.py` 的 `nearest` 不检查审核，只供测试和诊断。面向用户的检索一律通过 `SemanticRetrieval`。

## 供实验使用的查询

推荐了什么、是否真的曝光、用户做了什么，连同位置和模型版本：

```sql
SELECT r.session_id, r.snapshot_id, r.engine, r.model_version, i.position, i.item_key, i.score,
       x.item_key IS NOT NULL AS exposed, e.action, e.state_version
  FROM recommendation_snapshots r
  JOIN snapshot_items i USING (session_id, snapshot_id)
  LEFT JOIN impressions x USING (session_id, snapshot_id, item_key)
  LEFT JOIN interaction_events e USING (session_id, snapshot_id, item_key);
```

仍然有效的反馈，按发生顺序：

```sql
SELECT e.session_id, e.state_version, e.action, e.item_key, e.snapshot_id, e.created_at
  FROM interaction_events e
 WHERE e.action <> 'undo'
   AND NOT EXISTS (SELECT 1 FROM interaction_events u
                    WHERE u.session_id = e.session_id AND u.target_event_id = e.event_id)
 ORDER BY e.session_id, e.state_version;
```

使用时注意：

- `exposed` 为假只表示没有收到曝光上报。前端接入上报之前，它对所有行都是假。
- 出现在 `snapshot_items` 不代表用户看到了，不能当作负样本。
- `watched` 不是喜欢，`skip` 只是“现在不想看”。两者都按原样保存，不要换算成正负偏好。
- 时间切分用 `created_at`，会话内排序用 `state_version`。

## 对推荐模块的要求（feature/recommendation）

都不影响现有接口，也不阻塞当前功能。

1. **模型版本**：已提供 `MODEL_VERSION`，后端会记入每份快照。排序逻辑或自带作品变化时请更新它，否则旧列表无法复现。
2. **目录入库**：已提供 `--database` 导出，可以直接导入。导入后还要审核才会被推荐。
3. **作品关系**：请给出 `relation` 的词表。目前只接受 `sequel_of` 和 `adaptation_of`，方向为 `from` 具有 `relation` `to`，例如“第二季 sequel_of 第一季”。
4. **向量**：读取[导出的文本](semantic-retrieval.md#导出审核过的文本)，按[约定的格式](semantic-retrieval.md#向量文件)提供文件，并告知模型名称、确切版本和维度。版本要包含池化、截断长度等编码方式。
5. **访问方式**：推荐模块不需要连接数据库，候选由后端读出后传给 `recommend_from`。离线训练请用只读账号。

## 后续扩展

现在没有登录功能，字段也未确定，因此以下两张表只记录方案。加可空列不需要重写数据。

- **`users`**：增加该表和可空的 `sessions.user_id`。需要先定登录方式，以及登录时如何合并匿名会话。
- **`user_profiles`**：每个用户和模型版本一行，记录由哪个事件版本计算而来。它必须能从 `interaction_events` 重新算出，撤销之后才能更正。

## 测试

数据库测试只使用 `PRISM_TEST_DATABASE_URL` 指向的服务器，不读 `PRISM_DATABASE_URL`。每次运行新建随机命名的库，结束后只删除自己建的库。compose 里的 `test-db` 是独立的服务器，数据放在内存中。

```powershell
docker compose -f app/infra/compose.yaml up -d --wait test-db
```

```powershell
app\.venv\Scripts\python -m pytest tests\integration\postgres
```

让全部 API 测试也在 PostgreSQL 上运行一遍：

```powershell
$env:PRISM_TEST_STORAGE = 'postgres'; app\.venv\Scripts\python -m pytest tests\api; Remove-Item env:PRISM_TEST_STORAGE
```

同样，让推荐来自数据库目录：

```powershell
$env:PRISM_TEST_CATALOG = 'postgres'; app\.venv\Scripts\python -m pytest tests\api; Remove-Item env:PRISM_TEST_CATALOG
```

没有设置 `PRISM_TEST_DATABASE_URL` 时，需要数据库的 451 项会跳过。
