# 大陆译名的候选审核

更新于 2026-12-23，分支 `feature/agent-backend`。只处理本机文件，**不连数据库、不联网、不调用模型，也没有新的迁移和接口**。

模型给出的译名只是候选。**只有人逐部批准并写明依据的译名**，才会写进一份新的修正文件，再走[原有的片名流程](bilingual-titles.md)：

| 步骤 | 由谁完成 |
|---|---|
| 1. 登记模型用途 | 产品负责人决定，用本页的命令记录 |
| 2. 运行模型，导出候选文件 | 推荐模块 |
| 3. 查看候选，逐部批准或否决 | 审核人，本页的命令 |
| 4. 生成修正文件 | 本页的命令 |
| 5. 重新导出片名并导入 | 推荐模块的 [`ml.bilingual_titles`](../ml/phase26b_titles.md#复现与修正)，然后是 `import-titles` |

前四步不改动正式片名。目前只批准了[本机处理](#已批准的用途)，还没有处理过真实的候选。

## 1. 模型用途的许可

把片名交给模型是单独的用途，分两种：

| 用途 | 提供方 | 含义 |
|---|---|---|
| `local_inference` | `ollama` | 片名只在这台电脑上处理 |
| `external_llm` | `gemini` | 片名发送给外部服务 |

- **没有登记就是不允许。** 两种用途互不包含，也不能从[来源许可](source-permissions.md)的六种用途推出。允许 `store`、`display` 甚至 `redistribute`，都不等于可以交给模型。
- 每个决定只对**一个来源、一个快照和一个提供方**有效。换了快照要重新决定。
- 表里没有的提供方一律拒绝。增加一个要改代码，同时说明它属于哪种用途。
- 以 `cloud` 结尾的 Ollama 模型实际在它的服务器上运行，不算本机处理，即使登记了 `local_inference` 也拒绝。

### 已批准的用途

2026-12-23，产品负责人批准用**本机 Ollama** 处理快照 `wikidata-2026-12-23` 的真实片名（`local_inference`）。

- **`external_llm` 没有批准**，片名不能发给 Gemini 或其他外部服务。
- 批准不包括全量补译。本轮约定的小样本最多 200 部，也不包括把候选写入正式片名。
- 已登记在开发用的电脑上，`prism-claude` 目录的 `data\title-review\model-use.jsonl`，不提交。在别的目录运行 `check-model` 时，用 `--folder` 指向那里，否则结果是不允许。

### 登记与检查

以下是登记的格式，**要先有产品负责人的决定，不要直接执行**：

```powershell
app\.venv\Scripts\python -m app.catalog allow-model --source wikidata --snapshot wikidata-2026-12-23 --provider ollama --use local_inference --basis "依据" --decided-by "产品负责人"
```

收回：

```powershell
app\.venv\Scripts\python -m app.catalog deny-model --source wikidata --snapshot wikidata-2026-12-23 --provider ollama --use local_inference --basis "依据" --decided-by "产品负责人"
```

运行模型之前先问一次，可以时退出码为 0，不可以时为 1 并说明原因：

```powershell
app\.venv\Scripts\python -m app.catalog check-model --source wikidata --snapshot wikidata-2026-12-23 --provider ollama --model qwen3.5:9b
```

以最新的决定为准，以前的保留。`allow-model` 可以加 `--valid-until`，写最后有效的一天（UTC）。

**为什么不放进数据库的许可表**：那张表用约束限定了六种用途，增加一种就要升级数据库，而模型只在离线时运行，服务用不到它。以后服务若要调用模型，再用新的迁移加进去。

> **更正（2026-12-31）**：从 Phase 5 起服务也会用到模型。现在它把片库的片名交给模型之前，会按来源、快照、提供方和模型名逐个查这种登记，没有获准的片名不交，来源已经不能展示的也不交。**服务还没有设置去读哪个登记文件，所以片库的片名目前一律不交给模型**，上面为译名审核批准的内容也不会被它使用。年份、标签和时长没有对应的登记种类，所以介绍片库作品的回答都用模板写。要放开需要另外决定，见[最小方案](permission-enforcement-plan.md#模型用途)。

## 2. 候选文件

一份 UTF-8 的 JSON 文件，以下是自编的例子：

```json
{
  "schema_version": 1,
  "source": "wikidata",
  "snapshot": "synthetic-prism27",
  "candidate_provider": "ollama",
  "model": "qwen3.5:9b",
  "model_version": "fixture-only",
  "prompt_version": "v1",
  "items": [
    {"item_key": "movie:wikidata:Q900001", "candidate": "虹彩时刻表", "decision": "suggest", "review_status": "pending"},
    {"item_key": "movie:wikidata:Q900002", "candidate": null, "decision": "abstain", "review_status": "pending"}
  ]
}
```

| 检查 | 要求 |
|---|---|
| 字段 | 只能有这些，一个也不能少，不能重复 |
| `source`、`snapshot` | 电影目录的来源和快照，必须与片名文件相同。模型的提供方写在 `candidate_provider` |
| `model_version`、`prompt_version` | 确切的版本，不能写 `latest` 之类会变的名称 |
| `items` | 1 至 200 部，不能重复，都必须在**已审核的目录**里，可以只是其中一部分 |
| `candidate` | 1 至 300 个字符，已经是 NFC，没有多余的空白、控制字符和看不见的字符。`abstain` 时必须是 `null` |
| `review_status` | 只能是 `pending`。**文件不能自称已经批准** |

任何一项不合格，整份拒绝，提示里不重复候选的内容。

快照以 `synthetic` 开头，或模型版本含有 `fixture`，都是自编数据，**命令行一律拒绝**，只有隔离测试能使用。反过来，测试也不接受真实快照。

## 3. 审核

`--titles` 是最近一次[导入的片名文件](bilingual-titles.md#导入)，用来核对作品范围，并显示英文名和已有的译名。

```powershell
app\.venv\Scripts\python -m app.catalog list-titles 候选.json --titles ..\prism-codex\ml\raw\phase26b\titles-v1.json
```

每部电影显示英文名、候选译名、状态和 Wikidata 链接。加 `--status pending` 只看还没决定的。

| 状态 | 含义 |
|---|---|
| `pending` | 有候选，还没有人决定 |
| `abstained` | 模型没有给出译名 |
| `approved`、`rejected` | 已批准、已否决 |

一次只能决定一部，没有批量批准：

```powershell
app\.venv\Scripts\python -m app.catalog approve-title 候选.json --titles ..\prism-codex\ml\raw\phase26b\titles-v1.json --item movie:wikidata:Q900001 --title "译名" --basis "在哪里核对过" --decided-by "译名审核人"
```

```powershell
app\.venv\Scripts\python -m app.catalog reject-title 候选.json --titles ..\prism-codex\ml\raw\phase26b\titles-v1.json --item movie:wikidata:Q900001 --basis "为什么不用" --decided-by "译名审核人"
```

- **批准时要写出完整的译名**，与候选相同也要写，这样记录的就是审核人看到的内容。写了别的译名就按人工译名记录，模型没有给出译名时也可以这样补上。
- **已有大陆译名的电影不能批准**，候选不会替换已有的译名。
- 同一部电影来自不同模型的候选分别记录，但只能批准同一个译名。
- 批准需要有效的模型用途许可，否决不需要。
- 要改变决定，加 `--revise`。以前的决定保留。

**重复出现的候选会被认出来**：来源、快照、提供方、模型、版本、模板版本、作品和译名都相同，就是同一条候选，沿用以前的决定。任何一项不同都算新候选，要重新审核。

## 4. 生成修正文件

```powershell
app\.venv\Scripts\python -m app.catalog export-titles data\title-review\corrections-2.json --titles ..\prism-codex\ml\raw\phase26b\titles-v1.json --corrections ..\prism-codex\ml\raw\phase26b\corrections.json
```

输出是 `ml.bilingual_titles --overrides` 读取的格式，包含**以前的修正和新批准的译名**。推荐模块一次只读一份修正文件，漏掉以前的就会丢失人工成果，所以必须写明 `--corrections`，确实没有时写 `--no-corrections`。

| 情况 | 结果 |
|---|---|
| 以前的修正 | 译名和依据原样保留 |
| 没有批准任何译名 | 拒绝，不写文件 |
| 批准的译名都已在以前的修正里 | 不写文件，`written` 为 `false` |
| 批准的译名与目录、以前的修正或另一次批准不同 | 整份拒绝，由人决定哪个正确 |
| 以前的修正里有后来被撤回的批准 | 整份拒绝，先从那份文件的副本里删掉它 |
| 新译名的模型用途已被收回 | 整份拒绝。已经在修正文件里的不受影响 |
| 电影已不在目录里 | 跳过，计入 `not_in_catalogue`，退出码为 1 |
| 输出文件已经存在 | 拒绝，从不覆盖 |

然后把新文件复制到推荐模块的 `ml\raw` 目录，按[它的说明](../ml/phase26b_titles.md#复现与修正)导出新的片名文件，再用 `import-titles` 写入。要撤销，用以前的修正文件重新导出并导入。

## 本机文件

默认在 `data\title-review`，可以用 `--folder` 更换。**含有真实片名，不能提交。** 登记、审核和导出都会先问 Git，不在忽略目录里就拒绝写入。

| 文件 | 内容 |
|---|---|
| `model-use.jsonl` | 模型用途的每次决定 |
| `reviews.jsonl` | 每次审核一行：候选的来源、提供方、模型及版本、模板版本、候选译名、批准的译名、译名出自模型还是人、依据、职责和时间 |

两份文件只追加，请一起备份。有一行读不出来就全部停用，因为那一行可能正好是收回的决定。

## 验证

- 自编数据的测试在 `tests/integration/test_title_review.py`。从候选到页面查询的全过程在 `tests/integration/postgres/test_pg_title_review.py`：批准之前，数据库的所有内容不变；导入之后只有片名表变化，推荐列表不变。
- 2026-12-23 用真实的 5,000 部片名文件和**自编的候选**试过一遍，许可和记录写在临时目录，用后已删除。200 条候选列出用时不到 2 秒，伪造的键和待复核的 141 部都被拒绝，以前的 1 条修正原样保留，结果能被推荐模块读取。

**没有验证**：真实模型的输出，以及任何译名是否正确。

## 已知限制

- 程序不能判断做决定的是不是人，也不能判断依据是否属实。
- 候选文件不含运行时间，程序无法知道许可是在运行之前还是之后登记的。要在运行模型之前用 `check-model` 检查。
- 是否真的在本机运行，只能从提供方和模型名判断。连接地址由推荐模块的程序固定。
- 程序不能识别繁体或港台译名，由审核人判断。
- 一次只由一个人操作，同时写入没有保护。
- 每份候选最多 200 部，是本轮约定的上限，扩大要先批准。
