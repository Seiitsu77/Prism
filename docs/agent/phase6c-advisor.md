# Phase 6C：没有点赞也能解释推荐（合成试验）

更新于 2027-01-01，分支 `feature/agent-backend`，起点 `bdf435b`。

用户没有点赞任何电影，但确认过“喜欢伏笔回收”。这个试验让这项确认单独起作用：资料里写着有这种写法的影片排到前面，并说清楚依据。

- **只在 `tests/agent/` 里**，没有接入路由，没有改 `app/` 和契约。没有调用模型、网络或真实数据。
- 影片、标注、署名和许可全部是虚构的。结果**不说明**候选召回、真实冷启动质量或推荐质量变好。
- 文案由写好的句子拼成，对话是固定脚本。**都不是模型的理解或生成。**

| 文件 | 内容 |
|---|---|
| [`phase6c_advisor.py`](../../tests/agent/phase6c_advisor.py) | `render_trial`，独立核对命中和顺序，生成文案和依据 |
| [`phase6c_session.py`](../../tests/agent/phase6c_session.py) | 沿用 6B 的模拟会话，加上实验组和新脚本 |
| [`phase6c_cases.py`](../../tests/agent/phase6c_cases.py) | 16 个状态、任务给的对照表，以及推荐模块的替身 |
| [`phase6c_show.py`](../../tests/agent/phase6c_show.py) | 打印 64 个展示对象的文案、证据表和两组对话 |
| [`test_phase6c_attribution.py`](../../tests/agent/test_phase6c_attribution.py) | 独立的署名和撤权测试，不属于交接对象 |

## 怎样接另外两方

```python
told = render_trial(state, run_trial(state, variant), locale, variant)
```

`run_trial` 换成推荐模块的 `ml.phase6c_trial.run_trial` 即可。测试里用的是替身，它调用提交 `3dcdfdb` 的 V3，再按任务的规则重排。

- 返回 6B 的六个字段，加上 `preference_mode`。没有新的定位符写法。
- 结果对不上时抛出 `Withheld`，**不返回旧文案，也不修补**，这时要重新取结果。`waiting(locale)` 给出同样形状的中性提示。
- `state`、`variant`、`locale` 来自受信的一方，写错时抛出 `ValueError`。`liked` 只接受 `[]` 和 `["f2"]`，上限只接受 110。

## 两组的差别

顺序、命中与任务的对照表完全一致。

| 状态 | control | direct | direct 的命中 | 偏好怎样生效（control / direct） |
|---|---|---|---|---|
| 0111 | b2, b3 | **b3, b2** | b3 | none / **direct** |
| 0101 | b5, b2, b3, b1 | **b3, b1, b5, b2** | b3, b1 | none / **direct** |
| 0011 | b2, b3 | 相同 | 空 | none / none |
| 0001、0100 | b5, b2, b3, b1 | 相同 | 空 | none / none |
| 0110 | 空 | 空 | 空 | none / none |
| 1111 | b3, b2 | 相同 | 空 | reference / reference |
| 1101 | b1, b3, b2, b5 | 相同 | 空 | reference / reference |

任务没有列出的 8 个状态里，两组也相同，`preference_mode` 都是 none。

0111 的首选文案：

> **direct**：那我会先挑《失拍一秒》。你说过喜欢前面留的线索能在后面接上，所以它排在前面。开头的两声杂音就值得留心。直播开场就断了一秒，导播马上追查，不用等它慢慢铺开。98 分钟，刚好在你留的 110 分钟里。
>
> **control**：可以从《零点急件》看起。发车铃一响，骑手就去追一辆送错的邮车，不用等它慢慢铺开。你喜欢的那种前后呼应，它的资料里没有提到，有没有我说不准。98 分钟，刚好在你留的 110 分钟里。

- **control 会说明“你说过的喜好这次没有用来排先后”**，不说它改变过顺序。
- **取消 Like（1111 → 0111）**：首位不变，理由从“和《潮汐档案》标注相同”换成“你说过喜欢”，不再出现《潮汐档案》。
- **有 Like 时**，两组的首选和另一部都与 6B 逐字相同。
- **0101 的前两部都命中**，所以用“可以从……看起”，并说明先后不代表高下。

## 0111 direct 逐句证据对照

| 句子 | 依据 |
|---|---|
| 那我会先挑《失拍一秒》。<br>I'd start with “A Beat Missing”. | 排序：`r9.taste`、`b3.narrative` |
| 你说过喜欢前面留的线索能在后面接上，所以它排在前面。开头的两声杂音就值得留心。<br>You've said you like early clues that pay off later, which is why it's up front. Here, the two faint noises at the start are worth noticing. | 排序：`r9.taste`、`b3.narrative`<br>看点：`b3.narrative`、`r9.taste`、`b3.premise` |
| 直播开场就断了一秒，导播马上追查，不用等它慢慢铺开。<br>A live broadcast drops a second as the film opens, and the director looks into it at once. You won't have to wait for it to get going. | 看点：`b3.premise`<br>条件：`b3.pacing`、`r9.tonight` |
| 98 分钟，刚好在你留的 110 分钟里。<br>It runs 98 minutes, inside the 110 you set aside. | 条件：`b3.minutes`、`manual.max_minutes` |
| 那就看《零点急件》。<br>Then there's “Midnight Dispatch”. | 排序：`r9.taste`、`b2.narrative` |
| 发车铃一响，骑手就去追一辆送错的邮车，今晚看也够快。<br>At the first bell, a rider takes off after a misrouted mail truck. That's quick enough for tonight, too. | 看点：`b2.premise`<br>条件：`b2.pacing`、`r9.tonight` |
| 你喜欢的那种前后呼应，它的资料里没有提到，有没有我说不准，所以排在《失拍一秒》后面。<br>Its notes don't mention the kind of early detail you like. I can't say whether it has any, so it comes after “A Beat Missing”. | 看点：`b2.narrative`、`r9.taste`<br>排序：`r9.taste`、`b3.narrative`<br>排序：`r9.taste`、`b2.narrative` |
| 片长也是 98 分钟。<br>It runs 98 minutes as well. | 条件：`b2.minutes`、`manual.max_minutes` |

