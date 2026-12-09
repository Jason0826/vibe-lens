#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
目标验收（goals）自检：判"承诺"那一半的尺子。

守三件事：
① 判不了必须说判不了——证据缺失/坏 JSON/取不到指标/证据过期/分母漂移，一条都不许算"通过"；
② 命令类默认不跑；跑了按退出码判；超时和缺命令是"判不了"，不是"失败"；
③ 验收单本身要防错仓、防重复 id、防写进被测仓（和标注库/规则库同一条边界）。
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# VL_SRC：给 mutate_check 用——指向"被弄坏的一份实现"，验证这些断言真的抓得住错（规则 47）
SRC = Path(os.environ.get("VL_SRC") or (ROOT / "src" / "vibe_lens.py"))
spec = importlib.util.spec_from_file_location("vibe_lens", SRC)
vibe_lens = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vibe_lens)

failures = []


def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def raises(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except ValueError:
        return True
    return False


def write_goals(path: Path, goals, repo="proj", version=1):
    path.write_text(json.dumps({"schema_version": version, "repo": repo, "goals": goals},
                               ensure_ascii=False), encoding="utf-8")


def make_repo(tmp: Path, commit_ts="2026-01-01T00:00:00"):
    """建一个真 git 仓（有 HEAD 提交时间，才判得出证据新不新）。"""
    repo = tmp / "proj"
    (repo / "docs" / "evidence").mkdir(parents=True)
    (repo / "ok.py").write_text("print('ok')\n", encoding="utf-8")
    (repo / "bad.py").write_text("import sys\nsys.exit(3)\n", encoding="utf-8")
    (repo / "slow.py").write_text("import time\ntime.sleep(5)\n", encoding="utf-8")
    env = dict(os.environ, GIT_AUTHOR_DATE=commit_ts, GIT_COMMITTER_DATE=commit_ts,
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, env=env)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, check=True, env=env)
    return repo


def ev(repo: Path, name: str, doc, mtime="2026-01-02"):
    p = repo / "docs" / "evidence" / name
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    ts = time.mktime(time.strptime(mtime, "%Y-%m-%d")) if mtime else None
    if ts is not None:
        os.utime(p, (ts, ts))
    return f"docs/evidence/{name}"


def goal(evidence, path="$.playable", op=">=", value=175, **extra):
    g = {"id": "G", "goal": "可播数", "kind": "artifact", "evidence": evidence,
         "metric": {"path": path, "op": op, "value": value}}
    g["metric"].update(extra.pop("metric", {}))
    g.update(extra)
    return g


tmp = Path(tempfile.mkdtemp())
repo = make_repo(tmp)
good = ev(repo, "good.json", {"playable": 180, "totalSites": 193})
low = ev(repo, "low.json", {"playable": 104, "totalSites": 193})
drift = ev(repo, "drift.json", {"playable": 180, "totalSites": 293})


def kinds(item):
    """断言只看"有没有这类判不了"，不按下标取——下标取会让"变异后崩掉"冒充"红得有名有姓"。"""
    return [i["kind"] for i in item.get("issues") or []]


def detail_of(item, kind):
    return next((i["detail"] for i in item.get("issues") or [] if i["kind"] == kind), "")


def evaluate(goals, run_commands=False):
    gp = tmp / "goals.json"
    write_goals(gp, goals, repo=repo.name)
    return vibe_lens.evaluate_goals(vibe_lens.load_goals(gp, repo_name=repo.name), repo,
                                    run_commands=run_commands)


# ---- 验收单本身的形状 ----
gp = tmp / "shape.json"
gp.write_text("{not json", encoding="utf-8")
check("坏 JSON 的验收单必须抛", raises(vibe_lens.load_goals, gp, repo_name="proj"))
write_goals(gp, [goal(good)], version=99)
check("口径不认识的验收单必须抛", raises(vibe_lens.load_goals, gp, repo_name="proj"))
write_goals(gp, [goal(good)], repo="another-repo")
check("属于别的仓的验收单必须抛", raises(vibe_lens.load_goals, gp, repo_name="proj"))
write_goals(gp, [goal(good), goal(good)])
check("id 重复必须抛", raises(vibe_lens.load_goals, gp, repo_name="proj"))
write_goals(gp, [dict(goal(good), kind="shell")])
check("kind 不认识必须抛", raises(vibe_lens.load_goals, gp, repo_name="proj"))
write_goals(gp, [goal(good, metric={"op": "≈"})])
check("比较符不认识必须抛", raises(vibe_lens.load_goals, gp, repo_name="proj"))
write_goals(gp, [{"id": "M", "goal": "人工判", "kind": "manual"}])
check("manual 缺 question 必须抛", raises(vibe_lens.load_goals, gp, repo_name="proj"))

