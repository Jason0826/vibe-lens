# state.md — vibe-lens 接手须知

> 最后核对：2026-12-10 13:1x · **v0.6.19**（信任面板：查了什么/没查什么/凭什么信/下一步，默认折叠；不给信任分；自检 254 项）

## 新会话怎么开工（先读这三段，其余按需）

1. **先跑 `python test/steering_check.py --brief`** —— 只打印本文件的两节交接；根指令只剩三行命令（见 `AGENTS.md`，2026-12-09 消融实验后）
2. 再读本文件 §现在到哪了 + §下一件；细节不够再翻 `README.md`（产品方向，**§产品定义「这个项目到底要回答什么」是方向层的新定案**，§评测 是"准不准"的口径）与 `CHANGELOG.md`（版本账）
3. 手上这条建议先做：**P1 多眼聚合的"装了就跑"**（见 §下一件 ②；①是标注逼出来的三处口径修正，也可以先做）

第一句可以直接粘：

```
读 vibe-lens 的 AGENTS.md 和 docs/state.md，从「P1 多眼聚合：装了就跑」开始做。
先写会红的断言再做实现；改完跑 merge-gate（compileall + self_check + mutate_check + goals_check + koi 回归）。
```

**三条铁律（违反过，代价都记在 AGENTS.md 里）**：

- **目标仓只读**：产物/标注/规则/验收单四类写入面都不许落进被测仓，`guard_paths` 一处判定 + 扫描前后指纹对比
- **红先于绿**：新断言必须先被看见 FAIL 一次；判据核心改动必须跑 `mutate_check`（7 变异全红才算有牙）
- **一个表示**：同一件事只留一处表示，引入新表示时旧表示同一次退场

## 现在到哪了

**v0.6.18（2026-12-10 11:45）· 信任面板（可观测性 v1）**：`findings.trust` 四段——
① 查了什么（文件/板块/眼线 `1/4` 这种比例）② **没查什么**（逐条点名：眼线没装/缺规则、
没给 coverage、板块未标注、结构性环单列、token 只报数、承诺 N 项判不了）③ 凭什么信（取数时刻 +
HEAD + 只读审计 + 复算命令原文）④ 下一步（修复单前 3 张）。页面顶部折叠一行、`#selftest-trust`
展开；终端四行。**不给信任度百分比**。实测 koi（11:38，HEAD 027efff）：156 文件 / 眼线 1/4 / **8 处判不了**。
自检 248 → **254 项**。

**v0.6.17（2026-12-09 13:45）· 目标验收面板**：沙盘右侧第一栏「▍目标验收」——
通过 / 失败 / 判不了 三个计数 + 每条一行（id + 一句话目标 + 判不了的原因 + 等哪个外部输入），
有对账时底部一行（同一棵树重扫会写出来）。**没有验收单时明说「判不了，不是通过」**，不隐藏。
颜色只在状态上，不给总分/达成率（规则 49/50）。验收结论在扫描前算好、页面只渲染同一份判定；
无头钩子 `#selftest-goals`，出厂双验（正常 + 钩子各一张，无红色错误横幅）。自检 +4 条（254 项）。

**v0.6.16（2026-12-09 12:55）· 目标验收（goals）落地**：`--goals goals/<仓库名>.json` →
`out/<仓库名>/goals.json` + 终端摘要；判的是"当初说的事做到没有"，与 `findings.json`
**不合成任何分数**。三态 `pass/fail/判不了`；判不了的五种：证据缺失 / 坏 JSON / 取不到指标 /
**证据早于 HEAD 提交** / **分母变了**；命令类默认不跑（`--goals-run` 才执行，同一条命令只跑一次，
超时/缺命令是判不了），人工判只把问题原样交回。验收单住 `goals/`、带 `repo` 字段、
写进被测仓或套错仓都直接拒。首份真实验收单 `goals/koi.json`（按 koi brief S1–S6 倒推，补记版）；
本机实跑：S2/S5 PASS，S1a/S1b/S6b 判不了（证据过期 / 分母 193→293），M5 等人工。
自检仍 244 项，新增 `test/goals_check.py` **33 条**（约 5 秒，已进 merge-gate）；
牙齿：`mutate_check` 多一组 `GOALS_MUTATIONS`（G1 关闸门 / G2 不查新鲜度 / G3 错仓照收 /
G4 命令默认执行 / G5 失去结论当没变化 / G6 目标变更被吞），六个必须全红且红得有名有姓。
**两次对账**：`--goals-diff 旧goals.json` 按 id 进六个桶 + 目标变更单列；"有结论→没结论"算退化；
口径不同/不同仓拒比。设计稿：`docs/design/goals.md`。

