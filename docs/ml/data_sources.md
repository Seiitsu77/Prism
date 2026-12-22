# Phase 2.1 数据来源与授权台账

Phase 2.1 只阅读官方说明。Phase 2.2 按下述研究条件在隔离目录使用 MovieLens 32M。自动化测试仍全部使用原创合成输入。下列“已核实”仅描述所引资料明确覆盖的范围。“待核实”不授予使用权。导入工具只做本地格式转换，不能判断文件权属。实际启用前按来源、版本、字段、用途和地区复核条款，记录授权证据、署名、保留期限、撤回与衍生物删除方案。

公开目录继续只包含三部合成作品。外部适配器没有公开发布路径，也没有默认可用于语义文本的字段。禁止使用 MAL 数据与旧快照、Anime Compass 权重、未经批准的抓取内容和真实用户档案。未引入 anime-offline-database。不要把原始数据、模型、向量或密钥提交到 Git。

## Bangumi Archive

- **官方说明与字段**　[归档格式](https://github.com/bangumi/Archive)列出条目 ID、类型、名称、中文名、简介、日期、标签、评分、平台、章节和条目关系等。只转换动画条目，忽略用户相关字段。归档中没有可靠总集数时留空。
- **已核实的许可和展示条件**　[版权声明与开发者协议](https://bgm.tv/about/copyright)允许使用 API 和归档开发应用。条目及角色信息指向 [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/deed.zh)，使用时标明作者与来源、链接许可、标识改编并按相同或兼容许可分享改编内容。已有版权的材料另有权利边界。不能将站方对既有素材的使用依据直接移用于 Prism。用户原创内容、站点标识等另有要求。
- **存储及再分发**　只获取功能必要的数据。停止使用平台或平台服务终止时须立即删除取得的数据。协议限制擅自向第三方提供平台数据。未核实独立缓存期限。先确认署名链、展示字段和再分发范围，禁止直接转发整包或发送给外部模型服务。
- **商用与机器学习**　BY-SA 对适用作品允许商业使用，站点标识商用另需许可。整包商用、评分统计权利、向量生成、训练、权重或向量发布、终止时如何处理衍生物均待核实。

## TMDB

- **官方说明与字段**　[电影详情](https://developer.themoviedb.org/reference/movie-details)与[查询示例](https://developer.themoviedb.org/docs/search-and-query-for-details)用于界定对象。适配器识别 ID、标题、原名、概述、上映日、类型、时长、公司、系列、评分、票数和热度。[每日 ID 导出](https://developer.themoviedb.org/docs/daily-id-exports)只含 ID 和部分属性，无法代替详情。
- **已核实的展示和商用条件**　[官方 FAQ](https://developer.themoviedb.org/docs/faq)说明非商业 API 使用需要署名。在关于或鸣谢区域使用经批准的标志，显著性低于应用品牌，并按原文展示 “This product uses the TMDB API but is not endorsed or certified by TMDB.” 商业使用需联系 TMDB 洽谈授权。
- **待核实**　本次未能读取[完整 API 条款](https://www.themoviedb.org/api-terms-of-use)。FAQ 无法单独确认特定文件的展示权、批量存储、缓存时限、离线复用、文本向量化、训练、派生模型、第三方处理和再分发权限。逐项核对适用协议或取得书面许可前不开启这些用途。图片权利需另审。工具不读取 API 密钥，不请求在线详情。

## MovieLens 32M

- **官方说明与字段**　[GroupLens 数据页](https://grouplens.org/datasets/movielens/32m/)和[32M README 的许可与文件格式](https://files.grouplens.org/datasets/movielens/ml-32m-README.html)包含电影编号、标题和类型，另有评分、标签、时间戳、匿名用户编号与外部 ID 映射。部分标题来自 TMDB。原有 ml.ingest 仍只接受研究电影表。只有独立的 ml.benchmark 读取 ratings.csv，按匿名编号划分研究样本。不读取自由文本标签和映射表，不做外部补全或跨库身份关联。
- **已核实的研究许可**　遵守条款时可用于研究，研究成果发表须按要求引用 [Harper 与 Konstan, 2015](https://doi.org/10.1145/2827872)，不得暗示明尼苏达大学或 GroupLens 背书。数据集及其转换版本的再分发须沿用同样的许可条件。任何商业或创收用途必须事先取得该校 GroupLens 项目教师许可。
- **存储、展示与模型边界**　研究用途下可在隔离环境处理，所引许可未列明确缓存时限。研究性算法实验受上述条件约束。面向用户的目录展示、公开演示、特定向量与模型的发布条件以及第三方元数据权利均待核实。研究记录不得用于线上候选、线上统计、应用向量库或公开权重。不要用外部 ID 拼接绕开限制。

## Wikidata

- **官方说明与字段**　[数据访问说明](https://www.wikidata.org/wiki/Wikidata:Data_access)与[术语表](https://www.wikidata.org/wiki/Wikidata:Glossary)涵盖实体 ID、多语言标签、别名、描述、带限定符和引用的声明等。可研究类型、系列和外部 ID 对齐，本轮没有接入。
- **已核实的范围**　[许可说明](https://www.wikidata.org/wiki/Wikidata:Licensing)将主、Property、Lexeme 和 EntitySchema 命名空间的结构化数据置于 [CC0](https://creativecommons.org/publicdomain/zero/1.0/) 下。在该权利范围内允许复制、修改、展示、存储、分发和商用，无强制署名要求。建议保留实体链接、修订号及出处。其他命名空间的文本适用 CC BY-SA 4.0。外链网页、图片与引用原文须单独审核。
- **缓存与学习**　结构化 CC0 数据许可未规定缓存时限。大批量访问应按官方建议选用转储，服务访问政策仍需遵守。从 CC0 的复制与修改许可可推定其覆盖范围内的数据可作为特征和向量输入，未发现专门针对 Prism 模型的授权。第三方权利、人格隐私、跨源衍生物及模型再发布仍需逐项核查，不将 CC0 传播给关联源。
