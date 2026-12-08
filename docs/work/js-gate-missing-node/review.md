# review：js-gate-missing-node

- 评审者：review-1（独立上下文、只读；输入只有 shape.md + 仓库快照 + 命令输出，没有作者自辩）
- 评审时间：2026-12-08 14:29–14:35（Asia/Shanghai）
- 被审快照：HEAD `de90165`（14:30:38 `--amend`）+ 未提交的 `docs/state.md`（14:33，+7 行）。
  功能改动取 `git diff 397ba08 de90165`（与 14:29 我看到的 2 文件工作区 diff 内容一致：57+/7-）。
- 评审期间仓在变：reflog 显示 14:25:54、14:30:38 两次 amend，14:33 起 `docs/state.md` 又出现未提交改动。
  结论对应 14:35 的快照；要评审有意义，定稿前请先冻结。

## 范围对比

**说好要改的**（shape.md:11-25）：`js_gate` 没装 node 时返回「没跑成 + 原因」而不是崩；`findings["_gate"]`
从 list 变成 `{status,fails,reason}`；自审 2 处断言跟着改；`SCHEMA_VERSION` 6→7；新增 2 条断言，
「205 → 207」；复算命令与取数时刻写进 ship.md。

**实际改了**（`git diff --stat 397ba08 de90165`）：

```
 AGENTS.md          |  2 +-
 CHANGELOG.md       |  2 +-
 README.md          |  4 ++--
 docs/state.md      |  4 ++--
 src/vibe_lens.py   | 24 +++++++++++++++++++-----
 test/self_check.py | 40 +++++++++++++++++++++++++++++++++++++++--
```

在范围内：`SCHEMA_VERSION` 6→7（src/vibe_lens.py:484）；`js_gate` 返回 dict + `timeout=60` + 两个
except（:1677-1702）；两处旧断言改写（test/self_check.py:102-104、:1704-1709）；「没装 node」新断言
（:107-125）。

**多改了两处**：
1. `src/vibe_lens.py:2149-2151` 改了 `diff_story` 的标题文案（`same_tree` 为假时不再说「和上一次同一棵树」），
   对应新断言 `test/self_check.py:1776-1779`。shape 只字未提，且 `diff_story` 是"终端 / 徽章 / 弹窗 /
   开工单四处同源"的产品文案（AGENTS.md 定义单点段）。改动本身有理（`:1953` 早就产出 `same_tree`，
   两件事混一句确实违反原则 44），但它是**独立的一件**，不该藏在这次里（应改 7）。
2. `test/self_check.py:127-132` 新增「语法门抓得住坏 JS」断言。shape 没申报，但它是唯一能证明
   "重构后语法门还有牙"的断言（只验 `status="ran"`+空 `fails` 验不出抓错能力），属好改动——
   请补进 shape 的验收（应改 7）。

**少改 / 该改没改**：
- `src/faces/build_faces.py:52-55` —— `js_gate` 的第三个调用方，没跟着改，已被 dict 打破（阻断 B1）。
- `docs/state.md:161` 挂账 a 还在说「会 traceback」，没销账（应改 4）。
- `test/self_check.py:1608-1609` 注释还在说「机器上没 node 时 js_gate 会崩」（应改 5）。
- `ship.md` 不存在，先红输出也没有落盘（阻断 B2）。
- `CHANGELOG.md` / README 都没有本次形状变更（`_gate` list→dict、6→7）的条目（应改 6）。

**`src/vibe_lens.py`、`test/self_check.py`、`docs/work/` 之外的改动，单独点名**（4 个文件）：
- `AGENTS.md:13`：quick-test 条数 206→**209**、改动体检 7→8 项。
- `README.md:385`（v0.6.7 行「自检 199 → 209 项」）、`README.md:393`（命令块「209 项断言」）。
- `docs/state.md:27`、`:171`：同上计数；另有未提交的 `:224-230` 新增「改动体检实测」一段，把本次
  `diff_story` 修复写进了实测备注。
- `CHANGELOG.md:18`：「自检 199 → 209 项（6 条…）」。
方向对（仓库规则③要求改扫描输出同步文档），但四处都只同步了**计数**，没有一处记录这次真正的形状变更。

## 客观项

命令与输出（2026-12-08 14:31–14:33，本机；当时机器有负载）：

```
cd E:\git-workspace\repos\vibe-lens
python test/self_check.py          # exit 0；^PASS 行 209，^FAIL 行 0
                                   # 末行 "SELF-CHECK PASS：全部断言通过"；耗时 59.4s
python -m compileall -q src test   # exit 0
```

- 断言条数**对不上 shape**：静态 `^\s*check\(` 计数 `397ba08` 203 → `de90165` 206（+3）；循环里还会
  生成 3 条，所以运行时 = 静态 + 3：基线 `397ba08` 是 203+3=**206**（与它自己的 AGENTS.md:13、
  README:393 写的 206 一致），现在 206+3=**209**。即**新增 3 条，不是 2 条**，总数是 **206 → 209**，
  不是「205 → 207」。shape.md:24 两端都错。
