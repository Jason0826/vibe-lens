# state.md — vibe-lens 接手须知

> 最后核对：2026-12-05 21:45（HEAD 见 `git log -1`；已推到 GitHub，版本 **v0.1.1**）
> 新会话第一句：**读 docs/state.md 的接手须知；下一件从 README 候选池挑（4 TS 产品级 / 5 健康摘要）**

## 现在到哪了

产品侧（池 1 已收口）：结构鸟瞰 + 功能反查 + 语义标注 + 声明式规则 + 板块/文件双视图 +
沙盘内反查（源码内嵌）+ 开工简报 + 按 id 可对齐的产物（schema_version / snapshot / 克隆 anchor / 环断点候选）+ 生成物打标。

最近四轮都是**照 koi 开发 agent 的反馈改的**（他是真实用户，拿报告真去改代码）：

| 提交 | 改了什么 |
|---|---|
| `ceea559` | 克隆带 anchor + 稳定 id；环给最小断点（并真的删一遍验收）；findings 加 schema_version + snapshot |
| `77933a3` | 回执落在 `docs/handoff-to-koi.md`（不要放 `out/`，会被重扫覆盖） |
| `d8b8039` | 重叠成员归并（滑动窗口平移不再重复报）；span 裁齐到成员行数；认领支持 `guard`；已认领的环不再推断点；环信号加 `relation` |
| 前一轮 | **生成物打标**：`is_generated` 一处判据（路径 `/generated/` 或头部 3 行 `GENERATED`），枢纽候选默认排除 + `rules.hubs_generated` 单列（认领照样生效，A1 不退化），克隆 `all_generated` 同源，`findings.generated_files` 清单；变异 6→7（M7 摘标记） |
| 本轮 | **前后对比 `--diff`**：按身份比两次扫描（克隆=内容 id、死码/枢纽=路径、环=(kind,成员)、红线=(规则,边)），四类结论：已解决 / 新增 / 变严重 / 程度减轻；为分清「文件被删」与「文件被修好」加了 `findings.files`，`SCHEMA_VERSION` 1→2；**克隆零增长 = `diff.clones.grew == false`**；右栏徽章 + 开工单一行。自检 74→83 |
| 再一轮 | **共变率** `--history-window N`：`同时改两处 / 改到任一处`（只读 git log）。建议层跟着证据改：克隆卡与 agent 问题单按共变率给不同建议（0% 就说"长得像不等于重复，别硬抽"）。三条边界：0 样本 = 无样本（不给 0 分）· 同文件内重复**判不了** · **目标不是 git 仓根就拒算**（`git log` 会往上找到外层仓，自检抓到的真事故）。自检 83→89 |
| 本轮 | **死码点名** `findings.dead_references`：每个死码候选（孤儿 / 传递死码 / 仅测试引用）给一份"谁提起过它的名字"清单——文件名 + 它定义的类名，带 `file:line`、`kind`（import / test / name）与最近的**测试名转述**；每档列 5 条 + 报总数；**文件自己提到自己不算引用**。koi 实测：唯一黄色候选被点名 **6 处**（两个检查脚本 import + 两条测试在用）→ **它不是垃圾，是活代码**。自检 91→97 |

## 下一件（koi 的四轮反馈清单已全清：生成物打标 / `--diff` / 共变率 / 死码点名）

1. **候选池 4 TS 产品级** —— soulbridge 当狗粮，v1 验收线③的载体（最大的一件）
2. **候选池 5 健康摘要** —— 打开 3 秒给三个数字 + 最该看的三个点（最小的一件，可以先做）
3. 挂账未做：`findings.dead_references` 只扫本包（跨包同名文件不查，已在输出里写明 scope）；
   **CI 没接**——`compileall + self_check` 在 Linux 上没实跑过，按"没跑过的不算数"，
   接之前要先在 docker/act 里干跑一次，别往仓库里塞一个没验过的 workflow

## 判据与命令

