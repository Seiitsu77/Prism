# Phase 6B：有依据的电影推荐文案（合成试验）

更新于 2027-01-01，分支 `feature/agent-backend`，起点 `a13963b`。

- **只在 `tests/agent/` 里**，没有接入路由，没有改 `app/`、`KNOWN_EVIDENCE` 和 R5 的聊天可见性。没有调用模型、网络或真实数据。
- 影片、梗概、标注和许可全部是虚构的。结果**不说明**推荐质量变好，也不说明系统能理解任意说法。
- 文案由写好的句子拼成，**不是模型生成的**。

| 文件 | 内容 |
|---|---|
| [`phase6b_advisor.py`](../../tests/agent/phase6b_advisor.py) | `render_trial`，核对排序结果，生成文案和依据 |
| [`phase6b_session.py`](../../tests/agent/phase6b_session.py) | 模拟的服务端状态：确认、撤销、到期、撤权、迟到的结果，和多轮脚本 |
| [`phase6b_cases.py`](../../tests/agent/phase6b_cases.py) | 固定输入。两个 JSON 是任务附件的原样副本 |
| [`phase6b_show.py`](../../tests/agent/phase6b_show.py) | 打印全部状态的文案和证据表 |

## 怎样接另外两方

```python
told = render_trial(state, run_trial(state), "zh-CN")   # 或 "en"
```

`run_trial` 换成推荐模块的 `ml.phase6b_trial.run_trial` 即可，输入形状不变。测试里用的是替身：它按任务的复现约定调用提交 `3dcdfdb` 的 V3 模块（到 `053d94e` 没有变化），自己不排序。**它算出的 S3 与任务附件的样例逐值相同。**

接线时要知道的：

- 排序结果与状态对不上时，`render_trial` **抛出 `Withheld`，不返回旧文案**。这时应重新排序。页面要显示点什么的话，`waiting(locale)` 给出同样形状的中性提示。
- 没有候选时 `order` 为空，`lead` 和 `alternative` 是 null，`basis` 为空。只有一部时 `alternative` 是 null。
- 定位符除了任务列出的几种，还用到 `b3.minutes`、`b1.year`、`b1.genres`，都来自结构数据。
- `basis` 同时包含首选和另一部的依据，每条文字里都写明是哪一部。

## S0–S5 的结果

候选顺序与约定完全一致。英文等义，用的依据逐条相同。

| 状态 | 顺序 | 首选文案 |
|---|---|---|
| S0 | b1, b2, b3, b5 | 可以从《静水索引》看起。一位编目员逐周整理渡口来信，故事慢慢铺开。它和你点过喜欢的《潮汐档案》同是悬疑惊悚片。98 分钟，刚好在你留的 110 分钟里。 |
| S1 | b2, b3 | 可以从《零点急件》看起。发车铃一响，骑手就去追一辆送错的邮车，正合你今晚不想慢热的要求。98 分钟，刚好在你留的 110 分钟里。 |
| S2 | b1, b3, b2, b5 | 可以从《静水索引》看起。一位编目员逐周整理渡口来信，故事慢慢铺开。你说喜欢前面的小细节在后面派上用场，这部里，那些错位的页码就值得留心。98 分钟，刚好在你留的 110 分钟里。 |
| S3 | b3, b2 | 今晚我会先挑《失拍一秒》。直播开场就断了一秒，导播马上追查，不用等它慢慢铺开。你说喜欢前面的小细节在后面派上用场，这部里，开头的两声杂音就值得留心。98 分钟，刚好在你留的 110 分钟里。 |
| S4 | 空 | 你今晚不想看慢热的，可眼下没有哪部能确认节奏够快，我就先不硬推了。如果慢一点也可以，告诉我，我再重新挑。 |
| S5 | b1, b2, b3, b5 | 可以从《静水索引》看起。它是 2021 年的悬疑惊悚片，和你点过喜欢的《潮汐档案》类型相同。这次没有用到剧情资料，所以照顾不到你喜欢的那种写法，情节我也先不讲。98 分钟，刚好在你留的 110 分钟里。 |

