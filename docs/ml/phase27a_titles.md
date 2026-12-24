# Phase 2.7A · 大陆片名候选与海报覆盖审计

## 本轮结论

真实目录只做本机只读计数。依据[来源权限](../agent/source-permissions.md)，已有批准限于 store / display。未冻结真实模型输入，未外发、翻译或下载图片。推荐记录、正式标题、修正表、训练与向量路径均未改变。真实译名质量、首请求与热运行耗时尚无测量值。

### 快照与双语标签

`wikidata-2026-12-23` 的主文件和清单经 `ml.catalog_5000.checked_input` 校验。主文件 SHA-256 为 `e6492055d51c2da100189d37e263878d210aca24e2a7277d45d724ec1ebc6884`，清单为 `02e73f29d65a9d6dc9d9566a40bd0e34d6525a698fdd05d946d8ad6193fd88dd`。与 v4 的 5,000 个唯一申请键逐一核对，未访问 141 条隔离数据。使用 [2.6B](phase26b_titles.md) 的固定单片修正表，在内存复算的展示快照摘要与原件相同，均为 `07a75b3850f69fb8defeed5be51bf27b96f47df31f0865a432aa7ed8ca7cdee7`。

| 阶段 | 双语 | 仅大陆 | 仅英文 | 双缺失 | 大陆覆盖 | 英文覆盖 |
|---|---:|---:|---:|---:|---:|---:|
| 原始 | 813 | 186 | 3,727 | 274 | 999 (19.98%) | 4,540 (90.80%) |
| 已有人工修正后 | 814 | 186 | 3,726 | 274 | 1,000 (20.00%) | 4,540 (90.80%) |

标签共 364 种有效语言代码或变体。以下各列按电影去重，可重叠。CLI 输出全部代码的频次。英文口径合并 en、en-us、en-gb，大陆口径合并 zh-cn、zh-hans-cn。zhwiki 单独统计站点标题。

| 标签 | en | de | fr | it | es | zh | ja | ru | ko | zh-hans | zh-hk | zh-tw | zh-cn | zh-hans-cn |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 部数 | 4,534 | 4,432 | 4,409 | 4,207 | 4,198 | 4,191 | 4,053 | 4,019 | 3,341 | 1,305 | 1,479 | 1,494 | 999 | 0 |
| 占全目录 | 90.68% | 88.64% | 88.18% | 84.14% | 83.96% | 83.82% | 81.06% | 80.38% | 66.82% | 26.10% | 29.58% | 29.88% | 19.98% | 0% |

### 缺大陆片名的中文线索

每行独立计算可见数，再按表中顺序扣除前面已覆盖的电影。百分比分母分别为修正前 4,001 部和修正后 4,000 部。顺序仅用于归属计数。地区译名、通用中文、简体写法和百科标题均须审核。

| 线索 | 修正前有线索 | 前净增 | 修正后有线索 | 后净增 |
|---|---:|---:|---:|---:|
| zh-hans | 485 (12.12%) | 485 (12.12%) | 485 (12.13%) | 485 (12.13%) |
| zh | 3,192 (79.78%) | 2,710 (67.73%) | 3,191 (79.78%) | 2,709 (67.73%) |
| zhwiki | 1,606 (40.14%) | 0 | 1,605 (40.13%) | 0 |
| zh-hk | 915 (22.87%) | 0 | 914 (22.85%) | 0 |
| zh-tw | 892 (22.29%) | 0 | 891 (22.28%) | 0 |
| 并集 | 3,195 (79.86%) | 3,195 | 3,194 (79.85%) | 3,194 |

全目录有 2,270 个中文维基站点标题。修正后仍有 806 部缺大陆片名且无上述五种线索。双缺失的 274 部均有其他名称线索（含其他语言标签、中文别名或 P1476），能否据此确认身份有待核验。

### 图片

| 属性 | 有效声明 | 去重电影 | 占全目录 |
|---|---:|---:|---:|
| P3383 海报 | 154 | 149 | 2.98% |
| P18 普通图片 | 920 | 893 | 17.86% |
| 两者均有 | — | 117 | 2.34% |
| 任一 | — | 925 | 18.50% |

只统计 preferred / normal 且主声明为非空字符串值的记录。仅海报 32 部，仅普通图片 776 部，两类均无 4,075 部。未验证文件可达性、画面内容、署名、授权或展示适宜性。P18 不可直接当海报。