**v0.6.15（2026-12-08 18:55）· 二维降噪 v1（#12 前半）落地**：**板块钻取**（双击节点 / `#drill` →
只看所在板块 + 直接邻居，面包屑写着"点这里回全仓"）+ **邻接矩阵**（顶栏「矩阵」/ `#matrix` →
板块 × 板块，格子亮=有 import，点一格回图上只看这两个板块）。视图不改判据、节点集合不变。
**边捆绑暂缓**（Cytoscape bezier 没法按模块中心布线，不假装做了）。自检 242 → **244 项**。

**v0.6.14（2026-12-08 18:40）· 最小 CI（#13 前半）落地**：`.github/workflows/ci.yml` 在 3.10/3.12 上跑
`compileall` + 自检；3.12 再跑**牙齿**（7 变异全红）；最后对 `testdata/fixture` 扫一遍 + 
`eval/precision.py --repo fixture`（4/4，离线可复算）。**眼线不进 CI**（取决于本机装了什么）。
夹具标了 4 条真（2 孤儿 + 1 传递死码 + 1 克隆，`eval/labels/fixture.json`），给精确率一条不会漂的基线。
分发仍是单文件（`git archive`），CI 不做安装步骤。自检仍 244 项。

**v0.6.13（2026-12-08 18:20）· 运行时透视（#9）落地**：`--coverage PATH`（lcov 或 coverage.py XML）——
**本工具永不执行目标仓代码**，只解析你跑完测试给的 coverage。图节点带 `runtime` 三态
（`hit|miss|unknown`）；没给就全 unknown 并写"没跑过判不了，不等于死码"；**静态死码 ∩ 跑过 = 动态入口**，
进 `coverage.contradictions` 单列，修复单里写"运行时跑过，别直接删"；坏格式直接抛。自检 236 → **244 项**。

**v0.6.12（2026-12-08 18:10）· 时间线与热点（#8）落地**：`findings.hotspots` = **churn（窗口内该文件被改过几次，
不看行数）≥ 10 ∩ 挂着严重结论**（死码/重复/环成员/枢纽/红线），每条带 `why`、列前 5 其余报数；
`findings.timeline` 只在**两次快照**时说话（克隆簇 from→to），单快照写"没有基线"并说怎么补，
非 git 仓写"churn 算不了 + 原因"。churn 复用扫描那次 git log。实测 koi（18:0x）：3 处——
`local_engine.dart` 改过 55 次（挂重复簇）、`local_stack.dart` 20、`home_page.dart` 10。自检 231 → **236 项**。

**v0.6.11（2026-12-08 17:55）· token 级克隆（#2）落地**：抓"改了名字的复制粘贴"——
字符串 `$STR` / 数字 `$NUM` / 标识符 `$ID`（关键字保留），窗口与归并复用逐字克隆那一套。
**独立 kind**：`findings.clones_token`（前缀 `tok-`），不混进人工簇、不进共变率/健康分量/diff/修复单；
默认**只报数不劝修**；生成物簇单列；白名单 `labels/token-clone-ignore.json`（或 `--token-ignore`）
每条带 file/anchor/why/by/at、缺署名必抛；同 span 的逐字重复不再重复报。顺手修一条真 bug：
同文件滑窗自己叠自己会被归并成"1 个成员"的簇——`kept < 2` 现在直接丢。
实测 koi（17:5x，146 文件）：**38 簇**（生成物簇单列，无白名单）。自检 224 → **231 项**。

**v0.6.10（2026-12-08 17:35）· 修复单（#7）落地**：`out/<repo>/tickets.json` + `tickets.md`——
一张单五段（`id` / `kind` / `where` / `why` / `done`），id 复用发现的稳定身份，`done` 按设计稿的表
分类写（死码"接上或删掉"、克隆按共变率分"该抽/别硬抽"、环给最小断点、枢纽"认领或拆分"、红线"改方向"）。
**独立产物、不进判定**（findings 里只有 `_tickets: {count, file}` 指针）；干净仓产零张单。
实测 koi（17:28，HEAD `809e746f`）：**10 张**（1 仅脚本 + 6 克隆 + 1 文件环 + 2 枢纽）。自检 218 → **224 项**。

