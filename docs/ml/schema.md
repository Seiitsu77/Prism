# Phase 2.4B · 媒体模型、Wikidata 双文件与无评分目录

## Wikidata 转换契约

实现遵循[交接规格](../agent/wikidata-adapter-handoff.md)与[许可边界](../agent/source-permissions.md)。2.4B 使用自编记录。2.4C 仅分析采集端给出的两份本地快照，见[真实样本报告](phase24c_results.md)。原 `Media`、`normalize(row, *, snapshot)`、`to_database_record()`、公开排序与 `MODEL_VERSION` 保持原样。入口为 `ml.adapters.WikidataMovieAdapter`，Wikibase 语句读取和词表见 `ml/wikidata.py`。适配器版本 `wikidata-movie-3`。本版按后端采集交接 `3084fb1` 补齐多原名和 Wikimedia 语言代码回退。

在仓库根目录运行。PowerShell 用 ASCII 写入仅含 JSON 转义的合成样例，避免旧版重定向默认 UTF-16。示例目录为一次性本地临时目录。

```powershell
$dir = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $dir | Out-Null
python -S -m ml.wikidata_fixture | Set-Content -Encoding ASCII -LiteralPath "$dir\entities.jsonl"
python -S -m ml.ingest wikidata "$dir\entities.jsonl" --snapshot synthetic-wikidata-v1 --output-dir "$dir\batch"
python -S -m ml.wikidata_audit "$dir\entities.jsonl" --snapshot synthetic-wikidata-v1
python -S -m ml.wikidata_diagnostics "$dir\entities.jsonl" --snapshot synthetic-wikidata-v1 --as-of 2026-12-22
```

- 输入为 UTF-8 JSONL，每行一个 v1 信封。拒绝重复 JSON 键、空行、NUL、非有限数、未配对代理字符、非正整数形式的 QID、非 item、研究来源标记、快照不符和无时区的获取时间。QID 仅可为大写 Q 加首位非零的 ASCII 数字。**以 item_id 建键**，合并后仍保留旧键，当前 entity.id 若不同另存 metadata_json.entity_id。不同旧键不按同名或重定向合并。取数方负责筛选电影。
- 输出目录必须尚不存在，父目录须存在。命令在同一文件系统暂存 `catalog.jsonl` 与 `presentations.jsonl`，两文件关闭后一起重命名。已有目录不混写。JSON 键排序、UTF-8、LF、保留有效行顺序，文本列表按 NFC 和空白规范化后去重排序。只有成功写入目录的行可生成展示记录。首次有效键胜出，重复键不补写展示资料。支持 `--after N` 重扫去重，输出仅含增量。Wikidata 自动用数据库记录形式，程序调用可传 `presentations=` 独立文本流。旧来源的 CLI 仍写标准输出。
- 标准错误汇总 accepted、skipped、duplicate、malformed、presentations 和 `unmapped_P136:Q…` / `unmapped_P921:Q…`，未知编号按每个接收作品每种属性一次计数。重复或坏行退出 1，保留有效子集供检查，不应直接发布。文件或参数错误退出 2。跳过缺标题的记录不报错。
- 目录来源合并顺序为输入 provenance、适配器版本、Media 数据库导出来源。因而 dataset=wikidata，source_revision 为 snapshot，semantic_fields 为空，原 revision、retrieved_at、url、license 和扩展属性保留。展示资料只附输入来源和 adapter。采集端的 `provenance.review` 原样进入作品和已生成的展示资料，保留列表顺序与内容。它不参与标题、分层或排序，转换成功不等于通过人工复核。来源声明不能授权。导入顺序为先作品后展示，本轮只调用解析器。

### 属性规则

每个属性先选 preferred，若无则选 normal，不用 deprecated。somevalue、novalue、无效值或缺引用按未知处理，不用普通等级回填已选的首选等级。重复值去重。字段不能推断时用 null 或空列表。

