# Prism
多领域娱乐推荐 Web 应用，当前开放电影与动漫接口。默认前端使用模拟数据，后端使用合成目录、内存会话和规则解析。无需模型 Key 即可联调。

## 开始联调

从仓库根目录，在隔离的 Python 环境中运行以下命令。

```powershell
python -m pip install -r app/requirements-dev.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --log-config app/logging.json
```

另开 PowerShell，在同一目录启动前端，打开 http://127.0.0.1:5173 。

```powershell
npm --prefix frontend ci
$env:VITE_PRISM_API_MODE = "http"
npm --prefix frontend run dev
```

[API 契约](contracts/README.md) · [3B 集成验收、复现步骤及发布限制](docs/phase3b-acceptance.md) · [本机电影目录](docs/agent/local-real-catalog.md)

## Windows 初始化
在 PowerShell 运行下列命令。需要 Git、Python 3.10+ 和该仓库的访问权限。父目录、空格和空的 prism-main 均支持。

~~~powershell
$root = 'C:\Study\Toy project\Prism'
New-Item -ItemType Directory -Force -Path $root | Out-Null
Set-Location -LiteralPath $root -ErrorAction Stop
if (!(Test-Path '.\prism-main\.git')) {
    git clone https://github.com/Seiitsu77/Prism.git prism-main
    if ($LASTEXITCODE -ne 0) { throw 'Clone failed. Check GitHub access and folder contents.' }
}
python .\prism-main\scripts\setup_worktrees.py
~~~

主仓库用于集成。初始化脚本仅创建同级 worktree，不清空目录，不重置已有分支。重复运行可检查已存在的目录。若变更了远程分支，需另行同步。不要把整个 Prism 父目录交给任何开发助手。

| 单独打开的目录 | 分支 | 入口 |
|---|---|---|
| prism-main | main | [集成流程](docs/integration.md) |
| prism-claude | feature/agent-backend | [Claude Code](CLAUDE.md) |
| prism-codex | feature/recommendation | [Codex](AGENTS.md) |
| prism-gemini | feature/frontend | [Gemini](GEMINI.md) |

[第一轮任务与可复制提示词](docs/kickoff.md) · [架构](docs/architecture.md) · [契约](contracts/README.md) · [权限边界](docs/ownership.json)

四个目录是同一仓库的不同工作区。分支隔离不提供安全沙箱，凭据和系统资源仍须分开。禁止复制旧项目数据、权重或密钥。
