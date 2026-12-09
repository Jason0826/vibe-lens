# AGENTS.md — vibe-lens

- quick-test: `python test/self_check.py`
- merge-gate: `python -m compileall src test` + quick-test + `python test/mutate_check.py` + `python test/goals_check.py` + `python eval/precision.py --repo koi` + `node scripts/principles.mjs check`
- high-risk: `src/vibe_lens.py` · `testdata/fixture/` · `src/template.html`

<!-- BEGIN: principles-core (generated) sha256=3e1df725676990270a7693dd540d69eed77fbb4284b6778d3d1b9bc21615991e -->
## 核心坑（2 条；全文见 docs/principles-full.md）

2. **修 bug 先看见红**：先复现，再修；修完把修复拿掉，确认它重新变红。

55. **解释按"飞机维修手册"写，再补一个生活比喻和图**：先给一句人话——"它是干什么的、不做会怎样"，再讲怎么实现。讲事实用短句，
    一句一个意思，尽量不超过 25 字；用常用词；同一个名词从头到尾只指一件事；不用形容词堆效果。
    再给一个 ELI5 比喻，能画图就画图（流程 / 对比 / 清单），最后才给命令和细节。术语第一次出现就当场解释；
    解释不了就换一个词。比喻必须能对上机制，不是装饰。读者是会用工具、但不看内部实现的人。
    判据：用户读完能复述"它是什么、为什么、下一步做什么"；每句都能单独看懂。
    质量归人工 review；机器只查有没有图、有没有比喻、有没有超长句（含原 46 的"术语当场拆开"要求）。
<!-- END: principles-core -->