| 输入 | 输出及冲突处理 |
| --- | --- |
| labels、P1476、aliases | 标题按 zh-hans、zh-cn、zh-sg、zh-my、zh、zh-hant、zh-tw、zh-hk、zh-mo、其他 zh 变体、语言为 zh 或 zh-* 的 P1476、en、其他 en 变体、唯一 P1476、原语言标签（先完整代码再基础语言）、mul、剩余合法语言标签选取。变体和最终回退按小写代码字典序。跳过空白、语言声明与键不一致、und、zxx 及格式无效的标签。多个不同原名则 original_title 为空。没有可用标签时按下方规则从原名中选择展示标题。无可用标题才跳过。不翻译或拼接片名。仅保留最多 200 字符的中文别名 |
| P136、P921 | 分别查独立的类型、主题编号表。仅输出 v1 受控词。不会从片名、类型或主创猜主题，未知项不转成 tags。description、episodes 为空，tags、platforms、relations 为空列表，无语义文本 |
| P57、P272、P161 | 导演进入 creators，制作公司进入 studios。引用名依中文优先级、mul、en 取值，无名字跳过，公司名不超过 200 字符。演员编号另存 metadata_json.cast_ids，不混入导演 |
| P179 | 唯一系列编号进入 family_id。多个不同编号置空。不推断前传、续集或改编关系 |
| P577 | 正年份 1–9999，精度至少为年，允许月日为 00。多个有效值取最早年份 |
| P2047 | 秒 Q11574、分 Q7727、小时 Q25235 用精确有理数换算后向上取整，取有效剪辑中的最大值，减少超时风险。未知单位、非正数或超出 32 位正整数按未知处理 |
| P364、P305、P218 | 展示字段 original_language 取单一语言条目的 P305 优先，无可用声明时用 P218。只接受语言、可选文字和地区的严格大小写形式。多个语言、不同代码、zxx、und、mul 或格式无效置空 |
| P166、P345 | 去重获奖条目编号存 metadata_json.award_ids。唯一有效 IMDb 作品编号（tt 加至少七位数字）存 imdb_id。只留标识，不跨来源请求或拼接数据 |
| P444 及限定符 | 仅离线诊断。分数接受显式分母或百分号，分子的小数点可为点或逗号，不解释千位分隔符。不写分值、投票数或提供方到模型。quality_prior、rating_count、popularity 一律为空，不把无评分当低质量 |

**原语言查找**　仅对唯一的 P364 语言条目查找标签。先尝试 P424 的 Wikimedia 代码（多个按小写代码排序），再尝试各自唯一且有效的 P305、P218，最后按同样顺序尝试基础语言。P424 与标签键使用相同语法，接受两至三位小写 ASCII 字母和可选的连字符分段（每段 1–8 位 ASCII 字母或数字），也接受 simple。排除 und、zxx 和作为原语言的 mul。只校验语法和本地标签存在性，不查外部注册表。P424 不写入 original_language，也不能单独触发展示行。

**没有可用标签**　P1476 有多个不同文本时，优先选符合上述原语言顺序的声明，再按有效语言代码、规范化文本的字典序选择。缺失或无效语言代码的非空文本在最后。相同文本按 NFC 与空白规范化去重后仍可成为唯一原名。中文原名与英文标签同时存在时中文原名优先，有中文标签时仍优先使用中文标签。

展示资料严格只有 schema_version、item_key、source、original_title、original_language、release_year 和 provenance。原名用规范化结果，长度上限 300，年份为 1870 至当前 UTC 年的下一年。越界字段单独置空，三项全空时不写。正常批次在相同规则和年度边界下可逐字节重现。年度跨越可能改变未来年份的展示资格，目录不受此限制。

### 完整词表 v1

下表编号只在 `synthetic-` 自编快照命名空间中生效，不得作为真实实体映射。交接文档单条样例还支持同时满足 Q900200 与引用中文“悬疑片”的示例。普通实体的来源名称不直接写入可筛选字段。

