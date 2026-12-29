# Recommendation Evidence V3 · 给 Claude 的内部接口提案

本提案只供后端评审。未修改 contracts、app、数据库、服务配置或 structured-evidence-2。不要把新版本加进旧 KNOWN_EVIDENCE，结构不同。调用和输出均用原创样本，无真实模型调用。决策依据见[数据审计](phase5.md)，比较结果见[合成报告](phase5_results.md)。

后端接入测试可直接使用 [Claude 离线验收](#claude-离线验收) 的五个合成样例。

## 调用边界

- [experiment](../../backend/domains/semantic_v3.py) 返回 Slate。rows 沿用推荐列表形状，decisions 与 rows 同序并保存原始贡献。内部对象含喜欢和目录，不缓存到其他用户，不写日志，不交给 LLM。运行时只允许 movie:synthetic 和 synthetic- 快照，命名检查用于防误接，不能授权数据。
- 后端解析同会话、同 snapshot_id 的当前有效显式喜欢，按原始 request 的版本重放。传有资格展示的同版电影目录，含重复键时完全相等才折叠。先按语言、许可、用户排除和时长筛选，再取候选。喜欢可以在候选池外。avoided 来自后端，排除命中与无可核验标签项。绝不向用户解释其他被排除作品。
- Retrieval.recall(references, eligible) 只接收当前请求的有效喜欢键和合格候选键，返回逐对 Neighbour(item_key, reference_key, cosine)。每通道每候选取最佳正相似度，同分取字典序更小的参考键，拒绝池外、未知喜欢、非有限、越界和跨版本结果。结构和向量赢家可以不同。cf 与 semantic 可分别注入，当前一次实验至多附加一种通道。精确词袋用于测试管线，不会自动编码。
- [project](../../backend/domains/evidence_v3.py) 只接受已获字段级批准的输入。allowed_keys 为本次仍可展示的键，active_likes 必须由服务重新查询，不能直接抄旧快照。任一原始喜欢撤销、集合变化、候选或参考撤权、版本不符或同维度主标注冲突，停止旧解释，不改选参考。后端另验登录归属、状态版本、来源许可、原始排名与列表顺序。只有服务掌握这些凭据。

## 如何解读一条证据

|路径|意义与限制|
|---|---|
|version、snapshot、source、item_key|版本和候选定位。结构事实从该快照的候选与 reference_key 对应字段复核。年份取 release_year，family 取 family_id。片名另按语言和权利查展示表|
|filters|保留本次请求主题、实际命中、分钟上限、作品分钟和避开条件。matched 可能来自类型或标签。硬条件不能当喜欢，不宣称完整排除未标注类型|
|ranking.factors|use=ranking 表示实际正贡献。结构化 shared 记交集及有实质交集时的近年、近时长。creators 只称主创，不编角色。repetition_sources 给每个共享类型的活动喜欢，取其中最高重复强度。年份与分钟可有贡献但 shared 为空时不说喜欢原因|
|ranking.relevance|结构各分量乘 1−effective_share，余弦乘 effective_share，求和为重排前相关性。类型重复支持度来自全部有效喜欢。向量 space 指向冻结特征、模型版本和维度，computed 只证明计算相似性。CF 也不能推出剧情、观众群体事实或偏好概率|
|selection|与排序分开。families 去同源系列，mmr-1 的惩罚为首项相关性除以 3 乘已选最大冗余。cold-start-1 用筛选 JSON 作稳定盐，按类型与年代探索。MMR 和冷启动 rows.score 均为名次倒数。不得转百分比或声称某因素唯一决定名次|
|comparisons|仅比较实际有效参考的 theme、setting、mood、pacing、relationship、narrative。双方都要有同一受控词表下的一项可比主标注，缺一则省略。shared 和 different 只描述标注，不推出整部影片相同或相反。use=display_only 永远不能说成算法加分原因|
|candidate、reference|双方均带项目键、快照、dimension、value、origin、locator 和 method_version。fact 是来源直接记录，extracted 是已授权文本的可定位提取，inferred 是不确定推断。推断默认不进入生成文案。实际抽取器、模型、来源核查和标注正确性未验证|

## 可复验样例

在仓库根用 Python 标准库执行。简化词袋的坐标依次为救援、轨道、海岛。仅合成样例采用按空格分词的零基定位。

```python
import json
from backend.domains.evidence_v3 import Annotation, project
from backend.domains.media import Media, Provenance
from backend.domains.semantic_v3 import ExactVectors, experiment

s = "synthetic-example-1"
a = Media(item_key="movie:synthetic:a", title="A", provenance=Provenance(s),
          genres=("adventure",), description="rescue in orbit")
b = Media(item_key="movie:synthetic:b", title="B", provenance=Provenance(s),
          genres=("adventure",), minutes=98, description="rescue on island")
index = ExactVectors(s, "example-bow-3d-1", "semantic", {a.item_key: (1,1,0), b.item_key: (1,0,1)})
slate = experiment(catalog=[b], snapshot=s, liked=[a], filters={"domain":"movie","themes":[],
                   "max_minutes":100}, excluded=[], channel=index, share=.5)
marks = [Annotation(m.item_key, s, dim, m.description.split()[n], "extracted",
                    f"description.word-{n}", "fixture-parser-1")
         for m in (a,b) for dim,n in (("theme",0),("setting",2))]
rows = project(slate, snapshot=s, active_likes=frozenset([a.item_key]),
               allowed_keys=frozenset([a.item_key,b.item_key]), annotations=marks)
print(json.dumps(rows[0], ensure_ascii=False, allow_nan=False))
```

实际返回对象如下，重复来源列表仅供审计。

```json
{
  "version": "recommendation-evidence-3",
  "item_key": "movie:synthetic:b",
  "source": "synthetic",
  "snapshot": "synthetic-example-1",
  "filters": {
    "themes": [],
    "matched": [],
    "max_minutes": 100,
    "minutes": 98,
    "avoided": []
  },
  "ranking": {
    "strategy": "structured-movie-2+semantic",
    "space": "example-bow-3d-1",
    "requested_share": 0.5,
    "effective_share": 0.5,
    "relevance": 0.33675799086757985,
    "factors": [
      {
        "channel": "structured",
        "reference_key": "movie:synthetic:a",
        "origin": "fact",
        "use": "ranking",
        "contributions": {
          "genres": 0.0684931506849315,
          "repetition": 0.0182648401826484
        },
        "repetition_sources": {
          "adventure": [
            "movie:synthetic:a"
          ]
        },
        "shared": {
          "genres": [
            "adventure"
          ]
        },
        "confidence": "observed_fields_only"
      },
      {
        "channel": "semantic",
        "reference_key": "movie:synthetic:a",
        "origin": "computed",
        "use": "ranking",
        "space": "example-bow-3d-1",
        "cosine": 0.4999999999999999,
        "contributions": {
          "cosine": 0.24999999999999994
        },
        "confidence": "similarity_only"
      }
    ]
  },
  "selection": {
    "method": "families",
    "rank": 1,
    "mmr_penalty": 0,
    "family_id": null,
    "exploration": null
  },
  "comparisons": [
    {
      "dimension": "setting",
      "relation": "different",
      "use": "display_only",
      "candidate": {
        "item_key": "movie:synthetic:b",
        "snapshot": "synthetic-example-1",
        "dimension": "setting",
        "value": "island",
        "origin": "extracted",
        "locator": "description.word-2",
        "method_version": "fixture-parser-1"
      },
      "reference": {
        "item_key": "movie:synthetic:a",
        "snapshot": "synthetic-example-1",
        "dimension": "setting",
        "value": "orbit",
        "origin": "extracted",
        "locator": "description.word-2",
        "method_version": "fixture-parser-1"
      },
      "confidence": [
        "text_supported",
        "text_supported"
      ]
    },
    {
      "dimension": "theme",
      "relation": "shared",
      "use": "display_only",
      "candidate": {
        "item_key": "movie:synthetic:b",
        "snapshot": "synthetic-example-1",
        "dimension": "theme",
        "value": "rescue",
        "origin": "extracted",
        "locator": "description.word-0",
        "method_version": "fixture-parser-1"
      },
      "reference": {
        "item_key": "movie:synthetic:a",
        "snapshot": "synthetic-example-1",
        "dimension": "theme",
        "value": "rescue",
        "origin": "extracted",
        "locator": "description.word-0",
        "method_version": "fixture-parser-1"
      },
      "confidence": [
        "text_supported",
        "text_supported"
      ]
    }
  ]
}
```

## 后端生成与验收建议

1. 现有 app/catalog/model_use.py 仅处理片名用途。扩展前逐字段审批本地推理或指定外部供应商、地域、日志留存、删除与再利用。未批准时保持关闭，展示权限不能传递到模型。真实来源还需绑定 source_revision、catalog_revision、文本哈希、语言、受控词表版、片段范围、模型及维度、编码配方、许可记录、过期与署名。逐参考查询保留精确或近似检索标志，勿从聚合后的 near 猜参考。
2. 由后端把授权证据投影成请求内短 ID 和允许的陈述类型，保留内部 ID 到 V3 路径映射。例如 r1 对应结构 shared.genres，c1 对应 comparisons 的共同主题，c2 对应不同设定，f1 对应片长与上限。只传白名单标签和占位符，过滤提示注入。隐藏真实身份、完整历史、原文、内部键、分数、推断和未获模型许可的字段。片名优先在服务端回填。
3. 要求模型每句返回引用 ID 和句型，后端检查所指对象、支持关系、限定语、差值方向和数值。只接受能用已批准词表与句型重新构造的陈述。此例可写“你喜欢的《A》和《B》都属于冒险类。《B》长 98 分钟，符合 100 分钟的上限。两部简介都提到救援，《A》的场景在轨道上，《B》则在岛上。”不能写“因为你偏爱海岛救援，喜欢它的概率是 50%”。没有独立标注时，不能由余弦推出救援。
4. 超时、无引用、越界、来源变化或不可验证时丢弃模型输出。仍有权限时只按已核事实套模板，证据不足就只报筛选或探索，撤权时整页重新请求。生成端无写入能力。上线前对同名、缺标注、撤销、分叉的通道赢家、恶意文本、旧版本、重放及引证准确率做后端回归。此处只交付提案与内部结构，无真实外发或跨团队改动。

## Claude 离线验收

从仓库根执行，标准库即可。[acceptance_cases](../../tests/ml/test_phase5.py#L234) 复用本文件上方示例所用的 experiment 和 project。返回按样例名索引的五条原始 V3 证据，每次重建，既不需要服务器也不读外部文件。只在测试中导入，服务运行时代码不依赖 tests。

```python
from tests.ml.test_phase5 import acceptance_cases

cases = acceptance_cases()
row = cases["split_references"]
print([(f["channel"], f["reference_key"]) for f in row["ranking"]["factors"]])
print([(c["dimension"], c["reference"]["item_key"]) for c in row["comparisons"]
       if c["relation"] == "shared" and "uncertain" not in c["confidence"]])
```

预期输出

```text
[('structured', 'movie:synthetic:orbit'), ('semantic', 'movie:synthetic:rescue')]
[('theme', 'movie:synthetic:rescue')]
```

直接取完整 JSON 与运行回归

```powershell
python -B -S -c "import json; from tests.ml.test_phase5 import acceptance_cases; print(json.dumps(acceptance_cases(), sort_keys=True, allow_nan=False))"
python -B -S -m unittest tests.ml.test_phase5 -v
```

表中键省略 `movie:synthetic:`。每例只放一个候选，验收依据与降级，不比较榜单效果。除 genre_only 外候选都是 adventure 的 island，短句为 rescue on island。参考 orbit 是 adventure，短句为 memory in orbit。参考 rescue 是 drama，短句只有 rescue。四维词袋按 memory、orbit、rescue、island 排列。0.5 是既有合成实验的请求占比。以下小数为重排前相关性，取六位近似。

|样例|实际排序依据|仅供对照|不能说|
|---|---|---|---|
|same_genre|orbit 的 genres 与 repetition，余弦为零，回到结构分 0.173516|设定为海岛与轨道，主题为救援与记忆。双方 tense 都是推断|两片都讲救援、同样紧张或设定相似加分|
|shared_theme|仅 rescue 的正余弦，贡献 0.353553，无类型交集|两段文字都提到救援，参考缺设定，省略设定对照|两片类型相同、都发生在海岛，或主题标签直接加分|
|split_references|orbit 支持类型与重复强度，rescue 支持余弦，总计 0.483690|只与 rescue 共享救援主题，和 orbit 有设定、主题差异。过滤掉不确定的共同情绪|把两个因素归给同一喜欢，或称用户喜欢紧张的救援故事|
|genre_only|plain 与 bare 只有 adventure，缺向量，结构分 0.173516|无简介、无注释，comparisons 为空|补出共同剧情、场景、节奏或语义命中|
|no_vectors|与 shared_theme 输入相同，仅清空向量。无正分，cold-start-1，相关性 0|即使保留双端注释也无获胜参考，factors 和 comparisons 均为空|沿用上次参考或主题、把探索名次当成喜欢概率|

类型重复项按全部有效喜欢计算，单条也可以有正值，不能据此说用户多次喜欢。出现 `relation=shared` 时仍须核查双端来源。只要任一端是 inferred 或 uncertain，默认不进入文案。上面的最小示例只筛选合成输入，服务还须核验许可。不同类型由样例输入给出，V3 未提供双方完整类型表，不能从缺少正贡献反推类型不同。

### 失效边界与现有回归

以下位置均在 [test_phase5.py](../../tests/ml/test_phase5.py)，用上面的 unittest 命令即可复验。

|负责位置|条件和结果|测试定位|
|---|---|---|
|project|活动喜欢集合改变，即使作品仍可见也整页抛 ValueError|[EvidenceTests.test_undo_even_when_the_title_is_still_visible](../../tests/ml/test_phase5.py#L201)|
|project|任一候选或原始喜欢不在 allowed_keys，作品或注释快照不符，相关作品同维度主注释冲突，均抛 ValueError。完全相同的重复标注可折叠|[EvidenceTests.test_revoke_an_input_or_change_version](../../tests/ml/test_phase5.py#L185)|
|experiment → project|先决定有效赢家或冷启，再按赢家取双端标注。整路无正余弦时混合回退结构，单项缺向量时无该项语义因素。strategy 和 space 仅记录请求配置，不证明命中|[Phase5Ranking.test_no_signal_and_partial_coverage](../../tests/ml/test_phase5.py#L90)、[AcceptanceTests.test_missing_vectors_drop_previous_reference_even_with_valid_annotations](../../tests/ml/test_phase5.py#L306)|
|project 与评估函数|单边缺失则省略，双端推断仍可留作内部不确定对照，不能算作可信共同内容|[EvidenceTests.test_annotations_need_two_sides_and_do_not_change_ranking](../../tests/ml/test_phase5.py#L166)、[test_cosine_and_model_inference_are_insufficient](../../tests/ml/test_phase5.py#L178)|

**服务端负责取可信输入并处理失败。** 测试辅助函数 proof 假设全部可见且喜欢有效。线上必须独立核对会话、snapshot_id、state_version、当前有效喜欢、片单及顺序、目录与向量版本、字段权限、注释来源和模型用途。project 不回查这些状态，也无法察觉调用方仍传旧集合或旧向量。撤权、向量失效或撤销时先作废旧缓存与解释，按当前合法输入重新排序和投影。不得只删掉报错字段继续用旧列表，不得把整个内部对象送给模型。公开接口与 structured-evidence-2 保持不变。
