# Phase 4 · 电影偏好证据与展示覆盖

## 交给后端的内部接口

推荐层只处理已解析的电影和显式喜欢。沿用 `structured-movie-2` 和 `mmr-1`。本轮按后端 72299b4 的展示门槛更新为 `structured-evidence-2`，旧解释缓存应失效。没有改 HTTP、公开推荐结果、应用配置或持久化格式。

1. 服务端先核对当前会话、当前快照、成员、版本和当下权限。按该快照目录及反馈版本批量解析展示作品和仍有效的喜欢。搜索来源只有在明确 like 成功后才计入，不能从搜索结果、收藏、已看或跳过推断喜欢。撤销后重新构造。缺少历史参照、许可失效或版本不一致时停止复用旧理由，不用剩余喜欢另编本页理由。
2. 从该次实际 `model_version` 去掉基础模型名及第一个加号，保留完整后缀。不能根据当前设置、列表分数或公开 evidence 猜策略。仅把本次请求要解释的展示项传给 [explain_shown](../../backend/domains/structured.py)，不传整库。代码不查询数据库。
3. 返回字典以展示作品键索引。服务端按当前许可和语言批量查证参照片名及可展示字段。内部键、原始分数、贡献值、未许可字段均不得直接输出。语言、快照、反馈、许可或证据版本变化时作废旧解释。没有登记的策略不要套用结构化解释。

```python
from backend.domains.structured import EVIDENCE_VERSION, StructuredTaste

taste = StructuredTaste(likes_at_ranking)
facts = taste.explain_shown(shown_movies, filters=snapshot_filters, version=actual_suffix,
                            allowed_reference_keys=currently_displayable_like_keys)
```

|内部字段|可以表达的事实|限制|
|---|---|---|
|themes、max_minutes|本次精确命中的主题、已满足的片长上限|筛选条件与偏好独立|
|preference.reference_key|获胜显式喜欢的作品键|仅供服务端回查，不能据此展示未许可片名|
|genres、creators、studios、same_family|与该参照共有的类型、主创、制作公司、同源系列|主创未保存职务，不推断导演。不能拼接另一条喜欢的证据|
|year_gap、minute_gap|确切的年份差和分钟差，零表示相等|须先有共同类型、主创、制作方或同源系列的正贡献。年份差至多 3 年，时长差至多 10 分钟，分别判定。两者完全一致也不能单独构成偏好|
|exploration|仅实际 cold-start-1 路径返回可用类型与年代|可说明列表在探索不同类型和年代。缺字段时只说明探索，不杜撰某项入选的唯一原因|
|mmr_applied|仅 structured-movie-2+mmr-1 为真|仅表示本页用了多样性重排，不证明某部因此上升。名次倒数不能显示为评分、匹配率或星级|

`StructuredTaste.explain(item)` 返回的 `reference_key` 和 `positive` 用于内部复核。后者仅保留正的原始相关性贡献，包括不宜展示的微小年份和时长信号。类型重复强度依赖全部有效喜欢，不能解释为该参照被反复点击。并列时仍取按键升序最先胜出的兴趣。无匹配时没有参照。完整测试见[电影回归](../../tests/ml/test_structured.py)。

后端可在 `_closest` 中只调用一次 `found = taste.explain(item)`，用 `found.reference_key` 查同版本的有效喜欢映射。键为空、不可用或 `found.has_substantive_match` 为假时不返回偏好。其余情况沿用原有的贡献排序与字段裁剪。无需复制 taste 或逐个喜欢重新计算。若展示层删掉了全部实质依据，也须删去附带的年份和时长。

批量入口 `allowed_reference_keys` 只在选定实际获胜键后检查。传空集合时不返回任何偏好，省略表示调用方已逐项复核。失效参照不能替换为次优或并列喜欢。若原快照的完整输入已无法合法使用，应停止该页偏好重算。撤销成功产生新列表后才从剩余有效喜欢重建。不要恢复已撤权资料。

## 原始记录的来源校验

后端可在 `app/catalog/records.py` 解码 JSON 后、首次写入前调用以下入口。审批旧记录时对保存的完整字段再次调用，保留原始 provenance、嵌套附加字段和主创对象。投影为 Media 后部分字段已丢失。

```python
from backend.domains.media import check_catalog_record

check_catalog_record(raw_record)
```

- 输入为含 provenance 字典的目录记录。通过时不改输入，拒绝时抛出不含字段值的 `ValueError`。调用方需拒绝该记录的写入或上架，继续独立执行格式、研究来源及许可审查。禁止给原始 Wikibase 整个实体套用目录格式检查。
- 只有直接的 `provenance.url` 和 `provenance.license` 可以携带单个 HTTP(S) 出处或许可链接。普通许可标识也可保留。禁用来源、明显的图片路径及夹带多个地址的值仍拒绝。链接语法检查不会访问外站或判定真实内容，合法出处和许可仍须由来源负责人核准。
- `description`、`provenance.page`、任意嵌套数组、额外字段及其中的同名 url / license 都没有例外。仅校验单独来源对象时可调用 `check_catalog_metadata(raw_provenance, provenance=True)`，不能把该例外赋给任意附加对象。见[原始记录测试](../../tests/ml/test_media.py)和[双文件导出测试](../../tests/ml/test_adapters.py)。
- 本模块未改导入服务，数据库零写入、历史记录不得上架及干净记录的 HTTP 回归由后端和集成方复验。

## 首轮已授权的本地片名汇总

以下为 9020b5f 的历史结果。首轮仅对 [v4 目录](phase24d_results.md) 和 [2.6B 展示文件](phase26b_titles.md) 做获准的只读汇总。SHA-256、来源、版本及 5,000 个唯一键集合通过核对。评审修复期间没有重读真实数据。

|口径|数量|占 5,000 部|
|---|---:|---:|
|双语|814|16.28%|
|仅大陆中文|186|3.72%|
|仅英文|3,726|74.52%|
|两者均无|274|5.48%|
|英文模式上限|4,540|90.80%|
|大陆中文优先、缺失回退英文的上限|4,726|94.52%|

[汇总工具](../../ml/title_coverage.py) 只输出计数。英文栏含统一或兼容汉字的复核标记为 0，混合文字也计入。该检查不保证译名正确或语种真实。拒绝用旧 title、模型翻译、别名或占位补齐。缺英文共 460 部，建议先核对双缺的 274 部，再核对仅中文的 186 部。须另有获批来源、稳定作品键、年份与版本证据，经人工复核且另行批准后才能新增正式译名。此次没有改写任何片名。

语言与许可筛选由后端在取前 K 和保存快照前统一执行。上述数量均是本地上限，实际清单还受上下架、许可、去重及筛选制约。没有验证正式服务可展示数量。

## 来源隔离与验收范围

[来源清单](data_sources.md) 分列海报和简介。通用导入仅有 synthetic 和 wikidata，离线 Bangumi 格式仅供自编诊断，MovieLens 研究入口与目录分离。已删除 TMDB 适配器。推荐模块对已知禁用来源、关系、来源标记及外部素材地址做拒绝检查。禁止把外部内容重新标为合成记录，字段检查不能证明内容权属。

后端还需独立核验数据库导入、审批、查询、旧缓存、展示表和响应，特别是绕过推荐模块的路径。前端及集成方需核对外部请求、署名和撤回。没有跨团队改动、真实 HTTP、数据库、浏览器或并发验收。合成验证不证明真实推荐效果。
