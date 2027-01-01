# 6B · 一条确认如何改变排序

本地合成验收，快照 `synthetic-prism-6b-v1`。S1 与 S3 都有两部 98 分钟、相同年份和类型、已核验快开场的候选。只确认“喜欢伏笔回收”后，首位从《零点急件》换成《失拍一秒》。这是受控标签的方向性测试，不能据此判断真实剧情理解能力、用户喜欢概率或推荐质量。

## 最小重放与交接

在仓库根用 PowerShell 运行，仅依赖 Python 标准库和本仓库代码。

```powershell
python -B -S -m unittest tests.ml.test_phase6b_trial -v
@'
from ml.phase6b_trial import run_trial
state = dict(liked=["f2"], max_minutes=110, taste=True, tonight=True, evidence=True)
ranked = run_trial(state)
assert ranked == run_trial(state)
print(ranked["snapshot"], ranked["order"], ranked["likes"])
for row in ranked["rows"]:
    print(row["item_key"], [f["channel"] for f in row["ranking"]["factors"]],
          [(c["dimension"], c["relation"]) for c in row["comparisons"]])
'@ | python -B -S -
```

相同输入两次完整结果相等。上面只打印以下摘要。

```text
synthetic-prism-6b-v1 ['b3', 'b2'] ['movie:synthetic:f2']
movie:synthetic:b3 ['structured', 'semantic'] [('narrative', 'shared'), ('pacing', 'different')]
movie:synthetic:b2 ['structured'] [('narrative', 'different'), ('pacing', 'different')]
```

在三方临时集成副本中，Claude 可直接调用 `render_trial(state, ranked, "zh-CN")` 或换用 `"en"`。S3 预期 `lead="b3"`，备选 b2。只传上例的完整 `ranked` 到本地测试适配器。四个键固定为 `snapshot, order, likes, rows`，其中 `likes` 为生成时的 `sorted(slate.likes)`，`rows` 完整保留 [V3 project](evidence_v3.md) 输出及顺序。不要将内部记录、原文、会话标识或审核信息传给客户端、模型或业务日志。无生产接线。

## 同一候选池内的对照

| 对照 | 未确认叙事偏好 | 确认叙事偏好 | 观察 |
| --- | --- | --- | --- |
| 已要求快开场 | S1　b2 → b3 | S3　b3 → b2 | 集合相同，b3 独有正叙事贡献 |
| 未要求快开场 | S0　b1 → b2 → b3 → b5 | S2　b1 → b3 → b2 → b5 | b1 与 b3 都得到正贡献，首位仍为 b1 |

只交换 b2 与 b3 的 `narrative`，保留片长、类型、年份、节奏、片名、梗概和其他输入。S3 变成 b2 → b3，b2 得到原先 b3 的完整排序分解。S1 仍为 b2 → b3。独立打乱片单和标注次序后，S0–S3 完整返回值逐项相等。并列使用 V3 既有完整键顺序。

### 逐片实测

f2 为独立 Like，118 分钟，只作参考。五部候选中 b4 为 124 分钟，始终超过手动 110 分钟上限。表中计数为过滤后的片数。覆盖率分母为返回片数，分子依次为至少有一项正排序贡献的片数、至少有一组双方有效的剧情标注比较的片数。空列表无覆盖率。

