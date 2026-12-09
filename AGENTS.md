# AGENTS.md — vibe-lens

- quick-test: `python test/self_check.py`
- merge-gate: `python -m compileall src test` + quick-test + `python test/mutate_check.py` + `python test/goals_check.py` + `python eval/precision.py --repo koi`
- high-risk: `src/vibe_lens.py` · `testdata/fixture/` · `src/template.html`
