# Prism
多领域娱乐推荐应用 · Phase 0

首版用动漫和电影验证一件事：用户说“换成电影，两小时以内”后，助手记得之前聊的主题，移除动漫集数限制，并能准确处理“第二部看过了”。游戏、剧集和语音留到跨频道流程通过验收之后。当前提交是开发基线，尚未实现业务功能。

## Windows 初始化
在 PowerShell 运行下列命令。需要 Git、Python 3.10+ 和该私有仓库的访问权限。父目录、空格和空的 prism-main 均支持。

~~~powershell
$root = 'C:\Toy Project\Prism'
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