# ---- 证据类三态 ----
res = evaluate([goal("docs/evidence/nope.json")])
check("证据不存在 → 判不了（不是失败）",
      res["items"][0]["state"] == "unmeasured"
      and "missing_evidence" in kinds(res["items"][0]))

bad_json = repo / "docs" / "evidence" / "bad.json"
bad_json.write_text("{oops", encoding="utf-8")
res = evaluate([goal("docs/evidence/bad.json")])
check("证据不是合法 JSON → 判不了", "bad_evidence" in kinds(res["items"][0]))

res = evaluate([goal(good, path="$.nope")])
check("证据里取不到指标 → 判不了", "metric_missing" in kinds(res["items"][0]))

res = evaluate([goal(good)])
check("够阈值 → 通过", res["items"][0]["state"] == "pass", str(res["items"][0]))

res = evaluate([goal(low)])
check("不够阈值 → 失败", res["items"][0]["state"] == "fail", str(res["items"][0]))

res = evaluate([goal(drift, metric={"denominator": 193, "denominator_path": "$.totalSites"})])
check("分母漂移 → 判不了（两个口径不许硬比）",
      res["items"][0]["state"] == "unmeasured"
      and any(i["kind"] == "denominator_drift" for i in res["items"][0]["issues"]),
      str(res["items"][0]["issues"]))

old = ev(repo, "old.json", {"playable": 180, "totalSites": 193}, mtime="2025-12-31")
res = evaluate([goal(old)])
check("证据早于 HEAD 提交 → 判不了（旧代码上的数字不算这一代）",
      "stale_evidence" in kinds(res["items"][0]))

# 非 git 仓：判不了新旧就如实说，不因此拒绝判定
plain = tmp / "plain"
(plain / "docs" / "evidence").mkdir(parents=True)
(plain / "docs" / "evidence" / "ok.json").write_text(json.dumps({"playable": 200}), encoding="utf-8")
gp2 = tmp / "goals-plain.json"
write_goals(gp2, [{"id": "P", "goal": "可播", "kind": "artifact",
                   "evidence": "docs/evidence/ok.json",
                   "metric": {"path": "$.playable", "op": ">=", "value": 175}}], repo="plain")
res = vibe_lens.evaluate_goals(vibe_lens.load_goals(gp2, repo_name="plain"), plain)
check("不是 git 仓也照判（不新鲜这一条判不了，不影响数值判定）",
      res["items"][0]["state"] == "pass" and res["snapshot"]["commit"] is None)

# ---- 命令类 ----
cmd_goals = [
    {"id": "C0", "goal": "不跑就没结论", "kind": "command", "cmd": "python ok.py"},
]
res = evaluate(cmd_goals)
check("默认不执行命令 → 判不了（not_run，不是通过）",
      "not_run" in kinds(res["items"][0]) and res["commands_run"] == 0)

res = evaluate(cmd_goals, run_commands=True)
check("命令退出 0 → 通过", res["items"][0]["state"] == "pass", str(res["items"][0]))

res = evaluate([{"id": "C1", "goal": "红命令", "kind": "command", "cmd": "python bad.py"}],
               run_commands=True)
check("命令退出非 0 → 失败", res["items"][0]["state"] == "fail")

res = evaluate([{"id": "C2", "goal": "超时", "kind": "command", "cmd": "python slow.py",
                 "timeout": 1}], run_commands=True)
check("命令超时 → 判不了（不是失败）", "timeout" in kinds(res["items"][0]))

res = evaluate([{"id": "C3", "goal": "缺命令", "kind": "command", "cmd": "no-such-cmd-xyz"}],
               run_commands=True)
check("命令不存在 → 判不了", "missing_command" in kinds(res["items"][0]))

res = evaluate([
    {"id": "D1", "goal": "同一条命令", "kind": "command", "cmd": "python ok.py"},
    {"id": "D2", "goal": "还是同一条命令", "kind": "command", "cmd": "python ok.py"},
], run_commands=True)
check("同一条命令只跑一次（一个判断一个动作）", res["commands_run"] == 1, str(res["commands_run"]))

