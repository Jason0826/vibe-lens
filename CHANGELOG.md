# CHANGELOG

> 给人读的版本账。**版本号只有一个权威**：`src/vibe_lens.py` 的 `VERSION`；
> 本文件顶部必须与它一致——`test/self_check.py` 每次都会对账，两处各写一遍会当场红。

## [0.6.16] — 2026-12-09

**目标验收（goals）：判"承诺"那一半，和体检分开两段。** 起因：拿 koi 的 brief 倒推一张验收单，
发现"门禁四条全绿"和"立项时说的全部站点可播"可以是同时成立的——体检仪只量身体，不量承诺。

- `--goals goals/<仓库名>.json` → `out/<仓库名>/goals.json` + 终端摘要；三态 `pass/fail/判不了`；
- 判不了的五种：证据缺失 / 坏 JSON / 取不到指标 / **证据早于 HEAD 提交** / **分母变了**——
  旧代码上的数字、换了口径的数字，都不许冒充这一代的结论；
- `command` 类默认不跑，`--goals-run` 才执行；同一条命令只跑一次；超时/缺命令是判不了，不是失败；
- `manual` 类只把问题原样交回去（人的判断也是判据，机器不替人画钩）；
- 验收单住 `goals/`，带 `repo` 字段；写进被测仓、或套到别的仓上，都直接拒；
- **与 `findings.json` 不合成任何分数**（闸门 49/50：一个量代码，一个量承诺）；
- 首份真实验收单 `goals/koi.json`（按 `koi/docs/koi-brief.md` S1–S6 倒推，补记版）；
  本机实跑：S2/S5 PASS，S1a/S1b/S6b 判不了（证据过期 / 分母 193→293），M5 等人工；
- 断言：`test/goals_check.py` **33 条**（约 5 秒）；牙齿：`mutate_check` 的 `GOALS_MUTATIONS`
  六处判据变异（G1 关掉"过期/漂移→判不了"闸门 / G2 不查新鲜度 / G3 错仓照收 / G4 命令默认执行 /
  G5 把"失去结论"当成没变化 / G6 目标变更被吞），必须全红且红得有名有姓——判据被改坏时自检不许装看不见；
- **两次对账**（`--goals-diff 旧goals.json`）：按 id 进六个桶（恶化 / 失去结论 / 仍然失败 / 修复 /
  仍然判不了 / 一直通过）+ 目标变更单列（新增/移除不混进进展）；**"有结论→没结论"算退化**；
  总数 = 各桶之和 + 目标变更（差一个就拒绝出对比）；口径不同或不同仓的两份产物直接拒比；
  同一棵树重扫就说"同一棵树重扫"，不假装有变化。

## [0.6.15] — 2026-12-08

**二维降噪 v1（候选池 #12 前半）：板块钻取 + 邻接矩阵**。视图不改判据——两种视图都是同一份
`graph.json` 的投影，节点集合不变（钻取只把非邻居调暗，不删节点）。

- **板块钻取**：双击任意文件节点（或 `#drill` 钩子）→ 只看它所在板块 + 直接邻居，右下角面包屑写清
  「板块 X（含直接邻居）：N 个文件（点这里回全仓）」，`Esc`/点空白也能回；
- **邻接矩阵**：顶栏「矩阵」→ 板块 × 板块网格，行=依赖方、列=被依赖方，格子亮=有 import（悬停看条数），
  点一格回图上只看这两个板块；行列就是全部板块，没有"隐藏的板块"；
- **边捆绑暂缓**（写进 design/views-denoise.md）：Cytoscape 的 bezier 没法按模块中心布线，
  自绘 canvas 才做得对；v1 用"聚焦/调暗"替代，边界是不假装做了捆绑；
- 无头验收入口：`#matrix` / `#drill`；自检加 2 条（模板里必须有钻取/矩阵与钩子——拿改动前的模板
  跑同一条检查确认是红的）。

自检 242 → **244 项**。截图三验（矩阵 / 钻取 / 正常）在 koi 页面上过（无红色错误横幅）。


**发布工程第一步：最小 CI + 夹具精确率基线**（#13 前半；后端是单文件分发，design/release.md 不可逆决定 1）。

- `.github/workflows/ci.yml`：Python 3.10 / 3.12 两档——`compileall` + `self_check`；3.12 上再跑**牙齿**
  （7 变异必须全红）；最后对 `testdata/fixture` 扫一遍 + `eval/precision.py --repo fixture`（4/4，离线可复算）。
  **眼线不进 CI**（dart/tsc/semgrep/gitleaks 取决于本机装了什么，进了就是偶发红）。
- `eval/labels/fixture.json`：夹具的 4 条开放发现（2 孤儿 + 1 传递死码 + 1 克隆）标真，带 why/by/at——
  它们本来就是"尺子上的刻度"，标真是为了给精确率一条**不会漂**的基线。
- 分发形态不变：单文件源码树（`git archive` 打包），CI 里不做安装步骤，验的就是"解压即跑"。

局部验证（18:35）：`scan testdata/fixture --out <tmp>/fixture` → `precision --repo fixture --out <tmp>` →
开放发现 4 / 已标 4 / 死码 3/3 / 克隆 1/1 / 退出码 0。自检仍 242 项（只加 CI 与标注，不改判据）。

## [0.6.13] — 2026-12-08

**运行时透视（候选池 #9）落地**：把"测试真的跑过哪些行"叠到图上——**本工具永不执行目标仓代码**，
coverage 由用户跑完测试后提供文件，工具只解析（这不破"只读、零依赖"的边界）。
按 [docs/design/runtime-coverage.md](docs/design/runtime-coverage.md) 实现：

- `--coverage PATH`：只认两种格式——**lcov**（`SF:` / `DA:`）与 **coverage.py 的 XML**（`<class filename=…>`）；
  别的格式直接抛，不静默当 0；
