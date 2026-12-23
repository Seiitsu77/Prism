# Phase 2.4D · 正式目录交接与预览复核

**给 Claude 的交接**　[产品负责人已签核 13 个 P136 类型](genre_signoff.md)。正式转换采用 [v4 词表](../../ml/catalog_5000_approved_v4.json)，保留未激活的 v3 草案供复现。主目录快照为 `wikidata-2026-12-23`，P921 暂缓。以下文件仅在本机，未提交 Git，未导入数据库。

| 绝对路径 | 字节 | SHA-256 |
|---|---:|---|
| `C:\Study\Toy project\Prism\prism-codex\ml\raw\catalog-5000-v4\catalog.jsonl` | 5,722,631 | `4c8361373f026852f0a35a120edef1e36efd2a5bc128740f3fae3c573b8a06a2` |
| `C:\Study\Toy project\Prism\prism-codex\ml\raw\catalog-5000-v4\presentations.jsonl` | 2,283,099 | `3607324de09cfeb8798c8a802c75b565a770da4a3fe05fa802366fc441ebc9c4` |

两端正式来源标识为 `wikidata-movie-3+v4+a9c077102d509218153c657a9fe090a3039518842e1f5367c4a00ae552d4ceb9`。末段是加载器对规范化词表内容计算的摘要。对照预览时，先分别校验预览和正式标识，再将预览标识替换为正式值，按正式 JSONL 规则序列化。10,000 行按原顺序逐字节比对，差异为 0。预览汇总与正式双文件的 13 项类型计数完全一致。

**已验证**　5,000 对完整记录，4,458 部有类型，542 部无类型，零拒绝，零孤立。元数据覆盖不代表推荐效果。已知限制是仅按「恐怖」标签排除时，缺少 Q200092 的恐怖子类型可能漏过滤，本轮不扩词。

## 输入和隔离

