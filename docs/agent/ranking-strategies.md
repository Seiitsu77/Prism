# 更换排序策略与比较新旧算法

更新于 2026-12-23，分支 `feature/agent-backend`。

个性化的排序现在是一个可以单独更换的部分。这里说明怎样接入新的排序策略，后端保证什么，以及怎样用同一条命令比较新旧策略。

**后端没有自己的推荐算法，也没有改变现有结果。** 默认仍是 `off`，原有的 `labels` 和 `semantic` 与之前逐项相同，见[没有改变的证据](#没有改变的证据)。

按这个接口接入的新策略，算法都来自推荐模块：

- `labels_cold_start`：有喜欢时与 `labels` 相同，没有时用 `ColdStart`。规则见[冷启动](personalization.md#冷启动)。
- `structured`、`structured_mmr`：电影用结构化排序，后者另加多样性重排。接入方式和真实目录上的结果见 [structured-ranking.md](structured-ranking.md)。

## 分工

```
PersonalizedEngine ─ 读目录、隐藏喜欢过的、算偏好、检查、记录版本
   │  Context（这次请求的全部信息）
   ▼
Strategy.plan() ──▶ Plan(score, rerank, rests_on)      ← 可以更换
   │
   ▼
backend.domains.recommend_from ─ 核对条件、排序、截断
   │
   ▼
EngineAdapter ─ 逐项检查后才存入快照
```

策略只填 `recommend_from` 留出的两个位置：每个候选的分数，以及可选的重排。条件、隐藏、撤销和存储都不归它管，所以换策略不会影响这些。

## 接口

代码在 `app/personalization/strategies.py`。

**`Strategy`**

| 成员 | 含义 |
|---|---|
| `name` | `PRISM_PERSONALIZATION` 的取值，写进每份列表的 `config_revision` |
| `versions` | 一份列表可能依据的几种排法，和各自的版本。版本接在推荐模块的 `MODEL_VERSION` 后面，写进 `model_version`。其中必须有 `name` 本身，表示按设计工作 |
| `plan(context)` | 决定这次怎样排。返回 `None` 表示没有可用的依据，改用默认排序。没有喜欢过任何作品的用户也会调用它 |

**`Context`**，策略能知道的全部信息：

| 字段 | 内容 |
|---|---|
| `domain` | 频道 |
| `filters` | 筛选条件，格式与契约相同。已经应用过，可以用来决定种子 |
| `liked` | 仍有效、目录里也还有的喜欢，是完整的 `Media`，所有频道，最近的在前 |
| `candidates` | 符合条件、没有被隐藏的全部候选，没有截断，次序没有意义 |
| `profile`、`taste` | 现有的标签偏好，可以不用 |
| `near` | 向量相似度，只有 `semantic` 才有 |

里面**没有**会话、Cookie、时间，也没有收藏、看过和跳过的作品。喜欢和目录相同，列表就相同，不管是谁、什么时候请求。

**`Plan`**

| 字段 | 含义 |
|---|---|
| `score` | 推荐模块的 `ScoringStrategy` |
| `rerank` | 可选，推荐模块的 `RerankingStrategy` |
| `rests_on(列表)` | 说明这份列表依据哪一种排法，返回 `versions` 里的一个词。返回 `None` 表示列表里没有一部与这个人有关，这时改用默认排序 |
| `meant` | 可选。有意用另一种排法时写它的名字，例如 `structured` 在动漫频道用 `labels`。这样日志不会把它记为退回 |
| `for_everybody` | 可选。列表只取决于筛选和候选、与喜欢什么无关时写 `True`，后端就可以[让其他人共用](#并发与共用) |

### 接入一个新策略

1. 公式放在推荐模块。后端只写一个很短的类，把 `Context` 里的内容交给它。
2. 在 `STRATEGIES` 里加一行，并把名字加进 `app/config.py` 的 `PERSONALIZATION`。两处不一致时测试会失败。
3. 只在测试里试用时不用改配置：`create_app(settings, strategy=策略)`。它取代配置里指明的策略，`off` 时拒绝启动。
4. 运行[验证工具](#比较新旧策略)。

`tests/integration/ranking.py` 有两个自编的例子：`Shortest` 只打分，`TakingTurns` 同时打分、重排，并为新用户另有一种排法。它们只用来测试接口。

### 对策略的要求

- **不能记住任何事。** 一个对象同时服务所有请求。
- **结果只由 `Context` 决定。** 不能用当前时间或随机数。需要随机种子时，用固定的值并写进版本，或取自 `filters`。
- **任何会改变列表的改动都要换版本**，包括权重和种子。

### 并发与共用

- **每个进程一次只排一份列表。** 排序只用 CPU，同时排几份不会更快，只会互相拖慢，也拖慢正在读写数据库的请求。读写数据库不受此限制。
- **`for_everybody` 的列表算一次，供后来的人使用**，每个进程最多保留最近的 32 份。目前只有冷启动用到。它对每个名次都要重看全部候选，原来是最贵的一种请求。
- 沿用的条件是**筛选、条数和每一条候选记录都完全相同**。候选仍然每次由数据库决定，所以上架、撤下、更正、改名、收回许可和跳过都自然生效，不需要另外清除。
- 偏好列表不共用，也不保存。

## 后端保证什么

| 情况 | 处理 |
|---|---|
| 分数不是有限的数，或策略抛出异常 | 503，不写入任何内容。同一个请求以后可以重试 |
| 重排放进候选以外的作品、换了作品的资料，或同一部出现两次 | 503 |
| 重排改动了 `evidence` | 503。理由必须来自打分，不能在重排时编出来 |
| 重排后的分数不是降序，或同分时没有按 `item_key` | 503，由原有的稳定排序检查发现。**后端不会替它重新排序** |
| `rests_on` 返回没有登记的词 | 503 |
| 名字或版本不合格式 | 拒绝启动 |

- 重排可以去掉作品（例如同一系列只留一部），列表可以因此变短。
- 重排改变次序时要给出新的分数，例如 `1 / 名次`，与推荐模块的 `ColdStart` 相同。
- **出错时不会悄悄改用默认排序。** 用户看到的是服务暂时不可用，日志里有原因。

第二、三行是这次新增的，因为以前没有用过重排。`recommend_from` 只在重排之前核对条件和隐藏，之后不再核对，所以从别处来的作品会绕过筛选。

## 切换与复现

- 换策略只要改配置并重启，不用处理数据。已经显示的列表不变，下一份列表才用新策略。
- 每份快照记下当时的策略（`config_revision`）、实际的依据（`model_version`）和目录版本，所以**换过策略以后，以前的列表仍能用当时的策略重算**。
- `app/personalization/replay.py` 的 `replay(engine)` 会对库里的每份列表这样做，只读，结果有四种：

| 结果 | 含义 |
|---|---|
| `same` | 作品、分数、理由和版本都相同 |
| `different` | 不同。说明有改动没有换版本，或策略用了 `Context` 以外的信息 |
| `another_version` | 用的是现在没有的策略或版本 |
| `vectors` | 用了向量，没有尝试，[原因](personalization.md#版本与复现) |

要一直能重算，旧版本的代码就得留着。不留也可以，那些列表会记为 `another_version`，内容不受影响。

## 记录什么

每行 `recommendation` 日志里的耗时，单位都是毫秒：

| 要看的 | 字段 | 范围 |
|---|---|---|
| 读取目录 | `catalog_ms` | 查出候选和喜欢的作品 |
| 算偏好 | `profile_ms` | 标签偏好，加上策略的 `plan()`。策略为这个人做的准备都算在这里 |
| 查相近作品 | `semantic_ms` | 只有 `semantic` |
| 排序 | `rank_ms` | 打分、核对条件、排序和重排。改用默认排序时，两次都算在内 |
| 重排 | `rerank_ms` | **新增。** 只算重排自己的时间，包含在 `rank_ms` 里。没有重排时不出现 |
| 引擎合计 | `engine_ms` | 以上各项和检查 |
| 等前一份排完 | `turn_ms` | 见[并发与共用](#并发与共用) |
| 会话读写 | `load_ms`、`save_ms` | 读取会话，保存列表和回应 |
| 接口合计 | `total_ms` | 引擎合计加上会话读写 |
| 排队 | `queued_ms` | 收到请求后等工作线程的时间，**不在 `total_ms` 里**。网络和生成响应的时间只有客户端知道 |
| 退回原因 | `fallback` | [固定的几个词](personalization.md#退路) |

- `strategy` 是 `rests_on` 返回的词，没有个性化时是 `prior`。它与配置的策略同名时 `fallback` 为空，否则写明原因。
- 没有喜欢可用、但策略仍有自己的排法时，两项都会记下。冷启动就是 `strategy=cold_start`、`fallback=no_likes`。
- 日志不含作品键、片名、标签、喜欢了几部、Cookie 和用户说的话。换了策略也一样，有测试检查。

## 比较新旧策略

```powershell
app\.venv\Scripts\python -m app.personalization_validation --strategies labels --films 5000 --output summary.json
```

需要 `PRISM_TEST_DATABASE_URL`，见 [database.md](database.md#测试)。程序建一个随机命名的临时库，结束后删除。5,000 部、三个策略、`--rounds 2` 约 3 分钟；2,000 部、`--rounds 1` 约 1 分钟，适合先看一眼。`--strategies` 可以写多个，**它们面对同一份目录、同样的用户和同样的喜欢**，所以结果可以逐项对比。

它把[上一轮真实目录验证](real-catalog-validation.md)里的检查固定了下来。电影是自编的，但形状照真实目录：13 个类型的比例取自[已公布的汇总](wikidata-import-plan.md#真实的转换结果)，没有主题、标签和质量分，一成多没有类型。导演、制作公司和系列的数量也照真实目录的总数。这样，真实目录上的同分问题在这里也会出现。

加上 `--existing` 时不编电影，改用 `PRISM_DATABASE_URL` 里审核过的目录。测试用户会留在那个库里，所以**库里已经有任何会话时会拒绝**。`semantic` 不能这样用。

### 检查：每个策略都要做到

任何一项不成立，程序就以 1 退出，并列出是哪一项。

| `checks` 里的名字 | 内容 |
|---|---|
| `without_personalisation_likes_change_nothing` | 关闭时，喜欢不影响列表 |
| `liked_films_are_hidden` | 喜欢过的不再出现 |
| `a_full_list_without_repetitions` | 列表是满的，没有重复 |
| `a_fallback_is_the_default_list_and_says_so` | 说是默认排序时，确实与“只隐藏”的列表逐项相同，并写明原因 |
| `asking_again_changes_nothing` | 再问一次，结果相同 |
| `the_same_likes_give_the_same_list` | 喜欢相同，列表就相同，换一个人也一样 |
| `undo_brings_back_the_list_from_before` | 撤销最近一次，回到之前的列表 |
| `undoing_an_older_like_leaves_the_others` | 撤销较早的一次，与只喜欢过其余作品的人相同 |
| `without_likes_it_is_as_in_the_beginning` | 全部撤销，与新用户相同 |
| `a_restart_forgets_nothing` | 换一个新的应用实例，会话、反馈和列表都不变 |
| `likes_of_others_do_not_matter` | 别人的喜欢不影响新用户 |
| `ids_of_others_are_refused` | 用别人的反馈编号或列表编号都是 404，两人的状态不变 |
| `nobody_gets_the_list_of_somebody_else` | 5 人同时请求，各得各的 |
| `filters_apply_to_personal_lists` | 主题和时长条件照常有效 |
| `watched_and_skipped_films_are_hidden` | 看过和跳过的不出现，也不影响偏好 |
| `avoided_genres_stay_away` | 对话里排除的类型不出现 |
| `past_lists_can_be_computed_again` | 本次运行的全部快照都能重算 |
| `the_log_names_no_film_genre_or_session` | 日志里没有作品键、片名、类型、导演、公司和 Cookie |

### 描述：供比较，不判断好坏

`lists` 按喜欢 0、1、3、5 部分别给出全部用户的平均：

| 字段 | 含义 |
|---|---|
| `ranked`、`only_hidden` | 实际的前 10 部，和“只隐藏、不重排”应有的前 10 部，各项指标相同 |
| ├ `fits_the_interest` | 符合本人兴趣类型的比例 |
| ├ `interests_shown`、`share_of_the_weakest_interest` | 有几种兴趣的用户：前 10 部里出现了几成兴趣；最少的那种占几成。只有一种兴趣，或只喜欢 1 部时为空 |
| ├ `repeated_series`、`different_decades` | 同一系列重复出现几部；出现几个年代 |
| ├ `different_genres`、`alike_in_genres` | 出现几种类型；两部之间类型重合的平均比例，0 到 1，越高越单一 |
| ├ `without_genre`、`with_evidence` | 没有类型的比例；带理由的比例 |
| └ `different_scores` | 有几个不同的分数 |
| `changed_by_hiding`、`changed_by_ranking` | 隐藏换掉几部，重排另外换掉几部 |
| `lists_in_another_order_only` | 作品相同、只有次序不同的列表数 |
| `tied_with_the_first_of_50` | 前 50 部里有几部与第一名同分 |
| `in_common_between_two_people` | 兴趣不同的两人有几部相同 |
| `in_common_between_two_choices_of_one_interest` | 兴趣相同、喜欢的作品不同时，有几部相同 |
| `strategies`、`fallbacks` | 各种依据和退回原因的次数 |

另有 `share_of_the_interest`（每种兴趣单独的比例，附目录里的比例和默认列表的比例）、`liked_without_genre`（只喜欢一部没有类型的电影时怎样）、`computed_again`（重算结果的计数）和 `latency`（每一步的 P50 和 P95，几个策略轮流请求）。

用户有 7 种：科幻、喜剧、恐怖、恋爱加战争、科幻加喜剧、恐怖加恋爱加历史，以及只喜欢首页上的作品的人（用来看隐藏的作用）。每种用户重复 `--rounds` 轮，每轮的喜欢不同，但每次运行都一样。

结果是 JSON，`schema` 目前是 `prism-personalization-validation/2`（Phase 2.5B 增加了两项检查、四个字段和两种用户，因此平均值与 `/1` 的不能直接比较）。**里面只有数字和固定的词，没有任何作品。** 字段改变时换编号。

### 现有策略的结果

Phase 2.5A 时测得，用的是 `/1` 的 5 种用户。5,000 部自编电影，`labels`，3 轮，当时的 16 项检查全部通过，271 份快照重算后全部相同：

| | 0 部 | 1 部 | 3 部 | 5 部 |
|---|---|---|---|---|
| 符合兴趣，只隐藏 → 实际 | 15% → 15% | 15% → 92% | 15% → 99% | 14% → 100% |
| 隐藏换掉、重排另外换掉（部） | 0、0 | 0.2、8.3 | 0.6、9.7 | 1.1、9.5 |
| 前 50 部里与第一名同分（部） | 50 | 34.9 | 42.1 | 48.7 |
| 类型重合 `alike_in_genres` | 0.16 | 0.78 | 0.81 | 0.77 |
| 引擎耗时 P50、P95（毫秒） | 8.8、11.6 | 30.8、94.3 | 32.6、105.5 | 33.6、96.7 |

与真实目录上的[诊断](real-catalog-validation.md#诊断)一致：喜欢几部之后几乎全部同分，列表单一。这就是新算法要改进的地方，结构化排序[已经解决](structured-ranking.md#有喜欢)。

- 15 份喜欢 1 部的列表里有 2 份退回默认排序（`no_match`），因为在首页上喜欢的那一部没有类型。
- **类型是随机编的，这些比例不说明推荐质量**，只能用来比较几个策略在同样条件下的差别。
- 耗时在一台开发机上测得，一次只有一个请求，不是生产性能。并发下的表现用 `app.personalization_benchmark` 测，它现在也报告 `rerank_ms`。

### 冷启动的结果

`labels` 与 `labels_cold_start` 面对同样的 5,000 部自编电影，2 轮，全部检查通过，快照都能重算。有可用的喜欢时，两者相同。没有喜欢的用户：

| 首页的 10 部 | `labels`（按编号） | `labels_cold_start` |
|---|---|---|
| 出现的类型 | 6 种 | **12 种**，共 13 种 |
| 两部之间类型重合 | 0.16 | **0** |
| 没有类型的作品 | 20% | 0% |
| 引擎耗时 P50、P95 | 7.3、9.0 毫秒 | **50.5、68.4 毫秒** |

耗时增加是因为每选一部都要把全部候选比较一遍。用真实的服务进程、访问者都没有喜欢过任何作品，测得：

| 1 个进程 | `labels` P95 | `labels_cold_start` P95 | 目标 300 毫秒 |
|---|---|---|---|
| 1 人连续请求 | 15 毫秒，每秒 76 次 | 81 毫秒，每秒 18 次 | 达到 |
| 4 人连续请求 | 43 毫秒，每秒 109 次 | **301 毫秒，每秒 17 次** | 刚好超出 |
| 30 人，平均隔 2 秒 | 22 毫秒 | **403 毫秒** | **不达标** |

- 每格约 8 秒、100 到 900 次请求，没有一次出错。同一台开发机，不是生产性能，P95 会有明显波动。
- **以前新用户很快，能拉低整体的耗时，现在不行了。** 能承受的流量与“每个人都有喜欢”时[差不多](real-catalog-validation.md#多大流量能达标)。
- 条件相同时，所有新用户得到的列表都一样，所以可以把算好的列表留在内存里，目录更新时作废。或由推荐模块加快 `ColdStart` 的选择。**两样都还没有做。**

类型和年代更分散是 `ColdStart` 的设计目标，这里只确认它在服务里照样有效。**新用户是否更喜欢这样的首页，没有验证过。**

### 没有包括的

- 重启用的是同一个进程里的新应用实例，数据库连接和内存都是新的。强制结束服务进程的情况已经在[真实目录上验证过](real-catalog-validation.md#撤销重启和隔离)。
- 只有电影频道，没有主题。主题和跨频道的偏好由 `tests/integration/postgres/test_pg_personalization.py` 和 `app.persona_evaluation` 覆盖。
- 自编电影的导演、公司和系列是随机编的，与类型无关。真实电影里同一位导演常拍同一类型，所以这两项的作用在真实目录上才看得准。

### 看新策略时要注意

- **重排给出 `1 / 名次` 这类分数时，`tied_with_the_first_of_50` 总是 1**，`different_scores` 总是 10。这只说明显示的次序，不说明打分本身能否区分作品。要看同分有没有真正改善，请看 `in_common_between_two_choices_of_one_interest`，或由推荐模块统计重排之前的分数。
- 同一系列只留一部的策略，在作品不够时会给出较短的列表。目录有几千部时遇不到，检查 `a_full_list_without_repetitions` 仍要求列表是满的。

## 与推荐模块的写法是否相容

相容。`ColdStart`、`StructuredTaste`、`distinct_families` 和 `mmr` 都已按这个接口接入，推荐模块的代码没有改动。结果与它自己的 `recommend_movies` 逐项相同，有测试检查。

## 没有改变的证据

- 把改动前的代码（`9139ec5`）与现在的代码放在同一个数据库上，对 `off`、`labels`、`semantic` 和没有向量的 `semantic` 各发 700 个随机请求，两个频道，不同的条件、数量和喜欢。**作品、分数、理由、版本记录和日志字段（耗时除外）逐项相同。**
- 5,000 部自编电影上，喜欢 0、1、3、5 部各测 480 次，`labels` 的引擎耗时 P50 前后相差不超过 0.6 毫秒，P95 相差不超过 1 毫秒，在测量误差之内。
- 原有的测试没有因为这次改动而修改预期结果。
- **接入结构化排序之后又做了一次**：与 `28e05a8` 比较 `off`、`labels`、`labels_cold_start`、`semantic` 和没有向量的 `semantic`，各 700 个随机请求，逐项相同。

## 接入前要决定的

产品负责人已于 2026-12-23 决定前三项：

1. ~~没有喜欢的用户用不用新的排法。~~ **已决定（2026-12-23）：改用冷启动**，已接入，见[上文](#冷启动的结果)。
2. ~~探索用的种子要不要因人或因时间而变。~~ **已决定：保留固定、可重放的种子**，只取自筛选条件，所以所有新用户看到同一份列表。以后要让每个人或每次访问不同，得先决定用什么、怎样记录，否则以前的列表无法重算。
3. ~~动漫频道怎么办。~~ **已决定：暂时保留 `labels`。** 用 `Plan.meant` 说明这是有意的，不记为退回。
4. **旧版本的代码留多久**，还没有决定，见[切换与复现](#切换与复现)。
