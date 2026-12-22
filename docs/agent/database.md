# 数据库设计

更新于 2026-12-21，分支 `feature/agent-backend`。PostgreSQL 16 + pgvector 0.8.7，SQLAlchemy 2（Core），Alembic。

会话如何读写见 [persistence.md](persistence.md)。

## 本地启动（Windows PowerShell）

需要 Docker Desktop，在仓库根目录执行。默认的内存模式不需要这些步骤。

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

6. 启动服务。接真实推荐引擎时先设置 `$env:PRISM_ENGINE = 'domains'`。

```powershell
app\.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

| 用途 | 命令 |
|---|---|
| 检查连接和表结构版本 | `app\.venv\Scripts\python -m app.db check` |
| 写入三部合成作品（可重复执行） | `app\.venv\Scripts\python -m app.db seed` |
| 导入作品记录，格式见 [catalog-import.md](catalog-import.md) | `app\.venv\Scripts\python -m app.db import <文件>` |
| 服务健康检查 | `GET http://127.0.0.1:8000/healthz`，正常 200，数据库不可用 503 |
| 停止数据库，保留数据 | `docker compose -f app/infra/compose.yaml stop` |

不要执行 `docker compose down -v`，它会删除数据卷。

数据库只监听本机 15432 端口。没有选 5432，是为了不与已安装的 PostgreSQL 冲突；没有选 49152 以上的端口，是因为 Windows 常把它们预留给系统。

## 迁移与回滚

- 服务**不会**自动建表或升级。版本不符时拒绝启动，并提示要执行的命令。
- 每次迁移在一个事务内完成，失败时表结构保持原样。
- 迁移文件里的 SQL 是固定的。修改 `app/db/tables.py` 后要另写新迁移，测试会比对两者的列、约束和索引。
- 初始迁移会执行 `CREATE EXTENSION vector`，本地容器的账号有此权限。托管数据库可能要由管理员先启用。

回滚初始迁移会删除全部业务表。只要会话、作品目录或向量空间中有数据，它就会拒绝执行：

```powershell
app\.venv\Scripts\python -m alembic -c app/alembic.ini downgrade base
```

确认要删除时，先备份，再加上 `-x drop_data=yes`（放在 `downgrade` 之前）。

## 表

| 表 | 内容 | 现状 |
|---|---|---|
| `sessions` | 匿名会话：Cookie 的哈希、当前版本、最近使用时间 | 使用中 |
| `recommendation_snapshots` | 每次生成的列表：筛选条件、数量、引擎和模型版本 | 使用中 |
| `snapshot_items` | 列表中的每部作品：位置、分数、理由 | 使用中 |
| `interaction_events` | 反馈与撤销的完整历史 | 使用中 |
| `idempotency_records` | 已处理请求的指纹和原响应 | 使用中 |
| `impressions` | 客户端上报的实际曝光 | 已建表，**无写入方** |
| `media_items` `media_sources` `media_relations` | 作品目录、来源、作品间关系 | 可导入，推荐引擎**尚未读取** |
| `embedding_spaces` `media_embeddings` | 向量空间登记、作品向量 | 已建表，仅测试使用 |
| `users` `user_profiles` | 注册用户、长期偏好 | **未建**，见[后续扩展](#后续扩展) |

### 主要决定

- **当前列表不单独存指针。** 每次写入恰好产生一个版本和一份快照，所以当前列表就是版本号等于会话版本的那份。
- **单独的 `snapshot_items` 表。** 反馈和曝光都用外键指向它，因此数据库能保证：反馈的作品确实在该会话的那份列表里。它也让位置分析不必解析 JSON。
- **历史只增不改。** 快照、列表项、事件和曝光四张表有触发器，禁止修改、删除和清空。删除需要显式开启，步骤见 [persistence.md](persistence.md#保留与删除)。
- **普通列与 JSONB 的划分。** 会用来筛选的字段是普通列，`genres` 和 `themes` 是带 GIN 索引的文本数组。结构因来源或频道而异的内容用 JSONB：`creators`、`metadata_json`、`provenance`、快照的 `filters`，以及列表项的集数或片长。
- **`item_key` 必须等于 `domain:source:id`。** 数据库逐段检查，来源不能含冒号，所以只有一种拆法。`game:`、`tv:` 等新频道不需要改表。
- **推荐记录不外键到 `media_items`。** 推荐引擎目前用自己的内置目录，其中的作品不一定已入库。目录统一后再加。

## 向量

还没有选定模型，所以列类型是不限维度的 `vector`。

- `embedding_spaces` 登记每个 `(embedding_model, model_version)` 的维度，登记后不能改。换维度必须换版本号。
- `media_embeddings` 的主键是 `(item_key, embedding_model, model_version)`，新旧模型的向量可以并存，逐步切换后再删旧的。
- 外键和检查约束保证维度一致，零向量和 NaN 会被拒绝。
- 不同模型可能维度相同，数据库比较它们不会报错，但结果没有意义。所以 `app/db/embeddings.py` 的每个函数都要求指明空间。直接写 SQL 时必须同时按模型和版本筛选。
- `content_hash` 是生成向量所用文本的哈希，用来判断是否需要重新生成。

目前按余弦相似度精确扫描，小目录足够。选定模型后，为该空间加一个部分索引：

```sql
CREATE INDEX CONCURRENTLY ix_media_embeddings_example ON media_embeddings
  USING hnsw ((embedding::vector(384)) vector_cosine_ops)
  WHERE embedding_model = 'example' AND model_version = '1';
```

查询也要写成 `embedding::vector(384) <=> …` 并带上同样的条件，否则用不到索引。pgvector 的 HNSW 索引对 `vector` 类型最多支持 2000 维。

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

1. **模型版本**：在 `backend/domains/__init__.py` 定义 `MODEL_VERSION` 字符串，排序逻辑或数据变化时更新。后端会记入每份快照。现在没有这个常量，所以真实引擎的 `model_version` 是空值，实验无法区分版本。
2. **目录入库**：后端已提供导入命令。请按[字段差距](catalog-import.md#与推荐模块输出的字段差距)转换后导出，并先审核来源授权。
3. **作品关系**：请给出 `relation` 的词表。目前只接受 `sequel_of` 和 `adaptation_of`，方向为 `from` 具有 `relation` `to`，例如“第二季 sequel_of 第一季”。
4. **向量**：选定模型后告知名称、版本、维度，以及 `content_hash` 由哪些字段计算。
5. **访问方式**：运行时的 `recommend()` 不需要连接数据库。离线训练请用只读账号。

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

没有设置 `PRISM_TEST_DATABASE_URL` 时，需要数据库的 79 项会跳过，只剩一项数据库不可用的测试会运行。
