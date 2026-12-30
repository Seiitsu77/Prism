# Prism Phase 6A · 影评和个人偏好交互预览说明

本预览仅用于 **Phase 6A 本地开发与自动化测试**，采用虚构数据集 `prism-6a-synth-v1`。生产构建通过 `import.meta.env.DEV` 动态导入门控完全剔除，**不会向正式首页、用户流程或 `frontend/dist/` 注入任何新入口、样式或样例正文**。

## 1. 启动命令与本地入口

```powershell
# 在仓库根目录执行（无需后端服务、数据库、模型或环境变量）
npm --prefix frontend run dev -- --host 127.0.0.1
```

- **本地专用入口**：`http://127.0.0.1:5173/?preview=phase6a`
- **默认首页（未改动）**：`http://127.0.0.1:5173/`
- **隔离保障**：
  - 纯 React 内存状态，**不读写 `localStorage` / `sessionStorage`**。
  - **无真实文本录入框、无文件上传、无第三方授权按钮、无 Agent 连接、无 `/api/v2` 运行时请求、无埋点**。
  - 刷新页面或点击右上角「重置预览」即可回到初始状态。

## 2. 逐步点击路径、预期与实际结果

| 步骤 | 操作路径 | 预期结果 | 实测结果 |
| --- | --- | --- | --- |
| 1 | 打开 `?preview=phase6a` | 顶部醒目展示「演示数据，仅本次预览有效」；并列展示 `你刚刚说过`、`观众反馈`、`剧情资料` 三类来源徽章；`localStorage.length === 0`、`sessionStorage.length === 0` | 通过（桌面 `1440×900` 与移动 `390×844`） |
| 2 | 查看 `观众反馈`（R1 · R2） | 收到投递 `2`、去重后有效样本 `1`、忽略重复 `1`；页面**不出现** R1 评论原文（“前半段很慢，但伏笔回收真过瘾”），不宣称口碑共识或推断个人偏好 | 通过（自动化 + 浏览器 DOM 检查） |
| 3 | 点击 `R3`「选择候选作品」→ `返回` / `取消` / `跳过` | 区分 `F1`（2001）与 `F2`（2019）；关闭后焦点自动回归 `R3` 触发按钮 | 通过（Vitest + 焦点断言） |
| 4 | 点击 `R4`「选择候选作品」→ 核对片长 → 按 `Escape` | 区分同年同名 `F3`（2020 · `92 分钟`）与 `F4`（2020 · `109 分钟`）；`Escape` 关闭并把焦点回归 `p6a-open-R4` | 通过（Vitest + Chrome CDP） |
| 5 | 再次打开 `R4` → 点击「确认 F4（109 分钟）」 | 仅确认作品身份为 `F4`，**不会**自动加入 Like 列表或学习偏好 | 通过（已喜欢仍仅 `F1`） |
| 6 | 查看 `R5–R8` 隔离卡片 | `R5` 冲突隔离（不改成 `F2`）、`R6` 商品评价排除、`R7` 未匹配不补造、`R8` 身份可匹配 `F5` 但正文完全不渲染（非 CSS 隐藏） | 通过（DOM 断言） |
| 7 | 在 `R9` 区域先取消勾选「今晚的要求」，再取消「你喜欢的细节」，再重新全选 | 合并示例回复（“原来你喜欢前面埋下的小细节，最后能一一对上呀。今晚咱们就挑开场利落的，好吗？”）**仅在两项同时勾选时出现**；确认前两项生效状态均为「未生效」 | 通过（Vitest） |
| 8 | 独立点击 Like `F2` 与手动筛选 `≤ 110 分钟` → 点击「确认并用于本次会话」→ 点击「撤销」 | 确认后两项派生状态生效；撤销后**仅清除 R9 派生状态**，已有 Like（`F1、F2`）与手动筛选（`≤ 110 分钟`）完整保留 | 通过（Vitest + Chrome CDP） |
| 9 | 在 `R10` 确认剧透默认折叠 → 点击「展开剧透」→ 点击「模拟撤权」 | 展开前 DOM 不含“最后一卷录音来自未来的灯塔”；展开后显示出处「虚构资料馆 · 潮汐档案 · v1」、剧透正文与派生说明；撤权后上述三项全部从 DOM 卸载（非 CSS 隐藏） | 通过（Vitest + Chrome CDP） |
| 10 | 切换 `电影配色`（`#ED9874`/`#E9EEB9`）/`动漫配色`（`#31e5ff`/`#ffc2ee`）、深/浅主题、`English`/`简体中文` | 全部仅内存切换，零存储写入，文案自然可读 | 通过（Chrome CDP） |

## 3. 浏览器实测截图（本地 Mock / Dev）

- [01-desktop-movie-dark-1440x900.png](file:///C:/Users/QingH/.gemini/antigravity/brain/404cd8ff-a465-478f-a9a0-0116aec929fe/phase6a-screenshots/01-desktop-movie-dark-1440x900.png)
- [02-desktop-r4-disambig-1440x900.png](file:///C:/Users/QingH/.gemini/antigravity/brain/404cd8ff-a465-478f-a9a0-0116aec929fe/phase6a-screenshots/02-desktop-r4-disambig-1440x900.png)
- [03-desktop-r10-expanded-1440x900.png](file:///C:/Users/QingH/.gemini/antigravity/brain/404cd8ff-a465-478f-a9a0-0116aec929fe/phase6a-screenshots/03-desktop-r10-expanded-1440x900.png)
- [04-desktop-anime-light-en-1440x900.png](file:///C:/Users/QingH/.gemini/antigravity/brain/404cd8ff-a465-478f-a9a0-0116aec929fe/phase6a-screenshots/04-desktop-anime-light-en-1440x900.png)
- [05-mobile-movie-dark-390x844.png](file:///C:/Users/QingH/.gemini/antigravity/brain/404cd8ff-a465-478f-a9a0-0116aec929fe/phase6a-screenshots/05-mobile-movie-dark-390x844.png)
- [06-mobile-r4-disambig-390x844.png](file:///C:/Users/QingH/.gemini/antigravity/brain/404cd8ff-a465-478f-a9a0-0116aec929fe/phase6a-screenshots/06-mobile-r4-disambig-390x844.png)

> 注：以上截图与结果全部基于合成预览入口，**不代表真实后端、真实评论数据、真实模型能力或线上覆盖率**。Chrome CDP 监听到的两条 `/src/api/*.ts` 请求仅来自 Vite dev 服务器加载入口模块，无任何 `/api/v2` 运行时请求。