- 图节点带 `runtime` 三态：`hit` / `miss` / `unknown`；没给 coverage 时全 `unknown`，
  `findings.coverage.available=false` 并写"没跑过判不了，不等于死码"；
- `findings.coverage.contradictions`：**静态死码 ∩ 运行时跑过 = 动态入口**，单列；
  修复单里那条会写"运行时跑过（动态入口），别直接删"——把"删了会静默坏一条链路"提前说出来；
- 只收仓内路径（仓外的 `SF:` 忽略），行数按 `DA:` 计（`covered_lines` / `total_lines`）。

实测：夹具（lcov 点亮一个孤儿文件）→ contradictions 正确；koi 没给 coverage → 全 unknown、不写 0%。
自检 236 → **242 项**（6 条：解析成文件+行数 / 节点三态 / 矛盾单列 / 修复单拦删除 / 没给时 unknown /
坏格式必抛）。

## [0.6.12] — 2026-12-08

**时间线与热点（候选池 #8）落地**：把 git 的"改了多少次"叠到结论上，治"AI 原地打转"看不见。
按 [docs/design/timeline-hotspots.md](docs/design/timeline-hotspots.md) 实现：

- `findings.hotspots`：**churn 只数"这个文件被改过几次"**（不看行数——行数会奖励大重构、惩罚小修）；
  热点 = **churn ≥ `HOTSPOT_CHURN_MIN`（10）∩ 挂着严重结论**（死码 / 重复 / 环成员 / 枢纽 / 红线），
  没有结论的同频文件不入选；每条带 `why`（哪类结论），列前 5、其余报数；
- `findings.timeline`：只有 **两次快照** 才说趋势（克隆簇 `from → to`，来自 diff 的 kept/resolved/new）；
  一次快照写"没有基线"并说怎么补，不编"在变好/变差"；非 git 仓写"churn 算不了 + 原因"，不当 0；
- churn 复用扫描里已经跑过的 `git log`（同一份数据，不重跑一次 git）；
- 终端一行：`热点 N 处（churn ≥ 10 且挂着结论）；先看 <文件>（改过 K 次：…）`。

实测 koi（2026-12-08 18:0x，146 文件）：**3 处**——`local_engine.dart` 改过 55 次（挂着重复簇）、
`local_stack.dart` 20 次、`home_page.dart` 10 次。自检 231 → **236 项**（5 条：churn∩结论才入选 /
带 churn 与 why / 单快照说没有基线 / 双快照给真实数字 / 非 git 仓写原因）。

## [0.6.11] — 2026-12-08

**token 级克隆（候选池 #2）落地**：抓"改了名字的复制粘贴"。逐字克隆把它当两段不同代码，
所以这部分坏味道一直是隐形的。按 [docs/design/token-clones.md](docs/design/token-clones.md) 实现：

- 归一化：注释/空行/纯标点照旧跳过，再把**字符串 → `$STR`、数字 → `$NUM`、标识符 → `$ID`**
  （关键字保留）；窗口与归并逻辑与逐字克隆**同一套**（`find_clones(norm=...)` 只换"怎么读一行"）；
- **独立 kind**：`findings.clones_token`，id 前缀 `tok-`；不混进 `clones_human`、不进共变率、
  不进健康摘要的"重复"分量、不进 `diff.clones.grew`、不进修复单——**默认只报数不劝修**；
- 同 span 的逐字重复不再用 token 报第二遍（同一段重复只留一种读法）；
- 生成物簇单列（`clones_token_generated_count`），与本仓既有口径一致；
- 白名单 `labels/token-clone-ignore.json`（或 `--token-ignore PATH`）：每条必须带
  `file/anchor/why/by/at`，**缺署名直接抛**；命中标 `exempt` 并报豁免条数；
- 顺手修一条真 bug：同文件滑窗自己叠自己会被归并成"1 个成员"的簇——`kept < 2` 现在直接丢。

实测 koi（2026-12-08 17:5x，146 文件）：**38 簇**（生成物簇单列；无白名单），最多的是
契约类型 / 运行时端口这类"同形不同名"的结构——正是这个 kind 要暴露的那类。自检 224 → **231 项**
（7 条：改名拷贝抓得到 / 独立 kind / 不进健康分量 / 逐字不重复报 / 每簇 ≥2 成员 / 白名单豁免要理由 /
缺署名必抛）。

## [0.6.10] — 2026-12-08

**修复单（候选池 #7）落地**：把"发现"变成"能照着做的单子"，接通「看见 → 治好」。
按 [docs/design/fix-tickets.md](docs/design/fix-tickets.md) 实现：

- 独立产物 `out/<repo>/tickets.json` + `tickets.md`——**不进 findings 的判定**，那边只留一个指针
  （`_tickets: {count, file}`）；单子是处方，判定仍只有一处；
- 一张单五段：`id`（复用发现的稳定身份）/ `kind` / `where`（文件，克隆与环带行号/成员）/
  `why`（依据 + 证据，死码带"名字还出现在哪"）/ `done`（怎么算完）；
- 每类的 `done` 都按设计稿的表写：死码"接上或删掉"、仅脚本"接进图或把脚本当入口"、
  只被测试"标判不了或删"、克隆按共变率分「真重复该抽」与「长得像别硬抽」、环给最小断点、
  枢纽"认领或拆分"、红线"改方向或写 except"；
- 排序按严重度（红线 > 死码 > 重复 > 环 > 枢纽），**不排跨 kind 总分**（规则 49）；
- 干净仓产出零张单，不硬凑；终端打一行"修复单 N 张（先看：<id>）-> tickets.md"。