**v0.6.9（2026-12-08 17:1x）· 机器接口（#10）落地**：`--mcp` 以 MCP 服务器跑在 stdin/stdout，
三个只读工具 `vibe_lens_health` / `vibe_lens_trace` / `vibe_lens_diff`；参数显式 schema（`repo` 必填）、
未注册工具与坏 JSON 都有明确错误且服务器不退出；**扫描的 stdout 全部改道 stderr**（协议通道混一个字节就废）。
按 [docs/design/machine-interface.md](../docs/design/machine-interface.md) 的三条不可逆决定实现，设计稿已标"已实现"。
自检 210 → **231 项**；实测 koi（16:47）：health 146 文件 / trace("play") 5 命中 / diff 走通改动体检。

**v0.6.8（2026-12-08）· 语法门结果落盘**（另一条工作线收的尾）：`_gate` 从内存进 `findings.json`，
检的就是发出去的那一页；自检 209 → 210 项。

**2026-12-08 15:40 · 设计稿九篇全落**：候选池里凡未实现的都有一篇——[机器接口](../docs/design/machine-interface.md)
（#10）、[修复工作单](../docs/design/fix-tickets.md)（#7）、[发布工程](../docs/design/release.md)（#13）、
[token 级克隆](../docs/design/token-clones.md)（#2）、[时间线与热点](../docs/design/timeline-hotspots.md)（#8）、
[运行时透视](../docs/design/runtime-coverage.md)（#9）、[二维降噪](../docs/design/views-denoise.md)（#12）、
[watch](../docs/design/watch.md)（#11）、[建议层](../docs/design/suggest-layer.md)（#14）。
每篇固定五节（一句话 / 不可逆决定 / 数据形状 / 边界 / 验收线），目录见 `docs/design/README.md`。
**"所有设计"到此有了落点**：已实现的看 README §已承诺 与 §基线，没实现的看 docs/design/。
顺带两处订正：① `js_gate` 的"没装 node 会崩"是**记错的**（实测返回 `missing`）；② `pyproject.toml`
去掉了 build-system 与 py-modules——按发布设计，v1 不分发 pip 包，写了构建配置就等于宣称可装，
可 `template.html` 与图库不随包走。

**v0.6.7（2026-12-08）**：**P3 改动体检**。`--diff` 只答"差了什么"，答不了"这次动了什么"。
新增 `findings.diff.audit`（`change_audit`）：用两次快照的 `repo_head` 跑 `git diff --name-only`，
把改动分五类（产品/测试/包外/生成物/删除）、点名碰到的**枢纽**（扇入）、**新长与消掉的死码**、
**踩没踩红线**（没立红线说"判不了"）、**测试动没动**；同一棵树说"没有改动可体检"。终端 / 对比弹窗 /
开工单三处渲染同一份 headline。自检 199 → **209 项**。

**v0.6.6（2026-12-08）**：**P2 自审**。以前扫自己是"0 个产品文件"，现在有了 Python 探测器
（`pyproject.toml` + src-layout；`__main__` 守卫算入口，不靠文件名）+ `python -m compileall` 眼线
（**只声称语法**，不冒充类型）。自审例外：`--repo .` 时 out/·labels/·rules/ 是自己的家，
`guard_paths` 只对自己放行（别的仓照旧拒绝）。顺手修两个真问题（都是自审照出来的）：
① `build_faces.py` 是模块级代码，import 即执行还写盘 → 收进 `main()` + 守卫；
② `--repo .` 时 `Path(".").name` 为空，产物掉进 `out/` 根 → 先 resolve。
自审数字（08:24）：48 源文件 / 5 包（3 个夹具包 + 本仓 2 个 py）/ **产品代码 0 死码**，
8 孤儿 + 3 传递 + 1 仅测试 + 4 克隆全在 testdata（故意的）。自检 190 → **199 项**。

