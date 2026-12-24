# Agent 与 API · 进展

更新于 2026-12-24，分支 `feature/agent-backend`。

Phase 2.4 的第 1、2、4 步已完成：来源许可登记、展示资料表和 [Wikidata 取数命令](wikidata-acquisition.md)。**没有登记过的来源不能导入、审核或导出。** 取数命令经批准[试取过 5 部电影](wikidata-acquisition.md#五部试取)，据此修正后又[取了 500 部](wikidata-acquisition.md#试运行结果)和[首批 5,000 部](catalog-5000-plan.md#取数结果)。真实数据只在本机，没有提交到仓库，只在临时数据库里[演练过一次导入](#用真实的-5000-部演练)。[导入方案](wikidata-import-plan.md)已写好并演练过，正式导入尚未执行。

对话助手能听懂首批的 13 个电影类型，也能[排除类型](movie-genres.md)，例如“不要恐怖片”。接口和动漫的行为没有变化。**升级要先执行迁移 `0007`。**

**以上内容已于 2026-12-23 合并到 `main`（`4270ee5`）**，推荐模块的 Wikidata 转换程序、签核过的词表和前端的 13 个电影类型也都在里面。没有部署。[输入与输出格式](wikidata-adapter-handoff.md)已按试取的发现更新。

用户喜欢的作品可以影响之后的推荐，**默认关闭**，由 `PRISM_PERSONALIZATION` 开启。关闭时推荐结果、版本记录和日志都与以前相同。四个 v2 接口的格式不变，`contracts/flow.json` 的六步响应在内存和 PostgreSQL 上都逐字一致，开启后也一致。真实 Gemini 尚未接入，**Docker Compose 环境尚未实际启动过**，原因见[测试结果](#测试结果)。

## Phase 3A：混合解析和澄清

用法、流程、日志和限制见 [hybrid-intents.md](hybrid-intents.md)。**默认仍是 `rules`，但它与 `main` 不再相同：误写反馈和漏掉条件的搜索现在会追问（见下）。没有修改 v2 接口、`contracts/`、推荐算法、数据库和依赖。** 没有合并和部署。

- **`PRISM_INTENT_MODE=hybrid`**：规则读懂的反馈、撤销和搜索照旧直接执行，没有完全读懂的搜索才问本机 Ollama 的 `qwen3.5:9b`。地址和模型固定，拒绝远程模型和重定向，不下载。
- **模型只提议搜索或追问**，主题、引用的原话、频道、单位、数字、否定和上下限都由程序核对，不符就追问，会话不变。
- **不能筛选的要求会说明，默认的 `rules` 模式也一样**：年份、评分、国家、导演、演员、最低片长等。以前“国产科幻电影”会只按科幻搜索，现在会说明不能按国家筛选，会话不变。“不限年份”这类取消限制照常搜索。
- **一句话里既有反馈又有新的搜索要求时，请用户分两步说**，两种模式都不会只做一半。用空格、`~` 或 `and` 代替逗号时也一样。
- **引号、模板、转述、假设和英文否定都不会写入反馈，默认的 `rules` 模式也一样。** 后者由产品负责人在 2026-12-24 决定，两种模式共用 `app/agent/doubt.py`。以前会执行的 `he said 收藏第二部`、`“收藏第二部”` 和加引号的 `“撤销”` 现在会追问，[代价见说明](hybrid-intents.md#默认的-rules-模式)。
- **总超时和并发可以配置**，等待期间没有锁和数据库事务。模型不可用时只执行完整确定的规则结果，否则追问。
- **离线评测入口** `python -m tests.agent.evaluate_intents`，支持 `rules` 和 `hybrid`。

**正式 100 条**由集成负责人的 `run_comparison.py` 运行，成绩以它生成的 `summary.json` 为准，单独一种模式的命令见[离线评测](hybrid-intents.md#离线评测)。开发时没有打开过题目和参考答案，也没有根据成绩调整规则或提示词。

**默认模式还有的问题**：[不认识的描述仍会被忽略](hybrid-intents.md#默认的-rules-模式)，例如“节奏快的科幻电影”只看科幻。**两种模式的行为都变了，以前的评测成绩需要重跑。**

**没有验证**：正式题目的成绩，真实用户的说法，这次修复之后的真实模型回答（发给模型的内容没有改动），与真实前端联调，其他显卡上的速度，多人同时使用模型。

**怎样验证的**（命令见[运行](#运行)，数字见[测试结果](#测试结果)）：

- 模型部分全部用假 Ollama 测试，包括重定向、远程模型、缺少模型、未加载、超时、逐字节的慢回答、超大和格式错误的回答、多余或重复的字段。普通测试不调用真实模型。
- 现有的整套 API 测试在混合模式下也运行，模型设为不可用：`$env:PRISM_TEST_INTENT_MODE = 'hybrid'`。
- `rules` 模式与 `origin/main`（`44752c5`）逐条比较：测试里出现的文字，加上 6 条反馈和撤销放进 71 种中英文说法，共 5,658 条，每条三种上下文。**仍然执行、但结果不同的只有一条**：“想看 12 集以内的心理博弈番”以前因为数字旁边的空格漏掉了 12 集，现在能读到。其余变化都是从执行变成追问（搜索 19 条、反馈 157 条、撤销 26 条，后两类大多来自上述说法），或追问的文字变得更具体（274 条）。
- 720 种“反馈加搜索”的写法（10 种句子、36 种分隔、两种频道），没有一种只执行一半。
- 新的 API 测试在两种模式下比较整个会话、反馈记录和引擎调用次数，追问前后完全相同，然后分两步说都能执行。
- 逐处改坏误写检查 17 处，改坏这次共用的检查 38 处。后者有 7 处起初没有测试能发现，补充后都能发现。
- **长数字不再从每一位重新匹配**：集成负责人提供的 `long-number.patch`，只改 `lexicon.py` 的 `NUM`。“换成电影，”加近 1,000 位数字的消息，在本机由约 0.45 秒降到 0.05 秒，一秒的测试限制没有放宽。连续近 1,000 个中文数字仍要约 0.45 秒，补丁没有涉及。改动前后逐条比较了测试里的 5,830 条文字和 35,859 条自动生成的数字说法，两种模式的结果全部相同。
- 在 PostgreSQL 上从假 Ollama 一侧观察，等待期间没有连接和事务。等待中另一个请求先写入时，迟到的回答返回 409。
- 逐处改坏新代码 167 处，补充测试后除一处多余的参数（已删除）外都能发现。
- 用真实的本机模型按[文档](hybrid-intents.md#启用和关闭)启动过一次，使用内存存储和自带的示例作品，走完了从番剧换到电影、假设的说法、年份限制、收藏和撤销，结果与预期一致。

## Phase 2.7A：译名候选的离线审核

格式、命令和规则见 [title-review.md](title-review.md)。**没有新的迁移和接口，推荐、双语查询和用户数据都没有改动。** 没有调用模型，没有产生费用，没有碰正在使用的数据库。还没有合并和部署。

- **候选只是候选**：严格检查候选文件，只接受 `pending`。候选文件不能当作片名文件或修正文件导入。
- **逐部审核**：`python -m app.catalog` 新增 `list-titles`、`approve-title`、`reject-title` 和 `export-titles`。每次决定记录模型、版本、模板版本、译名出自模型还是人、依据和职责。
- **只生成新的修正文件**，格式与推荐模块的 `corrections` 相同，保留以前的人工修正，从不覆盖文件。译名有矛盾时整份拒绝。
- **模型用途单独登记**：本机处理和外部服务是两种用途，默认都不允许，与数据库里的 `store`、`display` 等六种许可互不相通。`check-model` 供推荐模块在运行模型之前检查。2026-12-23，产品负责人[批准了本机 Ollama 处理真实片名](title-review.md#已批准的用途)，已在本机登记。**外部服务没有批准。**
- **真实数据不会误提交**：输出位置不被 Git 忽略时拒绝写入。自编样例只有隔离测试能使用。

**请契约负责人处理**：核对过 `main`（`5c9a279`），`contracts/` 里仍然没有 Phase 2.6B 的查询接口。上一轮的 `contract.patch` 可以直接应用到这个版本。

**请推荐模块处理**：运行真实片名之前先执行 `check-model`，退出码不是 0 就不运行。导出时按 `review-sample.json` 的格式，译名先统一为 NFC 并合并空白，`model_version` 写模型摘要。

**没有验证**：真实模型的输出，译名是否正确，推荐模块的导出程序（还没有交付）。

## Phase 2.6B：电影的中英文片名

格式、接口、许可和回滚见 [bilingual-titles.md](bilingual-titles.md)。**推荐算法、四个 v2 接口、`contracts/` 和用户数据都没有改动。** 已合并到 `main`（`74e0f0d`），没有部署。

- **独立的导入** `python -m app.db import-titles`：一份文件要么全部写入，要么都不写。作品范围必须与该快照当前审核通过的电影完全一致，来源要有 `store` 和 `display`。可以重复执行，`remove-titles` 按来源删除。
- **独立的查询** `POST /api/v2/presentations/lookup`：一次 1 至 50 部，只读一次片名，不涉及会话。每次都重新核对审核状态和许可，收回后立即不再返回。
- **慢查询不影响推荐**：限制同时处理的数量和每条语句的时间，超出返回 503，前端沿用旧卡片。
- **新迁移 `0007`** 只加一张表。新版本在 `0006` 的数据库上也能启动，只有片名查询返回 503，这是与以前不同的地方。
- **海报只预留字段**，`poster_url` 总是 `null`。没有申请密钥、请求第三方或登记图片许可。[接入前要做的事](bilingual-titles.md#海报与以后接入-tmdb)已写明。
- **用真实的 5,000 部验证过**，在单独的临时数据库里，用后已删除。双语 814、仅大陆 186、仅英文 3,726、都没有 274，与推荐模块 `8f8ed6b` 交接的数字相同。待复核的 141 部都不返回。升级和回滚前后，会话、喜欢和列表都没有变化。

**请契约负责人处理**：这个接口已按 Phase 2.6B 的约定实现，但[文字还没有写入契约](bilingual-titles.md#待并入契约的文字)。

**没有验证**：与真实前端页面联调，译名是否正确。前端 `13ca264` 只读了它的请求代码，路径、分批和失败处理与接口一致。

## Phase 2.5B：接入结构化排序

接入方式、真实目录上的比较和延迟见 [structured-ranking.md](structured-ranking.md)，本机启动步骤见 [local-real-catalog.md](local-real-catalog.md)。**默认仍是 `off`，没有修改算法权重和 v2 契约，没有新模型、缓存和迁移。** 已合并到 `main`，没有部署。

- **两个新取值** `PRISM_PERSONALIZATION=structured` 和 `structured_mmr`。电影用推荐模块的结构化排序，没有可用的偏好时用冷启动，动漫仍用 `labels`。原有的四种取值结果不变，用 3,500 个随机请求与改动前逐项比较过。
- **后端没有复制公式**，结果与推荐模块的 `recommend_movies` 逐项相同，有测试检查。
- **硬约束、系列去重、看过、跳过、隐藏喜欢、撤销、重启和重算**都在 PostgreSQL 上测试过。
- **真实的 5,000 部电影**，独立的临时数据库，只登记 `store` 和 `display`，没有导入待复核的 141 部，用后已删除。18 项检查全部通过。同分的问题解决了，MMR 让多兴趣用户的每种兴趣都出现。
- **低并发延迟达标**：1 人连续请求、5 人平均隔 2 秒，P95 都不超过约 130 毫秒，目标是 300 毫秒。
- **比较工具**增加两项检查、四个字段、两种多兴趣用户和 `--existing`。
- **联调说明**已从头试做一遍，包括没有 Docker 时怎样启动 PostgreSQL，并在浏览器里操作过真实的前端。

**请推荐模块看**（没有在后端处理）：

- 喜欢恋爱加战争的用户，前 10 部只有 62% 到 68% 符合兴趣，因为占目录一半的“剧情”也算相同。
- 前 10 部里约三分之一出自喜欢过的导演，MMR 没有减少它。
- 冷启动约需 50 毫秒，是新用户最主要的耗时。

**请产品负责人看**：接入时的[几处选择](structured-ranking.md#决定之外的细节)，决定里没有写明。

## Phase 2.5A：可更换的排序策略与比较工具

说明、接口和结果见 [ranking-strategies.md](ranking-strategies.md)。**没有增加推荐算法，没有修改权重和 v2 契约，默认仍是 `off`。** 只用了自编数据和临时数据库。已合并到 `main`，没有部署。

- **排序策略可以单独更换**：策略只提供分数和可选的重排。隐藏、条件、撤销、快照和稳定排序检查仍由原来的代码负责。`labels` 和 `semantic` 成为其中两个策略，结果与之前逐项相同。
- **重排多了一道检查**：不能放进候选以外的作品、重复或改动理由。推荐模块在重排之后不再核对条件，所以由后端来查。
- **换过策略以后，以前的快照仍能重算**：每份快照用当时的策略和版本，`app/personalization/replay.py` 会逐份核对。
- **比较工具** `python -m app.personalization_validation`：把上一轮真实目录上的检查固定下来，16 项检查加上可以比较的指标，输出一份 JSON。几个策略面对同样的用户和喜欢。
- **耗时补齐**：新增 `rerank_ms`，各个字段包含什么已写明。日志仍不含任何作品、标签和会话。
- **顺带修正了压力测试的计数**：服务日志和客户端原来用两种时钟判断从何时开始计数，机器很忙时会差出一次请求，使测试偶尔失败。现在用同一种。不影响以前报告的耗时。

### 新用户改用冷启动

2026-12-23，产品负责人决定：没有喜欢记录的用户改用推荐模块已合并的 `ColdStart`。

- **新取值** `PRISM_PERSONALIZATION=labels_cold_start`。默认仍是 `off`，已有的三种取值都没有变，要换回去只需改配置。
- **效果**：首页 10 部的类型从 6 种增加到 12 种（5,000 部自编电影）。所有新用户看到的仍是同一份列表。
- **代价**：新用户的引擎耗时从约 7 毫秒增加到约 50 毫秒。1 个进程、30 人平均隔 2 秒时 P95 约 400 毫秒，超过 300 毫秒的目标。详见[结果](ranking-strategies.md#冷启动的结果)。
- **只在候选都没有质量分时生效**，见[规则](personalization.md#冷启动)。

推荐模块的结构化排序当时还没有合并，后来在 [Phase 2.5B](#phase-25b接入结构化排序) 接入。

## Phase 2.4：许可登记与展示资料

用法、格式和规则见 [source-permissions.md](source-permissions.md)。这是[真实电影目录步骤](movie-catalog-integration.md#六phase-24-的步骤)中不需要联网的前两步。

- **许可登记**：每个来源的六种用途（存储、展示、生成向量、再分发、训练、图片）分别由人决定，写明依据、条款和职责。没有决定就是不允许。以前的决定保留，不能修改。
- **先查登记再写入**：导入、审核、导出文本、导入向量和导入展示资料都在同一事务里先查。改为不允许会等正在进行的写入结束，之后的一律拒绝。
- **不假装满足条件**：需要按期删除或显示声明的许可可以登记，但在做好这两项之前仍被拒绝。
- **已有内容不自动删除**：`python -m app.db permissions` 列出哪些内容在用而没有许可，由人决定撤下还是删除。
- **展示资料**：原名、原始语言和年份单独存放，每个来源一行，一条命令删除一个来源的全部资料。推荐、文本和向量都不读它，也还没有接口返回它。
- **新迁移 `0005`**：只加两张表，不改动已有内容。

**需要评审的行为变化**：

- 升级后要先执行迁移 `0005`，否则服务和命令都拒绝启动。已审核的作品照常推荐。
- **再次导入、审核、导出或导入向量之前，要先用 `allow` 登记来源**，自编数据也一样。各演示文档已加上这条命令，`seed` 会自己登记那三部示例作品。
- 登记表里没有任何真实来源。**Wikidata 的各项许可要由产品负责人决定后登记**，程序没有预填。

## Phase 2.4D 收尾：与正式转换流程对齐

对照推荐模块的 `d597eb1` 和随后的 `10490bb`（只读检查，当时还没有合并）。**没有登记真实来源的许可，没有导入真实电影，没有改动现有数据库，没有联网取数。**

- **导入方案改用 `ml.catalog_5000 convert` 和第 4 版词表**，不再用 `ml.ingest` 和第 2 版。第 4 版在 `10490bb`，记录为产品负责人批准了全部 13 项。
- **惊悚已由推荐模块支持**，与对话助手的写法一致。后端没有另外实现转换。
- **新命令** `python -m app.catalog verify-converted`：从推荐模块的输出目录直接读取，核对两份文件的摘要、词表版本和签核、与取数文件是否一一对应、有没有混进待复核的电影。只读，不连数据库。见[导入方案第 3 步](wikidata-import-plan.md#3-接收)。
- **`import` 和 `import-presentations` 增加 `--sha256`**：导入的必须是检查过的那份文件。不带这个选项时行为不变。
- **全流程重新演练**：自编的 5,000 部，从迁移 `0005` 的数据库开始，包括升级到 `0006`、许可、两次导入、审核、撤下与撤销、恢复升级前的备份。另外测试了换成第 5 版词表再换回来。
- **真实的转换结果已通过接收检查**：5,000 部作品和展示资料，摘要、版本、数量和完整性都没有问题，见[核对结果](wikidata-import-plan.md#真实的转换结果)。没有导入任何数据库。两份草案都会被 `convert` 拒绝。
- **三个没有名称的主题编号**：[本地资料不足，记为待核实](catalog-5000-plan.md#三个没有名称的编号)。涉及主文件里的 2 部，不影响类型转换。

### 许可批准

2026-12-23，产品负责人批准 Wikidata 的 `store` 和 `display`。

- **只有这两种。** `embed`、`redistribute`、`train` 和 `image` 没有批准，仍然一律拒绝。
- **还没有写入数据库。** 开发用的电脑上没有 Prism 的数据库，也没有 Docker。[登记命令](wikidata-import-plan.md#6-登记许可)已填好批准日期和条款日期，导入时执行。
- 批准不包括正式导入、合并和上线。

### 用真实的 5,000 部演练

2026-12-23，经产品负责人同意，在临时数据库里按导入方案完整做了一遍，用后已删除。**正式导入仍未执行。**

- 导入、审核、展示资料、对话、反馈、重启和各种回滚都符合预期，见[演练结果](wikidata-import-plan.md#真实的-5000-部)。
- **新用户都看到同一份固定的列表**，分数全是 0。上线前必须先决定怎样排列。后来[决定改用冷启动](#新用户改用冷启动)。
- 有 51 部与别的电影同名，而接口不返回年份，[元数据契约](movie-catalog-integration.md#五元数据契约提案)因此更有必要。
- 只核对了数据和接口，没有人工抽查片名和类型是否正确，也不能说明推荐质量。

### 真实目录上的个性化与延迟

2026-12-23，经产品负责人同意，再次在临时数据库里导入真实的 5,000 部做专项验证，用后已删除。**没有修改推荐算法、权重和程序代码。** 完整结果见 [real-catalog-validation.md](real-catalog-validation.md)。

- **个性化按设计工作**：喜欢 3 部后，前 10 部全部是偏好的类型，变化来自重排而不是隐藏。撤销、重启和用户隔离都没有发现问题。
- **`labels` 的延迟只在流量不大时达标**：用户都有喜欢时，每个进程每秒约 10 次以内达到 P95 ≤ 300 毫秒，30 人平均隔 2 秒时约 390 毫秒。关闭时远低于目标。
- **没有查明的问题**：双进程服务有一次请求没有得到回应，与[之前的一次测试超时](#测试结果)同类，[没有重现](real-catalog-validation.md#没有查明的问题)。
- **请推荐模块考虑**：同分的作品怎样区分、单一类型占满列表、打分的速度。见[诊断](real-catalog-validation.md#诊断)。

## Phase 2.4D：电影类型与导入准备

**没有登记真实来源的许可，没有导入真实电影，没有改动现有数据库，没有联网取数，没有生成向量，没有上线。**

- **13 个电影类型**：剧情、喜剧、纪录、恐怖、动作、冒险、奇幻、犯罪、恋爱、科幻、历史、战争、惊悚，写法与推荐模块的提案和前端 `60b0046` 相同。支持同义词，如爱情、搞笑、鬼片。见 [movie-genres.md](movie-genres.md)。
- **排除类型**：“不要恐怖片”会真的去掉恐怖片，直到用户取消，重启后仍有效。拿不准的说法会反问。
- **导入方案**：最小许可（只有 `store` 和 `display`）、逐条命令、验证步骤和回滚，见 [wikidata-import-plan.md](wikidata-import-plan.md)。测试会读出文中的 `app.db`、迁移和 SQL 命令并在临时数据库上执行。
- **新命令** `approve --withdrawn-in 版本号`：撤销一次整批撤下。以前只能逐部点名，5,000 部放不进一条命令。
- **[演练](wikidata-import-plan.md#四演练结果)**：自编的 5,000 部，用推荐模块的转换程序和真实的进程走完全程，包括写到一半时强制结束和恢复备份。
- **输出格式兼容**：在临时目录里试转换本机的真实文件，5,000 部的作品记录和展示资料全部通过导入校验。没有连接数据库，结果已删除。

**需要评审的行为变化**：

- 新迁移 `0006` 给 `recommendation_snapshots` 加一列。不执行它，新版本的服务和命令都拒绝启动。
- 排除类型时，**类型未知的电影也不出现**。首批里有 542 部。
- 电影频道里，“爱情”“搞笑”等以前听不懂的词现在会成为筛选条件，“不要”加类型以前反问，现在会执行。

**阻碍**，都不在后端：

- Wikidata 的 `store` 和 `display` 已批准，但还没有写入任何数据库，见[许可批准](#许可批准)。
- 约 80 部电影只有恐怖的细分类型，首批不包括这些类型，其中约 50 部排除不掉。
- 没有评分，新用户的列表会按作品编号排列，除非[开启冷启动](personalization.md#冷启动)。
- 示例作品撤下后，动漫频道没有内容。
- 5,000 部的数据文件只有一份。

## 首批 5,000 部：已取数，通过验收

经产品负责人批准，2026-12-23 从 Wikidata 取了 5,000 部，另有 141 部待复核。**没有导入数据库，没有登记许可，真实数据没有提交到仓库。** 见[取数结果](catalog-5000-plan.md#取数结果)。

- **三组 2,000、2,500 和 500 部全部取满**，没有缺口。312 次请求，1 次超时后重试成功，用时 15 分 13 秒。
- **验收标准的七项全部满足**，由另一段代码逐部检查。3–9 组的结论与推荐模块 `ef05128` 的程序相同。
- 99.6% 有类型编号，84% 有中文标签，95% 有片长。**类型词表还没有审核，所以转换后仍然没有类型。**
- **3 部的敏感题材没有被当时的规则认出来**，[已由产品负责人复核，都保留](catalog-5000-plan.md#需要人看的)。规则已补上漏掉的写法，用于以后的取数。另外约 100 部的题材不在规则范围内，产品负责人决定不另外复核。

程序和规则：

- **3–9 组的条件**（2026-12-23 确定）：已上映，类型或主题有有效的编号，九项资料中至少五项。
- **按计划取数**：`--plan` 读取[计划文件](../../app/wikidata/plans/catalog-5000.json)。知名度和年代交叉成 24 格，一半平均、一半按候选数量分配，每格最多取候选的 80%。
- **不够时只在同一组内补足**，仍缺的写进清单并在命令结束时提示。
- **待复核的电影不占名额**，写进单独的文件，主文件里没有带标记的电影。
- **条件是设置，不是程序**：按原始属性判断，修改时不用改程序。标为未决定时程序拒绝联网。
- **`Q2292320` 和 `Q141693752` 继续排除**，连同子类单独列在 `pending_classification`，并写出名称。
- **不再取演员姓名**，编号仍在每部电影里，请求约减少三分之二。[交接格式](wikidata-adapter-handoff.md#相关条目)已更新。
- **用最终的计划重新演练**：约 25 万个候选。30 次失败的请求和 8 次强制结束之后，两份文件与不中断时逐部相同。每一部电影都由另一段代码复核过。峰值内存约 120 MB。

**需要注意**：

- 上线之前还有[几项要解决](catalog-5000-plan.md#还要决定的)，最主要的是审核类型词表。
- 计划文件已标为确定，**程序不会再拒绝联网**。再取一次要另外批准。
- 数据只在取数那台电脑的 `data\` 里，Git 里没有备份。
- 旧版本命令留下的断点不能接着用。已完成的文件仍可检查和使用。
- 清单的格式有增加：`shortages`、`pending_classification`、`review_file`，每一层多了 `quota` 和 `set_aside`。`pornographic` 等处的依据后面加上了类型名称。

## Phase 2.4B 试运行：500 部

2026-12-22 经批准执行，[完整的汇总](wikidata-acquisition.md#试运行结果)。只改了文档，没有改程序。

- **两组各 250 部都取满，没有相同的电影**，两份文件检查通过。共 133 次请求，1 次连接超时，重试后成功。十年一次的查询都在 60 秒内完成，最慢 55.9 秒。
- **约四分之三的电影没有中文标签**，约一半没有片长，一成左右有主题，一成多有评分。
- **资料是否齐全主要取决于知名度**：有 10 个以上维基页面的约 2.2 万部电影，类型和片长几乎都有，八成以上有中文标签。
- **排除了 10 部色情片，标记了 14 部待复核。** 其中 2 部因为属于子类而排除，清单没有写出子类名称，要人工核对。
- [接下来要决定的](wikidata-acquisition.md#接下来要决定的)：由谁复核带标记的电影。第一批的范围和评分的用途已决定。

## Phase 2.4B 修正：五部试取之后

试取的汇总结果见 [wikidata-acquisition.md](wikidata-acquisition.md#五部试取)。以下改动先用自编数据和本机的模拟服务验证，再用于[试运行](#phase-24b-试运行500-部)。

- **片名不再丢失**：电影的标签和别名保留全部语言，`P1476` 全部保留，语言条目增加 `P424`。没有中文或英文片名、甚至没有片名的电影都照收，数量写进清单。
- **[片名规则](wikidata-adapter-handoff.md#片名怎样选)与推荐模块对齐**：以他们已实现的 `wikidata-movie-2` 为准。用自编数据试过，格式兼容。另请他们补三处，已在 `d2cf097` 完成。
- **排除明确的色情片**：查 `P31` 和 `P136`，连同全部子类，没有选项可以关闭。
- **敏感题材只标记，不排除**：标记写进 `provenance.review`。**`approve --source` 和 `import --approve` 会拒绝带标记的作品**，要由人看过再用 `--item` 点名。
- **按需要取条目**：要 5 部先取 5 部，之后按合格率决定每批的数量。
- **查询从每年一次改为每十年一次**：默认设置从 78 次降到 9 次。太重时自动减半，并记住较小的跨度。选中的电影不受影响。
- **逐次记录请求**：耗时、重试、失败原因、每层的候选数和未收原因都在清单里，中断之前的也在。
- **两组抽样**：`--visibility` 按知名度分层，`--not-in` 避开已有的文件，`verify` 可以同时检查两份文件有没有相同的电影。[命令、方法和偏差](wikidata-acquisition.md#500-部试运行两组抽样)已写明。

**需要注意**：

- 旧版本命令留下的断点不能接着用，已完成的文件仍可检查和使用。
- 清单的格式有变：`per_range` 改为 `strata`，`requests` 从数字改为汇总和逐次记录。

## Phase 2.4B：Wikidata 取数命令

用法、选片规则、文件和验证结果见 [wikidata-acquisition.md](wikidata-acquisition.md)。

- **命令**：`python -m app.wikidata acquire` 取数，`--dry-run` 只看计划，`verify` 检查文件。接口服务不导入它，也没有新增运行依赖。
- **选片**：默认 500 部，1950 年至今每十年一段，数量相等。只要上映过的长片，不要短片、电视电影和电视剧单集。按“种子 + 编号”的哈希抽样。
- **半份文件不会冒充完整文件**：正式名称在最后一步才出现，此前先重读核对，并写好带 SHA-256 的清单。
- **断点**：每个有效响应先落盘再使用。中断后重新执行同一条命令就接着做，已有的响应不会重复请求。
- **编号稳定**：条目被合并后，作品沿用原来的 `item_id`。用 `--previous` 更新同一批电影，编号不变。
- **更正**：以前的文档写“Wikidata 没有评分”，这不准确。它有可选的评分声明，适用性还没有核实。
- **`referenced` 增加了内容**：主题、演员、奖项，以及评分的来源和方法。只增不减，[格式](wikidata-adapter-handoff.md#相关条目)仍兼容。
- **没有做的事**：没有编写转换程序或类型词表，没有登记许可。

还要决定的事见[同一文档的末尾](wikidata-acquisition.md#接下来要决定的)。

## Phase 2.4A：Wikidata 转换程序的交接

只写了格式和测试，**没有改动任何程序代码**。没有编写转换程序或类型词表，没有取数，也没有登记真实来源的许可。

- **分工**（产品负责人决定，2026-12-22）：转换程序、类型词表、主题映射、推荐特征和评分覆盖分析归推荐模块。取数、导入校验、数据库、展示资料和许可归后端。
- **[格式说明](wikidata-adapter-handoff.md)**：输入 `entities.jsonl`，输出 `catalog.jsonl` 和 `presentations.jsonl`，逐字段写明来源、要求和未知值的写法，附完整示例和不需要数据库的检查命令。
- **`Media.to_database_record()` 保持兼容，不需要改动。** 它的全部键都能导入，由测试锁定。它没有获取时间等来源信息，要由写文件的程序并入 `provenance`。
- **`Media` 的检查比导入宽**：例如超过 200 个字符的类型名能构造出 `Media`，导入时却会拒绝整行。这些界限已写进说明，两侧的值都有测试。
- **示例由测试直接读取**，所以文档和程序不会各说各话：示例必须与 `to_database_record()` 的输出完全相同，并能在数据库里从导入走到按类型推荐。

剩下的阻碍及负责人见[同一文档的末尾](wikidata-adapter-handoff.md#还有哪些阻碍)。

## Phase 2.3D：个性化服务的就绪度与真实目录的准备

没有新增模型、接口、迁移或默认设置。新增的代码只用于测量和评估，服务本身不导入它们。

- **就绪度**：[serving-readiness.md](serving-readiness.md)。目标是推荐接口 P95 ≤ 300 毫秒，以下都是本机合成数据。1,000 部作品时三种模式都达到；10,000 部时个性化在每个进程每秒约 15 次请求以内达到；**50,000 部时个性化只有 1 人使用才达到**。测量中没有出错的请求。
- **行为评估**：用自编的四类用户和没有历史的用户，经过 v2 接口比较“不个性化、本人的偏好、别人的偏好”。列表确实跟随本人的喜欢，没有历史的用户看到的与关闭时完全相同。同时发现**列表会过窄**，喜欢同一类型的 3 部作品后只剩这一种类型。只说明行为，不说明推荐质量。
- **真实电影目录**：[movie-catalog-integration.md](movie-catalog-integration.md)。**TMDB 现在不能直接接入**，它的条款禁止用于机器学习应用，需要书面答复。**产品负责人已决定第一批用 CC0 的 Wikidata**，它没有简介和可直接使用的海报，评分是可选的，覆盖率未核实。还没有取过任何数据。
- **元数据契约提案**：同一文档的[第五节](movie-catalog-integration.md#五元数据契约提案)。列表用可选的 `include=metadata`，详情用 `GET /api/v2/items/{item_key}`。只是提案，没有实现。
- **产品指标提案**：[product-metrics-proposal.md](product-metrics-proposal.md)。定义了曝光、详情、最终选择、决策时间和 3 分钟成功率。喜欢和收藏不算做出了选择。没有加任何统计代码。
- **测量工具**：`app/load_test.py` 启动真实的服务进程，从客户端计时，分开冷启动与热身后的结果。失败的请求算错误，样本不足时不给百分位。`app/persona_evaluation.py` 做行为评估。

## Phase 2.3C：由反馈驱动的个性化推荐

规则、公式、版本和性能见 [personalization.md](personalization.md)，逐步演示见 [personalization-demo.md](personalization-demo.md)。

- **偏好画像**：每次请求从仍有效的反馈和审核过的目录算出，不存储，所以没有新迁移。撤销、撤下作品和更正标签从下一次请求起生效，重启后结果相同。
- **只有“喜欢”算喜欢。** 收藏、看过和跳过都不产生偏好。同一作品喜欢多次只算一次。看过的一直隐藏，跳过的仍是 24 小时。
- **喜欢过的作品不再推荐**（产品负责人已决定）：只在开启个性化时生效，空位由后面的作品补上。它们仍计入偏好，也仍在 `liked_item_keys` 里。全部撤销后，没有其他隐藏理由时恢复。没有可推荐的就返回空列表。见 [personalization.md](personalization.md#喜欢过的作品不再推荐)。
- **排序**：质量先验、与喜欢的作品的相似度、主题和类型偏好按权重相加，喜欢得越多，偏好的比重越大。仍由 `backend.domains.recommend_from` 执行，条件检查没有改动。
- **几种兴趣并存**：相似度取与最接近的一部相比，不取平均。
- **跨频道只共享主题**，类型、标签和长度条件留在原来的频道。
- **可选的语义候选**：用喜欢的作品自己的向量查找相近的作品，只用当前审核过的文本和完全相同的向量空间。没有向量时退回标签排序。
- **如实记录**：只有偏好确实影响了返回的列表，`model_version` 才会带上 `+taste-2`。推荐理由只列双方真实共有的标签。
- **聊天和按钮效果相同**，因为两者共用同一组工具。

**需要评审的行为变化**（都只在开启后出现）：

- 点“喜欢”后，这部作品会立刻离开当前列表，与“看过”一样。前端若有依赖它留在原位的动画或高亮，需要确认。
- 排序权重是工程默认值，**没有评估过**，上线前应由推荐模块离线评估。
- **更慢**：有偏好的请求要逐个打分。本机 1 万部作品时约多 25 毫秒，单进程吞吐降到三分之一；新用户没有额外开销。见 [personalization.md](personalization.md#性能)。

## Phase 2.3B：语义元数据的导出与检查

字段现状、来源权限和缺口见 [metadata-readiness.md](metadata-readiness.md)，导出格式和向量失效规则见 [semantic-retrieval.md](semantic-retrieval.md)。

- **文本导出**：`python -m app.db export-texts` 写出审核过的文本、哈希、来源快照、放行的字段和文本格式编号。生成向量的程序不再需要连接数据库或自己拼文本。相同的目录总是得到相同的文件。
- **导出是单独的许可**：审核时要另加 `--allow-export`，默认不允许，记录自称的许可不起作用。
- **质量诊断**：`python -m app.db metadata-quality` 按频道和来源统计字段缺失、放行情况、文本长度、重复和信息不足，有文字和 JSON 两种格式。报告只有数量，不含片名、文本或作品键。
- **向量失效**：内容、放行字段、文本格式、模型版本变化或来源撤下，都能识别。`embeddings` 命令改为按来源分行，并新增 `revoked`，统计撤下后仍留在库里的向量。
- **文本格式有了编号** `semantic-text-1`。推荐模块改变拼法时，导出会拒绝执行，测试也会失败，不会悄悄混用。
- **导出不会损坏别的文件**（评审后修复）：最初的版本会清空并删除已有的 `<文件名>.partial`，在 Linux 上还可能覆盖导出期间别人创建的目标文件。现在临时文件名随机且独占创建，成品用硬链接发布，名字被占用时必定失败。不支持硬链接的目录会报错，不改用不安全的做法。
- **复用现有机制**：文本和哈希仍由 `Media.semantic_text` 得出，许可仍由 `approve` 记录，没有第二套审核。
- **新迁移 `0004`**：只加一列导出许可。

**需要评审的行为变化**：

- 升级后要先执行迁移 `0004`，否则服务和命令都拒绝启动。已有作品不需要重新审核，但要导出文本就得带上 `--allow-export` 再审核一次。
- `embeddings` 命令的每一行现在多了 `source` 和 `revoked`，有多个来源时行数会变多。

## Phase 2.3A：语义检索的基础设施

详见 [semantic-retrieval.md](semantic-retrieval.md)（文件格式、导入规则、检索设计、基准、待定事项）。

- **向量导入**：`python -m app.db import-embeddings` 读取本地 JSON Lines，支持严格模式、试运行、中断后续传和增量更新。空间由操作者在命令行指明，文件只能与之相符。
- **只用当前审核过的文本。** 审核时保存放行文本的哈希，向量的哈希与它一致才会被使用。撤下作品、收回字段授权或改了文本，下一次检索立即生效。
- **检索**：默认精确比较，HNSW 索引需要主动开启。索引找不够时自动改用精确检索，所以结果少于要求的数量，就表示确实没有更多。
- **历史目录不会用到新向量**：文本已变的作品在旧版本里缺席，而不是拿新向量顶替。
- **不改推荐**：没有新接口、新字段或新的打分方式，应用也不加载模型、不依赖 PyTorch。有测试确认导入向量前后推荐结果完全相同。
- **自编数据**：`python -m app.synthetic` 生成目录、向量和查询，不依赖推荐模块的文件。
- **新迁移 `0003`**：一列文本哈希，一列频道，一条拒绝研究数据的约束。

**需要评审的行为变化**：

- 之前审核时已放行语义字段的作品，升级后要重新审核一次，才能导入向量。
- 研究来源除了 MovieLens，现在还包括 MAL、MyAnimeList 和 Anime Compass，目录导入和审核也会拒绝它们。
- `app/infra/compose.yaml` 增加了 `shm_size: 512mb`，因为 Docker 默认的 64MB 不够并行建索引。没有实际启动过容器。

## Phase 2.2：数据库目录与推荐服务

详见 [model-serving.md](model-serving.md)（配置、审核、版本、观测、演示）和 [performance.md](performance.md)（基准）。

- **数据库目录**：`PRISM_CATALOG=postgres` 时，候选从 PostgreSQL 读取，排序仍由 `backend.domains.recommend_from` 完成。默认 `bundled`，旧配置不受影响。无效组合拒绝启动。
- **导入不等于可用**：作品要经过 `python -m app.db approve` 才会被推荐，依据和时间都有记录。研究数据在导入、审核和数据库约束三处被拒绝。记录自称的资格不起作用。
- **更新立即生效**：审核或撤下提交后，下一次请求就用新目录，不需要重启。已发出的列表和重放结果不变。
- **可复现**：快照记录引擎、模型版本、目录版本、配置和计算时间，测试据此重算过去的每份列表，结果一致。
- **没有退路**：目录出错时返回 503，不会改用示例作品。
- **观测**：每次推荐写一行 JSON，含各阶段耗时、候选数、空结果率和数据库故障数，不含个人内容。
- **新迁移 `0002`**：两张目录表，快照加三列。旧会话保留。

**需要评审的行为变化**：

- 作品编号不能再含冒号。推荐模块的键规则不允许，以前能导入，但无法推荐。
- `python -m app.db seed` 现在会同时审核那三部作品。
- 使用数据库目录时，即使会话在内存里，`/healthz` 也会检查数据库，不可用就返回 503。

### 集成评审后的修复

评审在 `app/catalog/serving.py` 发现两个问题，都已复现并修复：

- **不再改动全局垃圾回收。** 原来一次读入 1000 条以上时，会冻结整个进程里的对象并强制完整回收，无关的循环引用对象因此无法释放。现在请求路径不碰回收器，改为少创建对象：候选的键由数据库作为一个数组返回，同一快照的作品共用一份来源信息。
- **缓存严格遵守容量。** 原来 `max_kept=100` 时，一次读入 1000 条会全部留下。现在任何时刻都不超过上限。候选超过上限时，全部候选照样参与排序，只是缓存一部分。

**性能有得有失**，用同一份基准紧挨着测了两个版本，全部数字见 [performance.md](performance.md#去掉全局冻结之后)：

- 变差：垃圾回收的停顿回来了。1 万条、无条件的 P99 从 13 毫秒升到 40 毫秒，HTTP 吞吐低 10% 到 14%。5 万条、无条件的 P95 从 83 毫秒升到 103 毫秒。
- 变好：5 万条、无条件的中位数从 72 毫秒降到 56 毫秒，因为读取候选快了一半。
- 候选超过缓存容量时，每次请求慢 6 到 12 倍。默认容量 20 万条，目前远未达到。

回归测试覆盖超大批次、重复读取、交替频道、反复更新和并发读写，其中针对这两个问题的测试在旧代码上都会失败。接口、排序和数据库结构都没有改变。

## Phase 2.1.1：目录导入与跳过时长

- **目录导入**：`python -m app.db import` 校验 JSON 记录后在一个事务里写入，可重复执行。不合格的记录、研究数据和无法确认的关系都会逐条报告。格式、规则和字段差距见 [catalog-import.md](catalog-import.md)。
- **跳过时长可配置**：`PRISM_SKIP_TTL_HOURS`，默认 24，已由产品负责人确认。规则见 [persistence.md](persistence.md#跳过只隐藏-24-小时)。
- **修复 Phase 2.1 的一个并发缺陷**：PostgreSQL 模式下，同一条反馈的两个副本几乎同时到达时，其中一个偶尔会收到 409 `IDEMPOTENCY_CONFLICT`，而不是相同的响应。数据没有写错，也没有重复写入。原因是一次读取分成几条语句，中间可能插入另一副本的提交；现在一次请求的读取都来自同一时刻。
- **没有新迁移**：表结构和约束不变。没有实现永久不喜欢或偏好学习。

## Phase 2.1：持久化与事件完整性

详见 [database.md](database.md)（表结构、迁移、本地启动、向量）和 [persistence.md](persistence.md)（读写流程、事件规则、隐私、契约提案）。

- **两种存储**：`PRISM_STORAGE=memory`（默认）或 `postgres`，共用一个接口和一套 API 测试。
- **写入流程改为乐观并发**：先读取，在事务外计算，再用一个短事务检查并提交。等待模型时不占用事务、锁或连接。
- **历史只增不改**：快照、列表项、事件和曝光由数据库触发器保护，撤销以新事件引用原事件。
- **推荐、曝光、互动分开记录**：每份列表都保存位置、引擎和模型版本。曝光表已建好，但上报接口只是提案。
- **向量按空间存放**：一个空间对应一个模型版本和一个维度，不会混用。未选定模型，也不生成向量。
- **健康检查**：`GET /healthz`，不属于 v2 契约，不出现在 OpenAPI 文档中。

**需要评审的行为变化**：

- 跳过的作品 24 小时后会重新出现（已确认）。会话变得长久后，原做法等于永久隐藏。
- 编号和主题含空字符时返回 422，因为 PostgreSQL 无法保存。
- 同一请求的并发副本可能各自调用一次模型，但仍只写入一次、响应相同。

## Phase 1.1：修复误写

**问题**：集成评审发现“怎么撤销？”“别把第二部标成看过”等六句话会真的执行操作。

**原因**：解析器看到关键词就当成命令，只排除了少数例外。频道、主题和长度条件有同样的问题，例如“别换成动漫”会切换频道，“讨厌恐怖片”会去搜恐怖片。

**修复**：

- **反馈和撤销**：关键词所在的分句必须每个成分都能识别才执行，出现“别”“怎么”“朋友”“快”等未知成分就反问。
- **频道、主题和长度**：先逐句判断语气，提问、否定、假设和转述都不算要求。否定的对象不会被当成想看的内容。
- **撤销可以点名**：“撤销刚才的收藏”只在最近一次反馈确实是收藏时执行，否则反问。
- **顺带修复**：点名不在屏幕上的作品时，不再误标列表里仅有的那一部。

“可以推荐悬疑电影吗？”“有没有科幻动漫？”仍按请求处理，因为用户要的就是推荐。“可以换成动漫吗？”会反问。

## 反馈状态同步

契约扩展提案已接受，前后端都已实现，详见 [contract-proposal-feedback.md](contract-proposal-feedback.md)。`contracts/README.md` 的更新文字已备好，待契约负责人并入。

## 已完成功能

- `POST /chat`、`POST /recommend`、`POST /feedback`、`GET /session`，统一错误格式。
- 跨频道对话：“换成电影，两小时以内”会保留主题并移除集数上限。
- 按快照解析“第二个”“最后一个”“这部”和《标题》，指代不清时反问且不写入。
- 看过、收藏、喜欢、跳过、撤销。电影标记看过后，同编号的动漫仍可见。
- 请求去重、版本冲突检查、会话隔离，以及失败时不留部分写入。
- 空结果会说明可以放宽哪一条限制。
- 可选返回收藏、喜欢和有效反馈，供前端刷新后恢复状态。
- 可替换的引擎、解析器和存储接口。默认是假引擎、固定规则解析器和内存存储。
- PostgreSQL 会话存储、数据库迁移、版本化向量存储和健康检查。
- 作品目录的校验导入、审核、撤下，以及基于它的推荐。
- 推荐的版本记录和计时日志。
- 文本向量的校验导入，以及内部的精确和近似语义检索。
- 审核过的文本导出、元数据质量诊断和向量失效统计。
- 可开关的个性化推荐，含偏好画像、可选的语义候选和固定的退路。排序策略可以更换，并有比较新旧策略的工具。

## 运行

在仓库根目录执行，需要 Python 3.10+。

```powershell
python -m venv app\.venv
app\.venv\Scripts\python -m pip install -r app\requirements-dev.txt
app\.venv\Scripts\python -m pytest tests\agent tests\api tests\integration
app\.venv\Scripts\python -m uvicorn app.main:app --port 8000
python scripts\check_scope.py
```

| 环境变量 | 默认 | 作用 |
|---|---|---|
| `PRISM_ENGINE` | `fake` | 设为 `domains` 时使用推荐模块。加载不到就拒绝启动，不会悄悄退回假数据 |
| `PRISM_CATALOG` | `bundled` | 设为 `postgres` 时使用审核过的数据库目录，要求引擎为 `domains`。组合见 [model-serving.md](model-serving.md#配置) |
| `PRISM_STORAGE` | `memory` | 设为 `postgres` 时使用数据库，配置有误就拒绝启动 |
| `PRISM_PERSONALIZATION` | `off` | 设为 `labels`、`labels_cold_start` 或 `semantic` 时，喜欢的作品影响排序。要求数据库目录，见 [personalization.md](personalization.md#开启) |
| `PRISM_INTENT_MODE` | `rules` | 设为 `hybrid` 时，规则没有完全读懂的搜索再问本机的 Ollama。另有 `PRISM_INTENT_TIMEOUT_SECONDS` 和 `PRISM_INTENT_CONCURRENCY`，见 [hybrid-intents.md](hybrid-intents.md#启用和关闭) |
| `PRISM_EMBEDDING_MODEL`、`PRISM_EMBEDDING_VERSION`、`PRISM_EMBEDDING_DIMENSION` | 无 | 上一项为 `semantic` 时必填，指明使用哪一套向量 |
| `PRISM_DATABASE_URL` | 无 | 存储或目录为 `postgres` 时必填。含密码，不要写入代码或日志 |
| `PRISM_SKIP_TTL_HOURS` | `24` | 跳过后隐藏多少小时，1 至 8760 的整数，其他值拒绝启动 |
| `PRISM_COOKIE_SECURE` | `0` | HTTPS 环境必须设为 `1` |

内存模式只能单进程运行，重启即丢失。数据库的启动步骤见 [database.md](database.md#本地启动windows-powershell)。

## 结构

```
HTTP 路由 main.py
  └ PrismService service.py      读取 → 查重放 → 查版本 → 计算 → 一次提交
      ├ SessionStore storage/     memory.py 或 postgres.py，提交时再检查一遍
      ├ Agent agent/orchestrator.py   解析 → 校验 → 指代消解 → 选工具 → 回复
      │   └ IntentParser agent/rules.py   固定规则，默认
      │       或 agent/hybrid.py             规则优先，其余搜索问 agent/local_model.py，再核对提议
      │       两者共用 agent/checks.py     漏掉条件、反馈加搜索时追问
      └ Toolbox agent/tools.py        recommend · record_feedback · undo_feedback
          └ EngineAdapter engine/adapter.py   调用引擎，检查返回，附上版本
              ├ fake.py 或 backend.domains.recommend   自带作品
              ├ CatalogEngine engine/catalog.py          默认
              └ PersonalizedEngine personalization/engine.py   开启个性化时
                  ├ PostgresCatalog catalog/serving.py   读取审核过的候选，以及喜欢的作品
                  ├ TasteProfile personalization/profile.py    从反馈算出偏好
                  ├ SemanticRetrieval catalog/semantic.py      可选，查找相近的作品
                  ├ Strategy personalization/strategies.py     可更换的排序策略，现有的用 scoring.py 打分
                  └ backend.domains.recommend_from       匹配、打分、排序
```

## 架构决策

- **只有一条写入路径。** 对话和按钮操作共用同一组工具。工具只返回 `Proposal`，由存储层一次提交，所以模型或引擎出错时不会留下一半的写入。
- **解析器只能提议。** 意图里没有作品键和事件编号，只有“第几个”或标题，由后端对照用户当时看到的快照解析。模型输出不合格式按服务不可用处理。
- **不确定就反问。** 下限、一次多部、“不喜欢”和未支持的频道都无法用契约准确表达，一律澄清且不改版本。
- **写事件要求完全听懂。** 误写一条反馈比多问一句代价高，所以反馈和撤销采用白名单。条件类改动不产生事件，只排除非要求的语气和不能筛选的条件，默认模式允许句中有听不懂的描述。
- **主题跨频道，长度上限不跨。** 切走再切回时，原来的集数上限不会恢复。
- **偏好不另存一份。** 反馈事件是唯一依据，偏好随用随算。这样撤销、重放和重启都不需要额外处理，也没有数据不一致的可能。
- **不信任引擎输出。** 频道、数量、重复、排除项、排序和长度上限逐项检查，违反契约返回 503。
- **身份只来自服务端 Cookie。** `prism_session` 为 HttpOnly、SameSite=Lax，路径 `/api/v2`。未知 Cookie 会换发新会话，不会沿用客户端的值。
- **失败不占用编号。** 409 或 503 之后可以用同一个 `request_id` 重试。

## 变更文件

均在 `docs/ownership.json` 分配给本分支的目录内。没有改动 `contracts/`、`backend/`、`ml/`、`frontend/` 或根目录文件。

| 路径 | 内容 |
|---|---|
| `app/main.py`、`app/config.py`、`app/errors.py` | 应用入口与路由、环境变量、错误格式 |
| `app/schemas.py` | v2 契约的 Pydantic 模型 |
| `app/service.py`、`app/session.py` | 写入流程、不可变的会话状态与规则 |
| `app/storage/` | 存储接口，内存版与 PostgreSQL 版 |
| `app/catalog/` | 目录记录的格式校验与导入。Phase 2.2 新增 `approval.py`（审核、撤下）、`media.py`（转成 `Media`）、`serving.py`（读取候选）。Phase 2.3A 新增 `embeddings.py`（向量导入、覆盖统计）和 `semantic.py`（语义检索）。Phase 2.3B 新增 `texts.py`（重建、核对和导出审核过的文本）和 `quality.py`（质量诊断）。Phase 2.4 新增 `permissions.py`（许可登记）和 `presentations.py`（展示资料）。Phase 2.4D 新增 `converted.py`（接收转换结果前的检查）。Phase 2.6B 新增 `titles.py`（电影的中英文片名） |
| `app/wikidata/` | Phase 2.4B 新增：Wikidata 取数命令。`client.py`（请求、限流、重试）、`selection.py`（选片、过滤和敏感词）、`pipeline.py`（断点、合并、写文件）、`report.py`（清单里的统计）。只用标准库 |
| `app/files.py` | Phase 2.4B 从 `app/catalog/texts.py` 移出：把写好的文件一步改成正式名称，不覆盖已有文件 |
| `app/telemetry.py`、`app/logging.json` | 推荐计时与故障计数，对应的日志配置 |
| `app/personalization/` | Phase 2.3C 新增：偏好画像 `profile.py`、打分策略 `scoring.py`、引擎 `engine.py`。Phase 2.5A 新增 `strategies.py`（可更换的排序策略）和 `replay.py`（重算以前的列表） |
| `app/personalization_validation.py` | Phase 2.5A 新增：检查并比较排序策略，输出 JSON |
| `app/benchmark.py`、`app/retrieval_benchmark.py`、`app/personalization_benchmark.py` | 可重复的本地性能基准：推荐、语义检索、个性化 |
| `app/load_test.py`、`app/persona_evaluation.py` | Phase 2.3D 新增：对真实服务进程的压力测试，用合成用户评估个性化行为 |
| `app/synthetic.py` | 自编的目录、向量和查询，供测试、基准和演示使用。也能读取导出的文本，代替编码程序。Phase 2.3C 增加 300 部按类型命名的演示作品，Phase 2.5A 增加形状照真实目录的自编电影 |
| `app/db/` | 连接、表定义、向量存取与索引、数据库命令、测试用临时库 |
| `app/migrations/`、`app/alembic.ini` | Alembic 迁移 `0001` 至 `0007` |
| `app/infra/` | 本地 Docker Compose、配置示例、自编的演示目录 |
| `app/agent/` | 意图定义、规则解析器、工具、编排、回复模板。Phase 1.1 新增 `mood.py`（语气判断）和 `lexicon.py`（词表），重写 `rules.py`。Phase 2.4D 新增 `genres.py`（电影类型、同义词和排除的说法）。Phase 3A 新增 `checks.py` 和 `doubt.py`（执行前的检查，两种模式共用）、`questions.py`（共用的追问文字）、`hybrid.py`（混合解析）、`local_model.py`（本机 Ollama）、`evidence.py`（原话里确定的主题、频道和不支持的要求）、`lengths.py`（长度和上下限）和 `instruction.py`（是指令还是谈论） |
| `app/engine/` | 引擎适配与校验、假引擎、数据库目录引擎 `catalog.py` |
| `app/requirements.txt`、`app/requirements-dev.txt` | 运行与测试依赖 |
| `tests/api/`、`tests/agent/`、`tests/integration/` | 接口、单元与跨频道测试。Phase 1.1 新增 `tests/api/test_non_actions.py` 和 `tests/api/test_feedback_state.py`，Phase 2.1.1 新增 `tests/api/test_skip_expiry.py` 和 `tests/integration/test_catalog_records.py`，Phase 2.2 新增 `tests/agent/test_telemetry.py` 和 `tests/integration/test_media_mapping.py`，Phase 2.3A 新增 `tests/integration/test_embedding_records.py`，Phase 2.3B 新增 `tests/integration/test_semantic_texts.py` 和 `tests/integration/test_export_files.py`（导出时的文件安全），Phase 2.3C 新增 `tests/agent/test_personalization.py`（画像、打分和配置），Phase 2.3D 新增 `tests/agent/test_load_test.py`，Phase 2.4D 新增 `tests/agent/test_genres.py`、`tests/api/test_avoided_genres.py`、`tests/integration/test_converted_files.py`（接收检查）和它与导入方案共用的自编数据 `tests/integration/conversion.py`，Phase 2.6B 新增 `tests/api/test_title_lookup.py` 和 `tests/integration/test_title_files.py`（片名查询和文件格式），Phase 3A 新增 `tests/agent/` 下的 `test_conditions.py`（不能筛选的条件、反馈加搜索）、`test_hybrid.py`、`test_evidence.py`、`test_local_model.py`、`fake_ollama.py`（假 Ollama）、离线评测 `evaluate_intents.py` 及其测试，以及 `tests/api/test_hybrid_chat.py` |
| `tests/integration/wikidata/` | Phase 2.4B 新增：取数命令的测试，用自编条目和模拟接口，禁止连接外部地址 |
| `tests/integration/postgres/` | 数据库测试：重启、并发、回滚、迁移、约束、向量、目录导入，Phase 2.2 的审核（`test_pg_approval.py`）与推荐服务（`test_pg_serving.py`），Phase 2.3A 的向量导入（`test_pg_embedding_import.py`）与语义检索（`test_pg_semantic.py`），以及 Phase 2.3B 的文本导出（`test_pg_texts.py`）、质量诊断（`test_pg_quality.py`）和从导入到撤下的全流程（`test_pg_semantic_flow.py`），以及 Phase 2.3C 的个性化推荐（`test_pg_personalization.py`）。Phase 2.3D 新增 `test_pg_load_test.py`（测量工具和查询次数）和 `test_pg_personas.py`（行为评估）。Phase 2.4 新增 `test_pg_permissions.py`（许可登记）和 `test_pg_presentations.py`（展示资料）。Phase 2.4D 新增 `test_pg_import_plan.py`（按导入方案的命令走完全程）。Phase 2.5A 新增 `test_pg_strategies.py`（更换策略、重算快照）和 `test_pg_validation.py`（比较工具），接口的单元测试在 `tests/agent/test_strategies.py`，测试用的策略在 `tests/integration/ranking.py`。Phase 2.6B 新增 `test_pg_titles.py`（片名的导入、查询和删除） |
| `docs/agent/` | 本文档，以及数据库、持久化、目录导入、来源许可与展示资料、推荐服务、个性化推荐及其演示、语义检索、元数据就绪情况、性能说明、就绪度报告、真实目录接入方案、Wikidata 取数命令、Wikidata 转换程序的格式、产品指标提案、契约扩展提案、电影的中英文片名和混合解析 |

## 测试结果

| 测试 | Python 3.13.15 | Python 3.10.0 |
|---|---|---|
| 单元测试 `tests/agent` | 1709 通过 | 1709 通过 |
| API，内存存储 `tests/api` | 300 通过 | 300 通过 |
| API，PostgreSQL 会话（同一套测试） | 300 通过 | 300 通过 |
| API，PostgreSQL 目录（同一套测试） | 300 通过 | 300 通过 |
| API，会话和目录都用 PostgreSQL | 300 通过 | 300 通过 |
| API，同上并开启个性化（`PRISM_TEST_PERSONALIZATION=labels`） | 300 通过 | 300 通过 |
| API，同上，`PRISM_TEST_PERSONALIZATION=labels_cold_start` | 300 通过 | 300 通过 |
| API，同上，`PRISM_TEST_PERSONALIZATION=structured` | 300 通过 | 300 通过 |
| API，同上，`PRISM_TEST_PERSONALIZATION=structured_mmr` | 300 通过 | 300 通过 |
| API，内存存储，混合解析且模型不可用（`PRISM_TEST_INTENT_MODE=hybrid`） | 300 通过 | 300 通过 |
| API，会话和目录都用 PostgreSQL，混合解析且模型不可用 | 300 通过 | 300 通过 |
| 数据库专项 `tests/integration/postgres` | 569 通过 | 569 通过 |
| 目录、向量、文本与 Wikidata 交接的格式，字段映射 | 253 通过 | 252 通过，1 失败，见下 |
| 接收转换结果的检查 `tests/integration/test_converted_files.py` | 34 通过 | 34 通过 |
| 导出时的文件安全 | 30 通过 | 30 通过 |
| 中英文片名的文件格式 `tests/integration/test_title_files.py` | 78 通过 | 78 通过 |
| 译名候选的审核 `tests/integration/test_title_review.py` | 173 通过 | 173 通过 |
| Wikidata 取数命令 `tests/integration/wikidata` | 530 通过 | 本轮没有运行，见下 |
| 跨频道流程，假引擎与真实引擎 | 14 通过 | 14 通过 |

上表是 Phase 3A 完成后的结果，没有再出现下面的超时。**这一轮按要求不下载任何东西，3.10 的环境用本机 pip 缓存里的安装包重建**，因此有三处与正常安装不同：FastAPI 0.143.0 和 pydantic 2.14.1 低于 `requirements.txt` 的下限；缺少 `rdflib` 的一个依赖，所以 3.10 没有运行 Wikidata 取数命令的测试；`test_catalog_records.py` 有一项因错误的排列顺序不同而失败，`origin/main` 的原样代码在同一环境里也失败，与本轮改动无关。Phase 2.7A 时用正常安装的 3.10 全部通过。

此前 2026-12-23 合并到 `main` 之前，用合并后的代码全部运行过一遍。推荐模块的 `tests/ml/test_wikidata.py` 和 `tests/ml/test_bilingual_titles.py` 也运行了，两个版本各 17 和 7 通过。它其余不需要额外依赖的测试在 Phase 2.5B 时运行过，两个版本各 90 通过、1 跳过。它的 4 组研究用测试需要 PyTorch 等依赖，没有运行。

- **修正了导入方案测试在 Linux 上的失败**：`test_pg_import_plan.py` 执行文档里的 PowerShell 命令时，`$converted\catalog.jsonl` 里的反斜杠在 Linux 上成了文件名的一部分。现在用 `pathlib` 拼接，并按 Linux 和 Windows 的规则各检查一遍。只改了测试工具。开发用的电脑上没有 Linux 环境，**修正后还没有在 Linux 上实际运行过**。
- **以前跳过的一项已自动运行并通过**：它用推荐模块真实的 `ml.catalog_5000`，确认转换程序写出的内容与后端的测试数据逐条相同。
- **出现过两次超时**：10 组测试同时运行时，3.13 的 `test_pg_load_test.py` 有一项等待服务响应超过 60 秒。单独重跑整个文件、单独重跑这一项 2 次、6 份同时跑，全部通过，**没有重现，原因没有查明**。这次没有改动服务的代码。后来在验证真实目录时，双进程服务又[出现过一次](real-catalog-validation.md#没有查明的问题)。 Phase 2.5A 的全部测试同时运行时，3.10 的 `test_several_workers_answer_and_none_of_them_stays_behind` 又超时一次。它用 2 个进程和 `labels`，与冷启动无关。单独重跑整个文件、同时跑 3 份都通过，**上表是重跑后的结果**。按产品负责人的决定，暂时不继续排查。

**数据库的验证环境**：本机没有 Docker，所以用临时目录中的真实 PostgreSQL 16.15 + pgvector 0.8.7 运行，PostgreSQL 主版本和 pgvector 版本与 compose 锁定的镜像一致，用完已删除。另外用真实服务进程验证过：写入后强制结束进程再重启，状态完整恢复；两个进程可以同时服务同一会话。[model-serving.md](model-serving.md#本地演示) 的演示命令也逐条执行过，结果与文档一致，只有启动容器那一步换成了临时数据库。

开启个性化后，同一套 API 测试只有一处预期不同：喜欢一部作品后，它不再出现在列表里。

[个性化演示](personalization-demo.md)的命令也在临时数据库上逐条执行过，文中的列表取自那次运行。启动容器、读取 `.env` 和在容器里运行 `psql` 这三条没有执行。

**修正了一个偶尔失败的旧测试**：`test_pg_semantic.py` 在多套测试同时运行时出现过一次失败。原因是前一项测试删除的向量仍对更早开始的事务可见，新建的索引会把它们也收进去，因此找不全。在旧代码上用同样的条件也能重现。服务本身不受影响：索引找不够时会改用精确检索，结果一直正确。现在测试之间直接清空表，不再留下这些行。

**尚未验证**：

- 个性化的 `labels` 在自编作品和真实的 5,000 部电影上测试过，`semantic` 只用自编向量测试过。排序方向符合预期，但推荐质量没有评估。
- `app/infra/compose.yaml` 只通过了官方 Compose 规范的格式校验，没有启动过容器。
- 与前端的联调只由后端在本机[走过一遍](structured-ranking.md#前后端联调)，前端负责人还没有确认。
- 自动测试只用自编的合成记录，最大一批 50,000 条。真实来源的数据只在演练和验证时导入过临时数据库。
- 真实电影只在临时数据库里导入和推荐过，没有人工抽查。导入方案里 `docker compose` 的命令没有执行过。
- 语义检索只用自编向量测试过，没有真实模型的数据。检索质量要等模型选定后由推荐模块评估。
- 导出的文本没有用真实编码模型跑通过。用推荐模块的示例编码器（`ml.research.fixture`，不是真实模型）试过一次：读取导出文件、编码、导入都成功，与它自带的示例向量一致。
- 性能只在一台开发机上测过，见 [performance.md](performance.md#没有测的)、[serving-readiness.md](serving-readiness.md#没有测的) 和 [real-catalog-validation.md](real-catalog-validation.md#没有测的)。没有测试数据库主备切换。

非命令消息的回归测试分两层：

- **HTTP 层**：74 句逐句检查，发送前后的会话响应（含 `state_version`）、事件记录和引擎调用次数必须完全相同。该文件共 76 项测试，旧代码有 59 项失败。
- **解析器层**：38 种提问、否定、假设或转述句式与 17 条命令两两组合，在两个频道下都必须反问；同样的命令单独说时必须执行。

还覆盖了重复请求、并发重复点击、跨用户访问、过期快照、模型不可用、引擎不可用和非法模型输出。二十六轮共故意破坏 951 处关键逻辑（如去掉行锁、忽略未知成分、重放返回最新反馈、让撤下的作品随批量审核恢复、使用旧文本的向量、忽略导出许可、把收藏当成喜欢、没有偏好也声称个性化、列表空了就把喜欢过的放回来、把失败的请求算成很快的回答、没有许可也照常导入、被拒绝访问后继续重试、直接写到正式文件名、不看类型就放过色情片、让带标记的作品随批量审核上线、从别的组补足数量），测试最终全部能发现。最初没被发现的几处都补了测试，其中依赖时机的改成了确定性的。

已知警告：Starlette 提示 `TestClient` 将不再支持 `httpx`，目前不影响结果。

## 已知问题

- 混合解析的局限见 [hybrid-intents.md](hybrid-intents.md#已知限制)。下面几条关于漏读的说明针对默认的 `rules` 模式。
- 规则解析器只认识 18 个主题、另外 4 个电影类型和常见句式。年份、评分、国家和人物等条件会追问，其他认不出的描述会被忽略，例如“节奏快的电影”只会切到电影。不常见的条件说法也可能认不出。
- 条件类改动仍可能误读没见过的委婉说法。后果限于筛选条件变化，不会写入反馈。反馈和撤销要求整个分句都能识别，误写的可能性低得多，但不能保证为零；代价是说法太特别时会多问一句。
- 问“怎么换频道”只会得到用法提示，不会真正解释功能。
- 一句话只处理一件事。“第二个看过了，换成动漫”和“第二个看过了，来点悬疑的”都会请用户分两步说。
- 引擎调用没有超时，慢调用会占住工作线程，但不占用锁和数据库连接。本机模型的调用有总超时和并发上限。
- 收藏只记录和返回，不影响排序。喜欢默认也一样，[开启个性化](personalization.md#开启)后才影响排序。
- 个性化的局限见 [personalization.md](personalization.md#局限)，其中最主要的是权重没有评估过、列表会过窄，也没有用真实向量验证过。性能上的阻碍见 [serving-readiness.md](serving-readiness.md#阻碍)。
- 新进程的第 1 次推荐要把目录读进内存，50,000 部作品时超过 1 秒。`/healthz` 不等它读完。
- 审核依据只是一段文字，程序不核实审核人的身份，权限取决于谁能连接数据库。
- 统计计数只在各进程内累加，需要由日志系统汇总。
- 内存模式的会话闲置 24 小时后清除，总数上限 10000。PostgreSQL 模式闲置 30 天后失效，但数据不会自动清理。两种模式都没有限流。
- 读写耗时随单个会话的有效反馈数线性增长。本机实测：21 条时读 3 毫秒、写 7 毫秒，521 条时读 23 毫秒、写 28 毫秒。
- 语义检索的局限见 [semantic-retrieval.md](semantic-retrieval.md#局限)，其中最主要的是每个作品每个空间只保存一个向量。
- 导出的文件安全只在 Windows（NTFS）上实际运行过。测试模拟了 Linux 上 `rename` 会覆盖文件的行为，但没有在真实的 Linux 上运行。`tests/integration/test_export_files.py` 不需要数据库，可以直接在 Linux 上执行。
- 导出的文本文件收不回来。作品撤下后，要由持有文件的一方删除。
- 有最长保存天数或必须显示声明的来源暂时不能接入，因为还没有按期清理和显示声明的程序。训练许可只能登记，程序管不到导出之后的用途。见 [source-permissions.md](source-permissions.md#已知限制)。
- 导入时未写入的关系只出现在报告里，不存入数据库。目标作品入库后要重新导入同一文件。
- 导入无法判断快照新旧。撤回的作品要由人执行撤下，彻底删除需要手动运行 SQL。

## 集成要求

**推荐引擎（feature/recommendation）**

- 保持 `backend.domains.recommend`、`recommend_from(*, catalog, filters, limit, excluded, …)`、`MODEL_VERSION`、`ranking.features`，以及 `media` 中 `Media`、`Provenance`、`clean`、`TEXT_FIELDS` 的现有含义，后端依赖它们。
- 返回 `list[dict]`，字段与契约的 `items` 一致。
- 按分数降序、`item_key` 升序排列，先去重再截断。设了长度上限时不返回时长未知的作品。违反任一条，适配层返回 503。
- `excluded` 只含当前频道的作品键。
- 集成测试的 `domains` 组要求引擎包含 `contracts/flow.json` 中的三部示例作品。
- 主题匹配规则若有变化（目前是规范化后精确匹配 `themes`、`genres`、`tags`），请提前告知。后端的 SQL 按同一规则预筛候选，规则放宽而 SQL 不改就会漏掉作品。随机对照测试能发现这种不一致。
- 个性化依赖 `recommend_from` 的 `score` 参数、`ranking.features`、`ranking.prior` 和 `Score`，相似度与 `TagSimilarity` 一致，有测试对照。请评估[权重](personalization.md#打分)，或提供自己的打分和重排，按[排序策略的接口](ranking-strategies.md#接口)接入。重排时请保留原来的 `Media` 对象和 `evidence`，并给出降序的分数。
- 有偏好时逐个候选打分，是个性化的主要开销，也是 50,000 部作品时不达标的原因。请考虑提供批量打分，或先召回再排序，见 [serving-readiness.md](serving-readiness.md#阻碍)。列表过窄也需要在排序里解决。
- **Wikidata 转换程序请按 [wikidata-adapter-handoff.md](wikidata-adapter-handoff.md) 编写。** `wikidata-movie-2` 已兼容新的输入。[片名规则](wikidata-adapter-handoff.md#片名怎样选)的三处已在 `d2cf097` 补上，请继续原样带上 `provenance.review`。
- 没有许可登记的来源无法导入。
- **交接正式转换的结果时，请附上两份文件的 SHA-256 和签核过的词表**，见[交付前的检查](wikidata-adapter-handoff.md#交付前的检查)。
- 请另行评审恐怖的细分类型，见[要推荐模块处理的](wikidata-import-plan.md#要推荐模块处理的)。
- 第一批真实目录用 Wikidata，它有可选的评分声明（`P444`、`P7887`），**估计只有一成多的电影有，而且集中在知名电影**，已决定只用于诊断。知名度也不能代替质量。新用户的列表已决定[改用冷启动](personalization.md#冷启动)。用什么作质量先验仍未决定，见 [movie-catalog-integration.md](movie-catalog-integration.md#评分和热度)。
- 语义检索依赖 `Media.semantic_text` 的拼接方式。它若改变，受影响的作品要重新审核并补算向量，请提前告知。建议由推荐模块定义文本格式的编号。
- 生成向量时读取[导出的文本文件](semantic-retrieval.md#导出审核过的文本)，不要自己构造 `Media`。`model_version` 要包含池化、截断长度等编码方式，否则换了编码方式后程序只能发现一部分。
- 目前的编码程序只读前 128 个 token，放行简介之前请先评估截断的影响。
- 制作公司、主创、平台和年份要进入语义文本，需要扩充 `TEXT_FIELDS`，建议见 [metadata-readiness.md](metadata-readiness.md#需要推荐模块或契约负责人决定)。
- 其他要求（关系词表、向量文件）见 [database.md](database.md#对推荐模块的要求featurerecommendation)，训练模型的接入方式见 [model-serving.md](model-serving.md#以后接入训练好的模型)。

**前端（feature/frontend）**

- 浏览器须同源访问 `/api/v2`。开发时由 5173 代理到 8000，后端没有开放 CORS。
- 启动时先调 `GET /session` 取得 Cookie 和当前状态，再发送其他请求。
- `chat` 请求必须带 `snapshot_id` 字段，没有列表时传 `null`。多余字段会返回 422。
- 网络重试须原样重发同一个编号和内容。收到 409 `STALE_STATE` 时先重新读取会话。
- 手动切换频道调用 `/recommend`，不经过对话。
- 建议所有请求都带 `?include=feedback`，并用返回的 `feedback` 整体替换本地的收藏、喜欢和操作记录。只有 `active_events` 里的事件才显示“撤销”按钮。
- 开启个性化后，喜欢过的作品不在 `items` 里，只在 `liked_item_keys` 和 `active_events` 里。片库要以后两者为准。对已离开列表的作品再次反馈时，使用它最后一次出现的 `snapshot_id`。

**部署**

- 从仓库根目录启动。内存模式只能单进程，PostgreSQL 模式可以多进程。HTTPS 环境设置 `PRISM_COOKIE_SECURE=1`。
- 先执行迁移，再启动新版本。服务不会自动迁移。升级到 `0005` 后，重新导入或审核之前要先[登记许可](source-permissions.md#从旧版本升级)。现在的版本需要 `0007`，在 `0006` 上也能启动，但不能查询片名。

## 待契约负责人确认

以下是契约没写明之处和当前做法。都没有改动 `contracts/`。

| 问题 | 当前做法 | 建议 |
|---|---|---|
| 会话如何传递 | Cookie `prism_session`，前端须同源访问或经 5173 代理 | 写入契约，并注明应用启动先调 `GET /session` |
| 编号冲突的错误码 | 409 `IDEMPOTENCY_CONFLICT`，与 `STALE_STATE` 区分 | 写入契约。前端遇到它应换新编号，不应原样重试 |
| 撤销目标无效（已决定） | 404 `EVENT_NOT_FOUND`，未知、已撤销和他人的事件返回相同内容 | [备好的文字](contract-proposal-feedback.md)待并入契约 |
| 反馈状态同步（已决定） | 可选参数 `include=feedback` | 同上 |
| 曝光上报 | 接口未实现，表已建好 | 见 [persistence.md](persistence.md#契约提案曝光上报) 的提案 |
| 跳过的有效期（已决定） | 隐藏 24 小时，可配置 | 写入契约说明 |
| 版本最新但快照较旧 | 按该旧快照解析序号 | 确认是否符合预期 |
| `chat.domain` 与会话频道不同 | 以请求为准，视为用户已手动切换 | 写入契约 |
| 对话推荐的数量 | 沿用上次 `/recommend` 的 `limit`，初始为 10 | 确认默认值 |
| 未预期错误 | 500 `INTERNAL_ERROR`，格式不变 | 补入状态码列表 |
| 推荐理由的含义（Phase 2.3C） | `evidence` 是一组标签，可能是命中的条件，也可能是与喜欢的作品共有的，前端分不清 | 增加可选参数 `include=reasons`，成功时附加 `reasons`：每个作品键对应 `kind`（`filter` 或 `liked`）、`labels`，以及 `liked` 时的 `because`（喜欢的作品键）。不带参数时响应不变 |
| 喜欢过的作品是否继续推荐（已决定） | 开启个性化时不再推荐，关闭时照常显示 | 写入契约说明 |
| 展示作品资料（Phase 2.3D） | 只返回现有的 `items` 字段，前端显示占位图和“暂无” | 可选参数 `include=metadata` 和详情接口，见 [movie-catalog-integration.md](movie-catalog-integration.md#五元数据契约提案) |
| 查询中英文片名（Phase 2.6B） | 已按共同约定实现 `POST /api/v2/presentations/lookup`，独立于会话 | 写入契约，[文字已备好](bilingual-titles.md#待并入契约的文字)。`poster_url` 以后从 `null` 改为地址时要再评审 |
| 最终选择（Phase 2.3D） | 不记录。喜欢和收藏都不算 | 新接口 `POST /api/v2/decisions`，见 [product-metrics-proposal.md](product-metrics-proposal.md#最终选择怎样接入) |
| 显示排除的类型（Phase 2.4D） | 只在回复的文字里说明，接口不返回 | 可选参数 `include=avoid` 和 `filters.avoid_themes`，见 [movie-genres.md](movie-genres.md#契约提案在筛选条件里显示) |
| 在对话中说出偏好（Phase 2.3C） | 不记录，“我喜欢科幻”只当作搜索条件或反问 | 需要新的事件类型，才能撤销和重放。例如 `prefer`，带 `label` 而不是 `item_key` |

## 建议的下一步

1. 在有 Docker 的机器上按 [database.md](database.md) 启动一次 compose，再跑数据库测试。
2. 与前端按[本机说明](local-real-catalog.md)联调真实电影，逐项确认其中的列表。
3. 评审曝光上报提案。接受后由后端实现接口，前端接入上报。
4. 第一批来源已定为 Wikidata，不需要联网的[第 1、2 步](movie-catalog-integration.md#六phase-24-的步骤)已完成，转换程序的[输入与输出](wikidata-adapter-handoff.md)和[取数命令](wikidata-acquisition.md)也已完成。推荐模块的转换程序也已完成，并已合并。500 部试运行也已完成。推荐模块已分析完试运行的数据，[首批 5,000 部](catalog-5000-plan.md#取数结果)也已取完并通过验收。类型词表已签核，Wikidata 的 `store` 和 `display` 已批准。接下来先定下导入方案里[还没有解决的几项](wikidata-import-plan.md#一开始之前)，再执行导入。待复核的 141 部继续隔离。同时评审[元数据契约和其余待决定的事](movie-catalog-integration.md#待决定)。
5. 推荐模块读取导出的文本，用选定的模型生成向量，再导入并测量检索质量，同时评估个性化的权重，并判断[结构化排序的几处异常](structured-ranking.md#发现的异常)。新的排序方法按[排序策略的接口](ranking-strategies.md#接口)接入，用[同一条命令](ranking-strategies.md#比较新旧策略)与现有的策略比较。
6. 集成负责人用真实的 100 条分别评测 `rules` 和 `hybrid`，命令见[离线评测](hybrid-intents.md#离线评测)。根据结果决定是否默认启用混合解析。Gemini 仍未批准，不接入。
7. 公开部署前加上限流和过期数据清理。