实测 koi（2026-12-08 17:28，HEAD `809e746f`）：**10 张**——1 仅脚本引用
（`engine_command.dart`）+ 6 克隆（其中 `local_stack` 3 段共变 50% 写上"真重复该抽"）+
1 文件环（带最小断点）+ 2 枢纽。自检 218 → **224 项**（6 条：独立产物 / 五段齐全 /
where 能回源 / id 对得回身份 / 干净仓零张 / 不混进判定）。

## [0.6.9] — 2026-12-08

**机器接口（候选池 #10）落地**：agent 不用截图、不用读长终端，就能拿到"这仓什么形状、下一步看哪"。
按 [docs/design/machine-interface.md](docs/design/machine-interface.md) 的三条不可逆决定实现：

- `--mcp`：以 MCP 服务器跑在 stdin/stdout（JSON-RPC 一行一条），与设计稿同一份契约；
- 三个只读工具：`vibe_lens_health`（文件数 + 三组健康数字 + 最该看的点 + 眼线状态）/
  `vibe_lens_trace`（关键词 → 命中 + 反向闭包 + 受影响测试）/ `vibe_lens_diff`（身份级差异 + 改动体检）；
- 参数是显式 schema（`repo` 必填，**工具不替调用方猜仓**）；未注册工具 / 缺必填 / 坏 JSON 都有明确错误，
  服务器不退出；工具执行失败回 `isError`，不把异常崩给客户端；
- **扫描的 stdout 全部改道 stderr**：stdout 只许出协议消息（混一个字节就废掉通道）；
- 只读本地：扫描产物落临时目录、读完即删；不写目标仓、不联网**。`--repo` 改成可选（只有 `--mcp` 例外）。

实测（2026-12-08 16:47，koi）：`health` → 146 文件 + 4 项眼线状态；`trace("play")` → 5 命中；
`diff` → 走通改动体检。自检 210 → **218 项**（8 条：握手 / 工具面就是三个入口 / `repo` 必填 schema /
返回机器可读摘要 / 未注册工具报错 / 缺必填报错 / 坏 JSON 只回一条错且不退出 / findings 十个稳定键）。

## [0.6.8] — 2026-12-08

**语法门的结果落盘**。以前 `_gate` 只活在内存里（`findings.json` 里没有这个键）——检查做了，
但报告和下一个 agent 看不到"这次到底跑没跑门"，属于规则 47 说的假安全感。

- 调换顺序：先渲染并写出页面 → 跑 `js_gate` 检这一页 → 结果写进 `findings["_gate"]` → 才落 `findings.json`；
  检的就是发的那一页，不存在"检的和发的不一样"。
- 自检加 1 条断言（`语法门结果落进 findings.json`），并当场把它弄红证明咬得住：把落盘挪回门之前，
  断言报 `<缺 _gate 键>`。
- 自检 209 → **210 项**。

## [0.6.7] — 2026-12-08

**P3 改动体检：这次动了什么**（贴近 code review 的那一半）。`--diff` 以前只答"差了什么"，
答不了"这次碰了哪些枢纽 / 新长死码 / 越没越红线 / 测试动没动"。新增 `change_audit`：

- 用两次快照的 `repo_head` 跑 `git diff --name-only`，把改动分到五类：产品 / 测试 / 包外 / 生成物 / 删除；
- 点名**碰到的枢纽**（扇入 + 文件名）——它是"波及面大"的那类文件，改它最该先看影响面；
- 死码分「新长」（含变严重）与「消掉」（删掉或接上，明细看 diff）；
- 红线：改动是否踩到已声明红线；**没立红线时说"判不了"**，不说"没越"；
- 同一棵树（HEAD 相同）如实说"没有改动可体检"，不编一段。

输出进 `findings.diff.audit`；终端 `print_diff`、对比弹窗、开工单三处渲染同一份 headline
（`diff_story` 之后、逐条名单之前）。自检 199 → **209 项**（6 条：改了哪几个文件 / 点名枢纽 /
分清新长与消掉 / 测试动没动 / 人话标题 / 同一棵树不编）。

**同版顺手补的（工作单 `js-gate-missing-node`）**：`js_gate` 以前在没装 node 的机器上直接抛
`FileNotFoundError`，整次扫描在**写完产物之后**崩掉。现在返回 `{status,fails,reason}`——
`missing` 是"没跑成"，不等于"没有语法错误"，更不是崩溃（原则 11）；候选脸工具
`src/faces/build_faces.py` 同步改判定（以前 `if not gate` 对 dict 恒假，会永远判失败）。
`SCHEMA_VERSION` 6 → 7：旧产物与新产物比会拒比，重扫一次即可。
自检新增 2 条（正常机 `status=ran`、PATH 清空 `status=missing`），并补一条"抓得住坏 JS"的牙齿。

## [0.6.6] — 2026-12-08

**P2 自审：它终于能审自己了**。以前扫自己是"0 个产品文件"（只认 Dart/TS 标记），看到的全是夹具。

- **Python 探测器**（`PyDetector`，pyproject.toml + src-layout）：`import a.b` / `from .mod import x`
  两种写法成边；**入口靠 `if __name__ == "__main__"` 守卫**（Python 没有 main.dart 那种单一约定），
  不靠文件名。`pyproject.toml` 新增，版本用 `dynamic`（**唯一权威仍是 `VERSION`**，不在第二处写一遍）。
- **Python 眼线**：`python -m compileall`（内置、离线）——它**只声称语法**，不冒充类型检查（Python
  没有自带类型检查器，mypy/pyright 要装或联网）。能力清单的"类型/语法"项跟着覆盖 py。
- **自审例外**：边界 6 的只读约束是给**别人的仓**的。`--repo .` 时 out/ · labels/ · rules/ 就是我们
  自己的家，`guard_paths` 只对自己放行（别的仓照旧拒绝，自检有断言钉住）。
