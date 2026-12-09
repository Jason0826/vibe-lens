# 给 koi 的一页交接（只读这个文件就够）

> 谁读：koi 的 dev agent / koi-lead。
> 分层（照 principles 的规矩）：
> - **规则层不进 koi 手写面**：AGENTS.md 里 `<!-- BEGIN: principles -->` 那段是生成块，
>   只由 `../principles` 分发；54 条里已经有一条覆盖"判断要留署名/理由/时间"（规则 53），
>   所以**不新增规则**（我查过：55 号上有一个被 grill 否掉的草稿，已 `_archive-rule-55-agent-rot`，别捡回来）。
> - **项目层**（命令、路径、labels 文件名、CI 步骤）才是 koi 自己的工序——principles README 明确
>   "项目特有的路径/命令/通过线不进 canonical"，所以这几段放在 koi 的 AGENTS 手写面（或 Dev profile 的值）里。
> 用法：**A 段**给 koi 的 AGENTS 手写面；**B 段**跑一次生成初始标注；**C 段**贴 koi 的 CI。
> D/E 是判据与边界，不用贴。

---

## A. 贴进 koi 的 AGENTS.md **手写面**（不是规则段，原文可复制）

> 两个 `--out` 语义不同（实测踩过）：`vibe_lens.py --out` 是**产物目录本身**；
> `precision.py --out` 是**产物根目录**（它拼 `<根>/<repo>/findings.json`）。
> 下面统一用 `$T` 当基目录：扫描写 `$T/koi`，对账看 `$T`。

### A1. Dev profile 的 merge-gate 值里加一段（一行）

```text
merge-gate: … + `python <vl>/eval/precision.py --repo koi --labels docs/vibe-lens --out $T`
```

### A2. 工序小节（贴进「工序」或「接手」附近）

````markdown
## 体检与标注（vibe-lens）

本仓用 vibe-lens 做只读体检；**标注在 `docs/vibe-lens/koi.json`**（跟代码同一个 PR）。
`<vl>` = `E:\git-workspace\repos\vibe-lens`；`$T` = 任意临时基目录。

改完代码：

1. 扫：`python <vl>/src/vibe_lens.py --repo . --no-analyze --out "$T\koi"`
2. 对账：`python <vl>/eval/precision.py --repo koi --labels docs/vibe-lens --out "$T"`
   - 「未标注」= 新发现，要补；「陈旧标注」= 发现已消失，回收（挪进 `label_history` 写原因）。
3. 补标前**先读对应代码**：判 `true` / `false` / `unclear`，写 `why`（指向 file:line 或调用关系）、
   `by`（`agent:你的名字`）、`at`。判不了就写 `unclear`——**不许为变绿标 true**（这是规则 53 的落地）。
4. 标注与代码同一 PR；标完重跑第 2 步，退出码 0 才算完成。

判据（按 kind）：
- dead：产品代码真没人引用 → true；有反射/路由/字符串入口在用 → false（写清位置）。
- clone：逐字近乎相同且共变 ≥50%（该抽）→ true；门面参数表 / 迁移 DDL / 生成契约 → false。
- cycle：两组设计模块真缠绕 → true；导航/父子板块造成的形状 → false。
- hub：设计上的契约层/基础设施 → true；脚本乱 import 顶起来的虚高 → false。
- redline：真越界 → true；规则写宽了（该加 except/改规则）→ false。
````

---

## B. 初始化 `docs/vibe-lens/koi.json`（只跑一次）

```bash
# 在 koi 仓根：
mkdir -p docs/vibe-lens
cp <vl>/eval/labels/koi.json docs/vibe-lens/koi.json
```

这份是 vibe-lens 仓里已维护的 13 条（全标真，带 why/by/at）；以后 koi 在 PR 里直接改这一份。
`--labels` 传的是**目录**（工具拼 `<目录>/koi.json`）。

本机验证（在 vibe-lens 仓里跑，不动 koi 代码）：

```powershell
$T = "$env:TEMP\koi-vl"
python src/vibe_lens.py --repo ..\koi --no-analyze --out "$T\koi"
python eval/precision.py --repo koi --labels <koi仓>\docs\vibe-lens --out $T
```

---

## C. 贴进 koi 的 `.github/workflows/ci.yml`（新的一步，原文）

```yaml
      - name: vibe-lens 体检 + 标注对账（只读；失败=标注落后）
        run: |
          git clone --depth 1 https://github.com/Jason0826/vibe-lens.git "$RUNNER_TEMP/vibe-lens"
          python "$RUNNER_TEMP/vibe-lens/src/vibe_lens.py" --repo . --no-analyze --out "$RUNNER_TEMP/vl/koi"
          python "$RUNNER_TEMP/vibe-lens/eval/precision.py" --repo koi --labels docs/vibe-lens --out "$RUNNER_TEMP/vl"
```

- 失败条件只有一个：有发现没标注 / 标注指向已消失的发现（exit 1）。
- 不跑眼线（`--no-analyze`）；产物写 `$RUNNER_TEMP`，不碰 koi 的仓。
- 离线可复算（clone 那一步除外）。

---

## D. 完整标准在哪（给人看，不用贴）

vibe-lens 的 [docs/labeling-standard.md](https://github.com/Jason0826/vibe-lens/blob/main/docs/labeling-standard.md)：
稳定键格式（`dead|文件` / `clone|id` / `cycle|模块|A↔B` / `hub|文件` / `redline|…`）、三态判据逐 kind、
什么时候补标、坏 JSON 会抛什么。

---

## E. 边界（和 koi 有关的三条）

1. **只读**：vibe-lens 不写 koi 的文件、不跑 koi 的测试、不联网（`--eyes-net` 才查 npm registry）。
2. **标注是判断**：每条要能回答"谁说的、凭什么、什么时候"；没有署名的条目视为待补（规则 53）。
3. **判不了就说判不了**：`unclear` 是合法结论；写成 `true` 才是错——精确率分 kind 报、不报总分，凑数没用。
