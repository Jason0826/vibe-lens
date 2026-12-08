# 发布工程（候选池 #13）

> **状态：前半已落地（v0.6.14）**：最小 CI（`.github/workflows/ci.yml`，离线门禁 + 夹具精确率基线）+
> 单文件分发口径；**pip 包仍未做**（不可逆决定 1）。打包命令：`git archive --format=zip -o vibe-lens-<tag>.zip HEAD`。

## 一句话

让一个陌生人在 5 分钟内跑出第一张图，并且知道"我这台机器缺什么"。
不做会怎样：只有作者能跑——README 里的命令都是给"已经知道全部背景"的人写的。

## 不可逆决定

1. **分发形态 = 单文件源码树（zip / release asset），v1 不做 pip 包**。
   理由：产品零依赖、判据只吃文件与边；`template.html` 与 `vendor/cytoscape.min.js` 必须和代码同级
   （现在按 `Path(__file__).parent` 找）。做成 pip 包要先把 `src/vibe_lens.py` 挪成包目录
   （`vibe_lens/__main__.py` + `data/`），并改掉所有文档与脚本里的 `python src/vibe_lens.py`——
   **这是一次大改，收益只是 `pipx install`**。等有陌生人真的要求，再付这笔钱（池 #13 的触发器：
   核心稳 + 陌生人 5 分钟过线）。今天只把 `pyproject.toml` 保持成"元数据 + 版本来源"，
   **不写构建后端、不假装可装**。
2. **版本唯一权威**：`src/vibe_lens.py` 的 `VERSION`；tag 与它同号（`--version` 与 CHANGELOG 顶部由自检对账）。
3. **发布前必须有最小 CI**（边界 18）：GitHub Actions 只跑 `self_check` + 夹具 `precision` + 牙齿
   （都是离线、无第三方依赖）；眼线（dart/tsc/semgrep/gitleaks）**不进 CI**——它们取决于本机装了什么，进了就是偶发红。
   **已落地（v0.6.14）**：`.github/workflows/ci.yml`（3.10/3.12；3.12 跑牙齿）。

## 数据形状

不加字段。发布相关只动三处：`README` 的 quickstart、`CHANGELOG`、`pyproject.toml`（元数据）。

## 边界 / 不做什么

- **不做自动更新、不收集遥测**（边界 10：永不上传）。
- **不做 Docker 镜像**：目标仓要挂进来，镜像只增一层路径映射的坑。
- **不在发布时改判据**：发布版本只打包已验证的提交（变异 + 自检全绿才打 tag）。

## 验收线

1. **5 分钟线（人工 review）**：干净目录里 `git clone` → `python src/vibe_lens.py --repo <某仓> --no-analyze`
   → 浏览器打开 `out/<仓>/<仓>-map.html`，三步内看到图；README 的 quickstart 必须只有这三步。
2. **缺工具也能出图（机器查）**：PATH 里没有 dart/tsc/node/semgrep/gitleaks 时，扫描仍然完成，
   能力清单全 `missing` + 装法，页面不空白（自检里已有"没装=missing"的断言，发布前再跑一次干净环境）。
3. **tag 一致（机器查）**：`vibe-lens --version` == CHANGELOG 顶部 == git tag。
4. **release asset 可解压即跑（人工 review）**：解压后 `python src/vibe_lens.py --version` 就能跑，
   不需要 `pip install`。

## 与 #10 机器接口的关系

两者都承诺"可复算、只读、不联网"。发布工程只解决"怎么拿到"，机器接口解决"拿到之后怎么读"——
不要合并成一件（一个改打包，一个改契约，混在一起两边都不好验收）。