- **顺手修三个真问题**（都是自审照出来的）：
  ① `src/faces/build_faces.py` 是模块级代码——import 即执行、还往 out/ 写文件。自扫把它报成孤儿，
     根因是**没有入口声明**；收进 `main()` + 守卫后成为入口，import 也无副作用。
  ② `--repo .` 时 `Path(".").name` 是空串，产物掉进 `out/` 根上（真踩过）；`repo` 现在先 `resolve()`。
  ③ **产物页的占位符只许替换一次**：源码文本自己就可能写着 `__DATA__`（本仓的 `template.html` 就是），
     链式 `.replace` 会把已注入的 JSON 再替换一遍，页面整页空白（`Unexpected identifier 'built'`）。
     改成单次 `re.sub`，并加了一条"源码里写占位符也不炸"的断言。

自审实测（2026-12-08 08:32，`python src/vibe_lens.py --repo .`）：48 个源文件 / 5 个包
（3 个夹具包 25+7+12+2 + 本仓 2 个 py）/ **产品代码（src/）0 死码**；8 孤儿 + 3 传递死码 +
1 仅测试引用 + 4 克隆簇**全在 testdata 夹具里**（故意埋的刻度）。眼线：compileall 0 条。
沙盘页三验（正常 / `#selftest` / `#selftest-health`）在自审仓也过了（`src` 卡片 2 文件 3015 行）。

自检 190 → **199 项**（9 条：py 包识别 / import 成边 / `__main__` 入口 / 孤儿 / 测试目录不算产品 /
compileall 报 file:line / 能力清单覆盖 py / 自审例外只对自己 / 占位符单次替换）。

## [0.6.5] — 2026-12-08

**眼线真的跑起来了（P1 "装了就跑"）**。v0.6.2 只做探测+报缺，这一版接上执行：
装了 gitleaks / semgrep / npm audit 就真跑，结果归一成 `file:line:code` 进同一份 findings。

- **gitleaks**（硬编码密钥）：自带规则、离线可跑，`--redact` 保证**密钥值不进报告**。
  **按源码根扫**（不扫全盘：koi 全盘含 .git 对象 3.7 万文件、>2 分钟，源码根 1 秒）——
  扫了哪几个根写在 detail 里，没扫的地方不假装扫过。
- **semgrep**（逻辑味道 / 危险 API）：它不带规则，本工具**也不联网拉规则**——
  用 `--semgrep-config <规则.yml|目录>` 指；没给就报 installed + 缺什么。
  Windows 上要给它 `PYTHONUTF8=1`（实测 1.188 按 cp936 读规则，中文 message 当场崩）。
- **npm audit**（依赖漏洞）：要联网，**默认不跑**；`--eyes-net` 才跑。没有 lock 文件就报 missing。
- 跑不成与 0 条严格分开：退出码异常 / 没产出报告 / JSON 坏了 → `failed`（能力清单写"跑了但没跑成"），
  绝不冒充"0 条 ok"。`_tool_argv` 处理 Windows 的 `.cmd` 包装（npm 就是 npm.cmd——
  CreateProcess 只认 .exe，不处理会"装了却说找不到"）。

实测（2026-12-08 00:2x，koi / soulbridge）：gitleaks 扫 139 / 37 个源文件 → 各 **0 条**；
semgrep 用一份 eval 临时规则（空 catch，不随包分发）在 koi 上 **26 条**；
soulbridge `npm audit`（--eyes-net）**0 条**；tsc 0 条。koi 全程 16–65 秒（semgrep 冷启动占大头）。

自检 180 → **190 项**（10 条：装了就跑 / 密钥不进报告 / 结果归一 / 跑崩不许当 0 条 /
没给配置 = installed / 没装 = missing / 联网开关）。模板跟着改：眼线名单加 tool 标签
（类型错误 / 疑似密钥 / 规则命中 / 依赖漏洞）、没有行号的不编行号、只列前 12 条并报数。

## [0.6.4] — 2026-12-07

**评测反哺的两处口径修正 + 板块环分档**（P0 收尾）。v0.6.3 的 27 条标注把三处口径问题顶到眼前，
这一版修掉，并且**用新的精确率证明修对了**：

- **脚本的 import 也算引用者**（koi 的 `engine_command.dart` 曾被报「仅测试引用」，
  而 `ui/tool/supervisor_smoke.dart` 真在用）。死码多一档 `script_only`（仅脚本引用）：
  脚本是"活代码的弱证据"（有人/命令行会跑它），单列、不混进 `test_only`；
  `totals` / 沙盘节点状态 / 死码卡 / 健康摘要分量 / 开工单全部跟着多这一档。
- **点名清单不再被同名文件误导**（soulbridge 的 `affect/rules.ts` 被 `src/index.ts` 里 16 条
  `./rules.ts`——**另一个文件**——误配成"这么多人在用"）：`dead_references` 对 import 行做解析校验，
  解析结果不是它就不算点名；字符串/脚本路径里的名字照旧算（那是 import 图的盲区，本该保留）。
- **板块环分档**：`cycle_shape`（一处判据）把环分成「结构性」与「真缠绕」——结构性 = 父子板块
  （父目录同时装内核/杂项与子板块）或**组装根接线**（某方向所有 import 都出自同一个自己
  import ≥3 个板块的文件）。结构性环单列 `rules.structural_cycles`、不进待处理，但**不消失**；
  真缠绕照旧给断点候选。两个文件互引、普通文件只 import 对方一次，都不算结构性（做过反证）。

实测（2026-12-07 23:3x，koi `e76b0ec` / soulbridge `cec8fd0`）：koi 待处理 **12 → 3**（结构性环 11：
父子 6 + 组装根接线 5），死码 `仅脚本 1 / 仅测试 0`；soulbridge 待处理 **5 → 3**（结构性环 2）。
精确率从 6/18、4/9 变成 **koi 7/9（死码 1/1、克隆 4/5、环 0/1、枢纽 2/2）、soulbridge 4/7**——
修口径把一条假发现变成了真发现，也把 10 条噪声从待处理里请了出去。

