# Phase 2.7B · 本机大陆译名小样本

本阶段交付代码与离线测试。只读预检通过。尚未下载模型或运行真实推理，没有真实译名质量、耗时或显存结果。此前的[合成试验](phase27a_titles.md)保留独立入口。当前只批准了本机 Ollama 处理指定 Wikidata 快照的小样本，未批准任何外发或全量补译。

## 运行前

在 prism-codex 根目录使用 PowerShell 和 ML 已有的后端兼容环境。需要同级 prism-claude 工作区中的审核程序与许可文件。代码以 ML 自己的解释器、Claude 工作区为当前目录执行只读命令，禁止写入字节码。不会替用户登记许可或触碰应用数据库。

```powershell
$py = '.\ml\.venv\Scripts\python.exe'
$env:PYTHONIOENCODING = 'utf-8'
& $py -B -m ml.title_pilot.local check
```

此命令不接触 Ollama，输出 ready_for_model_check 只表示数据与授权通过。每次 check、start、resume 都先执行以下等价的许可检查。start 与 resume 完成目录校验后在接触 Ollama 前再次检查。非零退出、缺失记录、异常或用途不符即停止。

```powershell
$python = (Resolve-Path $py).Path
$folder = (Resolve-Path '..\prism-claude\data\title-review').Path
Push-Location ..\prism-claude
try {
    & $python -B -E -s -X utf8 -m app.catalog check-model --source wikidata --snapshot wikidata-2026-12-23 --provider ollama --model qwen3.5:9b --folder $folder
    if ($LASTEXITCODE) { throw 'check-model failed' }
} finally { Pop-Location }
```

数据来源固定为 `../prism-claude/data/catalog-5000.jsonl` 和配套 manifest。复用 `checked_input`、v4 目录校验、2.6B 标题与人工修正文件摘要，重建并逐键比对全部展示字段。仅使用 5,000 个获准键，拒绝重复键、错快照、待审或研究用途记录。未读取其余 141 条待审数据。排除已修正作品。

`approved_sample` 对键排序，seed 27 分层抽取并打乱。两次预检得到相同结果。只在内存中重建，漂移时停止。

| 类别 | 部数 | 处理 |
|---|---:|---|
| 中英文俱全 | 100 | 隐藏大陆参考标签，仅在本机离线比对 |
| 仅英文 | 50 | 待人工核查 |
| 双缺失，有其他名称线索 | 50 | 待人工核查 |

锁定内容 SHA-256 为 `1578e9ceeeb9b3ea9096d9950949ff560b199ac50c1525a76e50b5643c9cbfc9`。模型只接收英文名、年份、导演和最多 8 条名称线索。剔除大陆标签来源，盲测时进一步按 NFKC、大小写折叠和忽略空白、隐藏字符、标点的方式匹配答案子串。泄密的英文名导致样本排除，涉及答案的年份或导演置空，相应别名舍弃。样本键、分层、答案、人工修正表和审核记录均不发送。不同写法仍可能提供间接线索。已有大陆标签不等同于独立人工金标准。

## 后续手动安装与首批运行

以下命令本轮未执行。Ollama 已安装，默认模型目录未见指定 9B。仅在决定下载时手动执行 pull。保持 Ollama 本机服务可用，确认列表中存在精确标签。

```powershell
$env:OLLAMA_HOST = '127.0.0.1:11434'
ollama pull qwen3.5:9b
ollama list
```

正式决定试跑后单独执行下列命令。start 首次和重启都只处理前 20 条。若中断可重复执行。相同输出复用，不覆盖差异文件。

```powershell
& $py -B -m ml.title_pilot.local start
```

仅连接 127.0.0.1:11434，拒绝远程模型标识，不支持传入模型名、端点、数据或输出目录。温度 0、上下文 8192、最多 160 个输出 token、关闭思考。记录首个本地模型摘要，逐次复核，版本变化停止。单进程独占本机实验日志 `ml/raw/phase27b/pilot.sqlite3`。不连接正式数据库。每分钟 20 请求、估算输入 100,000 token，滚动 24 小时 200 请求。重试占用额度，必要时暂停后重试，避免另开任务或清空日志。

