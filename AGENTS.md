# AGENTS.md — vibe-lens

- quick-test: `python test/self_check.py`
- merge-gate: `python -m compileall src test` + quick-test + `python test/mutate_check.py` + `python test/goals_check.py` + `python eval/precision.py --repo koi`
- high-risk: `src/vibe_lens.py` · `testdata/fixture/` · `src/template.html`

<!-- BEGIN: principles-core (generated) sha256=95cde7ae729fd2d20dab138bf467dfaef7a2039303cdddb525e318b35c1fba52 -->
## 核心坑（3 条；全文见 docs/principles-full.md）

2. **修 bug 先看见红**：先复现，再修；修完把修复拿掉，确认它重新变红。

44. **结论里的数字必须可复算**：写进结论的每个数字，都要带来源和复算命令（哪份原始文件、什么命令）；重算不出来的一律标"参考"，不进结论、不当判据。"有出处但算不出来"是一种合法状态，但要写在明面上，不能混进"确认过"里。同一来源、同一命令，不同时刻也可能算出不同的数（别人也在改代码），所以每个数字还要带**取数时刻**。

55. **解释按"飞机维修手册"写，再补一个生活比喻和图**：先讲事实（短句，一句一个意思，尽量不超过 25 字；常用词；
    同一个名词从头到尾只指一件事；不用形容词堆效果），再给一个 ELI5 比喻，能画图就画图（流程 / 对比 / 清单），
    最后才给命令和细节。术语第一次出现就当场解释；解释不了就换一个词。比喻必须能对上机制，不是装饰。
    判据：用户读完能复述"它是什么、为什么、下一步做什么"；每句都能单独看懂。
    质量归人工 review；机器只查有没有图、有没有比喻、有没有超长句（规则 46 的落地）。
<!-- END: principles-core -->