- 差的 2 条是哪来的：① `test/self_check.py:127-132`「抓得住坏 JS」（shape 未申报）；②
  `test/self_check.py:1776-1779`「树变了标题」（对应范围外的 `diff_story` 改动）。另外 shape 的 205 与
  提交说明里的「199 → 205」一字不差，而实测/文档基线是 206 —— 那个 205 像是抄提交说明，不是跑出来的
  （原则 44 要求每个数字带复算命令与时刻，shape 里没有）。
- 先红：作者的「修前 3 条 FAIL（含 THREW FileNotFoundError）」**无法复核**——没有 ship.md、没有日志。
  我能独立复现"崩"这一半：取 `397ba08` 的源码 exec 后清空 PATH 调用 `js_gate(src/template.html)`，输出
  `OLD js_gate THREW FileNotFoundError : [WinError 2] 系统找不到指定的文件。`；但按**当前**测试文件对
  旧实现推导，会红 5 条（:102 形状、:123 THREW、:130 坏 JS 形状、:1704 占位符、:1776 文案），"3 条"
  只在测试分步添加的中间态成立。声称与产物对不上，按客观项不符记（见 B2）。
- 未跑：`test/mutate_check.py`（约 105–215 秒，超出本次只读评审范围）。`src/vibe_lens.py` 属
  high-risk，改它按 AGENTS 要先跑变异验证，请作者自证（待问 5）。

## 阻断