```powershell
python src/vibe_lens.py --version      # vibe-lens 0.1.1（版本号只在代码里声明一次）
python -m compileall -q src test       # 语法
python test/self_check.py              # 99 项 / 10.0 秒（含两个真建 git 仓的夹具）
python test/mutate_check.py            # 7 变异必须全红（活的判据看守，约 30–90 秒随负载）
python src/vibe_lens.py --repo ..\koi --no-analyze
python src/vibe_lens.py --repo ..\koi --no-analyze --diff out\koi\findings.json   # 和上一次比
python src/vibe_lens.py --repo ..\koi --no-analyze --history-window 50            # 共变率看多长历史
```

红线：任何新能力**先写断言看见红**再实现；改判据核心要跑变异；改 `src/template.html` 要无头截图双验（正常 + `#selftest`）。

## 基线（带取数时刻，会漂）

2026-12-03 22:00 扫 koi（HEAD `888839e`）：**105 文件 / 0 孤儿 / 1 仅测试引用 / 6 人工克隆簇（一起改 1 + 各自演进 4 + 判不了 1）/
1 生成物簇 / 生成物文件 2 个 / 16 板块标注 16-16 / 结构标识 待处理 0 + 已认领 5 + 生成物枢纽 1（`contract_types.dart` 扇入 43）/
2 条红线 0 违规 / 只读审计 230 文件指纹一致 / 死码点名 1 个（`category_browse_page.dart` 6 处）**。
`core/host` 那条环是 koi 自己断的（`888839e` 提交说明："host 契约拆出断环"），不是我放宽口径。
koi 有另一个会话在活跃开发，数字随时会变——引用前先重扫并写时刻（规则 44）。

## 远程仓库（2026-12-04 起）

- `origin` = `git@github.com:Jason0826/vibe-lens.git`（**必须用 SSH 形式**）
- 为什么不用 https：这台机器的 mingit system gitconfig 把 `https://github.com/` 改写成 `gh-proxy.com`
  只读代理——https 推送会推不上去，还会把凭据发给第三方。改成 `git@` 就绕过了
- 推送：`git push`（main 已跟踪 `origin/main`，首次推的是 `d7b9478`，56 个提交）
- 许可 MIT（`LICENSE` 在仓库根）；**本仓库没有 CI**，门禁在本地跑（见下）

## 与 koi 的协作方式

- 反馈在 `docs/handoff-to-koi.md`（第 1 轮 + 第 2 轮），新会话直接读它就知道对家提过什么
- 认领/红线的理由写在 `rules/koi.json`，署名用 `koi-lead（经 koi 开发 agent 判定，小灵代写）`
- **改 koi 代码前先看它能不能编译**（另一边会话常在改，`gates` pre-commit 会拦住）

<!-- BEGIN: tools (generated) sha256=3c7b37ac6c51986c4e1030e288dc3216080463743e8f9116b80b30dfa811b1c8 -->
## 工具清单（自动生成）

> 由 `tool/generate-tool-index.mjs` 生成，**别手改**。新增 / 修改 / 移动工具后，在工作区根 `E:\git-workspace\repos` 跑：
> `node tool/generate-tool-index.mjs --write`，再跑 `--check` 对账。
> 契约：工具脚本头部必须有 `@tool name` / `@tool desc` / `@tool when`（可选 `@tool cmd` / `@tool kind`），见 `tool/CONTRACT.md`。
> 临时脚本放工作区根 `_tmp_tool/`（以 `_` 开头的目录不进清单），用完即删。

### 本项目工具（1）

| 类别 | 工具 | 描述 | 何时用 | 命令 |
|---|---|---|---|---|
| 构建 | `src/faces/build_faces.py` | 用同一份体检数据渲染三张候选脸，产物过语法门后落到 out/ | 想对比三种版式，或候选脸要出厂换防时 | `python src/faces/build_faces.py [--data ...] [--out ...]` |

### 共享工具（工作区根 `tool/`，19）

> 共享工具在工作区根运行；相对本项目路径是 `../tool/`。

