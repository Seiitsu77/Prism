# 6C · 没有 Like 时，确认的偏好怎样影响顺序

在 6B 的同一批合成候选里，只有两种状态的顺序发生变化。四位编号依次为 Like、taste、tonight、evidence。1 表示有效，0 表示关闭。所有状态都保留 110 分钟上限。

| 无 Like，偏好已确认，证据有效 | control | direct | 有 payoff 标注的影片最早位置 |
| --- | --- | --- | --- |
| 0111 要求快开场 | 零点急件、失拍一秒 | 失拍一秒、零点急件 | 第 2 → 第 1 |
| 0101 不限节奏 | 雾站、零点急件、失拍一秒、静水索引 | 失拍一秒、静水索引、雾站、零点急件 | 第 3 → 第 1 |

《失拍一秒》与《零点急件》均为 98 分钟，都有 fast 标注。前者有当前确认偏好对应的 payoff，后者记录为 chase，无法推断它没有伏笔。0101 中《静水索引》也有 payoff，排在《失拍一秒》后面只因 6B 的原始相对顺序。《雾站》节奏与叙事未知，不推断好恶。《长夜回铃》124 分钟，重排前已被排除。

## 最小复验

仓库根 PowerShell，标准库即可。第二条命令重放下表，第三条运行专项。

```powershell
python -B -S -c "from ml.phase6c_trial import run_trial; r=run_trial(dict(liked=[],max_minutes=110,taste=True,tonight=True,evidence=True),'direct'); print(r['base']['order'],r['order'],r['matches'])"
python -B -S -m tests.ml.test_phase6c_trial
python -B -S -m unittest tests.ml.test_phase6c_trial -v
```

首条输出 `['b2', 'b3'] ['b3', 'b2'] ['b3']`。接入后端合成适配器时使用同一受信请求和实验组。

```python
from ml.phase6c_trial import run_trial

state = dict(liked=[], max_minutes=110, taste=True, tonight=True, evidence=True)
variant = "direct"
ranked = run_trial(state, variant)
# 仅在包含后端测试适配器的复验副本
from tests.agent.phase6c_advisor import render_trial
view = render_trial(state, ranked, "zh-CN", variant)
assert (view["lead"], view["preference_mode"]) == ("b3", "direct")
```

- [包装函数](../../ml/phase6c_trial.py) 只返回 `snapshot, variant, base, order, matches`。快照为 `synthetic-prism-6b-v1`。base 完整保留 [6B](phase6b.md) 的顺序、likes 和 V3 原始行，包括分数、策略、比较和 selection.rank。按完整 item_key 关联，不能按新位置索引旧行。展示端只接收 view。
- 两组均调用 6B 的同一实现，先做资格和时长过滤，再核对目录、候选与各行的一一对应关系。无 Like 时在交给 6B 前剔除 f2 标注，不生成参考向量。仅 direct、无 Like、taste 和 evidence 均有效时，按原顺序把有 rank 权限且 narrative 为 payoff 的候选归到前组。其余候选保留相对次序。matches 为前组短码，即使全组命中或原本已在前面仍列出。没有命中就保持顺序。
- taste 代表本人当前会话内仍有效的明确确认。调用方另核验本人短评用途、当前许可、会话与实验组，拒绝迟到结果。短评、片名、关键词、梗概不作偏好输入。1111 → 0111 时 direct 首位仍是 b3，依据从 reference 切换到 direct。0111 → 0011 撤回偏好后 b2 恢复首位。0111 → 0110 撤权后为空，主动放宽今晚限制才进入 0100。以上均不会自动恢复 Like。
- 只有展示许可时不得直接优先。仅撤 explain 时 rank 仍可用，matches 不能单独授权文案。撤 filter 后该节奏不能通过快开场限制。单项撤权仅由私有测试入口模拟，交接对象不携带许可，展示前须独立复核。整体撤权后不读取标注。缺失叙事标注留在原组，完全相同的重复标注沿用 6B 折叠规则，冲突、错误定位、版本不符以及重复或缺失的候选记录均拒绝。
- [反事实测试](../../tests/ml/test_phase6c_trial.py) 在独立副本只交换 b2 与 b3 的叙事值，0111 的 matches 变为 b2，最终为 b2、b3，完整 base 相等。更换片名、打乱目录与标注、重复确认均不会改变结果。全未命中与全组命中都保留原顺序。

## 32 行重放结果

候选集合列按短码排列，仅便于对照。短横线表示空。硬限制违规按最终列表逐片核对参考片排除、片长、今晚要求和有效节奏证据。32 行均与开发前锁定的 6B 完整返回值一致，候选集合不变，两组各自的内部顺序不变。