直接理由**只引用本人的确认和影片自己的标注**，不引用 `v3.*`，也不说与别的影片相似。V3 行里这部影片没有任何贡献值，测试核对过这一点。

## 怎样核对

`state` 和 `variant` 是服务端知道的，`ranked` 只是一份主张：

1. 字段恰好是约定的五个，快照和实验组与请求一致。
2. 用 6B 的 `verify` 核对 `base`，没有放宽任何一条。
3. **没有 Like 时重新算出探索顺序，再与 `base` 比对。** 6B 核对不了这一点。用的是本分支已有的 `backend/domains/cold_start.py`，它和推荐模块固定版本里的逐字相同。
4. 从已审核的标注独立算出命中，要求标注是前后呼应，并且**获准用于排序**。只获准展示的不算。
5. 命中必须完全相同，最终顺序必须是“命中在前，两组内部保持 6B 顺序”。

遗漏命中、虚构命中、改动组内顺序、错误的实验组、把 `base` 整体倒过来并改好名次，以及拿别的状态的结果，都会被拒绝。

## 会话

确认、时效、撤回和迟到结果沿用 6B 的模拟会话，没有给 `state` 和 `ranked` 加会话字段。

| 情形 | 结果 |
|---|---|
| 取结果或写文案期间，撤回、撤权、点赞有变动 | 不采用 |
| **撤回后又重新确认**，状态与原来完全相同 | 旧结果仍不采用 |
| 另一个会话的结果、另一组的结果 | 拒绝 |
| 超时、乱序、推荐模块出错 | 拒绝，显示中性提示 |
| 首位没变 | 照样重新取结果，用最新的依据 |

**顺带修复了 6B 模拟会话的一个问题**：同一项喜好确认两次，再撤回一次，它仍然有效。现在新的确认会取代旧的，撤回一次就停用，到期时间也以最后一次为准。6B 补了两个用例，原有用例全部照常通过。

## 脚本对话

只认写好的六句话，中英文各一套，其他输入直接报错。“喜欢伏笔回收”、片名和“伏笔”这类输入都不会启动排序。

| 用户 | 回答（0111，direct） |
|---|---|
| 没有点赞，为什么也推荐它？ | 没有点赞也可以挑。你说过喜欢前面留的线索能在后面接上，所以它排在前面。开头的两声杂音就值得留心。它节奏也够快，合你今晚的要求。 |
| 那另一部呢？ | 《零点急件》。资料里没有提到前后呼应，“有没有我说不准”。 |
| 别剧透 | 只说节奏、时长和喜好，开场和细节都不说。之后的回答也照此办理。 |
| 我不在意伏笔了 | 只撤回喜好。首选变成《零点急件》，不再提起这项喜好。 |
| 今晚可以慢一点 | 只撤回今晚的要求。首选变成《雾站》，节奏没有记录，照实说不知道。 |

取消的 Like 不会因为这些操作恢复。如果其实有 Like，第一句会改答“这次其实参考了一个点赞”。

## 署名和撤权（独立测试）

虚构的正文、作者、修订、许可、改动说明和剧透标志合成一份记录：

- 缺作者、许可或改动说明，不显示，也不能据此写说明。
- 同一修订下改了其中任何一项，新旧两份都停用，由它写出的说明一并清除。
- 许可到期时立即停用，清理后不再保留。条款、批准、核对或记录任一项撤回，说明当场清除，重新批准也不会自动恢复。
- 有剧透或没人标明时，正文和由它写的说明都折叠。
- 与用户的喜好、Like 分开，撤回一项不影响另外两项。

## 复验

```powershell
app\.venv\Scripts\python -B -m pytest -q tests/agent/test_phase6c_advisor.py tests/agent/test_phase6c_session.py tests/agent/test_phase6c_attribution.py
app\.venv\Scripts\python -B -m tests.agent.phase6c_show
```

需要 git 里有提交 `3dcdfdb`，否则大部分用例会跳过。

## 仍未验证

- **没有与推荐模块的 `ml.phase6c_trial` 和前端的 `Phase6cPreview` 串联过。**
- 只在已有候选里重排，不增加候选。真实片库里有没有可用的标注，这里回答不了。
- 每部影片的开场和细节是手写的，换一批影片要重写并由人复核。
- 有 Like 时，6B 的局限还在：所有影片的分数被一起改动，不重放就查不出来。
- 状态在内存里，没有并发、事务和重启。

## 需要别人决定

1. **推荐与产品**：没有 Like 也没有喜好时，探索排序会把什么资料都没有的《雾站》放在第一。文案能照实说，但对用户帮助不大。是否让有资料的影片先出现？
2. **前端**：`preference_mode` 为 direct 时，首选也可能和第二部并列（0101）。页面不要据此写“更适合你”。