| P136 合成编号 | 类型 | P921 合成编号 | 主题 |
| --- | --- | --- | --- |
| Q900200 | 悬疑 | Q900600 | 心理博弈 |
| Q900201 | 推理 | Q900601 | 悬疑 |
| Q900202 | 科幻 | Q900602 | 推理 |
| Q900203 | 奇幻 | Q900603 | 科幻 |
| Q900204 | 冒险 | Q900604 | 奇幻 |
| Q900205 | 恋爱 | Q900605 | 冒险 |
| Q900206 | 喜剧 | Q900606 | 热血 |
| Q900207 | 运动 | Q900607 | 治愈 |
| Q900208 | 音乐 | Q900608 | 恋爱 |
| Q900209 | 历史 | Q900609 | 喜剧 |
| Q900210 | 战争 | Q900610 | 日常 |
| Q900211 | 犯罪 | Q900611 | 校园 |
| Q900212 | 恐怖 | Q900612 | 运动 |
| Q900213 | 动作 | Q900613 | 音乐 |
| Q900214 | 纪录 | Q900614 | 历史 |
| Q900215 | 剧情 | Q900615 | 战争 |
| Q900216 | 动画 | Q900616 | 犯罪 |
| — | — | Q900617 | 恐怖 |

两类词可以同名，只有相应属性的证据才能分别写入。同一字段不超过 20 项，每词不超过 50 字符。相对助手现有 18 词，新增动作、纪录、剧情、动画。真实编号对照尚待审核。显式传 `--vocabulary <文件>` 完全替换示例对照，诊断和转换须使用同一版本。不能从实体自身注入映射。

### 可审核的编号表

[词表草案](../../ml/wikidata_vocabulary.json)含正整数 version、P136 和 P921 两个独立对象。每个 QID 的 term 必须属于对应词表，basis 记录审核依据或待核对事项。proposed 只进入核对清单。verified 另需非空 reviewer，审核人核对本地条目定义、修订号、属性、中文等价范围和反例，写入依据及审核角色，将 version 递增后提交评审。程序只校验格式，不代替人工判断。

- v2 草案有 15 个 P136 和 9 个 P921 候选，全部未核验。相对 v1 新增 11 个类型候选和 6 个主要题材候选。即使标签完全同名也不启用。显式加载草案后可用映射为零，不能用它替换合成基准词表来复现合成结果。
- 保留旧版显式可信文件 `{"P136":{"Q900200":"悬疑"},"P921":{"Q900600":"心理博弈"}}` 的已审核字符串语义。编号为虚构。新审核流程不应使用该简写。两种格式不可混写。重复键、非法 QID、未知状态、缺审核字段或越界词会拒绝整个配置。
- 两份输出均记录 adapter。新表版本形如 `wikidata-movie-3+v2+<规范化 JSON 的 SHA-256>`，包括提案变化。旧表保留仅追加摘要的形式。转换规则或内置表变更需更新适配器版本。未映射多语言清单、分层和缺失统计的命令见[离线审计](wikidata_missingness.md)。

### 无评分可选策略

```python
from backend.domains import recommend_from
from backend.domains.cold_start import ColdStart

policy = ColdStart(salt="movie-browse-v1")
items = recommend_from(
    catalog=provider, filters={"domain": "movie", "themes": [], "max_minutes": 120},
    excluded=[], limit=10, score=policy.score, rerank=policy.rerank,
)
```

只在调用方显式选择无评分浏览时注入。检索器先提供候选，原有引擎执行频道、主题、时长、排除和重复键过滤。策略使用稳定 BLAKE2b 排序打破多样性同分，salt 可由规范化的浏览场景生成，不需要用户标识。每一步扫描所有尚可选的候选，按以下两项的加权和贪心选取。每个类型贡献 1/(1 + 已选该类型数)，对本片类型取平均。年代按十年分桶，贡献 1/(1 + 已选同年代数)。genre_weight、era_weight 默认均为 1。缺失字段没有该项奖励，可能不利于信息稀少影片。系列按频道、来源和 family_id 去重，未知系列不互斥。

