# state.md — vibe-lens 接手须知

> 最后核对：2026-12-05 23:25 · **v0.2.0**（健康摘要落地；门禁数字都是本机实测，见 §基线）

## 新会话怎么开工（先读这三段，其余按需）

1. **先读 `AGENTS.md`**（steering file：Dev profile / 红先于绿 / 高风险文件 / 定义单点清单）
2. 再读本文件 §现在到哪了 + §下一件；细节不够再翻 `README.md`（产品方向）与 `CHANGELOG.md`（版本账）
3. 手上这条建议先做：**候选池 5 健康摘要**（小、用户立刻有感，见 §下一件）

第一句可以直接粘：

```
读 vibe-lens 的 AGENTS.md 和 docs/state.md，从「候选池 5 健康摘要」开始做。
先写会红的断言再做实现；改完跑 merge-gate（compileall + self_check + mutate_check + koi 回归）。
```

**三条铁律（违反过，代价都记在 AGENTS.md 里）**：

- **目标仓只读**：产物/标注/规则三类写入面都不许落进被测仓，`guard_paths` 一处判定 + 扫描前后指纹对比
- **红先于绿**：新断言必须先被看见 FAIL 一次；判据核心改动必须跑 `mutate_check`（7 变异全红才算有牙）
- **一个表示**：同一件事只留一处表示，引入新表示时旧表示同一次退场

## 现在到哪了

**v0.2.0（2026-12-05）**：**打开 3 秒就知道先看哪**。`findings.health` = 三个数字（死码 / 重复 /
结构，各带分量，总数=分量和）+ 最该看的三个点（红线 > 空转 > 死码 > 重复 > 环 > 枢纽，每个点能点中图）
+ `notes`（判不了的事：没立红线、analyzer 没跑、共变率算不了、板块没标注）。产品侧顶栏换成
「体检摘要」带，原来四个裸计数退场（一件事一个表示）。判据核心一个字节没改（变异 7/7 不变）。
自检 **115 项**（99 → 115）。

**v0.1.1（2026-12-05）**：第一个有版本号的快照，已推 `git@github.com:Jason0826/vibe-lens.git`，
tag `v0.1.1`。

产品侧（池 1 已收口）：结构鸟瞰 + 功能反查 + 语义标注 + 声明式规则 + 板块/文件双视图 +
沙盘内反查（源码内嵌）+ 开工简报 + 按 id 可对齐的产物（schema_version / snapshot / 克隆 anchor / 环断点候选）
+ 生成物打标 + 前后对比 `--diff` + 共变率 + 死码点名。

最近五轮全是**照 koi 开发 agent 的真实反馈改的**（他拿报告真去改代码，四件清单已全清）：

| 提交 | 改了什么 |
|---|---|
| `ceea559` | 克隆带 anchor + 稳定 id；环给最小断点（真删一遍验收）；findings 加 schema_version + snapshot |
| `d8b8039` | 重叠成员归并（滑动窗口平移不再重复报）；span 裁齐到成员行数；认领支持 `guard`；已认领的环不再推断点；环信号加 `relation` |
| `63c8252` | **生成物打标**：`is_generated` 一处判据；枢纽候选默认排除 + `hubs_generated` 单列（认领照样生效）；克隆 `all_generated` 同源；变异 6→7 |
| `1243031` | **前后对比 `--diff`**：按身份比（克隆=内容 id、死码/枢纽=路径、环=(kind,成员)、红线=(规则,边)）；分清「删掉」与「修好」→ `SCHEMA_VERSION` 1→2；**克隆零增长 = `diff.clones.grew == false`** |
| `fa8126f` `d745a02` | **共变率** `--history-window N`：跨文件用提交级、同文件用行区间（`git log -L`）；样本 0/1 次都不给分；建议层跟着证据改 |
| `8469802` | **死码点名 `dead_references`**：谁提起过它的名字，带 `file:line` + kind + 最近那条测试名；文件自己提到自己不算引用 |
| `bcfb4e3` | **v0.1.1**：`VERSION` 一处声明 + `--version`、CHANGELOG（对账断言）、LICENSE(MIT)、`.gitattributes`(LF) |

