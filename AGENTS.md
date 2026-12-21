# Prism development rules
Read README.md, docs/architecture.md, docs/ownership.json, docs/integration.md, contracts/README.md and docs/kickoff.md before editing. Check git status and git branch --show-current. Select your role by branch. On main, coordinate integration only. Stop on an unexpected branch or conflicting user changes.

- Only edit the prefixes assigned to your branch. No changing contracts, shared files, other worktrees, global Git settings or remote refs during development. Use your own dependency file and environment. No merges, force pushes, deployments or credential changes.
- Use synthetic fixtures by default. Never copy legacy data, screenshots, checkpoints, secrets or personal records. No external model calls in normal tests.
- Run your module tests and python scripts/check_scope.py. Document exact commands, failures and pending contract requests in docs/<team>/progress.md. A local scope check is advisory. The integration owner reviews the actual diff.
- Request interface changes via your progress report and PR description. Do not edit another team's code to unblock yourself.

## Codex on feature/recommendation
Own backend/, ml/, tests/ml/ and docs/ml/. Follow the Codex task in docs/kickoff.md. Keep the runtime importable without training dependencies. No HTTP server, user database or UI. Report any unsupported recommendation claim as unverified.
