# 真实电影目录：接入方案与元数据契约提案

更新于 2026-12-23，分支 `feature/agent-backend`。

状态：**第一批来源已决定用 Wikidata**（产品负责人，2026-12-22）。[第六节](#六phase-24-的步骤)的第 1、2 步已实现，见 [source-permissions.md](source-permissions.md)。第 4 步的取数命令已完成，并经批准[取过 500 部](wikidata-acquisition.md#试运行结果)。转换程序的分工和输入输出格式也已确定，见 [wikidata-adapter-handoff.md](wikidata-adapter-handoff.md)。其余仍是提案，没有实现。取得的真实数据只在本机，没有导入数据库，也没有提交到仓库。没有申请或使用密钥，没有新增接口，`contracts/` 未改动。文中的影片都是虚构的。

条款内容查阅于 2026-12-22，链接附在各处。**这里是工程上的整理，不是法律意见。** 凡是写“需要确认”的，在有书面结论之前按“不允许”处理。

## 结论

1. **TMDB 现在不能直接接入。** 它的 [API 条款](https://www.themoviedb.org/api-terms-of-use)第 1.C 条禁止把接口或内容用于 “machine learning (ML) or artificial intelligence (AI) based Application”。Prism 有对话助手、内容向量和排序模型，很可能属于这一类。能不能用，要由 TMDB 书面答复，不能由我们自己解释。
2. **第一批真实目录用 Wikidata 的结构化数据（已决定）。** 它以 CC0 发布，能提供片名、原名、年份、类型、片长和语言。**没有剧情简介和可直接使用的海报**，前端对这些缺失已有占位图和提示文字。评分见下一条。
3. **没有核实过的评分，默认排序就没有依据。** Wikidata 有可选的评分声明，[估计只有一成多的电影带评分](wikidata-acquisition.md#各项内容的覆盖率)，而且集中在知名电影。**已决定只用于诊断，不参与排序。**现在新用户的列表只按质量先验排，先验全部未知时就是按作品编号排列。上线前必须由推荐模块核实评分或选定另一个信号，见[评分和热度](#评分和热度)。
4. **接入程序按“来源可替换”设计。** 作品编号不绑定 TMDB，每个来源的展示资料单独存放，这样以后可以加入 TMDB，也可以整个来源一次删除。
5. **契约建议分两步**：先给列表加可选的 `include=metadata`，再加详情接口 `GET /api/v2/items/{item_key}`。旧前端不受影响。

## 一、许可

### 六种用途要分开判断

能调用接口，不等于能存储，更不等于能用来训练。

| 用途 | 在 Prism 里是什么 | TMDB | Wikidata 结构化数据 | 维基百科正文 |
|---|---|---|---|---|
| 展示 | 卡片和详情里的文字 | 有条件：非商业、使用标志、显示声明。**前提是应用本身被允许使用接口** | 可以 | 有条件：署名、附许可链接、标明改动 |
| 存储 | 数据库、历史记录、备份 | 有条件：任何信息**最多缓存 6 个月**，许可终止时要全部删除 | 可以 | 可以，署名信息要一起保存 |
| 再分发 | 导出数据、公开接口、演示数据包 | **不允许**出售、转授权。把缓存数据交给别人训练也被列为需要另签协议 | 可以 | 有条件：改动后的版本须以相同许可发布 |
| 生成向量 | 简介等文本用于语义检索 | **不允许**：条款禁止制作衍生内容，也禁止用于机器学习应用 | 所读页面没有限制，**但向量能否公开发布需要确认** | 需要确认：向量是否算改编作品 |
| 训练模型 | 排序模型、微调 | **不允许**，除非另有书面协议 | 所读页面没有限制，第三方权利仍需要确认 | 需要确认 |
| 图片 | 海报 | 需要确认：TMDB [声明不拥有](https://developer.themoviedb.org/docs/faq)图片的权利 | 不在 CC0 范围内，要逐张看 | 不适用 |

依据：

- TMDB：[API 条款](https://www.themoviedb.org/api-terms-of-use)（页面注明 2023-10-20 更新）第 1.A、1.C、1.D、2、3 条，[网站条款](https://www.themoviedb.org/terms-of-use)第 4.B 条，[常见问题](https://developer.themoviedb.org/docs/faq)。
- Wikidata：[许可说明](https://www.wikidata.org/wiki/Wikidata:Licensing)。只有主命名空间、属性等结构化数据是 CC0，其他页面的文字是 CC BY-SA 4.0。
- 维基百科：[内容再利用](https://en.wikipedia.org/wiki/Wikipedia:Reusing_Wikipedia_content)，正文为 CC BY-SA 4.0。
- 海报：维基共享资源的[版权说明](https://commons.wikimedia.org/wiki/Commons:Copyright_rules_by_subject_matter)指出，海报通常受版权保护，一般不接收。

TMDB 还有几点与 Prism 直接相关：

- 第 2 条列举的商业用途包括：在“目的地网站”、搜索引擎、问答系统或聊天机器人中使用其内容，以及靠推荐影片获得收入。**即使 Prism 不收费，也可能被认定为商业用途**，由 TMDB 单方判断。
- 许可可以随时终止，终止后要立即停用并删除全部内容，包括缓存。
- **声明的文字有两个版本**：[常见问题](https://developer.themoviedb.org/docs/faq)与 [API 条款](https://www.themoviedb.org/api-terms-of-use)第 3 条不同。以条款为准，上线前再核对一次。推荐模块的台账目前引用的是前者。

### 需要问 TMDB 的问题

由产品负责人联系，建议直接问清：

1. 一个用规则和学习模型推荐影片、带对话助手的非商业应用，能否使用 API？需要什么协议？
2. 能否只在页面上展示 TMDB 的资料，而排序、向量和训练完全不使用它？
3. 用户历史里保存的片名是否受 6 个月限制？
4. 海报能否直接引用其图片地址？能否经自己的服务器转发？

### 许可登记

**已实现**，用法见 [source-permissions.md](source-permissions.md#许可登记)。导入、`approve`、导出和向量导入都先查登记表 `source_permissions`，没有记录就拒绝。**表里还没有任何真实来源**，Wikidata 的各项结论要由人登记：

| 列 | 含义 |
|---|---|
| `source` | 如 `wikidata`、`tmdb` |
| `use` | `display`、`store`、`redistribute`、`embed`、`train`、`image` |
| `allowed` | 是或否。没有这一行等于“否” |
| `basis` `terms_url` `terms_dated` | 结论依据、条款链接、条款日期 |
| `decided_by` `created_at` `valid_until` | 谁的职责、何时决定、最后有效的一天 |
| `max_age_days` `notice` | 最长保存天数，必须显示的声明。**在有程序按期清理、有界面显示声明之前，带这两项的许可仍会被拒绝** |

## 二、作品编号

契约规定的格式 `domain:source:id` 不变。问题是用谁的编号。

| 方案 | 优点 | 缺点 |
|---|---|---|
| `movie:tmdb:603` | 简单，推荐模块已有转换程序 | 许可终止或换来源后，用户的喜欢和收藏全部指向失效的编号 |
| **`movie:wikidata:Q…`（建议）** | 公开、CC0、与来源无关。Wikidata 有[专门的属性](https://www.wikidata.org/wiki/Property:P4947)记录 TMDB 编号，也有 IMDb 编号，可以准确对应 | 冷门影片可能没有条目 |
| `movie:prism:123` | 完全自主 | 要自己维护对应关系，合并错误由我们承担 |

- **编号一旦发布就不改**，因为反馈事件和快照会一直引用它。
- 没有 Wikidata 条目的影片，第一批不收录。以后确有需要时再启用 `movie:prism:…`，两种编号可以共存。
- **按外部编号对应，不按片名和年份猜。** 一个编号对应到两个条目时，两边都不采用，写进报告由人处理。
- Wikidata 合并条目后，旧编号会转到新编号。接入程序记录这种变化，保留旧编号为主，不改写历史。
- 对应关系存进现有的 `media_sources`，它已有“来源、外部编号”两列和索引，不需要新表。

## 三、字段

“现状”指后端今天能不能存。没有列的字段写进记录会被导入程序拒绝。

| 信息 | 现有字段 | 现状 | Wikidata | TMDB 电影详情 | 缺失时 |
|---|---|---|---|---|---|
| 片名 | `title` | 能存 | 中文标签，没有则用原名 | `title`，按 `language` 翻译 | **不收录** |
| 原名 | `original_title` | 能存 | P1476 | `original_title` | 不显示 |
| 上映年份 | `release_year` | 能存 | P577，多个日期取最早的 | `release_date` 的年份，空字符串表示未知 | 不显示 |
| 类型 | `genres` | 能存 | P136，值是编号，要映射成中文 | `genres[].id` 和 `name` | 仍可推荐，但选不中任何主题，也不参与个性化 |
| 片长 | `minutes` | 能存 | P2047，要换算成分钟 | `runtime`，0 表示未知 | 用户设了时长上限时不入选（契约规定） |
| 简介 | `description` | 能存 | **没有**。它的“说明”只是一句定义，不能当简介 | `overview` | 前端显示“暂未提供” |
| 原始语言 | 展示资料的 `original_language` | 能存 | P364，可能有多个 | `original_language` | 不显示 |
| 简介的语言 | **没有列** | 不能 | 不适用 | 请求时的 `language` | 不能省：否则无法判断该不该翻译或朗读 |
| 海报 | **没有列** | 不能 | 有属性 P3383，但指向的共享资源库一般不收海报，预计很少有值 | `poster_path`，只是路径 | 前端用本地占位图 |
| 系列 | `family_id` | 能存 | P179 | `belongs_to_collection` | 不影响 |
| 导演 | `creators` | 能存，不显示 | P57 | 要另外请求 | 不影响 |

属性含义见 Wikidata 的[电影属性表](https://www.wikidata.org/wiki/Wikidata:WikiProject_Movies/Properties)，TMDB 字段见[电影详情](https://developer.themoviedb.org/reference/movie-details)。

### 缺失值

沿用[现有规则](catalog-import.md#未知值)：未知就存空值，**不填默认值，不猜，也不从别的字段推**。外部来源常用 `0`、空字符串表示未知，必须在转换时改成空值。

用一条虚构的 TMDB 格式记录试过推荐模块现有的转换程序：

| 来源的值 | 得到的结果 | 是否正确 |
|---|---|---|
| 空的 `title`、有 `original_title` | 使用原名 | 正确 |
| 空的 `overview`、空的 `release_date` | 未知 | 正确 |
| `runtime: 0` | 导出到数据库时改为未知，原值留在来源记录里 | 正确 |
| `vote_average: 0`、`vote_count: 0`（没有人评分） | `quality_prior = 0.0`，即“已知最差” | **不正确**，应为未知 |
| `original_language`、`poster_path` | 被丢弃 | 需要补充 |

### 评分和热度

**接入真实目录前必须解决**，由推荐模块决定：

- 现有转换直接用均分除以 10，**不看票数**。只有一个人打 10 分的影片会得到满分先验，排到所有新用户的第一位。
- **Wikidata 可以有评分，但不是每部电影都有。** 评论得分写在 `P444`，评分人数写在 `P7887`，限定词说明由谁给出（`P447`）、用什么方法（`P459`）和时间（`P585`）。取数命令会原样保留它们。
- **[估计只有一成多的电影有评分](wikidata-acquisition.md#各项内容的覆盖率)**，页面数 30 以上的有九成，没有页面的一部也没有。所以有没有评分首先反映知名度。**产品负责人已决定评分只用于诊断**（2026-12-22）：不同来源的分制不同，可能过时。分数往往出自第三方评分网站，CC0 是否足以支持我们的用途，也要在使用前确认。由推荐模块分析。
- 在那之前先验为未知，按 0 计算，全部并列，再按编号排序，等于没有排序。
- 条目关联的维基百科语言版本数反映知名度，**已决定不能当作质量**。用什么代替，需要推荐模块离线评估。

### 类型与主题

- 不同来源、不同语言的类型名不一样，而主题匹配要求文字完全相同。**按来源的类型编号映射到一份 Prism 自己的中文词表**，不直接用来源的名称。没有映射的类型不导入，只在报告里计数。
- 真实来源很少有 `themes`，[估计只有一成左右](wikidata-acquisition.md#各项内容的覆盖率)的电影在 Wikidata 上有主题。目前个性化里 30% 的权重来自主题，跨频道影响也只靠主题，**这两部分在多数真实电影上不会起作用**，直到有更完整的主题来源。

## 四、取得数据

**取数程序是一个单独的离线命令，不在接口请求里调用外部服务。** 外部服务故障不影响推荐。

```
选定影片 → 分批读取 → 写成一份带日期的 JSONL → 转换（推荐模块）
        → 现有的 import 校验 → metadata-quality 检查 → 人工 approve
```

后三步已有，不改。**Wikidata 的取数命令已完成**，用法、选片条件和文件说明见 [wikidata-acquisition.md](wikidata-acquisition.md)。转换由推荐模块编写，两者之间的文件格式见 [wikidata-adapter-handoff.md](wikidata-adapter-handoff.md#输入entitiesjsonl)。

### 分页

| 来源 | 选定影片 | 读取详情 |
|---|---|---|
| Wikidata | 用查询服务取编号，按编号分段，不用大偏移量。[限制](https://www.mediawiki.org/wiki/Wikidata_Query_Service/User_Manual)是每次查询 60 秒，所以结果要小。数量很大时改用[官方转储](https://www.wikidata.org/wiki/Wikidata:Data_access) | 每次最多 50 个条目 |
| TMDB | [每日编号文件](https://developer.themoviedb.org/docs/daily-id-exports)，不需要翻页。[列表接口](https://developer.themoviedb.org/reference/discover-movie)最多到[第 500 页](https://developer.themoviedb.org/docs/errors)，取不全 | 每部一次请求，附加内容用 [`append_to_response`](https://developer.themoviedb.org/docs/append-to-response) 合并，最多 20 项 |

- 以响应里的总页数为准，读到最后一页或空页才算结束。中途数量对不上时整批作废，不写半份文件。
- 每完成一批记录进度，中断后从下一批继续。

### 限流

| | Wikidata | TMDB |
|---|---|---|
| 官方说明 | 请求[应当逐个发送](https://www.mediawiki.org/wiki/API:Etiquette)，并带 `maxlag`。[查询服务](https://www.mediawiki.org/wiki/Wikidata_Query_Service/User_Manual)每分钟最多用 60 秒处理时间，超过返回 429 | [上限约每秒 40 次](https://developer.themoviedb.org/docs/rate-limiting)，随时可能调整，收到 429 要停 |
| 建议 | 一次一个请求 | 每秒最多 4 次，单线程，即上限的十分之一 |
| 1 万部电影 | 200 次请求 | 约 42 分钟 |

收到 429 或 5xx 时先看 `Retry-After`，没有就按 1、2、4…秒加随机量等待。连续失败 5 次就停止并保存进度。401 和 403 立即停止，不重试。

Wikimedia 要求[客户端标明身份和联系方式](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy)。已批准使用项目的 GitHub 页面，不要使用个人邮箱。

### 缓存与过期

- **新鲜度**：建议每 30 天更新一次。TMDB 有[变更接口](https://developer.themoviedb.org/docs/tracking-content-changes)，一次最多查 14 天，所以更新间隔超过 14 天就要分段查。
- **到期**：对有最长保存期限的来源，取得后 150 天仍未更新的作品自动停止展示，180 天前删除。留 30 天处理失败。
- **现有的缺口**：来源记录里的 `retrieved_at` 目前可以不填，也没有任何程序检查期限。Phase 2.4 应对外部来源设为必填，并增加一个列出和清理到期内容的命令。
- **历史记录是难点。** 快照、反馈事件和旧的审核版本都不可修改，里面保存着当时的片名，会超过 6 个月。[彻底删除](model-serving.md#彻底删除)的步骤目前要人工执行，也不处理会话里的片名和备份。使用 Wikidata 的片名没有这个问题；若以后使用 TMDB 的片名，要先得到第 3 个问题的答复。

### 密钥

- Wikidata 不需要密钥。以下只在使用 TMDB 时适用。
- 只有取数命令读取 `PRISM_TMDB_TOKEN`。**接口服务和前端都不读取它**，`Settings` 里也不加这个字段，服务进程被入侵时拿不到密钥。
- 用 `Authorization` 请求头，不用 `api_key` 查询参数，因为地址会出现在日志、代理和报错里。
- 日志只写作品编号、状态码和次数。异常信息输出前去掉请求头。
- 开发和正式环境用不同的密钥，存放在部署方的密钥管理中。仓库里只有空的示例变量。自动测试使用自编响应，不联网。

### 海报

只保存“来源、路径”这个引用，**不下载图片**。完整地址由服务端按[官方规则](https://developer.themoviedb.org/docs/image-basics)拼出：基础地址、尺寸和路径，前两项来自[配置接口](https://developer.themoviedb.org/reference/configuration-details)。

海报字段已在[片名查询](bilingual-titles.md#海报与以后接入-tmdb)里预留，目前总是 `null`。直接引用外部图片还有两个问题要先决定：用户的 IP 会暴露给图片服务器；图片权利属于第三方。所以第一批**不提供海报**，前端继续用占位图。

### 来源记录

每部作品的 `provenance` 已支持 `snapshot`、`retrieved_at`、`url`、`license`、`content_hash`，其他键也会原样保存。Wikidata 的作品记录会有这些：

```json
{
  "snapshot": "wikidata-2027-01-15",
  "retrieved_at": "2027-01-15T03:00:00Z",
  "url": "https://www.wikidata.org/wiki/Q900001",
  "license": "CC0-1.0",
  "revision": "1234567890",
  "adapter": "wikidata-movie-1"
}
```

## 五、元数据契约提案

需要契约负责人、前端和推荐模块评审。通过之前不实现。

### 比较

| 方案 | 优点 | 缺点 |
|---|---|---|
| 直接在 `items[]` 里加可选字段 | 前端改动最少 | 与 `flow.json` 逐字比对的测试会失败。不需要的客户端也要多付流量。字段缺失的原因说不清 |
| **`include=metadata`** | 与已采用的 `include=feedback` 做法一致，不带参数时响应逐字不变。旧服务端会忽略它 | 只覆盖当前列表里的作品，片库里的旧收藏拿不到 |
| **`GET /items/{item_key}`** | 任何时候都能查一部作品，适合详情抽屉和片库。简介等长文本只在需要时传输 | 每部一次请求，不适合整个列表 |

**建议两个都要，分工不同**：列表带短字段，详情带长文本和完整来源。先做第一个，它能让现有卡片立即可用。

不单独新增 `GET /library`：片库的作品键已在 `feedback` 里，打开某一部时再查详情即可。若以后证明逐部查询太慢，再加批量查询。

### 列表：`include=metadata`

四个会话接口都接受，可以与 `feedback` 同用：`?include=feedback&include=metadata`。带上时，每部作品多一个 `metadata`，顶层多一个 `sources`。

```json
{
  "state_version": 3,
  "snapshot_id": "s3",
  "filters": { "domain": "movie", "themes": [] },
  "items": [
    {
      "item_key": "movie:wikidata:Q900001",
      "title": "灯塔里的钟",
      "score": 0.82,
      "evidence": ["悬疑"],
      "minutes": 104,
      "metadata": {
        "original_title": "The Lighthouse Clock",
        "release_year": 2021,
        "genres": ["剧情", "悬疑"],
        "themes": [],
        "poster_url": null,
        "poster_alt": null,
        "sources": ["wikidata"]
      }
    },
    {
      "item_key": "movie:wikidata:Q900002",
      "title": "无人认领的信",
      "score": 0.79,
      "evidence": [],
      "minutes": null,
      "metadata": null
    }
  ],
  "sources": {
    "wikidata": {
      "name": "Wikidata",
      "url": "https://www.wikidata.org/",
      "license": "CC0-1.0",
      "notice": null,
      "logo_required": false
    }
  }
}
```

字段名沿用[前端提案](../frontend/metadata-proposal.md)，放进一层 `metadata`，与排序结果分开。前端提案里的 `release_label` 和 `series_info` 没有可靠来源，第一版不提供。

### 详情：`GET /api/v2/items/{item_key}`

```json
{
  "item_key": "movie:wikidata:Q900001",
  "domain": "movie",
  "title": "灯塔里的钟",
  "minutes": 104,
  "metadata": {
    "original_title": "The Lighthouse Clock",
    "original_language": "en",
    "release_year": 2021,
    "genres": ["剧情", "悬疑"],
    "themes": [],
    "description": null,
    "description_language": null,
    "poster_url": null,
    "poster_alt": null,
    "sources": ["wikidata"]
  },
  "sources": {
    "wikidata": {
      "name": "Wikidata",
      "url": "https://www.wikidata.org/wiki/Q900001",
      "license": "CC0-1.0",
      "notice": null,
      "logo_required": false
    }
  },
  "as_of": "2027-01-15T03:00:00Z"
}
```

### 字段规则

| 字段 | 类型 | 可空 | 校验 |
|---|---|---|---|
| `metadata` | 对象 | 是 | `null` 表示没有可展示的资料。请求了就一定有这个键 |
| `original_title` | 文本 | 是 | 1–300 个字符 |
| `original_language` `description_language` | 文本 | 是 | BCP 47，如 `en`、`zh-CN`。有 `description` 时后者必填 |
| `release_year` | 整数 | 是 | 1870 至明年 |
| `genres` `themes` | 文本列表 | 否 | 最多 20 项，每项最多 50 个字符，来自 Prism 词表。`[]` 表示**没有记录**，不是“确实没有” |
| `description` | 文本 | 是 | 纯文本，最多 2,000 个字符，不含 HTML。只在详情里返回 |
| `poster_url` | 文本 | 是 | 只允许 `https`，域名须在服务端白名单内 |
| `poster_alt` | 文本 | 是 | 有 `poster_url` 时必填 |
| `sources` | 文本列表 | 否 | 至少一项，每项都能在顶层 `sources` 找到 |
| 顶层 `sources[].notice` | 文本 | 是 | 须**原样显示**的声明。`logo_required` 为真时还要显示标志 |

- **空值一律写 `null`，不省略键。** 前端可以据此区分“旧服务端不支持”和“没有资料”。
- 因许可不能展示的字段也返回 `null`，不说明原因，只在服务端日志里计数。
- `title` 和 `minutes` 仍以列表里的为准。它们来自当时的快照，`metadata` 则是**当前**审核过的资料，两者可能有先后。
- `metadata` 不写进快照，也不算幂等响应的一部分。重放同一请求时，列表不变，资料取当前的。这样下架或到期的内容不会从历史里再次返回。
- 前端按文本节点显示，不当作 HTML。外部图片加上 `referrerpolicy="no-referrer"`。

### 署名

服务端返回要显示的内容，前端负责显示：

- 列表页底部或“关于”页列出顶层 `sources` 里的全部来源和声明。
- 详情页显示这部作品自己的来源和链接。
- 来源要求显示标志时，标志不得比 Prism 自己的更醒目，也不得暗示合作关系。

### 错误

格式不变：`{"error": {"code": …, "message": …}}`。

| 情况 | 列表 | 详情 |
|---|---|---|
| 某部作品没有资料 | 200，`metadata: null` | 200，字段为 `null` |
| 资料读取失败，但列表已算出 | 200，全部 `metadata: null`，日志计数。**资料问题不能让推荐失败** | 503 `SERVICE_UNAVAILABLE` |
| 编号格式不对 | 不适用 | 422 `INVALID_REQUEST` |
| 作品不存在、未审核、已撤下 | 不会出现在新列表里 | 404 `ITEM_NOT_FOUND`，三种情况回答相同，不泄露原因 |
| 不认识的 `include` 值 | 忽略，与现在相同 | 不适用 |

详情接口不需要会话，不返回个人信息，可以带 `ETag` 和 5 分钟的私有缓存。编号里可能有 `/` 等字符，前端要做百分号编码。它让人可以逐个读取目录，**相当于对外提供数据**，所以要有访问频率限制，来源不允许再分发时尤其重要。

### 兼容性

| 组合 | 结果 |
|---|---|
| 旧前端 + 新后端 | 不带参数，响应逐字不变 |
| 新前端 + 旧后端 | 参数被忽略，没有 `metadata` 键，按现在的方式回退。详情返回 404 |
| 新前端 + 新后端 | 显示资料 |

### 实现影响

- **后端**：每次列表多一次查询，按键读取最多 50 部。按“作品、来源”存放展示资料的表已经建好（`media_presentations`），删除一个来源就是删除它的行。目前只有原名、语言和年份。简介和海报只进这张表，不进推荐用的记录，所以不会误入向量或训练。电影的中英文片名后来[单独实现](bilingual-titles.md)，用独立的查询接口，不占用这里的 `metadata`。
- **推荐模块**：`recommend` 的接口不变。
- **前端**：`MediaPresentationMetadata` 的字段名已基本一致，HTTP 模式下改为读取 `item.metadata`。

## 六、Phase 2.4 的步骤

| 步骤 | 内容 | 需要先决定 | 完成标准 |
|---|---|---|---|
| 1 **已完成** | 许可登记，审核和导出时检查 | 各来源的结论，仍要由人登记 | 没有登记的用途一律被拒绝，有测试 |
| 2 **已完成** | 展示资料表：原名、年份、语言。海报引用和到期检查已推迟 | — | 删除一个来源后，库里查不到它的任何展示资料 |
| 3 **已完成** | Wikidata 转换程序和类型词表，由**推荐模块**编写。[格式](wikidata-adapter-handoff.md)已写明并有测试。转换程序和签核过的 13 个类型已合并到 `main`。首批的转换结果[已通过接收检查](wikidata-import-plan.md#真实的转换结果) | — | 用自编响应测试缺失、重复、多值、单位换算和编号合并 |
| 4 **已完成** | [取数命令](wikidata-acquisition.md)：选片、限流、重试、断点 | — | 不联网的测试覆盖 429、超时、中断和半份文件 |
| 5 **已取数，待人工抽查** | 试运行 500 部，分成[两组各 250 部](wikidata-acquisition.md#试运行结果) | 由谁抽查和复核 | 两份清单分别显示各项内容的缺失比例，人工抽查 |
| 6 **已取数，通过验收** | 首批 5,000 部，另有 141 部待复核。见[取数结果](catalog-5000-plan.md#取数结果) | 由谁复核 | [验收标准](catalog-5000-plan.md#验收标准)全部满足 |
| — **方案已写好，未执行** | [导入 5,000 部的命令、验证和回滚](wikidata-import-plan.md)，已用自编数据和[真实的 5,000 部](wikidata-import-plan.md#真实的-5000-部)演练 | 方案里[开始之前](wikidata-import-plan.md#一开始之前)还没有解决的三项 | 按方案逐步核对 |
| 7 | 新的先验信号 | 推荐模块离线评估 | 新用户的列表不再按编号排列 |
| 8 | `include=metadata`，再是详情接口 | 本提案通过 | `flow.json` 逐字一致，旧前端测试通过 |

第 1、2 步与来源无关，已经完成。TMDB 只有在得到书面许可后才作为第二个来源加入第 3 步。

第一批只用 Wikidata，所以范围可以缩小：

- **推迟到接入 TMDB 时再做**：密钥管理、标志和声明、到期检查与清理、海报引用。许可登记表仍要有期限和声明两列，以免以后改表。
- **仍然要做**：转换程序、类型词表、取数命令，以及登记 Wikidata 的许可。
- **选定 Wikidata 不等于同意取数。** 每次联网都要单独批准，已批准过的只有五部试取和 500 部试运行。

## 待决定

| 问题 | 由谁决定 |
|---|---|
| 第一批来源（**已决定：Wikidata**，2026-12-22） | 产品负责人 |
| 是否联系 TMDB。不影响第一批 | 产品负责人 |
| 作品编号用 `movie:wikidata:Q…` | 产品负责人、契约负责人 |
| 元数据契约，以及先做哪一步 | 契约负责人、前端 |
| 用什么先验。评分只用于诊断，知名度不能代替质量，所以要另选信号或改变默认排序。**这一项必须在第一批上线前解决** | 推荐模块 |
| 0 票是否改为未知；是否按票数折算。接入有评分的来源时才需要 | 推荐模块 |
| 转换程序、类型词表、主题映射和评分覆盖分析由谁维护（**已决定：推荐模块**，2026-12-22）。取数、导入、存储和许可由后端负责 | 产品负责人 |
| 第一批上线的电影按什么范围选（**已决定：5,000 部**，2026-12-22）。组成、预计工作量和还要决定的事见[取数计划](catalog-5000-plan.md) | 产品负责人 |
| 向量和模型能否用 CC0 之外的文本 | 法务或产品负责人 |
| 访问频率限制、海报是否经自己的服务器转发 | 部署负责人 |

**建议推荐模块更新台账**（`docs/ml/data_sources.md`，后端不能修改）：TMDB 的完整条款现在可以读到，缓存时限、机器学习、衍生内容和终止后删除都有明文，不再是“待核实”；声明文字应改用条款中的版本。