使用后端分支 `a5bb261` 的[采集计划](https://github.com/Seiitsu77/Prism/blob/a5bb2611df5ddedf933be0df114f1e916320b80a/docs/agent/catalog-5000-plan.md)。先在本地按字节核对 SHA-256，两项相符。工具另行复核两项摘要、文件名、字节数、快照和行数。只处理 `wikidata-2026-12-23` 主文件。另 141 部隔离文件及其清单均未打开。

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| catalog-5000.jsonl | 459,027,425 | `e6492055d51c2da100189d37e263878d210aca24e2a7277d45d724ec1ebc6884` |
| catalog-5000.jsonl.manifest.json | 72,366 | `02e73f29d65a9d6dc9d9566a40bd0e34d6525a698fdd05d946d8ad6193fd88dd` |

## 后端校验与覆盖

预览在内存中向现有适配器传入独立类型表，用 `preview-only-v3` 标识。预览与正式文件均逐条通过后端 `parse_records` 和 `parse(..., PresentationRecord, ...)`。两个解析器文件与后端分支一致。预览未写入逐条记录，未连接数据库。

| 指标 | 作品数 / 5,000 | 比例 |
|---|---:|---:|
| 推荐记录与展示资料完整配对 | 5,000 | 100% |
| 有可用 P136 编号 | 4,982 | 99.64% |
| 预览至少命中一个类型 | 4,458 | 89.16% |
| 预览无类型 | 542 | 10.84% |
| 其中只有未映射编号 | 524 | 10.48% |
| 其中没有可用编号 | 18 | 0.36% |
| 有展示片名 | 5,000 | 100% |
| 中文展示片名 | 4,202 | 84.04% |
| 无有效时长 | 249 | 4.98% |
| Tier 1 | 4,433 | 88.66% |
| Tier 2 | 567 | 11.34% |
| Tier 3 / Invalid | 0 / 0 | 0% |

- 两类记录各 5,000 条，拒绝、孤立、带复核标记均为 0。质量先验、评分人数和热度均为空。未引入第三方评分、模型或向量。
- 按作品键及重定向后的实体编号分别统计，重复均为 0。4,992 部有唯一可用 IMDb 编号，其中跨作品重复 0。规范化展示名与年份完全相同的组合也没有重复。这些检查无法排除所有异名重复作品。
- 中文按最终展示名匹配有效 zh 或 zh-* 标签统计，标签命中 4,202 部，仅 P1476 中文原名补足 0 部，其余 798 部走其他回退。未按汉字外观推断，也未检验译名准确性。
- 九项沿用类型、主题、导演、制作公司、演员、系列、年份、时长、原始语言。Tier 1 至少五项且有年份与类型或主题，Tier 2 是余下至少两项且有前六项之一的记录，其余可转换记录为 Tier 3。分层仅描述资料完整度，无过滤或加权。
- [各类型数量及证据](genre_signoff.md)按同一口径列明。剧情 2,517、喜剧 959、纪录 96、恐怖 447、动作 919、冒险 452、奇幻 407、犯罪 480、恋爱 417、科幻 443、历史 127、战争 264、惊悚 634。惊悚的原始计数 635 包含一条被同属性优先声明覆盖的普通声明。剧情、动作、冒险、科幻分别因此少 2、1、1、1 部。

## 扩词的边际收益

尚有 281 个不同有效 P136 编号未映射。下表按出现作品数降序列前 15，频次相同按 QID 字符串排序。标签来自本地引用，仅供识别。“单项新增”是该编号单独映射时能覆盖的当前无类型作品数，“累计新增”是从表首到该行的去重并集。不同列的单项收益不能直接相加。

| QID | 本地标签 | 出现作品 | 单项新增 | 累计新增 |
|---|---|---:|---:|---:|
| Q645928 | biographical film | 296 | 31 | 31 |
| Q859369 | comedy drama | 288 | 91 | 118 |
| Q1200678 | mystery film | 239 | 6 | 124 |
| Q20442589 | LGBTQ-related film | 215 | 30 | 148 |
| Q842256 | musical film | 206 | 45 | 188 |
| Q860626 | romantic comedy | 200 | 95 | 254 |
| Q118612349 | romantic comedy film | 160 | 72 | 300 |
| Q1146335 | teen film | 130 | 20 | 305 |
| Q172980 | Western film | 120 | 52 | 352 |
| Q102429885 | coming-of-age film | 108 | 10 | 353 |
| Q2143665 | children's film | 107 | 16 | 361 |
| Q19367312 | crime thriller film | 104 | 4 | 364 |
| Q2297927 | spy film | 92 | 10 | 373 |
| Q20443008 | dystopian film | 88 | 0 | 373 |
| Q1033891 | martial arts film | 86 | 9 | 382 |

如这 15 项都能单独成立且获批，覆盖上限为 4,840/5,000（96.80%）。若按单项新增排序，前三个编号 Q860626、Q859369、Q118612349 合计去重新增 236 部，可达 93.88%。建议优先核对两个浪漫喜剧编号的范围和差异，保留复合类型，不自动拆分。动作喜剧 Q2678111 仅出现 44 部，却可新增 18 部。歌舞片不替代音乐题材，涉及敏感题材的分类须单独评审。主清单 `unchecked_topics` 中 Q14509108、Q19857628、Q115940541 缺英文名称，均未纳入候选，需交由采集方复核。覆盖收益不表示批准建议。

## Claude 本地核验命令

工作目录为推荐模块根目录，使用具备后端解析依赖的独立 ML 环境。本次使用 Python 3.13.15、Pydantic 2.14.4、SQLAlchemy 和 pgvector。先比对交接表中的 SHA-256。最后一条命令从已固定摘要的主文件重新生成内存预览，调用后端解析器并逐行核对现有输出，全程只读数据。

```powershell
Set-Location -LiteralPath 'C:\Study\Toy project\Prism\prism-codex'
$py = '.\ml\.venv\Scripts\python.exe'
$out = '.\ml\raw\catalog-5000-v4'
Get-FileHash -Algorithm SHA256 -LiteralPath "$out\catalog.jsonl", "$out\presentations.jsonl" | Format-List Path,Hash
& $py -m tests.ml.check_catalog_5000
```

## 正式转换命令

以下是生成交接文件的完整命令。目标目录已存在时转换会拒绝覆盖。重新生成时将 `$out` 指向 `ml\raw` 下的另一个全新目录，比较新文件的 SHA-256，保留原交接文件。后端旧计划中的 v2 路径不适用于本批。

```powershell
Set-Location -LiteralPath 'C:\Study\Toy project\Prism\prism-codex'
$py = '.\ml\.venv\Scripts\python.exe'
$inputFile = '..\prism-claude\data\catalog-5000.jsonl'
$signed = '.\ml\catalog_5000_approved_v4.json'
$out = '.\ml\raw\catalog-5000-v4'
& $py -m ml.catalog_5000 convert $inputFile --signed $signed --output-dir $out
if ($LASTEXITCODE -ne 0) { throw 'Conversion failed' }
Get-FileHash -Algorithm SHA256 -LiteralPath "$out\catalog.jsonl", "$out\presentations.jsonl" | Format-List Path,Hash
```

转换工具先核对输入摘要和签核范围，再通过 `write_pair` 暂存双文件。两端来源须一致，推荐侧额外要求 dataset 为 wikidata、source_revision 等于快照、semantic_fields 为空。验证全部通过后才发布目录。后续来源许可、导入和上线另行决定。