形状 `SCHEMA_VERSION` 5→6（死码多一档、环多 `structural` 标记；旧产物拒比）。自检 170 → **180 项**；
变异 7/7（含"结构性环不能把真缠绕一起降噪"的反证）。

## [0.6.3] — 2026-12-07

**评测第二半：精确率**（P0 收口）。注入实验量的是召回（埋进去的问题抓到没），这一半量另一半：
**报出来的有几条真的该动手**。新增 `eval/precision.py` + `eval/labels/<仓>.json`：每条开放发现标
「真 / 假 / 判不了」并附依据、署名、时间，按 kind 分开算精确率——四种发现的主张不同，
**不合并总分**（规则 51）；没标注的不算通过，发现没了而标注还在的会被点名（陈旧标注）。

实测（2026-12-07 23:10，koi `e76b0ec` / soulbridge `cec8fd0`）：

- koi 18 条开放发现：死码 0/1 · 克隆 4/5（0.800）· 环 0/10 · 枢纽 2/2 → **真 6 条 / 18**
- soulbridge 9 条：死码 0/1 · 克隆 1/3（0.333）· 环 0/2 · 枢纽 3/3 → **真 4 条 / 9**

数字不好看，但这才是证据。标注逼出三条口径缺口（都记进候选池的"下一件"）：
① side 脚本（`tool/`、`scripts/`）的 import 不算引用者 → `engine_command.dart` 被误报「仅测试引用」
（`ui/tool/supervisor_smoke.dart` 真在用）；② `dead_references` 按文件名找引用、不分目录 →
`affect/rules.ts` 被 16 条 `./rules.ts`（另一个文件）误配；③ 板块环 10 条全是"父板块当杂项桶 /
内核与组装根同住一个目录 / 页面互跳"，不是该拆的缠绕——环这一栏在 koi 上目前是噪声。

产品侧形状一个字节没动（`SCHEMA_VERSION` 仍 5，findings 不变）；标注集在 `eval/labels/`，
不进产物、不进目标仓。自检 157 → **170 项**（13 条：覆盖率、分 kind 精确率、判不了不进分母、
陈旧标注、不合并总分、三种坏标注必须抛），并当场变异两次证明有牙（「判不了」塞进分母 → 红；
已认领的算进清单 → 红）。

## [0.6.2] — 2026-12-07

**能力清单：第三方工具不进包，装了我才用**（用户拍板："如果有成熟的工具，可以不进我的包，做成类似插件
的东西让用户自主选择下载使用；没有这些工具，就报哪些功能缺失就行。"）。

### 新增

- `findings.capabilities`：每个能力一项，`status` 三种——
  **`ran`**（这一轮真跑了）/ **`installed`**（装了但执行还没接）/ **`missing`**（没装，带装法）。
  覆盖：类型错误（dart analyze / tsc）、逻辑味道（semgrep）、硬编码密钥（gitleaks）、
  危险 API（semgrep）、依赖漏洞（npm audit）。
- 探测口径与 `tsc` 一致：**只看本机 PATH 与仓内 node_modules，不联网、不 npx、不自动装**。
  没装就报缺哪块 + 怎么装，绝不留一个"0 条"让人猜成"查过没问题"。
- 终端印一张小表（跑过 / 装了待接 / 没装 + 缺的项与装法）；沙盘右栏新增「能力清单」段
  （绿=已跑、黄=已装待接、灰=没装）；健康摘要备注里点名缺的项数；开工单也带一行。
- 实测：koi（Dart，analyzer 跑过）→ 4 项：跑过 1 / 缺 3；soulbridge（TS，--no-analyze）→
  5 项：已装待接 2（tsc、npm audit）/ 缺 3（semgrep ×2、gitleaks）。

### 说明

- 本轮**只做"探测 + 报缺"，不做"装了就跑"**——执行接入（semgrep/gitleaks/npm audit）是下一刀，
  这样"报的能力"与"真跑的能力"不会混。`installed` 这个状态就是为这条边界设的。

## [0.6.1] — 2026-12-07

**评测第一半 + 产品方向定调**。用户连问四件事（没有 evaluation 怎么信 / 有没有硬编码 /
能不能审自己 / 和 code review 什么区别），其中"要让人信"被定为候选池 P0。

### 新增

- `eval/inject_recall.py`：**注入实验**——把已知问题埋进真仓副本（孤儿/传递死码/文件环/逐字克隆/
  生成物诱饵），跑扫描，逐条断言"该被报出来"。答案是自己埋的，赖不掉。
  首次实测（koi 副本，注入后 145 源文件）：**召回 8/8**——3 孤儿、1 传递死码（带 referenced_by）、
  1 文件环、1 克隆簇、生成物打标 + 单列进 `hubs_generated`（不进人工枢纽）逐项命中。
- README §产品定义 新增「这个项目到底要回答什么」：把用户的三类问题拆成
  **架构（本工具答）/ 逻辑（眼线聚合 + 测试）/ 安全（眼线聚合 + 人）**，并写明三条硬边界
  （不自己造每台仪器、能查≠报得准、建议永不进判定）。
- README §候选池 新增「池序重排」：P0 评测 → P1 多眼聚合（eslint/semgrep/gitleaks/npm audit）→
  P2 自审（Python 探测器）→ P3 改动体检（贴近 code review 的那一半），每条都带"为什么现在"与验收。

### 说明

- 本次**没有动判据**（self_check 153 项不变）；新增的 `eval/` 是慢检查，不进 quick-test。
- 硬编码盘点结论写进 README：逻辑里没有仓库名/盘符，但写死了四类东西（目录约定、阈值、
  生成物判据、语言），全部集中在常量一处、**不可配**——这是评测要暴露的下一层问题。