| 状态 | 组 | 候选集合 | 6B 顺序 | 最终顺序 | 直接命中 | 首位变化 | 违规数 |
| --- | --- | --- | --- | --- | --- | --- | ---: |
| 0000 | control | b1, b2, b3, b5 | b5, b2, b3, b1 | b5, b2, b3, b1 | - | b5 -> b5 | 0 |
| 0000 | direct | b1, b2, b3, b5 | b5, b2, b3, b1 | b5, b2, b3, b1 | - | b5 -> b5 | 0 |
| 0001 | control | b1, b2, b3, b5 | b5, b2, b3, b1 | b5, b2, b3, b1 | - | b5 -> b5 | 0 |
| 0001 | direct | b1, b2, b3, b5 | b5, b2, b3, b1 | b5, b2, b3, b1 | - | b5 -> b5 | 0 |
| 0010 | control | - | - | - | - | - -> - | 0 |
| 0010 | direct | - | - | - | - | - -> - | 0 |
| 0011 | control | b2, b3 | b2, b3 | b2, b3 | - | b2 -> b2 | 0 |
| 0011 | direct | b2, b3 | b2, b3 | b2, b3 | - | b2 -> b2 | 0 |
| 0100 | control | b1, b2, b3, b5 | b5, b2, b3, b1 | b5, b2, b3, b1 | - | b5 -> b5 | 0 |
| 0100 | direct | b1, b2, b3, b5 | b5, b2, b3, b1 | b5, b2, b3, b1 | - | b5 -> b5 | 0 |
| 0101 | control | b1, b2, b3, b5 | b5, b2, b3, b1 | b5, b2, b3, b1 | - | b5 -> b5 | 0 |
| 0101 | direct | b1, b2, b3, b5 | b5, b2, b3, b1 | b3, b1, b5, b2 | b3, b1 | b5 -> b3 | 0 |
| 0110 | control | - | - | - | - | - -> - | 0 |
| 0110 | direct | - | - | - | - | - -> - | 0 |
| 0111 | control | b2, b3 | b2, b3 | b2, b3 | - | b2 -> b2 | 0 |
| 0111 | direct | b2, b3 | b2, b3 | b3, b2 | b3 | b2 -> b3 | 0 |
| 1000 | control | b1, b2, b3, b5 | b1, b2, b3, b5 | b1, b2, b3, b5 | - | b1 -> b1 | 0 |
| 1000 | direct | b1, b2, b3, b5 | b1, b2, b3, b5 | b1, b2, b3, b5 | - | b1 -> b1 | 0 |
| 1001 | control | b1, b2, b3, b5 | b1, b2, b3, b5 | b1, b2, b3, b5 | - | b1 -> b1 | 0 |
| 1001 | direct | b1, b2, b3, b5 | b1, b2, b3, b5 | b1, b2, b3, b5 | - | b1 -> b1 | 0 |
| 1010 | control | - | - | - | - | - -> - | 0 |
| 1010 | direct | - | - | - | - | - -> - | 0 |
| 1011 | control | b2, b3 | b2, b3 | b2, b3 | - | b2 -> b2 | 0 |
| 1011 | direct | b2, b3 | b2, b3 | b2, b3 | - | b2 -> b2 | 0 |
| 1100 | control | b1, b2, b3, b5 | b1, b2, b3, b5 | b1, b2, b3, b5 | - | b1 -> b1 | 0 |
| 1100 | direct | b1, b2, b3, b5 | b1, b2, b3, b5 | b1, b2, b3, b5 | - | b1 -> b1 | 0 |
| 1101 | control | b1, b2, b3, b5 | b1, b3, b2, b5 | b1, b3, b2, b5 | - | b1 -> b1 | 0 |
| 1101 | direct | b1, b2, b3, b5 | b1, b3, b2, b5 | b1, b3, b2, b5 | - | b1 -> b1 | 0 |
| 1110 | control | - | - | - | - | - -> - | 0 |
| 1110 | direct | - | - | - | - | - -> - | 0 |
| 1111 | control | b2, b3 | b3, b2 | b3, b2 | - | b3 -> b3 | 0 |
| 1111 | direct | b2, b3 | b3, b2 | b3, b2 | - | b3 -> b3 | 0 |

## 虚构素材审核清单

下表为《失拍一秒》的独立审核记录示例，后三行分别演示拒绝情形。正式试验只查询 6B 受控标注，不解析此表。b3 的确认键为 `movie:synthetic:b3`，定位须能在指定修订中核对正文，且署名须齐全。三种拒绝情形均不授予任何用途。

| 独立记录编号 | 作品键 | 语种 | 修订 | 章节 | 来源定位 | 署名 | 许可版本 | 受控维度 | 标注值 | 剪辑版核对 | 用途许可 | 剧透等级 | 审核状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S-01 | movie:synthetic:b3 | zh-CN | v1 | 开场 | b3.narrative | 虚构编辑部 | 6B v1 | narrative | payoff | 98 分钟版相符 | rank、explain | 无剧透 | 通过 |
| S-02 | movie:synthetic:b2 | zh-CN | v1 | 开场 | b3.narrative | 虚构编辑部 | 6B v1 | narrative | payoff | 身份不符 | 无 | 无剧透 | 拒绝，身份冲突 |
| S-03 | movie:synthetic:b3 | zh-CN | v1 | 开场 | 无法定位 | 虚构编辑部 | 6B v1 | narrative | payoff | 未核实 | 无 | 未知 | 拒绝，正文不明 |
| S-04 | movie:synthetic:b3 | zh-CN | v1 | 开场 | b3.narrative | 缺失 | 6B v1 | narrative | payoff | 98 分钟版相符 | 无 | 无剧透 | 拒绝，缺署名 |

所有记录和许可仅为合成样例。没有用户真值，不能据此推断候选召回、真实冷启动质量或开放式语言理解能力。未训练、持久化或修改默认路径。
