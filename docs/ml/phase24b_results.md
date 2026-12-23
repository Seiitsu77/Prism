# Phase 2.4B · Wikidata 合成交接与冷启动评估

**只验证格式、统计口径与排序行为。** 所有影片、引用编号、评分和曝光标记均为自编。没有联网取数、训练模型、写入数据库或调整线上策略。完整词表、转换规则与接入方式见[媒体模型](schema.md)，授权边界见[来源台账](data_sources.md)。

## 输入输出

[交接示例](../agent/wikidata-adapter-handoff.md)的两份期望对象除 adapter 升至 wikidata-movie-3 外逐字段一致。五片修复和候选分层另见[缺失诊断](wikidata_missingness.md)。Q900001 的两个年份取 2019，6,210 秒向上取整为 104 分，主标题“灯塔里的钟”，原名“The Lighthouse Clock”，导演“林远”，类型“悬疑”，系列 Q900400，语言 en。下面另给出一条由实际适配器生成的独立示例。每段为完整的一行 JSONL。

### entities.jsonl

```json
{"schema_version":1,"item_id":"Q910008","referenced":{},"provenance":{"snapshot":"synthetic-wikidata-v1","retrieved_at":"2026-12-20T00:00:00Z","revision":"910008","license":"synthetic"},"entity":{"id":"Q910008","type":"item","labels":{"zh":{"language":"zh","value":"纸城910008"}},"claims":{"P136":[{"type":"statement","rank":"normal","mainsnak":{"snaktype":"value","property":"P136","datavalue":{"type":"wikibase-entityid","value":{"entity-type":"item","id":"Q900200","numeric-id":900200}}},"qualifiers":{}}],"P921":[{"type":"statement","rank":"normal","mainsnak":{"snaktype":"value","property":"P921","datavalue":{"type":"wikibase-entityid","value":{"entity-type":"item","id":"Q900600","numeric-id":900600}}},"qualifiers":{}}],"P577":[{"type":"statement","rank":"normal","mainsnak":{"snaktype":"value","property":"P577","datavalue":{"type":"time","value":{"time":"+2019-00-00T00:00:00Z","precision":9}}},"qualifiers":{}}],"P2047":[{"type":"statement","rank":"normal","mainsnak":{"snaktype":"value","property":"P2047","datavalue":{"type":"quantity","value":{"amount":"+98","unit":"http://www.wikidata.org/entity/Q7727"}}},"qualifiers":{}}]}}}
```

### catalog.jsonl

```json
{"item_key":"movie:wikidata:Q910008","title":"纸城910008","provenance":{"snapshot":"synthetic-wikidata-v1","retrieved_at":"2026-12-20T00:00:00Z","revision":"910008","license":"synthetic","adapter":"wikidata-movie-3","semantic_fields":[],"dataset":"wikidata","source_revision":"synthetic-wikidata-v1"},"domain":"movie","source":"wikidata","external_id":"Q910008","original_title":null,"alternative_titles":[],"description":null,"genres":["悬疑"],"themes":["心理博弈"],"tags":[],"creators":[],"studios":[],"release_year":2019,"family_id":null,"quality_prior":null,"popularity":null,"rating_count":null,"episodes":null,"minutes":98,"platforms":[],"metadata_json":{},"schema_version":1}
```

### presentations.jsonl

```json
{"schema_version":1,"item_key":"movie:wikidata:Q910008","source":"wikidata","provenance":{"snapshot":"synthetic-wikidata-v1","retrieved_at":"2026-12-20T00:00:00Z","revision":"910008","license":"synthetic","adapter":"wikidata-movie-3"},"original_title":null,"original_language":null,"release_year":2019}
```

展示资料只有年份可用时仍可输出。若三项都不可用则跳过该展示行。Q900600 的 P921 证据独立提供“心理博弈”，删除 P921 后不保留该主题。

## 合成批次解析验收

在仓库根目录执行 `python -m tests.ml.check_wikidata_import`，解释器需已有后端解析依赖。本机用 `ml/.venv/Scripts/python.exe`。命令在临时目录生成 7 行输入，分别用两个新输出目录转换，逐字节对比，调用 `app.catalog.records.parse_records` 和 `parse(..., PresentationRecord, ...)`，最后检查展示键包含关系。未调用数据库导入。

| 项目 | 行数 |
| --- | ---: |
| accepted / catalog | 6 |
| skipped，无合格标题 | 1 |
| malformed / duplicate | 0 / 0 |
| presentations | 3 |
| 目录拒绝 / 展示拒绝 / 孤立行 | 0 / 0 / 0 |
| 未映射类型 Q999900 | 2 部 |

异常批次另在回归测试中加入坏结构、空行、重复 JSON 键、重复作品和断点恢复。上表不包含这些特意构造的异常。

## 评分和元数据诊断

命令与固定输入见[复现步骤](schema.md)。截至 2026-12-22，按首次接收的 6 个不同作品键计数。P444 取最高有效等级声明。has_statement 计有具体输入值的作品，rated 要求显式 x/y 或 x% 且范围合法。单独的数字不推断量表。P447 仅确定提供方，P459 独立判断方法。样例 Q900700、Q900701、Q900702 分别代表观众、影评人和认可百分比。百分号本身不能判断受众。方法或来源不明仍可计有格式的分值，但必须另报不确定性。不同量表没有混合平均，第三方分数和票数不进目录。