| 类别 | 工具 | 描述 | 何时用 | 命令 |
|---|---|---|---|---|
| 门禁 | `../tool/check-encodings.ps1` | Fail when a tracked text file starts with a UTF-8 BOM | Before commit, or after a Windows tool wrote files | `powershell -File tool\check-encodings.ps1 -Root <repo>` |
| 验收 | `../tool/check-web-token.ps1` | Check restart-web's token helpers on a live host and log | When restart-web starts or stops publishing a token URL | `powershell -File tool/check-web-token.ps1` |
| 探针 | `../tool/capture-window.ps1` | Capture a process main window to PNG | UI evidence capture on Windows | `powershell -File tool\capture-window.ps1 -OutFile x.png -ProcessName koi_ui` |
| 部署 | `../tool/cutover-web-host.ps1` | One-shot cutover: orphan web host -> supervised host | When the web host still runs from a deleted or moved install | `powershell -File tool/cutover-web-host.ps1 -Port 3080` |
| 部署 | `../tool/repoint-workspace.ps1` | Move one DSH Workspace record to its real folder | When a session opens the wrong folder for an existing project | `powershell -File tool/repoint-workspace.ps1 -OldPath <path>` |
| 部署 | `../tool/rollback.ps1` | Undo a plugin install: junction, bundle entry, backup | When a plugin install broke the app and must be undone | `powershell -File tool/rollback.ps1` |
| 部署 | `../tool/upgrade-web.ps1` | Upgrade the DSH install that serves dsh web | When a new DSH build must be installed on the serving machine | `powershell -File tool/upgrade-web.ps1 -Installer <exe>` |
| 开发 | `../tool/profile-manifest.ps1` | BOM-safe add/remove of a bundle in a DSH profile manifest | When a profile package.json must change and stay parseable | `powershell -File tool/profile-manifest.ps1 check` |
| 开发 | `../tool/stage-hunks.py` | 只暂存一个文件里指定的几个 hunk | 想把一个文件的改动拆进多个提交 | `python tool/stage-hunks.py <path> 1 3` |
| 开发 | `../tool/generate-tool-index.mjs` | 扫描带 @tool 契约的工具脚本，生成清单并渲染进各项目 docs/state.md | 新增/修改/移动任何工具脚本后；提交前对账 | `node tool/generate-tool-index.mjs --write` |
| 运维 | `../tool/clean-tmp.mjs` | 列出并清理 _tmp_tool/ 里超过 N 小时的临时脚本 | 收尾/提交前；临时脚本用完 | `node tool/clean-tmp.mjs [--apply] [--older-than-hours 24]` |
| 运维 | `../tool/restart-dsh.ps1` | Restart the desktop app with crash detection and retries | When the desktop app must come back up unattended | `powershell -File tool/restart-dsh.ps1 -DelaySeconds 180` |
| 运维 | `../tool/restart-web.ps1` | Restart the web host and publish a verified token URL | After changing host code, when the browser link must keep working | `powershell -File tool/restart-web.ps1 -Port 3080` |
| 运维 | `../tool/start-web-fixed-port.ps1` | Switch the client to the CLI web profile on a fixed port | When the random-port desktop host keeps growing its cookie store | `powershell -File tool/start-web-fixed-port.ps1 -Port 3080` |
| 运维 | `../tool/stop-desktop.ps1` | Stop the desktop client so only one host writes state | After switching to the web profile, to avoid two writers | `powershell -File tool/stop-desktop.ps1` |
| 运维 | `../tool/web-host.cmd` | Launch the bundled dsh web host on the fixed port | Started by the supervisor; never run by hand | `tool/web-host.cmd` |
| 运维 | `../tool/web-host-heartbeat.ps1` | Start the host task again when nothing listens on the port | As the 5-minute scheduled task of last resort | `powershell -File tool/web-host-heartbeat.ps1` |
| 运维 | `../tool/web-host-supervisor.ps1` | Keep exactly one dsh web alive and republish its token URL | The DshWebHost task action, so the host survives a crash | `powershell -File tool/web-host-supervisor.ps1 -Port 3080` |
| 历史 | `../tool/test-watchdog.ps1` | Kill the host once, time how fast the supervisor recovers | After changing the supervisor, to prove recovery really works | `powershell -File tool/test-watchdog.ps1` |
<!-- END: tools -->