| 状态 | taste / tonight / evidence | 数量 | 首位 | 顺序与逐片正贡献 | 过滤原因 | 排序覆盖 | 剧情比较覆盖 |
| --- | --- | ---: | --- | --- | --- | --- | --- |
| S0 | 0 / 0 / 1 | 4 | b1 | b1 结构 → b2 结构 → b3 结构 → b5 结构 | b4 超时 | 4/4 | 3/4 |
| S1 | 0 / 1 / 1 | 2 | b2 | b2 结构 → b3 结构 | b4 超时，b1 慢，b5 未知 | 2/2 | 2/2 |
| S2 | 1 / 0 / 1 | 4 | b1 | b1 半结构+叙事 → b3 半结构+叙事 → b2 半结构 → b5 半结构 | b4 超时 | 4/4 | 3/4 |
| S3 | 1 / 1 / 1 | 2 | b3 | b3 半结构+叙事 → b2 半结构 | b4 超时，b1 慢，b5 未知 | 2/2 | 2/2 |
| S4 | 1 / 1 / 0 | 0 | 无 | 空 | 全部节奏不可核验，b4 也超时 | — | — |
| S5 | 1 / 0 / 0 | 4 | b1 | b1 结构 → b2 结构 → b3 结构 → b5 结构 | b4 超时，新增证据整组停用 | 4/4 | 0/4 |

- “结构”逐项为 `genres 0.119048`、`repetition 0.031746`、`year 0.042989`、`minutes 0.017857`，合计约 0.211640。所有正贡献参考均为 `movie:synthetic:f2`。repetition 只有这一条独立 Like，不能据此说用户反复喜欢同类作品。
- “半结构”各项乘 0.5，合计约 0.105820。“叙事”是 `semantic` 下的 `cosine` 正贡献 0.5，叠加后约 0.605820。b2 方向正交，b5 无向量，两者都没有正叙事贡献。它们没有受到单独扣分。以上数字仅供内部核对。
- 实现沿用 `semantic_v3.experiment` 的 movie、空 themes、无排除和规避、limit 10、diversify 关闭。今晚只让当前允许筛选且明确为 fast 的候选进入 V3，手动片长上限由 V3 执行。节奏筛选不进入原生 filters。输入结构记录只含完整键、英文名、年份、分钟数、类型及快照。
- 仅在确认、授权、Like 和可用参考候选对齐备时用 `ExactVectors`，空间 `trial-narrative-v1`，payoff 为 (1,0)，chase 为 (0,1)。否则不建通道，share 为 0。若仅剩正交向量，V3 有效权重回到 0。0.5 仅供本次合成实验。节奏、梗概和短评都不编码。

## 撤销、证据与调用方责任

- 每次按可信状态重建，不接受短评、旧响应或任意字段。S3 撤 taste 回到 S1，撤 tonight 回到 S2，两项都撤回到 S0。撤 Like 后仍遵守今晚和片长限制，返回冷启动结果，likes、因素、比较均为空。清会话删除两项确认、在途请求和已有结果，保留当前独立反馈、手动条件与实际许可状态。
- `evidence=false` 时整组剧情证据停用，包含梗概。S4 请用户决定是否放宽，不自行解除。S5 只谈结构信息。私有测试入口另模拟单条定位符的用途撤销。撤 rank 后仍可比较有效事实，撤 explain 后允许排序但隐藏该字段比较，撤 filter 后不能凭该字段通过快开场要求。解释时也要独立复核用途，不能从排序数值推回已撤的内容。
- `project` 校验 Like 集合、涉及的键、快照和注释冲突。试验在排名前先拒绝错误快照、冲突记录和错误定位。解释侧只能用当前获准的事实。所有比较为 `display_only`，来自虚构编辑部 6B v1，`origin=fact`、`method_version=editorial-6b-v1`。只有 `ranking.factors[].contributions` 中的正项可说明名次。b3 与 f2 共享叙事标签，节奏有别。b2 的 chase 不代表没有伏笔。b5 未知，不能补写剧情或断为慢热。两声杂音等看点需独立核对 `b3.premise`，不能由相似度推出。
- 调用方提供当前已确认且未过期的会话状态与可信许可，发送前复核会话、请求是否仍有效、当前 Like、证据版本与重算结果。过期、跨会话、迟到、旧快照都丢弃，不能拼接新证据。即使 S0 与 S5 顺序相同也不能复用 rows。纯函数没有身份和时钟，[CallerTests](../../tests/ml/test_phase6b_trial.py) 仅在内存模拟这些事件。实际会话接线、双语回复与展示由集成方复验。