## 评测协议与数据隔离

- `ml.title_pilot` 依赖标准库，独立于服务。CLI 只接受摘要固定的两条任务包虚构样例，或内置 200 条机械生成的合成用例。真实审计命令不连接推理路径。测试替身只用于格式与流程测试。
- 合成样本固定 seed 27。先按键排序，再按 100 条双语、50 条仅英文、50 条双缺失有线索分层无放回抽样和打乱。短缺不跨组补足。当前样本内容 SHA-256 为 `e12d84f0e9a1cd3890f9fecc6f86bc1759e39671112b5bfa6eac297bd9ecbae8`。文件 `ml/raw/phase27a/synthetic-27.json` 的 SHA-256 为 `7b67915cb8997218f65aa6084115aaafa8413a77fab5b6b65d356ac63aebd527e`。
- 日后取得真实本地推理许可后，才可在受控入口将经 `checked_input` 校验的行、`catalog_keys()`、快照和修正字典交给 `cases.approved_sample`。抽样器核对全集并排除所有修正键。没有识别线索就计为 unidentifiable 并排除。已知答案保留在离线参考区。地区线索、中文别名、原始片名、其他语言标签按顺序去重，最多 8 个。先移除大陆和英文标签来源，再计算未遮挡别名的精确查表命中数。NFKC、大小写折叠、去空白后，含答案的候选和导演名隐藏，英文名含答案则跳过。合成样本内置了 100 条可查别名，查表 100/100 只验证遮挡逻辑。没有真实盲测结论。
- 模型只见 title_en、year、director、candidates。提示明确要求无法识别就 abstain。输出严格校验 JSON 唯一键、字段、长度与 decision / candidate 配对。只接受 suggest + 非空候选或 abstain + null。无效 JSON 和结构错误分列，均不交给审核。有效结果只导出 pending，文件独占新建，禁止覆盖。内容只作数据处理。
- `pipeline.summary(result, rows, verified=...)` 接受按键独立人工核对的答案列表，单列 manual、普通 reference、无答案 unlabelled。精确匹配以清理后的原文字面相同为准。报告匹配数 / 全组、回答数 / 全组、匹配数 / 回答数、无效 JSON 和结构错误各占全组比例。无分母记 null。拒答不算正确，无参考组不算匹配率。差异需人工核查。计时分本次首次完成请求与其后 P50/P95，含本地模型预检，排除缓存、等待和失败重试，首请求未必冷启动。暂停报告只覆盖完成前缀。

## 模型与费用边界

本机 Ollama 0.34.4。初始服务未启动，执行 `ollama list` 时客户端自行启动本机服务并检查软件更新。列表与本机 tags 一致，只安装 gemma3:12b 与 qwen3:1.7b，未使用替代模型。RTX 5080 Laptop GPU 总显存 16,303 MiB，检查时空闲 13,771 MiB。未下载权重，未读取 API 密钥，未启用付费服务。

