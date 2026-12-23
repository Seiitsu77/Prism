# 从 Wikidata 取电影

更新于 2026-12-22，分支 `feature/agent-backend`。

`python -m app.wikidata` 按条件选出电影，写成一份 `entities.jsonl`，交给推荐模块的转换程序。文件格式见 [wikidata-adapter-handoff.md](wikidata-adapter-handoff.md#输入entitiesjsonl)。

- **还没有向 Wikidata 发过任何请求。** 以下结果都来自自编数据和本机的模拟服务。
- 单独的命令，接口服务不导入它。只用 Python 标准库，不需要数据库。
- 不做类型、主题、评分或排序方面的判断，这些属于推荐模块。

## 用法

先看计划。不联网，也不写任何文件：

```powershell
app\.venv\Scripts\python -m app.wikidata acquire .\data\entities.jsonl --dry-run
```

正式运行。**第一次联网前需要产品负责人同意**，联系方式要用项目的，不要用个人邮箱：

```powershell
app\.venv\Scripts\python -m app.wikidata acquire .\data\entities.jsonl --contact "<项目网址或邮箱>"
```

检查文件是否完整、有没有被改动：

```powershell
app\.venv\Scripts\python -m app.wikidata verify .\data\entities.jsonl
```

以后更新同一批电影，编号保持不变。加上 `--count` 就在保留它们的基础上补到指定的数量：

```powershell
app\.venv\Scripts\python -m app.wikidata acquire .\data\entities-2.jsonl --previous .\data\entities.jsonl --contact "<项目网址或邮箱>"
```

仓库根目录的 `data\` 已被 Git 忽略。真实数据不要放到别处，以免误提交。

| 选项 | 默认值 | 含义 |
|---|---|---|
| `--contact` | 环境变量 `PRISM_WIKIDATA_CONTACT` | 网址或邮箱，随每个请求发给 Wikimedia。**没有就不联网** |
| `--user-agent` | `PrismCatalogBot/1.0` | 程序名和版本。联系方式和 Python 版本会自动加在后面 |
| `--count` | 500 | 文件里的电影数 |
| `--years` | 1950 年至今，每十年一段 | 首次上映的年份，如 `1990-1999`。可以写多次，各段数量相等 |
| `--seed` | `1` | 换一个值就换一批样本 |
| `--include-class` | `Q11424` `Q24869` `Q29168811` | 电影、剧情长片、动画长片 |
| `--exclude-class` | `Q24862` `Q506240` `Q21191270` | 短片、电视电影、电视剧单集，**连同它们的全部子类** |
| `--min-minutes` | 40 | 已知片长低于它就不要。片长未知的保留 |
| `--require-chinese-label` | 否 | 只要有中文片名的 |
| `--require-property` | 无 | 必须有值的属性，如 `P136`（类型） |
| `--previous` | 无 | 以前的文件，其中的电影排在最前 |
| `--snapshot` | `wikidata-<开始日期>` | 快照名，日期按 UTC |
| `--extra-language` | 无 | 除中文、`mul` 和 `en` 以外还要保留的标签语言，如 `ja` |
| `--page-size` `--interval` `--attempts` `--timeout` | 5000、1 秒、5 次、90 秒 | 每页编号数、请求间隔（不能低于 0.5 秒）、每个请求的尝试次数、时限 |

| 退出码 | 含义 |
|---|---|
| 0 | 文件已完成 |
| 1 | 停下了。若留有断点，重新执行同一条命令就会接着做。其他情况是设置有误，或文件已存在 |
| 2 | 命令行写法不对 |
| 130 | 按了 Ctrl+C，同样可以接着做 |

## 怎样选片

1. 查询服务按年份列出候选，每页按 QID 从小到大，下一页从上一页最后一个 QID 之后开始。
2. 每段年份的候选按“种子 + QID”的哈希排序。**不看热度、评分或维基百科的数量**，所以冷门电影和热门电影机会相同。
3. 从头开始每次取 50 部完整条目，逐部核对，合格的收下，直到各段取满。某一段不够时由其他段补足。总数不够就停下，不写文件。

查询服务的数据比条目稍旧，也看不到日期的精度，所以**以取回的条目为准**再核对一次。不收的原因计入清单：

| 原因 | 含义 |
|---|---|
| `not_a_film` `excluded_class` | 不属于要的类别，或属于排除的类别 |
| `not_known_to_be_released` | 没有日期、只知道年代，或不能确定已经上映。例如今年的电影只写了年份 |
| `first_released_in_another_year` | 最早的上映日期不在所选年份内 |
| `too_short` | 已知片长低于下限。有多个片长时取最长的 |
| `no_chinese_label` `lacks_a_required_property` | 不符合上面的可选条件 |
| `unexpected_structure` | 核对所需的值格式不对 |

同样的设置、同样的数据，得到同样的电影。Wikidata 每天都在变，所以隔天重跑会有差别。**要保持同一批电影，请用 `--previous`，不要重新选。**

## 写出的文件

| 文件 | 内容 |
|---|---|
| `entities.jsonl` | 每行一部电影 |
| `entities.jsonl.manifest.json` | 清单：设置、类别的名称、数量、SHA-256、未收的原因，以及被合并、已删除和重复的条目 |
| `entities.jsonl.checkpoint` | 断点，只在没有完成时存在 |

- **有 `entities.jsonl` 就说明它是完整的。** 内容先写到 `entities.jsonl.partial`，重新读一遍核对，写好清单，最后才一步改成正式名称。
- 已有的文件从不覆盖。
- 清单里没有联系方式。

### 编号

| 情况 | 结果 |
|---|---|
| 条目被合并到另一个 | `item_id` 不变，`entity.id` 是新编号。清单的 `redirected` 列出两者 |
| 两部电影合并成一个条目 | 只写一行，保留排在前面的编号。另一个列在 `duplicates`，**由人决定怎样处理它的喜欢和收藏** |
| 条目已删除 | 不写，列在 `missing`。新选的由下一部补上，以前的由人决定是否撤下 |

`--previous` 里的电影即使不再符合选片条件也会保留，因为用户可能已经喜欢过它们。

## 对服务器的影响

- 一次只发一个请求，间隔至少 1 秒，并带 `maxlag=5`。
- 429、5xx、超时、断线和不完整的响应会重试，等待 1、2、4、8 秒加随机量。服务器给了 `Retry-After` 就不会提前。
- 服务器落后（`maxlag`）不算失败，同一个请求最多累计等 30 分钟。
- **401、403、其他 4xx 和证书错误立即停止，不重试。** 要求等待超过 15 分钟时也停止，稍后再接着做。
- 不跟随跳转。

默认设置至少要 78 次查询和 11 次条目请求。另外还要取演员、导演、类型等条目的名称，每 50 个一次。

## 断点

每个有效的响应先写入断点再使用。接着做的时候，已有的响应从断点读取，**不会重复请求**。

- 断点最后一行不完整（例如断电）会被丢弃，重新请求。中间损坏时停下，不猜测。
- 设置必须与原来相同，联系方式、间隔、重试次数和时限除外。不同时会指出是哪一项。
- 隔天接着做仍属于原来的快照。**超过 7 天的断点不能用**，以免一份快照里的数据相差太久。
- 两个进程不能同时使用一个断点。

## 离线验证

在 Windows 11、Python 3.13.15 和 3.10.0 上：

```powershell
app\.venv\Scripts\python -m pytest tests\integration\wikidata -q
```

- 自编的条目和模拟的接口。选片的 SPARQL 由 `rdflib` 在自编的数据上**真正执行**，不是比对文字。
- 测试期间禁止连接本机以外的地址。
- 在每一个请求处中断再继续，得到的文件与没有中断时逐字节相同。断点在多个位置截断、进程被强制结束、写文件时磁盘满，都不会留下看似完整的文件。
- [格式文档](wikidata-adapter-handoff.md#输入entitiesjsonl)里的示例由程序逐字段生成，两边不会不一致。

**完整规模的演练**：本机 HTTP 服务扮演 Wikidata，提供 69,300 个候选，约 10% 的请求返回 429、503 或中途断开，并强制结束进程两次。最终得到 500 部、共 256 次请求，文件 34 MB，峰值内存 152 MB，检查通过。这只说明流程能走完，不代表真实的速度或数据质量。

**只有联网才能确认的事**：

- 查询在真实数据量下能否在 60 秒内完成。
- 被合并的条目在响应里用哪个编号作键。程序接受三种写法，都有测试。
- 默认的类别编号是否正确。程序先取它们的名称，写进日志和清单，**请在试运行后核对**。
- 有多少电影带中文片名、类型和片长。

## 500 部试运行之前

| 需要什么 | 由谁决定 |
|---|---|
| 同意第一次联网 | 产品负责人 |
| 项目联系方式 | 产品或部署负责人 |
| 确认选片条件：年份分段、是否要求中文片名 | 产品负责人 |
| 成人影片等内容如何处理。**不看热度的抽样很可能选到它们**，程序没有过滤 | 产品负责人 |
| 重新核对 Wikimedia 的 [User-Agent](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy) 和[接口使用](https://www.mediawiki.org/wiki/API:Etiquette)规定 | 执行的人 |

是否要求中文片名影响很大。不要求，列表里会有不少外文片名。要求，样本会偏向在中文世界更知名的电影，但各年份的数量仍然相等。建议先不要求，看清单里的 `with_chinese_label` 再定。

第一次联网建议先取 5 部，核对类别名称和一两行内容，再取 500 部：

```powershell
app\.venv\Scripts\python -m app.wikidata acquire .\data\try.jsonl --count 5 --years 2019 --contact "<项目网址或邮箱>"
```

取到文件不等于可以导入。导入还要先[登记 Wikidata 的许可](source-permissions.md#许可登记)，并有推荐模块的转换程序。