可选 prominent_keys 为调用方另行批准的高曝光键集合，默认空。prominent_interval 默认 5。前 k 项的软目标上限为 ceil(k/5)，超出时先考虑其他合格作品，别无选择时可补位。没有可信集合时只能避免主动偏好热门条目，无法保证真实热门曝光。策略不读取评分、获奖数、站点链接或先验。返回分为名次倒数，供顺序展示，不代表质量。证据仅保留真实匹配词。完整候选先排序再逐个产生结果，成本约为 O(N log N + KN)（忽略标签数），最后由 rank 截取所需前缀。检索与重排仍可独立替换。未来个人重排应在相同边界内接收授权画像，不在本轮引入。

[合成评估与输入输出示例](phase24b_results.md)

### 首批 5,000 部电影

[v3 草案](../../ml/catalog_5000_vocabulary.json)独立于 v2，13 个精确 P136 编号已在 [v4 正式词表](../../ml/catalog_5000_approved_v4.json) 中获批，v3 保持 proposed，P921 为空。可审核类型集合比合成词集多一个独立词「惊悚」。合成编号不变，不从恐怖、悬疑、题材或别名补全。普通加载器忽略 proposed。仅 [离线预览](phase24d_results.md)在内存中模拟全部 13 项，正式转换显式加载经[逐项签核](genre_signoff.md)的 v4。审核记录的格式校验不能代替人工核实。

## 既有媒体模型与接入边界

## 内部记录

`backend.domains.media.Media` 是冻结的 Python 数据类。所有记录带版本，实例化时执行校验。`record()` 输出内部导入记录，不可作为 v2 响应。所有代码依赖 Python 3.10+ 标准库。

| 字段 | 内部约束与含义 |
| --- | --- |
| item_key、domain、source、external_id | 键为 `domain:source:id`，至多 128 个字符，后三个字段从键单向派生。频道为 anime、movie、tv 或 game。源为小写 ASCII 字母、数字、下划线或短横线，外部编号保留为字符串。数值源适配器把正整数编号规范成十进制 |
| title、original_title、alternative_titles、description | 主标题必填，原名和简介可空。文本统一 NFC，清理首尾并折叠空白，保留多语言和大小写 |
| themes、genres、tags、creators、studios、platforms | 与别名一样使用去重、按 Unicode 码点排序的字符串元组，缺省为空，表示无可用标签。互不自动推断，保留字段边界 |
| release_year、episodes、minutes | 年份 1 至 9999。集数适用于动漫和剧集，分钟适用于非游戏。可缺省。内部保留 0，v2 时长只允许正数或空。上限包含边界，0 和未知在有上限时均排除 |
| family_id、relations | 系列号仅在同频道同来源内比较。关联为完整作品键列表，不从同名、数字尾号或系列布尔值推断关联类型 |
| quality_prior、popularity、rating_count | 可空。先验为 [0,1]，热度非负有限，计数为非负整数。外部十分制评分除以 10，仅为尺度转换。没有跨来源校准。缺失先验在先验排序时回退到 0，记录中仍为 null |
| metadata_json、provenance、schema_version | 扩展元数据为可空的规范化 JSON 对象字符串。来源由键确定，provenance 含不可空的 snapshot 和语义字段许可清单。版本为整数 1。不要把原始响应、身份、密钥或私人文本塞进扩展字段 |
| semantic_text | 由受信配置和字段内容派生，不接受输入记录提供的成品或授权声明。未授权或无内容返回 null |

## 本地转换

从仓库根目录执行。仅处理自建合成文件或已经逐用途批准的本地输入，复核[数据来源](data_sources.md)。以下是命令模板，示例路径不会自动创建或下载。下列旧来源输出到标准输出，使用 UTF-8。不要把外部结果写入仓库、演示目录或外部日志。