| 顺序 | 模型 | 实际状态 | 可选手工安装，仅供将来决策 |
|---|---|---|---|
| 本地 1 | [qwen3.5:9b](https://ollama.com/library/qwen3.5:9b) | not_installed | `ollama pull qwen3.5:9b`，Q4_K_M 约 6.6 GB |
| 本地 2 | [qwen3.8:27b](https://ollama.com/library/qwen3.8:27b) | not_installed | `ollama pull qwen3.8:27b`，Q4_K_M 约 18 GB |
| 云端主选 | gemini-helium | cloud_disabled | 无真实调用 |
| 云端备选 | gemini-3.5-flash-lite | cloud_disabled | 无真实调用 |

容量为模型页所列量化文件大小，实际标签可能更新。27B 权重已超过本机独立显存，需考虑内存分担和额外上下文开销。优先验证 9B，每次一个模型。所有模型均无真实时延或质量数据。

- [Ollama Chat](https://docs.ollama.com/api/chat) 走固定回环 127.0.0.1:11434，无环境代理、重定向、自动下载或云端回退。检查 tags 和 show，拒绝远程别名，逐次核对本地 digest。上下文 8192，温度 0，think 关闭，最多生成 160 token。
- Gemini 采用 [结构化输出](https://ai.google.dev/gemini-api/docs/structured-output) 和 [Interactions](https://ai.google.dev/gemini-api/docs/interactions)，store=false，不传聊天历史。CLI 始终关闭。Python 接口 `Gemini.connect` 仅在未来独立授权方提供凭证时按需加载 google-genai。授权方须在外部核对隔离无结算 Free Tier 项目、实际模型权限、版本、[额度](https://ai.google.dev/gemini-api/docs/rate-limits)及允许发送的数据范围，另行手动启用。目前没有该授权方。声明的云端版本需要外部固定与核验。代码无法证明计费状态。SDK 兼容性和别名可用性均待实机验证。
- 单进程独占 `ml/raw/phase27a/pilot.sqlite3` 作为本地实验日志，与应用数据库无关。运行摘要绑定样本、参数、模型版本、模板和输入 SHA-256。每项完成独立提交，按快照、键、输入摘要及模型配置增量复用，重新计算评价。摘要不符即报错，旧结果保留。调用中断未落盘的当前项可能需要重试。
- 默认本地 RPM 20、TPM 100,000、RPD 200，可用同名小写参数设置。按提供方共享滚动 60 秒和 24 小时窗口，调用前记账，包括重试。TPM 以 UTF-8 字节量加 512 预留估计，未实测分词。云端启用前须按实际余量另定，不能靠本地计数保证零费用。429 解析秒或 HTTP 日期，至多两次重试。长等待、日额度耗尽均暂停，冷却跨重启保留。两个烟测请求会占用同一天的本地预算。
- 同一轮固定最多 200 条。首批 20 条后暂停，存在无效响应则停止。人工检查后再显式续跑。不要并行复用实验日志。重新执行原命令可恢复。只有 complete 可导出。

## 复现

从 prism-codex 根目录运行。任务包在此机解压为双层目录。freeze 与 review 要求 Git 忽略目录中的新文件名，复跑时保留旧件。

```powershell
$py = '.\ml\raw\v23\Scripts\python.exe'
$ref = '../Prism-27A/Prism-27A'
& $py -B -S -m ml.title_pilot audit ..\prism-claude\data\catalog-5000.jsonl
& $py -B -S -m ml.title_pilot check "$ref/cases.json"
& $py -B -S -m ml.title_pilot freeze ml/raw/phase27a/synthetic-27.json
foreach ($model in 'qwen3.5:9b','qwen3.8:27b','gemini-helium','gemini-3.5-flash-lite') {
    & $py -B -S -m ml.title_pilot run $model --smoke "$ref/cases.json"
}
```

下列命令未执行，仅适用于将来已有本地权重、完成两条烟测且额度充足时。内置样本由固定生成器复算，不接受用户替换样本。第二条需人工核查首批后执行。

```powershell
& $py -B -S -m ml.title_pilot run qwen3.5:9b --synthetic
& $py -B -S -m ml.title_pilot run qwen3.5:9b --synthetic --continue-after-check --review ml/raw/phase27a/review-9b.json
```

以下 Python 片段通过 UTF-8 标准输入交给 `& $py -B -S -`。仅用假响应核对交接格式，结果与 review-sample.json 逐字段相同。输出文件 SHA-256 为 `45161771ff8ae9990f05420d783225a7efba9ecab4019bf80199612f23aca17e`。

```python
from contextlib import closing
import json, sqlite3
from pathlib import Path
from types import SimpleNamespace
from ml.bilingual_titles import save_new
from ml.title_pilot import cases, models, pipeline

base = Path("../Prism-27A/Prism-27A")
rows = cases.smoke(base / "cases.json")
replies = iter(['{"decision":"suggest","candidate":"虹彩时刻表"}',
                '{"decision":"abstain","candidate":null}'])
stub = SimpleNamespace(provider="ollama", model=models.LOCAL[0], version="fixture-only",
                       options=models.Ollama.options, generate=lambda data: next(replies))
with closing(sqlite3.connect(":memory:")) as db:
    trial = pipeline.Journal(db).execute(rows, stub, pipeline.Limits(20, 100000, 200), cases.SYNTHETIC)
review = pipeline.review(trial)
assert review == json.loads((base / "review-sample.json").read_text(encoding="utf-8"))
print(save_new(review, Path("ml/raw/phase27a/review-fixture.json")))
```
