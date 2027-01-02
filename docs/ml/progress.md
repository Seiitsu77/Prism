# Phase 6C · 无 Like 时应用确认过的叙事偏好

[32 行对照、最短调用及虚构素材审核清单](phase6c.md) · [隔离入口](../../ml/phase6c_trial.py) · [专项与对照表生成](../../tests/ml/test_phase6c_trial.py)

- 分支 feature/recommendation，起点本地与远端均为 `01dca25e89b4991b7804cca355d897dfa93ae56d`，main a4171cb。后端从 bdf435b 更新至 73fc0d9，前端从 9de7192 更新至 035859c，核对差异后接口仍与约定一致。只提交 `ml/phase6c_trial.py`、`tests/ml/test_phase6c_trial.py`、`docs/ml/phase6c.md` 及 `docs/ml/progress.md` 本节。六个原有工作区文件的未提交内容保留。
- 修改前锁定 16 个完整 6B 返回值的 JSON 摘要，见专项 FROZEN。两组的 base、V3 原始行和候选集合均与原版一致。32 组中硬限制违规共 0 项。仅 direct 的 0111、0101 改变顺序，首个有 payoff 标注的候选分别从第 2、第 3 位移至首位。单独交换两部影片的叙事标注后，0111 优先对象随之切换。无 Like 不传参考片标注或向量，不从文本推断偏好。
- 原有专项 47 项通过，6C 专项 9 项通过，合跑 56 项通过。**暂存区独立副本 263 项通过，工作区 271 项通过**，各有 1,758 个子测试通过。沿用 6B 无模型回归范围，各排除 38 项模型训练、推理及相关研究实验。所选用例 0 失败、0 跳过。工作区多出的 8 项来自原有 test_anime_pilot.py 和 test_anime_snapshot.py。scope 及两次空白检查通过，Git 提示换行转换。
- 另用后端已提交的合成 render_trial 与当前推荐结果在临时目录复验，64 个双语对象全部通过 JSON 往返、顺序、首位、模式和空结果约束，direct 4、reference 8、none 52。仅核对两方数据，尚未验证前端渲染、三方联验或真实会话。没有公共接口请求。未接真实内容、模型、数据库或服务，未验证真实收益和 Linux 性能。未推送、合并或部署。

### 仓库根 PowerShell 复验

下列命令分别在开发前、完成后执行。Git 只获取指定提交对象，不更新跟踪引用。完整回归使用本模块原有 Windows 环境。

```powershell
git status -sb
git branch --show-current
git log -1 --format="%H %s"
git ls-remote --heads origin refs/heads/main refs/heads/feature/recommendation refs/heads/feature/agent-backend refs/heads/feature/frontend
git fetch origin --no-write-fetch-head --no-tags --refmap= refs/heads/feature/recommendation refs/heads/main
git fetch origin --no-write-fetch-head --no-tags --refmap= refs/heads/feature/agent-backend refs/heads/feature/frontend
if ($LASTEXITCODE) {exit 1}
git log --oneline bdf435b..73fc0d9
git diff --stat bdf435b 73fc0d9
git log --oneline 9de7192..035859c
git diff --stat 9de7192 035859c
python -B -S -m unittest tests.ml.test_phase5 tests.ml.test_phase6a_audit tests.ml.test_phase6b_trial -q
@'
import hashlib, json
from itertools import product
from ml.phase6b_trial import run_trial
states = {}
for like,taste,tonight,evidence in product((False,True),repeat=4):
    bits = f"{int(like)}{int(taste)}{int(tonight)}{int(evidence)}"
    states[bits] = run_trial(dict(liked=["f2"] if like else [],max_minutes=110,taste=taste,tonight=tonight,evidence=evidence))
    print(bits,states[bits]["order"])
print(hashlib.sha256(json.dumps(states,sort_keys=True,allow_nan=False).encode()).hexdigest())
'@ | python -B -S -
python -B -S -m unittest tests.ml.test_phase6c_trial -v
python -B -S -m unittest tests.ml.test_phase5 tests.ml.test_phase6a_audit tests.ml.test_phase6b_trial tests.ml.test_phase6c_trial -q
python -B -S -m tests.ml.test_phase6c_trial
$env:PYTHONIOENCODING = 'utf-8'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:MLFLOW_DISABLE_TELEMETRY = 'true'
$env:OMP_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$py = '.\ml\raw\v23\Scripts\python.exe'
$env:PRISM_TESTS = 'not (BenchmarkTests or ProfileTest or ExperimentTest or ReportTest or TemporalTest or IsolationTest or test_sparse_cosine or test_movie_fields_and_cosine or test_local_mean_pooling or test_unified_report or test_tuned_fold or test_composite_prior or test_batches_early) or test_existing_seal or test_recovery_never'
& $py -B -c "import os, sys, pytest; from pathlib import Path; sys.path.append(str(Path('ml/.venv/Lib/site-packages').resolve())); sys.exit(pytest.main(['-q','-p','no:cacheprovider','tests/ml','--tb=short','-rs','-k',os.environ['PRISM_TESTS']]))"
```

在同一环境中单独导出暂存区代码与合成依赖复验。以下范围检查在单独暂存本节后运行，原有进度文件内容未随本轮提交。

```powershell
@'
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import check_output, run
import sys
paths = check_output(["git","ls-files","-z","--","backend/*.py","ml/*.py","ml/*.json","app/*.py",
                      "tests/ml/*.py","tests/ml/fixtures/cases.jsonl","contracts/flow.json",
                      "docs/agent/wikidata-adapter-handoff.md"])
with TemporaryDirectory(dir="ml", prefix="phase6c-check-") as folder:
    root = Path(folder).resolve()
    run(["git","checkout-index","--prefix=" + root.as_posix() + "/","-z","--stdin"],input=paths,check=True)
    assert not (root/"tests/ml/test_anime_snapshot.py").exists()
    site = Path("ml/.venv/Lib/site-packages").resolve()
    code = "import os, sys, pytest; from pathlib import Path; sys.path.append(sys.argv[1]); sys.exit(pytest.main(['-q','-p','no:cacheprovider','tests/ml','--tb=short','-rs','-k',os.environ['PRISM_TESTS']]))"
    run([sys.executable,"-B","-c",code,str(site)],cwd=root,check=True)
'@ | & $py -B -S -
python scripts/check_scope.py
git diff --check
git diff --cached --check
git diff --cached --name-only
git diff --cached --stat
git status -sb
git log -1 --format="%H %P"
```

### 额外的双语适配器复验

仅此可选复验需要本地已有后端提交对象和本模块虚拟环境。临时副本限定在 ml 下，使用固定的合成测试适配器，拦截网络与数据库连接，不保存回复。

```powershell
@'
import json, sys
from collections import Counter
from io import BytesIO
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile
from ml.phase6c_trial import run_trial

rev = "73fc0d976a7a709c14a426ebf1baf37044480e37"
paths = ["app/evidence_v3.py", "app/catalog/*.py", "app/db/*.py", "app/errors.py", "app/files.py",
         "app/telemetry.py", "tests/agent/phase6b_films.json", "tests/agent/evidence_permissions.py",
         "tests/agent/phase6[bc]_cases.py", "tests/agent/phase6[bc]_advisor.py"]
archive = check_output(["git","archive","--format=zip",rev,"--",*paths])
with TemporaryDirectory(dir="ml", prefix="phase6c-advisor-") as tmp:
    root = Path(tmp).resolve()
    with ZipFile(BytesIO(archive)) as z:
        z.extractall(root)
    for package in ("tests","tests/agent","app"):
        (root/package/"__init__.py").touch()
    sys.path.insert(0,str(root))
    with (patch("socket.socket.connect", side_effect=AssertionError("offline")),
          patch("sqlalchemy.create_engine", side_effect=AssertionError("no db")),
          patch("psycopg.connect", side_effect=AssertionError("no db"))):
        from tests.agent.phase6c_advisor import render_trial
        from tests.agent.phase6c_cases import STATES, VARIANTS
        modes = Counter()
        for code, state in STATES.items():
            for variant in VARIANTS:
                result = json.loads(json.dumps(run_trial(state, variant), allow_nan=False))
                expected = ("reference" if code in ("1111","1101") else
                            "direct" if code in ("0111","0101") and variant == "direct" else "none")
                for locale in ("zh-CN","en"):
                    view = render_trial(state, result, locale, variant)
                    assert json.loads(json.dumps(view, allow_nan=False)) == view
                    assert view["snapshot"] == result["snapshot"] and view["order"] == result["order"]
                    assert view["lead"] == next(iter(result["order"]), None)
                    assert view["preference_mode"] == expected
                    if not result["order"]:
                        assert view["alternative"] is None and view["basis"] == []
                    modes[expected] += 1
        assert modes == {"reference":8,"direct":4,"none":52}
        print(modes)
'@ | .\ml\.venv\Scripts\python.exe -B -
```

# Phase 6B · 确认叙事偏好后的本地排序试验

[交接示例、S0–S5 逐片结果、正贡献、过滤与覆盖率](phase6b.md) · [纯函数](../../ml/phase6b_trial.py) · [离线复验](../../tests/ml/test_phase6b_trial.py)

- 起点为 feature/recommendation 本地与远端 `053d94e3b73abe333d765ea68d1d91f28ac39dc3`，远端 main a4171cb、后端 a13963b、前端 47f92d3。只提交 `ml/phase6b_trial.py`、`tests/ml/test_phase6b_trial.py`、`docs/ml/phase6b.md`、`docs/ml/progress.md` 本节。保留其余六个已有工作区文件及其未提交内容。
- 固定合成夹具下，快开场要求将候选缩至 b2、b3。确认叙事偏好后 b3 排第一，单独交换叙事标签后 b2 排第一。整组证据撤权且仍要求快开场时为空，主动取消快开场后恢复四部的纯结构排序。无公共契约请求，默认路径未改。
- Windows 11 AMD64，Python 3.13.15，pytest 9.2.0。原有 V3 与 6A 共 35 项通过。6B 专项首批 8 项通过，加入会话模拟后 12 项通过，补充通道输入断言后仍为 12 项通过。交接示例重复调用结果相等。
- **暂存区独立副本 254 项通过，工作区 262 项通过**。两次各有 1,726 个子测试通过，0 失败，0 跳过，均主动排除 38 项模型训练、推理与相关研究实验测试。工作区多出的 8 项来自既有 test_anime_pilot.py 与 test_anime_snapshot.py，不叠加统计。scope 与两项空白检查均通过，Git 有换行转换提示。
- 当前状态、会话失效与用途许可仅进程内模拟，未验证三方集成、真实数据、模型效果、用户收益或 Linux 性能。集成负责人需在临时副本复验 Claude 双语解释、Gemini 展示及实际调用方的失效处理。无推送、合并或部署。

仓库根 PowerShell，修改前先跑原有专项，修改后运行 6B 专项和受限回归。

```powershell
git status -sb
git branch --show-current
git log -1 --format="%H %s"
git ls-remote --heads origin refs/heads/main refs/heads/feature/recommendation refs/heads/feature/agent-backend refs/heads/feature/frontend
git fetch origin --no-write-fetch-head --no-tags --refmap= refs/heads/feature/recommendation refs/heads/main
python -B -S -m unittest tests.ml.test_phase5 tests.ml.test_phase6a_audit -q
python -B -S -m unittest tests.ml.test_phase6b_trial -v
$env:PYTHONIOENCODING = 'utf-8'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:MLFLOW_DISABLE_TELEMETRY = 'true'
$env:OMP_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$py = '.\ml\raw\v23\Scripts\python.exe'
$env:PRISM_TESTS = 'not (BenchmarkTests or ProfileTest or ExperimentTest or ReportTest or TemporalTest or IsolationTest or test_sparse_cosine or test_movie_fields_and_cosine or test_local_mean_pooling or test_unified_report or test_tuned_fold or test_composite_prior or test_batches_early) or test_existing_seal or test_recovery_never'
& $py -B -c "import os, sys, pytest; from pathlib import Path; sys.path.append(str(Path('ml/.venv/Lib/site-packages').resolve())); sys.exit(pytest.main(['-q','-p','no:cacheprovider','tests/ml','--tb=short','-rs','-k',os.environ['PRISM_TESTS']]))"
```

在上述环境中，暂存本轮代码和测试后复验独立副本。检查范围时已单独暂存本节，未包含进度文件原有本地改动。

```powershell
@'
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import check_output, run
import sys
paths = check_output(["git","ls-files","-z","--","backend/*.py","ml/*.py","ml/*.json","app/*.py",
                      "tests/ml/*.py","tests/ml/fixtures/cases.jsonl","contracts/flow.json",
                      "docs/agent/wikidata-adapter-handoff.md"])
with TemporaryDirectory(dir="ml", prefix="phase6b-check-") as folder:
    root = Path(folder).resolve()
    run(["git","checkout-index","--prefix=" + root.as_posix() + "/","-z","--stdin"],input=paths,check=True)
    assert not (root/"tests/ml/test_anime_snapshot.py").exists()
    site = Path("ml/.venv/Lib/site-packages").resolve()
    code = "import os, sys, pytest; from pathlib import Path; sys.path.append(sys.argv[1]); sys.exit(pytest.main(['-q','-p','no:cacheprovider','tests/ml','--tb=short','-rs','-k',os.environ['PRISM_TESTS']]))"
    run([sys.executable,"-B","-c",code,str(site)],cwd=root,check=True)
'@ | & $py -B -S -
python scripts/check_scope.py
git diff --check
git diff --cached --check
git diff --cached --name-only
git diff --cached --stat
git status -sb
git log -1 --format="%H %P"
```

# Phase 6A R1 · 合成授权与跨批复验