**v0.6.5（2026-12-08）**：**眼线真的跑起来了**（P1 第二刀）。v0.6.2 只探测+报缺，这一版接执行：
gitleaks（密钥，离线 + `--redact`，**按源码根扫**——全盘含 .git 对象 3.7 万文件、>2 分钟）、
semgrep（`--semgrep-config` 指规则；**不联网拉规则**；Windows 要给 `PYTHONUTF8=1`，否则它按 cp936
读中文规则会崩）、npm audit（`--eyes-net` 才联网，默认不跑）。跑不成（退出码异常 / 没报告 / JSON 坏）
= `failed`，能力清单写"跑了但没跑成"，**绝不冒充 0 条**；`.cmd` 包装（npm）经 `cmd /c` 调。
实测：koi gitleaks 139 文件 **0 条**、semgrep（eval 临时规则：空 catch）**26 条**、
soulbridge npm audit（联网）**0 条**、tsc 0 条。自检 180 → **190 项**；模板加了 tool 标签
（类型错误 / 疑似密钥 / 规则命中 / 依赖漏洞）、没行号不编行号、只列前 12 条并报数。

**v0.6.4（2026-12-07）**：**评测反哺的三处口径修正**。① 脚本（`tool/`/`bin/`/`scripts/`）的 import 也算
引用者，死码多一档 `script_only`（koi 的 `engine_command.dart` 从"仅测试引用"改成"仅脚本引用"——
`ui/tool/supervisor_smoke.dart` 真在用）；② `dead_references` 对 import 行做解析校验，同名不同目录不再
误配（soulbridge `affect/rules.ts` 那 16 条 `./rules.ts` 是另一个文件）；③ `cycle_shape` 把板块环分
「结构性」（父子板块 / 组装根接线）与「真缠绕」，结构性环单列 `rules.structural_cycles`、不进待处理但
不消失；两个文件互引不算结构性（反证过）。实测：koi 待处理 **12 → 3**（结构性环 11：父子 6 + 组装根 5）、
soulbridge **5 → 3**（结构性环 2）；精确率 **koi 6/18 → 7/9、soulbridge 4/9 → 4/7**。
`SCHEMA_VERSION` 5→6；自检 170 → **180 项**；变异 7/7。

**v0.6.3（2026-12-07）**：**评测第二半——精确率**（P0 收口）。注入实验量召回，这一半量"报出来的
有几条真该动手"。`eval/precision.py` + `eval/labels/<仓>.json`：每条**开放**发现一个 verdict
（`true`/`false`/`unclear`）+ `why` + `by` + `at`；按 kind 分开算，**不报总分**（四种主张不同，规则 51）；
没标注的不算通过，发现没了的标注点名陈旧。KOI 18 条全标完：死码 0/1、克隆 4/5（0.800）、环 0/10、
枢纽 2/2 → **真 6/18**；soulbridge 9 条：0/1、1/3（0.333）、0/2、3/3 → **真 4/9**（2026-12-07 23:10，
koi `e76b0ec` / soulbridge `cec8fd0`）。**读数比数字重要**：枢纽是事实（两仓全中）、克隆要看语义
（门面参数表、迁移里的历史 DDL 都不算重复）、**环在 koi 上 10 条全是噪声**（父板块当杂项桶 /
内核与组装根同目录 / 页面互跳）——所以下一件先修环的口径。标注逼出三处口径缺口，都进 §下一件 ①。
产品侧一个字节没改（`SCHEMA_VERSION` 仍 5）；自检 157 → **170 项**，变异两次证有牙。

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

## 下一件（P0–P3 四段都收口了；接下来是挂账与候选池里挑一件）

0. ~~P0 的收尾：三处口径修正~~ **已完成（v0.6.4）**：脚本 import 算引用者（`script_only` 一档）·
   `dead_references` 按解析结果校验同名 import · `cycle_shape` 把板块环分「结构性 / 真缠绕」。
   效果：koi 待处理 12→3、soulbridge 5→3，精确率 7/9 与 4/7。剩下的"环是导航"那条（文件环）
   仍是假发现，要判它得懂 Flutter 路由语义——**故意不做**（判据只吃文件和边，不为一个框架特判）。
1. **P1 多眼聚合**：**两刀都完成了**——v0.6.2 探测+报缺、v0.6.5 装了就跑
   （gitleaks / semgrep / npm audit）。还差 **eslint**（要仓内配置，soulbridge 没有 eslint 配置，
   接了也是 installed 待配置）；**P1 可以算收口**，除非你要我接 eslint。
2. ~~**P2 自审**~~ **已完成（v0.6.6）**：Python 探测器 + compileall 眼线 + 自审例外。
3. ~~**P3 改动体检**~~ **已完成（v0.6.7）**：`findings.diff.audit`——碰了哪些枢纽 / 新长与消掉的
   死码 / 越没越红线 / 测试动没动；同一棵树不编。证据见 §基线「改动体检实测」。