# ---- 人工判 ----
res = evaluate([{"id": "M", "goal": "能过日子了吗", "kind": "manual",
                 "question": "搜索多久出结果？"}])
check("人工判 → 判不了，且把问题原样交回去",
      "needs_human" in kinds(res["items"][0])
      and "搜索多久" in detail_of(res["items"][0], "needs_human"))

# ---- 边界：验收单不许落在被测仓里 ----
inside = repo / "goals.json"
check("验收单落在被测仓内部必须抛",
      raises(vibe_lens.guard_paths, repo, goals_path=inside))

# ---- 两次对账（同一份验收单，两个时间点）----
def snap(items, commit="c1", repo_name=None, version=1):
    return {"schema_version": version, "repo": repo_name or repo.name,
            "snapshot": {"commit": commit, "commit_time": None},
            "items": items}


def item(gid, state, goal="某目标"):
    return {"id": gid, "goal": goal, "kind": "artifact", "state": state,
            "issues": [], "read": None}


if not hasattr(vibe_lens, "diff_goals"):
    check("目标对账 diff_goals 已实现", False, "函数还不存在——这一组现在就是红的")
else:
    d0 = vibe_lens.diff_goals(snap([item("A", "pass"), item("B", "fail")]),
                              snap([item("A", "pass"), item("B", "fail")]))
    check("同一棵树重扫：结论没变，报 stable 而不是空话",
          d0["counts"]["stable_pass"] == 1 and d0["counts"]["still_bad"] == 1
          and d0["same_commit"] is True
          and d0["goal_changes"] == {"added": [], "removed": []})

    d1 = vibe_lens.diff_goals(snap([item("A", "pass")]), snap([item("A", "fail")], commit="c2"))
    check("通过 → 失败 = 恶化", d1["counts"]["worsened"] == 1 and d1["same_commit"] is False)

    d2 = vibe_lens.diff_goals(snap([item("A", "fail")]), snap([item("A", "pass")]))
    check("失败 → 通过 = 修复", d2["counts"]["fixed"] == 1)

    d3 = vibe_lens.diff_goals(snap([item("A", "pass")]), snap([item("A", "unmeasured")]))
    check("通过 → 判不了 = 失去结论（不是没变化）", d3["counts"]["unverifiable"] == 1)

    d4 = vibe_lens.diff_goals(snap([item("A", "unmeasured")]), snap([item("A", "fail")]))
    check("判不了 → 失败 = 恶化", d4["counts"]["worsened"] == 1)

    d5 = vibe_lens.diff_goals(snap([item("A", "pass")]),
                              snap([item("A", "pass"), item("B", "pass")]))
    check("新增一条 = 目标变更，单列不混进进展",
          d5["goal_changes"]["added"] == ["B"] and d5["counts"]["fixed"] == 0)

    d6 = vibe_lens.diff_goals(snap([item("A", "pass"), item("C", "fail")]),
                              snap([item("A", "pass")]))
    check("移除一条 = 目标变更，单列", d6["goal_changes"]["removed"] == ["C"])

    d7 = vibe_lens.diff_goals(snap([item("A", "pass"), item("B", "fail")]),
                              snap([item("A", "fail"), item("B", "pass"), item("D", "pass")]))
    seen = [i["id"] for i in d7["items"]]
    check("对账：每条 id 恰好归一个桶（总数 = 各桶之和 + 目标变更）",
          len(seen) + len(d7["goal_changes"]["added"]) + len(d7["goal_changes"]["removed"]) == 3
          and sorted(seen) == ["A", "B"])

    check("口径不同（schema 版本）的旧产物必须拒比",
          raises(vibe_lens.diff_goals, snap([item("A", "pass")], version=99),
                 snap([item("A", "pass")])))
    check("不同仓的旧产物必须拒比",
          raises(vibe_lens.diff_goals, snap([item("A", "pass")], repo_name="other"),
                 snap([item("A", "pass")])))

print()
if failures:
    print(f"FAILED {len(failures)}: {failures}")
    sys.exit(1)
print("goals 自检全过：状态三态 + 五类判不了 + 命令四态 + 验收单形状与边界 + 两次对账")