S0、S1、S2、S5 的前两名**分数相同**，先后只是固定次序。所以这几种用“可以从……看起”，另一部的文案会说明“排不出高下”，不说首选更适合。

取消 Like 之后，文案和依据里都不再出现“点过喜欢的”和《潮汐档案》。用户确认过的喜好是另一回事，仍然有效。

## S3 逐句证据对照

| 句子 | 依据 |
|---|---|
| 今晚我会先挑《失拍一秒》。<br>Tonight I'd start with “A Beat Missing”. | 排序：`v3.b3.ranking`、`like.f2`、`r9.taste`、`b3.narrative`、`f2.narrative`<br>排序：`v3.b3.ranking`、`like.f2` |
| 直播开场就断了一秒，导播马上追查，不用等它慢慢铺开。<br>A live broadcast drops a second as the film opens, and the director looks into it at once. You won't have to wait for it to get going. | 看点：`b3.premise`<br>条件：`b3.pacing`、`r9.tonight` |
| 你说喜欢前面的小细节在后面派上用场，这部里，开头的两声杂音就值得留心。<br>You said you like small early details that matter later, and here the two faint noises at the start are worth noticing. | 看点：`b3.narrative`、`r9.taste`、`b3.premise` |
| 98 分钟，刚好在你留的 110 分钟里。<br>It runs 98 minutes, inside the 110 you set aside. | 条件：`b3.minutes`、`manual.max_minutes` |
| 那就看《零点急件》。<br>Then there's “Midnight Dispatch”. | 排序：`v3.b2.ranking`、`like.f2` |
| 发车铃一响，骑手就去追一辆送错的邮车，今晚看也够快。<br>At the first bell, a rider takes off after a misrouted mail truck. That's quick enough for tonight, too. | 看点：`b2.premise`<br>条件：`b2.pacing`、`r9.tonight` |
| 你喜欢的那种前后呼应，它的资料里没有提到，有没有我说不准，所以排在《失拍一秒》后面。<br>Its notes don't mention the kind of early detail you like. I can't say whether it has any, so it comes after “A Beat Missing”. | 看点：`b2.narrative`、`r9.taste`<br>排序：`v3.b3.ranking`、`like.f2`、`r9.taste`、`b3.narrative`、`f2.narrative`<br>排序：`v3.b3.ranking`、`like.f2`<br>排序：`v3.b2.ranking`、`like.f2` |
| 片长也是 98 分钟。<br>It runs 98 minutes as well. | 条件：`b2.minutes`、`manual.max_minutes` |

| 定位符 | 已核对的值 |
|---|---|
| `v3.b3.ranking` | structured genres=0.0595 repetition=0.0159 year=0.0215 minutes=0.0089；semantic cosine=0.5000 |
| `like.f2` | 有效 |
| `r9.taste` | 有效 |
| `b3.narrative` | payoff |
| `f2.narrative` | payoff |
| `v3.b2.ranking` | structured genres=0.0595 repetition=0.0159 year=0.0215 minutes=0.0089 |
| `b3.pacing` | fast |
| `r9.tonight` | 有效 |
| `b3.minutes` | 98 |
| `manual.max_minutes` | 110 |
| `b2.pacing` | fast |
| `b2.minutes` | 98 |
| `b3.premise` | 已核对的梗概 |
| `b2.premise` | 已核对的梗概 |
| `b2.narrative` | chase |

- 开场和细节只来自梗概和叙事标注，**不来自余弦**。余弦只支持一句话：两部的叙事标注相同，这计入了排序。
- “资料里没有提到，有没有我说不准”：《零点急件》的叙事标注是追赶，这不证明它没有伏笔。
- 文案和梗概的意思是否一致，由人逐句对过，程序证明不了。每句开场都绑定它所依据的那份梗概，**梗概改了一个字，旧文案就不再使用**。

