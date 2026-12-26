# Phase 3B · Anime V1 离线对照与接入说明

在自编样例上，改变一个显式喜欢就能改变榜首和可核对的理由。简单 Jaccard 也能做到。IDF 的可见收益集中在消除泛标签造成的虚假区分。保留 Jaccard 对照及现有线上配置，IDF 仅作为待评审候选。未使用互动矩阵、外部评分、向量或训练。

## 复现

仓库根目录，Python 3.13 标准库即可。输出 JSON 到标准输出，不写快照。

```powershell
python -B -S -m ml.anime_pilot demo
python -B -S -m unittest discover -s tests/ml -p 'test_anime*.py'
```

[目录准备与任意自编 JSONL 的 audit 用法](anime_sources.md)。诊断按目录、喜欢分开记录原始输入与规范化，再按互斥步骤统计排除。每种策略输出 items、returned、trace 和 violations。trace 仅供本地核查，自编喜欢键不可扩充到 v2。

## 固定场景和判据

种子 `prism3b`，最多 12 集，主题条件为空，排除 watched、skipped。候选外的 like-a 带动画、奇幻，like-b 带动画、日常。两次调用只换这一个喜欢，预期首项来自相应题材，证据能回溯，撤去喜欢应与空偏好逐项一致。泛标签反例的预期是仅有所有带特征作品都有的“动画”时，挑战方案应与冷启动顺序相同且无偏好理由。另设长描述反例，偏好含奇幻时，比起只写“动画”的 generic，含明确奇幻的 specific 有额外的匹配依据。判据源于输入，未按算法分数构造相关性标注。

主目录 14 行，标题缺失 0/14，全部规范化，重复 1 行，冲突 0 键。13 个唯一作品中，原始 tags 与有效特征各缺 1/13，集数缺 1/13，系列缺 9/13。排除 2，主题不符 0，集数未知 1，超限 1，剩 9 项，同系列重复 2，最多可展示 7 项。a1/a2、b1/b2 各属同系列，未知系列分别保留。所有主场景均返回 5 项。

下表省略键前缀 `anime:synthetic:`。括号内按实际 evidence 顺序列出，动、奇、日、秘依次代表动画、奇幻、日常、秘境。无括号表示空证据。三喜欢由 like-a、带动画和秘境的 like-c、带动画奇幻秘境的 like-d 组成。

|场景|Jaccard 前五|IDF 前五|
|---|---|---|
|无喜欢、撤去全部、喜欢无标签作品（三次独立重算）|a1 a3 b1 b3 c|b2 c b3 a3 generic|
|仅 like-a|a1(动奇) a3(动奇) generic(动) b1(动) c(动)|a1(奇) a3(奇) b2 c b3|
|仅 like-b|b1(动日) b3(动日) generic(动) a1(动) c(动)|b1(日) b3(日) c a3 generic|
|三喜欢|a3(动奇秘) a1(动奇) generic(动) b1(动) c(动)|a3(奇秘) a1(奇) b2 c b3|
|混合 like-a、like-b|a1(动奇) b1(动日) a3(动奇) b3(动日) generic(动)|a1(奇) b1(日) a3(奇) b3(日) c|
|只重合动画|generic(动) a1(动) b1(动) c(动) a3(动)|b2 c b3 a3 generic|
|长描述反例，独立五项池|generic(动) specific(动奇) x(动) y(动) z(动)|specific(奇) z generic y x|

长描述中 specific 还含遗迹、解谜、迷宫。Jaccard 的 2/5 低于 generic 的 1/2，IDF 去掉共用标签后只剩 specific 有直接交集。三喜欢时，IDF 对 a3 的奇幻可追到 like-a、like-d，秘境可追到 like-c、like-d。两种策略在全部 11 个场景（含两次归档检查）各返回 48 项，硬约束、重复键、系列重复、证据不符四类违规均为 0。重复检查按每份列表独立计数。

## 算法与边界

