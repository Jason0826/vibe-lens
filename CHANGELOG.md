# CHANGELOG

> 给人读的版本账。**版本号只有一个权威**：`src/vibe_lens.py` 的 `VERSION`；
> 本文件顶部必须与它一致——`test/self_check.py` 每次都会对账，两处各写一遍会当场红。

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