**B1 `src/faces/build_faces.py:52-55` 被这次签名变更打破，且是静默错结论。**
`gate = vibe_lens.js_gate(dest)` 现在拿到 dict；`:53` 对 dict 做 `'; '.join(gate)` 得到的是键名
（`status; fails; reason`），`if not gate` 永远为假 → 即使三张脸语法全对，也打印
`FAIL status; fails; reason` 并 `return 1`。产物照写、退出码恒 1、报错内容无意义。
修法：改成读 `gate["status"]` / `gate["fails"]`，FAIL 时把 `reason` 打出来；并补一条覆盖第三调用方的
自检（或实跑一次 `python src/faces/build_faces.py`）。影响面判断错在 shape.md:17「不读它的地方
（确认过）：src/template.html、eval/*.py」——漏了直接调用方（`git grep js_gate` 只有两处：
`src/vibe_lens.py:2899`、`src/faces/build_faces.py:52`）。旁证：`docs/state.md:273` 把 build_faces
登记为工具，契约是「产物过语法门后落到 out/」。

**B2 验收判据 1 与 3 的证据不存在，且改动已 amend 进提交。**
`docs/work/js-gate-missing-node/` 只有 shape.md（14:25，1625 字节）：没有 ship.md（判据 3 要求复算命令
与取数时刻），没有先红输出（判据 1 要求贴出）。而改动 14:30:38 已 `--amend` 进 HEAD `de90165`，
提交说明仍写「自检 199 → 205 项（6 条…）」，正文既没有 `js_gate` 也没有 `SCHEMA_VERSION` 6→7。
按仓库「写测试的红先于绿」第 1 条（贴不出 FAIL 输出的测试不许合入）与 loop「交之前 `check --claim`
必须到 DONE」，这条不补不能算交付。条件：补 ship.md（含 `python test/self_check.py` 的复算命令、
14:31 时刻、209/0/exit 0、先红输出），并在提交说明/CHANGELOG 补一条形状变更。

## 应改

1. **`src/vibe_lens.py:1699-1701`：把 node 自己跑崩当成页面语法错误。** 退出码非 0 一律进 `fails`，
   最终 `status="ran"`。仓库自己的口径是「跑崩 = failed，绝不当成 0 条」（`test/self_check.py:1599`
   正守着这条）。建议：`node --check` 的语法错误退出码是 1，其它退出码或无诊断 → `status="failed"`
   + reason。这与"没装 node"是同一类问题（原则 11/14）。
2. **`src/vibe_lens.py:1693-1698`：catch 面窄。** 只接 `FileNotFoundError` / `TimeoutExpired`，不接
   `OSError` / `PermissionError`；同文件其它 subprocess 点都接 OSError（`:1978`、`:2222`、`:2244`、
   `:2267`）。node 在 PATH 里但不可执行（权限、坏二进制）仍会崩 —— "不崩"只修了一半。
3. **`_gate` 没有出口，需求只落地一半。** `git grep _gate` 在 `src/template.html` 与
   `src/faces/face_*.html` 零命中，CLI 也不打印（`src/vibe_lens.py` 里只有 :484、:1677、:2899 三处）。
   用户打开产物页仍然看不到"语法门没跑成"，而 shape.md:11 的动机正是"用户拿到一堆文件却没有结论"。
   要么在页面/终端给一行（status + reason），要么在 shape 里明确登记"只进 findings.json、不上脸"
   （原则 5/18）。
4. **`docs/state.md:161`：挂账 a 未销账**（仍写「`js_gate` 没兜 node 缺失…会 traceback」），现状权威
   文档与代码冲突（规则 27）。应像 150-159 那样划掉并写已完成。
5. **`test/self_check.py:1608-1609`：同一句过时注释**（「机器上没 node 时 js_gate 会崩，记在 state
   挂账里」）。注释里的事实判断现在为假。
6. **`CHANGELOG.md:18` / `README.md:385`：对账不成立。** 「自检 199 → 209 项（6 条…）」——分项只列了
   P3 的 6 条，实际 +10；正文完全没有 `js_gate` 修复与 `SCHEMA_VERSION` 6→7。读者从版本账上根本
   不知道形状变了（README 其它版本行都写了形状变更）。请把这次补成 bullet，并让分项数与 209 对上。
7. **范围外的 `diff_story` 改动（`src/vibe_lens.py:2149-2151` + `test/self_check.py:1776-1779`）
   未申报。** 请补进 shape 的影响面与验收判据（或拆出单独一版）。同时把「抓得住坏 JS」断言补进
   验收判据 2 的分项。

## 待问

1. **`SCHEMA_VERSION` 6→7 是否必要？** 本仓先例（`src/vibe_lens.py:2342`、README:378）：「不进 diff 的
   派生视图（`story`）不改版本，旧产物照样能比」。`_gate` 也不进 `diff_findings` 的五类身份比较
   （见 :1878-1881 只比版本号），bump 的唯一效果是所有用户的旧产物被白拒一次。shape.md:18 已声明
   "属预期"，但需要一句依据；若保留，请在 CHANGELOG 里把这笔成本写明。
2. **60 秒的依据是什么？** 无注释、无出处；仓库同类上限都是具名常量（`TS_ANALYZE_TIMEOUT = 120`
   :1337、`EYE_TIMEOUT = 300` :1520），这里内联 60（:1692、:1698），而且它是"每块 60 秒"——N 个
   script 块没有整门预算（原则 15）。`node --check` 单块正常是毫秒级，60 约是千倍余量（估算，未单独
   计时；要当数字用请作者补一次实测）。请给依据，或改成常量 + 整门预算。
3. **`shutil.which` 预检要不要做？** 我认为不必需（try/except 没有 TOCTOU），真正该补的是扩大 catch 面
   （应改 2）。如果作者本意是"预检更该做"，请二选一并写理由，别两套并存。
4. **`--amend` 把功能修复塞进已提交的 v0.6.7（reflog 14:25、14:30），评审期间仓还在动。** 是有意
   "同一版收口"还是应该开 `0.6.8`？同版收口就改提交说明与 CHANGELOG；开新版就把 6→7 写进新版条目。
5. **变异验证缺席。** `src/vibe_lens.py` 是 high-risk，本次没跑 `test/mutate_check.py`。请确认七变异
   不受 `change_audit` / `diff_story` 影响，或补一次。

## 小问题

1. `test/self_check.py:109`、`:127` 用 `tempfile.mkdtemp()` 不回收；套件里已有 `_dtmp()` 统一清目录的写法。
2. `js_gate` docstring（:1681）说 `failed` 是三态之一，但没说它现在唯一来源是超时；而 :1699 那条
   "node 自己崩"却算 `ran`——文档与实现不一致（与应改 1 同源）。
3. shape.md:16 写「`test/self_check.py:102`、`:1676`」；改前实际是 `:102`、`:1675`
   （`git show 397ba08:test/self_check.py` 数出来），差一行。
4. `src/vibe_lens.py:1684` 函数内 `import re as _re, subprocess as _sp, tempfile as _tmp` 与文件顶部
   已有 import 重复；原样保留可接受，顺手可清。
5. 新断言「正常机 status=ran」（:102-104）依赖本机装了 node；没装 node 的机器上这条会红。改动前同样
   依赖 node，不算退化，但可以写成"没装就跳过并报无样本"（原则 20）——做不做请作者定。

## 结论

**打回（阻断 2 条）。** 方向是对的：三态 `_gate`、`missing` 与 `failed` 分开、`timeout` 上限、
「抓得住坏 JS」断言都该留。问题在两条硬伤：

- B1：改了返回形状但漏了第三个调用方 `src/faces/build_faces.py:52`，会让候选脸构建**恒失败并输出
  键名**——这正是"测试全绿但下游坏了"的那类错，必须修并补一条覆盖。
- B2：shape 的验收判据 1/3 没有证据（无 ship.md、无先红输出），且改动已 amend 进已提交的 v0.6.7，
  提交说明与 CHANGELOG 都没有这次形状变更（6→7），数字（205/206/207/209）三处互相矛盾。

复审只需：self_check 输出 + 一次 `python src/faces/build_faces.py` 实跑 + 文档/计数对账 + 待问 1–3
的一句话答复。清完 B1/B2、处理应改 1–6 后可再判。
