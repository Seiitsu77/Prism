# recommendation-evidence-3：隔离适配的结果与最小接口提案

只用虚构的影片，在隔离环境里验证过。没有接入服务，没有打开它的配置，也没有加入 `KNOWN_EVIDENCE`。没有调用模型，没有读真实片库，没有改数据库和公共契约。

- 对照的版本：推荐模块 `3dcdfdbef2332d3e7f607c6e022d0c375c515a7a`，提案在该提交的 `docs/ml/evidence_v3.md`。
- 适配器：[`app/evidence_v3.py`](../../app/evidence_v3.py)。测试确认服务里没有任何地方引用它，它也不引用模型、数据库或网络。
- 加载方式：[`tests/integration/pinned.py`](../../tests/integration/pinned.py) 用 `git archive` 把该提交的 `backend/domains` 解到临时目录，换一个包名导入。本分支的 `backend/` 不变，推荐模块的文件没有提交进来。没有这个提交的环境（浅克隆、文件副本）会跳过并说明。
- 复验：`python -m pytest tests/integration/test_evidence_v3.py`，68 项。

## 例子：同是冒险片，设定不同

喜欢过《远轨救援》（2019 年，121 分钟，简介 “rescue in orbit”），列表里有《潮岛救援》（2021 年，98 分钟，简介 “rescue on island”），条件是 100 分钟以内。两部都是虚构的。

| 用途 | 句子 | 证据在 V3 行里的位置 | 值 |
|---|---|---|---|
| 排序 | 它和你喜欢过的《远轨救援》同属冒险类。 | `ranking.factors.0.shared.genres` | `["adventure"]`，贡献 0.0595 |
| 排序 | 它和《远轨救援》年代接近，分别是 2021 年和 2019 年。 | `ranking.factors.0.shared.release_year` | `[2021, 2019]`，贡献 0.0215 |
| 排序 | 按内容特征计算，它和你喜欢过的《远轨救援》接近，这也参与了排序。这只是计算结果，不说明剧情相同。 | `ranking.factors.1.cosine`、`.space` | 0.5，`example-bow-3d-1`，贡献 0.25 |
| 条件 | 片长 98 分钟，在 100 分钟的上限内。 | `filters.minutes`、`filters.max_minutes` | 98，100 |
| 对照 | 设定不同：《潮岛救援》标为“海岛”，《远轨救援》标为“轨道”（依据简介）。 | `comparisons.0.candidate`、`.reference` | `island`、`orbit`，都是 `description.word-2` |
| 对照 | 《潮岛救援》和《远轨救援》的主题都标为“救援”（依据简介）。 | `comparisons.1.candidate`、`.reference` | `rescue`，都是 `description.word-0` |

三组分开返回，“对照”没有参与排序。去掉标注后，排序和条件的句子一字不变，只少了对照。位置、分数和内部键只供核查，不给用户看。

## 每次请求怎样核对

1. 读一次服务端的当前状态：列表编号、快照、策略、向量空间、条件、当前有效的喜欢、现在可以展示的影片（含按语言的片名）、每个字段的用途许可、已批准的标注。不是当前列表就停止。
2. 请推荐模块按这个状态重放。重放结果要附上它用的喜欢集合，必须与当前的相同。
3. 逐行按严格格式解析。多字段、少字段、别的版本、非有限数都拒绝。
4. 整张列表的顺序要一致，再核对这一部：名次、条件、参考影片、共同点、年份与片长、各分量之和、余弦乘比例，以及标注的来源、位置和方法版本。
5. 组句子。没有展示许可、没有受控词表名称、来源是推断的，只少这一句。
6. 再读一次状态，与第一次完全相同并且没有超时，才返回。

任何一项不符就整体不给理由，只留一个原因代码（`gone`、`unavailable`、`timeout`、`form`、`list`、`likes`、`permission`、`facts`、`changed`），里面没有片名和用户信息。

| 情形 | 结果 | 测试 |
|---|---|---|
| 撤销喜欢，旧证据还在 | `likes` | `test_an_undone_like` |
| 撤销的喜欢不是参考，但影响过分数 | `likes` | `test_an_undone_like_that_is_no_reference` |
| 生成期间撤销或下架 | `changed` | `test_a_like_that_is_undone_while…`、`test_a_film_that_is_withdrawn_while…` |
| 候选或参考已下架 | `permission` | `test_a_withdrawn_film` |
| 字段不再允许用于排序 | `permission`，列表应重新计算 | `test_a_field_that_must_not_rank_any_more` |
| 字段只是不能展示 | 只少这一句 | `test_a_field_that_must_not_be_shown` |
| 版本、策略、空间、快照或标注方法不一致 | `form`、`list` 或 `facts` | `test_another_version`、`test_labels_of_another_snapshot_or_method` |
| 超时，或重放卡住 | `timeout`，迟到的结果被丢弃 | `test_reasons_that_come_too_late` |
| 篡改任意一处（31 种） | 整体拒绝 | `test_one_thing_that_does_not_fit_withholds_all` |

卡住的重放无法从外面终止，所以最多两个线程能被占住，之后的请求按超时处理。正式接入时还要给数据库语句设时限。

## 希望推荐模块补充

1. **喜欢集合的凭据。** V3 的行只列出参考和重复来源。撤销一部不是参考的喜欢后，分数会变，行里却看不出来。目前由适配器从 `Slate.likes` 带出。建议在行里加 `likes_digest`，或在接口上直接返回喜欢集合。
2. **受控词表的版本。** 标注有 `method_version`，没有词表版本。同一个代码换了含义时，两边都发现不了。

这两项都不影响本次验证。

## 现有接口能表达多少

| V3 的内容 | 现有 `/explanations` |
|---|---|
| 类型、主创、制作方、系列、年份、片长、条件、探索、多样性 | 能，用 `reasons[].evidence[]` |
| 排序与观影建议分开 | 能，`prose.ranking` 与 `prose.viewing` |
| 主题、设定、氛围等对照 | 不能。`comparison` 只有类型和片长 |
| 对照的依据（资料或简介） | 不能 |
| 计算得到的相似度参与了排序 | 不能。`evidence[].field` 没有对应的值 |

### 最小兼容提案（待评审，未实现）

只加可选内容，不带新参数的请求得到与现在完全相同的响应。

1. `POST /api/v2/explanations?include=contrast`，响应多一个字段：

```json
{
  "contrast": {
    "reference": {"item_key": "movie:synthetic:orbit", "title": "远轨救援"},
    "items": [
      {"dimension": "setting", "relation": "different", "pick": "海岛", "liked": "轨道", "basis": "synopsis"},
      {"dimension": "theme", "relation": "shared", "pick": "救援", "liked": "救援", "basis": "synopsis"}
    ]
  }
}
```

`dimension` 取 `theme`、`setting`、`mood`、`pacing`、`relationship`、`narrative`。`basis` 取 `record`、`synopsis`、`both`。没有可展示的对照时整个字段省略。它没有参与排序，界面上放在“看点”一侧。不返回位置、方法版本、分数和推断来源的标注。

2. `reasons[].evidence[].field` 增加取值 `similarity`，`values` 固定为空，与现有“知道有共同点而没有可展示的内容”一致。旧前端应忽略不认识的取值，前端现在把它声明为普通字符串。

句子与证据的对应关系只留在服务端供核查，不放进响应。

## 没有验证的

- 真实标注的抽取、正确性和许可。合成标注是测试直接写的。
- 真实向量、协同过滤和近似检索。
- 标注的存储、审批流程和字段级用途许可在数据库里还没有对应的表。
- 重放的耗时。合成片库只有三部影片，这里没有测性能。
