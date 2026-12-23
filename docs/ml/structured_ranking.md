# 结构化电影排序 V2 · 给 Claude 的 Python 接口

实现位于 [backend/domains/structured.py](../../backend/domains/structured.py)，只依赖标准库和已有推荐模块。版本为 `structured-movie-2`，可选重排为 `mmr-1`。尚未接入服务，没有变更默认 `recommend`、`MODEL_VERSION` 或 API。参见[离线协议](phase25a_protocol.md)和[完整对照](phase25a_results.md)。

## 请求边界

`recommend_movies` 仅适用于电影。传入同一目录版本的已批准候选与当前仍有效的喜欢作品。查询时和现有引擎一样传入 `named=signals.liked`，不从观看、收藏或跳过推断偏好。信号变更后重新构建。调用方继续处理权限、撤销、喜欢过但已下架的键、已看、跳过有效期，以及过滤条件解析。

```python
from backend.domains.structured import StructuredTaste, recommend_movies


def rank_movies(found, filters, limit, excluded, avoided=(), seed="browse-v1"):
    # found.items 是未截断候选，found.named 仅含本次有效喜欢的可用记录
    return recommend_movies(
        catalog=lambda: found.items,
        liked=found.named,
        filters=filters,
        limit=limit,
        excluded=list(excluded),
        avoided=avoided,
        seed=seed,
        diversify=False,
    )


def explain_candidate(found, candidate):
    match = StructuredTaste(found.named).explain(candidate)
    return match.relevance, match.parts._asdict(), match.evidence
```

- 返回值仍是 `list[dict]`。只列出作品键、标题、score、evidence 和 minutes。主题筛选优先显示命中条件，其他情况只显示获胜兴趣和候选共有的类型，不把导演、年份、时长写成主题。解释用于内部诊断，避免持久化私人反馈。
- 若只需插件，`StructuredTaste(found.named).score` 可直接用作 `recommend_from` 的 score。rerank 传入 `backend.domains.ranking.distinct_families` 或 `backend.domains.structured.mmr`。直接调用时须自己先处理 avoided、排除、无信号回退。推荐使用上面的封装。
- 封装在已有 excluded 之外隐藏可解析的电影喜欢键，严格执行显式类型并集、时长上限、频道、作品键去重。传入 avoided 时与现有目录查询一致，拒绝命中任一排除标签或无标签的候选。未经映射的恐怖子类仍有漏过滤风险。已知系列按频道、来源、系列号在列表中至多出现一次，未知系列互不排斥。系列不足时返回较短列表。
- 只有电影喜欢进入结构化画像。其他频道继续沿用既有路径，本候选不做跨域共享。调用方要保证同一作品键对应唯一有效版本。若历史中只有其他频道的喜欢，调用前需明确是否保留现有跨频道主题策略。

## 原始相关性

对每个可用喜欢独立匹配候选。重复喜欢同一键仅计一次，完全没有六项信息的喜欢只参与隐藏。令 n 为剩余兴趣数，置信因子为 n/(n+2)。单个点赞的原始分上限为 1/3。这个全局因子降低数值幅度，不会自行削弱单次点赞对名次的影响。没有真人校准。

| 贡献字段 | 权重 | 匹配值 |
|---|---:|---|
| genres | 0.30 | 两倍类型交集大小除以双方类型数之和 |
| repetition | 0.16 | 共同类型中最大 1 − 0.5ⁿ，指数为含该类型的不同喜欢数 |
| creators | 0.18 | 至少一个相同的导演名 |
| studios | 0.06 | 至少一个相同的公司名 |
| year | 0.13 | 10 / (10 + 年份绝对差) |
| minutes | 0.09 | 20 / (20 + 分钟绝对差) |
| family | 0.08 | 同来源且已知系列号相同 |

只在双方都有值时比较，时长 0 视为未知。系列跨来源不比较。令 M 为可比项的权重和，S 为对应加权匹配值之和。单兴趣得分为 `confidence × 2S/(1+M)`。相当于将可用项均值乘以 `2M/(1+M)`，没有可比项时得 0。缺失不作为负反馈，也不能让单个稀疏字段获得全权。取所有兴趣的最高分，同分按喜欢作品键升序决定解释。各项使用相同缩放，贡献之和等于原始分（浮点误差除外）。姓名和公司只作规范化文本精确匹配，可能有同名或多语言别名误差。年长、片长、获奖、评分或热门本身均不提供质量加分。

## 选择与版本记录

1. B 直接按原始相关性降序、键升序选取各系列首部，返回原始分。时间复杂度约为 O(NL + N log N)，N 为候选数，L 为有效喜欢数，另受每片字段数影响。仅测至 5 次喜欢，长历史开销需单测。
2. C 令 `diversify=True`。每步最大化原始分减去「全池最高原始分 / 3 × 与已选作品的最大相似度」。相似度由类型 Jaccard 0.60、同十年段 0.20、同导演 0.15、同公司 0.05 构成。缺失项没有可证实的重复，可能低估冗余。效用同时相等时先看原始分，再看作品键。用堆保留所有候选的效用上界，逐步更新与新增已选项的相似度，不预截断。已选系列立即跳过。最坏仍需大量两两比较。
3. D 在没有可用兴趣或筛选后全部原始分为 0 时复用 ColdStart，按类型和年代的递减收益探索，系列去重。seed 是可重放字符串，建议取稳定场景或探索轮次，空字符串也确定。变化仅用于探索同分，不是用户偏好。没有接入热度标记。
4. C 与 D 的输出 score 为 `1 / 名次`，供现有适配器按 `(-score, item_key)` 检查。它不表示相关性、概率或质量。解释和同分诊断只使用重排前的内部相关性。没有标签偏好时不要将散列值计作相关性。

**接入前需协调**　当前 `PersonalRecommendFn` 约定没有喜欢时使用默认先验，D 是独立实验选项。产品及后端须先明确无反馈行为和版本标记，不能静默替换现有 labels 或 prior。后续快照需区分 B、C、D，记录目录修订、画像和重排版本、探索种子及排除配置。现有列表本身无法区分 C 与回退 D，集成时应从请求内策略分支单独记录。当前没有新增公共字段或数据库要求。
