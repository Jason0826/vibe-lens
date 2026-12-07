# state.md — vibe-lens 接手须知

> 最后核对：2026-12-07 09:00 · **v0.6.2**（能力清单：第三方工具不进包，装了我才用；没装就报缺哪块）

## 新会话怎么开工（先读这三段，其余按需）

1. **先读 `AGENTS.md`**（steering file：Dev profile / 红先于绿 / 高风险文件 / 定义单点清单）
2. 再读本文件 §现在到哪了 + §下一件；细节不够再翻 `README.md`（产品方向，**§产品定义「这个项目到底要回答什么」是方向层的新定案**）与 `CHANGELOG.md`（版本账）
3. 手上这条建议先做：**P0 评测的第二半——人工标注量精确率**（见 §下一件 ①）

第一句可以直接粘：

```
读 vibe-lens 的 AGENTS.md 和 docs/state.md，从「P0 评测第二半：人工标注精确率」开始做。
先写会红的断言再做实现；改完跑 merge-gate（compileall + self_check + mutate_check + koi 回归）。
```

**三条铁律（违反过，代价都记在 AGENTS.md 里）**：

- **目标仓只读**：产物/标注/规则三类写入面都不许落进被测仓，`guard_paths` 一处判定 + 扫描前后指纹对比
- **红先于绿**：新断言必须先被看见 FAIL 一次；判据核心改动必须跑 `mutate_check`（7 变异全红才算有牙）
- **一个表示**：同一件事只留一处表示，引入新表示时旧表示同一次退场

## 现在到哪了

**v0.6.2（2026-12-07）**：**能力清单——第三方工具不进包，装了我才用**（用户拍板）。`findings.capabilities`
每项一个 status：`ran`（这一轮跑过）/ `installed`（装了但执行没接）/ `missing`（没装，带装法）。
覆盖类型错误（dart analyze / tsc）、逻辑味道（semgrep）、硬编码密钥（gitleaks）、危险 API（semgrep）、
依赖漏洞（npm audit）。探测只看本机 PATH 与仓内 node_modules，**不 npx、不联网、不自动装**。
终端印小表，沙盘右栏新增「能力清单」段，健康摘要点名缺的项数，开工单带一行。
实测：koi 4 项（跑过 1 / 缺 3）、soulbridge 5 项（已装待接 2 / 缺 3）。本轮**只做探测+报缺**，
"装了就跑"是下一刀——`installed` 就是为这条边界设的。自检 153 → **157 项**。

**v0.6.1（2026-12-07）**：**评测第一半 + 产品方向定调**。用户连问四件事（没有 evaluation 怎么信 /
有没有硬编码 / 能不能审自己 / 和 code review 什么区别），"让人信"被定为候选池 **P0**。
已做：`eval/inject_recall.py`——把已知问题埋进**真仓副本**（不是玩具夹具）跑扫描，逐条断言。
koi 副本（注入后 145 源文件）**召回 8/8**：3 孤儿 / 1 传递死码（带 referenced_by）/ 1 文件环 /
1 克隆簇 / 生成物打标 + 单列进 `hubs_generated`（不进人工枢纽）。方向层定案写进 README
§产品定义「这个项目到底要回答什么」：架构归本工具、逻辑归眼线聚合+测试、安全归眼线聚合+人；
三条硬边界（不造每台仪器 / 能查≠报得准 / 建议永不进判定）+ 池序 P0→P1 多眼→P2 自审→P3 改动体检。
判据未动（self_check 153 项不变）。

**v0.6.0（2026-12-07）**：**趋势说成人话**（候选池 6）。`--diff` 早就能给分组数字，但那还是一堆
"已解决 / 新增 / 恶化"——这一轮到底发生了什么要人自己拼。现在先给一句 **`diff.story.headline`**
（如"净恶化：改善 1 处 / 恶化 2 处"）+ 按 **红线 > 死码 > 环 > 枢纽 > 克隆** 排的几行
（点名最多两个 + "等 N 个"；同一棵树重扫说"没多也没少"），终端 / 对比徽章 / 对比弹窗 / 开工单
四处同源；`counts` 与 `diff.totals` 对账（规则 51）。形状只增不改（`story` 是新键，
`SCHEMA_VERSION` 仍 5）。**顺手修了一个真 bug**：产物页图库以前靠 `../../vendor` 相对路径，
`--out` 指到别处页面会静默变成空白图（红条 `cytoscape is not defined`）——现在扫描时把
`cytoscape.min.js` 复制到产物目录、页面按同目录引用，找不到图库直接抛错。自检 146 → **153 项**。