## 怎样核对

`state` 是服务端此刻的状态，`ranked` 只是一份主张。先用 [V3 适配器](evidence-v3-adapter.md)的校验逐行核对，再加上这个试验自己的：

1. 喜欢的集合、快照、时长上限与状态一致。
2. 候选恰好是应有的那几部，不多不少。今晚限制开启时，只有能核实为快节奏的才算。
3. 是否用了叙事通道由状态决定：喜好已确认、剧情许可有效、F2 的 Like 有效，缺一不可。
4. 余弦必须与已核对的标注吻合。标注一项都不能缺。
5. 同样的字段必须得同样的分，更接近参考影片的得分更高，顺序与分数一致。

任何一处不符就整体拒绝，不修补。拒绝的原因只有一个代码，不含片名和偏好。

会话这一层沿用 [6A 的许可原型](phase6a-permissions.md)。两项确认各有一份同意，剧情资料有自己的许可，Like 单独存放。回答前后各核对一次，期间有任何变动都不采用，**撤回又重新确认也算变动**。不缓存排序结果，所以没有旧结果可以重放。

| 情形 | 结果 |
|---|---|
| 排序或写文案期间撤销确认、取消 Like、撤权、改时长 | `changed`，不给文案 |
| 超时，或排序卡住 | `timeout`，迟到的结果不采用 |
| 较早的提问晚于较新的返回 | `changed` |
| 确认到期 | 自动失效，不需要谁来操作 |
| 用另一个会话的结果 | 与本会话状态不符时拒绝 |
| 同一项确认两次 | 新的取代旧的，撤回一次就停用（6C 时修复，原先旧的那次仍有效） |
| 清空会话 | 确认、上限、片单、“别剧透”全部删除，Like 保留 |

## 多轮脚本

只认 `SCRIPT` 里写好的五句话，中英文各一套，其他输入直接报错。**这不是自然语言理解。**

| 用户 | 回答（从 S3 开始） |
|---|---|
| 那另一部呢？ | 《零点急件》，说明它为什么排在后面 |
| 为什么不是另一部？ | 两部今晚都够快。差别在前后呼应：前者的资料里有，后者没有提到。 |
| 别剧透 | 只说开场，不说哪处细节值得留意。之后的回答也照此办理 |
| 我改主意了，慢一点也可以 | 只撤今晚的限制，用新状态重新排序，首选变成《静水索引》。喜好、110 分钟和 Like 不变 |

两次提问之间片单变了的话，“另一部”已经没有所指，会先说明条件变过，再给新的首选。

## 复验

```powershell
app\.venv\Scripts\python -B -m pytest -q tests/agent/test_phase6b_advisor.py tests/agent/test_phase6b_session.py
app\.venv\Scripts\python -B -m tests.agent.phase6b_show
```

需要 git 里有提交 `3dcdfdb`。没有的话，用到它的测试会跳过，只跑附件里的 S3。

## 没有解决的

- **不重放排序，就查不出所有影片的分数被一起改动。** 这种改动不影响顺序，也不会出现在文案里。正式实现应像 V3 适配器那样由服务端重放。
- 没有 Like 时是探索排序，只能核对候选集合，核对不了先后。文案会说明先后不代表高下。[6C](phase6c-advisor.md) 已补上先后的核对。
- 每部影片的开场和细节是手写的，换一批影片就要重写并复核。这个办法不能直接用到真实片库。
- 状态在内存里，没有并发、事务和重启。

## 需要别人决定

1. **推荐与产品**：取消 Like 后，按约定不再使用叙事通道。这时用户确认过的喜好仍然有效，却不影响排序。实测 S3 取消 Like 后，首位是资料里没提到前后呼应的《零点急件》，符合喜好的《失拍一秒》排第二。是否应当让已确认的喜好单独起作用？[6C](phase6c-advisor.md) 为此做了对照试验。
2. **前端**：分数相同时，是否还突出显示“首选”。