| 指标 | 影片数 / 6 | 覆盖 |
| --- | ---: | ---: |
| 有 P444 输入值 | 4 | 66.67% |
| 至少一个可解析评分 | 3 | 50.00% |
| P447 提供方 Q930001 | 2 | 33.33% |
| P447 提供方 Q930002 | 2 | 33.33% |
| 观众 / 影评人 / 认可百分比 | 2 / 1 / 1 | 33.33% / 16.67% / 16.67% |
| 有非负整数票数 P7887，含一次零票 | 2 | 33.33% |
| 有有效日级时间 P585 | 2 | 33.33% |
| 有歧义或冲突 | 2 | 33.33% |

提供方与方法允许交叉。按 P444 原值及限定符去重后，可解析声明中 365 天内 3 条、更旧 1 条、日期未知 1 条。未来日期单列，不计为新鲜。诊断发现 1 条重复、1 组相同提供方与方法和时间下的分值或票数不一致、2 条量表不明或非法值，后两条也缺来源与方法。未知不补零。覆盖按信息存在性计算，不给冲突值背书。

| 分组 | 影片数 | 有有效格式的评分 | 有票数 |
| --- | ---: | ---: | ---: |
| 2019 | 2 | 2 | 1 |
| 2023 | 1 | 0 | 0 |
| 年份未知 | 3 | 1 | 1 |
| 悬疑 | 2 | 1 | 1 |
| 科幻 | 1 | 1 | 0 |
| 喜剧 | 2 | 1 | 1 |
| 类型未知 | 1 | 0 | 0 |

多类型按各组计入。主标题 6/6，类型 5/6，年份 3/6，原名、导演、公司、系列、原始语言、主题与时长各 1/6。一部含 2 个 Wikipedia 语言站点和 1 个去重 P166 奖项编号，其余五部均未观察到。站点统计按语言形式的 wiki 站点键并排除非百科工程，是离线近似。同一奖项多次授予只计一个编号。两项都不衡量质量。

## 冷启动对照

执行 `python -S -m ml.cold_start_benchmark --repeats 40`。同一组 500 部合成电影按类型聚集分配编号，再用固定置换交错分配编号。为测试弱元数据，一部分影片缺年份或时长。各布局分别比较默认先验、先验加现有系列去重、可选冷启动。三种策略共用相同目录与请求。

- 每种布局固定 12 个场景。无上限、95 分钟、120 分钟交叉无主题、悬疑或科幻或喜剧、动作或犯罪或战争、恋爱。带时长上限时每 13 项排除一项。每次请求 10 部。最低容量场景在系列去重后只有 8 或 9 部，按实际合格容量返回。
- 每个场景先验证一次，再重复 40 次，结果必须相同。每个布局和方法计时 480 次，共 2,880 次。延迟为 Python 3.13 本地内存目录的完整 recommend_from 请求，按最近秩取分位数，排除构造目录与统计开销。冷启动用过滤条件的稳定 JSON 作 salt。
- 类型覆盖为每个列表不同类型数除以该场景合格候选的类型并集大小，再按场景平均。目录覆盖为跨场景不同推荐键数除以 500。多样性为列表内两两类型集合的平均 Jaccard 距离。年代是每列表平均已知十年段数。系列重复统计同列表里相同已知系列超出首部的次数。违规检查频道、过滤词、排除、未知时长及上限。返回、重复和违规按 12 个场景各计一次。
- 合成目录每五部有一部独立标记为高曝光。冷启动使用可配置的软限制。未读取站点、奖项或第三方热度。高曝光列是各列表标记占比的平均值。真实环境没有经批准的标记时不应假定此项有效。

| 编号 | 方法 | 返回 | 类型覆盖 | 目录覆盖 | 多样性 | 年代 | 高曝光 | 系列重复 | 违规 | P50 ms | P95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 聚集 | 先验 | 120 | 50.47% | 7.40% | 0.2833 | 2.67 | 23.33% | 32 | 0 | 0.1001 | 0.1234 |
| 聚集 | 先验加系列去重 | 118 | 44.92% | 7.40% | 0.3117 | 2.83 | 26.67% | 0 | 0 | 0.2881 | 0.6934 |
| 聚集 | 冷启动 | 118 | 91.74% | 16.40% | 0.7333 | 6.17 | 20.83% | 0 | 0 | 0.6876 | 3.7414 |
| 交错 | 先验 | 120 | 66.56% | 13.60% | 0.6352 | 4.58 | 22.50% | 4 | 0 | 0.1137 | 0.1294 |
| 交错 | 先验加系列去重 | 119 | 63.78% | 13.40% | 0.6229 | 4.67 | 22.87% | 0 | 0 | 0.2892 | 0.5835 |
| 交错 | 冷启动 | 119 | 92.44% | 15.80% | 0.7380 | 6.17 | 18.70% | 0 | 0 | 0.7191 | 3.4564 |

冷启动在两种布局中均提高类型、目录和年代覆盖，减少对编号顺序的依赖。相对先验，P95 增加约 3.62 和 3.33 ms。它在整个可用候选集上进行逐位选择，会更慢。系列去重本身也可能降低类型覆盖。该对照是多种设计一起变化的结果，不分解各信号的独立贡献。没有用户标签、点击、满意度或真实曝光数据，不能据此判断相关性改善、线上性能或真实热门偏差。