## 首批人工检查

正常暂停状态为 inspect_first_20。首批候选在 `ml/raw/phase27b/first20.json`，从未执行真实推理时该文件不存在。程序自动调用 Claude 原版 list-titles 检查兼容性，通过后才记录首批文件摘要。以下命令供人工查看，显示的片名及关联信息应留在本机。

```powershell
$first = (Resolve-Path 'ml/raw/phase27b/first20.json').Path
$titles = (Resolve-Path 'ml/raw/phase26b/titles-v1.json').Path
$folder = (Resolve-Path '../prism-claude/data/title-review').Path
$python = (Resolve-Path $py).Path
Push-Location ..\prism-claude
try {
    & $python -B -E -s -X utf8 -m app.catalog list-titles $first --titles $titles --folder $folder
    if ($LASTEXITCODE) { throw 'list-titles failed' }
} finally { Pop-Location }
Get-FileHash -Algorithm SHA256 -LiteralPath $first
```

- [ ] 核对本机来源、模型摘要、快照与首批文件 SHA-256。建议、拒答、非法条目总数应为 20。
- [ ] 逐条检查身份、同名电影、地区差异和无依据的翻译。拒答不计正确，差异留待核查。
- [ ] 核对非法条目未混入候选，盲测答案未进入输入。把所有模型文本仅当作数据。
- [ ] 查看结构化成功率、拒答率、首请求耗时、热运行耗时和显存峰值，决定是否继续。
- [ ] 同意继续后，手动输入已核对的首批文件 SHA-256。此确认仅允许续跑，不批准任何片名。

```powershell
$reviewed = Read-Host '输入首批文件的 64 位 SHA-256'
& $py -B -m ml.title_pilot.local resume --reviewed ($reviewed.Trim().ToLowerInvariant())
```

续跑重新校验许可、来源、模型和检查点。没有已成功生成并通过审核程序校验的首批文件不能直接 resume。确认依赖操作人实际检查，摘要只证明文件一致。中断后使用相同命令。最终文件 `ml/raw/phase27b/candidates.json` 包含首批在内的可审条目，最多 200 条，所有 review_status 均为 pending。请用上述 list-titles 命令替换为最终路径查看。不会自动写入正式片名。

## 指标和兼容性

- 记录到标准输出和本机日志 sessions 表。n、counts、structured_rate、abstention_rate、completed_ms 累计至当前完成条目，包含复用的检查点。结构化成功包括有效建议和有效拒答。两项比例均以处理条数为分母。非法输出不计拒答，invalid_keys 仅供本机核查。
- session_seconds 为本次试跑阶段墙钟时间，包含等额度时间。first_ms 与 warm_p50_ms、warm_p95_ms 仅统计本次新完成请求，首个未必冷启动。GPU 0 的 memory.used 通过 nvidia-smi 在会话开始、约每秒及结束时采样。峰值为整张卡采样最大值，包含其他进程，可能漏掉短峰。工具不可用时为 null。
- 按 Claude 的 Plain 严格校验 1–300 个字符、NFC、标准单空格且无首尾空白，禁用 Cc、Cf、Co、Cs。拒绝静默清洗候选。非法 JSON 或字段分别记为 invalid_json、invalid_schema，仅排除此条。旧检查点读取和导出时也复核。首批全无有效结果时停在 format_failed。
- `tests.ml.check_title_review` 使用实际 Claude 工作区的 Plain 和 TitleReview，隔离临时合成许可。第 4 条含 U+200B 时首批可审 19 条，最终可审 199 条，其中 1 条为正常拒答。测试未触碰真实日志。实际模型响应与真实候选文件仍待后续人工启动验证。
