# state.md — vibe-lens 接手须知

> 最后核对：2026-12-03 21:50（HEAD 见 `git log -1`；本轮 = 共变率补上同文件那一半）
> 新会话第一句：**读 docs/state.md 的接手须知，接着做「死码候选的 references」**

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
| 本轮 | **共变率补上同文件那一半**：跨文件用文件级提交，同文件改用**行区间** `git log -L 起,止:文件`（git 自己跟着这段走）。实测代价 **+0.66 秒**（11 个区间）——低于预设的 2 秒线，直接默认开，不做开关。补 **`MIN_CO_SAMPLES = 2`**：样本只有 1 次说"样本太薄"，不给分数。自检 89→91。koi 现在：**一起改 1 簇（`host_launch` 173/229 = 50%）/ 各自演进 4 簇 / 判不了 1 簇**——6 簇里 4 簇其实是"长得像" |

## 下一件（按 koi 的 agent 排的价值序）

1. **死码候选的 `references`** —— 引用它的测试文件 + 行号 + 测试名转述（koi 排的最后一件）

## 判据与命令

```powershell
python -m compileall -q src test      # 语法
python test/self_check.py             # 91 项 / 8.5 秒（含两个真建 git 仓的夹具）
python test/mutate_check.py           # 7 变异必须全红（活的判据看守，约 30–77 秒随负载）
python src/vibe_lens.py --repo ..\koi --no-analyze
python src/vibe_lens.py --repo ..\koi --no-analyze --diff out\koi\findings.json   # 和上一次比
python src/vibe_lens.py --repo ..\koi --no-analyze --history-window 50            # 共变率看多长历史
```

红线：任何新能力**先写断言看见红**再实现；改判据核心要跑变异；改 `src/template.html` 要无头截图双验（正常 + `#selftest`）。

## 基线（带取数时刻，会漂）

2026-12-03 21:45 扫 koi（HEAD `888839e`）：**105 文件 / 0 孤儿 / 1 仅测试引用 / 6 人工克隆簇 + 1 生成物簇 /
生成物文件 2 个 / 16 板块标注 16-16 / 结构标识 待处理 0 + 已认领 5 + 生成物枢纽 1（`contract_types.dart` 扇入 43）/ 2 条红线 0 违规 /
只读审计 230 文件指纹一致 / 共变率近 200 提交：一起改 1 + 各自演进 4 + 判不了 1**。
`core/host` 那条环是 koi 自己断的（`888839e` 提交说明："host 契约拆出断环"），不是我放宽口径。
koi 有另一个会话在活跃开发，数字随时会变——引用前先重扫并写时刻（规则 44）。

## 与 koi 的协作方式

- 反馈在 `docs/handoff-to-koi.md`（第 1 轮 + 第 2 轮），新会话直接读它就知道对家提过什么
- 认领/红线的理由写在 `rules/koi.json`，署名用 `koi-lead（经 koi 开发 agent 判定，小灵代写）`
- **改 koi 代码前先看它能不能编译**（另一边会话常在改，`gates` pre-commit 会拦住）

<!-- BEGIN: tools (generated) sha256=563001c417a4b1ec2b3e75b8a617e240e5d890d68bb72385717a85f7eb547dee -->
## 工具清单（自动生成）

> 由 `tool/generate-tool-index.mjs` 生成，**别手改**。新增 / 修改 / 移动工具后，在工作区根 `E:\git-workspace\repos` 跑：
> `node tool/generate-tool-index.mjs --write`，再跑 `--check` 对账。
> 契约：工具脚本头部必须有 `@tool name` / `@tool desc` / `@tool when`（可选 `@tool cmd` / `@tool kind`），见 `tool/CONTRACT.md`。
> 临时脚本放工作区根 `_tmp_tool/`（以 `_` 开头的目录不进清单），用完即删。

### 本项目工具（1）

| 类别 | 工具 | 描述 | 何时用 | 命令 |
|---|---|---|---|---|
| 构建 | `src/faces/build_faces.py` | 用同一份体检数据渲染三张候选脸，产物过语法门后落到 out/ | 想对比三种版式，或候选脸要出厂换防时 | `python src/faces/build_faces.py [--data ...] [--out ...]` |

### 共享工具（工作区根 `tool/`，5）

> 共享工具在工作区根运行；相对本项目路径是 `../tool/`。

| 类别 | 工具 | 描述 | 何时用 | 命令 |
|---|---|---|---|---|
| 门禁 | `../tool/check-encodings.ps1` | Fail when a tracked text file starts with a UTF-8 BOM | Before commit, or after a Windows tool wrote files | `powershell -File tool\check-encodings.ps1 -Root <repo>` |
| 探针 | `../tool/capture-window.ps1` | Capture a process main window to PNG | UI evidence capture on Windows | `powershell -File tool\capture-window.ps1 -OutFile x.png -ProcessName koi_ui` |
| 开发 | `../tool/stage-hunks.py` | 只暂存一个文件里指定的几个 hunk | 想把一个文件的改动拆进多个提交 | `python tool/stage-hunks.py <path> 1 3` |
| 开发 | `../tool/generate-tool-index.mjs` | 扫描带 @tool 契约的工具脚本，生成清单并渲染进各项目 docs/state.md | 新增/修改/移动任何工具脚本后；提交前对账 | `node tool/generate-tool-index.mjs --write` |
| 运维 | `../tool/clean-tmp.mjs` | 列出并清理 _tmp_tool/ 里超过 N 小时的临时脚本 | 收尾/提交前；临时脚本用完 | `node tool/clean-tmp.mjs [--apply] [--older-than-hours 24]` |
<!-- END: tools -->