- 同一请求只用 anime。目录同键同值合并，内容冲突整键隔离。显式喜欢按键去重，冲突喜欢不形成偏好，所有喜欢键仍排除。有同键当前条目时采用当前特征。收藏、已看和跳过不参与画像。候选与喜欢各自调用现有 `features`，对规范化的 themes、genres、tags 取集合。跨作品的标签保留一次。
- 对照调用原 `TagSimilarity`，即候选集合与喜欢并集的普通 Jaccard。空偏好全为零，按键破平。现有 `ml/evaluate.py` 使用留出标签评估，`ml/cold_start_benchmark.py` 面向电影。本实验没有真实留出答案，采用配对行为检查，不报告 NDCG 或满意度。
- 唯一挑战方案 `anime-idf-1`。在任何个人排除及硬过滤前，以完整快照内有特征的独立动漫为 N，每个作品对同一标签只贡献一次 df。权重为 `ln((1+N)/(1+df))`。目录未见或 df/N ≥ 90% 的标签权重置零。这是试验性低信息阈值，未经用户校准。没有有效文档时直接冷启动。交集权重为正时，得分为 `0.5 + 0.5 × 交集权重和 / 并集权重和`。只对正权重交集给出偏好证据。
- 无有效喜欢、无特征、只有弱重合或完全不重合均使用现有 `ColdStart(salt=seed).score(item).value / 2`。它按固定种子和键散列，排在正匹配之后。该分值只决定探索顺序，不表达个性化、质量或概率。硬主题命中仍可作为筛选依据。
- 两者共用 `recommend_from`，精确硬主题任一命中，集数上限要求已知正数且不超限。按分数降序、键升序，`distinct_families` 先去重再截断。v2 的 evidence 优先显示硬主题命中，只有无硬主题时才显示偏好交集。诊断的 filter 与 likes 分列，可分别追查。
- 罕见噪声可能被放大，90% 边界对小目录敏感，只有同一种标签的窄目录会全部回退。并集会稀释分散兴趣，重复喜欢同一特征不额外增强。缺失系列会漏去重。未验证真实目录、用户偏好、数据库撤销、部署延迟或相对 ALS 的效果。

## 交给 Claude

```python
from backend.domains.anime import AnimeRanking, VERSION
from backend.domains.catalog import SyntheticCatalogAdapter

def item(key, tag):
    return SyntheticCatalogAdapter().normalize(
        dict(item_key="anime:synthetic:" + key, title=key, tags=[tag], episodes=12),
        snapshot="demo-3b",
    )

snapshot = [item("a", "奇幻"), item("b", "日常")]
plan = AnimeRanking(snapshot, [item("seed", "日常")], seed="prism3b")
hits = plan.recommend(filters={"domain": "anime", "themes": [], "max_episodes": 12},
                      excluded=[], limit=5, strategy="idf")
assert VERSION == "anime-idf-1" and hits[0]["evidence"] == ["日常"]
```

`AnimeRanking(items: Iterable[Media], liked: Iterable[Media], *, seed: str = "")` 每次请求重新建立。传入同一批准快照和仅当前有效的显式喜欢，撤销后重建。种子显式传稳定场景名，CLI 默认 prism3b。不要跨请求缓存含偏好的实例。`recommend(*, filters: dict, limit: int, excluded: list[str], strategy: str = "idf") -> list[dict]` 支持 idf 或 jaccard。excluded 由调用方提供已看、跳过和其他屏蔽键。返回原有 item_key、title、score、episodes、evidence。

服务端 labels 取与单件喜欢的最大相似度，另有跨域共享主题折扣、主题及类型强度、支持度置信和先验混合。这里的 Jaccard 数字不能替代其评测。若后续使用服务端 Plan，可取 `plan.score(item: Media) -> Score` 及 `distinct_families`，由引擎保留排除和约束。score 只接受本快照无冲突的候选，单独调用不执行过滤。可用展示项的原始 score(item).evidence 判断偏好命中，避免把硬主题证据当成个性化。当前 Context.candidates 已经过滤，直接拿来算 df 会随用户变化。需要由接入方提供对应的完整批准快照并绑定版本。此轮没有注册策略，未改变默认目录、公开 recommend、Movie Structured V2 或契约。