**重放**　`python -B -S -m ml.phase6a_audit`。仅改审计工具、[专项测试](../../tests/ml/test_phase6a_audit.py)和本模块文档。[跨批示例与 C1–C5 判定](phase6a-sources.md#r1-复验与分批重放)。

- 复验起点本地和远端 feature/recommendation 同为 `929759fcd3cb82f874c8fb0bdadda211a7716df0`。远端 main a4171cb、后端 b3a061a、前端 0502c8b。下方 git log 命令定位本轮本地提交，远端未推送。原有 6 个本地改动文件未随本轮提交。
- 原 10 项专项通过。先加回归，15 项中报告 7 个失败与 1 个错误（含子测试）。复现改正文或作品仍聚合、第二条短评复用授权、改作品及署名组合或仅改剧透、正文仍展示、去重访问无权正文，尚无跨批接口。首次修正后 3 项失败，分别为自动比较仍访问空正文、旧测试期望改写短评继承同意、同一审核键复用给不同文本。修正元数据比较边界，将选择移到独立授权表，给独立样本分别配置审核依据，补跨批撤销与多版本测试。
- 最终标准库专项 17 项通过，pytest 专项 17 项与 17 个子测试通过。**隔离暂存版完整 tests/ml 通过 280 项及 1,718 个子测试**。当前工作区完整回归通过 288 项及 1,718 个子测试。多出的 8 项包含未跟踪 test_anime_snapshot.py 的 7 项和本地 test_anime_pilot.py 新增的 1 项。两套均无跳过，不累加。scope、工作区及暂存区空白检查通过。Git 有换行转换提示。
- 内置 R1–R10 与 929759f 输出逐字节一致，网络与文件写入拦截下亦相同。10 行、9 键、4 身份命中、身份覆盖 3/5、社区覆盖 1/5，R8 仅核身份。独立反例均不入分母。C1 整键持续隔离，C2 旧许可不随改写转移，C3 同一会话逐记录逐项确认及撤销，C4 防止错片、署名替换及剧透展开，C5 同文独立依据计两条评论，不推断人数。
- Windows 11 AMD64（10.0.26300），Python 3.13.15，pytest 9.2.0。审计只用标准库，完整回归复用本地 ML 依赖及既有临时合成夹具。未接真实数据、真实模型、数据库、权限服务或线上排序。无新公共契约请求。未做跨分支集成、真实效果与 Linux 性能验收。可信清单及内存状态仅限本地模拟。

仓库根 PowerShell，专项命令在修改前、回归复现时及修复后重复执行。

```powershell
git status -sb
git branch --show-current
git log -1 --format="%H %s"
git ls-remote --heads origin refs/heads/main refs/heads/feature/recommendation refs/heads/feature/agent-backend refs/heads/feature/frontend
git fetch origin --no-write-fetch-head --no-tags --refmap= refs/heads/feature/recommendation refs/heads/main
python -B -S -m unittest tests.ml.test_phase6a_audit -q
$env:PYTHONIOENCODING = 'utf-8'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:MLFLOW_DISABLE_TELEMETRY = 'true'
$env:OMP_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$py = '.\ml\raw\v23\Scripts\python.exe'
& $py -B -m pytest -q -p no:cacheprovider tests/ml/test_phase6a_audit.py
& $py -B -c "import sys, pytest; from pathlib import Path; sys.path.append(str(Path('ml/.venv/Lib/site-packages').resolve())); sys.exit(pytest.main(['-q','-p','no:cacheprovider','tests/ml','--tb=short','-rs']))"
python scripts/check_scope.py
git diff --check
git diff --cached --check
git diff --cached --name-only
git log -1 --format=%H --grep="Bind synthetic review permissions"
```

在上方环境中从暂存区独立复验全部模块测试，临时目录只含跟踪的源码、配置和合成测试依赖。

```powershell
@'
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import check_output, run
import sys
paths = check_output(["git","ls-files","-z","--","backend/*.py","ml/*.py","ml/*.json","app/*.py",
                      "tests/ml/*.py","tests/ml/fixtures/cases.jsonl","contracts/flow.json",
                      "docs/agent/wikidata-adapter-handoff.md"])
with TemporaryDirectory(dir="ml", prefix="phase6a-r1-") as folder:
    root = Path(folder).resolve()
    run(["git","checkout-index","--prefix=" + root.as_posix() + "/","-z","--stdin"],input=paths,check=True)
    assert not (root/"tests/ml/test_anime_snapshot.py").exists()
    cmd = [sys.executable,"-B","-S","-m","ml.phase6a_audit"]
    assert check_output(cmd,cwd=root) == check_output(cmd)
    site = Path("ml/.venv/Lib/site-packages").resolve()
    code = "import sys, pytest; sys.path.append(sys.argv[1]); sys.exit(pytest.main(['-q','-p','no:cacheprovider','tests/ml','--tb=short','-rs']))"
    run([sys.executable,"-B","-c",code,str(site)],cwd=root,check=True)
'@ | & $py -B -S -
```

命令行副作用和输出复验

```powershell
@'
from subprocess import check_output
import json,sys
cmd = [sys.executable, "-B", "-S"]
base = check_output(["git","show","929759f:ml/phase6a_audit.py"])
old = check_output(cmd + ["-"], input=base)
run = cmd + ["-m","ml.phase6a_audit"]
first = check_output(run)
assert first == check_output(run) == old
guard = """
import sys,os,runpy
def audit(event, args):
    if event.startswith("socket.") or event in ("os.mkdir","os.remove","os.rename","os.system","subprocess.Popen"):
        raise RuntimeError(event)
    if event == "open" and args[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
        raise RuntimeError("file write")
sys.addaudithook(audit)
runpy.run_module("ml.phase6a_audit",run_name="__main__",alter_sys=True)
"""
assert check_output(cmd + ["-c", guard]) == first
print(json.loads(first)["summary"])
'@ | python -B -S -
```

# Phase 6A · 评论来源与作品匹配

**重放入口**　`python -B -S -m ml.phase6a_audit`。仅在仓库根运行内置 prism-6a-synth-v1，标准库输出无正文、无个人标识的 JSON。见[来源清单、案例和待批协议](phase6a-sources.md)、[实现](../../ml/phase6a_audit.py)及[回归](../../tests/ml/test_phase6a_audit.py)。

- 只读核对基线 main a4171cb、Claude 928ab74、推荐 3a54fac、Gemini 525a58a，推荐本地和远端相同。保留既有动漫、交接与本文件旧增量，只暂存本轮内容。未修改公开接口、解释、排序、权重、历史协议或验收线。
- 10 行合成投递去重后 9 条。身份匹配 4，歧义 2，冲突、商品排除、未匹配各 1。5 部虚构电影中身份覆盖 3/5，允许合成社区聚合 1/5。R9 限会话，R10 仅署名展示，均不进入社区。相同输入乱序和两种哈希种子输出一致，重复批次不增加有效计数，撤权重放清除对应用途。
- 只查官方说明与仓库材料，未取数、导入、训练真实模型、联网推理或连接数据库。真实匹配率、每片评论分布、剧透与噪声、语言分层、推荐收益均未测。Linux P95 ≤ 300 ms 仍待合格环境重测。建议先评审本人确认作品键的原创会话短评。待 Claude 复核来源、各用途和撤回，产品批准前无真实接入。无新增公共契约请求。
- 初版 9 项专项及工作区完整 280 项、1,708 个子测试通过。复核发现未授权输入仍会经过正文规范化，已先判断用途并增加隔离回归。最终 10 项专项通过。最终完整工作区 281 项和 1,708 个子测试通过，0 失败、0 跳过。独立暂存版顶层 208 项及 1,700 个子测试通过，重放与工作区逐字节一致。完整工作区含原有本地动漫测试，各组数字不相加。scope 与空白检查通过，Git 提示换行转换。

仓库根 PowerShell 命令如下。完整回归使用已有 ML 环境，只运行合成测试。首轮未限定线程，最终复验设置以下线程数。

```powershell
git status -sb
git branch --show-current
git log -1 --oneline
git diff --stat
git diff --cached --stat
git ls-remote --heads origin refs/heads/main refs/heads/feature/agent-backend refs/heads/feature/recommendation refs/heads/feature/frontend
git fetch origin --no-write-fetch-head --no-tags --refmap= refs/heads/feature/recommendation refs/heads/main
python -B -S -m unittest tests.ml.test_phase6a_audit -v
if ($LASTEXITCODE) {exit $LASTEXITCODE}
$env:PYTHONHASHSEED = '1'
$first = python -B -S -m ml.phase6a_audit
if ($LASTEXITCODE) {exit $LASTEXITCODE}
$env:PYTHONHASHSEED = '97'
$second = python -B -S -m ml.phase6a_audit
if ($LASTEXITCODE -or !$first -or ($first -join "`n") -cne ($second -join "`n")) {throw 'Replay mismatch'}
($first -join "`n" | ConvertFrom-Json).summary | ConvertTo-Json -Depth 4
$env:OMP_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:MLFLOW_DISABLE_TELEMETRY = 'true'
$py = '.\ml\raw\v23\Scripts\python.exe'
& $py -B -c "import sys, pytest; from pathlib import Path; sys.path.append(str(Path('ml/.venv/Lib/site-packages').resolve())); sys.exit(pytest.main(['-q','-p','no:cacheprovider','tests/ml','--tb=short','-rs']))"
python scripts/check_scope.py
git diff --check
git diff --cached --check
git diff --cached --name-only
```

独立暂存版复验

```powershell
$env:PYTHONIOENCODING = 'utf-8'
@'
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import check_output, run
import sys
paths = check_output(["git","ls-files","-z","--","backend/*.py","ml/*.py","ml/*.json","app/*.py",
                      "tests/ml/*.py","tests/ml/fixtures/cases.jsonl","contracts/flow.json",
                      "docs/agent/wikidata-adapter-handoff.md"])
with TemporaryDirectory(dir="ml", prefix="phase6a-check-") as folder:
    root = Path(folder).resolve()
    run(["git","checkout-index","--prefix=" + root.as_posix() + "/","-z","--stdin"],input=paths,check=True)
    assert not (root/"tests/ml/test_anime_snapshot.py").exists()
    cmd = [sys.executable,"-B","-S","-m","ml.phase6a_audit"]
    assert check_output(cmd,cwd=root) == check_output(cmd)
    suite = sorted(str(p) for p in (root/"tests/ml").glob("test_*.py"))
    run([sys.executable,"-B","-m","pytest","-q","-p","no:cacheprovider",*suite],cwd=root,check=True)
'@ | .\ml\.venv\Scripts\python.exe -B -
```

# Evidence V3 · Claude 合成验收

基于 feature/recommendation 的 3dcdfdb，fetch 后与远端差异 0 / 0。复用 [已有测试与辅助函数](../../tests/ml/test_phase5.py)，新增 [5 个命名样例、调用及预期边界](evidence_v3.md#claude-离线验收) 与两项回归。未改引擎、权重、structured-evidence-2 或公开接口。保留既有动漫、交接和进度增量。

- 基线专项 16 项通过，更新后 18 项通过。两次不同哈希种子的 JSON 相同，接口文档的新旧样例与预期一致。完整工作区 tests/ml 通过 271 项及 1,701 个子测试，无失败、无跳过，包含既有本地动漫测试。scope 和空白检查通过。Git 提示 LF 转 CRLF。
- 仅用合成输入，完整回归中的向量路径使用临时未训练测试模型，无真实权重或数据。无新增契约请求。待 Claude 独立验证会话归属、实时许可与活动喜欢、撤权后缓存失效、重排和文案引证。未验证服务集成或真实推荐收益。
- 以下为仓库根 PowerShell 复现命令。文档核对针对本次已审阅的两个合成代码块。

~~~~powershell
git status -sb
git branch --show-current
git diff --stat
git diff --cached --stat
git fetch origin
git rev-list --left-right --count HEAD...origin/feature/recommendation
python -B -S -m unittest tests.ml.test_phase5 -q
python -B -S -m unittest tests.ml.test_phase5 -v
$code = "import json; from tests.ml.test_phase5 import acceptance_cases; print(json.dumps(acceptance_cases(), sort_keys=True, allow_nan=False))"
$env:PYTHONHASHSEED = '1'
$first = python -B -S -c $code
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$env:PYTHONHASHSEED = '97'
$second = python -B -S -c $code
if ($LASTEXITCODE -or !$first -or $first -cne $second) { throw 'Replay mismatch' }
$cases = $first | ConvertFrom-Json
@'
from pathlib import Path
from subprocess import check_output
import sys, json
doc = Path("docs/ml/evidence_v3.md").read_text(encoding="utf-8")
def blocks(tag):
    return [s.split("```")[0].strip() for s in doc.split("```"+tag+"\n")[1:]]
original, demo = [check_output([sys.executable,"-B","-S","-c",s], text=True) for s in blocks("python")]
assert json.loads(original) == json.loads(blocks("json")[0])
assert demo.strip() == blocks("text")[0]
print(demo)
'@ | python -B -S -
$env:PYTHONIOENCODING = 'utf-8'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:MLFLOW_DISABLE_TELEMETRY = 'true'
$py = '.\ml\raw\v23\Scripts\python.exe'
& $py -B -c "import sys, pytest; from pathlib import Path; sys.path.append(str(Path('ml/.venv/Lib/site-packages').resolve())); sys.exit(pytest.main(['-q','-p','no:cacheprovider','tests/ml','--tb=short','-rs']))"
python scripts/check_scope.py
git diff --check
git diff --cached --check
~~~~

# Phase 5 · 电影语义召回与 Evidence V3

开始时 feature/recommendation 与远端均为 0cd6ebd，远端 main 为 a4171cb。merge-base 为 0cd6ebd，四个归属路径无差异。fetch 后分支左右差 0 / 0。保留已有动漫、交接与进度增量，当前只做本地提交。

- [审计、来源和实施顺序](phase5.md)先行。历史统计不能证明线上覆盖。只查许可页和既有汇总，未获取、处理或导入真实记录。无模型服务、数据库、契约、线上开关或原排序变更。
- [V3 后端提案与已运行样例](evidence_v3.md)和[分档对照](phase5_results.md)已交付。仅合成电影，词袋和物品协同为机制对照。相似度、事实、推断、排序贡献及展示对照分开。初版完整回归 268 项通过。复核后增加喜欢集合与展示权限独立校验、冻结筛选及撤销回归，全部 35 组和规模检查除计时外结果一致。5,000 个合成候选、10 次喜欢、混合加 MMR 的 40 次模块请求最终 P95 为 113.25 ms。端到端 P95 ≤ 300 ms、真实质量和证据准确性未验证。
- **待签核**。产品与数据负责人逐字段确认权利、修订、许可期限及撤回，再决定是否评测真实向量与权重。Claude 需保留 pgvector 逐参考键、版本和授权校验，区分 active_likes 与 allowed_keys，复核字段和模型用途，并验证逐句引证、回退、快照重放。前端展示归属与差异待契约评审。保持 V2。未发送外部消息。
- **验证与异常**。标准库专项 16 项通过。完整工作区 pytest 269 项及 1,697 个子测试通过，0 跳过，包含既有本地动漫测试。暂存版独立顶层 pytest 196 项及 1,689 个子测试通过，unittest 196 项通过，计数重叠。无测试失败。普通沙箱 status 对 pilot_quality 的 6 个文件误报删除，获准核对后无差异。Git 提示换行转换。范围与空白检查通过。离线完整回归使用已有研究虚拟环境及本工作区的 ML 依赖，仅合成测试，不读取研究语料。

复现命令如下。V3 示例按 [Evidence V3](evidence_v3.md) 的 Python 代码块原样通过 PowerShell 单引号 here-string 管道传给 python -B -S -。

```powershell
git status -sb
git branch --show-current
git diff --stat
git diff --cached --stat
git ls-remote --heads origin refs/heads/main refs/heads/feature/recommendation
git merge-base HEAD origin/main
git diff --name-status HEAD..origin/main -- backend ml docs/ml tests/ml
git fetch origin
git rev-list --left-right --count HEAD...origin/feature/recommendation
python -B -S -m unittest discover -s tests/ml -p 'test_phase5*.py'
python -B -S -m ml.phase5_eval
python -B -S -m ml.phase5_eval --scale
$env:PYTHONIOENCODING = 'utf-8'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:MLFLOW_DISABLE_TELEMETRY = 'true'
$py = '.\ml\raw\v23\Scripts\python.exe'
& $py -B -c "import sys, pytest; from pathlib import Path; sys.path.append(str(Path('ml/.venv/Lib/site-packages').resolve())); sys.exit(pytest.main(['-q','-p','no:cacheprovider','tests/ml','--tb=short','-rs']))"
python scripts/check_scope.py
git diff --check
git diff --cached --check
git diff --cached --stat
```

独立回归在仅暂存本轮代码后进行。

```powershell
$env:PYTHONIOENCODING = 'utf-8'
@'
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import check_output, run
import sys
paths = check_output(["git", "ls-files", "-z", "--", "backend/*.py", "ml/*.py", "ml/*.json",
                      "app/*.py", "tests/ml/*.py", "tests/ml/fixtures/cases.jsonl",
                      "contracts/flow.json", "docs/agent/wikidata-adapter-handoff.md"])
with TemporaryDirectory(dir="ml", prefix="phase5-check-") as folder:
    root = Path(folder).resolve()
    run(["git", "checkout-index", "--prefix=" + root.as_posix() + "/", "-z", "--stdin"], input=paths, check=True)
    suite = sorted(str(p) for p in (root/"tests/ml").glob("test_*.py"))
    assert not (root/"tests/ml/test_anime_snapshot.py").exists()
    for args in (["pytest", "-q", "-p", "no:cacheprovider", *suite], ["unittest", "discover", "-s", "tests/ml"]):
        run([sys.executable, "-B", "-m", *args], cwd=root, check=True)
'@ | .\ml\.venv\Scripts\python.exe -B -
```

# Phase 4 合并前评审修复 · 推荐模块

`feature/recommendation` 基线 9020b5f。只读对照本地 Git 对象 72299b4 的后端接口提案、记录解析、来源回归和 _closest。本次仅提交评审修复，前一轮动漫快照、测试、交接与进度增量留在本地。未改跨团队文件或契约。

推送前 `git fetch origin` 后，`git rev-list --left-right --count HEAD...origin/feature/recommendation` 为 0 / 0。按下方首轮 Phase 4 的独立验收命令复测暂存版，顶层 pytest 180 项及 1,679 个子测试通过，unittest 180 项通过。与开发工作区顶层计数相差上轮未提交的 8 项动漫测试。

- [后端接入说明](phase4.md)补充 `check_catalog_record(raw_record)`。在投影为 Media 之前校验原始记录，保留来源对象直接 url 和 license 的有限例外。分别验证 description、provenance.page、嵌套数组、主创附加字段、禁用来源和普通 JPG。合法出处与许可链接原样保留，校验不访问网络。双文件导出对异常来源无作品或展示行。
- 原始获胜键、分数、并列顺序、排序权重和版本保持不变。展示规则更新到 `structured-evidence-2`。只在类型、主创、制作方或同源系列有实质正贡献时，才分别附加不超过 3 年、10 分钟的差值。覆盖相同年份时长、临界值、硬主题、MMR、并列、参照失效以及撤销重建。失效的获胜键不能用同页其他喜欢替代。
- **待后端接入**。首次写入和旧记录上架前均需检查未裁剪内容，另行核实权限。用 `reference_key` 直接查当前有效喜欢，校验 `has_substantive_match`。批量接口可传 `allowed_reference_keys`，传空集合表示不展示偏好。若原始输入已不可用则停止旧页解释。实际数据库零写入、历史上架拦截、真实 HTTP、前端、性能和跨分支回归由各负责人复验。未读取真实数据，未调用外部模型，未操作数据库。
- **失败与修复**。先写回归，专项首次 pytest 报 33 个失败（含子测试），51 项和 49 个子测试通过。复现了年限与独立弱证据、原始入口缺失及链接例外过宽。首次修复后 56 项与 77 个子测试通过。追加参照键误传单字符串的用例后，1 项失败，55 项和 77 个子测试通过。拒绝字符串、按完整键集合检查后，专项全过。
- **完整结果**。v23 单环境 248 项通过、5 项因缺少后端解析和适配依赖跳过，1,687 个子测试通过。仅在单次进程末尾追加同工作区已有 ML 集成包目录，完整 tests/ml **253 项及 1,687 个子测试通过，0 跳过**。独立 ML 环境顶层 pytest 188 项及 1,679 个子测试通过，unittest 188 项通过。结果包含已有本地动漫测试，各套件重叠。范围及空白检查通过，Git 有 LF 转 CRLF 提示，无实际删除。

复现命令如下。专项在修复前后重复执行，完整回归包含自编数据及临时生成的未训练小模型，未安装新包。

```powershell
git status -sb
git branch --show-current
git diff --stat
git diff --cached --stat
git log -1 --oneline
git rev-parse HEAD origin/feature/recommendation origin/feature/agent-backend
git ls-files docs/ml/pilot_quality
Get-ChildItem -LiteralPath docs/ml/pilot_quality -File | Select-Object Name,Length
$env:PYTHONIOENCODING = 'utf-8'
$py = '.\ml\.venv\Scripts\python.exe'
& $py -B -m pytest -q -p no:cacheprovider tests/ml/test_media.py tests/ml/test_structured.py tests/ml/test_adapters.py tests/ml/test_wikidata.py --tb=short
$env:PYTHONIOENCODING = 'utf-8'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:MLFLOW_DISABLE_TELEMETRY = 'true'
$py = '.\ml\raw\v23\Scripts\python.exe'
& $py -B -m pytest -q -p no:cacheprovider tests/ml --tb=short -rs
$env:PYTHONIOENCODING = 'utf-8'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:MLFLOW_DISABLE_TELEMETRY = 'true'
$py = '.\ml\raw\v23\Scripts\python.exe'
& $py -B -c "import sys, pytest; from pathlib import Path; sys.path.append(str(Path('ml/.venv/Lib/site-packages').resolve())); sys.exit(pytest.main(['-q','-p','no:cacheprovider','tests/ml','--tb=short','-rs']))"
$env:PYTHONIOENCODING = 'utf-8'
$py = '.\ml\.venv\Scripts\python.exe'
$suite = Get-ChildItem tests/ml -File -Filter 'test_*.py'
& $py -B -m pytest -q -p no:cacheprovider @($suite.FullName)
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $py -B -m unittest discover -s tests/ml
python scripts/check_scope.py
if ($LASTEXITCODE) { exit $LASTEXITCODE }
git diff --check
if ($LASTEXITCODE) { exit $LASTEXITCODE }
git diff --cached --check
if ($LASTEXITCODE) { exit $LASTEXITCODE }
git diff --stat
git diff --cached --stat
git status -sb
git branch --show-current
git rev-parse HEAD
```

# Phase 4 · 电影证据、片名覆盖与来源隔离

推送前执行 `git fetch origin`，`git rev-list --left-right --count HEAD...origin/feature/recommendation` 为 0 / 0，双方均为 9bbdec6，main 为 738da65。本次只提交 Phase 4，先前的动漫快照、交接和进度增量留在本地。详见[交付和后端接入](phase4.md)与[来源台账](data_sources.md)。

**独立验收**。下方开发工作区的 181 项含上轮本地动漫回归 8 项。仅导出暂存版代码和测试依赖后，pytest 173 项及 1,631 个子测试通过，unittest 173 项通过，两套计数重叠。未重读真实数据。复现命令如下。

```powershell
$env:PYTHONIOENCODING = 'utf-8'
@'
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import check_output, run
import sys
paths = check_output(["git", "ls-files", "-z", "--", "backend/*.py", "ml/*.py", "ml/*.json",
                      "app/*.py", "tests/ml/*.py", "tests/ml/fixtures/cases.jsonl",
                      "contracts/flow.json", "docs/agent/wikidata-adapter-handoff.md"])
with TemporaryDirectory(dir="ml", prefix="phase4-check-") as folder:
    root = Path(folder).resolve()
    run(["git", "checkout-index", "--prefix=" + root.as_posix() + "/", "-z", "--stdin"], input=paths, check=True)
    suite = sorted(str(p) for p in (root/"tests/ml").glob("test_*.py"))
    assert not (root/"tests/ml/test_anime_snapshot.py").exists()
    for args in (["pytest", "-q", "-p", "no:cacheprovider", *suite], ["unittest", "discover", "-s", "tests/ml"]):
        run([sys.executable, "-B", "-m", *args], cwd=root, check=True)
'@ | .\ml\.venv\Scripts\python.exe -B -
```

- 冻结原始电影分数和两种排序顺序后，抽出共同的最佳兴趣计算。仅对展示项生成详细证据，保留真正参与排序的参照、正贡献和筛选来源。打分版本及权重不变。展示用年份和时长差上限暂定 5 年、10 分钟，待产品审阅。
- 本轮单次只读汇总获准。v4 和展示文件摘要、5,000 个唯一键均通过。双语 814、仅中文 186、仅英文 3,726、双缺 274、英文栏含汉字 0。缺英文 460，未授权写入或采集补全。无逐条输出。
- 移除 TMDB 适配器，限制通用导入源，检查嵌套元数据、关系和外部图片地址。旧 TMDB 成功路径测试改为拒绝测试，原 UTF-8、同 ID 跨域、坏行隔离、断点、零时长及数据库形状改用自编样例。MovieLens 只测封存适配器隔离，Bangumi 仅用于自编诊断。未获取任何真实素材或调用模型。
- Python 3.13.15。上一轮 171 项。中间回归 172 项通过。最终顶层 pytest 181 项及 1,631 个子测试通过，unittest 181 项通过。标准库专项结构化 16 项中 2 项依赖后端包跳过，其余通过，完整 ML 环境已覆盖两项。片名覆盖 3 项、适配器 9 项全部通过。范围和空白检查通过。无测试失败。
- 本机 5,000 部自编电影、5 条喜欢，1,000 次单线程重建偏好并解释。1 部 P50/P95 为 0.0122/0.0209 ms，10 部为 0.0696/0.1279 ms。仅计内存解释，不含排序、数据库、权限和网络。未验证线上延迟及质量。
- 环境异常与上一轮相同。受限 Git 将 pilot_quality 六项误报删除，获准只读复核后均在且无差异。Git 提示 LF 转 CRLF。下载目录未找到同批 Prism-Preview.html，未进行样稿交互或前端验收。
- **待评审接口**。后端按当前会话和快照核准成员、目录及反馈、语言和许可，批量提供展示作品、有效喜欢和实际模型后缀。建议独立记录 structured-evidence-1，按许可裁剪输出。语言过滤应先于截断和快照。请后端同步封锁独立导入、审批、旧缓存及展示查询中的禁用来源。HTTP 和持久化接口未变。未合并、部署或正式导入。

核对与测试命令如下。真实汇总仅凭本轮单次批准执行，再次运行前需确认授权仍有效。

```powershell
git status -sb
git branch --show-current
git diff --stat
git diff --cached --stat
git log -1 --oneline
git ls-files docs/ml/pilot_quality
Get-ChildItem -LiteralPath docs/ml/pilot_quality -File | Select-Object Name,Length
git rev-parse HEAD origin/main origin/feature/recommendation
git ls-remote --heads origin refs/heads/main refs/heads/feature/recommendation
$env:PYTHONIOENCODING = 'utf-8'
python -B -S -c "import sys; sys.path.insert(0,'tests/ml'); import test_structured as t; likes,pool=t.TasteTests.phase4_fixture(); taste=t.StructuredTaste(likes); print([taste.score(m).value for m in pool]); print([[r['item_key'] for r in t.recommend(pool,likes,diversify=d)] for d in (False, True)])"
python -B -S -m ml.title_coverage --approved-local
$env:PYTHONIOENCODING = 'utf-8'
python -B -S -m unittest discover -s tests/ml -p 'test_structured.py'
python -B -S -m unittest discover -s tests/ml -p 'test_title_coverage.py'
python -B -S -m unittest discover -s tests/ml -p 'test_adapters.py'
$env:PYTHONIOENCODING = 'utf-8'
$py = '.\ml\.venv\Scripts\python.exe'
$suite = Get-ChildItem tests/ml -File -Filter 'test_*.py'
& $py -B -m pytest -q -p no:cacheprovider @($suite.FullName)
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $py -B -m unittest discover -s tests/ml
if ($LASTEXITCODE) { exit $LASTEXITCODE }
python scripts/check_scope.py
git diff --check
git diff --cached --check
git status -sb
```

合成耗时与最后检查如下。

```powershell
$env:PYTHONIOENCODING = 'utf-8'
@'
from timeit import repeat
from backend.domains.media import Media, Provenance
from backend.domains.structured import StructuredTaste, recommend_movies
p = Provenance("synthetic")
pool = [Media(item_key=f"movie:test:{i}", title=str(i), genres=(str(i%13),),
              creators=(str(i%109),), minutes=80+i%45, release_year=1960+i%60,
              provenance=p) for i in range(5000)]
likes = pool[:5]
filters = dict(domain="movie", themes=[])
rows = recommend_movies(catalog=lambda: pool, filters=filters, limit=10, excluded=[], liked=likes)
by_key = {m.item_key:m for m in pool}
shown = [by_key[r["item_key"]] for r in rows]
assert len(shown) == 10
for n in (1, 10):
    def explain():
        return StructuredTaste(likes).explain_shown(shown[:n], filters=filters, version="structured-movie-2")
    times = sorted(repeat(explain, repeat=1000, number=1))
    print(n, "P50/P95 ms", round(times[499]*1000, 4), round(times[949]*1000, 4))
'@ | python -B -S -
python scripts/check_scope.py
if ($LASTEXITCODE) { exit $LASTEXITCODE }
git diff --check
if ($LASTEXITCODE) { exit $LASTEXITCODE }
git diff --cached --check
git diff --stat
git diff --cached --stat
git status -sb
git branch --show-current
```

# Phase 3B · Anime V1 首轮离线验证

在 feature/recommendation 从干净工作区快进到共同基线 738da657a932da2b952c1b7aa28caf124d1f25c6。只用自编数据。保留公开推荐、Movie Structured V2、默认目录及 Phase 3A 冻结资产。无依赖或 Python 兼容要求变更。

- 新增 `backend/domains/anime.py`，复用已有硬过滤、标签 Jaccard、系列去重和冷启动散列。唯一挑战方案 anime-idf-1 基于全目录文档频率，当前有效喜欢按键去重，缺乏可区分证据时稳定探索。
- 新增 `ml/anime_pilot.py` 和 `tests/ml/test_anime_pilot.py`，支持自编目录及 Bangumi 格式的只读诊断、证据追溯与两策略对照。新增 [接入与前五结果](phase3b_anime.md)、[真实来源准备](anime_sources.md)，更新本文件。
- 11 个场景中每种策略共输出 48 项，四类违规均为零。交换池外奇幻和日常喜欢，榜首 a1 与 b1 随之切换。只有泛标签重合时，IDF 与空偏好逐项相同。归档适配样例 3 条，最多 12 集时 3 条未知，0 条超限，0 条可选。未放宽条件。
- Python 3.13.15，旧基线通过，标准库新增 14 项通过。ML 顶层 pytest 163 项及 1,619 个子测试通过，unittest 发现 163 项通过。文档示例在临时目录验证通过，PYTHONHASHSEED 取 1 和 97 的 demo 输出逐字节相同。范围和空白检查通过。无测试失败。
- 90% 泛标签阈值未经真实用户验证，小目录和稀有噪声有风险。未运行封存研究实验，未接入服务、采集真实目录、调用模型或验证真实偏好效果。无公共契约变更请求。下轮由 Claude 决定如何向策略提供完整批准快照，由产品方决定最小字段授权审查和可靠集数来源。

```powershell
git status -sb
git branch --show-current
git fetch origin
git rev-parse origin/main
git merge --ff-only --quiet origin/main
$env:PYTHONIOENCODING = 'utf-8'
python -B -S '../Prism-3B/Prism-3B/check_taste.py'
python -B -S -m ml.anime_pilot demo
python -B -S -m unittest discover -s tests/ml -p 'test_anime*.py'
$py = '.\ml\.venv\Scripts\python.exe'
$suite = Get-ChildItem tests/ml -File -Filter 'test_*.py'
& $py -B -m pytest -q -p no:cacheprovider @($suite.FullName)
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $py -B -m unittest discover -s tests/ml
python scripts/check_scope.py
git diff --check
git status --short
git diff --cached --stat
git diff --cached --check
```

# Phase 3A · 兼容 Claude 的 Hybrid 诊断字段

在 feature/recommendation 的 cef6444 复现了集成问题。给合成满分预测的每行增加 reason 后，100 条全部被判 extra_record_fields。修复后同一批正确意图随五种路由和原因码输入，100 条均判对。此项仅验证格式兼容。

- `tests/ml/dialog_eval.py` 接受可选顶层 reason，按后端机器码格式校验并汇总，保留原有意图打分、未知字段判错与故障分母。按全部 ID 分别报告 rules、guard、model、rejected、fallback。fallback 不推断调用状态，禁止用路由参数将其整体计作实际推理。已取得提议的分母单列为 model + rejected。
- `tests/ml/test_dialog_eval.py` 增加导出格式、异常诊断码、额外动作、故障行、路由比例和回退保护回归。[交接文档](phase3a_dialog_eval.md)更新输入示例与分母。题库 SHA-256 与冻结值一致，参考答案和评价门槛未改。
- Claude 545bd0d 的实际导出器在合成题上得到 rules 60/100、hybrid --without-model 64/100。后者的 28 条 fallback/off 未计作推理，未出现 extra_record_fields。两份导出加四份人工演练，与外部参考评分逐题比对 600/600 一致。unittest 及发现各 15 项通过，pytest 15 项、40 个子测试通过。范围检查通过。无测试失败。导出文件留在本机忽略目录。
- 未调用真实模型，未测启用模型后的 Hybrid 分数及数据库误写。集成方可用修复后的 CLI 直接重新评分原始两份预测，无须重新推理。无新增契约请求。

```powershell
git status -sb
git branch --show-current
git fetch origin
$env:PYTHONIOENCODING = 'utf-8'
python -B -S -m unittest -v tests.ml.test_dialog_eval
python -B -S -m unittest discover -s tests/ml -p 'test_dialog*.py'
& .\ml\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/ml/test_dialog_eval.py
$py=(Resolve-Path '.\ml\.venv\Scripts\python.exe').Path
$cases=(Resolve-Path 'tests/ml/fixtures/cases.jsonl').Path
$out=Join-Path $PWD 'tests/ml/.cache/phase3a-routes'
[void][IO.Directory]::CreateDirectory($out)
if((Test-Path "$out/rules.jsonl") -or (Test-Path "$out/no-model.jsonl")){throw 'Use a new output directory'}
Push-Location -LiteralPath ../prism-claude
try {
    & $py -B -E -s -X utf8 -m tests.agent.evaluate_intents --cases $cases --out "$out/rules.jsonl" --mode rules
    if($LASTEXITCODE){exit 1}
    & $py -B -E -s -X utf8 -m tests.agent.evaluate_intents --cases $cases --out "$out/no-model.jsonl" --mode hybrid --without-model
    if($LASTEXITCODE){exit 1}
} finally {Pop-Location}
python -B -S -m tests.ml.dialog_eval --cases $cases --left "$out/rules.jsonl" --right "$out/no-model.jsonl" --output "$out/report.json"
if($LASTEXITCODE){exit 1}
# 另四份人工预测沿用下节生成命令。使用参考脚本 --detail 按 ID 比对失败集合。
$kit = '../Prism-3A/Prism-3A'
foreach ($name in 'rules','no-model') {
    & $py -B "$kit/evaluate.py" --detail --predictions "$out/$name.jsonl"
}
Get-FileHash tests/ml/fixtures/cases.jsonl
python -B scripts/check_scope.py
git diff --cached --check
```

# Phase 3A · 独立对话意图配对评测

从干净的 feature/recommendation 执行 git fetch origin 和 git merge --ff-only origin/main，基线 44752c5 已是最新 main。仅修改 tests/ml 与 docs/ml。没有应用、共享契约、推荐逻辑或依赖变更。未访问真实目录和译名试验数据，无外部模型调用。

- 新增 `tests/ml/dialog_eval.py`，使用标准库校验冻结题库和两份预测，按 ID 配对，按最终筛选、反馈动作及目标、澄清计分。报告包含分类、搜索语言、20 个子组、失败原因、风险 ID、调用比例与延迟分母。显式故障保留在分母，错误写入提议单独报告，实际数据库误写保持未测。
- `tests/ml/fixtures/cases.jsonl` 为原始 100 题，`tests/ml/.gitattributes` 仅对该文件禁用换行转换。新增 `tests/ml/dialog_drill.py` 和 `tests/ml/test_dialog_eval.py`。演练文件仅在本机受忽略目录。新增[交接手册与演练表](phase3a_dialog_eval.md)，更新本进度。
- 专项 unittest 和发现各 12 项通过，pytest 12 项与 30 个子测试通过，测试重叠。四份人工输出共 400 个逐题结论与外部参考程序完全一致。满分 100/100，全澄清 20/100。另一对人工演练双方都对 92、改善 4、回退 3、双方都错 1。无测试失败。范围检查通过。
- 未运行真实规则或混合解析器，未验证模型故障回退、实际工具写入、撤销事务、端到端延迟或推荐效果。人工演练不代表模型表现。集成时需提供两份同题预测，记录真实请求顺序和路由语义，用独立集成测试确认反馈误写为零。无新增契约请求。

```powershell
git status -sb
git branch --show-current
git fetch origin
git merge --ff-only origin/main
$env:PYTHONIOENCODING = 'utf-8'
$kit = '../Prism-3A/Prism-3A'
$dir = 'tests/ml/.cache/phase3a'
Get-FileHash -LiteralPath tests/ml/fixtures/cases.jsonl -Algorithm SHA256
python -B -S -m tests.ml.dialog_drill $dir
python -B -S -m tests.ml.dialog_eval --cases tests/ml/fixtures/cases.jsonl --left "$dir/left.jsonl" --right "$dir/right.jsonl" --output "$dir/paired.json"
python -B -S -m tests.ml.dialog_eval --left "$dir/perfect.jsonl" --right "$dir/clarify.jsonl" --output "$dir/controls.json"
python -B -S -m unittest -v tests.ml.test_dialog_eval
python -B -S -m unittest discover -s tests/ml -p 'test_dialog*.py'
$py = '.\ml\.venv\Scripts\python.exe'
& $py -B -m pytest -q -p no:cacheprovider tests/ml/test_dialog_eval.py
# 仅交叉核对使用外部参考程序和已有后端兼容环境。复跑演练请换新目录。
foreach ($label in 'perfect','clarify','left','right') {
    & $py -B "$kit/evaluate.py" --detail --predictions "$dir/$label.jsonl"
}
git fetch origin
python -B scripts/check_scope.py
git diff --cached --check
```

# Phase 2.7A 收尾与 2.7B · 本机试跑入口

从干净的 feature/recommendation（cb88770）开发。只读对照 prism-claude 578b518 的模型许可、候选审核与文档。详见[本机运行、人工检查与续跑手册](phase27b_titles.md)。

- 修改 `ml/title_pilot/{models,pipeline,cases,__main__}.py`，严格执行 Plain 校验。单条异常与历史缓存中的不合格输出隔离，正常拒答保留，合成入口不导出空文件。盲测加强对隐藏字符、标点、年份和导演名的遮挡。
- 新增 `ml/title_pilot/{local,telemetry}.py`。真实入口只允许本机 qwen3.5:9b。调用 Claude 原版 check-model，核验固定来源、快照、主文件、清单、v4、已有修正及双语表，锁定样本与模型摘要。强制首批 20 条暂停，需检查后提交首批文件摘要方可继续。记录结构化成功率、拒答率、错误、耗时、整卡采样显存。运行期间用 list-titles 验收候选文件。没有公共契约变更请求。
- 新增 `tests/ml/test_title_local.py`、`tests/ml/check_title_review.py` 和 `docs/ml/phase27b_titles.md`，更新此进度。Claude 的真实 check-model 返回 allowed=true、local_inference。只读 check 两次得到同一 SHA-256，100 / 50 / 50 共 200 条。未读 141 条待审作品，已有人工修正键不入样本，未写入任何真实候选文件。独立验证了显存读取。
- 26 项专项通过，原版 Plain 和 TitleReview 在临时合成数据中校验通过。U+200B 出现在第 4 条时，首批 19 条可审，最终 199 条可审。完整 ML pytest 194 通过、1,587 个子测试通过，缺少后端可选依赖导致 5 项跳过，unittest 134 项中同样跳过 5 项。ml/.venv 中顶层 pytest 134 项及 1,579 个子测试全部通过，unittest 134 项通过，覆盖上述 5 项。套件有重叠。范围检查通过。
- 默认本机模型清单未见指定 9B。本轮未下载模型、未启动推理、未调用外部服务，未写入正式数据库或更改审核程序与登记。下一步由操作人手动安装并检查前 20 条，真实模型性能和译名质量待测。

```powershell
git status -sb
git branch --show-current
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:HF_HOME = "$PWD\ml\raw\hf"
$env:OMP_NUM_THREADS = '1'
$py = '.\ml\raw\v23\Scripts\python.exe'
& $py -B -S -m unittest tests.ml.test_title_local tests.ml.test_title_pilot
& $py -B -S -m ml.title_pilot.local --help
& $py -B -S -c "from ml.title_pilot.telemetry import used_mib; print('GPU 0, current device memory used (MiB)', used_mib())"
& $py -B -m pytest -q -rs -p no:cacheprovider tests/ml
& $py -B -m unittest discover -s tests/ml
$py = '.\ml\.venv\Scripts\python.exe'
& $py -B -m ml.title_pilot.local check
& $py -B -m tests.ml.check_title_review
$suite = Get-ChildItem tests/ml -Filter 'test_*.py' -File
& $py -m pytest -q -p no:cacheprovider @($suite.FullName)
& $py -m unittest discover -s tests/ml
& $py scripts/check_scope.py
git diff --cached --check
```

# Phase 2.7A · 片名候选离线验证

在干净的 feature/recommendation 从 8f8ed6b 快进至 5c9a279。按双层解压目录 `../Prism-27A/Prism-27A/` 中的 START.md、CODEX.md 和合成参考样例执行。[审计结果与复现命令](phase27a_titles.md)含两张覆盖表、模型状态、授权前提、冻结样本摘要、待审导出验证和下一步。

- 新增 `ml/title_pilot/` 的 __init__.py、__main__.py、audit.py、cases.py、models.py、pipeline.py。复用 2.6B 标题校验与独占输出，分开真实聚合审计、合成试跑和人工审核。SQLite 只保存单进程实验进度、增量缓存及额度。无应用、数据库服务、排序或契约改动。新测试在 `tests/ml/test_title_pilot.py`，文档在 `docs/ml/phase27a_titles.md` 和本文件。
- 5,000 个 v4 键与双语快照摘要一致。修正后大陆片名 1,000 部，余下 4,000 部中有五类中文线索之一的共 3,194 部。海报 149 部、普通图片 893 部、合计去重 925 部。图片可用性及版权待审。合成 200 条固定抽样及两条待审样例仅存本地，导出与 review-sample.json 逐项一致。
- 初次检查 Ollama 未运行，list 自动启动服务。两个指定 Qwen 均 not_installed。两款 Gemini 均 cloud_disabled。未下载模型、读取密钥、调用模型或产生付费。store/display 以外的真实本地推理和外发需分别授权。无真实质量或耗时测量。后续先用已安装的指定 9B 做合成烟测，再检查前 20 条。无公共契约变更请求。
- 任务包 8 项与新增标准库 17 项通过。研究环境最终 pytest 185 项通过、1,572 个子测试通过、5 项跳过，unittest 125 项中同样跳过 5 项。此环境缺少后端解析与应用适配依赖。改用项目现有 ml/.venv 运行顶层 pytest 125 项及 1,564 个子测试全部通过，unittest 125 项全部通过，补齐上述 5 项。两套结果重叠，不相加。范围检查通过。

```powershell
git status -sb
git branch --show-current
git fetch origin
git merge --ff-only --quiet origin/main
nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:NO_PROXY = '127.0.0.1'
ollama --version
ollama list
$ref = '../Prism-27A/Prism-27A'
$py = '.\ml\raw\v23\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:HF_HOME = "$PWD\ml\raw\hf"
$env:OMP_NUM_THREADS = '1'
& $py -B -S "$ref/pilot.py" check
& $py -B -S "$ref/test_pilot.py"
& $py -B -S "$ref/pilot.py" audit ..\prism-claude\data\catalog-5000.jsonl
# 本轮 CLI 审计、冻结、四模型预检和内存替身比对命令见 phase27a_titles.md
& $py -B -S -m unittest tests.ml.test_title_pilot
& $py -B -m pytest -q -rs -p no:cacheprovider tests/ml
& $py -B -m unittest discover -s tests/ml
$py = '.\ml\.venv\Scripts\python.exe'
$suite = Get-ChildItem tests/ml -Filter 'test_*.py' -File
& $py -m pytest -q -p no:cacheprovider @($suite.FullName)
& $py -m unittest discover -s tests/ml
git fetch origin
& $py scripts/check_scope.py
git diff --cached --check
```

# Phase 2.6B · 电影双语展示

从干净的 `feature/recommendation`、`22db88e` 执行 `git status -sb`、`git branch --show-current`、`git fetch origin`、`git merge --ff-only origin/main`，快进到 `555efb8`。任务包最初不在指定的单层路径，最终从 `../Prism-26B/Prism-26B/` 只读核对 START.md、codex_titles.py、sample.json 和相关样例校验规则。

- `ml/bilingual_titles.py` 复用主目录和清单摘要校验，独立选取大陆中文与英美地区英文标签。保留申请键、空值和快照，支持带依据的本地单片修正。按键与 v4 全量核对，先检查 Git 忽略状态才写新文件。未改推荐输入、排序、应用或公共契约。
- [双语交接](phase26b_titles.md)记录汇总、绝对路径、SHA-256、命令和修正格式。5,000 个键一致。修正后双语 814、仅大陆 186、仅英文 3,726、双缺失 274。中文模式回退英文 74.52%。本地单片修正已核对，其他字段与 v4 双文件未变。真实文件、修正表、单片信息均未提交。
- `tests/ml/test_bilingual_titles.py` 自编样例覆盖选名、异常键、地区、修正、完整性、范围及独占发布。七项单测通过。样例输出与任务包 sample.json 结构和值逐项一致。另行只读复算真实主文件全部标签、唯一键和输出摘要，只有指定的一处大陆字段变动。ML 顶层 pytest 108 项、1,564 个子测试通过，unittest 108 项通过，测试有重叠。范围检查通过。
- 本机项目和常用模型缓存未发现可用的 E5 权重，未下载、未做预训练推理，未生成真实向量。无新模型实验。后端查询、授权导入、数据库和前端切换由相应负责人在隔离环境验证。无其他契约变更请求。

```powershell
$py = '.\ml\raw\v23\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $py -S -m ml.bilingual_titles ..\prism-claude\data\catalog-5000.jsonl
& $py -S -m ml.bilingual_titles ..\prism-claude\data\catalog-5000.jsonl --overrides ml\raw\phase26b\corrections.json --output ml\raw\phase26b\titles-v1.json
& $py -S -m unittest tests.ml.test_bilingual_titles
$py = '.\ml\.venv\Scripts\python.exe'
$suite = Get-ChildItem tests/ml -Filter 'test_*.py' -File
& $py -m pytest -q -p no:cacheprovider @($suite.FullName)
& $py -m unittest discover -s tests/ml
& $py scripts/check_scope.py
git diff --cached --check
```

# Phase 2.6A · 多领域语义检索准备

从干净的 `feature/recommendation`、`7ca4b59` 执行 `git status -sb`、`git branch --show-current`、`git fetch origin`、`git merge --ff-only origin/main`，同步至 `28e05a8`。与 2.5A 对照，结构化策略、排序、冷启动文件完全不变。

- [评估及选型](phase26a_semantic.md)覆盖三种预训练模型、三语证据、内存成本、已有 pgvector 和权限流程。首选 E5-small 的 384 维对称编码，保留 BGE-M3 作为后续质量对照。线上无需新增模型依赖。只查阅公开模型说明和论文，未下载模型或外部数据集。
- [交接文档](embedding_handoff.md)包含实测命令。新增 `ml/semantic_pipeline.py`、`ml/local_e5.py`、`ml/requirements-semantic.txt`。直接读取后端导出，预检全批、去重和增量复用，发布完整 JSONL 1.0。复用既有编码协议和缓存逻辑，独立缓存文件及版本空间。仅限 synthetic。真实 Wikidata 仅批准 store 和 display，本轮依据既有汇总分析，无真实逐片内容读取、文本外发、编码、训练、数据库写入或应用接入。
- 新增 `tests/ml/semantic/test_semantic_pipeline.py`、`tests/ml/semantic/test_local_e5.py` 和 `tests/ml/check_semantic_pipeline.py`。后端导出序列化与导入解析的四领域离线联调通过，首次计算 4 条，重跑 0 条，输出逐字节一致。其余改动为本页和上述两份文档。
- 下列检查通过。向量与编码测试 12 项，推荐模块顶层与应用交接回归 234 项、1,564 个子测试，unittest 101 项（有重叠）。范围检查通过，无测试失败。未执行 MovieLens 实验或数据库套件。实际 CPU 和 CUDA 路径只跑临时微型模型，没有验证预训练权重吞吐或语义表现。

```powershell
$py = '.\ml\raw\v23\Scripts\python.exe'
$appPy = '.\ml\.venv\Scripts\python.exe'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:HF_HOME = "$PWD\ml\raw\hf"
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:OMP_NUM_THREADS = '1'
& $appPy -m tests.ml.check_semantic_pipeline --encoder-python $py
& $py -m pytest -q -p no:cacheprovider tests/ml/semantic tests/ml/research/test_embedding.py
$suite = Get-ChildItem tests/ml -Filter 'test_*.py' -File
& $appPy -m pytest -q -p no:cacheprovider @($suite.FullName) tests/integration/test_embedding_records.py tests/integration/test_semantic_texts.py tests/agent/test_strategies.py
& $appPy -m unittest discover -s tests/ml
& $appPy scripts/check_scope.py
git diff --exit-code 7ca4b59 -- backend/domains/structured.py backend/domains/ranking.py backend/domains/cold_start.py
git diff --cached --check
```

**后续**　先做原创三语匹配与负例评测。真实目录需要逐项补齐 embed、redistribute、字段和批次导出许可，再单独审核入口。当前真实电影缺少剧情简介，不能将类型复述当成新增语义。尚无共享契约请求。TV、Game 的来源、产品筛选和应用端检索需后续协同。

# Phase 2.5A · 电影结构化个性化排序 V2

从干净的 `feature/recommendation`、`10490bb` 开始，执行 `git status -sb`、`git branch --show-current`、`git fetch origin`、`git merge-base --is-ancestor 9139ec5 origin/main`、`git merge --ff-only origin/main`。快进到 `9139ec5`。只读应用和已正式转换目录，先核对摘要及六字段覆盖，再固定[离线协议](phase25a_protocol.md)。

- [模块与接口](structured_ranking.md)对应 `backend/domains/structured.py`。单一结构化候选按各个喜欢的最佳匹配打分，保留贡献和缺失收缩。可选精确 MMR 在硬筛选后选片。复用 ColdStart 做无偏好探索。版本与原始分单独说明，未启用服务。
- [结果](phase25a_results.md)对应 `ml/structured_benchmark.py`。有反馈 420 个请求/方法。A 到 B，组内 Top10 平均重合率 54.05% 降至 5.28%，覆盖 383 增至 1,229 部，但目标类型命中 99.00% 降至 93.50%，P95 34.96 增至 55.51 ms。建议先评审 B。MMR 增加双兴趣覆盖，同时进一步降低目标类型命中。20 个冷启动种子共覆盖 188 部，可复现。100 个约束用例无违规。仅为人工画像上的行为验证。
- `tests/ml/test_structured.py` 覆盖重复喜欢、多兴趣、缺失、贡献、系列和排除、实际适配器、指标及 100 组完整贪心差分。其余文件为本页和上面三份说明。未提交实际电影记录、个人反馈、用户级输出或其他生成文件。
- 以下命令在推荐根目录执行。pytest 163 项、1,564 个子测试通过，应用测试依赖报告一次 Starlette TestClient 的 httpx 弃用警告。unittest 顶层 101 项通过，纯标准库 9 项通过，测试集有重叠。Claude 调用示例经合成目录与实际适配器验证。无测试失败。范围检查通过。研究、训练、向量和数据库套件不在本次验证内。

```powershell
$py = '.\ml\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
& $py -m ml.structured_benchmark
$suite = Get-ChildItem tests/ml -Filter 'test_*.py' -File
& $py -m pytest -q -p no:cacheprovider @($suite.FullName) tests/agent/test_engine.py tests/agent/test_personalization.py
& $py -m unittest discover -s tests/ml
& $py -S -m unittest tests.ml.test_structured.TasteTests tests.ml.test_structured.SlateTests
& $py scripts/check_scope.py
git diff --cached --check
```

**待协调**　当前应用要求无喜欢时按默认先验，采用 D 前需确认产品行为和快照配置。需单独评估长历史延迟、无类型曝光和真实相关性。保持现有 API，未提出共享契约变更。无部署、生产接入或真实反馈采集。

# Phase 2.4D Finalization · v4 获批和正式本地转换

从干净的 `feature/recommendation`、`d597eb1` 开始，已执行 `git status -sb` 和 `git branch --show-current`。使用 `git ls-remote --heads origin refs/heads/feature/recommendation refs/heads/main` 只读核对远端基线。

- [签核记录](genre_signoff.md)按本轮产品负责人决定批准全部 13 项 P136 映射。[v4 词表](../../ml/catalog_5000_approved_v4.json)保留原有 QID、词和固定修订链接，审核角色为 Prism 产品负责人。v3 草案保持原样。P921 继续暂缓，未改动适配器、排序和运行时。
- [Claude 交接表](phase24d_results.md)含正式文件绝对路径、字节数、SHA-256、版本和复现命令。校验两份输入摘要后已生成本地双文件，仅位于 Git 忽略目录。未打开隔离批次，未联网采集、训练、生成向量、导入数据库或部署。
- 5,000 对完整记录，零拒绝，零孤立。4,458 部有类型，542 部无类型。复核工具重放 v3 预览，分别校验两个版本的来源标识，按正式格式比较 10,000 行，其余字段及顺序完全一致。全部预览汇总项与上轮一致。
- 改动为 `ml/catalog_5000_approved_v4.json`、`tests/ml/check_catalog_5000.py`、`tests/ml/test_catalog_5000.py` 及本目录 `genre_signoff.md`、`phase24d_results.md`、`schema.md`、`progress.md`。测试覆盖产品签核范围、复合类型、恐怖与惊悚共存及独立匹配。
- 以下命令通过。pytest 122 项及 1,564 个子测试，unittest 90 项，两套测试有重叠。合成双文件交接、实际目录逐条复核、范围检查通过，无失败。未运行研究或训练套件。

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
$py = '.\ml\.venv\Scripts\python.exe'
$inputFile = '..\prism-claude\data\catalog-5000.jsonl'
$signed = '.\ml\catalog_5000_approved_v4.json'
$out = '.\ml\raw\catalog-5000-v4'
& $py -m ml.catalog_5000 convert $inputFile --signed $signed --output-dir $out
if ($LASTEXITCODE -ne 0) { throw 'Conversion failed' }
Get-FileHash -Algorithm SHA256 -LiteralPath "$out\catalog.jsonl", "$out\presentations.jsonl" | Format-List Path,Hash
& $py -m tests.ml.check_catalog_5000
$suite = Get-ChildItem tests/ml -Filter 'test_*.py' -File
& $py -m pytest -q @($suite.FullName) tests/integration/test_wikidata_handoff.py
& $py -m unittest discover -s tests/ml
& $py -m tests.ml.check_wikidata_import
& $py scripts/check_scope.py
git diff --cached --check
```

**集成限制**　Claude 可按交接表核对现有双文件，旧版 v2 转换命令已不适用。只有恐怖子类型、缺少 Q200092 的作品可能绕过「恐怖」排除条件。本轮不扩词，建议后续另审子类型及排除规则。无共享契约变更请求。

# Phase 2.4D · 首批生产电影目录准备

从干净的 `feature/recommendation`、`98e9bc2` 开始。执行 `git status -sb`、`git branch --show-current`，阅读既有类型与题材提案及 `git show feature/agent-backend:docs/agent/catalog-5000-plan.md`。后端基线为 `a5bb261`。

- 完成 [13 项签核表](genre_signoff.md)与[目录分析及操作步骤](phase24d_results.md)。只读查阅这 13 个类型条目并记录固定修订。全部待人工签核，P921 暂缓。未补采电影、未打开 141 部隔离批次，未训练、生成向量、改变排序、接入评分或写数据库。
- 预览结果为 5,000 对有效记录，类型覆盖 4,458 部，中文片名 4,202 部，Tier 1/2/3 分别 4,433、567、0 部。类型与主题不混用。默认映射未改变。预览只返回汇总，真实逐条数据未持久化。正式转换需新版本审核记录，通过双文件解析检查才发布。
- 改动包括 `ml/catalog_5000.py`、`ml/catalog_5000_vocabulary.json`、`ml/wikidata.py`、`ml/wikidata_audit.py`、`tests/ml/test_catalog_5000.py` 和本目录的 `genre_signoff.md`、`phase24d_results.md`、`schema.md`、`progress.md`。独立扩展待审词集以支持惊悚，保留合成编号。分层只读取原有九项结构特征。
- 首次预览严格比较两端来源对象时失败。确认推荐侧多三个规范字段后改为单独验证三项并比较其余字段。两次成功预览的共同统计项一致，后一版补充普通与优先声明差异和零计数。自动审批因跟踪引用限制拒绝 `git fetch origin`，改用下列只读检查确认三个远端分支均与本地引用相符。
- 以下在工作区根目录执行。pytest 覆盖 ML 顶层所有测试及后端交接，121 项与 1,559 个子测试通过。unittest 89 项通过，两项测试集重叠。合成双文件校验通过，范围检查通过。本轮不执行研究实验和模型训练套件。

```powershell
git ls-remote --heads origin refs/heads/feature/recommendation refs/heads/feature/agent-backend refs/heads/main
$py = '.\ml\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
$file = '..\prism-claude\data\catalog-5000.jsonl'
Get-FileHash -Algorithm SHA256 -LiteralPath $file, "$file.manifest.json"
& $py -m ml.catalog_5000 preview $file
$suite = Get-ChildItem tests/ml -Filter 'test_*.py' -File
& $py -m pytest -q @($suite.FullName) tests/integration/test_wikidata_handoff.py
& $py -m unittest discover -s tests/ml
& $py -m tests.ml.check_wikidata_import
& $py scripts/check_scope.py
git diff --cached --check
```

**后续交接**　先由实际审核人逐行签核，再使用独立获批版本转换。后端需更新原计划中的 v2 路径，并确认来源许可和无类型、恐怖子类的排除边界。建议下一轮核对两个浪漫喜剧编号及喜剧剧情的定义，暂不拆分。无共享契约变更请求。

# Phase 2.4C 后续 · 生产词表审核提案

从干净的 `feature/recommendation`、`ef05128` 开始，执行 `git status -sb`、`git branch --show-current`。只使用既有文档、属性汇总及授权的本地只读试点文件。未联网补采，未调用外部评分，未运行排序或模型实验。

- [类型审核表](genre_review.md)按已验收报告顺序列出前 20 个 P136。建议批准 12 项，修订 5 项，暂缓 3 项。首批如获批，两组分别可覆盖 168/250、175/250。扩词优先处理惊悚，单独新增可再覆盖 1、5 部。歌舞与音乐分开，剧情喜剧不拆分。
- [题材审核表](topic_review.md)仅使用 P921。列出 89 个已观察编号和 3 个未出现的旧候选。12 个具体题材若独立扩词获批，分别可覆盖 6/250、17/250。其余暂缓。两组分别去重，类型与题材不交叉推导。
- `tests/ml/check_vocabulary_review.py` 校对前 20 顺序、标签、分组计数和条件覆盖。运行时受控词表、适配器、排序、契约均无改动。标签不能替代原始定义和修订证据。没有新增 verified 或审核人。下一步在正式审批前逐项取得定义和反例，新增词另行协调助手和前端。当前没有共享契约请求。

验证沿用本页 v23 离线环境。无失败项。

- `python -S -m tests.ml.check_vocabulary_review ..\prism-claude\data` 通过，先核对四个文件 SHA-256，再按属性和作品键复核覆盖。
- `python -S -m unittest tests.ml.test_wikidata tests.ml.test_wikidata_diagnostics tests.ml.test_wikidata_cohorts tests.ml.test_wikidata_audit.AuditTests.test_local_review_queue_and_conflicting_labels tests.ml.test_wikidata_audit.AuditTests.test_verified_only_with_version_review_and_property_scope` 通过 27 项。本轮仅做词表与元数据相关测试。
- `python scripts/check_scope.py`、`git diff --cached --check`、`git diff --cached --stat`、文件清单和凭据模式检查通过。仅两份审核表、一个只读检查脚本及本页，无影片记录或采集文件。

# Phase 2.4C · 真实电影元数据质量和生产词表准备

起点 `d2cf097`，执行 `git status -sb`、`git branch --show-current`、`git show ecae080:docs/agent/catalog-5000-plan.md`。在 feature/recommendation 使用用户指定的两份只读文件和各自清单。分析前按计划对四个文件逐一执行 `Get-FileHash -Algorithm SHA256 -LiteralPath $file`，四项匹配，完整摘要见[分析报告](phase24c_results.md)。没有其他取数、修改 Claude 工作区、运行 MovieLens 实验、写库、改变线上行为、合并或部署。

## 完成与建议

- `ml/pilot_quality.py` 在读入前校验四项摘要，独立分析年代组与页面数组。按原始字段、归一化字段和已核验词表复算，另在内存中预览待审提案。两组各 250 部，正式映射均为零。A、B 的原始 T1 为 141、169，核验后 T1 为 0、0，T2 为 219、223，T3 为 31、27，无无效记录。
- 3–9 页组建议保留有上映日期、有类型或主题编号且九项中至少五项的作品。A 保留 76/84，B 保留 38/50。注意 B 组早期电影留存偏低。高页面数组不建议新设同一门槛。演员只需编号。待复核作品另计。冷启动覆盖较多年代，草案预览下两组全部推荐位集中于有映射的作品。无相关性证据。
- `ml/wikidata_vocabulary.json` v2 共 15 个类型和 9 个主题候选，均待审核。197 个属性与编号组合的引用标签及分组频次见 [vocabulary.json](pilot_quality/vocabulary.json)。同目录另有 coverage、missing、thresholds、providers、ranking 五份 JSON，均为汇总。新增合成回归 `tests/ml/test_pilot_quality.py`。更新本页、[schema.md](schema.md)、[来源边界](data_sources.md)和[诊断说明](wikidata_missingness.md)。
- 下一步请产品确认门槛、年代配额和复核责任，后端确定采集方案。优先核对高频类型，权利与方法定义确认前不启用评分或映射。P7887 计数单位、具体题材向上位主题的归类和类型范围仍需确认。没有共享契约改动或请求。

## 验证

沿用下方 v23 离线和单线程设置。以下命令全部通过。

- `python -S -m ml.wikidata_cohorts --years ..\prism-claude\data\pilot-years.jsonl --visibility ..\prism-claude\data\pilot-visibility.jsonl --as-of 2026-12-23` 在 v1、v2 各执行一次，核验层级及评分诊断相同。首次生成的六个临时 CSV 已清理，仅保留审核用 JSON。
- `python -S -m ml.pilot_quality ..\prism-claude\data docs/ml/pilot_quality` 生成 6 份汇总。在系统临时目录独立重建，六份逐字节相同。与现有诊断逐项比对层级、字段、共缺、提供方及编号频次与标签，均一致。分析结束复核四项 SHA-256、报告链接及影片编号隔离，未发现试点影片编号、原始记录或片单。
- `python -S -m unittest tests.ml.test_pilot_quality` 通过 5 项。`python -m pytest -q tests/ml` 通过 139 项和 1,567 项子测试。`python -S -m unittest discover -s tests/ml` 通过 81 项。
- `& .\ml\.venv\Scripts\python.exe -m tests.ml.check_wikidata_import` 两组原合成验收无孤立行或拒收。`& .\ml\.venv\Scripts\python.exe -m pytest -q tests/integration/test_wikidata_handoff.py` 通过 32 项。
- `python scripts/check_scope.py`、`git diff --cached --check`、`git diff --cached --stat`、文件清单与凭据模式检查通过。只提交负责范围内的代码、测试、文档、词表及聚合报告，未提交真实电影记录、清单、凭据或权重。

# Phase 2.4B · 片名兼容与双批次诊断准备

起点 `4f4c5c2`，执行 `git status -sb` 和 `git branch --show-current` 确认 feature/recommendation 干净。只读本地已提交的后端采集与交接版本 `3084fb1`，未切换工作区或修改后端文件。只用自编输入和已有离线回归，不联网取数，不运行新的模型实验，不合并或部署。

## 交付与决策

- `ml/adapters.py`、`ml/wikidata.py` 升至 wikidata-movie-3。无可用标签且有多个不同 P1476 时，按 P364 对应语言、有效语言代码、规范化文本稳定选取展示名，original_title 仍为空。中文标签优先于中文原名，中文原名优先于英文标签。P424 参与查找标签，展示语言仍使用 P305、P218。作品和展示输出沿用完整 provenance 合并规则，原样保留 review 标记。
- `ml/wikidata_cohorts.py` 和 `ml/wikidata_diagnostics.py` 分开诊断年代样本和维基项目页面数样本。检查清单、修订号、审核标记、种子及身份重叠。两个样本独立计算覆盖与缺失，禁用合成评分方法映射。未更改线上排序或契约。
- 测试在 `tests/ml/test_wikidata.py`、`tests/ml/test_wikidata_cohorts.py`、`tests/ml/check_wikidata_import.py`。文档更新本页、[字段规则](schema.md)、[来源说明](data_sources.md)、[双批次复现和限制](wikidata_missingness.md)以及[交接示例](phase24b_results.md)。

## 离线验证

沿用本文 v23 环境、离线与单线程设置。下列测试均通过，无失败项。

- `python -m pytest -q tests/ml` 通过 134 项和 1,567 项子测试。`python -S -m unittest discover -s tests/ml` 通过 76 项。`python -S -m unittest discover -s tests/ml -p 'test_wikidata*.py'` 通过 32 项。
- `& .\ml\.venv\Scripts\python.exe -m tests.ml.check_wikidata_import` 通过。五片样例作品和展示各 5 条，两类解析结果均保留 review。旧样例 6 条作品、3 条展示，无拒绝或孤立行。`& .\ml\.venv\Scripts\python.exe -m pytest -q tests/integration/test_wikidata_handoff.py` 通过 32 项。
- 使用 PilotTests 生成临时合成文件和清单，运行两次 `python -S -m ml.wikidata_cohorts --years years.jsonl --visibility visibility.jsonl --as-of 2026-12-22`（文件参数为临时目录下的完整路径）。输出逐字节相同，两个样本各 250 行，分别覆盖 8 个年代段与 5 个页面数区间。无合并统计。
- `python scripts/check_scope.py`、`git diff --cached --check`、`git diff --cached --stat` 和暂存文件清单、凭据模式检查通过。没有提交原始文件、清单、模型或生成报告。

## 待接入

待取数方提供获准的两份本地文件及独立清单后再做真实分析。本轮不报告真实覆盖。P424 仅做本地语法与标签查找，不验证外部语言注册。真实映射草案仍未核验，使用时固定词表摘要。审核标记仍需人工处理，无新增契约请求。

# Phase 2.4B 补充 · 五片兼容修复与候选资格审计

从干净的 feature/recommendation、`b3df58d` 开始，执行 `git status -sb`、`git branch --show-current`。按本轮离线要求使用已有本地引用，不额外 fetch。只向指定功能分支普通推送。不接触真实电影、数据库、线上服务或 MovieLens 实验。

## 完成与文件

- `ml/adapters.py`、`ml/wikidata.py` 和 `ml/wikidata_vocabulary.json` 实现 wikidata-movie-2 多语标题回退和版本化审核。保留冲突原名为空的作品，未核验编号不参与匹配。仅更新转换器版本，Media、公开接口、模型版本及线上策略均未改。
- `ml/wikidata_diagnostics.py` 识别两种小数分隔符，分开提供方、方法、量表、冲突、日期和检索时间。`ml/wikidata_audit.py` 导出未映射编号、标签、频次、分组层级、缺失率和两两共缺计数。`ml/missingness_benchmark.py` 为离线原型和三路对照。层级只用于统计。
- `tests/ml/test_wikidata.py`、`tests/ml/test_wikidata_diagnostics.py`、`tests/ml/test_wikidata_audit.py`、`tests/ml/check_wikidata_import.py` 覆盖输入变体、审核隔离、分层、资格及后端双解析。文档包括本页、[字段规则](schema.md)、[来源](data_sources.md)、[交接示例](phase24b_results.md)、[审计方法和完整结果](wikidata_missingness.md)。

## 复现和结果

沿用下节记录的 v23、离线与单线程设置。历史套件仅运行原有合成测试。

- `python -m pytest -q tests/ml` 通过 126 项及 1,567 项子测试。`python -S -m unittest discover -s tests/ml` 通过 68 项。`python -S -m unittest discover -s tests/ml -p 'test_wikidata*.py'` 通过 24 项。
- `python -m unittest discover -s tests/ml/benchmark -v`、`python -m unittest discover -s tests/ml/research -v`、`python -m unittest discover -s tests/ml/diagnostics -v`、`python -m unittest discover -s tests/ml/multistage -v`、`python -m unittest discover -s tests/ml/selection -v` 分别通过 8、12、11、13、14 项。
- `& .\ml\.venv\Scripts\python.exe -m tests.ml.check_wikidata_import` 通过。新五片合成输入全部接收，5 条作品与 5 条展示无孤立记录或拒收。旧七行样例仍为 6 条作品、3 条展示，跳过 1 条，两次转换逐字节一致。`& .\ml\.venv\Scripts\python.exe -m pytest -q tests/integration/test_wikidata_handoff.py` 通过 32 项。
- `python -S -m ml.missingness_benchmark` 首跑发现对照脚本只按类型检查指定词，误报 49 次违规。按契约同时检查类型、主题和标签后重跑，144 次请求无违规或系列重复。240 部合成电影中 180 部同时缺五项信号。开放请求的 120 个位置中，第三层在冷启动、零填充、缺失感知下分别占 0、3、54 个。平均类型数分别 6、1.83、1，不能据此推荐上线。
- 首次批量写文件超过 Windows 命令长度上限，分批写入成功。`python scripts/check_scope.py`、`git diff --cached --check`、`git diff --cached --stat` 及暂存文件类型和凭据模式检查通过。仅 ML 所属目录，无原始数据、权重、凭据或生成报告。

## 限制与下一步

没有共享契约变更请求。需后端在获准的本地文件上运行审计，核对引用标签与源端裁剪。7 个真实编号候选均为未核验草案，需按属性审核、记录修订和依据，再固定版本重算覆盖。完整评分方法分类仍限虚构样例。分层阈值、软偏好与中性回退均为实验假设，合成统计不解决 MNAR，也不能证明真实相关性。没有生产分层过滤或模型激活。

# Phase 2.4B · Wikidata 特征工程与无评分冷启动

起点 `2e51352505f59fb91dff9431be68d0a51bf295ce`。读取 AGENTS、架构、职责、交接、许可和 ML 选型文档，执行 `git status -sb`、`git branch --show-current`、`git fetch origin`、`git merge --ff-only --no-stat origin/main`。干净的 `feature/recommendation` 快进至集成基线。本轮仅自编合成数据，未运行新的 MovieLens 实验，未请求 Wikidata 或其他外部数据。未动生产默认排序、Media、app、前端、共享契约、部署或数据库。

## 完成与文件

- `ml/adapters.py`、`ml/wikidata.py`、`ml/ingest.py` 实现稳定 QID、声明等级、语言与多值归一化、受控词表、来源合并和双文件暂存发布。主键只用 item_id。P136 与 P921 独立映射，外部可信映射追加内容摘要。未映射只报告编号与频数，不生成推测标签或关系。评分先验与人数始终为空。
- `ml/wikidata_fixture.py` 和 `ml/wikidata_diagnostics.py` 提供自编输入及离线覆盖报告。按 P447、P459 区分提供方和方法，核对 P444 量表、P7887 票数、P585 日期、冲突与缺失。统计年份、字段、语言站点与奖项。诊断不参与排序。
- `backend/domains/cold_start.py` 为显式注入的评分和重排策略，在完整硬过滤候选池上做稳定同分处理、类型与年代分散、系列去重及可选高曝光软限制。由原 rank 最后截断。可独立替换候选检索与个人重排。无学习依赖。`ml/cold_start_benchmark.py` 对照默认先验和先验加系列去重。
- `tests/ml/test_wikidata.py`、`test_wikidata_diagnostics.py`、`test_cold_start.py`、`check_wikidata_import.py` 涵盖 19 项新回归及实际后端解析。文档为 [schema.md](schema.md)、[data_sources.md](data_sources.md)、[phase24b_results.md](phase24b_results.md) 与本页。

## 运行及验收

PowerShell 仓库根目录，设置 `$env:PYTHONDONTWRITEBYTECODE="1"`、`$env:HF_HUB_OFFLINE="1"`、`$env:HF_HOME="$PWD\ml\raw\hf"`、`$env:MLFLOW_DISABLE_AGENT_HINT="1"`。OMP_NUM_THREADS、OPENBLAS_NUM_THREADS、MKL_NUM_THREADS 均设为 1。ML 全套验证用 `$env:Path="$PWD\ml\raw\v23\Scripts;$env:Path"`。历史研究套件只执行既有合成回归。

- `python -m pip check` 通过。`python -m pytest -q tests/ml` 通过 117 项测试与 1,567 项子测试。`python -S -m unittest discover -s tests/ml` 通过 59 项。
- `python -m unittest discover -s tests/ml/benchmark -v`、`python -m unittest discover -s tests/ml/research -v`、`python -m unittest discover -s tests/ml/diagnostics -v`、`python -m unittest discover -s tests/ml/multistage -v`、`python -m unittest discover -s tests/ml/selection -v` 分别通过 8、12、11、13、14 项。
- `python -S -m unittest discover -s tests/ml -p 'test_wikidata*.py'` 和 `python -S -m unittest discover -s tests/ml -p test_cold_start.py` 分别通过 15、4 项。早期非法分值被合并成同一空值，现按原分值和限定符去重。新增原始声明覆盖后同步更新了预期指标集合。
- v23 没有 pgvector，初次载入展示解析器失败。改用已有的 ML 集成环境，不下载依赖。`& .\ml\.venv\Scripts\python.exe -m tests.ml.check_wikidata_import` 两次结果逐字节一致。accepted 6、skipped 1、malformed 0、duplicate 0。后端接受目录 6 行、展示 3 行，无拒绝或孤立行。未知 P136 编号 Q999900 出现于 2 部。6 部中 4 部有评分输入，3 部格式可解析，2 部有票数。`& .\ml\.venv\Scripts\python.exe -m pytest -q tests/integration/test_wikidata_handoff.py` 通过 32 项。
- `python -S -m ml.cold_start_benchmark --repeats 1` 初检发现最窄场景不足十个系列，修正基准为核对实际合格容量，未放松过滤。`python -S -m ml.cold_start_benchmark --repeats 40` 在两个 500 部布局、各 12 个场景中执行 2,880 次计时。冷启动类型覆盖 91.74% / 92.44%，目录覆盖 16.4% / 15.8%，列表多样性 0.7333 / 0.7380，系列重复与约束违规均为零。P95 从 0.1234 / 0.1294 ms 增至 3.7414 / 3.4564 ms。
- `python scripts/check_scope.py` 和 `git diff --check 2e51352` 通过。只提交源码、测试及文档，不提交原始输入、转换输出、凭据、权重或生成文件。

## 交接与限制

真实取数程序、项目联系地址、选片规则和 store / display 授权仍由后端与产品负责人处理。规范键已按任务实现，发布前需协调长期稳定性。真实 P136/P921 对照尚未审核，不能把虚构编号用作真实映射。助手需评审新增类型“动作、纪录、剧情、动画”，前端需扩充主题选项，展示资料仍等待元数据接口评审。没有共享契约改动。

建议下一步由后端在授权的合成环境按目录先于展示的顺序验证持久化。真实映射、目录和高曝光标记经审核后，再评估覆盖与缺失偏差。当前可选重排偏向有类型和年份的记录，合成结果不能证明真实相关性、热门偏差改善或线上时延。未自动启用、合并或部署。

# Phase 2.3D · 最终选型与个性化评估

起点 `b2331ea`。核对 `git status -sb` 和 `git branch --show-current`，执行 `git fetch origin` 与 `git merge --ff-only origin/main` 快进干净的 `feature/recommendation`。已审计 2.2 至 2.3C 的协议、运行手册、结果与实现。预注册提交 `61bd65a`，开发和全量实验使用干净代码 `c8e3c5fae5b050a2f7e9185fb42beab293261239`。本轮结束既定 MovieLens 算法研究。

## 交付与架构

- [预注册协议](phase23d_protocol.md)、[聚合结果](phase23d_results.md)、[复现与核验](phase23d_runbook.md)、[选型记录](final_model_selection.md) 和本页是全部 ML 文档改动。
- `ml/selection/__init__.py`、`__main__.py`、`training.py` 复用本地 MLflow、六种固定配置和上游成本统计。只给 `ml/multistage/ranker.py` 增加默认关闭的 primary_only 开关，复用既有主树并跳过消融，2.3C 默认流程保持不变。
- `ml/selection/knn.py` 唯一新模型是余弦 ItemKNN。implicit 归一化，SciPy 以 128 行稀疏乘积取 100 个正相似邻居。无密集物品方阵。无新依赖。
- `ml/selection/controls.py`、`scoring.py`、`metrics.py` 生成五次预算内错排、评估边界碰撞否决、重建接收者屏蔽和排序特征。统计长尾相关性、平滑自信息、配对用户距离和用户配对区间。非个性化热度仍需训练人群，BGE Max 是唯一不依赖人群打分的候选。
- `ml/selection/decision.py` 只在全量验证主档执行预设规则。先写入聚合决策及其摘要，再构造确认请求。确认阶段只读冻结模型。未重新评估旧测试桶。
- `tests/ml/selection/test_selection_metrics.py`、`test_selection_isolation.py` 和 `test_selection_report.py` 涵盖邻居边界、零反馈、错配碰撞、直接重算、长尾分母、单次封存、确认用户反事实隔离与聚合交付。

## 命令、故障与核验

环境变量见复现手册。运行 `& $py -m pip check`、`& $py -u -m ml.selection --mode synthetic`、`& $py -u -m ml.selection --mode development`、`& $py -u -m ml.selection --mode full`。首次合成运行 `0235771c3fe14c0d9bb9015589e1cc1f` 因 dict.update 收到两个位置参数失败，修复后通过。保留失败记录。开发和全量各一次，未据开发指标更换模型。开发 33.70 秒，峰值 2,512 MiB RAM、354 MB 显存。全量前可用 RAM 和 CUDA 显存各约 14.7 GiB，预计 7–14 分钟。

全量验证结果先封存，一次确认完成后 113 个确认数值已写入 MLflow。旧报告函数再次创建封存目录触发 FileExistsError。原始 `36b10a36cec04911add28ad28350ef6f` 保持 FAILED。其 MLflow 起止差 417.119 秒，含失败开销，无法恢复准确全程 RSS、显存、预处理和确认计时。保留逐模型耗时、体积与构建峰值，最大阶段 RSS 3,251.4 MB，显存 732.9 MB。

修复仅涉及报告。新增 `ml/selection/report.py`，接受已存在的目录并拒绝覆盖报告。新增 `ml/selection/recover.py`，执行 `& $py -m ml.selection.recover --source 36b10a36cec04911add28ad28350ef6f`，生成仅汇总记录 `882e3e7ff53344488930b542afa88eef`。未重训、重选或重评。复核 30 行验证结果、决策和封存 SHA-256 一致，113 个确认数值与原记录一致，汇总 1,764 个数值与 SQLite 逐项吻合，制品副本字节一致。旧三份向量缓存摘要未变。开发和全量各 25 组既有模型的八项指标与 2.3C 完全一致。

- `python -m pytest -q tests/ml` 通过 98 项、1,567 项子测试。
- `python -S -m unittest discover -s tests/ml` 通过 40 项。`python -m unittest discover -s tests/ml/benchmark -v`、`python -m unittest discover -s tests/ml/research -v`、`python -m unittest discover -s tests/ml/diagnostics -v`、`python -m unittest discover -s tests/ml/multistage -v` 和 `python -m unittest discover -s tests/ml/selection -v` 分别通过 8、12、11、13、14 项。
- `python scripts/check_scope.py`、`git diff --check b2331ea` 通过。Node `--input-type=module` 只读调用已有 `parseBenchmarkReportJson` 可解析三种模式，均为 30 行、schema 1.0 和协议 phase_2_3d_v1。未改生产、共享契约、前端或其他团队目录。

## 结论与交接

主档 LambdaRank 的 NDCG 为 0.31457，较 ALS 提高 6.84%，但多样性、头部曝光和覆盖未达标。ItemKNN 为 0.30393，P95 为 1.11 ms，命中率及覆盖下降。没有合格升级方案。保留调参 ALS 研究参照。在独立的同快照新用户上，ALS 相对热度提高 0.06356，配对区间 [0.05366, 0.07280]。验证和确认时 ALS 尾部 NDCG 均为零。主档错配否决率 40.66%，相对画像增益受样本与分母影响。不能外推到线上、动漫或新时间窗口。

无需阻塞性契约变更。若实验室需要展示，可由前端后续保留可选尾部、错配及 confirmation 字段，明确区分验证与确认。旧 ALS 差值为空，不能用调参 ALS 填充。进入产品集成评审前先核实授权目录、一方反馈与回退条件，另做目标环境延迟和质量验收。无自动晋升，不交付 MovieLens 模型或用户数据，未合并或部署。

# Phase 2.3C · 多阶段推荐与学习排序

分支 `feature/recommendation`。检查状态和分支、阅读开发规则及前序研究后，在干净工作区执行 `git fetch origin`、`git merge --ff-only origin/main`，起点为 `12acdc3`。先以 `1403c68` 冻结[协议](phase23c_protocol.md)。开发及全量均使用干净代码 `8fe11db7a24d3a45f6ab450fef1496cee7aca0d4`。见[实测结果](phase23c_results.md)与[复现手册](phase23c_runbook.md)。

## 完成项、文件与设计

- `ml/multistage/__init__.py`、`__main__.py` 提供独立 CLI，沿用验证人群与本地 MLflow schema 1.0。`ml/requirements-multistage.txt` 单独引入 LightGBM，运行时无新依赖。
- `ml/multistage/history.py`、`base.py` 将历史基础用户、后续排序训练用户和验证用户隔离。历史基础模型用 2018 年前信息，排序标签窗口在 2020 年前结束。验证前重建基础模型。无真实测试样本评估。
- `ml/multistage/retrieval.py`、`ranker.py`、`pipeline.py` 实现五路召回、去重等额轮询、等权和加权 RRF、LambdaRank、单池对照、通道和特征消融及类型 MMR。未命中正例不注入。B 轨只读文本、类型与个人可见反馈，不用热度或交互模型打分。
- `ml/multistage/metrics.py` 统计深度 50、100、200 的诊断指标、通道贡献与交叠、曝光、多样性、时延和配对区间。反馈档和模型重复使用同一验证人群。
- `tests/ml/multistage/test_channel_fusion.py`、`test_temporal_ranking.py`、`test_multistage_report.py` 覆盖融合差分、泄漏反例、同池比较、训练分组、纯内容隔离、CPU 降级与跟踪。文档仅改 `docs/ml/phase23c_protocol.md`、`phase23c_runbook.md`、`phase23c_results.md` 和本文件。

## 执行与检查

在仓库根目录按复现手册设置本地 v23 环境与离线变量。开发耗时 35.11 秒，峰值 RSS 2,126 MiB，显存 354 MB。全量前可用 RAM 约 14.8 GiB，GPU 为 16 GiB RTX 5080 Laptop。按历史和验证两次拟合、9,400 个验证请求，预估 8–18 分钟、RAM 小于 8 GiB、显存小于 4 GiB。

- `& $py -m pip install --disable-pip-version-check --only-binary=:all: lightgbm==4.6.0` 与 `& $py -m pip check` 成功。未下载数据集、权重或元数据。
- `& $py -u -m ml.multistage --mode synthetic` 在开发中和实现提交后各执行一次。首次为 `a0b01b4437a842678885760fabe9ce6e`，未提交版本。复跑的非资源行指标、配对区间、交叠完全一致。另执行 `& $py -u -m ml.multistage --mode development` 和 `& $py -u -m ml.multistage --mode full`。四次均成功，正式运行 ID 见结果文档。全量耗时 438.28 秒，峰值 RSS 2,605 MiB，PyTorch 显存分配峰值 733 MB。无需降级。
- 只读检查本地 SQLite 与聚合 JSON。每次 140 行、7,152 个数值行指标均一致，MLflow 状态 FINISHED，报告副本字节一致。旧六份向量缓存 SHA-256 前后一致。开发和全量分别复核 40 和 45 组历史基线，质量指标无偏移。独立验证同池的 Recall@200、命中率、Oracle 与头部曝光不因重排改变。
- `python -m pytest -q tests/ml` 通过 84 项和 1,567 项子测试。`python -S -m unittest discover -s tests/ml` 通过 40 项。`python -m unittest discover -s tests/ml/benchmark -v`、`python -m unittest discover -s tests/ml/research -v`、`python -m unittest discover -s tests/ml/diagnostics -v`、`python -m unittest discover -s tests/ml/multistage -v` 分别通过 8、12、11、13 项。
- `python scripts/check_scope.py` 和 `git diff --check 12acdc3` 通过。默认沙箱进程启动曾报 Windows 错误 3，以受审查的本机命令重试。研究与测试没有遗留失败。仅提交代码、研究依赖、合成测试与文档。未改后端生产策略、历史实验、共享契约或其他团队目录。

## 结论、已知问题与集成

5 条反馈时，主排序器 NDCG@10 为 0.31457，比同池加权融合提高 0.01308，比调参 ALS 提高 0.02015，两项配对区间均为正。单独 RecVAE 的候选 Recall@200 最高。换到 ALS 单池后学习排序的差值区间跨零，尚无证据表明多通道池对学习排序的最终前十有额外收益。加入显式热度和语义特征的增量均不确定。B 轨轮询的 0.06746 只在点估计上领先 BGE Max。

前 1% 曝光 89.00%，超过调参 ALS 的 82.08%。类型 MMR 改善多样性但头部曝光进一步增加。未观测反馈不等于负偏好，只有一个验证人群和种子，未验证线上效果。下一步先比较 RecVAE 单池与简化特征，在独立时间窗、多种子下评估头部曝光约束和冷启动分组。保留测试集不用于调参。

无阻塞契约变更。用 Node 的 `--input-type=module` 只读调用既有 `parseBenchmarkReportJson`，四份报告均解析出 140 行与新协议号。当前解析器忽略新增曝光字段及 `primary_comparisons`。若实验室需要展示，请前端按协议和 metric 区分比较项，保留可选曝光、交叠及分阶段成本。应用不接收 MovieLens 研究制品。未合并或部署。

# Phase 2.3B · 推荐质量诊断与改进

起点 `96a5d8b`。先查工作区和分支，执行 `git fetch origin` 与 `git merge --ff-only origin/main`，无本地变更。协议先于实验冻结在 `a0398cb`。真实实验使用干净代码 `730bd3ddcd3271fc4d710c11632e4b02a5b182a5`。生产排序、应用、前端与既有 2.2 和 2.3A 源码及结果保持不变。未调用测试集评估或重新训练 RecVAE。

## 复核修复 · 默认 pytest 收集

诊断报告测试现为 `tests/ml/diagnostics/test_diagnostics_report.py`，文件内容未变。研究套件保留原有模块名。默认导入方式可以同时收集两个模块。研究环境缺少 pytest，在 `ml/raw/v23` 中执行 `python -m pip install pytest==9.2.0` 和 `python -m pip check`。未修改算法、冻结协议或实测结果，未重跑全量实验。

- `python -m pytest -q tests/ml` 通过 71 项测试和 1,567 项子测试。
- `python -S -m unittest discover -s tests/ml` 通过 40 项。
- `python -m unittest discover -s tests/ml/benchmark -v`、`python -m unittest discover -s tests/ml/research -v`、`python -m unittest discover -s tests/ml/diagnostics -v` 分别通过 8、12、11 项。
- `python scripts/check_scope.py` 通过。无需接口变更。

## 完成范围与架构

- `ml/diagnostics/__init__.py` 和 `__main__.py` 提供独立验证 CLI、全量人口检查和本地 MLflow。先剔除测试用户再建样本，支持合成、开发与全量模式。聚合报告保留 schema 1.0 与双 ALS 参考。
- `ml/diagnostics/experiment.py` 管理 19 种配置、验证权重比较、共享表示与资源测量。2.3A 的 SQLite 缓存只读，按模型修订、配方和输入摘要复用，新增向量留在忽略目录。未下载新数据或元数据，无研究数据导入应用。
- `ml/diagnostics/models.py` 实现字段消融、最大相似度、Top-2、双中心、纯内容 RRF 及含热度的两种融合。内容与使用人群统计的模型在每行显式区分。
- `ml/diagnostics/metrics.py` 从相同全目录分数计算原版前十和精确前 200，按用户核对前缀。只在取出候选后使用标签。以完整目标集计算三种深度的召回、命中、Oracle、重排空间和热度分组诊断。
- `tests/ml/diagnostics/test_diagnostics.py` 与 `test_diagnostics_report.py` 覆盖 600 组全排序差分、遮蔽与分母、稀疏画像、融合、缓存隔离、指标兼容和本地跟踪。文档包括 [冻结协议](phase23b_protocol.md)、[复现和字段](phase23b_runbook.md)、[聚合实测及诊断](phase23b_results.md)和本文件。

## 执行记录

Windows PowerShell，依赖及环境变量见复现文档。先跑合成测试再做开发和全量。开发用时 66.53 秒、工作集峰值 5,237.48 MiB。全量开始前可用约 15 GiB RAM、14 GiB 显存，估计耗时 7–12 分钟。两次真实运行使用既有本地 MovieLens 32M 及 BGE-M3 文件。

```powershell
$py = ".\ml\raw\v23\Scripts\python.exe"
& $py -m pip check
& $py -m unittest discover -s tests/ml/diagnostics -v
& $py -u -m ml.diagnostics --mode synthetic
& $py -u -m ml.diagnostics --mode development
& $py -u -m ml.diagnostics --mode full
& $py -S -m unittest discover -s tests/ml
& $py -m unittest discover -s tests/ml/benchmark -v
& $py -m unittest discover -s tests/ml/research -v
& $py -m unittest discover -s tests/ml/diagnostics -v
& $py scripts/check_scope.py
git diff --check 96a5d8b
git diff --exit-code 96a5d8b -- backend ml/benchmark ml/research tests/ml/benchmark tests/ml/research docs/ml/phase23_protocol.md docs/ml/phase23_results.md docs/ml/phase23_runbook.md docs/ml/benchmark_protocol.md
```

- 40 项标准库 ML、8 项 2.2、12 项 2.3A、11 项 2.3B 最终全部通过，共 71 项。pip check、范围、差异和旧路径检查通过。使用 Get-FileHash 前后核对上期三个向量缓存，SHA-256 未变。
- 默认沙箱的 PowerShell 启动曾报 CreateProcessWithLogonW 错误 3，使用获批的工作区命令继续。新增报告测试首轮把分组计数字段 `targets` 误报为用户级标签。已限定只接受热度分组路径中的非负整数，其他路径和数组仍拒绝。仅修复测试，实验代码未变。
- 合成 run `17b8a7364ff2408b808f9c79c5d8edd8` 仅验流程。真实开发与全量各 95 行，核对每份报告 3,666 个数值、MLflow 副本及 150 项上期基线字段。全量 517.56 秒，工作集峰值 5,567.23 MiB。原 BGE 主档 NDCG@10 为 0.03018，逐项最大值 0.06665。25% 语义混合得分 0.25313，比热度高 0.02877，但前十曝光仍全部在最热门的 1% 影片内。混合 RRF 降至 0.17299。

## 限制与集成

- 当前分支上的 `frontend/src/lab/reportSchema.ts` 用 `node --input-type=module -` 实测可解析 95 行和协议、划分及参考模型。它不会保留新增深度指标。请前端在导入和导出时保留三档 Recall、HitRate、Oracle、重排空间和区间，展示不同热度组的分母，区分理论上限与实测分数。无需修改共享契约或生产 API。
- 结果限于已记录的电影正例和同一验证人群，不能将调参收益外推到独立测试、动漫或在线业务。下一轮优先验证兴趣聚合与热度的独立贡献，预先固定对照、分层和选模方式，另行确定独立确认方案。仍须单独评审任何应用接入。


# Phase 2.3A · 有限反馈下的推荐研究

本轮基线为 `e0bc20f`。工作区干净，通过 `git fetch origin`、`git merge --ff-only origin/main` 和 `git merge-base --is-ancestor e0bc20f HEAD` 确认起点。先提交[冻结协议](phase23_protocol.md) `d4d4837`，真实实验使用 `d5a9d2628f4be5d76cceb083195df97ef4769740`，测试和交接见 `fc83ef4`。无生产模型替换。2.2 真实测试集未重新评估，也未新建确认集。

## 已完成与架构

- `ml/research/{__init__,__main__,selection,comparison}.py` 提供独立 CLI、本地 MLflow、测试桶前置剔除、原版 ALS 和有限的联合参数搜索。复用冻结的分组、指标、同分规则、屏蔽和全目录排序。用同一验证用户序列计算相对两种 ALS 的配对区间。报告与研究缓存均写入 `ml/raw/phase23/`。
- `ml/research/recvae.py` 实现五层残差编码器、线性解码、三成分复合先验、按正例数缩放的 KL、交替训练、验证早停与最佳内存检查点恢复。训练交互仅在有界批内稠密化。独立环境 `ml/requirements-research.txt` 配合 CUDA 版 PyTorch，不改变 API 环境。
- `ml/research/{download,embedding,fixture}.py` 提供固定版本 BGE-M3 下载、摘要校验、批量推理、增量缓存和受限合成导出。语义方法只用去年份标题、类型和可见正例均值。未联网补全电影信息。应用示例只用合成目录获准的标题和主题。未导出 MovieLens 向量。
- `tests/ml/research/test_{embedding,validation,report}.py` 覆盖缓存与授权、余弦和正规方程差分、冻结基线核对、先验密度与梯度、检查点、两个参考模型、MLflow 及用户级信息隔离。文档在 `docs/ml/` 下的 `phase23_protocol.md`、`phase23_runbook.md`、`phase23_results.md`、`embedding_handoff.md` 和本文件。

## 本地执行与测试

[环境安装、全部训练命令与字段说明](phase23_runbook.md)及[实测结果](phase23_results.md)。以下在仓库根目录执行。使用 2.2 已有的本地授权 CSV。开发子集结束后估算全量 10–25 分钟、RAM 6–7 GiB、显存 2–4 GiB，按可用内存大于 7.25 GiB、可用显存大于 5 GiB 预检后串行执行。GPU 实测总容量约 16 GiB，低于最初估计的 24 GB。

```powershell
$py = ".\ml\raw\v23\Scripts\python.exe"
& $py -m pip check
& $py -m ml.research.download
& $py -m ml.research --mode synthetic
& $py -m ml.research --mode development
& $py -m ml.research --mode full
& $py -m ml.research.fixture --output ml/raw/phase23/fixture.jsonl
& $py -m ml.research.fixture --bge --output ml/raw/phase23/bge-demo.jsonl
& $py -S -m unittest discover -s tests/ml
& $py -m unittest discover -s tests/ml/benchmark -v
& $py -m unittest discover -s tests/ml/research -v
& $py -S -m ml.evaluate
& $py scripts/check_scope.py
git diff --check e0bc20f
git diff --exit-code e0bc20f -- backend ml/benchmark ml/evaluate.py ml/requirements-benchmark.txt docs/ml/benchmark_protocol.md docs/ml/benchmark_results.md docs/ml/benchmark_report.md tests/ml/benchmark
```

- 标准库 ML 40 项、2.2 研究 8 项、2.3A 研究 12 项全部通过。pip check、范围、差异和冻结路径检查通过。合成基准通过子进程捕获 4,146 字节，SHA-256 为 `a666007d7cc2f0520a3e1df42e8ecdcb6e8f475cef1e7eb2f11897c9bd90e1a8`。两份合成 JSONL 各 3 行，已逐行核对 32 与 1024 维、单位范数、键及文本哈希。
- 合成、开发和全量 CLI 全部成功。全量 987.11 秒，峰值工作集 5,448.20 MiB，显存分配峰值 1,441.3 MB。5 条反馈下 RecVAE 0.29842、调参 ALS 0.29442、原 ALS 0.25737、热度 0.22435、TF-IDF 0.04865、BGE-M3 0.03018。RecVAE 减调参 ALS 的区间跨零，语义方案在此档低于传统内容方法。两次真实运行分别核对 750 项行内数值与本机 MLflow 的一致性，制品副本逐字节相同。
- 环境异常为默认 Windows 沙箱无法启动 PowerShell（CreateProcessWithLogonW 错误 3），通过审批后的工作区命令完成。没有训练或测试失败。

## 已知限制、集成要求与下一步

- 验证集参与超参和检查点选择，不能代替独立确认。训练与评估期间有其他 GPU 负载，资源测量用于估算本机研究成本。不能外推应用请求延迟或动漫表现。
- 用 Node 的 `node --input-type=module -` 调用现有 `frontend/src/lab/reportSchema.ts` 的 `parseBenchmarkReportJson`。旧版能读所有行，但会去掉新增字段。请前端保留并展示协议、划分、模型家族、人群数据依赖、资源和双参考区间。比较前检查协议、划分和数据模式，不能将 2.2 测试与 2.3A 验证混排。
- [Claude 交接说明](embedding_handoff.md)给出合成键、字段授权、精确哈希及撤回规则。需 API 团队决定审核版本和缓存失效的关联方式。未要求更改共享契约。未进行应用数据库导入、合并或部署。
- 下一轮先做标题与类型的单独消融、多种种子、用户活跃度与长尾分层，另行预注册混合排序、权重选择和独立确认流程。暂不更改生产默认算法。

# Phase 2.2 · 默认先验排序性能复核

基线为 `bebeb4a`，仅优化 `score is prior` 且 `rerank is None` 的有效 Top-K 请求。公开接口、MODEL_VERSION、目录、权重与输出结构不变。未修改 MovieLens 基准、预注册协议或实验结果。

## 实现与边界

- `backend/domains/ranking.py` 在首次有候选通过频道、完整键排除和时长限制后，按原规则规范化一次查询。使用集合不相交判断，依次检查 themes、genres、tags。缺失和零时长的处理保持一致。
- 扫描全部候选，以完整键保留最高分作品引用，同键同分保留首次合格记录。按负先验分和完整键用 `heapq.nsmallest` 精确选择 K 项，再为入选记录构建有序证据和公开响应。未调整全局垃圾回收。去重表仍需 O(U) 空间，U 为不同合格键数。选择阶段为 O(U log K)，K 不小于 U 时仍需排序全部返回项。
- 自定义评分、系列去重或其他重排继续走 `_rank_general`。核对基线和当前函数的抽象语法树，在还原原函数名后，通用实现和辅助函数一致。没有为这条通用路径声称性能提升。
- `tests/ml/test_ranking_topk.py` 对种子 0–1499 逐个比较原实现与新实现的序列化 JSON，覆盖跨域、重复键、浮点与整数零、同分、排除、边界长度、Unicode 及多字段匹配。另测末尾胜出、仅对入选项生成证据、调用次数、无合格候选时的校验顺序和完整自定义路径。
- `ml/profile_ranking.py` 只使用自建合成电影。计时包含 rank 的候选扫描、过滤、去重、选择和输出。排除构造目录、上游召回、API 和 I/O。测量不代表生产端到端延迟。

## 最终实测

Windows 11，Intel Core Ultra 9 275HX，CPython 3.13.15，标准库。每档固定目录和 K=10，种子为 2202 加目录大小。同一进程中交替运行原版和优化版，各预热 6 次、测量 200 次，逐次核对返回值。按向上取整的分位次序报告延迟。峰值为单独 3 次 tracemalloc 新增 Python 分配峰值的中位数，不含已有目录，也不代表进程工作集。无筛选组使用全目录。筛选组使用两个主题、120 分钟上限及每 19 条排除一条。3 条目录为小样本补充，其中筛选组无结果。

| 目录 | 筛选 | P50 ms 原 → 新 | P95 ms 原 → 新 | P99 ms 原 → 新 | 峰值字节 原 → 新 | P95 降幅 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 3 | 无 | 0.0027 → 0.0017 | 0.0030 → 0.0020 | 0.0033 → 0.0024 | 784 → 336 | 33.3% |
| 3 | 组合 | 0.0013 → 0.0012 | 0.0015 → 0.0013 | 0.0016 → 0.0015 | 1088 → 552 | 13.3% |
| 1000 | 无 | 0.6960 → 0.1572 | 0.7574 → 0.1656 | 0.8883 → 0.1717 | 199648 → 39008 | 78.1% |
| 1000 | 组合 | 0.5594 → 0.1469 | 0.5968 → 0.1566 | 0.6799 → 0.2051 | 46150 → 10101 | 73.8% |
| 10000 | 无 | 8.4823 → 1.6163 | 11.8038 → 1.7099 | 12.3828 → 1.7394 | 2412984 → 311512 | 85.5% |
| 10000 | 组合 | 5.8662 → 1.3826 | 6.2383 → 1.4721 | 8.1893 → 1.6373 | 523933 → 78317 | 76.4% |
| 50000 | 无 | 67.0413 → 10.2493 | 77.0304 → 11.2023 | 82.3348 → 11.7363 | 13519736 → 2883800 | 85.5% |
| 50000 | 组合 | 35.2508 → 8.5004 | 46.2464 → 9.5181 | 48.9736 → 9.9519 | 3588234 → 623085 | 79.4% |

与同轮原版比较，8 组的三个延迟分位数和 Python 峰值分配均未见回退。50K 无筛选峰值减少 78.7%，组合筛选减少 82.6%。微秒级差异和 200 次样本的 P99 易受系统抖动影响。未覆盖并发负载、全部 K 值或所有输入分布。通用路径多一次分支与调用，未单独测量其延迟。首次测量后为保持原有 Unicode 校验顺序，将规范化延至首个合格候选，再次完整运行并记录上表。

## 验证与复现

PowerShell 在仓库根目录执行，原运行环境和离线研究环境分开。

```powershell
git status -sb
git branch --show-current
git fetch --no-tags --no-recurse-submodules origin main:refs/remotes/origin/main feature/recommendation:refs/remotes/origin/feature/recommendation
$env:Path = "$PWD\ml\.venv\Scripts;$env:Path"
$env:PYTHONDONTWRITEBYTECODE = '1'
python -S -m unittest discover -s tests/ml -p test_ranking_topk.py -v
python -S -c "import subprocess,ast,pathlib; path='backend/domains/ranking.py'; original=subprocess.check_output(['git','show','bebeb4a:'+path]); new=pathlib.Path(path).read_bytes(); funcs=lambda text:{n.name:n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)}; before=funcs(original); after=funcs(new); after['_rank_general'].name='rank'; assert all(ast.dump(f)==ast.dump(after['_rank_general' if n=='rank' else n]) for n,f in before.items()); print('Original rank and helpers match the baseline AST')"
python -S -m ml.profile_ranking --repeats 200 --sizes 3 1000 10000 50000
python -S -c "import hashlib,subprocess,sys; data=subprocess.check_output([sys.executable,'-S','-m','ml.evaluate']); print(len(data),hashlib.sha256(data).hexdigest())"
.\ml\raw\.venv\Scripts\python.exe -m unittest discover -s tests/ml/benchmark -v
python -S -m unittest discover -s tests/ml
python -m pytest -q -p no:cacheprovider tests/ml --ignore=tests/ml/benchmark tests/agent tests/api tests/integration
python scripts/check_scope.py
git diff --exit-code bebeb4a -- ml/benchmark docs/ml/benchmark_protocol.md ml/evaluate.py tests/ml/benchmark
git diff --cached --check
git diff --cached --stat
```

1,500 组差分均一致。标准库 ML 测试 40 项和独立研究测试 8 项通过。包含 ML 的集成套件 629 项、1,559 个子测试通过，未配置测试数据库跳过 79 项 PostgreSQL 用例，保留原有 Starlette 弃用警告。合成评估输出改动前后均为 4146 字节，SHA-256 均为 `a666007d7cc2f0520a3e1df42e8ecdcb6e8f475cef1e7eb2f11897c9bd90e1a8`。未重跑真实 MovieLens 测试集。范围检查通过。首次启动沙箱 PowerShell 报 CreateProcessWithLogonW 错误 3，获准在沙箱外重试。无测试失败，无契约变更请求。

---

# Phase 2.2 · 电影冷启动研究交付

从干净的 `feature/recommendation` 快进到 `2665b20` 并确认集成提交在历史中。实验代码与预注册协议先提交为 `b219ad093b1c07c7b10e2d260525cbea20e6d2e0`，确保真实运行有可定位的代码版本。实验结果另作文字记录，MLflow 数据库、JSON 报告、依赖环境、数据集均留在当前工作区忽略的 `ml/raw/` 内。没有应用数据库、生产模型、额外内容源或共享契约改动。

## 交付与集成

- `ml/benchmark/` 下的 `download.py`、`data.py` 负责显式下载、校验与分块读取。沿用研究专用 MovieLensAdapter，保留低评分用于单独分析。`split.py` 管理时间和用户隔离，`models.py` 包含六个基线，`evaluation.py` 统一候选、指标、配对区间及验证集模型选择，`__main__.py` 和 `__init__.py` 提供本地 CLI、报告和 MLflow 记录。
- `ml/requirements-benchmark.txt` 独立锁定直接依赖。原有 `ml/requirements.txt` 及线上推荐运行时不依赖训练库。测试在 `tests/ml/benchmark/test_research.py`。全部自动测试只使用自编合成数据。
- 详见[预注册协议](benchmark_protocol.md)、[运行与报告格式](benchmark_report.md)、[实测与局限](benchmark_results.md)、[数据权限](data_sources.md)及[长期实验方案](offline-experiments.md)。前端只需读经审核的单个聚合报告，无需接触 MLflow、目录、用户历史或训练产物。本轮没有共享契约变更请求。

## 复现及实际执行命令

在仓库根目录的 PowerShell 执行。本机已存在独立应用测试环境 `ml/.venv`。以下保留起始同步与依赖安装记录。新环境用[复现说明](benchmark_report.md)中的固定版本安装即可。初始探测安装的 duckdb 未被使用，复现不需要它。

```powershell
git status -sb
git branch --show-current
git fetch --no-tags --no-recurse-submodules origin main:refs/remotes/origin/main feature/recommendation:refs/remotes/origin/feature/recommendation
git merge-base --is-ancestor HEAD origin/main
git merge-base --is-ancestor origin/feature/recommendation origin/main
git merge-base --is-ancestor 2665b20 origin/main
git merge --stat --ff-only origin/main
git merge-base --is-ancestor 2665b20 HEAD
python -m venv ml/raw/.venv
.\ml\raw\.venv\Scripts\python.exe -m pip install --disable-pip-version-check --only-binary=:all: implicit==0.7.3 numpy scipy scikit-learn psutil duckdb
.\ml\raw\.venv\Scripts\python.exe -m pip install --disable-pip-version-check mlflow==3.19.0
.\ml\raw\.venv\Scripts\python.exe -m pip check
$env:SSL_CERT_FILE = .\ml\raw\.venv\Scripts\python.exe -c "from pip._vendor import certifi;print(certifi.where())"
python -m ml.benchmark.download --data-dir ml/raw/ml-32m
.\ml\raw\.venv\Scripts\python.exe -c "import json,psutil;from ml.benchmark.data import load;from ml.benchmark.split import partition;from ml.benchmark.download import DEFAULT_DIR;d=load(DEFAULT_DIR,official=True);print(json.dumps(d.stats));print(json.dumps(partition(d,development=True).stats));print(json.dumps(partition(d,development=False).stats));print(psutil.Process().memory_info().peak_wset)"
.\ml\raw\.venv\Scripts\python.exe -m ml.benchmark validate --mode full --data-dir ml/raw/ml-32m
.\ml\raw\.venv\Scripts\python.exe -m ml.benchmark run --mode synthetic
.\ml\raw\.venv\Scripts\python.exe -m unittest discover -s tests/ml/benchmark -v
.\ml\raw\.venv\Scripts\python.exe -m ml.benchmark run --mode development --data-dir ml/raw/ml-32m
.\ml\raw\.venv\Scripts\python.exe -m ml.benchmark run --mode full --data-dir ml/raw/ml-32m
$env:Path = "$PWD\ml\.venv\Scripts;$env:Path"
$env:PYTHONDONTWRITEBYTECODE = '1'
python -S -m unittest discover -s tests/ml
python -m pytest -q -p no:cacheprovider tests/ml --ignore=tests/ml/benchmark tests/agent tests/api tests/integration
python scripts/check_scope.py
git diff --cached --check
git diff --cached --stat
git diff --check origin/main...HEAD
```

## 故障与复核

- 沙箱首次启动 PowerShell 报 CreateProcessWithLogonW 错误 3，获准在沙箱外重试。初次 Python 下载和 `curl.exe -sSI --max-time 30 https://files.grouplens.org/datasets/movielens/ml-32m.zip` 证书链校验失败。使用 pip 附带的 Mozilla CA 包后通过 TLS 校验，未关闭证书验证。两个 CSV 均匹配官方校验值。
- 首次统计的 NumPy 整数无法直接序列化，改为标准整数后复跑。低秩合成矩阵令单精度 ALS 的 Cholesky 求解失败，同参数双精度通过，修正发生在查看真实分数之前。首次研究测试还发现区间容器类型不一致和 Windows 下 MLflow 连接池锁住临时库，统一返回元组并通过子进程释放句柄后通过。MLflow 中保留首次失败的合成运行，不能作为测量结果使用。
- 研究单测 8 项通过，覆盖跨块重复、输入校验、时间边界、同秒处理、支持集、用户隔离、固定种子、冷启动回退、冻结物品因子的 ALS 折入与手算正规方程、缺失标签、指标与报告。无 site 环境下原有 35 项 ML 测试通过。原 Python 集成套件 624 项和 59 个子测试通过，未配置测试库而跳过 79 项 PostgreSQL 测试，保留原有 Starlette TestClient 弃用警告。范围检查通过。

---

# Phase 2.1.1 · 主题匹配与媒体导出兼容性

起点为 `feature/recommendation` 的 `b9855bd`，工作区干净。修改前用两条自建记录复现了 Bangumi 标签和 TMDB 类型查询均返回空列表，以及零分钟、缺失元数据不能直接入库的问题。

## 修复与集成

- `backend/domains/ranking.py` 新增共享函数 `match_themes`。查询和目录采用相同的 NFC 与空白规范化。区分大小写，在独立存储的 themes、genres、tags 中任一精确命中即可入选。有主题时只展示实际命中的筛选词，没有主题时验证评分器所给的证据。没有语义扩展或模型调用。
- `backend/domains/media.py` 的 `Media.to_database_record()` 与 `ml/ingest.py` 的 `--database` 按迁移 0001 输出 media_items 列值。零时长转空，零评分次数保留。元数据和创建者分别导出为对象和列表。保留来源、修订号、原始零时长与未分类关联键，不推断关系或写关联表。原始记录不变，MovieLens 拒绝数据库导出。
- `backend/domains/__init__.py` 暴露 `MODEL_VERSION = "prism-prior-2.1.1"` 供快照记录，v2 items 不加字段。API 团队按[模式说明](schema.md)接入版本和导出结果。当前没有共享契约修改请求。
- `tests/ml/test_compatibility.py` 增加 8 项回归测试，包含从两个真实适配器到公开 recommend 的合成记录、限制条件、证据、版本、导出列、命令行及研究记录隔离。另更新 `docs/ml/schema.md` 和本报告。

## 复现记录

```powershell
git status -sb
git branch --show-current
git fetch --no-tags --no-recurse-submodules origin main:refs/remotes/origin/main feature/recommendation:refs/remotes/origin/feature/recommendation
git fetch --no-write-fetch-head --no-tags --no-recurse-submodules --refmap= origin 6421fb2f34a56ad159f56d0e20e7ab09da38f2af
git show 6421fb2f34a56ad159f56d0e20e7ab09da38f2af:app/migrations/versions/0001_initial.py
$env:Path = "$PWD\ml\.venv\Scripts;$env:Path"
$env:PYTHONDONTWRITEBYTECODE = '1'
python -S -c "import hashlib,subprocess,sys; data=subprocess.check_output([sys.executable,'-S','-m','ml.evaluate']); print(len(data),hashlib.sha256(data).hexdigest())"
git show 6421fb2f34a56ad159f56d0e20e7ab09da38f2af:app/migrations/versions/0001_initial.py | python -S -c "import sys; from backend.domains.catalog import CATALOG; block=sys.stdin.read().split('CREATE TABLE media_items (',1)[1].split('CONSTRAINT',1)[0]; columns={line.split()[0] for line in block.splitlines() if line.strip()}-{'created_at','updated_at'}; assert columns and all(set(item.to_database_record())==columns for item in CATALOG); print(len(columns),'columns match')"
python -S -m unittest discover -s tests/ml -p test_compatibility.py -v
python -S -m unittest discover -s tests/ml -v
python -m pytest -q -p no:cacheprovider tests/ml tests/agent tests/api tests/integration
python scripts/check_scope.py
git diff --cached --check
git diff --cached --stat
git diff --check origin/main...HEAD
```

35 项 ML 测试在禁用 site 加载后通过。完整 Python 套件 466 项和 59 个子测试通过，含既有 Phase 1 契约与跨频道流程。范围检查通过。改动前后本机基准输出均为 4146 字节，SHA-256 均为 `a666007d7cc2f0520a3e1df42e8ecdcb6e8f475cef1e7eb2f11897c9bd90e1a8`。

首次沙箱启动 PowerShell 出现 CreateProcessWithLogonW 错误 3，获准在沙箱外重试。无测试失败。保留既有 Starlette TestClient 关于 httpx 的弃用警告。当前 main 尚无 PostgreSQL 迁移。只读对照 API 已提交的 `6421fb2`，三个合成作品的 24 个导出列名均与 media_items 一致，两个自动时间戳列由数据库生成。没有连接或写入实际数据库。下一步由集成方在迁移环境用合成数据验证插入及快照版本回读。

---

# Phase 2.1 · 统一媒体记录、离线适配与评估

分支 `feature/recommendation` 从 `8c00b14` 干净快进至 `origin/main` 的 `7d3029e`。已确认集成提交在当前历史中。本阶段只推送本功能分支。

## 完成功能与架构

- 冻结并校验 Media，统一四个内部频道的来源键、可选字段、版本和来源快照。v2 仍只公开动漫和电影，演示三部作品与排除行为不变。运行时不导入离线包，没有数据库或训练依赖。
- 提供四个本地适配器、坏行和重复键诊断、同一文件的断点重放。外部字段默认不生成语义文本。MovieLens 仅接受研究电影表，拒绝个人记录，不接入应用目录。
- 将目录、召回、硬约束、评分和重排分开。默认按先验分数排序，可独立选择结构化标签相似度与系列去重。统一语义检索是可选候选来源。保留独立的内容、ALS、稠密检索、在线学习及混合实验，不预设赢家或权重。
- 两个频道各用 20 个合成候选和 4 个合成案例，对固定先验、Jaccard、仅标签消融分别回放 0/1/3/5/10 条可见反馈。检测支持集泄漏、重复输出和越界候选，输出 NDCG@10、Recall@10、覆盖率和空结果率。

## 变更文件

| 目录 | 文件 |
| --- | --- |
| backend/domains/ | `media.py`、`catalog.py`、`ranking.py`、`__init__.py` |
| ml/ | `__init__.py`、`adapters.py`、`ingest.py`、`evaluate.py`、`requirements.txt` |
| tests/ml/ | `test_media.py`、`test_adapters.py`、`test_evaluate.py`、`test_recommend.py` |
| docs/ml/ | `schema.md`、`data_sources.md`、`offline-experiments.md`、`progress.md` |

## 复现与验证

环境为 Windows PowerShell 下的独立 `ml/.venv`，Python 3.13.15。已有环境未带 pip，只有集成测试需安装 API 开发依赖。以下同步命令仅记录开始时的操作，验收测试无需再次快进。

```powershell
git status -sb
git branch --show-current
git fetch --no-tags --no-recurse-submodules origin main:refs/remotes/origin/main feature/recommendation:refs/remotes/origin/feature/recommendation
git merge-base --is-ancestor HEAD origin/main
git merge-base --is-ancestor origin/feature/recommendation origin/main
git merge-base --is-ancestor 7d3029e origin/main
git merge --ff-only origin/main
git merge-base --is-ancestor 7d3029e HEAD
$env:Path = "$PWD\ml\.venv\Scripts;$env:Path"
python -m ensurepip
python -m pip install --disable-pip-version-check -r app/requirements-dev.txt
$env:PYTHONDONTWRITEBYTECODE = '1'
python -S -m unittest discover -s tests/ml -v
python -m pytest -q -p no:cacheprovider tests/agent tests/api tests/integration
python -m pytest -q -p no:cacheprovider tests/ml tests/agent tests/api tests/integration
$first = python -S -m ml.evaluate
$second = python -S -m ml.evaluate
if ($LASTEXITCODE -ne 0 -or !$first -or $first -cne $second) { throw 'Benchmark failed' }
python scripts/check_scope.py
git diff --cached --check
git diff --cached --stat
git diff --check origin/main...HEAD
```

- 禁用 site 加载后 27 项 ML 单测通过，包含原有六步推荐结果与新增本地 CLI 进程测试。助手、API、跨频道集成测试独立运行 431 项通过。合并测试集共 458 项和 54 个子测试通过，包含模拟与本地 domains 引擎。没有运行浏览器或外部模型。
- 两个独立 Python 进程的基准 JSON 完全相同。范围检查通过。实际差异仍由集成负责人复核。
- 异常与警告：首次沙箱启动 PowerShell 出现 CreateProcessWithLogonW 错误 3，获准在沙箱外执行。FastAPI 的 TestClient 引入 Starlette 关于 httpx 的弃用警告，依赖调整交给 API 团队。测试未失败。TMDB 完整条款页面未能访问，未据此推断许可。

## 限制、集成要求与下一步

1. 当前无需改动共享契约。API 继续调用原入口，负责用户身份、已看排除、撤销与去重。系列筛选默认关闭。请集成负责人确认未来多主题规则、来源授权清单和重排时的顺序契约。
2. [内部模式和本地转换命令](schema.md)列出 PostgreSQL 表与 pgvector 接口建议。数据库由 Claude Code 团队负责。断点需调用方验证不可变文件与快照，当前不保存进度，不做数据库写入。
3. [来源台账](data_sources.md)按用途列出权限和未知项。只用合成输入验证格式，未验证全量上游文件、真实相关性和生产性能。无外部数据、模型权重或凭据进入提交。
4. 下一步先做字段和用途审查，冻结用户、时间、候选及反馈预算，再按[实验设计](offline-experiments.md)逐通道比较、逐路消融，验证跨域迁移，在验证集确定权重并独立报告测试结果。本轮没有生成向量、训练 ALS、更新真实用户偏好或部署模型。

---

# Phase 1 · 推荐引擎进展

分支 `feature/recommendation`，起始 HEAD 与 `origin/main` 均为 `3808810`，初始工作区干净。只改动本分支负责的四个目录。未下载数据、读取旧模型、训练或调用外部模型。

## 已完成功能

实现同步入口 `backend.domains.recommend(*, filters, limit, excluded)`。动漫与电影共用筛选、排序和证据生成流程，分别输出 `episodes` 和 `minutes`。已验证排除第二部电影后，同编号的动漫仍可见，撤销排除后电影可重新入选。

## 变更文件

| 路径 | 用途 |
| --- | --- |
| `backend/__init__.py` | 声明本地运行时包 |
| `backend/domains/__init__.py` | 统一入口及参数校验 |
| `backend/domains/catalog.py` | 不可变作品记录和三部合成作品 |
| `backend/domains/ranking.py` | 硬约束、证据、评分、去重与截断 |
| `ml/requirements.txt` | 记录标准库依赖边界 |
| `tests/ml/test_recommend.py` | 契约示例和边界测试 |
| `docs/ml/offline-experiments.md` | 个人反馈与群体历史分离的实验设计 |
| `docs/ml/progress.md` | 交付、复现和集成记录 |

## 集成要求

```python
from backend.domains import recommend

items = recommend(
    filters={"domain": "movie", "themes": ["心理博弈"], "max_minutes": 120},
    limit=10,
    excluded=["movie:demo:2"],
)
```

示例仅返回《倒数第七步》。调用方在每次请求中提供当前排除列表。已看、撤销、快照、幂等与版本管理均归 API 负责。引擎不保留请求状态。

API 应传入频道、字符串主题列表、1 到 50 的整数条数和完整作品键列表。切换频道时保留共享主题，移除旧频道的上限。把返回列表按原顺序写入快照，按快照解析“第二个”。空列表时询问用户愿意放宽哪项条件。

## 架构决策

- 只使用契约示例的三部合成作品。小目录直接扫描，按频道和完整作品键过滤，避免不同来源或频道的同号作品互相影响。上限含边界，有上限时排除未知长度。频道不符的上限、非正整数上限及越界 limit 触发 `ValueError`，调用方应先校验请求。
- 主题列表为空时不限主题，证据为空。否则按精确交集召回，证据只含命中的目录标签，去重后按字典序排列。无结果返回空列表，由调用方决定如何询问放宽条件。
- 默认分数是合成目录中预设的频道内排序值，不代表概率或用户偏好。先过滤再评分，拒绝非有限分数。同一完整键保留最高分，若同键同分则保留首条。按分数降序、完整键升序截断。候选来源和评分函数可以独立替换。

## 验证记录

在仓库根目录使用 PowerShell 与独立的 Python 3.13.15 环境。运行时和测试只需 Python 3.10+ 标准库，依赖清单见 `ml/requirements.txt`。

```powershell
git status -sb
git branch --show-current
git rev-parse --short origin/main
git rev-parse --short HEAD
python -m venv --without-pip ml/.venv
$env:Path = "$PWD\ml\.venv\Scripts;$env:Path"
git fetch --dry-run --no-write-fetch-head --no-tags --no-recurse-submodules --verbose origin main
git fetch --no-write-fetch-head --no-tags --no-recurse-submodules --refmap= origin main
python -m unittest discover -s tests/ml -v
python -S -c "from backend.domains import recommend; print(len(recommend(filters=dict(domain='movie', themes=[]), limit=10, excluded=[])))"
python scripts/check_scope.py
git diff --cached --check
git diff --cached --stat
git ls-remote --heads origin refs/heads/main refs/heads/feature/recommendation
git log --format=%h --name-status origin/main..HEAD
git diff --numstat origin/main...HEAD
git diff --check origin/main...HEAD
git grep -IlE '(BEGIN [A-Z ]*PRIVATE KEY|AKIA[0-9A-Z]{16}|gh[pousr]_[[:alnum:]_]{20,}|[g]ithub_pat_|sk-[[:alnum:]_-]{20,}|(api[_-]?key|password|secret|token)[[:space:]]*[:=]|https?://[^/[:space:]]+@)' HEAD -- backend/ ml/ docs/ml/ tests/ml/
git grep --cached -IlE '(BEGIN [A-Z ]*PRIVATE KEY|AKIA[0-9A-Z]{16}|gh[pousr]_[[:alnum:]_]{20,}|[g]ithub_pat_|sk-[[:alnum:]_-]{20,}|(api[_-]?key|password|secret|token)[[:space:]]*[:=]|https?://[^/[:space:]]+@)' -- backend/ ml/ docs/ml/ tests/ml/
```

- 9 项单元测试通过，包括逐步核对 `contracts/flow.json` 六个状态中的 items。测试直接使用结构化筛选条件和模拟的排除列表，未执行聊天解析、真实 API 或前端联调。
- 关闭 site 加载后导入成功，电影查询返回 2 条。范围检查输出 `Scope OK: feature/recommendation`。范围检查仅作提示，实际差异由集成负责人复核。
- 环境故障记录：沙箱启动 PowerShell 时出现 `CreateProcessWithLogonW` 错误 1920 和 3，涉及初始检查、读取文档、创建环境与首次启动测试。经授权在沙箱外重试成功。没有模块测试失败。为遵守引用边界，先只读检查远端 main 已同步，再以空 refmap 获取 main，不写 FETCH_HEAD 或更新引用。
- 交付复查时重跑上述测试和范围检查，结果一致。用 `docs/ownership.json` 逐项核对提交清单，8 个文件均在授权目录。差异空白检查通过，凭据模式扫描无匹配（退出码 1）。复核内容及文件类型后，未发现私有数据、权重、虚拟环境、字节码或其他生成物进入提交。

暂存区扫描首次将 `--cached` 放在匹配表达式之后，Git 将其解析为版本号并报错。已将选项移至表达式前，按上方命令复查。此错误发生在启动测试之前。

## 已知限制与待确认事项

无需修改现有契约。请集成负责人确认多主题是否沿用“任一命中”，例如输入 `["心理博弈", "太空"]` 时，只有“心理博弈”的作品仍入选，证据仅含该项。若需要全部命中，只需调整内部过滤规则与测试，字段保持兼容。

本轮未验证真实相关性、个性化收益、跨域迁移效果或生产性能。后续个人向量、反馈更新、探索日志均待独立评审。详见[离线实验设计](offline-experiments.md)。

## 建议下一步

1. 集成负责人先复核 Python 入口和多主题语义，再由 API 团队替换模拟引擎，回放六步契约流程，重点验证快照顺序、已看排除、重复反馈和撤销。
2. 反馈去重、撤销与数据授权就绪后，冻结用户划分和候选集。在 1、3、5、10 条可见反馈下分频道比较内容排序、在线更新与 ALS，报告 NDCG@10、Recall@10、覆盖率和置信区间。
3. 先验证跨域主题迁移是否造成负迁移。具备合规的曝光与选择概率记录后，再评估上下文老虎机。