4. 挂账（按该做的顺序）：
   a. ~~`js_gate` 没兜 node 缺失~~ **查过了：早就兜住了**（2026-12-08 15:30 实测：把 PATH 收窄到只剩
      `C:\Windows\System32` 跑 `js_gate`，返回 `status=missing`，不抛异常）。之前那条挂账是记错了。
   b. **testdata 夹具会被自审当成产品代码扫进来**：排除是产品规则，要做就得带"跳过了哪些目录"的报数，
      否则是静默少一块。
   c. `dead_references` 只扫本包；**CI 没接**（要先在 docker/act 干跑一次）。
5. 候选池下一件：**#10 机器接口（v0.6.9）· #7 修复单（v0.6.10）· #2 token 克隆（v0.6.11）· #8 时间线与热点（v0.6.12）· #9 运行时透视（v0.6.13）** 都已完成；九篇设计里还剩
   **#11 watch / #14 建议层**（都明确不排期/远期，#13 只剩「真推到 GitHub 跑一次 CI」，需要你推）。
   候选池里**能落地的都落地了**；#11 与 #14 保持"设计已定、明确不排期"，除非你改主意。
6. **下一件：形状视图（shape）v0.1**——设计稿 `docs/design/shape-view.md`（首稿被独立评审打回，
   已改名/改小：只出 Top-N 体量榜，不做违规）、工作单 `docs/work/shape-view/shape.md`。
   **开工前先做 `emit_artifacts()` 收口**（见下条，否则新增产物会加剧"半套产物"）。
7. 审计遗留（2026-12-10，两个独立审计；止血只修了 3 条）：
   `emit_artifacts()` 收口（先验 template/vendor、统一转义、失败不留半套）· "单文件分发"真实边界
   （只拷一个 `.py` 跑不起来）· 阈值单点（共变 50% 散在 5 处）· `load_labels` 不校验仓身份 ·
   `precision.py` 读 `out/` 而 `out/` 被 gitignore。

## 判据与命令

```powershell
python src/vibe_lens.py --version      # 版本号只在代码里声明一次
python -m compileall -q src test       # 语法
python test/steering_check.py           # 交接/链接/工作单/生成块/体量（--brief 只打印本文件两节）
python test/self_check.py              # 全部断言（条数由测试自己数，不在这里抄）
python test/mutate_check.py            # 变异必须全红（判据的牙齿；耗时随负载，别当承诺）
python src/vibe_lens.py --repo .                          # 自审（产物进 out/vibe-lens/，标注/规则用自己的家）
python src/vibe_lens.py --repo . --diff out\vibe-lens\findings.json   # 自审 + 改动体检（这次动了什么）
python src/vibe_lens.py --mcp                         # 机器接口：MCP over stdio（health / trace / diff 三个只读工具）
python src/vibe_lens.py --repo ..\koi --no-analyze          # Dart：数字以当次输出为准（规则 44）
python src/vibe_lens.py --repo ..\soulbridge --no-analyze   # TS：数字以当次输出为准
python src/vibe_lens.py --repo ..\koi --semgrep-config <规则.yml>   # 眼线：dart analyze + gitleaks + semgrep
python src/vibe_lens.py --repo ..\soulbridge --eyes-net            # 眼线再加 npm audit（联网）
python src/vibe_lens.py --repo ..\soulbridge --trace sqlite # 反查：波及面里带包外脚本
python src/vibe_lens.py --repo ..\koi --no-analyze --diff out\koi\findings.json   # 和上一次比
python src/vibe_lens.py --repo ..\koi --no-analyze --history-window 50            # 共变率看多长历史
python eval/inject_recall.py                                                       # 评测①：koi 副本埋已知问题量召回（慢检查，不进 quick-test）
python eval/precision.py --repo koi                                                # 评测②：按标注集算每个 kind 的精确率；标注没跟上就退出码 1
python eval/precision.py --repo soulbridge --json                                  # 同一件事，给机器看
```

红线：任何新能力**先写断言看见红**再实现；改判据核心要跑变异；改 `src/template.html` 要无头截图双验
（正常 + `#selftest`，摘要带再验一张 `#selftest-health`）；**加语言只许加探测器，不许碰判据**。

## 基线（带取数时刻，会漂——**引用前先重扫**）