三件"看起来是问题、被证据推翻"的事，是这套机制的价值所在（别当成没发生）：
生成物不是人工枢纽（A1 认领仍生效）· koi 6 个克隆簇里 4 个是"长得像"不是重复 · 那个黄色候选
`category_browse_page.dart` 有 6 处点名、是活代码。

## 下一件（候选池 5 已落地，剩下的按自己的节奏）

1. **候选池 4 TS 产品级** —— soulbridge 当狗粮，v1 验收线③的载体（最大的一件）
2. 摘要的下一步（**不是承诺，只是想到的两点**）：`--diff` 接进摘要（"比上次多看了什么"）、
   数字点开能跳到右栏对应段落——现在只有"三个点"可点
3. 挂账未做：`dead_references` 只扫本包（跨包同名不查，输出里已写 scope）；**CI 没接**——
   **CI 没接**——`compileall + self_check` 在 Linux 上没实跑过，按"没跑过的不算数"，
   接之前要先在 docker/act 里干跑一次，别往仓库里塞一个没验过的 workflow

## 判据与命令

```powershell
python src/vibe_lens.py --version      # vibe-lens 0.2.0（版本号只在代码里声明一次）
python -m compileall -q src test       # 语法
python test/self_check.py              # 115 项 / 11.7–12.0 秒（含两个真建 git 仓的夹具）
python test/mutate_check.py            # 7 变异必须全红（活的判据看守，约 30–110 秒随负载）
python src/vibe_lens.py --repo ..\koi --no-analyze
python src/vibe_lens.py --repo ..\koi --no-analyze --diff out\koi\findings.json   # 和上一次比
python src/vibe_lens.py --repo ..\koi --no-analyze --history-window 50            # 共变率看多长历史
```

红线：任何新能力**先写断言看见红**再实现；改判据核心要跑变异；改 `src/template.html` 要无头截图双验
（正常 + `#selftest`，新增的摘要带再验一张 `#selftest-health`）。

## 基线（带取数时刻，会漂——**引用前先重扫**）

2026-12-05 23:15 扫 koi（HEAD `e4433ac`）：**118 文件 / 0 孤儿 / 0 传递死码 / 1 仅测试引用
（`engine_command.dart`，名字还出现在 `test/engine_command_check.dart:12`）/
5 人工克隆簇（一起改 2 + 各自演进 3）+ 1 生成物簇 / 生成物文件 2 个 / 17 板块（职责标注 16/17，
未标注 `ui/lib/src/core/runtimes`）/ 结构标识 待处理 3 + 已认领 4 + **空洞认领 1（A4：`koi_client.dart`
扇入已掉到 10 以下）** / verdict **stale** / 2 条红线 0 违规 / 只读审计 258 文件指纹一致 / 沙盘内嵌 1.1 MB**。
扫描耗时 **4.1 秒**（12-03 是 3.0 秒、12-05 22:42 是 16.3 秒：文件数 105→118，`git log -L` 的 200 次
调用随负载与缓存浮动）。**健康摘要（本次新增）**：死码 1 · 重复 5 簇（一起改 2 / 各走各的 3）·
结构 3 处（红线 0 / 环 2 / 枢纽 1）；三个点 = 空转的认领 A4 → `engine_command.dart` 死码 →
`local_stack.dart` 9 行重复（共变 50%）；备注 3 条（认领空转、analyzer 没跑、1/17 板块没标注）。

两个"该谁处理"的活口，新会话可直接接着做（都属于 koi 侧，不是 vibe-lens 的 bug）：

- **空洞认领 A4**：`ui/lib/src/client/koi_client.dart` 已经不是枢纽 → `rules/koi.json` 里那条该回收（或改成别的信号）
- **1 个板块未标注**：`ui/lib/src/core/runtimes` —— 按 AGENTS.md 规矩，写之前先读实现（读到公开契约/类名），带 `--label-by`

12-03 那次是 105 文件 / 待处理 0 / pass，三天变成 118 文件 / 待处理 3 / stale——**koi 另一个会话一直在改**，
别把任何一天的数字当承诺（规则 44 带取数时刻，规则 49 只防退化）。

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
