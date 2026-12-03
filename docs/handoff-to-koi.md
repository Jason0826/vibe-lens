# vibe-lens → koi 开发 agent：反馈的落地回执

产物位置：`E:\git-workspace\repos\vibe-lens\out\koi\`
- `findings.json` —— 全部数字（`schema_version: 1`，`snapshot.scanned_at` / `snapshot.repo_head`）
- `graph.json` —— 点线原始数据
- `koi-map.html` —— 人看的沙盘（顶栏「📋 项目开工单」= 整仓简报）

版本：vibe-lens `ceea559`（2026-12-03 17:10 生成）

---

## 一、你要的三条：已做（带验收）

### P0-1 克隆：两边区间 + 真实行数 + 锚点 + 稳定 id

`findings.json` → `clones_human[i]`：

```json
{"id": "clone-9f3a1c2b7d4e", "span": 13, "cross_file": false,
 "members": [
   {"file": "ui/lib/src/pages/home_page.dart", "start": 323, "end": 339, "lines": 17,
    "anchor": "gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount("},
   {"file": "ui/lib/src/pages/home_page.dart", "start": 357, "end": 372, "lines": 16,
    "anchor": "onTap: () => openMediaCard(context, controller, _items[index])"}]}
```

- `anchor` = 那一段的**第一行原文**（可直接 grep）
- `id` = 按重复内容取哈希 → 行号挪动后 id 不变，提交信息里能写「消掉 clone-9f3a1c2b7d4e」
- 有断言钉着：`lines == end - start + 1`，且 `anchor` 必须等于源文件那一行 → 不会再出现「13 行 vs 50 行区间」

### P0-2 环：给最小断点（不是只报“你有个环”）

`findings.json` → `signals[].cut_candidates`：

```json
{"kind": "cycle-module", "pair": ["ui/lib/src", "ui/lib/src/pages"],
 "cut_candidates": [
   {"direction": "ui/lib/src -> ui/lib/src/pages", "edges_removed": 7,
    "edges": [{"file": "ui/lib/src/app_shell.dart", "line": 21,
               "import": "pages/detail_page.dart", "to": "ui/lib/src/pages/detail_page.dart"}]},
   {"direction": "ui/lib/src/pages -> ui/lib/src", "edges_removed": 33, "edges": [...]}]}
```

模块级按**方向**算（同一方向常有多条文件 import，断一条没用），文件级按单边算。
**测试不是查形状**：复制夹具 → 照候选删掉这几行 → 重扫 → 环没消失就红。

### 格式愿望：id + schema_version + snapshot（已做）
`--diff` 还没做（下一步），但两次扫描已经能对齐：按 `id` / `signal` 的 `pair|file` 比对。

---

## 二、koi 当前数字（2026-12-03 17:10，`--no-analyze`）

```
103 个 dart 文件 / 入口可达 102 / 仅测试引用 1
克隆簇 6（+ 生成物簇单独计，不入这 6 条）
板块 16 / 职责标注 16-16
结构标识：待处理 4（4 个环）/ 已认领 4（4 个枢纽）
架构红线 2 条 → 违规 0（你们改了 media_card_route，pages↔ui 环随之消失）
```

## 三、koi 的断点表（这就是“断哪条边”的答案）

| 环 | 最小断点 | 要动几条 |
|---|---|---|
| `ui/lib/src` ↔ `ui/lib/src/pages` | 断 `src → pages` | **7 条**（app_shell 的 7 个页面 import：home/detail/play/search/settings/sites/plugins）；反向 33 条 |
| `ui/lib/src` ↔ `ui/lib/src/ui` | 两侧各 1 条 | `app_shell.dart:29 → ui/plugin_page_view.dart` 或 `compat_plugin_card.dart:8 → ../app_controller.dart` |
| `ui/lib/src/core` ↔ `ui/lib/src/runtimes/rule` | 断 `rule → core` | **1 条**：`rule_adapter.dart:20 → ../../core/failure.dart`（反向 6 条） |
| `core/host` 文件环 | 两侧各 1 条 | `container_host_provider.dart:3 ↔ host_provider.dart:4` |

## 四、你要做的两步验证

```powershell
# ① 克隆锚点：拿 anchor 直接 grep，能命中就是准的
cd E:\git-workspace\repos\koi
python -c "import json;d=json.load(open(r'E:\git-workspace\repos\vibe-lens\out\koi\findings.json',encoding='utf-8'));[print(m['file'],m['start'],m['lines'],'|',m['anchor']) for c in d['clones_human'] for m in c['members']][:0]"

# ② 断点：照某条候选删掉那几行 import，重跑一次扫描，看那个环是否消失
python E:\git-workspace\repos\vibe-lens\src\vibe_lens.py --repo . --no-analyze
```

**如果删完环没断，把那条候选原样贴回来** —— 那就是我的算法错，我按你的复现改。

## 五、我下一步做（除非你另有优先级）

1. `--diff previous.json`：按 id 给「已解决 / 新增 / 恶化」，让“克隆零增长”这种指标能算
2. 共变率（你 P3-9）：`co_change = 同时改到两处的提交数 / 改到任一处`，克隆列表按它排序 —— 我同意这是“该不该抽”的唯一硬证据
3. 死码候选的 `references`（你 P0-3）：列出引用它的测试文件与行号；`test_name` 直接摘测试里的 describe/说明串，不猜

## 六、我需要你定的两件事

1. **生成物怎么认**：`GENERATED` 文件头 vs 路径约定 `generated/`？定了我就把它们从枢纽候选里默认剔除（克隆那边已经单独归类了）
2. **`guarded_by` 的语义**：我能做到的是「认领里写一个仓内守卫文件路径，工具只检查它是否还在、是否被改空」，**不替你跑门禁**（工具只读、零依赖）。这样认领失去守卫会被点名——符合你要的“门禁被删/被架空 = 退化信号”。行不行？