2026-12-08 08:30 扫 koi：**142 源文件 / 0 孤儿 / 0 传递死码 / 1 仅脚本引用
（`engine_command.dart`——`ui/tool/supervisor_smoke.dart` 在用）/ 0 仅测试引用 /
6 人工克隆簇（一起改 2 + 各自演进 4）+ 1 生成物簇 / 生成物文件 2 个 / 22 板块（职责标注 16/22）/
结构标识 待处理 **4**（1 文件环 + 3 枢纽 `core/failure.dart` 15、`core/ports/source_runtime.dart` 11、`plugin_loader` 10）+ 已认领 4
+ **结构性环 13 条单列**（父子 6 + 组装根接线 5，`rules.structural_cycles`）
+ **空洞认领 1（A4：`koi_client.dart` 扇入已掉到 10 以下）** / verdict **stale** /
2 条红线 0 违规 / 只读审计 **382 文件指纹** / 包外源文件 **91**：0 个接进图、91 个自成一体 /
沙盘内嵌 1.5 MB**。**健康摘要**：死码 1 · 重复 6 簇（一起改 2 / 各走各的 4）·
结构 4 处（红线 0 / 环 1 / 枢纽 3）。
**眼线基线（2026-12-08 00:2x，本机 gitleaks 8.30.1 + semgrep 1.188.0 + dart/tsc）**：
`--semgrep-config <eval 临时规则>` → **26 条**（空 catch；两次能力项共享同一次运行）；
gitleaks **0 条**（139 个文件）；dart analyze **0 条**；npm audit 不适用（Dart 仓）。

**v0.6.3 → v0.6.4 的差（待处理 12→3、环 10→1、死码 仅测试→仅脚本）是判据改的**（新口径），
不是 koi 改的；12-06 → 12-08 的 124→139 文件那一段来自 koi 自己的提交。

**精确率基线（2026-12-08 08:30，`python eval/precision.py --repo <仓>`）**：koi 11 条开放发现全标完
→ 死码 1/1、克隆 **5/6**、环 0/1、枢纽 3/3（**真 9/11**）；soulbridge 7 条 → 死码 0/1、克隆 1/3、
枢纽 3/3（**真 4/7**）。标注集在 `eval/labels/koi.json`、`eval/labels/soulbridge.json`（键是发现的
稳定身份；每条带 why/by/at）。**引用前重跑**；`precision.py` 在标注没跟上时退出码 1。

**TS 狗粮（2026-12-08 00:30，soulbridge，head `cec8fd0`）**：37 源文件（`packages/{core,cli}/src`）/
**7 板块**（多出 `scripts` 与 `_scratch`：包外依赖者）/ 1 仅测试引用（`packages/core/src/affect/rules.ts`
——只有测试在用，但它是规格的机器可读副本，见标注）/ 3 克隆簇（一起改 0 / 各走各的 1 / 判不了 2）/
**待处理 3**（3 枢纽：`types.ts` 16、`index.ts` 11、`sqlite.ts` 10）+ **结构性环 2 条**（core/src ↔ affect、
core/src ↔ storage，都是父子/内核类型共享）/ 包外 **166**：**12 个接进图**、154 个自成一体 /
只读审计 **263 文件指纹** / `verdict` 未声明（还没立红线）。
**眼线**：tsc **0 条**、gitleaks **0 条**（37 个文件）、npm audit（`--eyes-net`）**0 条**、semgrep 缺规则配置。

**token 克隆实测（2026-12-08 17:5x，`python src/vibe_lens.py --repo ..\koi --no-analyze`）**：
koi **38 簇**（生成物簇单列、无白名单），最多的是"契约类型 / 运行时端口"这种同形不同名的结构；
终端一行 `token 克隆 38 簇（…只报数，不劝修）`。它**不进**健康摘要的"重复"分量（那格仍是人工簇 6）、
不进 diff、不进修复单——这是设计稿写的"先让 kind 站住，再谈进不进威胁清单"。
夹具侧：改名拷贝（alpha/beta）逐字 0 簇、token ≥1 簇；逐字拷贝仓的同一段不会被 token 报第二遍。