```powershell
python -m ml.ingest synthetic .\samples.jsonl --snapshot fixture-1
python -m ml.ingest bangumi .\subject.jsonlines --snapshot approved-archive-1
python -m ml.ingest tmdb .\movie-details.jsonl --snapshot approved-details-1
python -m ml.ingest movielens .\movies.csv --snapshot research-32m
python -m ml.ingest tmdb .\movie-details.jsonl --snapshot approved-details-1 --after 100
python -m ml.ingest tmdb .\movie-details.jsonl --snapshot approved-details-1 --database
```

- 合成 JSONL 每行一个构造参数对象，例如 `{"item_key":"movie:synthetic:8","title":"光之匣","tags":["谜题"],"minutes":98}`。合成来源限 demo、synthetic、test。仅对原创合成字段启用语义文本。
- Bangumi 每行一个 Subject。只取整数 type 2。优先 name_cn，缺失时回退 name。tags 与 meta_tags 归入标签，可接受字符串或带 name 的对象。没有读取章节表，不由平台、标签或系列标识猜测集数。日期接受完整日历日期，空值和全零日期视作未知。
- TMDB 每行一个解包的电影详情对象，优先 title，回退 original_title。适配 runtime、genres、production_companies、belongs_to_collection 等可选字段，不接收搜索分页信封。外部记录不生成语义文本。
- MovieLens 只读取表头严格为 `movieId,title,genres` 的 UTF-8 CSV。末尾括号年份与片名拆开。输出研究专用 ResearchMovie，带 research_only 标记，不能作为 Media 使用。保持独立目录、访问权限和保留策略，不接入公开 CatalogProvider。
- 诊断只输出逻辑记录号与问题类别到标准错误。记录号从 1 开始，CSV 不计表头。首次有效键胜出，重复或坏行不覆盖，已知非动画条目跳过。正常退出 0，重复或坏行退出 1，文件、表头、致命 CSV 格式或参数问题退出 2。失败时可能已经流出部分结果，核对后才能发布完整批次。
- 增量设计以不可变文件、来源、snapshot、模式版本和最后已确认逻辑记录号为检查点。`--after N` 重扫前 N 条重建去重集合，仅发出后续记录，内存随不同键数增长。调用方应核验文件摘要并原子保存进度。换快照从头读取，以来源和键对比变化，在暂存区处理新增、更新与删除。当前没有持久写入或自动删除。

## 数据库导出

默认 `Media.record()` 与 CLI 保留原始记录中的零时长、JSON 字符串和未分类关联。`Media.to_database_record()` 与 CLI 的 `--database` 输出可直接序列化的 `media_items` 列值，按 API 分支提交 `6421fb2` 的迁移 0001 核对，不连接或写入数据库。数据库负责时间戳，API 团队负责实际导入、事务及授权检查。

- 未知和零集数、分钟数输出 JSON null，正数不变。原始零值在 `provenance.raw_durations` 另存。评分次数为 0 时保持 0。
- `metadata_json` 解析为对象，缺省为 `{}`。`creators` 和各个文本数组输出列表。保留来源及外部编号，`provenance` 保留 snapshot 与 semantic_fields，补充 dataset（来源名）与 source_revision（调用方提供的 snapshot）。传入可追溯的来源修订号。
- 不导出 semantic_text 列。未分类的关联键放在 `provenance.untyped_relations`。没有明确方向和关系词时不生成 `media_relations` 行。MovieLens 研究记录不能使用数据库导出模式。

## 推荐接口

公开函数 `backend.domains.recommend(*, filters, limit, excluded)` 仍只处理 anime、movie，固定使用三部合成作品。公开响应仅包括 item_key、title、score、evidence 和本频道的 episodes 或 minutes。API 负责快照、身份和从已看等状态生成完整排除键列表。排除某部作品不会自动排除同系列其他作品。