**v0.5.0（2026-12-07）**：**TS 也有第二双眼睛了**。图能算"谁引用谁"，算不出"类型对不对"；Dart 一直有
`dart analyze`，TS 以前只写一句「这个仓没有 Dart 包」。现在补上 **`tsc --noEmit`（仓级一次）**：
tsc 的检查单位是 tsconfig 项目，monorepo 的 tsconfig 通常在仓根（soulbridge 的 include 覆盖
`packages/*/src` 与 `packages/*/test`），每包各跑一遍会重复整仓检查、同一个诊断算 N 次。
一只眼**三种状态分开说**：`ok` / `failed`（超时、退出码异常、node 不可用）/ `missing`（没装 typescript、
没有 tsconfig）——后两种写"没跑成"并给原因，绝不冒充"无警告"。`SCHEMA_VERSION` 4→5：
`analyzer_unused`/`analyzer_error`/`analyzer_note` 三处表示退场，改成 `analyzer_off`/`analyzer_ran`/
`analyzer_findings`/`analyzer_errors`。自检 140 → **146 项**（假 tsc 造四种状态，不依赖真 typescript）。
狗粮：soulbridge tsc **0 条**（0.3 秒）、koi dart analyze **0 条**（11.9 秒）。

**v0.4.0（2026-12-06）**：**包外依赖者接线**（池 4 收口第一刀）。以前包外源文件（npm 仓根 `scripts/*.mjs`）
只报数不进图，于是"改一个共享模块会波及哪些根脚本"答不出来。现在：**沿 import 能走到产品代码的
包外文件进图**（节点 `status="outside"`，紫色），只当依赖者——枢纽扇入、反查波及面、图上连线都跟着算；
它们自己的死活**不判**（脚本由命令行点名，没有 import 它是正常的），也不进 `totals.source_files`。
`findings.outside` 报 total/connected/unconnected + `dead_judged: false` + 原因（`scan_stats.outside_packages`
退场，一处一个表示）；`SCHEMA_VERSION` 3→4（旧产物拒比）。soulbridge 实测：包外 117 → **12 个接进图**
（9 根脚本 + 3 `_scratch`），`--trace sqlite` 的波及面 23 → **33**。自检 130 → **140 项**；koi 同树对照数字逐项相同。

**v0.3.0（2026-12-06）**：**TS/JS 成为第一门产品级语言**（池 4）。加语言不是加判据——死活 / 克隆 /
环 / 规则 / 反查 / 摘要全都只吃「文件 + 边」，所以这一版只加了**语言探测器**（`DETECTORS` 一处声明：
包标记 / 源码根 / 入口 / import 语法 / 解析 / 符号名）。Dart 仓数字与上一版逐项相同（旧版脚本
在同一个 koi 上并跑比对过）。`totals.dart_files` → **`source_files`**、`SCHEMA_VERSION` 2→3
（旧产物直接拒比，重扫两次即可）。诚实项：包外源文件报数未分析、analyzer 没跑要写清原因。
自检 **130 项**（115 → 130，TS 夹具 15 条 + 多语言仓 1 条）。

**v0.2.0（2026-12-05）**：**打开 3 秒就知道先看哪**。`findings.health` = 三个数字（死码 / 重复 /
结构，各带分量，总数=分量和）+ 最该看的三个点（红线 > 空转 > 死码 > 重复 > 环 > 枢纽，每个点能点中图）
+ `notes`（判不了的事：没立红线、analyzer 没跑、共变率算不了、板块没标注）。产品侧顶栏换成
「体检摘要」带，原来四个裸计数退场（一件事一个表示）。判据核心一个字节没改（变异 7/7 不变）。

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

## 下一件（池 4 与池 6 已收口；现在按 2026-12-07 的池序重排走）

1. **P0 评测第二半：人工标注量精确率**（README §候选池「池序重排」）。把 koi/soulbridge 现有
   每条发现（死码 1、克隆 5+3、环 5+2、枢纽 1+3）标「真 / 假 / 判不了」并写依据，
   存成标注集（`eval/labels/<仓>.json`），再给一条命令按标注集算 precision。
   注意：判断要读实现（规则 53），只看文件名不算；判不了的照实标。
2. **P1 多眼聚合**（逻辑/安全）：**第一刀已完成（v0.6.2：能力清单——探测 + 报缺 + 装法，工具不进包）**。
   剩下的是"装了就跑"：把 `eye_result` 从 Dart/TS 扩成注册表（eslint / semgrep / gitleaks / npm audit），
   同口径"找不到就说没装、不联网"；先过 P0 的注入样本（密钥/吞异常/空 catch 三类）。
3. **P2 自审**：给产品自己补 Python 探测器（现在扫自己是 0 个产品文件，看到的全是夹具）。
4. **P3 改动体检**：算 diff 的宏观形状（碰了哪些枢纽 / 新死码 / 越红线 / 碰生成物 / 测试动没动）。
5. 挂账：`dead_references` 只扫本包；**CI 没接**（要先在 docker/act 干跑一次）。