**修复单实测（2026-12-08 17:28，`python src/vibe_lens.py --repo ..\koi --no-analyze`）**：
koi 产出 **10 张**——1 仅脚本引用（`engine_command.dart`，带"名字还出现在 test:12"）+ 6 克隆
（`local_stack` 三段共变 50% → "真重复该抽"；`app_shell` 20% → "长得像别硬抽"）+ 1 文件环
（`media_card_route ↔ media_page ↔ search_page ↔ search_route`，带最小断点候选）+ 2 枢纽
（`failure.dart` 15、`ports/source_runtime.dart` 11）。终端一行：`修复单 10 张（先看：…）-> tickets.md`。

**机器接口实测（2026-12-08 16:47，`python src/vibe_lens.py --mcp` 喂三条 JSON-RPC 给 koi）**：
`health` → 146 文件 + 4 项眼线状态（types/smells/secrets/sast）；`trace("play")` → 5 命中、闭包 0；
`diff`（对上 08:27 那份 `out/koi/findings.json`）→ verdict 无变化 + 改动体检 headline（那 51 个文件是
koi 另一个会话在这期间改的，不是本工具的口径变化）。协议面：initialize 回
`serverInfo.name=vibe-lens`；工具超时/参数错都走 JSON-RPC 错误，服务器不退出。

**改动体检实测（2026-12-08 14:30，`python src/vibe_lens.py --repo . --diff out\vibe-lens\findings.json`）**：
上次快照 HEAD `397ba08` → 现在 `de90165`，体检说「动了 6 个文件（产品 1 / 测试 1 / 文档与配置 4）；
测试动了 1 个；没碰到枢纽；红线没立——越没越判不了（不是通过）」。同一次对比里 `diff_story` 说的是
「没多也没少（树变了，但这几项没变）」——**树变了与发现没变是两件事**，以前混成一句"和上一次同一棵树"
（本轮顺手修了，自检有断言）。这是"改动"第一次被产品自己描述出来：不看 diff 内容，只看形状
（碰了谁、长了什么、越没越线）。

**自审基线（2026-12-08 08:24，`python src/vibe_lens.py --repo .`）**：**48 源文件 / 5 个包**——
3 个夹具包（`demo_sick` 25、`fixture_app` 7、`@tsfix/app` 12、`@tsfix/core` 2）+ **本仓 `vibe-lens` 2 个 py
文件**（`src/vibe_lens.py` + `src/faces/build_faces.py`，`test/` 与 `eval/` 分别是测试/脚本目录）。
**产品代码 0 死码**；8 孤儿 + 3 传递死码 + 1 仅测试引用 + 4 克隆簇**全部在 `testdata/` 里**（夹具，
故意埋的刻度）。眼线：`python -m compileall` 0 条。这是"自己审自己"第一次给出可读的数字。

两个"该谁处理"的活口，新会话可直接接着做（都属于 koi 侧，不是 vibe-lens 的 bug）：

- **空洞认领 A4**：`ui/lib/src/client/koi_client.dart` 已经不是枢纽 → `rules/koi.json` 里那条该回收（或改成别的信号）
- **6 个板块未标注**：`ui/lib/src/runtimes/{csp,emby,maccms}`、`ui/lib/src/core/{ports,runtimes}`、
  `ui/lib/src/capabilities/drive-quark` —— 按 AGENTS.md 规矩，写之前先读实现（读到公开契约/类名），带 `--label-by`

12-03 那次是 105 文件 / 待处理 0 / pass，三天变成 118 文件 / 待处理 3 / stale——**koi 另一个会话一直在改**，
别把任何一天的数字当承诺（规则 44 带取数时刻，规则 49 只防退化）。

## 远程仓库（2026-12-04 起）

- `origin` = `git@github.com:Jason0826/vibe-lens.git`（**必须用 SSH 形式**）
- 为什么不用 https：这台机器的 mingit system gitconfig 把 `https://github.com/` 改写成 `gh-proxy.com`
  只读代理——https 推送会推不上去，还会把凭据发给第三方。改成 `git@` 就绕过了
- 推送：`git push`（main 已跟踪 `origin/main`，首次推的是 `d7b9478`，56 个提交）
- 许可 MIT（`LICENSE` 在仓库根）；**本仓库没有 CI**，门禁在本地跑（见下）

## 与 koi 的协作方式

- **反馈记录已收口**：`docs/handoff-to-koi.md`（六轮往返）在 2026-12-08 删除——里面的结论已经落进
  CHANGELOG 与 §现在到哪了，需要原文查 `git log -- docs/handoff-to-koi.md`（文件留在历史里，不在工作区）
