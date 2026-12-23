# 个性化推荐演示

更新于 2026-12-22，分支 `feature/agent-backend`。设计与规则见 [personalization.md](personalization.md)。

用 300 部自编作品（10 种类型，每种 24 部电影、6 部动漫）演示“喜欢”怎样改变推荐：相近的作品排到前面，喜欢过的不再出现。片名直接写明类型，例如《合成科幻片 10》。全部命令在 **Windows PowerShell** 中从仓库根目录执行，不需要外部服务或密钥。相同的步骤总是得到相同的列表。

需要两个窗口：第一个准备数据、发请求，第二个运行服务。

## 准备

**1. 启动 PostgreSQL**，并把配置读入第一个窗口。首次使用先按 [database.md](database.md#本地启动windows-powershell) 第 1、2 步安装依赖和设置密码。

```powershell
docker compose -f app/infra/compose.yaml up -d --wait
```

```powershell
Get-Content app\infra\.env | Where-Object { $_ -match '^\w+=' } | ForEach-Object { $name, $value = $_ -split '=', 2; Set-Item "env:$name" $value }
```

**2. 迁移**。已经是最新版本时什么也不做。

```powershell
app\.venv\Scripts\python -m alembic -c app/alembic.ini upgrade head
```

**3. 生成作品和向量，登记许可，导入并审核。** 演示的结果只在目录里没有其他作品时与下文一致。如果库里已有别的作品，请换一个空库。

```powershell
app\.venv\Scripts\python -m app.synthetic build\taste --demonstration --dimension 64
```

```powershell
app\.venv\Scripts\python -m app.db allow --source taste --use store display embed --basis "自编数据" --decided-by "项目"
```

```powershell
app\.venv\Scripts\python -m app.db import build\taste\catalog.jsonl --strict
```

```powershell
app\.venv\Scripts\python -m app.db approve --source taste --basis "自编数据" --semantic-fields title themes genres tags
```

向量先不导入，留到[语义候选](#语义候选)一节。

**4. 启动服务。** 在第二个窗口先重复第 1 步的读取配置，再执行：

```powershell
$env:PRISM_ENGINE = 'domains'; $env:PRISM_CATALOG = 'postgres'; $env:PRISM_STORAGE = 'postgres'; $env:PRISM_PERSONALIZATION = 'labels'; app\.venv\Scripts\python -m uvicorn app.main:app --port 8000 --log-config app/logging.json
```

**5. 定义几个小函数。** 回到第一个窗口。每个“访客”有自己的 Cookie，也就是自己的会话。

```powershell
function New-Visitor { @{ web = New-Object Microsoft.PowerShell.Commands.WebRequestSession; version = 0; snapshot = $null; count = 0 } }
function Send-Prism($Who, $Path, $Body) {
    $Who.count++; $Body.state_version = $Who.version
    $options = @{ Uri = "http://127.0.0.1:8000/api/v2/$Path"; WebSession = $Who.web; UseBasicParsing = $true; Method = 'Post'; ContentType = 'application/json; charset=utf-8'; Body = ($Body | ConvertTo-Json -Depth 5) }
    $answer = [Text.Encoding]::UTF8.GetString((Invoke-WebRequest @options).RawContentStream.ToArray()) | ConvertFrom-Json
    $Who.version = $answer.state_version; $Who.snapshot = $answer.snapshot_id; $Who.list = $answer.items
    $answer.items | Format-Table title, @{ n = 'score'; e = { '{0:n3}' -f $_.score } }, @{ n = 'evidence'; e = { $_.evidence -join '、' } }
}
function Get-Films($Who, $Themes = @(), $Domain = 'movie') { Send-Prism $Who 'recommend' @{ request_id = "r$($Who.count)"; limit = 10; filters = @{ domain = $Domain; themes = @($Themes) } } }
function Add-Feedback($Who, $Action, $Number, $Id) { Send-Prism $Who 'feedback' @{ event_id = $Id; action = $Action; item_key = $Who.list[$Number - 1].item_key; snapshot_id = $Who.snapshot } }
function Get-Liked($Who) { (Invoke-RestMethod 'http://127.0.0.1:8000/api/v2/session?include=feedback' -WebSession $Who.web).feedback.liked_item_keys }
function Undo-Feedback($Who, $Id) { Send-Prism $Who 'feedback' @{ event_id = "undo-$Id"; action = 'undo'; target_event_id = $Id } }
```

## 从新用户到有偏好

**6. 新用户。** 没有任何反馈，按质量先验排序，十部里什么类型都有，`evidence` 全部为空：

```powershell
$anna = New-Visitor; Get-Films $anna
```

| 片名 | 分数 | `evidence` |
|---|---|---|
| 合成爱情片 11 | 0.950 |  |
| 合成悬疑片 01 | 0.940 |  |
| 合成恐怖片 08 | 0.940 |  |
| 合成战争片 15 | 0.930 |  |
| 合成历史片 15 | 0.930 |  |
| 合成犯罪片 01 | 0.930 |  |
| 合成科幻片 10 | 0.930 |  |
| 合成恐怖片 21 | 0.920 |  |
| 合成奇幻片 04 | 0.920 |  |
| 合成历史片 01 | 0.920 |  |

**7. 喜欢一部科幻片。** 先只看科幻，再喜欢第一部：

```powershell
Get-Films $anna '科幻'
```

```powershell
Add-Feedback $anna 'like' 1 'like-1'
```

喜欢的《合成科幻片 10》随即离开列表，后面的一部补上来，仍是十部。它没有丢，仍记在“已喜欢”里：

```powershell
Get-Liked $anna
```

**8. 再看全部电影。** 科幻片排到了前面，但没有刚才喜欢的那一部：

```powershell
Get-Films $anna
```

| 片名 | 分数 | `evidence` |
|---|---|---|
| 合成科幻片 17 | 0.742 | 太空站、星际探索、机器人、科幻、黑白 |
| 合成科幻片 08 | 0.710 | 太空站、末日求生、科幻 |
| 合成科幻片 07 | 0.685 | 星际探索、机器人、科幻 |
| 合成科幻片 21 | 0.682 | 星际探索、末日求生、机器人、科幻 |
| 合成科幻片 13 | 0.662 | 太空站、科幻 |
| 合成科幻片 18 | 0.652 | 星际探索、科幻、黑白 |
| 合成恐怖片 22 | 0.650 | 末日求生 |
| 合成恐怖片 11 | 0.637 | 末日求生 |
| 合成恐怖片 16 | 0.631 | 末日求生 |
| 合成爱情片 11 | 0.617 |  |

**9. 另一位用户不受影响。** 这位喜欢的是历史片：

```powershell
$ben = New-Visitor; Get-Films $ben '历史'; Add-Feedback $ben 'like' 1 'like-1'; Get-Films $ben
```

| 片名 | 分数 | `evidence` |
|---|---|---|
| 合成历史片 01 | 0.773 | 历史、商队、宫廷、王朝更迭 |
| 合成历史片 11 | 0.673 | 历史、商队、宫廷、家国抉择 |
| 合成战争片 04 | 0.657 | 家国抉择 |
| 合成历史片 08 | 0.647 | 历史、王朝更迭 |
| 合成历史片 05 | 0.626 | 历史、家国抉择、王朝更迭 |
| 合成爱情片 11 | 0.617 |  |
| 合成悬疑片 01 | 0.611 |  |
| 合成恐怖片 08 | 0.611 |  |
| 合成战争片 15 | 0.605 |  |
| 合成犯罪片 01 | 0.605 |  |

**10. 几种兴趣并存。** 第一位用户再喜欢一部喜剧和一部恐怖片：

```powershell
Get-Films $anna '喜剧'; Add-Feedback $anna 'like' 1 'like-2'; Get-Films $anna '恐怖'; Add-Feedback $anna 'like' 1 'like-3'; Get-Films $anna
```

| 片名 | 分数 | `evidence` |
|---|---|---|
| 合成恐怖片 11 | 0.765 | 地下室、恐怖、末日求生、民俗、身份之谜 |
| 合成恐怖片 16 | 0.715 | 恐怖、末日求生、民俗、群像、身份之谜 |
| 合成科幻片 17 | 0.713 | 太空站、星际探索、机器人、科幻、黑白 |
| 合成恐怖片 07 | 0.700 | 恐怖、民俗、独立制作、身份之谜 |
| 合成恐怖片 14 | 0.684 | 地下室、恐怖、末日求生、民俗、身份之谜、黑白 |
| 合成恐怖片 08 | 0.683 | 恐怖、民俗、群像、身份之谜 |
| 合成科幻片 08 | 0.679 | 太空站、末日求生、科幻 |
| 合成科幻片 21 | 0.672 | 星际探索、末日求生、机器人、科幻 |
| 合成恐怖片 21 | 0.665 | 恐怖、民俗、身份之谜 |
| 合成喜剧片 24 | 0.627 | 冷幽默、喜剧、小人物逆袭 |

**11. 收藏和看过不是喜欢。** 新用户收藏第一部，再把第二部标为看过：列表只少了看过的那部，顺序不变，`evidence` 仍为空。

```powershell
$carl = New-Visitor; Get-Films $carl; Add-Feedback $carl 'save' 1 'save-1'; Add-Feedback $carl 'watched' 2 'seen-1'
```

## 换频道、撤销与重启

**12. 用聊天切换到动漫。** 主题偏好会带过去，类型和标签不会，所以加分较轻，`evidence` 里只有主题：

```powershell
Send-Prism $anna 'chat' @{ request_id = 'chat-1'; domain = 'movie'; message = '换成动漫'; snapshot_id = $anna.snapshot }
```

| 片名 | 分数 | `evidence` |
|---|---|---|
| 合成喜剧动漫 05 | 0.593 | 家庭和解 |
| 合成历史动漫 04 | 0.539 |  |
| 合成犯罪动漫 06 | 0.539 |  |
| 合成悬疑动漫 03 | 0.535 | 身份之谜 |
| 合成历史动漫 06 | 0.528 |  |
| 合成悬疑动漫 04 | 0.522 |  |
| 合成悬疑动漫 01 | 0.520 | 身份之谜 |
| 合成音乐动漫 02 | 0.505 |  |
| 合成奇幻动漫 05 | 0.493 |  |
| 合成犯罪动漫 05 | 0.487 |  |

**13. 撤销**后两次喜欢，再看电影。那两部作品可以重新被推荐，列表回到第 8 步的样子，分数也相同：

```powershell
Undo-Feedback $anna 'like-3'; Undo-Feedback $anna 'like-2'; Get-Films $anna
```

**14. 重启服务。** 在第二个窗口按 Ctrl+C，再执行一次第 4 步的命令，然后重新请求。偏好还在，列表与上一步相同：

```powershell
Get-Films $anna
```

**15. 在聊天里表示喜欢**，与点按钮的效果相同，说过喜欢的那部也不再出现：

```powershell
Get-Films $anna '音乐'; Send-Prism $anna 'chat' @{ request_id = 'chat-2'; domain = 'movie'; message = '喜欢第一个'; snapshot_id = $anna.snapshot }; Get-Films $anna
```

| 片名 | 分数 | `evidence` |
|---|---|---|
| 合成科幻片 17 | 0.722 | 太空站、星际探索、机器人、科幻、黑白 |
| 合成音乐片 08 | 0.697 | 乐队起落、合唱团、成长试炼、音乐、黑白 |
| 合成音乐片 21 | 0.687 | 乐队起落、合唱团、成长试炼、音乐 |
| 合成音乐片 20 | 0.677 | 合唱团、成长试炼、音乐 |
| 合成音乐片 02 | 0.666 | 乐队起落、成长试炼、音乐、黑白 |
| 合成科幻片 08 | 0.663 | 太空站、末日求生、科幻 |
| 合成科幻片 21 | 0.649 | 星际探索、末日求生、机器人、科幻 |
| 合成科幻片 07 | 0.640 | 星际探索、机器人、科幻、群像 |
| 合成音乐片 11 | 0.624 | 合唱团、成长试炼、音乐、黑白 |
| 合成科幻片 18 | 0.613 | 星际探索、科幻、黑白 |

## 语义候选

**16. 先不导入向量，直接开启。** 在第二个窗口按 Ctrl+C，再执行：

```powershell
$env:PRISM_PERSONALIZATION = 'semantic'; $env:PRISM_EMBEDDING_MODEL = 'synthetic'; $env:PRISM_EMBEDDING_VERSION = '1'; $env:PRISM_EMBEDDING_DIMENSION = '64'; app\.venv\Scripts\python -m uvicorn app.main:app --port 8000 --log-config app/logging.json
```

启动时会警告 `No vectors for synthetic 1 yet, so only labels count`。请求一次：

```powershell
Get-Films $anna
```

列表照常返回，仍按标签排序。第二个窗口的日志里有 `"strategy": "labels", "fallback": "no_vectors"`。

**17. 导入向量。** 不需要重启，下一次请求就会用上：

```powershell
app\.venv\Scripts\python -m app.db import-embeddings build\taste\embeddings.jsonl --model synthetic --model-version 1 --dimension 64 --strict
```

```powershell
Get-Films $anna
```

| 片名 | 分数 | `evidence` |
|---|---|---|
| 合成科幻片 17 | 0.722 | 太空站、星际探索、机器人、科幻、黑白 |
| 合成音乐片 08 | 0.697 | 乐队起落、合唱团、成长试炼、音乐、黑白 |
| 合成音乐片 21 | 0.687 | 乐队起落、合唱团、成长试炼、音乐 |
| 合成音乐片 20 | 0.677 | 合唱团、成长试炼、音乐 |
| 合成音乐片 02 | 0.666 | 乐队起落、成长试炼、音乐、黑白 |
| 合成科幻片 08 | 0.663 | 太空站、末日求生、科幻 |
| 合成科幻片 07 | 0.655 | 星际探索、机器人、科幻、群像 |
| 合成科幻片 21 | 0.649 | 星际探索、末日求生、机器人、科幻 |
| 合成音乐片 11 | 0.624 | 合唱团、成长试炼、音乐、黑白 |
| 合成科幻片 18 | 0.613 | 星际探索、科幻、黑白 |

日志变为 `"strategy": "semantic", "fallback": null`。这些向量是按标签编造的，只能说明流程走得通，不能说明语义检索的效果。

## 查看记录

每份列表由什么排出，记录在数据库里，不在接口中：

```powershell
docker compose -f app/infra/compose.yaml exec db psql -U prism -d prism -c "SELECT state_version, model_version, config_revision FROM recommendation_snapshots ORDER BY ranked_at DESC LIMIT 8"
```

## 收尾

在第二个窗口按 Ctrl+C 停止服务。演示数据只在本地数据库和 `build\` 里，后者已被 Git 忽略。不再需要这些作品时，撤下它们即可停止推荐：

```powershell
app\.venv\Scripts\python -m app.db withdraw --source taste --basis "演示结束"
```