## [0.6.0] — 2026-12-07

**趋势说成人话**（候选池 6）。`--diff` 早就能给出"已解决 / 新增 / 恶化"的分组，但那还是一堆
分组数字——"这一轮到底发生了什么"要人自己从五个分组里拼。现在每次对比先给一句趋势 + 按严重度
排的几行：

```
对比上次（2026-12-07 00:32，HEAD 未记录）：净恶化：改善 1 处 / 恶化 2 处
  · 死码：新出现 2 个（packages/app/src/main_unused.ts、packages/app/src/orphan2.ts），删掉 1 个
```

### 新增

- `findings.diff.story`：`headline`（一句趋势）+ `lines`（按 **红线 > 死码 > 环 > 枢纽 > 克隆** 排，
  每行带 `kind` / `level` / `text`）+ `counts`（改善/恶化，与 `diff.totals` 对账）。
  点名最多两个 + "等 N 个"（取舍可见）；同一棵树重扫说"没多也没少（和上一次同一棵树）"，
  不给一行空话。终端、沙盘对比徽章、对比弹窗、开工单四处都改成先说这句人话。
- **形状只增不改**：`story` 是 `diff` 里的新键，旧产物照样能比，所以 `SCHEMA_VERSION` 不动（仍是 5）。

### 修

- **产物页的图库不再靠 `../../vendor` 相对路径**：以前只有 `out/<仓库名>/` 这个位置能打开页面，
  `--out` 指到别处（比如临时目录）页面会静默变成一张空白图，只留一条红条
  `cytoscape is not defined`。现在扫描时把 `cytoscape.min.js` 复制到产物目录，页面按同目录引用；
  找不到图库就**抛错**（`ValueError`），不生成一张打不开的页面。这是做趋势演示时用临时 out 目录
  才暴露的——默认路径一路都是好的。

### 工程

- 自检 **146 → 153 项**（趋势 6 条：点名 + 排序 + 扇入变化 + 标题对账 + 同一棵树"没多也没少" +
  变化侧两头都说；图库 1 条：`src="cytoscape.min.js"` 且产物目录里真有它）。

## [0.5.0] — 2026-12-07

**TS 也有第二双眼睛了**（候选池 4 收口第二刀）。图能算"谁引用谁"，算不出"类型对不对"——
Dart 一直有 `dart analyze`，TS 以前只有一行「这个仓没有 Dart 包」，等于没有眼线。

### 新增

- **`tsc --noEmit` 眼线（仓级跑一次）**：tsc 的检查单位是 tsconfig 项目，monorepo 的 tsconfig
  通常在仓根（soulbridge 就是：include 覆盖 `packages/*/src` 与 `packages/*/test`）。每包各跑一遍
  会把整仓检查跑成 N 遍、同一个诊断算 N 次，所以只跑一次；找不到 `tsconfig.json` 时说"没装配置"，
  而不是"没报错"。找 tsc 只看 `node_modules`（**不 npx、不联网**——否则"没装"会被网络错误冒充）。
- **一只眼三种状态，分开说**：`ok`（跑完了，有或没有明细）/ `failed`（超时、退出码异常、node 不可用）/
  `missing`（没装 typescript / 没有 tsconfig）。后两种都不是"没问题"——`analyzer_errors` 带
  `scope` + `tool` + `status` + `detail`，摘要备注、终端、沙盘三处都照这套说。
- **Dart 侧同一套形状**：`dart analyze` 的三种状态也分开了（以前超时和没装挤在同一句话里）。
- **明细带 file/line/code**：`analyzer_findings` 每条形如
  `{"file": "src/index.ts", "line": 1, "col": 14, "code": "TS2322", "message": "Type 'number' is not assignable…", "scope": "/", "tool": "tsc --noEmit"}`。

### 形状变更（`SCHEMA_VERSION` 4 → 5）

- `analyzer_unused` / `analyzer_error` / `analyzer_note` **退场**（三处表示同一件事）
- 改为 `analyzer_off`（显式关掉了）/ `analyzer_ran`（至少一只眼跑完了）/ `analyzer_findings` /
  `analyzer_errors`；`per_package[]` 不再带 `analyzer_error`
- 旧产物（v4）与 v5 **直接拒比**：形状变了，重扫两次再比

### 工程

- 自检 **140 → 146 项**（新增 6 条：没装 tsc 说"没装" / 干净 = ran+0 条 / 类型错误带 file/line/code /
  跑崩 = failed / 超时照实说 / 旧名字退场）。用**假 tsc**（一个小 JS 脚本）造四种状态，
  不依赖网络也不依赖真 typescript；真 tsc 的输出格式另外手工核对过。
- 狗粮：soulbridge `tsc --noEmit` **0 条**（0.3 秒，根 tsconfig include 覆盖两个包的 src 与 test）；
  koi `dart analyze` **0 条**（11.9 秒，全仓扫描）。两边数字与上一版相同。

## [0.4.0] — 2026-12-06

**包外依赖者接线**（候选池 4 收口第一刀）。改一个共享模块，原来答不出"会波及哪些根脚本"——
因为根 `scripts/*.mjs` 不在任何包内，只被报了个数。这一版把它们**接进图**：只当依赖者，
不判它自己的死活。

### 新增

- **包外依赖者进图**（`outside_dependents` 一处口径）：不在任何包内、但沿 import 能走到产品代码的
  源文件，印成节点（`status="outside"`，紫色）与边；它们 import 共享模块时，枢纽扇入、
  反查波及面、图上连线都跟着算上。soulbridge 实测：包外 117 个 → **12 个接进图**（9 个根脚本
  + 3 个 `_scratch` 实验），其中 9 个直接 import `packages/core/src/*`。
