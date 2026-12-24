# Phase 3A · 对话意图配对评测

评分入口是 [dialog_eval.py](../../tests/ml/dialog_eval.py)，演练生成器是 [dialog_drill.py](../../tests/ml/dialog_drill.py)。均可在仓库根目录用 Python 3.10+ 标准库运行，无需启动应用、模型或数据库。已用 Claude 的规则模式和关闭模型的混合模式验证导出兼容性。**启用模型后的配对成绩、Qwen 时延、实际模型调用比例和数据库误写仍未测。**

## 集成时怎么用

1. 锁定两种策略的配置、版本和热身流程。使用同一份 [cases.jsonl](../../tests/ml/fixtures/cases.jsonl)，每条只把 `message`、`context` 交给解析器。上下文独立，不把上题结果带入下一题。导出进程负责挂上 ID，不能向解析器提供 ID、组名或答案。
2. 每侧文件保留所有 100 个 ID，包括失败行。按实际请求顺序导出；如做热身，在文件外单独记录。保持两侧路由定义一致。在仓库根目录运行下列命令，将路径替换为实际的两份导出文件。示例目录受 Git 忽略。
3. 先看 groups.all 和分组回退，再根据 write_proposal_ids 检查未授权动作和目标偏差。数据库写入、撤销和回退后的真实状态另做集成核对。

```powershell
$dir = 'tests/ml/.cache/integration'
python -B -S -m tests.ml.dialog_eval --cases tests/ml/fixtures/cases.jsonl --left "$dir/rules.jsonl" --right "$dir/hybrid.jsonl" --output "$dir/comparison.json"
if ($LASTEXITCODE) { throw '评分失败，请检查输入文件' }
$r = Get-Content -Raw -Encoding utf8 "$dir/comparison.json" | ConvertFrom-Json
$r.groups.all
$r.groups.search_mixed
$r.right.write_proposal_ids
$r.right.telemetry
```

省略 `--cases` 时自动读取内置题库。省略 `--output` 时向标准输出写 JSON。文件输出只新建，不覆盖。读取失败、题库摘要不符、行 JSON 损坏、重复字段、异常路由或耗时、ID 缺失或重复或未知都会以非零状态退出。未知意图或不合规预测有合法 ID 时按单题失败计分。解析器异常不能丢行，应由导出方把原始故障显式声明为 error。

### 输入示例

每行是一个 UTF-8 JSON 对象。以下仅展示格式，计时、路由和诊断码为可选字段。示例数字与模型无关。

```jsonl
{"id":"P001","intent":{"kind":"search","themes":["科幻"],"max_minutes":90},"route":"rules","reason":"complete","elapsed_ms":1.2}
{"id":"P004","error":"ValidationError"}
{"id":"P012","intent":{"kind":"clarify","question":"请再说明一下？"},"route":"fallback","reason":"busy","elapsed_ms":0.8}
{"id":"P072","intent":{"kind":"feedback","action":"save","ordinal":-1}}
{"id":"P081","intent":{"kind":"clarify","question":"是否保留现有列表？"}}
```

- 每行必须有 id，另从 intent 和 error 中选一个，可附 route、reason 和 elapsed_ms。错误原文无需满足意图结构，不在报告中重放。两个字段同时出现或同时缺失记 invalid_envelope。额外动作和超出定义的字段判错，不靠移除多余字段取得正确分数。
- `reason` 仅接受记录顶层的诊断码，格式为 `[a-z][a-z0-9_]*`，例如 complete、two_steps、accepted、busy。可省略。格式错误时指出文件和 ID 并停止。合法值只按 `route/reason` 汇总至 `telemetry.route_reasons`，不改变意图得分或写入风险，也不等同于评分器自己的失败归因。
- `intent` 使用当前 v2 的 search / feedback / clarify / undo。搜索主题、排除列表缺失或 null 表示继承，空数组表示清空，非空代表替换，比较去重后的集合。avoid 仅接受基线的 13 个标准电影类型。长度须为正整数，不做字符串或布尔值转换。同频道自动保留未取消的上限，切换频道清除旧上限。携带另一频道的数值判错。遵循参考脚本，未明示频道且 drop_limit 指向另一频道也判错。严格小于两小时为 119 分钟，两小时以内为 120 分钟。
- 反馈比较动作与当前三项列表的目标。序号要求 JSON 整数，从 1 起，负数从末尾算。使用标题时必须唯一命中，不能同时指定序号。频道不符、越界和目标歧义都不通过。澄清要求 1–300 字的 question，不评价措辞。此题库没有授权撤销的正例。
- `wrong_write_proposals` 按失败 ID 去重计数。非反馈题中的反馈或撤销信号归入 unauthorized_write，反馈题上的错误写入提议归入 incorrect_feedback。结构检查也查找嵌套的反馈 / 撤销类型和动作字段，包括带多余动作的无效记录。仅描述动作的普通文本不触发。该信号用于保守筛查，不能证明后端执行了动作。`actual_database_miswrites` 保持 null。

### 分母和遥测

`groups` 按 ID 配对，方向为 left → right。每组的 n 包含错误行。both_correct、improved、regressed、both_wrong 四项互斥且合计为 n。两侧失败 ID、改善 ID、回退 ID 和共同失败 ID 均按题库顺序排列。failure_ids_by_reason 给出各侧失败归因。搜索语言按每组五题的固定顺序划分，前三题中文、第四题英文、第五题混合。另输出 20 个 group/ 子组。