- 认领/红线的理由写在 `rules/koi.json`，署名用 `koi-lead（经 koi 开发 agent 判定，小灵代写）`
- **改 koi 代码前先看它能不能编译**（另一边会话常在改，`gates` pre-commit 会拦住）

<!-- BEGIN: tools (generated) sha256=3ddfcd3273e3d7a4638f44a125d8f35ac61bb3b89c4067bf8f439418c8fdf5ec -->
## 工具清单（自动生成）

> 由 `tool/generate-tool-index.mjs` 生成，**别手改**。新增 / 修改 / 移动工具后，在工作区根 `E:\git-workspace\repos` 跑：
> `node tool/generate-tool-index.mjs --write`，再跑 `--check` 对账。
> 契约：工具脚本头部必须有 `@tool name` / `@tool desc` / `@tool when`（可选 `@tool cmd` / `@tool kind`），见 `tool/CONTRACT.md`。
> 临时脚本放工作区根 `_tmp_tool/`（以 `_` 开头的目录不进清单），用完即删。

### 本项目工具（4）

| 类别 | 工具 | 描述 | 何时用 | 命令 |
|---|---|---|---|---|
| 门禁 | `scripts/check-principles-sync.mjs` | 消费者侧对账：调 principles 仓的 sync-principles.mjs --check 本仓（块完好 / 没过期 / 块外无手写规则） | 提交前或 CI 里；确认 AGENTS 核心块与 docs/principles-full.md 没落后于 canonical | `node scripts/check-principles-sync.mjs` |
| 门禁 | `scripts/principles.mjs` | 把现行 47 条工程原则落成可跑的门：init / check / mutate / map / status | 新项目开工（init）；提交前（check）；改检查后证明有牙（mutate）；想知道某条规则靠什么执行（map） | `node scripts/principles.mjs check` |
| 验收 | `eval/precision.py` | 按人工标注算每条发现的精确率（真 / 假 / 判不了） | 想知道"报出来的有几条是真的"，或复核标注集是否还跟得上扫描结果 | `python eval/precision.py --repo koi` |
| 构建 | `src/faces/build_faces.py` | 用同一份体检数据渲染三张候选脸，产物过语法门后落到 out/ | 想对比三种版式，或候选脸要出厂换防时 | `python src/faces/build_faces.py [--data ...] [--out ...]` |

### 共享工具（工作区根 `tool/`，23）

> 共享工具在工作区根运行；相对本项目路径是 `../tool/`。

| 类别 | 工具 | 描述 | 何时用 | 命令 |
|---|---|---|---|---|
| 门禁 | `../tool/check-encodings.ps1` | Fail when a tracked text file starts with a UTF-8 BOM | Before commit, or after a Windows tool wrote files | `powershell -File tool\check-encodings.ps1 -Root <repo>` |
| 门禁 | `../tool/release-precheck.mjs` | 发版前检查依赖版本在 registry 可解析、lock 与 package.json 一致、本包版本未发布 | 打 vX.Y.Z tag 之前（任一红都不许 tag） | `node tool/release-precheck.mjs --dir soulbridge` |
| 门禁 | `../tool/loop.mjs` | 四段循环（shape/build/review/ship）的段位判定、出口校验与 grill 评审包 | 开工前定段；任何"做完了/可以交了"的自述之前；设计需要独立评审时 | `node tool/loop.mjs status` |
| 验收 | `../tool/check-web-token.ps1` | Check restart-web's token helpers on a live host and log | When restart-web starts or stops publishing a token URL | `powershell -File tool/check-web-token.ps1` |
| 探针 | `../tool/capture-window.ps1` | Capture a process main window to PNG | UI evidence capture on Windows | `powershell -File tool\capture-window.ps1 -OutFile x.png -ProcessName koi_ui` |
| 探针 | `../tool/opencode-service-watch.ps1` | Record how the OpenCode background server exits, with exit code and precise time | When the OpenCode service must not disappear silently again | `powershell -File tool/opencode-service-watch.ps1` |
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
| 运维 | `../tool/opencode-service-heartbeat.ps1` | Restart the OpenCode background service when its port stops answering | As the 5-minute scheduled task that keeps remote OpenCode access alive | `powershell -File tool/opencode-service-heartbeat.ps1` |
| 历史 | `../tool/test-watchdog.ps1` | Kill the host once, time how fast the supervisor recovers | After changing the supervisor, to prove recovery really works | `powershell -File tool/test-watchdog.ps1` |
<!-- END: tools -->