- **不判死活**：包外文件没有 import 它是正常的（脚本由命令行点名），所以它们不进
  `orphans` / `transitive_dead` / `test_only`，也不进 `totals.source_files`。
  报告里带 `outside.dead_judged: false` 与"为什么"。
- **反查跟着走**：`--trace` 与沙盘反查都能回答"改 `sqlite.ts` 会碰到 `scripts/book-qa.mjs`"，
  并且把包外依赖者与"包内 tool/bin 脚本"分开报（一个在图上、一个不在图上）。

### 形状变更（`SCHEMA_VERSION` 3 → 4）

- 新增 `findings.outside`：`total` / `connected` / `unconnected` / `dead_judged` / `why`
- graph 节点多一种 `status="outside"`；`search` 索引带 `outside` 数与 `outside_files`
- **`scan_stats.outside_packages(_files)` 退场**（同一个数现在归 `findings.outside` 一处）
- 旧产物（v3）与 v4 **直接拒比**：形状变了，重扫两次再比

### 工程

- 自检 **130 → 140 项**（新增 10 条：包外依赖者进图 / 自成一体只报数 / 脚本的叶子帮手不进图 /
  **图上没有悬空边** / **`files` 清单 = 图上节点** / 边真的接上 / 不判死活且不进包内文件数 /
  反查顺着包外边往上走 / 沙盘与命令行同一份口径 / 摘要备注说清"接了几个"）
- **无头截图抓到一个真 bug**：边指向了不在图里的节点（脚本的叶子帮手），cytoscape 整页崩
  （`Can not create edge … with nonexistent target`）。改成"边只留两端都有节点的"，
  并把它变成常驻断言——这类错误判据全绿、插件语法门也绿，只有真跑一遍页面才看得见。
- 夹具 `fixture-ts` 加三个根脚本：`scripts/inspect.ts`（依赖产品代码 + 一个叶子帮手）、
  `scripts/helper.ts`（叶子，不该进图）、`scripts/loose.mjs`（只依赖 `node:fs`，不该进图）
- 变异看守 7/7（判据核心未动）；koi 数字与上一版逐项相同（2026-12-06 23:46 同树对照：124 文件 /
  待处理 6 / 生成物枢纽扇入 46——**这是 koi 自己的提交带来的漂移**，旧版脚本在同树跑出同样的数）

## [0.3.0] — 2026-12-06

**TS/JS 成为第一门产品级语言**（候选池 4）。加语言不是加判据：死活 / 克隆 / 环 / 规则 /
反查 / 健康摘要全部只吃「文件 + 边」，所以这一版只加了两个**探测器**（一门语言一套读法），
判据一个字节没改——Dart 仓的数字与上一版逐项一致（koi 2026-12-06 13:51 复验：122 文件 /
0 孤儿 / 0 传递死码 / 1 仅测试引用 / 5 人工克隆簇 / 待处理 4 / 生成物枢纽扇入 44，与旧版逐项相同）。

### 新增

- **可插拔语言探测器**（`DETECTORS` 一处声明）：包标记、源码根、测试/脚本目录、入口、
  import 语法、解析、符号名。Dart = `pubspec.yaml` + `lib/` + `package:` 解析；
  TS/JS = `package.json` + `src/`。
- **TS/JS 的读法**：`import … from` / `export … from` / `import type` / `import('x')` /
  `require('x')` 都算边；`./x.js → x.ts`（NodeNext 的真实写法）；`./dir → dir/index.ts`；
  裸包名先认本仓 workspace 包（`@scope/name`，可带子路径），认不到就是外部依赖。
- **入口两条路**：`package.json` 的 `main`/`module`/`exports`/`bin` + `src/index.*` 约定 +
  **根 `scripts` 里按路径点名的脚本**（`node packages/cli/src/cli.ts demo`）——不认最后这条，
  会被报成一堆假孤儿死码。
- **诚实计数**：不在任何包内的源文件（npm 仓根 `scripts/`、`_scratch/` 等）**报出数**
  （`scan_stats.outside_packages` + 摘要备注），不假装扫过；analyzer 没跑时写明原因
  （`analyzer_note`：用户关掉了 / 这个仓没有 Dart 包）。

### 形状变更（`SCHEMA_VERSION` 2 → 3）

- `totals.dart_files` → **`totals.source_files`**（同一字段不能再叫 dart；一件事一个表示）
- 新增 `languages`（这个仓用哪几门语言的探测器读的）、`per_package[].lang`、`analyzer_note`、
  `scan_stats.outside_packages(_files)`
- 因为键名变了，`--diff` 与旧产物（v2）**直接拒比**（口径不同不许硬比）——重扫两次即可比

### 工程

- 自检 **115 → 130 项**（新增 TS 夹具 `testdata/fixture-ts` 15 条：workspace 包名 / 源文件范围 /
  三种相对写法 / 跨包边 / 入口两条路 / 死码三态 / 克隆 / 板块收拢 / 生成物 / 只读审计指纹 /
  健康摘要 / 反查；另加 totals 改名与"多语言仓分区同图"两条）
- 变异看守 7/7（判据核心未动）
- soulbridge 狗粮（2026-12-06 13:48，37 源文件 / 5 板块）：1 个仅测试引用（`affect/rules.ts`）·
  3 个克隆簇（一起改 0）· 2 个板块环 + 1 个枢纽（`types.ts` 扇入 16）· 117 个包外文件未分析（已报数）

## [0.2.0] — 2026-12-05

**打开 3 秒就知道先看哪**：把一份 findings 压成「三个数字 + 最该看的三个点」，
放在沙盘顶部，点一下就落到图上。它不改任何判据口径——只把已经算出来的事实**排个序**。

### 新增