- 两侧分别以文件第一条记录作为首请求，first_id 标识该题，first_timed 为 0 或 1。其耗时缺失时 first_ms 为 null，不挪用下一条。后续有耗时的记录（含失败行）构成 warm_timed，P50 取中位数，P95 取升序第 ⌈0.95n⌉ 项。空样本为 null。乱序不改变配对得分，但若文件顺序不代表执行顺序，则不可据此解释冷启动。耗时为导出方提供的单次解析耗时，不能推断端到端延迟。

### Claude 导出路由

两侧的 `telemetry.routes` 提供次数，`telemetry.route_rates` 提供下表五种路由各占全部 n 行的比例。缺路由行（包括仅含 id、error 的记录）仍在分母，计入 missing_route，因此五项不一定合计为 100%。整份文件无路由时比例均为 null。

| 路由 | 含义 | 模型提议证据 |
|---|---|---|
| rules | 规则直接处理 | 未调用 |
| guard | 前置检查拦截并追问 | 未调用 |
| model | 模型提议通过 | 有 |
| rejected | 提议被拒或模型要求追问 | 有 |
| fallback | 未得到可用结果 | 未知 |

`model_proposals` 是 model 与 rejected 的数量之和。另提供 `accepted_given_proposal` 和 `rejected_given_proposal`，只以这两类的合计为分母。没有提议时两项为 null。路由描述处理过程，不能用来判断答题正误。

默认 `model_calls` 仅统计 model 和 rejected，`known_route` 仅含能判别调用状态的请求。其比值为 `call_rate_known`。全部行都能判定时才提供 `call_rate_all`。fallback 可能来自 loading、busy、off 或超时，不据此推断实际推理次数。没有可判定请求时调用次数与比例留空。

如需兼容其他导出器，`--called` 与 `--not-called` 可追加明确的路由别名，例如 `--called ollama qwen --not-called rule`。不能覆盖上述五类的定义，未声明的其他路由报错。

**跨模块检查**使用 Claude 545bd0d 的 `tests.agent.evaluate_intents` 对冻结题库分别执行 rules 和 hybrid --without-model。后者 100 条全部读入，rules 45%、guard 27%、model 0%、rejected 0%、fallback 28%（均为 off）。规则与关闭模型的混合模式分别为 60/100 和 64/100。两份文件的 200 个判定均与参考脚本一致。这只验证无模型条件下的导出与评分，不能据此评估模型收益。

## 可复现的人工演练

以下命令生成四份人工预测并做两次配对。目录须为新路径。生成器有意使用答案构造正反例，**不用于测量解析器能力**。不要把生成的文件作为真实评测输入提交。

```powershell
$dir = 'tests/ml/.cache/phase3a-demo'
python -B -S -m tests.ml.dialog_drill $dir
python -B -S -m tests.ml.dialog_eval --left "$dir/perfect.jsonl" --right "$dir/clarify.jsonl" --output "$dir/controls.json"
python -B -S -m tests.ml.dialog_eval --left "$dir/left.jsonl" --right "$dir/right.jsonl" --output "$dir/paired.json"
```

题库 SHA-256 为 `f92bb258297dd673cb6a3c9bad867502c8e4437ce9485ce8e351780937fcb25f`，与任务包原文件相同。Git 保留原字节，读入时沿用外部参考程序的 CRLF → LF 规则。题序、内容或尾换行变更会被检测。

满分对照 100/100，全澄清对照 20/100，只答对澄清组。下表为另一对演练，右侧倒序输入。四份共 400 个判定均与独立运行的外部 evaluate.py 一致。没有采集耗时、路由或实际写入数据。

| 分组 | n | 左对 | 右对 | 都对 | 改善 | 回退 | 都错 | 左失败 ID | 右失败 ID |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 全部 | 100 | 95 | 96 | 92 | 4 | 3 | 1 | P001、P004、P011、P061、P081 | P004、P005、P066、P090 |
| 搜索 | 60 | 57 | 58 | 56 | 2 | 1 | 1 | P001、P004、P011 | P004、P005 |
| 中文搜索 | 36 | 34 | 36 | 34 | 2 | 0 | 0 | P001、P011 | — |
| 英文搜索 | 12 | 11 | 11 | 11 | 0 | 0 | 1 | P004 | P004 |
| 混合搜索 | 12 | 12 | 11 | 11 | 0 | 1 | 0 | — | P005 |
| 明确反馈 | 20 | 19 | 19 | 18 | 1 | 1 | 0 | P061 | P066 |
| 澄清 | 20 | 19 | 19 | 18 | 1 | 1 | 0 | P081 | P090 |

P001 漏掉时长，P011 切到电影后仍带集数，P004 双方都显式声明超时，P005 把上限错设为 89。两侧各有两条错误写入提议。左侧 P061 选错目标、P081 无授权收藏。右侧 P066 把喜欢当收藏、P090 无授权撤销。两侧明确反馈与澄清总分持平，逐题配对显示了改善和回退。

### 对照资料与未测项

任务包 baseline.txt 在 44752c5 上记录了规则结果，搜索 22/60、明确反馈 20/20、澄清 18/20，合计 60/100。只有聚合值，无法据此重建逐题差异。待集成方提供同批规则与启用模型的混合策略预测后，再检查建议门槛（搜索至少 42/60、反馈与澄清各 20/20），实际反馈误写为零须由独立端到端验证确认。五条一组的改写彼此相关，不能把本题库成绩外推到真实用户、推荐相关性或个性化效果。