内部 `recommend_from` 组合下列可调用接口，均以请求为作用域，不修改共享契约。

| 接口 | 输入与返回 | 当前实现与扩展 |
| --- | --- | --- |
| CatalogProvider | 无参数 → Media 迭代器 | 只读目录。未来由服务端注入已授权的快照 |
| CandidateRetriever | provider、domain → Media 迭代器 | scan 枚举本域。查询、索引和允许的个人特征可绑定在检索器实例中。内容、ALS、稠密向量和多路召回可以分别运行 |
| ScoringStrategy | Media → Score(value, evidence) | 默认 prior 保留示例顺序。TagSimilarity 对兴趣集合与作品标签集合计算 Jaccard，空并集得 0。证据只保留实际命中的类型、主题和标签 |
| RerankingStrategy | 有序 Hit 列表 → Hit 迭代器 | 默认原序。distinct_families 按系列保留首个合格作品，不合并系列未知项。未来 MMR 若改变顺序，须先处理 v2 对分数顺序的约束 |

检索后重新检查频道、完整排除键、长度和主题。`match_themes` 在 themes、genres、tags 的并集中做 NFC 与空白规范化后的精确匹配，保留大小写，不查标题或简介，不推断同义词。三个字段保持独立。非空主题至少命中一个，证据只列实际命中的请求词，去重后按码点排序。无主题过滤时，评分器证据也必须存在于上述字段中。重复键保留最高分，同键同分保留首条。按分数降序、完整键升序，随后可选系列筛选，再截断。当前只把满足 v2 排序的策略用于公开接口。

API 可从 `backend.domains` 导入 `MODEL_VERSION`，将公开排序规则与内置目录版本 `prism-prior-2.1.1` 记入快照。改变这些规则或目录时显式更新常量，独立于 schema_version 和每批来源修订号。公开 items 结构不变。

## PostgreSQL 与 pgvector 提案

以下保留早期设计建议供讨论。实际导出以本页“数据库导出”所述迁移为准。推荐模块不建表或修改 API。

| 建议表 | 键、列及边界 |
| --- | --- |
| media_items | item_key 主键，唯一 (domain, source, external_id)，校验三段一致。标题、原名、简介、系列号为 text，别名及标签等为 text[]，年份、时长、计数为可空整数，先验与热度为浮点，metadata_json 解析为 jsonb，另存 schema_version |
| media_relations | (item_key, related_key) 唯一，引用媒体键。未知目标先暂存。未来关系类型经评审再扩充 |
| media_provenance | (item_key, snapshot) 唯一，存来源修订、字段许可、审核依据、保留期限和撤回状态。保留当前有效快照指针 |
| media_embeddings | (item_key, snapshot, builder_version, model_version, text_digest) 唯一，记录维度、距离约定和 vector(d)。不同维度与模型版本隔离查询和索引。仅在授权允许时保存 semantic_text |
| 隔离研究库 | 研究目录、群体交互和实验拆分清单独立管理，不与以上线上表共用视图、候选或向量索引 |

语义文本按 title、original_title、alternative_titles、themes、genres、tags、description 固定顺序，仅拼接逐字段授权的非空值。每行带字段名，多值以 ` | ` 分隔。未来可定义 `encode(texts, model_version) -> vectors`，保持输入顺序并检查维度和有限性。存储侧提供 `neighbors(domain, snapshot, model_version, vector, k) -> [(item_key, distance)]`。按授权和版本过滤并回查目录，召回距离不直接充当公开分数。更新文本、模型或权限时使旧索引失效，撤回时同步处理缓存与衍生物。

以上向量通道可完全禁用。协同过滤的物品因子与用户因子有独立的模型版本和维度。在线偏好更新可选结构化特征或经批准的向量，由去重且可撤销的明确反馈驱动。跨域仅传可迁移特征，算法选择与融合参数由[受控实验](offline-experiments.md)决定。