- **`findings.health`**（`health_summary()` 一处算，页面只渲染）：
  - 三个数字：**死码候选**（孤儿 / 传递死码 / 仅测试引用）、**重复簇**（一起改 / 各走各的 / 判不了）、
    **结构待处理**（红线违规 / 环 / 枢纽）。每个数字带 `parts`（总数 = 各分量之和，聚合对账）
    与 `unmeasured`（哪一格根本没测）。
  - 最该看的三个点：按「自己立下的红线被踩 > 以为有保护其实没有 > 死码 > 重复 > 环 > 枢纽」
    排序，每个点带 `title` / `detail` / `focus`（点了能把对应的文件或板块拖到图上）。
    只列三个，但**报出候选几类、舍掉几类**（`candidates` / `shown` / `dropped`）。
  - **判不了就说判不了**：一条红线都没立时结构数字记 `unmeasured: ["redline"]`、
    level=unknown（0 违规不是通过）；analyzer 没跑、共变率算不了、板块没标注、
    规则/认领空转都进 `notes`，不许装成没问题。
- **沙盘顶部「体检摘要」带**：三个数字 + 三个可点的点 + 一行"判不了"备注。
  顶栏原来的四个裸计数（文件 / 可达 / 克隆簇 / 死码）退场，只留规模与只读审计——
  同一件事只留一处表示。新增 `#selftest-health` 交互钩子（点摘要第一个能落图的点），
  与原来的 `#selftest`（点右栏第一个威胁）并存。

### 工程

- 自检 **99 → 115 项**（新增 16 条：三个数字的聚合对账、排序、取舍可见、focus 落点、
  "把红线修好摘要跟着变"、没立红线 / 干净仓的 unknown、页面入口）
- 变异看守 7/7 不变（这一版没有动判据核心：图算法、克隆算法、行号语义一个字节没改）
- 无头截图三验：正常渲染 / `#selftest` 右栏交互 / `#selftest-health` 摘要点交互
- koi 实测（2026-12-05 23:15，HEAD `e4433ac`）：摘要 = 死码 1（仅测试引用）· 重复 5 簇
  （一起改 2 / 各走各的 3）· 结构 3 处（红线 0 / 环 2 / 枢纽 1）；
  三个点 = 空转的认领 A4 → 死码 `engine_command.dart` → 9 行重复 `local_stack.dart`；
  备注 3 条（认领空转、analyzer 没跑、1/17 板块没标注）。

## [0.1.1] — 2026-12-05

第一个**有版本号**的快照。0.1.0 是没有版本号的预发布期（55 个提交，历史见 `git log`）。
这个版本不改判据口径之外的东西，只把已有能力坐实、把"给 agent 的产物"补齐。

### 新增（2026-12-03 起，全部照 koi 开发 agent 的真实反馈做的）

- **生成物打标**：路径含 `/generated/` 或头部 3 行有 `GENERATED` → 生成物。
  枢纽候选默认排除并单列（`rules.hubs_generated`），克隆 `all_generated` 用同一把尺子，
  `findings.generated_files` 给清单。认领生成物枢纽仍然生效（不会退化成"空洞认领"）。
- **前后对比 `--diff 旧findings.json`**：按身份比两次扫描（克隆=内容 id、死码/枢纽=路径、
  环=(kind,成员)、红线=(规则,边)），给「已解决 / 新增 / 变严重 / 程度减轻」。
  为分清「文件被删掉」与「文件被修好」，`findings.files` 进产物、`SCHEMA_VERSION` 1→2；
  形状版本不同或不同仓之间**直接拒比**。`--diff`.clones.grew 就是"克隆零增长"这个指标。
- **共变率 `--history-window N`**：`同时改两处 / 改到任一处`（只读 `git log`）。
  跨文件用提交级、同文件内用行区间（`git log -L`）；样本 0 次 = 无样本、1 次 = 样本太薄，
  都不给 0 分。克隆榜按它排序，建议层跟着改（0% 就说"长得像不等于重复，别硬抽"）。
- **死码点名 `dead_references`**：每个死码候选（孤儿 / 传递死码 / 仅测试引用）列出
  "谁提起过它的名字"——文件名 + 类名，带 `file:line`、`kind`（import / test / name）
  与最近的**测试名转述**；文件自己提到自己不算引用。补的是 import 图的盲区
  （字符串里点名、`find.byType(类名)` 这类"使用"）。

### 早于此版本的既有能力（首个版本一并收录，细节见 README）

结构鸟瞰（板块收拢 + 文件/板块双视图）· 死码四态（孤儿 / 传递死码 / 仅测试引用 / 入口）·
克隆检测（`WIN=8`，带 `id` + `anchor`）· import 环 + 断点候选（真删一遍验收）·
声明式架构规则（红线 / 认领 / 陈旧规则 / 空洞认领）· 语义标注（板块职责，带署名与时间）·
功能反查 `--trace` · 只读审计（扫描前后指纹对比，写目标仓 0 字节）· 项目开工单（可粘贴给 agent）·
沙盘内嵌源码反查 + `#selftest` 交互钩子。

### 工程

- 自检 **97 → 99 项**（新增版本号 semver、CHANGELOG 与 `VERSION` 对账两条）
- 变异看守 7/7（M7 专盯生成物判据是不是真在读头部标记）
- 新增 `LICENSE`（MIT）与 `.gitattributes`（统一 LF，防 Linux/CI 上的 `bad interpreter`）
- 首次推送到 GitHub：`git@github.com:Jason0826/vibe-lens.git`

### 已知边界（不假装没有）

- 只支持 Dart/Flutter 仓（`pubspec.yaml` + `lib/`）；TS/JS 探测在候选池（v1 验收线③的载体）
- 死码点名只扫**本包**（lib + tool + bin + test + integration_test），跨包同名文件不查
- 克隆身份是内容哈希：内容改过的簇会换 id，`--diff` 里会同时出现在"已解决"和"新增"
- 共变率要目标**本身是 git 仓根**才算（`git log` 会往上找到外层仓，那会张冠李戴）
