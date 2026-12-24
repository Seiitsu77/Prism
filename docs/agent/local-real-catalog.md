# 在本机启动真实电影推荐服务

更新于 2026-12-23，分支 `feature/agent-backend`。给前后端联调用：后端从本机的 PostgreSQL 推荐首批 5,000 部真实电影，前端通过代理访问它。

- 在 **Windows PowerShell** 里执行，当前目录是 `prism-claude`。每个代码块是一条命令。
- 用单独的数据库 `prism_films`，不碰已有的 `prism`。只监听本机。数据、密码和数据库文件都在 Git 忽略的位置。
- **只登记 `store` 和 `display`**，不导入待复核的 141 部。[正式导入](wikidata-import-plan.md)另有更严格的步骤，这里不能代替它。
- 第一次约 10 分钟，多数时间在下载。以后[再次启动](#再次启动)只要几条命令。

## 需要什么

| 条件 | 说明 |
|---|---|
| Python 3.10 以上，Node.js 20 或 22 以上 | `py --version`、`node --version` |
| 转换好的电影 | `..\prism-codex\ml\raw\catalog-5000-v4\` 里的两份文件，**只在取数的那台电脑上**。别的电脑要用安全的方式拷过去，不要放进 Git |
| 端口 8000、5173、15432 空闲 | 前端的代理固定指向 8000 |

## 一、准备后端（只做一次）

```powershell
if (-not (Test-Path app\.venv)) { py -3 -m venv app\.venv }
```

```powershell
app\.venv\Scripts\python -m pip install -r app\requirements.txt
```

生成配置和随机密码。已经有 `app\infra\.env` 时不改动：

```powershell
if (Test-Path app\infra\.env) { '沿用已有的 app\infra\.env' } else { $password = -join (1..24 | ForEach-Object { [char](Get-Random -InputObject (48..57 + 65..90 + 97..122)) }); (Get-Content app\infra\.env.example) -replace 'CHANGE_ME', $password | Set-Content app\infra\.env }
```

**下面两条在每个新开的后端窗口里都要执行**，它们读入配置，并指向 `prism_films`：

```powershell
Get-Content app\infra\.env | Where-Object { $_ -match '^\w+=' } | ForEach-Object { $name, $value = $_ -split '=', 2; Set-Item "env:$name" $value }
```

```powershell
$env:PRISM_DATABASE_URL = "postgresql://prism:$($env:PRISM_DB_PASSWORD)@127.0.0.1:15432/prism_films"
```

## 二、启动 PostgreSQL（只做一次）

两种方式选一种。

### 没有 Docker

PyPI 上的 `pixeltable-pgserver` 自带 PostgreSQL 16 和 pgvector，约 28 MB，不需要安装，也不需要管理员权限。只用于本机，不要用于部署。

```powershell
app\.venv\Scripts\python -m pip download pixeltable-pgserver==0.7.2 --no-deps --dest data\postgres
```

```powershell
app\.venv\Scripts\python -m zipfile -e (Get-Item data\postgres\*.whl).FullName data\postgres
```

```powershell
$bin = "$PWD\data\postgres\pixeltable_pgserver\pginstall\bin"
```

建立数据库文件，密码取自上面的配置，用后删除临时的密码文件：

```powershell
Set-Content data\postgres\password.txt $env:PRISM_DB_PASSWORD; & "$bin\initdb" -D data\postgres\files -U prism -A scram-sha-256 --pwfile=data\postgres\password.txt -E UTF8 --locale=C; Remove-Item data\postgres\password.txt
```

启动它。这里另开一个隐藏的窗口，因为和后端共用窗口时，按 Ctrl+C 停止后端会把数据库一起停掉：

```powershell
Start-Process "$bin\pg_ctl" -ArgumentList '-D data\postgres\files -l data\postgres\log.txt -o "-h 127.0.0.1 -p 15432" -w start' -WindowStyle Hidden
```

几秒后检查，预期 `accepting connections`：

```powershell
Start-Sleep 5; & "$bin\pg_isready" -h 127.0.0.1 -p 15432
```

```powershell
$env:PGPASSWORD = $env:PRISM_DB_PASSWORD; & "$bin\createdb" -h 127.0.0.1 -p 15432 -U prism prism_films
```

### 有 Docker Desktop

```powershell
docker compose -f app/infra/compose.yaml up -d --wait
```

```powershell
docker compose -f app/infra/compose.yaml exec db createdb -U prism prism_films
```

## 三、导入电影（只做一次）

每条命令成功时 `$LASTEXITCODE` 为 0。不是 0 就停下，先看输出。

```powershell
app\.venv\Scripts\python -m alembic -c app/alembic.ini upgrade head
```

填入文件的位置和[交接时的校验值](wikidata-import-plan.md#3-接收)。文件被换过或改过时，导入会全部拒绝：

```powershell
$converted = "..\prism-codex\ml\raw\catalog-5000-v4"
```

```powershell
$catalogSha = "4c8361373f026852f0a35a120edef1e36efd2a5bc128740f3fae3c573b8a06a2"
```

```powershell
$shownSha = "3607324de09cfeb8798c8a802c75b565a770da4a3fe05fa802366fc441ebc9c4"
```

登记产品负责人批准的两种用途：

```powershell
app\.venv\Scripts\python -m app.db allow --source wikidata --use store display --basis "产品负责人 2026-12-23 批准。Wikidata 结构化数据以 CC0 1.0 发布，只用于存储和展示" --decided-by "产品负责人" --terms-url https://www.wikidata.org/wiki/Wikidata:Licensing --terms-dated 2026-09-24
```

导入，预期 `inserted` 为 5000，`rejected` 为空：

```powershell
app\.venv\Scripts\python -m app.db import $converted\catalog.jsonl --sha256 $catalogSha --strict
```

审核，预期 `added` 为 5000，`refused` 为空：

```powershell
app\.venv\Scripts\python -m app.db approve --source wikidata --snapshot wikidata-2026-12-23 --basis "首批 5,000 部，按取数验收标准和词表第 4 版批准，catalog.jsonl 的 SHA-256 为 $catalogSha"
```

写入展示资料，预期 `inserted` 为 5000。目前没有接口返回它们，跳过也不影响联调：

```powershell
app\.venv\Scripts\python -m app.db import-presentations $converted\presentations.jsonl --sha256 $shownSha --strict
```

写入[中英文片名](bilingual-titles.md)，预期 `total` 为 5000。没有这份文件时可以跳过，界面会沿用旧片名：

```powershell
app\.venv\Scripts\python -m app.db import-titles ..\prism-codex\ml\raw\phase26b\titles-v1.json --sha256 07a75b3850f69fb8defeed5be51bf27b96f47df31f0865a432aa7ed8ca7cdee7
```

核对，预期 `wikidata` 的 `served` 为 5000：

```powershell
app\.venv\Scripts\python -m app.db catalog
```

**真实目录里没有动漫**，所以动漫频道是空的，而前端默认打开的正是动漫。要让它有内容，可以加入自编的一部示例动漫，并撤下同一批里的两部示例电影：

```powershell
app\.venv\Scripts\python -m app.db seed
```

```powershell
app\.venv\Scripts\python -m app.db withdraw --item movie:demo:1 movie:demo:2 --basis "本机联调只用真实电影"
```

## 四、启动后端

选择排序方式，见[切换策略](#切换策略)：

```powershell
$env:PRISM_ENGINE = 'domains'; $env:PRISM_CATALOG = 'postgres'; $env:PRISM_STORAGE = 'postgres'; $env:PRISM_PERSONALIZATION = 'structured'
```

```powershell
app\.venv\Scripts\python -m uvicorn app.main:app --port 8000 --log-config app/logging.json
```

看到 `Application startup complete.` 就可以用了。这个窗口要一直开着。在另一个窗口检查：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/healthz
```

不用前端，直接要 10 部电影：

```powershell
$body = '{"request_id":"r1","state_version":0,"limit":10,"filters":{"domain":"movie","themes":[]}}'; $answer = Invoke-WebRequest http://127.0.0.1:8000/api/v2/recommend -Method Post -ContentType 'application/json' -Body $body -UseBasicParsing; ([Text.Encoding]::UTF8.GetString($answer.RawContentStream.ToArray()) | ConvertFrom-Json).items | Format-Table title, minutes, score
```

## 五、启动前端

在**第二个窗口**，当前目录同样是 `prism-claude`。已经装过依赖就跳过第一条：

```powershell
npm --prefix ..\prism-gemini\frontend ci
```

**必须设置 `VITE_PRISM_API_MODE`**，否则前端用自带的模拟数据，看起来正常，但没有连接后端：

```powershell
$env:VITE_PRISM_API_MODE = 'http'; npm --prefix ..\prism-gemini\frontend run dev
```

在浏览器打开 `http://localhost:5173`，不要用 `127.0.0.1`，前端不一定监听它。后端窗口出现请求日志，才说明真的连上了。

## 联调时逐项确认

| 做什么 | 预期 |
|---|---|
| 新会话，在引导里选“电影 · Movie”，再选“不确定口味，直接看看” | 真实电影，类型和年代各不相同。每个新会话都一样 |
| 重选类型，选“喜剧”，喜欢其中一部，完成引导 | 喜欢的那部消失，其余明显改变。日志里 `strategy` 从 `cold_start` 变成 `structured` |
| 撤销这次喜欢 | 回到新会话的列表。“近期操作记录”从旧到新排列，注意点的是哪一条 |
| 标记看过，或跳过 | 那一部消失。跳过的 24 小时后回来，看过的一直不出现 |
| 收藏 | 列表不变 |
| 切换到动漫 | 只有加入的那一部示例动漫，日志里是 `labels` 或 `prior` |
| 片长 90 分钟以内 | 每部都有片长，且不超过 90 |
| 对话“不要恐怖片” | 列表里没有恐怖片，也没有类型不明的电影 |
| 停止后端再启动，刷新页面 | 列表、喜欢和排除的类型都还在 |
| 分数 | 不同策略的分数不能互相比较，冷启动和 `structured_mmr` 的分数只是名次的倒数。**不要显示成匹配度或百分比** |

后端每次推荐写一行 JSON，不含片名和用户信息。`strategy` 是实际采用的排序，`fallback` 是没有用上首选排序的原因，见[指标](personalization.md#观测)。

## 切换策略

在后端窗口按 Ctrl+C，改设置，再执行启动命令。会话和反馈都会保留，已经在屏幕上的列表不变，下一次请求才用新的排序。

| `PRISM_PERSONALIZATION` | 电影，有喜欢 | 电影，没有可用的喜欢 | 动漫 |
|---|---|---|---|
| `off`（不设置时） | 按编号 | 按编号 | 按质量分 |
| `labels` | 类型重合 | 按编号 | 标签重合 |
| `structured` | 类型、导演、公司、年代、片长和系列 | 冷启动 | 同 `labels` |
| `structured_mmr` | 同上，再让一页里的作品各不相同 | 冷启动 | 同 `labels` |

例如：

```powershell
$env:PRISM_PERSONALIZATION = 'structured_mmr'
```

## 停止

前端和后端窗口都按 Ctrl+C。再停止数据库，数据会保留：

```powershell
& "$PWD\data\postgres\pixeltable_pgserver\pginstall\bin\pg_ctl" -D data\postgres\files -m fast stop
```

用 Docker 的话：

```powershell
docker compose -f app/infra/compose.yaml stop
```

## 再次启动

电脑重启后，数据库也要重新启动。先执行[第一节](#一准备后端只做一次)最后的两条读入配置，然后启动数据库：

```powershell
Start-Process "$PWD\data\postgres\pixeltable_pgserver\pginstall\bin\pg_ctl" -ArgumentList '-D data\postgres\files -l data\postgres\log.txt -o "-h 127.0.0.1 -p 15432" -w start' -WindowStyle Hidden
```

用 Docker 的话：

```powershell
docker compose -f app/infra/compose.yaml up -d --wait
```

再从[第四节](#四启动后端)继续，不需要重新导入电影。更新过代码时，先执行第三节的 `alembic … upgrade head`。

**以前已经导入过电影，现在要加上中英文片名**：在后端窗口按 Ctrl+C，读入配置，执行第三节的 `alembic … upgrade head` 和 `import-titles` 两条命令，再启动后端。电影、会话和喜欢都保留。撤销的方法见[回滚](bilingual-titles.md#升级与回滚)。

## 遇到问题

| 现象 | 原因和做法 |
|---|---|
| 启动后端时提示表结构版本不符 | 按提示执行 `alembic … upgrade head` |
| 片名没有中英文切换，查询 `/presentations/lookup` 返回 503 | 数据库还没有升级，做法同上。返回 200 但 `items` 为空，说明还没有导入片名 |
| `password authentication failed` | `app\infra\.env` 在建库之后改过。密码以建库时的为准 |
| 数据库启动失败 | 看 `data\postgres\log.txt`。多半是 15432 端口被占用 |
| 前端有电影，但后端没有请求日志 | 没有设置 `VITE_PRISM_API_MODE`，看到的是模拟数据 |
| 前端返回 500 或 502 | 后端没有启动，或者不在 8000 端口 |
| 新用户的电影按编号排列 | `PRISM_PERSONALIZATION` 没有设置，或设置后没有重新启动后端 |
| 想从头再来 | 新建一个别的名字的数据库，例如 `prism_films2`，改 `PRISM_DATABASE_URL`，重做第三节 |
