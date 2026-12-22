# Phase 2.1.1 媒体模型与接入边界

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

从仓库根目录执行。仅处理自建合成文件或已经逐用途批准的本地输入，复核[数据来源](data_sources.md)。以下是命令模板，示例路径不会自动创建或下载。输出到标准输出，使用 UTF-8。不要把外部结果写入仓库、演示目录或外部日志。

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