## 判据与命令

```powershell
python src/vibe_lens.py --version      # vibe-lens 0.6.0（版本号只在代码里声明一次）
python -m compileall -q src test       # 语法
python test/self_check.py              # 153 项 / 13–15 秒（含两个真建 git 仓的夹具 + TS 夹具 + 多语言仓夹具 + 假 tsc 夹具）
python test/mutate_check.py            # 7 变异必须全红（活的判据看守，约 30–115 秒随负载）
python src/vibe_lens.py --repo ..\koi --no-analyze          # Dart：124 文件（2026-12-06 23:46）
python src/vibe_lens.py --repo ..\soulbridge --no-analyze   # TS：37 源文件 / 7 板块 / 包外 12 接进图
python src/vibe_lens.py --repo ..\soulbridge --trace sqlite # 反查：波及面里带包外脚本
python src/vibe_lens.py --repo ..\koi --no-analyze --diff out\koi\findings.json   # 和上一次比
python src/vibe_lens.py --repo ..\koi --no-analyze --history-window 50            # 共变率看多长历史
python eval/inject_recall.py                                                       # 评测：在 koi 副本里埋已知问题量召回（慢检查，不进 quick-test）
```

红线：任何新能力**先写断言看见红**再实现；改判据核心要跑变异；改 `src/template.html` 要无头截图双验
（正常 + `#selftest`，摘要带再验一张 `#selftest-health`）；**加语言只许加探测器，不许碰判据**。

## 基线（带取数时刻，会漂——**引用前先重扫**）

2026-12-06 23:46 扫 koi（HEAD `3cfaa74`）：**124 源文件 / 0 孤儿 / 0 传递死码 / 1 仅测试引用
（`engine_command.dart`，名字还出现在 `test/engine_command_check.dart:12`）/
5 人工克隆簇（一起改 2 + 各自演进 3）+ 1 生成物簇 / 生成物文件 2 个 / 17 板块（职责标注 16/17，
未标注 `ui/lib/src/core/runtimes`）/ 结构标识 待处理 6（4 板块环 + 1 文件环 + 1 枢纽
`plugin_loader` 扇入 10）+ 已认领 4 + **空洞认领 1（A4：`koi_client.dart` 扇入已掉到 10 以下）**
/ verdict **stale** / 2 条红线 0 违规 / 只读审计 **359 文件指纹** /
包外源文件 **89**：**0 个接进图**（这些 `.mjs` 不 import Dart，接线口径是"依赖产品代码"）、
89 个自成一体 / 沙盘内嵌 1.1 MB**。扫描耗时约 **19 秒**（12-03 是 3.0 秒、12-05 是 4.1 秒：
随负载与 `git log -L` 缓存浮动）。**独立眼线**：`dart analyze` **0 条**（2026-12-07 00:2x 实测，status ok，
与上一版"unused 警告 0"是同一件事，换了更清楚的说法）。**健康摘要**：死码 1 · 重复 5 簇（一起改 2 / 各走各的 3）·
结构 6 处（红线 0 / 环 5 / 枢纽 1）；三个点 = 空转的认领 A4 → `engine_command.dart` 死码 →
`local_stack.dart` 9 行重复（共变 50%）。
**12-06 13:51 → 23:46 的差（122→124 文件、待处理 4→6、生成物枢纽扇入 44→46）来自 koi 自己的提交**
（另一个会话在改），不是这次改的——同一棵树上用上一版脚本并跑，数字逐项相同。

**TS 狗粮（2026-12-06 23:43，soulbridge，head `8a8b00c`）**：37 源文件（`packages/{core,cli}/src`）/
**7 板块**（多出 `scripts` 与 `_scratch`：包外依赖者）/ 1 仅测试引用（`packages/core/src/affect/rules.ts`
——确实只有测试在用）/ 3 克隆簇（一起改 0）/ 2 个板块环（core/src ↔ affect、core/src ↔ storage）+
**3 个枢纽**（`types.ts` 16、`index.ts` 11、`sqlite.ts` 10——后两个是根脚本把它们顶过 10 的阈值）/
包外 **117**：**12 个接进图**（9 根 `scripts/*.mjs` + 3 `_scratch` 实验）、105 个自成一体 /
`--trace sqlite` 的波及面 23 → **33** 个文件（多出的 10 个是包外脚本，报里单列一行）/
**独立眼线 `tsc --noEmit` 0 条**（仓级一次，0.3 秒，根 tsconfig include 覆盖两个包的 src 与 test）/
`verdict` 未声明（还没立红线）。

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
