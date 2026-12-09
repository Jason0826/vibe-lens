# 给 koi 的一页交接（只读这个文件就够）

> 谁读：koi 的开发 agent / koi-lead。
> 用法：**不用整仓拷过去**。把 **A 段**贴进 koi 的 `AGENTS.md`（或 `CLAUDE.md`），
> **B 段**跑一次生成初始标注，**C 段**贴进 koi 的 `.github/workflows/ci.yml` 当新的一步。
> D/E 是判据与边界，给人看，不用贴。
>
> 一个实测踩过的坑（先说）：**两个 `--out` 语义不同**——
> `vibe_lens.py --out` 是**产物目录本身**；`precision.py --out` 是**产物根目录**（它自己拼 `<根>/<repo>/findings.json`）。
> 所以下面统一用 `$T` 当基目录：扫描写 `$T/koi`，对账看 `$T`。

---

## A. 贴进 koi 的 AGENTS.md / CLAUDE.md（原文，直接复制）

````markdown
## 体检与标注（vibe-lens）

本仓用 vibe-lens 做只读体检；标注在**本仓** `docs/vibe-lens/koi.json`。
命令里的 `<vl>` 就是本机的 `E:\git-workspace\repos\vibe-lens`；`$T` 是任意临时基目录。

每次改完代码，按这个顺序（Windows PowerShell）：

1. 扫：`python <vl>/src/vibe_lens.py --repo . --no-analyze --out $T\koi`
2. 看标注差在哪：`python <vl>/eval/precision.py --repo koi --labels docs/vibe-lens --out $T`
   - 「未标注」= 新发现，要补标；「陈旧标注」= 发现已消失，要回收（挪进 `label_history` 并写原因）。
3. 补标前**先读对应代码**：判 `true` / `false` / `unclear`，写 `why`（指向 file:line 或调用关系）、
   `by`（`agent:你的名字`）、`at`（当时时间）。判不了就写 `unclear`——**不许为变绿而标 true**。
4. 标注与代码**同一个 PR**；标完重跑第 2 步，退出码 0 才算完成。

判据（按 kind）：
- dead：产品代码真没人引用 → true；有反射/路由/字符串入口在用 → false（写清位置）。
- clone：逐字近乎相同且共变 ≥50%（该抽）→ true；门面参数表 / 迁移 DDL / 生成契约 → false。
- cycle：两组设计模块真缠绕 → true；导航/父子板块造成的形状 → false。
- hub：设计上的契约层/基础设施 → true；脚本乱 import 顶起来的虚高 → false。
- redline：真越界 → true；规则写宽了（该加 except/改规则）→ false。

标注只写判断与理由，不改代码、不改 vibe-lens 的仓；工具只负责存/显示/点名陈旧，
写得对不对由 lead 或另一个 agent 复核（不共用作者上下文）。
````

---

## B. 初始化 `docs/vibe-lens/koi.json`（只跑一次）

标注文件放**koi 自己仓里**（这样标注跟代码同一个 PR）。文件名必须是 `<repo>.json`；
`--labels` 传的是**目录**（指向目录，工具拼 `<目录>/koi.json`）。

```bash
# 在 koi 仓根：
mkdir -p docs/vibe-lens
cp <vl>/eval/labels/koi.json docs/vibe-lens/koi.json
```

这份是 vibe-lens 仓里已维护的标注（当前 13 条，全标真，带 why/by/at），拷过去就是基线。
以后 koi 的 agent 在 PR 里直接改这一份。

在本机（vibe-lens 仓里跑，不动 koi 的代码）：

```powershell
$T = "$env:TEMP\koi-vl"
python src/vibe_lens.py --repo ..\koi --no-analyze --out "$T\koi"
python eval/precision.py --repo koi --labels <koi仓>\docs\vibe-lens --out $T
```

---

## C. 贴进 koi 的 `.github/workflows/ci.yml`（新的一步，带注释的原文）

`<vl>` 在 CI 里用**公开仓 clone** 拿到（vibe-lens 是公开仓）：

```yaml
      - name: vibe-lens 体检 + 标注对账（只读；失败=标注落后）
        run: |
          git clone --depth 1 https://github.com/Jason0826/vibe-lens.git "$RUNNER_TEMP/vibe-lens"
          python "$RUNNER_TEMP/vibe-lens/src/vibe_lens.py" --repo . --no-analyze --out "$RUNNER_TEMP/vl/koi"
          python "$RUNNER_TEMP/vibe-lens/eval/precision.py" --repo koi --labels docs/vibe-lens --out "$RUNNER_TEMP/vl"
```

说明：
- 失败条件只有一个：**有发现没标注 / 标注指向已消失的发现**（exit 1）。标注落后本身就该红。
- 不跑眼线（`--no-analyze`）：CI 里装 dart/tsc/semgrep 会让这条检查变成偶发红。
- 不需要 vibe-lens 写你的仓：产物在 `$RUNNER_TEMP`，标注读你仓里的目录。
- 离线可复算：这条检查不联网（clone 那一步除外）。

---

## D. 完整标准在哪（给人看，不用贴）

vibe-lens 的 [docs/labeling-standard.md](https://github.com/Jason0826/vibe-lens/blob/main/docs/labeling-standard.md)：
稳定键格式（`dead|文件` / `clone|id` / `cycle|模块|A↔B` / `hub|文件` / `redline|…`）、
三态判据逐 kind、什么时候补标、坏 JSON 会抛什么。

本地循环（替代 CI，快）：

```powershell
$T = "$env:TEMP\koi-vl"
python <vl>/src/vibe_lens.py --repo . --no-analyze --out "$T\koi"
python <vl>/eval/precision.py --repo koi --labels docs/vibe-lens --out $T
# 看「未标注 / 陈旧标注」两行 → 读代码 → 改 docs/vibe-lens/koi.json → 再跑，直到退出码 0
```

---

## E. 边界（和 koi 有关的三条）

1. **只读**：vibe-lens 不写 koi 的文件、不跑 koi 的测试、不联网（`--eyes-net` 才查 npm registry）。
2. **标注是判断**：每条要能回答"谁说的、凭什么、什么时候"；没有署名的条目视为待补。
3. **判不了就说判不了**：`unclear` 是合法结论；把它写成 `true` 才是错——精确率分 kind 报、不报总分，凑数没有用。
