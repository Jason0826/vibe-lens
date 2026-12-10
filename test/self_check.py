#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
vibe-lens 自检（quick-test）：对已知夹具跑扫描器，逐项断言期望值。
这里专治"报告数字造假"一类 bug——尤其验证：报告的 file:line 必须能在
源文件对应行找到 sample 文本（2026-11-28 行号偏移事故的回归测试），
以及传递死码链必须被抓到（dead_a→dead_b，零引用检查的天盲区）。
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("vibe_lens", ROOT / "src" / "vibe_lens.py")
vibe_lens = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vibe_lens)

# 夹具可参数化（默认仍是金夹具）：mutate_check 用它对"弄坏的副本"跑同一套断言
FIXTURE = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "testdata" / "fixture"
LINE_COMMENT = __import__("re").compile(r"//.*$")

failures = []
def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        failures.append(name)

_fixture_out = Path(tempfile.mkdtemp()) / "fixture"
f = vibe_lens.scan(FIXTURE, _fixture_out, analyze=False)
t = f["totals"]

check("夹具有 7 个源文件（5 + 死码链 2）", t.get("source_files") == 7, str(t))
check("main 可达 4（main/live/dup_a/dup_b）", t["reachable_from_main"] == 4, str(t))
check("孤儿 = dead_a + orphan（零引用）",
      f["orphans"] == ["lib/dead_a.dart", "lib/orphan.dart"], str(f["orphans"]))
check("传递死码 = dead_b（被死掉的 dead_a 引用）",
      [d["file"] for d in f["transitive_dead"]] == ["lib/dead_b.dart"]
      and f["transitive_dead"][0]["referenced_by"] == ["lib/dead_a.dart"],
      str(f["transitive_dead"]))
check("仅测试引用 0", t["test_only"] == 0, str(t))

cross = [c for c in f["clones_human"] if c["cross_file"]]
check("跨文件克隆簇 ≥1（dup_a ↔ dup_b）", len(cross) >= 1, str(len(cross)))

# 行号真实性：报告的 start 行反查源文件，归一化后必须等于 sample[0]
import re
def norm(s):
    return re.sub(r"\s+", " ", LINE_COMMENT.sub("", s).strip())

line_truth, checked = True, 0
for c in cross:
    for m in c["members"]:
        path = FIXTURE / m["file"]
        raw = path.read_text(encoding="utf-8").splitlines()
        got = norm(raw[m["start"] - 1]) if 0 < m["start"] <= len(raw) else ""
        checked += 1
        if got != m["sample"][0]:
            line_truth = False
            print(f"      行号错位: {m['file']}:{m['start']} 期望「{m['sample'][0]}」实际「{got}」")
check(f"克隆行号全部可回源验证（{checked} 处）", line_truth and checked > 0)

# ---- 克隆要能直接照着做：每处带 anchor（首行原文）+ 稳定 id ----
# 2026-12-03 koi 的 agent 反馈："只给区间、没有可 grep 的锚点，我最后靠肉眼翻文件找到的。"
anchor_ok, anchor_n = True, 0
for c in cross:
    if not c.get("id", "").startswith("clone-"):
        anchor_ok = False; print(f"      克隆缺稳定 id: {c.get('id')!r}")
    for m in c["members"]:
        anchor_n += 1
        want = FIXTURE.joinpath(m["file"]).read_text(encoding="utf-8").splitlines()[m["start"] - 1].strip()
        if m.get("anchor") != want[:72]:
            anchor_ok = False
            print(f"      anchor 不对: {m['file']}:{m['start']} 期望「{want[:40]}」实际「{m.get('anchor')}」")
        if m["lines"] != m["end"] - m["start"] + 1:
            anchor_ok = False; print(f"      lines 与区间不符: {m['file']} {m['start']}-{m['end']}")
check(f"每处克隆都带 anchor（首行原文）且行数等于区间（{anchor_n} 处）", anchor_ok and anchor_n > 0)

# ---- 同一簇里不许有"同一段报多次"（滑动窗口的平移），且每条行数必须等于 span ----
# 2026-12-03 koi 的 agent 抓到：19 个成员里 8 个是同一个块的平移（173-181/174-182/175-183），
# 他为了核一条把同一段读了三遍。数字虚高只是后果之一，"照着做不了"才是主因。
dup_ok, dup_msg = True, []
for c in f["clones_human"]:
    per = {}
    for m in c["members"]:
        per.setdefault(m["file"], []).append((m["start"], m["end"], m["lines"]))
    for file, segs in per.items():
        segs.sort()
        for i in range(1, len(segs)):
            if segs[i][0] <= segs[i-1][1]:
                dup_ok = False
                dup_msg.append(f"{file}: {segs[i-1]} 与 {segs[i]} 重叠")
    lens = {m["lines"] for m in c["members"]}
    if lens != {c["span"]}:
        dup_ok = False
        dup_msg.append(f"span={c['span']} 但成员行数={sorted(lens)}（{c['id']}）")
check("同一簇内不重复报同一段，且每条行数 == span", dup_ok, "; ".join(dup_msg[:3]))

check("出厂语法门（产品沙盘 JS 可编译）",
      isinstance(f.get("_gate"), dict) and f["_gate"].get("status") == "ran"
      and f["_gate"].get("fails") == [], str(f.get("_gate")))

# 门的结果必须落盘：只活在内存里，报告和下一个 agent 就看不到"这次到底跑没跑门"（原则 47 的假安全感）
_saved_findings = json.loads((_fixture_out / "findings.json").read_text(encoding="utf-8"))
check("语法门结果落进 findings.json（不是只活在内存）",
      (_saved_findings.get("_gate") or {}).get("status") == "ran",
      str(_saved_findings.get("_gate", "<缺 _gate 键>")))


def _gate_without_node():
    """把 PATH 清空再调语法门：要的是「没跑成 + 原因」，不是崩。"""
    p = Path(tempfile.mkdtemp()) / "page.html"
    p.write_text("<script>const a = 1;</script>", encoding="utf-8")
    old = os.environ.get("PATH", "")
    try:
        os.environ["PATH"] = ""
        try:
            return vibe_lens.js_gate(p)
        except Exception as e:  # 崩掉本身就是被断言的失败，不往上报
            return f"THREW {type(e).__name__}"
    finally:
        os.environ["PATH"] = old


_g_no_node = _gate_without_node()
check("没装 node 时语法门说「没跑成」而不是崩",
      isinstance(_g_no_node, dict) and _g_no_node.get("status") == "missing"
      and "node" in (_g_no_node.get("reason") or ""), str(_g_no_node))

_bad_page = Path(tempfile.mkdtemp()) / "bad.html"
_bad_page.write_text("<script>const a = ;</script>", encoding="utf-8")
_g_bad = vibe_lens.js_gate(_bad_page)
check("语法门抓得住坏 JS（status=ran + fails 非空）",
      isinstance(_g_bad, dict) and _g_bad.get("status") == "ran"
      and len(_g_bad.get("fails") or []) == 1, str(_g_bad))


# ---- TS/JS 探测器（池 4）：换一门语言，判据一个都不动 ----
# 为什么先写这一段：Dart 能用档是"读 pubspec + lib/"，TS 是另一套读法（package.json + src/、
# import 语法、.js→.ts 映射、裸包名跨包）。这一节不验新判据，只验"同一份判据在另一门语言上
# 给出同样的答案"——所以每格都拿已知答案钉死。
_ts_fix = ROOT / "testdata" / "fixture-ts"
_ts_out = Path(tempfile.mkdtemp()) / "out"
f_ts = vibe_lens.scan(_ts_fix, _ts_out, analyze=False,
                      labels_path=Path(tempfile.mkdtemp()) / "l.json",
                      rules_path=Path(tempfile.mkdtemp()) / "r.json")
_tt = f_ts["totals"]
_ts_graph = json.loads((_ts_out / "graph.json").read_text(encoding="utf-8"))
_ts_edges = {(e["source"], e["target"]) for e in _ts_graph["edges"]}
check("TS：两个 npm workspace 包，名字取自 package.json（不是目录名）",
      f_ts["packages"] == ["@tsfix/app", "@tsfix/core"], str(f_ts["packages"]))
check("TS：源文件只算包内源码（node_modules/ 与 dist/ 里的 .ts 不算）",
      _tt.get("source_files") == 14, str(_tt))
check("名字换了：totals 只有 source_files，不再有 dart_files（一件事一个表示）",
      "source_files" in _tt and "dart_files" not in _tt, str(sorted(_tt)))
check("TS：入口两条路都算数（package.json 的 main + 根 scripts 按路径点名的 cli.ts）",
      sorted(n["id"] for n in _ts_graph["nodes"] if n["status"] == "entry")
      == ["packages/app/src/cli.ts", "packages/app/src/index.ts", "packages/core/src/index.ts"],
      str([(n["id"], n["status"]) for n in _ts_graph["nodes"] if n["status"] == "entry"]))
check("TS：三种相对写法都成边（./x.ts / ./x.js→x.ts / ./dir→dir/index.ts）",
      ("packages/app/src/chain_a.ts", "packages/app/src/chain_b.ts") in _ts_edges
      and ("packages/app/src/uses_dir.ts", "packages/app/src/lib/index.ts") in _ts_edges,
      str(sorted(_ts_edges)))
check("TS：跨包 import（@tsfix/core）成边，收到那个包的 main",
      ("packages/app/src/index.ts", "packages/core/src/index.ts") in _ts_edges, str(sorted(_ts_edges)))
check("TS：export … from 与 export type … from 也是边（core/index → core/x.ts）",
      ("packages/core/src/index.ts", "packages/core/src/x.ts") in _ts_edges, str(sorted(_ts_edges)))
check("TS：死码三态各就各位（孤儿 2 / 传递死码 1 / 仅测试引用 1）",
      f_ts["orphans"] == ["packages/app/src/chain_a.ts", "packages/app/src/orphan.ts"]
      and [d["file"] for d in f_ts["transitive_dead"]] == ["packages/app/src/chain_b.ts"]
      and f_ts["test_only"] == ["packages/app/src/only_tests.ts"],
      f"orphans={f_ts['orphans']} transitive={f_ts['transitive_dead']} test_only={f_ts['test_only']}")
check("TS：克隆检测照旧（dup_a ↔ dup_b，8 行跨文件）",
      len([c for c in f_ts["clones_human"] if c["cross_file"]]) == 1,
      str([(c["id"], c["span"]) for c in f_ts["clones_human"]]))
check("TS：板块 = 目录，小目录（lib/、generated/）收拢进 src；包外脚本自成 scripts 板块",
      [m["module"] for m in f_ts["modules"]] == ["packages/app/src", "packages/core/src", "scripts"],
      str([m["module"] for m in f_ts["modules"]]))
check("TS：生成物打标同一把尺子（路径里带 /generated/）",
      f_ts["generated_files"] == ["packages/app/src/generated/gen_contract.ts"],
      str(f_ts["generated_files"]))
check("TS：只读审计把 .ts 与 package.json 也算进指纹（否则「写 0 字节」是空头支票）",
      f_ts["scan_stats"]["files_fingerprinted"] == 21 and f_ts["scan_stats"]["read_only_verified"],
      str(f_ts["scan_stats"]))
_th = f_ts.get("health") or {}
_tnum = {n.get("key"): n for n in _th.get("numbers") or []}
check("TS：健康摘要照旧（死码 4 · 重复 1 · 结构 0 且红线未测）",
      (_tnum.get("dead") or {}).get("value") == 4 and (_tnum.get("dup") or {}).get("value") == 1
      and (_tnum.get("risk") or {}).get("value") == 0
      and (_tnum.get("risk") or {}).get("unmeasured") == ["redline"],
      str({k: (v.get("value"), v.get("level")) for k, v in _tnum.items()}))
check("TS：反查也是同一套（命中 + 受影响测试）",
      [h["file"] for h in vibe_lens.trace_query(_ts_fix, "ONLY_TESTS")["hits"]]
      == ["packages/app/src/only_tests.ts"]
      and vibe_lens.trace_query(_ts_fix, "ONLY_TESTS")["impact"]["tests"]
      == ["packages/app/test/app.test.ts"],
      str(vibe_lens.trace_query(_ts_fix, "ONLY_TESTS")["impact"]))

# ---- 包外依赖者接线（TS 第二刀）：根 scripts/ 里的脚本 import 了产品代码，就得在图里 ----
# 痛点：soulbridge 根 scripts/*.mjs 有 55 个、包外共 117 个，以前只报数不进图——
# 改一个共享模块，看不出会波及哪些脚本。四条边界都钉死：
#   ① 依赖产品代码的包外文件进图（status=outside，板块=目录）；② 它→产品的边真的在；
#   ③ 它自己的死活**不判**（脚本常由命令行点名，没有 import 它是正常的），也不进包内文件数；
#   ④ 反查能顺着这条边往上走（改 util.ts 要能问到 scripts/inspect.ts）。
_ts_nodes = {n["id"]: n for n in _ts_graph["nodes"]}
_ts_search = f_ts.get("search") or {}
_out = f_ts.get("outside") or {}
check("TS 包外：依赖产品代码的脚本进图（status=outside、板块=目录）",
      (_ts_nodes.get("scripts/inspect.ts") or {}).get("status") == "outside"
      and (_ts_nodes.get("scripts/inspect.ts") or {}).get("module") == "scripts",
      str(_ts_nodes.get("scripts/inspect.ts")))
check("TS 包外：自成一体（不 import 产品代码）只报数、不进图",
      "scripts/loose.mjs" not in _ts_nodes
      and (_out.get("total"), _out.get("connected"), _out.get("unconnected")) == (3, 1, 2),
      f"outside={_out} node_ids={sorted(_ts_nodes)[-3:]}")
check("TS 包外：脚本的叶子帮手（自己不 import 产品代码）不进图",
      "scripts/helper.ts" not in _ts_nodes, str(sorted(_ts_nodes)))
_dangling = [(e["source"], e["target"]) for e in _ts_graph["edges"]
             if e["source"] not in _ts_nodes or e["target"] not in _ts_nodes]
check("TS 包外：图上没有悬空边（边两端都必须是节点——否则沙盘整页崩，2026-12-06 真踩过）",
      not _dangling, str(_dangling[:3]))
check("TS 包外：files 清单 = 图上的节点（一个不多一个不少，对比与图不能各说一套）",
      set(f_ts.get("files") or []) == set(_ts_nodes),
      f"only_files={sorted(set(f_ts.get('files') or []) - set(_ts_nodes))} "
      f"only_nodes={sorted(set(_ts_nodes) - set(f_ts.get('files') or []))}")

# ---- 独立眼线（tsc --noEmit）：TS 的第二双眼睛 ----
# 为什么要有：图能算"谁引用谁"，算不出"类型对不对"。Dart 有 dart analyze，TS 必须有 tsc；
# 而且三种状态必须分开说：跑到没报 / 跑到失败（超时、退出码异常）/ 根本没装（都不是"没问题"）。
_eye = Path(tempfile.mkdtemp())

def _eye_pkg(name, tsc_js=None):
    root = _eye / name
    (root / "src").mkdir(parents=True)
    (root / "package.json").write_text(json.dumps({"name": name, "private": True, "type": "module"}),
                                       encoding="utf-8")
    (root / "tsconfig.json").write_text('{"compilerOptions": {"strict": true}}', encoding="utf-8")
    (root / "src" / "index.ts").write_text("export const a: string = 1;\n", encoding="utf-8")
    if tsc_js is not None:
        t = root / "node_modules" / "typescript" / "bin" / "tsc"
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text(tsc_js, encoding="utf-8")
    return root

_eye_pkg("noeye")
_eye_pkg("clean", "process.exit(0);\n")
_eye_pkg("bad", "console.log(\"src/index.ts(1,14): error TS2322: Type 'number' is not assignable to type 'string'.\");\n"
                "process.exit(2);\n")
_eye_pkg("crash", "console.error('boom');\nprocess.exit(1);\n")
_eye_pkg("slow", "setTimeout(() => {}, 60000);\n")

def _scan_eye(name):
    return vibe_lens.scan(_eye / name, Path(tempfile.mkdtemp()) / "o", analyze=True,
                          labels_path=Path(tempfile.mkdtemp()) / "l.json",
                          rules_path=Path(tempfile.mkdtemp()) / "r.json")

f_noeye, f_clean, f_bad, f_crash = (_scan_eye(n) for n in ("noeye", "clean", "bad", "crash"))
_old_ts_timeout = getattr(vibe_lens, "TS_ANALYZE_TIMEOUT", None)
vibe_lens.TS_ANALYZE_TIMEOUT = 1
f_slow = _scan_eye("slow")
if _old_ts_timeout is not None:
    vibe_lens.TS_ANALYZE_TIMEOUT = _old_ts_timeout
check("TS 眼线：没装 tsc 时说「没装」，不是「没有类型错误」",
      f_noeye.get("analyzer_ran") is False
      and any(e.get("status") == "missing" for e in (f_noeye.get("analyzer_errors") or []))
      and (f_noeye.get("analyzer_findings") or []) == [],
      str(f_noeye.get("analyzer_errors")))
check("TS 眼线：跑完没报 = ran True + 0 条（与「没装」是两件事）",
      f_clean.get("analyzer_ran") is True and (f_clean.get("analyzer_findings") or []) == [],
      f"ran={f_clean.get('analyzer_ran')} errs={f_clean.get('analyzer_errors')}")
check("TS 眼线：类型错误带 file/line/code（能回源，不是一句话）",
      [(x.get("file"), x.get("line"), x.get("code")) for x in (f_bad.get("analyzer_findings") or [])]
      == [("src/index.ts", 1, "TS2322")], str(f_bad.get("analyzer_findings")))
check("TS 眼线：跑崩了（退出码 1、无诊断）= failed 并写清原因",
      f_crash.get("analyzer_ran") is False
      and any(e.get("status") == "failed" for e in (f_crash.get("analyzer_errors") or [])),
      str(f_crash.get("analyzer_errors")))
check("TS 眼线：超时 = 说「超时」，不冒充「通过」",
      any("超时" in str(e) for e in (f_slow.get("analyzer_errors") or [])),
      str(f_slow.get("analyzer_errors")))
check("独立眼线的旧名字退场（analyzer_unused / analyzer_note 不是换个地方接着用）",
      "analyzer_unused" not in f_bad and "analyzer_note" not in f_bad)

# ---- 能力清单（2026-12-07 用户拍板：成熟工具不进包，做成"你装了我才用"；没装就报缺哪块） ----
# 为什么单列一份：用户要能一眼看出"哪些检查现在没上岗、装上就能补"，而不是面对一个"0 条"猜。
_cap = {c["key"]: c for c in (f_ts.get("capabilities") or [])}
check("能力清单：每项都有 status 与说明（空着不算）",
      _cap and all(c.get("label") and c.get("status") and c.get("hint") is not None for c in _cap.values()),
      str(sorted(_cap)))
check("能力清单：没装的工具如实说 missing 并给装法（不许说成「跑了 0 条」）",
      (_cap.get("security.secrets") or {}).get("status") == "missing"
      and len((_cap.get("security.secrets") or {}).get("hint") or "") > 0,
      str(_cap.get("security.secrets")))
_f_inst = vibe_lens.scan(_eye / "bad", Path(tempfile.mkdtemp()) / "o", analyze=False,
                         labels_path=Path(tempfile.mkdtemp()) / "l.json",
                         rules_path=Path(tempfile.mkdtemp()) / "r.json")
_inst = {c["key"]: c for c in (_f_inst.get("capabilities") or [])}
check("能力清单：工具装了但没跑 → installed（不许说 ran）",
      (_inst.get("logic.types") or {}).get("status") == "installed", str(_inst.get("logic.types")))
_cap_bad = {c["key"]: c for c in (f_bad.get("capabilities") or [])}
check("能力清单：跑过类型检查 → ran，且与独立眼线状态对得上",
      (_cap_bad.get("logic.types") or {}).get("status") == "ran"
      and f_bad.get("analyzer_ran") is True,
      f"cap={_cap_bad.get('logic.types')} ran={f_bad.get('analyzer_ran')}")
check("TS 包外：边真的接上了（scripts/inspect.ts → packages/app/src/index.ts）",
      ("scripts/inspect.ts", "packages/app/src/index.ts") in _ts_edges)
check("TS 包外：不当死码、不进包内文件数（只算依赖者，不判它自己的死活）",
      "scripts/inspect.ts" not in (f_ts.get("orphans") or []) + (f_ts.get("test_only") or [])
      + [d.get("file") for d in (f_ts.get("transitive_dead") or [])]
      and _tt.get("source_files") == 14,
      f"orphans={f_ts.get('orphans')} test_only={f_ts.get('test_only')} source_files={_tt.get('source_files')}")
check("TS 包外：反查能顺着这条边往上走（改 util.ts 会波及 scripts/inspect.ts）",
      "scripts/inspect.ts" in vibe_lens.trace_query(_ts_fix, "helper")["impact"]["files"],
      str(vibe_lens.trace_query(_ts_fix, "helper")["impact"]))
check("TS 包外：沙盘反查与命令行同一份口径（页面也知道哪些是包外依赖者）",
      _ts_search.get("outside") == 1, str(_ts_search))
check("TS 包外：摘要备注说清「接了几个、没接几个」（空样本不是判决）",
      any("包外" in n for n in _th.get("notes") or []), str(_th.get("notes")))
# 多语言仓（README 承诺的"统一模型 + 分区同图"）：两门语言的包放进同一个仓，判据共用一份图。
_mix = Path(tempfile.mkdtemp()) / "mixedrepo"
shutil.copytree(FIXTURE, _mix / "dartpkg")
shutil.copytree(_ts_fix, _mix / "tsrepo")
f_mix = vibe_lens.scan(_mix, Path(tempfile.mkdtemp()) / "out", analyze=False,
                       labels_path=Path(tempfile.mkdtemp()) / "l.json",
                       rules_path=Path(tempfile.mkdtemp()) / "r.json")
check("多语言仓：Dart 与 TS 分区同图（两门语言一起扫，判据共用一份边）",
      f_mix["languages"] == ["dart", "ts"]
      and f_mix["totals"]["source_files"] == 21
      and {"fixture_app", "@tsfix/app", "@tsfix/core"} <= set(f_mix["packages"]),
      f"langs={f_mix.get('languages')} files={(f_mix.get('totals') or {}).get('source_files')} "
      f"pkgs={f_mix.get('packages')}")
shutil.rmtree(_mix.parent, ignore_errors=True)

# ---- 死码分类：只被测试引用的文件必须是"黄色候选"，不许当成零引用孤儿 ----
# 2026-12-03 在 koi 上抓到的真事故：category_browse_page.dart 只被两个检查脚本 import，
# 却被报成"零引用孤儿"（红）。根因是测试的 import 根本没进图，所以 test_only 永远是 0。
tr_root = Path(tempfile.mkdtemp()) / "testref"
(tr_root / "lib").mkdir(parents=True)
(tr_root / "test").mkdir()
(tr_root / "pubspec.yaml").write_text("name: testref\n", encoding="utf-8")
(tr_root / "lib" / "main.dart").write_text("import 'live.dart';\nvoid main() {}\n", encoding="utf-8")
(tr_root / "lib" / "live.dart").write_text("String live() => 'L';\n", encoding="utf-8")
(tr_root / "lib" / "only_tests.dart").write_text("String ot() => 'OT';\n", encoding="utf-8")
(tr_root / "test" / "a_test.dart").write_text(
    "import 'package:testref/only_tests.dart';\nvoid main() {}\n", encoding="utf-8")
f_tr = vibe_lens.scan(tr_root, Path(tempfile.mkdtemp()) / "out", analyze=False,
                      labels_path=Path(tempfile.mkdtemp()) / "l.json",
                      rules_path=Path(tempfile.mkdtemp()) / "r.json")
check("只被测试引用 = 黄色候选（不是零引用孤儿）",
      f_tr["orphans"] == [] and f_tr["test_only"] == ["lib/only_tests.dart"],
      f"orphans={f_tr['orphans']} test_only={f_tr['test_only']}")

# 只读边界（边界 6 / 规则 10）：产物目录落在目标仓内必须被拒——
# 体检仪不咬病人；把它变成机器判据，不靠"我记得只读"的自觉。
tmp = Path(tempfile.mkdtemp())
shutil.copytree(FIXTURE, tmp / "fixture")
inside = (tmp / "fixture") / "_out_guard"
try:
    vibe_lens.scan(tmp / "fixture", inside, analyze=False)
    guard_ok = False
    print("      scan 没有拒绝目标仓内的产物目录（会往病人身上写东西）")
except ValueError:
    guard_ok = True
finally:
    shutil.rmtree(tmp, ignore_errors=True)
check("目标仓内禁止写产物（越界即拒绝）", guard_ok)

# ---- 功能反查（--trace）：关键词 → 命中文件 → 反向 import 闭包 → 受影响的测试 ----
# 断言重点不是"有个结果"，而是三件会骗人的事：① 闭包只算一层（漏掉传递依赖）
# ② 命中照单全收（说"命中 7 个"却只列 5 个，取舍不可见）③ 空关键词/零命中混为一谈。
check("反查入口存在（trace_query）", hasattr(vibe_lens, "trace_query"))

if hasattr(vibe_lens, "trace_query"):
    def _pkg(root, name, files):
        (root / "pubspec.yaml").parent.mkdir(parents=True, exist_ok=True)
        (root / "pubspec.yaml").write_text(f"name: {name}\n", encoding="utf-8")
        for relp, text in files.items():
            p = root / relp
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")

    tr = vibe_lens.trace_query(FIXTURE, "dup")
    hit_files = [h["file"] for h in tr["hits"]]
    check("反查命中：路径命中与内容命中都算（dup_a/dup_b，main 因调用点也在）",
          {"lib/dup_a.dart", "lib/dup_b.dart", "lib/main.dart"} <= set(hit_files), str(hit_files))
    check("路径命中排在纯内容命中之前（打分的意义）",
          hit_files.index("lib/dup_a.dart") < hit_files.index("lib/main.dart"), str(hit_files))
    check("反查闭包：import 它们的文件在内（main）",
          tr["impact"]["files"] == ["lib/main.dart"], str(tr["impact"]))
    check("命中带枢纽信号（dup_a 被 1 个文件直接引用）",
          [h["fan_in"] for h in tr["hits"] if h["file"] == "lib/dup_a.dart"] == [1], str(tr["hits"]))

    troot = Path(tempfile.mkdtemp())
    # 变异钩子（mutate_check M5）：掐断 api→store，闭包若仍报"传递到了 main"就是没牙
    api_body = ("String apiName() => 'api';\n" if os.environ.get("VL_TRACE_CHAIN_BROKEN")
                else "import 'store.dart';\nString apiName() => 'api';\n")
    _pkg(troot / "chain", "chain", {
        "lib/main.dart": "import 'api.dart';\nvoid main() {}\n",
        "lib/api.dart": api_body,
        "lib/store.dart": "String storeName() => 'NEEDLE_STORE';\n",
        "test/store_test.dart": "import 'package:chain/store.dart';\nvoid main() {}\n",
    })
    tr2 = vibe_lens.trace_query(troot, "NEEDLE_STORE")
    check("反查闭包是传递的（store ← api ← main 全在内，不只一层）",
          tr2["impact"]["files"] == ["chain/lib/api.dart", "chain/lib/main.dart"], str(tr2["impact"]))
    check("反查点名受影响测试（chain/test/store_test.dart，按 package: 解析）",
          tr2["impact"]["tests"] == ["chain/test/store_test.dart"], str(tr2["impact"]))

    _pkg(troot / "cap", "cap", {f"lib/f{i}.dart": f"/// FILLER {i}\nString f{i}() => 'x';\n"
                                for i in range(1, 8)})
    tr3 = vibe_lens.trace_query(troot, "FILLER")
    check("命中超上限时取舍可见（列 5 个 + 被舍 2 个）",
          len(tr3["hits"]) == 5 and tr3["hits_dropped"] == 2,
          str({k: tr3[k] for k in ("hits_matched", "hits_dropped")}))

    # 打分：内容出现 5 处的 zzz 必须压过"路径命中 + 内容 1 处"（4 分）的 kern。
    # 按文件名排会是 kern 在前——这条专抓"排序退化成按名字排"。
    _pkg(troot / "score", "score", {
        "lib/kern.dart": "String kfn() => 'kern';\n",
        "lib/zzz.dart": "/// kern kern kern kern kern\nconst z = 1;\n",
    })
    tr4 = vibe_lens.trace_query(troot, "kern")
    check("命中按分数排（内容 5 处压过路径命中 4 分）",
          [h["file"] for h in tr4["hits"]] == ["score/lib/zzz.dart", "score/lib/kern.dart"],
          str([(h["file"], h["score"]) for h in tr4["hits"]]))

    # 反向图的范围：tool/ 脚本也是依赖者（只算 lib 会低估近四成，koi 实测），测试要单列。
    _pkg(troot / "wide", "wide", {
        "lib/core.dart": "String coreFn() => 'TOOLWORD';\n",
        "lib/generated/g.dart": "/// TOOLWORD 由生成器写入\nconst g = 1;\n",
        "tool/probe.dart": "import '../lib/core.dart';\nvoid main() {}\n",
        "bin/run.dart": "import 'package:wide/core.dart';\nvoid main() {}\n",
        "test/core_test.dart": "import 'package:wide/core.dart';\nvoid main() {}\n",
    })
    tr5 = vibe_lens.trace_query(troot, "TOOLWORD")
    check("反向闭包覆盖 tool/ 与 bin/ 脚本（只算 lib 会漏掉它们）",
          tr5["impact"]["files"] == ["wide/bin/run.dart", "wide/tool/probe.dart"], str(tr5["impact"]))
    check("fan_in 含脚本/测试，但另外记下其中几个是它们（数字要对得上账）",
          [(h["fan_in"], h["fan_in_side"]) for h in tr5["hits"]
           if h["file"] == "wide/lib/core.dart"] == [(3, 3)], str(tr5["hits"]))
    check("受影响的测试单列，不混进业务文件数字",
          tr5["impact"]["tests"] == ["wide/test/core_test.dart"], str(tr5["impact"]))
    check("生成物命中被标记（lib/generated/g.dart）",
          [h["generated"] for h in tr5["hits"] if h["file"] == "wide/lib/generated/g.dart"] == [True],
          str(tr5["hits"]))
    check("零命中是'没找到'（不抛错，命中为空）",
          vibe_lens.trace_query(FIXTURE, "zzz_never_appears")["hits"] == [])
    try:
        vibe_lens.trace_query(FIXTURE, "   ")
        empty_ok = False
    except ValueError:
        empty_ok = True
    check("空关键词要抛错（不许冒充'没命中'）", empty_ok)
    shutil.rmtree(troot, ignore_errors=True)

# ---- 生成物打标（koi 的 agent 第 3 轮反馈）----
# 生成器写的代码不是人写的：它扇入天然很大（契约/常量表/客户端），混进"枢纽候选"里
# 等于每轮都喊一次假警报。判据由 koi 给出，两半各一条：
#   ① 路径里带 /generated/ 段（优先，不用读文件）
#   ② 否则看头部 3 行有没有 GENERATED 标记（生成器都爱在头几行盖这个章）
# 打标 ≠ 过滤：文件仍在扫描里（总数不变），只是不进"人工枢纽候选"，单列一栏。
def _mkrepo(root, name, files):
    (root / "pubspec.yaml").parent.mkdir(parents=True, exist_ok=True)
    (root / "pubspec.yaml").write_text(f"name: {name}\n", encoding="utf-8")
    for relp, text in files.items():
        p = root / relp
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

GEN_MARK = ("// GENERATED CODE - DO NOT MODIFY BY HAND\n"
            if not os.environ.get("VL_GEN_MARKERS_OFF")
            else "// 变异 M7：生成物标记被摘掉（判据若真在看标记，打标那几条必须红）\n")
BODY_A = "".join(f"String ga{i}() => 'GEN_A_{i}';\n" for i in range(1, 9))   # 8 行 = 克隆窗口
BODY_B = "".join(f"String gb{i}() => 'GEN_B_{i}';\n" for i in range(1, 9))
gfiles = {
    "lib/main.dart": "import 'hub.dart';\nvoid main() {}\n",
    "lib/hub.dart": "String hub() => 'HUB';\n",
    "lib/generated/gen_contract.dart": "String contract() => 'CONTRACT';\n",
    "lib/contract_types.dart": GEN_MARK + "String types() => 'GENWORD';\n",
    # 近失：标记落在第 4 行 / 小写 generated —— 都不算生成物。
    # 只认前 3 行的 GENERATED，是故意的：错判成生成物会把它从枢纽候选里**藏起来**，
    # 漏判只会多一条可见的噪声。两个方向的代价不对等，所以判据取严的那一侧。
    "lib/almost.dart": "// a\n// b\n// c\n// GENERATED 但已经第 4 行了\nString almost() => 'GENWORD';\n",
    "lib/lower.dart": "// generated by a tool\nString lower() => 'GENWORD';\n",
    # 克隆 A：同一段代码，两个都是生成物（一个靠路径、一个靠标记）
    "lib/generated/gen_dup.dart": BODY_A,
    "lib/marked_dup.dart": GEN_MARK + BODY_A,
    # 克隆 B：生成物 + 人写的混在一起 → 不是"全生成物"，要按人工代码看
    "lib/generated/gen_dup2.dart": BODY_B,
    "lib/plain_dup.dart": BODY_B,
}
for _i in range(1, 13):
    gfiles[f"lib/use{_i:02d}.dart"] = ("import 'hub.dart';\nimport 'generated/gen_contract.dart';\n"
                                       f"import 'contract_types.dart';\nString u{_i}() => 'U';\n")
_groot = Path(tempfile.mkdtemp()) / "genfix"
_mkrepo(_groot, "genfix", gfiles)
f_g = vibe_lens.scan(_groot, Path(tempfile.mkdtemp()) / "out", analyze=False,
                     labels_path=Path(tempfile.mkdtemp()) / "l.json",
                     rules_path=Path(tempfile.mkdtemp()) / "r.json")
want_gen = ["lib/contract_types.dart", "lib/generated/gen_contract.dart",
            "lib/generated/gen_dup.dart", "lib/generated/gen_dup2.dart",
            "lib/marked_dup.dart"]
check("生成物打标：路径 /generated/ 与头部 GENERATED 都算（标记只认前 3 行、大小写不猜）",
      f_g.get("generated_files") == want_gen, str(f_g.get("generated_files")))
check("打标不等于过滤：生成物仍在扫描里（总数不变，只是不进人工枢纽）",
      f_g["totals"].get("source_files") == 22, str(f_g["totals"]))
gen_hubs = {h["file"]: h["fan_in"] for h in f_g["rules"].get("hubs_generated") or []}
sig_hubs = [s["file"] for s in f_g["signals"] if s["kind"] == "hub"]
check("枢纽候选默认排除生成物，生成物枢纽单列（扇入照样报出来）",
      gen_hubs == {"lib/contract_types.dart": 12, "lib/generated/gen_contract.dart": 12}
      and sig_hubs == ["lib/hub.dart"], f"gen={gen_hubs} sig={sig_hubs}")
check("全生成物的克隆簇被单列（不计入人工克隆，两个成员各靠一条判据）",
      f_g["clones_generated_count"] == 1
      and not any(m["file"] in ("lib/generated/gen_dup.dart", "lib/marked_dup.dart")
                  for c in f_g["clones_human"] for m in c["members"]),
      f"count={f_g['clones_generated_count']} human={[c['id'] for c in f_g['clones_human']]}")
_mixed = [c for c in f_g["clones_human"] if "lib/plain_dup.dart" in {m["file"] for m in c["members"]}]
check("生成物与人写代码混在同一簇 → 不算全生成物（按人工代码看）",
      bool(_mixed) and _mixed[0]["all_generated"] is False, str(_mixed[:1]))
# 认领生成物枢纽必须仍然生效：koi 的真实规则库里 A1 就是认领 contract_types.dart。
# 排除出候选之后如果它变成"空洞认领"，等于逼用户删掉一条正确的判断（规则 12）。
_grules = Path(tempfile.mkdtemp()) / "r.json"
vibe_lens.set_rule(_grules, _groot, "ack-hub: lib/contract_types.dart = 生成的契约，扇入大是设计如此",
                   by="test")
f_ga = vibe_lens.scan(_groot, Path(tempfile.mkdtemp()) / "out", analyze=False,
                      labels_path=Path(tempfile.mkdtemp()) / "l.json", rules_path=_grules)
_acked_gen = [h for h in (f_ga["rules"].get("hubs_generated") or [])
              if h["file"] == "lib/contract_types.dart"]
check("认领生成物枢纽仍然生效，不会退化成空洞认领",
      bool(_acked_gen) and _acked_gen[0]["acked"] is True and f_ga["rules"]["orphan_acks"] == [],
      f"gen={_acked_gen} orphan={f_ga['rules']['orphan_acks']}")
_trg = {h["file"]: h["generated"] for h in vibe_lens.trace_query(_groot, "GENWORD")["hits_all"]}
check("反查里的生成物标记走同一把尺子（标记在第 4 行、小写都不算）",
      _trg.get("lib/contract_types.dart") is True and _trg.get("lib/almost.dart") is False
      and _trg.get("lib/lower.dart") is False, str(_trg))
shutil.rmtree(_groot.parent, ignore_errors=True)

# ---- 前后对比（--diff）：按 id 给「已解决 / 新增 / 恶化」 ----
# koi 的问题："克隆零增长能不能当指标？"——只比总数看不出来"消掉一个又长出一个"。
# 所以按身份比：克隆用内容 id、死码与枢纽用仓内路径、环用 (kind, 成员)、红线用 (规则, 边)。
BODY_C = "".join(f"String cl{i}() => 'CL_{i}';\n" for i in range(1, 9))
BODY_D = "".join(f"String cm{i}() => 'CM_{i}';\n" for i in range(1, 9))
_droot = Path(tempfile.mkdtemp()) / "difffix"
_dv1 = {
    "lib/main.dart": "import 'hub.dart';\nimport 'was_ok.dart';\nvoid main() {}\n",
    "lib/hub.dart": "String hub() => 'HUB';\n",
    "lib/was_ok.dart": "String wasOk() => 'OK';\n",                       # v2 断线 → 老文件变死码（真退化）
    "lib/orphan.dart": "String orphan() => 'O';\n",                       # 零引用孤儿
    "lib/chain_a.dart": "import 'chain_b.dart';\nString chainA() => 'CA';\n",  # 孤儿
    "lib/chain_b.dart": "String chainB() => 'CB';\n",                     # 传递死码（被死掉的 chain_a 引用）
    "lib/dup_a.dart": BODY_C,                                             # 克隆（8 行）
    "lib/dup_b.dart": BODY_C,
}
for _i in range(1, 10):
    _dv1[f"lib/u{_i:02d}.dart"] = f"import 'hub.dart';\nString u{_i}() => 'U';\n"
_mkrepo(_droot, "difffix", _dv1)
_dtmp = lambda: Path(tempfile.mkdtemp())
_prev = vibe_lens.scan(_droot, _dtmp() / "out", analyze=False,
                       labels_path=_dtmp() / "l.json", rules_path=_dtmp() / "r.json")
_prev_file = _dtmp() / "prev.json"
_prev_file.write_text(json.dumps(_prev, ensure_ascii=False), encoding="utf-8")

# v2：修掉孤儿 + 拆掉克隆 + 把死码链接线救活 + 让 was_ok 断线 + 给枢纽添 4 个引用者 + 新增一个孤儿
(_droot / "lib" / "orphan.dart").unlink()
(_droot / "lib" / "dup_b.dart").unlink()
(_droot / "lib" / "main.dart").write_text(
    "import 'hub.dart';\nimport 'chain_a.dart';\nvoid main() {}\n", encoding="utf-8")
(_droot / "lib" / "new_orphan.dart").write_text("String nw() => 'N';\n", encoding="utf-8")
for _i in (10, 11, 12, 13):
    (_droot / "lib" / f"u{_i}.dart").write_text(f"import 'hub.dart';\nString u{_i}() => 'U';\n",
                                                encoding="utf-8")
(_droot / "lib" / "dup_c.dart").write_text(BODY_D, encoding="utf-8")
(_droot / "lib" / "dup_d.dart").write_text(BODY_D, encoding="utf-8")
_cur = vibe_lens.scan(_droot, _dtmp() / "out", analyze=False,
                      labels_path=_dtmp() / "l.json", rules_path=_dtmp() / "r.json",
                      diff_path=_prev_file)
_d = _cur.get("diff") or {}
_cl = _d.get("clones") or {}
check("对比：克隆按内容 id 认出「旧簇消失、新簇出现」",
      [c["id"] for c in _cl.get("resolved") or []] == [_prev["clones_human"][0]["id"]]
      and [c["id"] for c in _cl.get("new") or []] == [_cur["clones_human"][0]["id"]]
      and _cl.get("grew") is True, str(_cl))
check("对比：删掉的孤儿与救活的孤儿分开算（一个是删除，一个是修好）",
      [(x["file"], x["before"], x["after"]) for x in (_d.get("dead") or {}).get("removed") or []]
      == [("lib/dup_b.dart", "orphan", "ok"), ("lib/orphan.dart", "orphan", "ok")]
      and sorted((x["file"], x["before"], x["after"])
                 for x in (_d.get("dead") or {}).get("fixed") or [])
      == [("lib/chain_a.dart", "orphan", "ok"), ("lib/chain_b.dart", "dead", "ok")],
      str(_d.get("dead")))
check("对比：老文件刚断线算「变严重」，不是「新增死码」",
      [(x["file"], x["before"], x["after"])
       for x in (_d.get("dead") or {}).get("worsened") or []] == [("lib/was_ok.dart", "ok", "orphan")],
      str((_d.get("dead") or {}).get("worsened")))
check("对比：新增死码逐个点名（不是只报总数）",
      sorted(x["file"] for x in (_d.get("dead") or {}).get("new") or [])
      == ["lib/dup_c.dart", "lib/dup_d.dart", "lib/new_orphan.dart",
          "lib/u10.dart", "lib/u11.dart", "lib/u12.dart", "lib/u13.dart"],
      str((_d.get("dead") or {}).get("new")))
check("对比：枢纽扇入变大算恶化（10 → 14）",
      [(h["file"], h["fan_in_before"], h["fan_in_after"])
       for h in (_d.get("hubs") or {}).get("worsened") or []] == [("lib/hub.dart", 10, 14)],
      str((_d.get("hubs") or {}).get("worsened")))
# 同一棵树再扫一遍：这才是 koi 要的那个指标——"零增长"必须能被证出来
_cur_file = _dtmp() / "cur.json"
_cur_file.write_text(json.dumps(_cur, ensure_ascii=False), encoding="utf-8")
_same = vibe_lens.scan(_droot, _dtmp() / "out", analyze=False,
                       labels_path=_dtmp() / "l.json", rules_path=_dtmp() / "r.json",
                       diff_path=_cur_file)
_sd = _same.get("diff") or {}
_sdc = _sd.get("clones") or {}
check("同一棵树重扫 = 克隆零增长（这个指标才立得住）",
      _sdc.get("grew") is False
      and _sdc.get("resolved") == []
      and _sd.get("totals") == {"improved": 0, "worsened": 0},
      str(_sd.get("totals")))

# ---- 趋势说成人话（候选池 6）：一句标题 + 按严重度排的几行，且必须能对上账 ----
# 为什么要它：`--diff` 早就能给出数字，但"比上次多了什么少了什么"要人自己从五个分组里拼。
# 三条硬要求：① 点名的必须是真文件（不是只报总数）；② 行按严重度排（红线 > 死码 > 环 > 枢纽 > 克隆）；
# ③ 标题里的数与 totals 对账（规则 51：聚合必须总数 = 各部分之和）。
_st = _d.get("story") or {}
_stl = _st.get("lines") or []
check("趋势人话：新增死码被点名且说清「还有几个」（取舍可见，不是只报总数）",
      any(ln.get("kind") == "dead" and "新出现 7 个" in (ln.get("text") or "")
          and "等 7 个" in (ln.get("text") or "") for ln in _stl), str(_stl))
check("趋势人话：行按严重度排（这个仓有死码/枢纽/克隆三类，顺序就该是它们）",
      [ln.get("kind") for ln in _stl] == ["dead", "hub", "clone"], str([ln.get("kind") for ln in _stl]))
check("趋势人话：枢纽那行带扇入变化（10 → 14）",
      any(ln.get("kind") == "hub" and "10 → 14" in (ln.get("text") or "") for ln in _stl), str(_stl))
check("趋势人话：标题里的改善/恶化与 totals 对账",
      (_st.get("counts") or {}) == {"improved": (_d.get("totals") or {}).get("improved"),
                                    "worsened": (_d.get("totals") or {}).get("worsened")}
      and _st.get("verdict") == _d.get("verdict"), str(_st))
_sst = _sd.get("story") or {}
check("趋势人话：同一棵树重扫说「没多也没少」，不是给一行空话",
      "没多也没少" in (_sst.get("headline") or "") and _sst.get("lines") == [], str(_sst))
check("趋势人话：变化那侧标题点出两者（有增有减也要说清两边）",
      all(w in (_st.get("headline") or "") for w in ("改善", "恶化")), str(_st.get("headline")))

def _bad_prev(payload, name):
    p = _dtmp() / f"{name}.json"
    p.write_text(json.dumps(payload, ensure_ascii=False) if not isinstance(payload, str) else payload,
                 encoding="utf-8")
    try:
        vibe_lens.scan(_droot, _dtmp() / "out", analyze=False,
                       labels_path=_dtmp() / "l.json", rules_path=_dtmp() / "r.json", diff_path=p)
        return False
    except ValueError:
        return True
check("产物形状版本不同不许硬比（字段含义可能变了）",
      _bad_prev({"schema_version": 999, "repo": str(_droot)}, "v999"))
check("不同仓的产物不许比（数字没有共同口径）",
      _bad_prev({"schema_version": _cur["schema_version"], "repo": "C:/elsewhere/otherrepo"}, "other"))
check("坏的旧产物必须抛错，不当成『没有可比对象』",
      _bad_prev("{这不是 json", "bad"))
shutil.rmtree(_droot.parent, ignore_errors=True)

# ---- 共变率：这段重复是"活代码"还是"早就各走各的" ----
# koi 的判断：克隆的价值不在"看起来一样"，而在"改的时候是不是一起改"。
# co_change = 同时改两处 / 改到任一处（近 N 个提交）。两处总是一起改 = 真重复；
# 只有一边动 = 早就独立了。0 次样本必须说"无样本"，不能给 0 分（规则 20）。
def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")

def _commit(repo, msg):
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", msg)

BODY_E = "".join(f"String ea{i}() => 'EA_{i}';\n" for i in range(1, 9))
BODY_F = "".join(f"String fb{i}() => 'FB_{i}';\n" for i in range(1, 9))
_hroot = Path(tempfile.mkdtemp()) / "histfix"
_mkrepo(_hroot, "histfix", {
    "lib/main.dart": "void main() {}\n",
    "lib/pair_a.dart": BODY_E,
    "lib/pair_b.dart": BODY_E,
})
_git(_hroot, "init", "-q")
_commit(_hroot, "c1: 两处重复一起进来")
(_hroot / "lib" / "pair_a.dart").write_text(BODY_E + "String ea9() => 'EA_9';\n", encoding="utf-8")
_commit(_hroot, "c2: 只改 a")
(_hroot / "lib" / "pair_a.dart").write_text(
    BODY_E + "String ea9() => 'EA_9';\nString ea10() => 'EA_10';\n", encoding="utf-8")
(_hroot / "lib" / "pair_b.dart").write_text(BODY_E + "String eb9() => 'EB_9';\n", encoding="utf-8")
_commit(_hroot, "c3: a 和 b 一起改")
(_hroot / "lib" / "pair_b.dart").write_text(
    BODY_E + "String eb9() => 'EB_9';\nString eb10() => 'EB_10';\n", encoding="utf-8")
_commit(_hroot, "c4: 只改 b（a/b 已经各走各的）")
(_hroot / "lib" / "pair_c.dart").write_text(BODY_F, encoding="utf-8")
_commit(_hroot, "c5: 先加 c")
(_hroot / "lib" / "pair_d.dart").write_text(BODY_F, encoding="utf-8")
_commit(_hroot, "c6: 再加 d（c/d 从来没一起改过）")
f_h = vibe_lens.scan(_hroot, _dtmp() / "out", analyze=False,
                     labels_path=_dtmp() / "l.json", rules_path=_dtmp() / "r.json")
_hist = f_h.get("history") or {}
_by_files = {frozenset(m["file"] for m in c["members"]): c for c in f_h["clones_human"]}
_ab = _by_files.get(frozenset({"lib/pair_a.dart", "lib/pair_b.dart"})) or {}
_cd = _by_files.get(frozenset({"lib/pair_c.dart", "lib/pair_d.dart"})) or {}
check("共变率算得对（a/b 碰 4 次其中 2 次同时改 = 0.5；c/d 从未一起改 = 0）",
      (_ab.get("co_change") or {}).get("commits_touching") == 4
      and (_ab.get("co_change") or {}).get("commits_together") == 2
      and abs((_ab.get("co_change") or {}).get("rate", -1) - 0.5) < 1e-9
      and (_cd.get("co_change") or {}).get("rate") == 0.0,
      f"ab={_ab.get('co_change')} cd={_cd.get('co_change')}")
check("克隆列表按共变率排序（一起改的排前面——它才是真该抽的）",
      [(c.get("co_change") or {}).get("rate") for c in f_h["clones_human"]] == [0.5, 0.0],
      str([(c["id"], (c.get("co_change") or {}).get("rate")) for c in f_h["clones_human"]]))
check("历史账目可复算（扫了 6 个提交、窗口与 HEAD 都记下来）",
      _hist.get("available") is True and _hist.get("commits_scanned") == 6
      and _hist.get("window") == 200 and len(_hist.get("head") or "") == 40,
      str(_hist))
# 无样本：窗口收到只有最后一次提交，这对克隆一次都没被碰过 → 必须说"无样本"，不许算成 0
f_h1 = vibe_lens.scan(_hroot, _dtmp() / "out", analyze=False,
                      labels_path=_dtmp() / "l.json", rules_path=_dtmp() / "r.json",
                      history_window=1)
_ab1 = next((c for c in f_h1["clones_human"]
             if {m["file"] for m in c["members"]} == {"lib/pair_a.dart", "lib/pair_b.dart"}), {})
check("没碰过的克隆是「无样本」，不是 0 分（0 样本 = 判不了）",
      (_ab1.get("co_change") or {}).get("commits_touching") == 0
      and (_ab1.get("co_change") or {}).get("rate") is None,
      str(_ab1.get("co_change")))
# 同文件内的重复：文件级共变看不出两段是不是一起改 —— 改用**行区间**取历史（git log -L）
BODY_G = "".join(f"String gc{i}() => 'GC_{i}';\n" for i in range(1, 9))
(_hroot / "lib" / "same_file.dart").write_text(BODY_G + "\n" + BODY_G, encoding="utf-8")
_commit(_hroot, "c7: 同一文件里也放一份重复")
# 只改第一份、第二份不动（同文件内的重复最常见的坏法：各改一边）
_gl = (BODY_G + "\n" + BODY_G).splitlines()
_gl[0] = "String gc1Edited() => 'GC_1';"
(_hroot / "lib" / "same_file.dart").write_text("\n".join(_gl) + "\n", encoding="utf-8")
_commit(_hroot, "c8: 只改第一份")
_gl[0] = "String gc1() => 'GC_1';"
(_hroot / "lib" / "same_file.dart").write_text("\n".join(_gl) + "\n", encoding="utf-8")
_commit(_hroot, "c9: 又把第一份改回去")
# 只出现过一次、从没被改过的同文件重复 = 样本太薄，判不了
BODY_H = "".join(f"String hd{i}() => 'HD_{i}';\n" for i in range(1, 9))
(_hroot / "lib" / "solo_pair.dart").write_text(BODY_H + "\n" + BODY_H, encoding="utf-8")
_commit(_hroot, "c10: 一对从没动过的同文件重复")
f_h2 = vibe_lens.scan(_hroot, _dtmp() / "out", analyze=False,
                      labels_path=_dtmp() / "l.json", rules_path=_dtmp() / "r.json")
_same = next((c for c in f_h2["clones_human"]
              if {m["file"] for m in c["members"]} == {"lib/same_file.dart"}), {})
check("同文件内的重复：按行区间取历史，能看出「只改了一边」",
      (_same.get("co_change") or {}).get("rate") is not None
      and 0 < (_same.get("co_change") or {}).get("rate", 1) < 1
      and (_same.get("co_change") or {}).get("commits_touching", 0) >= 3
      and (_same.get("co_change") or {}).get("commits_together", 0) >= 1,
      str(_same.get("co_change")))
_solo = next((c for c in f_h2["clones_human"]
              if {m["file"] for m in c["members"]} == {"lib/solo_pair.dart"}), {})
check("只碰过 1 次 = 样本太薄，不给分数（1 个样本判不了「一起改」）",
      (_solo.get("co_change") or {}).get("rate") is None
      and "样本太薄" in ((_solo.get("co_change") or {}).get("reason") or ""),
      str(_solo.get("co_change")))
# 行区间历史这个原语本身：改 A 段的提交不该出现在 B 段的名单里
if hasattr(vibe_lens, "git_range_log"):
    _rroot = Path(tempfile.mkdtemp()) / "rangelog"
    _mkrepo(_rroot, "rangelog", {"lib/r.dart": "".join(f"String r{i}() => 'R{i}';\n" for i in range(1, 7))})
    _git(_rroot, "init", "-q")
    _commit(_rroot, "d1: 建文件")
    _rl = (_rroot / "lib" / "r.dart").read_text(encoding="utf-8").splitlines()
    _rl[1] = "String r2() => 'R2-edited';"
    (_rroot / "lib" / "r.dart").write_text("\n".join(_rl) + "\n", encoding="utf-8")
    _commit(_rroot, "d2: 只改第 2 行（A 段）")
    _sha_a = _git(_rroot, "rev-parse", "HEAD").stdout.strip()
    _rl = (_rroot / "lib" / "r.dart").read_text(encoding="utf-8").splitlines()
    _rl[4] = "String r5() => 'R5-edited';"
    (_rroot / "lib" / "r.dart").write_text("\n".join(_rl) + "\n", encoding="utf-8")
    _commit(_rroot, "d3: 只改第 5 行（B 段）")
    _sha_b = _git(_rroot, "rev-parse", "HEAD").stdout.strip()
    _set_a = vibe_lens.git_range_log(_rroot, "lib/r.dart", 1, 3, 200) or set()
    _set_b = vibe_lens.git_range_log(_rroot, "lib/r.dart", 4, 6, 200) or set()
    check("行区间历史认得出「改的是哪一段」（改 A 段的提交不进 B 段名单）",
          _sha_a in _set_a and _sha_a not in _set_b
          and _sha_b in _set_b and _sha_b not in _set_a,
          f"A={sorted(_set_a)} B={sorted(_set_b)}")
    shutil.rmtree(_rroot.parent, ignore_errors=True)
else:
    check("行区间历史入口存在（git_range_log）", False)
# 不是 git 仓：不许崩，也不许假装算出了 0
f_nogit = vibe_lens.scan(FIXTURE, _dtmp() / "out", analyze=False,
                         labels_path=_dtmp() / "l.json", rules_path=_dtmp() / "r.json")
check("非 git 仓：历史不可用要如实说，克隆不给共变率",
      (f_nogit.get("history") or {}).get("available") is False
      and all((c.get("co_change") or {}).get("rate") is None for c in f_nogit["clones_human"]),
      str(f_nogit.get("history")))
shutil.rmtree(_hroot.parent, ignore_errors=True)

# ---- 死码候选的 references：import 图说没人引用它，但名字可能还活在别处 ----
# koi 的 agent 原话：删掉一个文件之前，我想知道有没有测试在**字符串里**点它的名、
# 哪个脚本按路径调它。import 图答不了这个（那不算 import），所以另查一遍文本。
_rref = Path(tempfile.mkdtemp()) / "refsfix"
_mkrepo(_rref, "refsfix", {
    "lib/main.dart": "void main() {}\n",
    "lib/gone.dart": "/// 没人 import 它（这个文件该删）\nclass GoneWidget {\n  const GoneWidget();\n}\n",
    "lib/quiet.dart": "class Quiet {\n  const Quiet();\n}\n",
    "test/cleanup_test.dart": ("import 'package:test/test.dart';\n"
                               "void main() {\n"
                               "  group('清理检查', () {\n"
                               "    test('gone.dart 应该已被删掉', () {\n"
                               "      expect(true, isTrue);\n"
                               "    });\n"
                               "  });\n"
                               "}\n"),
    "tool/probe.dart": "// 这个脚本以前会检查 gone.dart 是否还在\nvoid main() {}\n",
    # 黄色候选（仅测试引用）：它的"点名"就是哪个测试 import 了它、第几行
    "lib/only_tests.dart": "class OnlyTestsHelper {\n  const OnlyTestsHelper();\n}\n",
    "test/only_test.dart": ("import 'package:refsfix/only_tests.dart';\n"
                            "void main() {\n"
                            "  test('helper 还在用', () {});\n"
                            "}\n"),
})
# 再加 6 个脚本点名它：超过上限要能看见"列了几条、总共几条"
for _i in range(1, 7):
    (_rref / "tool").mkdir(parents=True, exist_ok=True)
    (_rref / "tool" / f"probe{_i}.dart").write_text(
        f"// 也检查 gone.dart（{_i}）\nvoid main() {{}}\n", encoding="utf-8")
f_ref = vibe_lens.scan(_rref, _dtmp() / "out", analyze=False,
                       labels_path=_dtmp() / "l.json", rules_path=_dtmp() / "r.json")
_refs = f_ref.get("dead_references") or {}
_gone = _refs.get("lib/gone.dart") or {}
_items = _gone.get("items") or []
check("死码候选点名：测试里那句（含测试名转述）与脚本里的路径都抓得到",
      {i["file"] for i in _items} >= {"test/cleanup_test.dart", "tool/probe.dart"}
      and any(i["file"] == "test/cleanup_test.dart" and i["kind"] == "test"
              and i["test_name"] == "gone.dart 应该已被删掉" for i in _items)
      and any(i["file"] == "tool/probe.dart" and i["kind"] == "name" for i in _items),
      str(_items[:3]))
check("点名清单的行号能回源（那一行上真有它的名字）",
      bool(_items) and all(("gone.dart" in (_rref / i["file"]).read_text(encoding="utf-8").splitlines()[i["line"] - 1])
                           or ("GoneWidget" in (_rref / i["file"]).read_text(encoding="utf-8").splitlines()[i["line"] - 1])
                           for i in _items),
      str([(i["file"], i["line"]) for i in _items]))
check("文件自己提到自己不算引用（否则每个死码文件都会自证还活着）",
      bool(_items) and all(i["file"] != "lib/gone.dart" for i in _items), str(_items))
check("超过上限要报数（列 5 条 + 总共几条），取舍可见",
      _gone.get("count", 0) >= 8 and len(_items) <= 5, f"count={_gone.get('count')} shown={len(_items)}")
check("没人点名的死码给空清单（不是缺字段，也不是报错）",
      "lib/quiet.dart" in _refs and (_refs["lib/quiet.dart"].get("items") or []) == []
      and _refs["lib/quiet.dart"].get("count") == 0, str((_refs or {}).get("lib/quiet.dart")))
_ot = (_refs.get("lib/only_tests.dart") or {}).get("items") or []
check("黄色候选（仅测试引用）点名到「哪个测试、第几行」",
      any(i["file"] == "test/only_test.dart" and i["kind"] == "import" and i["line"] == 1 for i in _ot),
      str(_ot))
shutil.rmtree(_rref.parent, ignore_errors=True)

# ---- 健康摘要（候选池 5）：打开 3 秒 = 三个数字 + 最该看的三个点 ----
# 为什么要有它：池 1–4 把"看得见"做完了，可打开报告还是要自己找先看哪里。
# 摘要只做两件事：① 三个威胁通道各报一个数（死码 / 重复 / 结构）；② 指出最该先看的
# 三个点（带 file:line 级的落点，点得中图）。两条不许糊：**三个数字必须等于各自分量之和**
# （聚合要对账，规则 51），**判不了的说判不了**（没立红线时"0 违规"是假安心，规则 20）。
_hroot = Path(tempfile.mkdtemp()) / "healthfix"
BODY_HA = "".join(f"String ha{i}() => 'HA_{i}';\n" for i in range(1, 9))   # 8 行 = 克隆窗口
_hfiles = {
    "lib/main.dart": ("import 'hub.dart';\nimport 'a/one.dart';\nimport 'a/two.dart';\n"
                      "import 'b/dos.dart';\nimport 'b/tres.dart';\n"
                      "import 'dup_a.dart';\nimport 'dup_b.dart';\nimport 'c/x01.dart';\nvoid main() {}\n"),
    "lib/hub.dart": "String hub() => 'HUB';\n",
    # a/one ↔ b/uno 互相 import：既是红线违规，也是一个板块环 + 一个文件环。
    # a、b 两个目录各放 3 个文件——≤2 文件的小目录会被收拢进父板块（ROLLUP_LIMIT），
    # 那样 lib/a 就不存在了，红线会变成"指向已消失的板块"（这条断言自己会红）。
    "lib/a/one.dart": "import '../b/uno.dart';\nString one() => 'ONE';\n",
    "lib/a/two.dart": "import 'three.dart';\nString two() => 'TWO';\n",
    "lib/a/three.dart": "String three() => 'THREE';\n",
    "lib/b/uno.dart": "import '../a/one.dart';\nString uno() => 'UNO';\n",
    "lib/b/dos.dart": "String dos() => 'DOS';\n",
    "lib/b/tres.dart": "String tres() => 'TRES';\n",
    # 死码：零引用孤儿 + 传递死码 + 仅测试引用，三种各一个
    "lib/dead_a.dart": "import 'dead_b.dart';\nString deadA() => 'DA';\n",
    "lib/dead_b.dart": "String deadB() => 'DB';\n",
    "lib/dup_a.dart": BODY_HA,
    "lib/dup_b.dart": BODY_HA,
    "lib/only_tests.dart": "String ot() => 'OT';\n",
    "test/only_test.dart": "import 'package:healthfix/only_tests.dart';\nvoid main() {}\n",
}
for _i in range(1, 11):   # x01…x10 都 import ../hub.dart：扇入 11 ≥ 阈值 10 = 枢纽
    _hfiles[f"lib/c/x{_i:02d}.dart"] = (f"import '../hub.dart';\n"
                                       + (f"import 'x{_i+1:02d}.dart';\n" if _i < 10 else "")
                                       + f"String x{_i}() => 'X';\n")
_mkrepo(_hroot, "healthfix", _hfiles)
_hrules = Path(tempfile.mkdtemp()) / "hrules.json"
vibe_lens.set_rule(_hrules, _hroot, "deny: lib/a -> lib/b = 页面不该直接依赖组件层", by="test")
vibe_lens.set_rule(_hrules, _hroot, "ack-hub: lib/nowhere.dart = 空洞认领（指向已消失的信号）",
                   by="test")
_hout = _dtmp() / "out"
f_hh = vibe_lens.scan(_hroot, _hout, analyze=False,
                      labels_path=_dtmp() / "l.json", rules_path=_hrules)
HE = f_hh.get("health") or {}
_hnum = {n.get("key"): n for n in HE.get("numbers") or []}
check("健康摘要入口存在（health_summary）", hasattr(vibe_lens, "health_summary"))
check("摘要给三个数字，固定顺序：死码 / 重复 / 结构",
      [n.get("key") for n in HE.get("numbers") or []] == ["dead", "dup", "risk"],
      str([n.get("key") for n in HE.get("numbers") or []]))
check("三个数字都带标签、单位、等级（不是光秃秃一个数）",
      len(HE.get("numbers") or []) == 3
      and all(n.get("label") and n.get("unit") and n.get("level") in ("ok", "warn", "bad", "unknown")
              for n in HE["numbers"]), str(HE.get("numbers")))
_hparts = {k: {p["key"]: p["value"] for p in ((_hnum.get(k) or {}).get("parts") or [])}
           for k in ("dead", "dup", "risk")}
_hsum = lambda k: sum(p["value"] for p in ((_hnum.get(k) or {}).get("parts") or []))
check("死码数字 = 孤儿 + 传递死码 + 仅测试引用（聚合对账：总数等于各分量之和）",
      (_hnum.get("dead") or {}).get("value") == 3
      and _hsum("dead") == 3
      and _hparts["dead"].get("transitive_dead") == 1,
      str(_hnum.get("dead")))
check("重复数字 = 一起改的真重复 + 各走各的 + 判不了（三档加起来等于总数）",
      (_hnum.get("dup") or {}).get("value") == 1
      and _hsum("dup") == 1
      and _hparts["dup"].get("unknown") == 1,
      str(_hnum.get("dup")))
check("结构数字 = 红线违规 + 待处理环 + 待处理枢纽（认领过的不算、结构性环也不占待处理）",
      (_hnum.get("risk") or {}).get("value") == 4
      and _hparts["risk"] == {"redline": 1, "cycle": 2, "hub": 1},
      str(_hnum.get("risk")))
check("结构性环单列在 rules.structural_cycles（父子板块的环不占待处理，但也不许消失）",
      [c["pair"] for c in (f_hh.get("rules") or {}).get("structural_cycles") or []] == [["lib", "lib/c"]]
      and all(s.get("structural") or s["kind"] != "cycle-module" or s["pair"] == ["lib/a", "lib/b"]
              for s in f_hh["signals"]),
      str((f_hh.get("rules") or {}).get("structural_cycles")))
_htop = HE.get("top") or []
check("最该看的点最多三个，且最急的是「自己立下的红线被踩」",
      len(_htop) == 3 and bool(_htop) and _htop[0].get("kind") == "redline",
      str([t.get("kind") for t in _htop]))
check("排序按「假保护 > 死码」：空转的规则/认领排第二（它比死码更该先看）",
      [t.get("kind") for t in HE.get("top") or []] == ["redline", "stale", "dead"],
      str([t.get("kind") for t in HE.get("top") or []]))
check("取舍可见：候选 6 类只列 3 类，舍掉几类要报数",
      HE.get("candidates") == 6 and HE.get("shown") == 3 and HE.get("dropped") == 3,
      str({k: HE.get(k) for k in ("candidates", "shown", "dropped")}))
check("三个点都落在地图上（focus 指向真实存在的文件/板块，点了才有效）",
      len(_htop) == 3 and all(
          (not (t.get("focus") or {}).get("files")
           or set(t["focus"]["files"]) <= set(f_hh["files"]))
          and (not (t.get("focus") or {}).get("modules")
               or set(t["focus"]["modules"]) <= {m["module"] for m in f_hh["modules"]})
          for t in _htop), str([t.get("focus") for t in _htop]))
check("每个点都带一句人话 + 证据（title/detail 都不许空）",
      len(_htop) == 3 and all(t.get("title") and t.get("detail") for t in _htop),
      str([(t.get("title"), t.get("detail")) for t in _htop]))
# 摘要必须跟着事实走：把违规那条 import 修好，第一个点必须不再是红线
# （只把数字写死、或排序写死的假实现，这一条抓不住就白写）
_hfix = Path(tempfile.mkdtemp()) / "healthfix"
shutil.copytree(_hroot, _hfix)
(_hfix / "lib" / "a" / "one.dart").write_text("String one() => 'ONE';\n", encoding="utf-8")
f_hh2 = vibe_lens.scan(_hfix, _dtmp() / "out", analyze=False,
                       labels_path=_dtmp() / "l.json", rules_path=_hrules)
_h2k = [t.get("kind") for t in (f_hh2.get("health") or {}).get("top") or []]
check("把红线那条 import 修好 → 摘要第一个点跟着变（不是把排序抄进报告）",
      "redline" not in _h2k and bool(_h2k) and _h2k[0] == "stale", str(_h2k))
# 判不了就说判不了：没立红线时"0 违规"是假安心；analyzer 没跑也不能装成没警告
_hno = vibe_lens.scan(_hroot, _dtmp() / "out", analyze=False,
                      labels_path=_dtmp() / "l.json", rules_path=_dtmp() / "no_rules.json")
_hno_nums = {n.get("key"): n for n in (_hno.get("health") or {}).get("numbers") or []}
_hno_risk = _hno_nums.get("risk") or {}
_hno_notes = " ".join((_hno.get("health") or {}).get("notes") or [])
check("没立红线：结构数字把「红线」记成未测（0 违规不是通过）",
      _hno_risk.get("unmeasured") == ["redline"] and "判不了" in _hno_notes, str(_hno_risk))
# 干净仓（没死码、没重复、没环、没枢纽）+ 没立红线：三个数字都该是"没有/判不了"，
# 而 0 违规绝不许印成 ok——判不了和没问题必须长得不一样（规则 11/20）。
_cleanroot = Path(tempfile.mkdtemp()) / "cleanfix"
_mkrepo(_cleanroot, "cleanfix", {"lib/main.dart": "String mainThing() => 'M';\n"})
_clean = vibe_lens.scan(_cleanroot, _dtmp() / "out", analyze=False,
                        labels_path=_dtmp() / "l.json", rules_path=_dtmp() / "no_rules.json")
_cnum = {n.get("key"): n for n in (_clean.get("health") or {}).get("numbers") or []}
check("干净仓：死码/重复是 ok，结构是 unknown（没立红线就判不了，不是通过）",
      [(_cnum.get(k) or {}).get("level") for k in ("dead", "dup")]
      == ["ok", "ok"] and (_cnum.get("risk") or {}).get("value") == 0
      and (_cnum.get("risk") or {}).get("level") == "unknown", str(_cnum))
check("判不了的事都写在备注里：analyzer 没跑 / 共变率算不了（不许装成没警告）",
      "analyzer" in _hno_notes and "共变" in _hno_notes, _hno_notes)
# 页面上要真有这个入口：一个 id="health" 的块 + 页面脚本读 F.health
_page = (_hout / "healthfix-map.html").read_text(encoding="utf-8")
check("沙盘页面带健康摘要入口（id=health，脚本读 F.health）",
      'id="health"' in _page and "F.health" in _page, f"len={len(_page)}")
shutil.rmtree(_hroot.parent, ignore_errors=True)
shutil.rmtree(_hfix.parent, ignore_errors=True)
shutil.rmtree(_cleanroot.parent, ignore_errors=True)

# ---- 版本号与 CHANGELOG 对账（v0.1.1 起） ----
# 版本号只有一个权威：代码里的 VERSION。CHANGELOG 顶部必须写同一个数——
# 两处各写一遍、没人对账，就是"文档落后于代码"的入口（规则 27/6）。
_ver = getattr(vibe_lens, "VERSION", None)
check("扫描器带版本号（semver）",
      isinstance(_ver, str) and re.fullmatch(r"\d+\.\d+\.\d+", _ver) is not None, repr(_ver))
_changelog = ROOT / "CHANGELOG.md"
_top = (re.search(r"^##[ \t]*\[?(\d+\.\d+\.\d+)\]?", _changelog.read_text(encoding="utf-8"), re.M)
        if _changelog.is_file() else None)
check("CHANGELOG 顶部版本与代码里的 VERSION 一致（防两处各写一遍）",
      _top is not None and _top.group(1) == _ver,
      f"changelog={_top.group(1) if _top else None} code={_ver}")

# ---- 语义标注（板块"各管什么"）：标注库在 vibe-lens 自己这边，目标仓只读 ----
# 断言重点不是"有个数字"，而是标注落在正确板块上、陈旧标注被点名、写标注不碰目标仓。
LBL_TEXT = "夹具主逻辑与入口"
STALE = "lib/gone"
lbl_env = os.environ.get("VL_LABELS")
if lbl_env:
    # 看守用（mutate_check M4）：外部塞进来的标注库可能是错位的，本检查不许改写它
    lbl_file = Path(lbl_env)
else:
    lbl_file = Path(tempfile.mkdtemp()) / "labels" / "fixture.json"
    vibe_lens.set_labels(lbl_file, FIXTURE, {f["modules"][0]["module"]: LBL_TEXT}, by="test")
    vibe_lens.set_labels(lbl_file, FIXTURE, {STALE: "陈旧标注：这个板块已不存在"}, by="test")
f2 = vibe_lens.scan(FIXTURE, Path(tempfile.mkdtemp()) / "fixture", analyze=False, labels_path=lbl_file)
by_mod = {m["module"]: m for m in f2["modules"]}
mod0 = f["modules"][0]["module"]
check("标注落在正确板块上（不是只数个数）",
      (by_mod.get(mod0) or {}).get("label") == LBL_TEXT, str(by_mod.get(mod0)))
check("标注覆盖 1/N + 未标注清单齐全",
      f2["labels"]["labeled"] == 1 and len(f2["labels"]["unlabeled"]) == len(f2["modules"]) - 1,
      str(f2["labels"]))
check("陈旧标注被点名（板块已不存在）", f2["labels"]["orphan_labels"] == [STALE], str(f2["labels"]))
check("标注写入不碰目标仓（只读边界不因标注松口）",
      f2["scan_stats"]["read_only_verified"] is True, str(f2["scan_stats"]))

# 缺标注文件 = "没标注"；坏 JSON = "读坏"——两种事不许混（规则 11）
bad = Path(tempfile.mkdtemp()) / "bad.json"
bad.write_text("{这不是 json", encoding="utf-8")
try:
    vibe_lens.load_labels(bad)
    bad_ok = False
except ValueError:
    bad_ok = True
check("坏标注文件必须抛错，不当成没标注", bad_ok)

# ---- 声明式架构规则（deny 红线 + ack 认领）：把"意图"变成机器判据 ----
# 断言重点不是"有几个数"，而是四件会骗人的事：① 没声明规则却说"通过"
# ② 红线违规抓不到、或把 except 的例外也报进去 ③ 认领了但信号还挂在"待处理"
# ④ 规则/认领指向已消失的板块与信号却静默（空转的红线比没有红线更危险）。
check("规则入口存在（load_rules/set_rule/evaluate_rules）",
      all(hasattr(vibe_lens, n) for n in ("load_rules", "set_rule", "evaluate_rules")))

if hasattr(vibe_lens, "evaluate_rules"):
    def _pkg(root, name, files):
        (root / "pubspec.yaml").parent.mkdir(parents=True, exist_ok=True)
        (root / "pubspec.yaml").write_text(f"name: {name}\n", encoding="utf-8")
        for relp, text in files.items():
            p = root / relp
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")

    rroot = Path(tempfile.mkdtemp())
    # 变异钩子（mutate_check M6）：把违规那条 import 掐掉，违规断言若还报就是没牙
    healed = bool(os.environ.get("VL_RULES_HEALED"))
    rfiles = {
        "lib/main.dart": "import 'a/one.dart';\nimport 'b/uno.dart';\nvoid main() {}\n",
        # a 板块里三个文件：只有 one 违规，three 被 except 放行
        "lib/a/one.dart": ("String one() => 'ONE';\n" if healed
                           else "import '../b/uno.dart';\nString one() => 'ONE';\n"),
        # two 跨包 import 另一个包：这条边图里必须有，否则跨包红线只能给出假的"全过"（评审判定）
        "lib/a/two.dart": "import 'package:subpkg/deep.dart';\nString two() => 'TWO';\n",
        "lib/a/three.dart": "import '../b/tres.dart';\nString three() => 'THREE';\n",
        # b 板块：uno 反过来 import a/one（所以有一对环），并被 c 的 10 个文件引用（所以是枢纽）
        "lib/b/uno.dart": "import '../a/one.dart';\nString uno() => 'UNO';\n",
        "lib/b/dos.dart": "String dos() => 'DOS';\n",
        "lib/b/tres.dart": "String tres() => 'TRES';\n",
        # d 板块：三个文件互相引用 = 3 文件环（认领必须能收三项，不是只收两项）
        "lib/d/p.dart": "import 'q.dart';\nString p() => 'P';\n",
        "lib/d/q.dart": "import 'r.dart';\nString q() => 'Q';\n",
        "lib/d/r.dart": "import 'p.dart';\nString r() => 'R';\n",
    }
    rfiles.update({f"lib/c/x{i:02d}.dart": f"import '../b/uno.dart';\nString x{i}() => 'X';\n"
                   for i in range(1, 11)})
    _pkg(rroot / "rulesfix", "rulesfix", rfiles)
    _pkg(rroot / "rulesfix" / "subpkg", "subpkg", {"lib/deep.dart": "String deep() => 'DEEP';\n"})
    rrepo = rroot / "rulesfix"

    def rscan(rules_file):
        return vibe_lens.scan(rrepo, Path(tempfile.mkdtemp()) / "out", analyze=False,
                              labels_path=Path(tempfile.mkdtemp()) / "labels.json",
                              rules_path=rules_file)

    no_rules = Path(tempfile.mkdtemp()) / "none.json"
    f_no = rscan(no_rules)
    check("没声明规则 = verdict undeclared（不是 pass）",
          f_no["rules"]["verdict"] == "undeclared" and f_no["rules"]["exists"] is False,
          str(f_no["rules"]))

    rfile = Path(tempfile.mkdtemp()) / "rules.json"
    for raw in ("deny: lib/a -> lib/b |except: lib/a/three.dart = 页面不该直接依赖组件",
                "deny: lib/ghost -> lib/b = 故意指向已消失的板块（看它会不会被点名）",
                "ack-hub: lib/b/uno.dart = 夹具里的中枢，10 个文件引它，认领",
                "ack-hub: lib/nowhere.dart = 空洞认领（信号不存在）",
                "ack-cycle: lib/a | lib/b = 两个工具板块互为回调，故意的",
                "ack-cycle-file: lib/a/one.dart | lib/b/uno.dart = 同上，文件级也认领",
                "ack-cycle-file: lib/d/p.dart | lib/d/q.dart | lib/d/r.dart = 三文件环也认领"):
        vibe_lens.set_rule(rfile, rrepo, raw, by="test")
    f_r = rscan(rfile)
    viol = [(v["from_file"], v["to_file"]) for v in f_r["rules"]["violations"]]
    check("红线违规被抓（a/one → b/uno），except 的 a/three 不报",
          viol == [("lib/a/one.dart", "lib/b/uno.dart")], str(viol))
    check("被 except 放行几条要报出来（pass 才可复核，不许 `|except: *` 造出无法检查的全过）",
          f_r["rules"]["excepted_count"] == 1, str(f_r["rules"]["excepted_count"]))
    check("有红线被踩 → verdict violated",
          f_r["rules"]["verdict"] == "violated", str(f_r["rules"]["verdict"]))
    check("陈旧规则被点名（指向的板块已不存在）",
          [d["id"] for d in f_r["rules"]["orphan_deny"]] == ["D2"], str(f_r["rules"]["orphan_deny"]))

    hubbed = [s for s in f_r["signals"] if s["kind"] == "hub" and s["file"] == "lib/b/uno.dart"]
    check("枢纽按扇入阈值检出（lib 内 12 个文件引用）且认领生效",
          bool(hubbed) and hubbed[0]["fan_in"] == 12 and hubbed[0]["acked"] is True, str(hubbed))
    three = [s for s in f_r["signals"] if s["kind"] == "cycle-file" and len(s.get("pair") or []) == 3]
    check("3 个文件的环也能认领（认领不是只收两项）",
          bool(three) and three[0]["acked"] is True, str(three))
    check("signals 完整：1 板块环 + 2 文件环 + 1 枢纽，且全部已认领",
          sorted(s["kind"] for s in f_r["signals"]) == ["cycle-file", "cycle-file", "cycle-module", "hub"]
          and all(s["acked"] for s in f_r["signals"]) and f_r["rules"]["signals_open"] == 0,
          str([(s["kind"], s.get("pair") or s.get("file"), s["acked"]) for s in f_r["signals"]]))

    # ---- 断点候选：环的价值全在"断哪条边"（koi 的 agent 反馈：grep 三次才找到反向边）----
    # 注意用 f_no（没立规则）：已认领的环**故意不再推断点**（否则跟"这是我们定的方向"自相矛盾）
    cyc_sig = [s for s in f_no["signals"] if s["kind"].startswith("cycle-")]
    check("每个环都给出「断哪条边」的候选（不是只报有个环）",
          bool(cyc_sig) and all(s.get("cut_candidates") for s in cyc_sig),
          str([(s["kind"], s.get("cut_candidates")) for s in cyc_sig]))
    all_sites = [c for s in cyc_sig for c in s["cut_candidates"] for c in c["edges"]]
    check("断点候选带 file:line 与 import 文本（能直接照着删）",
          bool(all_sites) and all(c.get("line", 0) > 0 and c.get("import") for c in all_sites),
          str([[c.get("file"), c.get("line"), c.get("import")] for c in all_sites[:3]]))
    check("已认领的环不再推荐断点（认领 = 这个方向是我们定的）",
          all(s["cut_candidates"] == [] for s in f_r["signals"] if s["kind"].startswith("cycle-")),
          str([(s["kind"], s["cut_candidates"]) for s in f_r["signals"] if s["kind"].startswith("cycle-")]))
    # 候选必须真的能断环：照着它给的 file:line 全删掉，重扫后这个环应当消失。
    import shutil
    mod_cyc = next((s for s in cyc_sig if s["kind"] == "cycle-module"), None)
    cc = (mod_cyc or {}).get("cut_candidates") or []
    if cc:
        cand = min(cc, key=lambda c: c["edges_removed"])      # 取最小的一刀
        tmp = Path(tempfile.mkdtemp()) / "cut"
        shutil.copytree(rrepo, tmp)
        byfile = {}
        for e in cand["edges"]:
            byfile.setdefault(e["file"], set()).add(e["line"])
        for frel, lns in byfile.items():
            p = tmp / frel
            segs = p.read_text(encoding="utf-8").splitlines(keepends=True)
            p.write_text("".join(l for i, l in enumerate(segs, 1) if i not in lns), encoding="utf-8")
        f_cut = vibe_lens.scan(tmp, Path(tempfile.mkdtemp()) / "out", analyze=False,
                               labels_path=Path(tempfile.mkdtemp()) / "l.json",
                               rules_path=Path(tempfile.mkdtemp()) / "r.json")
        gone = [c for c in f_cut["structure"]["cycles_module"] if sorted(c) == sorted(mod_cyc["pair"])]
        check(f"照候选断点（{cand['direction']}，{cand['edges_removed']} 条）删完，那个环真的没了",
              gone == [], f"断完仍有环: {gone}")
    else:
        check("照候选断点删掉后环消失（夹具里没有可用候选）", False, str(mod_cyc))

    # ---- guarded_by：认领可以指向仓内守卫文件；守卫没了，认领自动失效并点名 ----
    # （koi 的 agent：认领必须带署名；守卫消失/变空 → stale；工具不替人跑门禁，只查文件）
    import shutil as _sh
    gtmp = Path(tempfile.mkdtemp()) / "rulesfix"     # 目录名要和规则库里的 repo 字段一致（同名校验）
    _sh.copytree(rrepo, gtmp)
    gfile = Path(tempfile.mkdtemp()) / "guard_rules.json"
    gfile.write_text(json.dumps({
        "repo": "rulesfix", "version": 1,
        "deny": [{"id": "D1", "from": "lib/a", "to": ["lib/b"], "except": [], "why": "测试用",
                  "by": "test", "at": "2026-12-03"}],
        "acks": [{"id": "A1", "kind": "cycle-module", "pair": ["lib/a", "lib/b"],
                  "why": "注册表方向，由门禁守着", "by": "lead", "at": "2026-12-03",
                  "guard": "test/guard_check.dart"}],
    }, ensure_ascii=False), encoding="utf-8")
    f_g1 = vibe_lens.scan(gtmp, Path(tempfile.mkdtemp()) / "out", analyze=False,
                          labels_path=Path(tempfile.mkdtemp()) / "l.json", rules_path=gfile)
    gsig = [s for s in f_g1["signals"] if s["kind"] == "cycle-module"][0]
    # verdict 是单值：真有红线被踩时 violated 优先（那更急），所以这里不拿 verdict 当唯一断言——
    # 断言的是"认领没生效 + 守卫破了被点名"这两件事本身（stale 的部分单独列在 guards_broken 里）
    check("守卫文件不存在 → 认领不算数（并进 guards_broken）",
          gsig["acked"] is False and len(f_g1["rules"]["guards_broken"]) == 1
          and f_g1["rules"]["verdict"] == "violated",
          f"acked={gsig['acked']} broken={f_g1['rules']['guards_broken']} verdict={f_g1['rules']['verdict']}")
    (gtmp / "test").mkdir(exist_ok=True)
    (gtmp / "test" / "guard_check.dart").write_text("void main() {}\n", encoding="utf-8")
    f_g2 = vibe_lens.scan(gtmp, Path(tempfile.mkdtemp()) / "out", analyze=False,
                          labels_path=Path(tempfile.mkdtemp()) / "l.json", rules_path=gfile)
    gsig2 = [s for s in f_g2["signals"] if s["kind"] == "cycle-module"][0]
    check("守卫文件在 → 认领生效、且不再给它推断点",
          gsig2["acked"] is True and gsig2["cut_candidates"] == [] and f_g2["rules"]["guards_broken"] == [],
          f"acked={gsig2['acked']} cuts={gsig2['cut_candidates']}")
    check("空洞认领被点名（认领的枢纽不存在）",
          [a["id"] for a in f_r["rules"]["orphan_acks"]] == ["A2"], str(f_r["rules"]["orphan_acks"]))

    cross = Path(tempfile.mkdtemp()) / "cross.json"
    vibe_lens.set_rule(cross, rrepo, "deny: lib/a -> subpkg/lib = 跨包红线：a 不许碰另一个包的 lib",
                       by="test")
    cross_v = [(v["from_file"], v["to_file"]) for v in rscan(cross)["rules"]["violations"]]
    check("跨包红线能判（package:别的包/… 也成边），不是假的 pass",
          cross_v == [("lib/a/two.dart", "subpkg/lib/deep.dart")], str(cross_v))

    only_ack = Path(tempfile.mkdtemp()) / "only_ack.json"
    vibe_lens.set_rule(only_ack, rrepo, "ack-hub: lib/b/uno.dart = 只认领、不立红线", by="test")
    check("只有认领、0 条红线 = undeclared（认领不等于方向声明，不能算通过）",
          rscan(only_ack)["rules"]["verdict"] == "undeclared", str(rscan(only_ack)["rules"]))

    pass_case = Path(tempfile.mkdtemp()) / "pass_case.json"
    vibe_lens.set_rule(pass_case, rrepo, "deny: lib/b -> lib/c = 工具板块不许反向依赖 c（当前没踩）", by="test")
    check("立了红线且没被踩 = verdict pass",
          rscan(pass_case)["rules"]["verdict"] == "pass", str(rscan(pass_case)["rules"]))

    stale_only = Path(tempfile.mkdtemp()) / "stale_only.json"
    vibe_lens.set_rule(stale_only, rrepo, "deny: lib/ghost -> lib/b = 指向已消失板块的红线", by="test")
    check("红线空转 = verdict stale（不是 pass：那段保护根本不存在）",
          rscan(stale_only)["rules"]["verdict"] == "stale", str(rscan(stale_only)["rules"]))

    bad_rules = Path(tempfile.mkdtemp()) / "bad.json"
    bad_rules.write_text("{不是 json", encoding="utf-8")
    try:
        vibe_lens.load_rules(bad_rules)
        bad_rule_ok = False
    except ValueError:
        bad_rule_ok = True
    check("坏规则文件必须抛错（不当成没声明）", bad_rule_ok)

    ver_rules = Path(tempfile.mkdtemp()) / "v99.json"
    ver_rules.write_text(json.dumps({"version": 99, "deny": [], "acks": []}), encoding="utf-8")
    try:
        vibe_lens.load_rules(ver_rules)
        ver_ok = False
    except ValueError:
        ver_ok = True
    check("不认识的规则库版本必须抛（不许猜着跑）", ver_ok)

    foreign = Path(tempfile.mkdtemp()) / "foreign.json"
    foreign.write_text(json.dumps({"repo": "别的仓", "version": 1, "deny": [], "acks": []}),
                       encoding="utf-8")
    try:
        rscan(foreign)
        foreign_ok = False
    except ValueError:
        foreign_ok = True
    check("规则库属于别的仓时必须抛（拷来的红线不许静默套过来）", foreign_ok)

    for bad_arg, label in (("ack-hub: = 空文件名的认领", "认领缺文件路径"),
                           ("ack-cycle: lib/a | lib/b | lib/c = 板块环写三项", "板块环只收两项"),
                           ("ack-cycle: lib/a = 只写一项", "认领少一半"),
                           ("deny: lib/a -> , = 空的 to（会写出 load_rules 拒收的规则）", "to 是空的"),
                           ("deny: lib/a -> lib/b = 理由 |except: lib/a/three.dart",
                            "|except 写到 = 后面（会静默失效）")):
        try:
            vibe_lens.parse_rule_arg(bad_arg)
            bad_arg_ok = False
        except ValueError:
            bad_arg_ok = True
        check(f"DSL 写错必须抛：{label}", bad_arg_ok)

    # 同名双包（两个 pubspec 都叫同一个名字）不许崩，也不许漏掉其中一个包的文件
    dup_root = Path(tempfile.mkdtemp())
    _pkg(dup_root / "app", "app", {"lib/main.dart": "import 'b/one.dart';\nvoid main() {}\n",
                                   "lib/b/one.dart": "String one() => '1';\n",
                                   "lib/b/two.dart": "String two() => '2';\n"})
    _pkg(dup_root / "example", "app", {"lib/a.dart": "import 'b/c.dart';\nString a() => 'A';\n",
                                       "lib/b/c.dart": "String c() => 'C';\n",
                                       "lib/b/d.dart": "String d() => 'D';\n"})
    try:
        f_dup = vibe_lens.scan(dup_root, Path(tempfile.mkdtemp()) / "out", analyze=False,
                               labels_path=Path(tempfile.mkdtemp()) / "labels.json",
                               rules_path=Path(tempfile.mkdtemp()) / "rules.json")
        dup_ok = f_dup["totals"].get("source_files") == 6 and len(f_dup["modules"]) >= 2
    except KeyError:
        dup_ok = False
    check("同名双包不崩、两边的文件都算进来（否则 owner 查不到会 KeyError）", dup_ok)

    try:
        vibe_lens.guard_paths(rrepo, rules_path=rrepo / "rules.json")
        guard_ok = False
    except ValueError:
        guard_ok = True
    check("规则库落进目标仓：写盘前就被拦下（先校验再写）", guard_ok)
    shutil.rmtree(rroot, ignore_errors=True)

# ---- 沙盘反查（可视化）：源码内嵌进页面 + 超限时降级 ----
# 反查不能只活在命令行里：. 用户要的是"在图里当场看见"。所以源码要内嵌进 HTML，
# 但总量有上限——超限就不内嵌并写清原因（取舍可见，规则 18）。
check("沙盘反查入口存在（build_search_index）", hasattr(vibe_lens, "build_search_index"))

if hasattr(vibe_lens, "build_search_index"):
    over = vibe_lens.build_search_index({"lib/a.dart": "x" * 100},
                                       [("test/t.dart", "lib/a.dart")], ["test/t.dart"], [], limit=10)
    check("源码超限时不内嵌且带降级原因（不静默少一块能力）",
          over["embedded"] is False and over["reason"] and over["files"] == 1, str(over))
    fit = vibe_lens.build_search_index({"lib/a.dart": "abc"}, [], [], [], limit=10 ** 6)
    check("源码未超限时内嵌全部文本（反查能在页面里当场跑）",
          fit["embedded"] is True and fit["texts"] == {"lib/a.dart": "abc"}, str(fit))

    shot_out = Path(tempfile.mkdtemp()) / "shot"
    vibe_lens.scan(FIXTURE, shot_out, analyze=False,
                   labels_path=Path(tempfile.mkdtemp()) / "lbl.json",
                   rules_path=Path(tempfile.mkdtemp()) / "rl.json")
    page = (shot_out / "fixture-map.html").read_text(encoding="utf-8")
    check("产物页里真的带着源码（反查能当场跑），占位符已被替换",
          "deadChainStart" in page and "__SRC__" not in page, f"len={len(page)}")
    # 图库不能靠 ../../vendor 这种相对路径：--out 指到别处时页面会静默变成一张空白图
    # （2026-12-07 真踩过：临时目录里扫描，页面红条 "cytoscape is not defined"）。
    check("产物页的图库随产物目录走（--out 指到别处也能打开）",
          'src="cytoscape.min.js"' in page and (shot_out / "cytoscape.min.js").is_file(),
          str(sorted(p.name for p in shot_out.iterdir())))

    # 源码里出现 </script> 必须转义，否则会把页面脚本提前截断
    esc_root = Path(tempfile.mkdtemp()) / "escrepo"
    _pkg2 = esc_root
    (_pkg2 / "lib").mkdir(parents=True)
    (_pkg2 / "pubspec.yaml").write_text("name: escrepo\n", encoding="utf-8")
    (_pkg2 / "lib" / "main.dart").write_text(
        "// probe: </script> 出现在注释里\nvoid main() {}\n", encoding="utf-8")
    esc_out = Path(tempfile.mkdtemp()) / "esc"
    vibe_lens.scan(_pkg2, esc_out, analyze=False,
                   labels_path=Path(tempfile.mkdtemp()) / "l2.json",
                   rules_path=Path(tempfile.mkdtemp()) / "r2.json")
    esc_page = (esc_out / "escrepo-map.html").read_text(encoding="utf-8")
    # 页面本来就该有 2 个原生 </script>（vendor 脚本 + 主脚本）；源码里那个必须变成 <\/script>
    check("源码里的 </script> 被转义（页面脚本不会被提前截断）",
          "<\\/script>" in esc_page and esc_page.count("</script>") == 2,
          f"raw={esc_page.count('</script>')}")

# ---- 精确率标注（评测第二半：标注集 + 按标注算精确率）----
# 注入实验量的是**召回**（埋进去的问题抓到没）；这里量另一半——**报出来的有多少是真问题**。
# 没有它，"报了 12 条" 没法判断是 12 个坑、还是 12 声警报。
PREC_PATH = ROOT / "eval" / "precision.py"
check("精确率标注脚本存在（eval/precision.py）", PREC_PATH.is_file())
if PREC_PATH.is_file():
    _spec = importlib.util.spec_from_file_location("precision", PREC_PATH)
    prec = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(prec)

    fake = {
        "repo": "fake",
        "schema_version": 5,
        "orphans": [],
        "transitive_dead": [],
        "test_only": ["lib/dead.dart"],
        "clones_human": [{"id": "clone-aaa", "span": 8,
                          "members": [{"file": "lib/a.dart", "start": 1}]}],
        "structure": {"cycles_file": [["lib/p.dart", "lib/q.dart"]], "cycles_module": []},
        "signals": [
            {"kind": "cycle-module", "pair": ["lib/x", "lib/y"], "acked": False},
            {"kind": "hub", "file": "lib/h.dart", "acked": False, "fan_in": 11},
            {"kind": "hub", "file": "lib/h2.dart", "acked": False, "fan_in": 12},
            {"kind": "hub", "file": "lib/acked.dart", "acked": True, "fan_in": 30},
        ],
    }
    items = prec.collect(fake)
    keys = [it["key"] for it in items]
    check("开放发现都进标注清单，已经认领的不算（认领过的事不再要人判）",
          len(items) == 6 and "hub|lib/acked.dart" not in keys, str(keys))

    lab_tmp = Path(tempfile.mkdtemp())
    lab_path = lab_tmp / "fake.json"
    lab_doc = {
        "repo": "fake",
        "findings": {
            "dead|lib/dead.dart": {"verdict": "true", "why": "产品里没人引用", "by": "t", "at": "2026-12-07"},
            "clone|clone-aaa": {"verdict": "false", "why": "长得像但语义不同", "by": "t", "at": "2026-12-07"},
            "cycle|file|lib/p.dart|lib/q.dart": {"verdict": "true", "why": "两条边都没收益", "by": "t", "at": "2026-12-07"},
            "cycle|module|lib/x↔lib/y": {"verdict": "unclear", "why": "要看仓主方向", "by": "t", "at": "2026-12-07"},
            "hub|lib/h.dart": {"verdict": "true", "why": "确实是公共入口", "by": "t", "at": "2026-12-07"},
            "hub|gone.dart": {"verdict": "true", "why": "这条已经不在了", "by": "t", "at": "2026-12-07"},
        },
    }
    lab_path.write_text(json.dumps(lab_doc, ensure_ascii=False), encoding="utf-8")
    labels = prec.load_labels(lab_path, "fake")
    sc = prec.score(items, labels)
    check("没标注的发现被点名，不当成通过",
          sc["unlabeled"] == ["hub|lib/h2.dart"] and sc["labeled"] == 5, str(sc["unlabeled"]))
    check("标注覆盖率按「已标注 / 开放发现」算（6 条里标了 5 条）",
          sc["coverage"] == round(5 / 6, 3), str(sc["coverage"]))
    check("死码精确率 1/1（1 真 0 假）",
          sc["by_kind"]["dead"]["precision"] == 1.0 and sc["by_kind"]["dead"]["true"] == 1,
          str(sc["by_kind"].get("dead")))
    check("克隆精确率 0/1（标成假的不许算进分子）",
          sc["by_kind"]["clone"]["precision"] == 0.0 and sc["by_kind"]["clone"]["false"] == 1,
          str(sc["by_kind"].get("clone")))
    check("判不了的不进分母、单列报数（不拿它充真也不充假）",
          sc["by_kind"]["cycle"]["precision"] == 1.0 and sc["by_kind"]["cycle"]["unclear"] == 1,
          str(sc["by_kind"].get("cycle")))
    check("陈旧标注被点名（发现没了，标注还留着）", sc["stale"] == ["hub|gone.dart"], str(sc["stale"]))
    check("四种发现的主张不同，不合并成一个总分（规则 51）", "precision" not in sc, str(sorted(sc)))

    for mutate, why in (
        (lambda d: d["findings"]["hub|gone.dart"].pop("by"), "缺署名"),
        (lambda d: d["findings"]["hub|gone.dart"].update(verdict="maybe"), "verdict 不认识"),
        (lambda d: d.update(repo="别的仓"), "标注库属于别的仓"),
    ):
        bad = json.loads(json.dumps(lab_doc, ensure_ascii=False))
        mutate(bad)
        bp = lab_tmp / "bad.json"
        bp.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        try:
            prec.load_labels(bp, "fake")
            bad_ok = False
        except ValueError:
            bad_ok = True
        check(f"坏标注必须抛：{why}", bad_ok)

    broken = lab_tmp / "broken.json"
    broken.write_text("{不是 json", encoding="utf-8")
    try:
        prec.load_labels(broken, "fake")
        broken_ok = False
    except ValueError:
        broken_ok = True
    check("坏标注文件必须抛（不当成没标注）", broken_ok)

# ---- 死码口径修正（评测第二半标出来的两处缺口）----
# ① koi 的 engine_command.dart 被报「仅测试引用」，可 ui/tool/supervisor_smoke.dart 真在用
#    （脚本不是产品入口，但它是活代码——删了烟测就编不过）；
# ② soulbridge 的 affect/rules.ts 被 16 条 `./rules.ts`（另一个目录里的文件）误配成"这么多人在用"。
# 两处都是"口径"错，不是"判据"错：改口径也要先看见红。
def _deadfix_repo():
    root = Path(tempfile.mkdtemp()) / "deadfix"
    (root / "lib" / "x").mkdir(parents=True)
    (root / "tool").mkdir()
    (root / "test").mkdir()
    (root / "pubspec.yaml").write_text("name: deadfix\n", encoding="utf-8")
    files = {
        "lib/main.dart": "import 'rules.dart';\nimport 'shared.dart';\nvoid main() { shared(); }\n",
        "lib/rules.dart": "String rules() => 'r';\n",
        "lib/shared.dart": "String shared() => 's';\n",
        "lib/x/rules.dart": "String xrules() => 'xr';\n",
        "lib/only_script.dart": "String onlyScript() => 'os';\n",
        "tool/runner.dart": "import '../lib/only_script.dart';\nvoid main() { onlyScript(); }\n",
        "test/x_rules_test.dart": "import '../lib/x/rules.dart';\nvoid main() { xrules(); }\n",
    }
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root

_df = vibe_lens.scan(_deadfix_repo(), Path(tempfile.mkdtemp()) / "dfout", analyze=False,
                     labels_path=Path(tempfile.mkdtemp()) / "dl.json",
                     rules_path=Path(tempfile.mkdtemp()) / "dr.json")
check("只被脚本 import 的库文件单列成「仅脚本引用」，不再算孤儿",
      _df.get("script_only") == ["lib/only_script.dart"] and _df["orphans"] == []
      and _df["totals"].get("script_only") == 1,
      f"script_only={_df.get('script_only')} orphans={_df['orphans']} totals={_df['totals']}")
check("只被测试 import 的仍算「仅测试引用」（两档不许混）",
      _df["test_only"] == ["lib/x/rules.dart"], str(_df["test_only"]))
_dfref = (_df.get("dead_references") or {}).get("lib/x/rules.dart") or {}
_dfhit = {h["file"] for h in _dfref.get("items") or []}
check("同名不同目录的 import 不再算点名（lib/main.dart 那行 ./rules.dart 指的是另一个文件）",
      "lib/main.dart" not in _dfhit, str(_dfhit))
check("真引用不许被一起过滤掉（测试文件里那句点名还在）",
      "test/x_rules_test.dart" in _dfhit, str(_dfhit))
_dfdead = _df["health"]["numbers"][0]
_dfparts = {p["key"]: p["value"] for p in _dfdead["parts"]}
check("健康摘要多一档「仅脚本引用」，且总数 = 各分量之和",
      _dfparts.get("script_only") == 1 and _dfparts.get("test_only") == 1
      and _dfdead["value"] == sum(_dfparts.values()),
      str(_dfparts))

# ---- 板块环分档（结构性 vs 真缠绕）----
# 评测读数：koi 10 条开放环全是「父板块当杂项桶 / 内核与组装根同住一个目录 / 页面互跳」。
# 判据要能把"结构性环"分出来（不让它占待处理清单），但不能把真缠绕一起降噪——两边都要钉住。
if hasattr(vibe_lens, "cycle_shape"):
    _mf = {"a": {"a/x.dart"}, "b": {"b/p.dart", "b/q.dart"}, "c": {"c/z.dart"}}
    _e_parent = {("a", "b"): [("a/x.dart", "b/p.dart")], ("b", "a"): [("b/p.dart", "a/x.dart")]}
    _st1 = vibe_lens.cycle_shape("父子（b 在 a 下）", _mf, _e_parent)
    check("父子板块的环算结构性（父目录同时装内核与子板块，环由板块粒度造成）",
          _st1[0] is True and _st1[1], str(_st1))
    _e_wire = {("a", "b"): [("a/x.dart", "b/p.dart")],
               ("b", "a"): [("b/p.dart", "a/x.dart"), ("b/q.dart", "a/x.dart")]}
    _mo = {"a/x.dart": {"b", "c", "d"}}
    _st2 = vibe_lens.cycle_shape("不同分支", dict(_mf, d={"d/w.dart"}), _e_wire, _mo)
    check("组装根接线的环算结构性（那个文件自己 import 了 3 个板块，接线挪走就消失）",
          _st2[0] is True and "组装根" in (_st2[1] or ""), str(_st2))
    _st2b = vibe_lens.cycle_shape("不同分支", dict(_mf, d={"d/w.dart"}), _e_wire, {"a/x.dart": {"b"}})
    check("普通文件只 import 对方一次的环不算结构性（那是真缠绕，环要给断点）",
          _st2b[0] is False, str(_st2b))
    _e_peer = {("a", "c"): [("a/x.dart", "c/z.dart")], ("c", "a"): [("c/z.dart", "a/x.dart")]}
    _st3 = vibe_lens.cycle_shape("不同分支", _mf, _e_peer)
    check("两边各只有一个文件的互引不算结构性（两文件互引是真缠绕，不许降噪）",
          _st3[0] is False, str(_st3))
else:
    check("板块环分档函数存在（cycle_shape）", False, "还没写")

# ---- 独立眼线的执行：装了就跑（v0.6.5）----
# 用户拍板：工具不进包、用户自己装；装了就得真跑。这里用**假工具**（和假 tsc 同一招）造四种情况：
# 跑通 / 跑崩 / 没给规则配置 / 没装——真装没装不影响这些断言，也不允许为了狗粮去改判据。
_eye_root = Path(tempfile.mkdtemp()) / "eyerepo"
(_eye_root / "lib").mkdir(parents=True)
(_eye_root / "pubspec.yaml").write_text("name: eyerepo\n", encoding="utf-8")
(_eye_root / "lib" / "a.dart").write_text("String a() => 'a';\n", encoding="utf-8")
(_eye_root / "lib" / "main.dart").write_text("import 'a.dart';\nvoid main() { a(); }\n", encoding="utf-8")
(_eye_root / "package.json").write_text(
    '{"name":"eyerepo","version":"0.0.0","workspaces":["packages/*"]}\n', encoding="utf-8")
(_eye_root / "package-lock.json").write_text(
    '{"name":"eyerepo","lockfileVersion":3,"packages":{}}\n', encoding="utf-8")
# TS 包也要有：deps.vuln（npm audit）只对 TS 仓出现在能力清单里——多语言夹具，别为测试改判据
# （目录别叫 web/：SKIP_DIRS 里 web 是 Flutter 平台的产物目录）
(_eye_root / "packages" / "app" / "src").mkdir(parents=True)
(_eye_root / "packages" / "app" / "package.json").write_text(
    '{"name":"eyeapp","version":"0.0.0"}\n', encoding="utf-8")
(_eye_root / "packages" / "app" / "src" / "index.ts").write_text("export const ok = 1;\n", encoding="utf-8")


def _fake_bin(dirpath, name, body):
    """造一个假工具，能被 shutil.which 找到——**跨平台**：
    - POSIX：写 `name`（shebang + 可执行位）；`which` 只认同名可执行文件，不认 `name.py`
    - Windows：写 `name.cmd` 包一层 python（PATHEXT 带 .CMD；CreateProcess 不认它，`_tool_argv` 会 cmd /c）
    2026-12-09：CI 在 ubuntu 上红在「自检」，根因就是这里只会造 .cmd——
    真机上"装了就跑"那组全部报 missing。造假工具也得按目标平台造。"""
    dirpath = Path(dirpath)
    dirpath.mkdir(parents=True, exist_ok=True)
    (dirpath / f"{name}.py").write_text(body, encoding="utf-8")
    if os.name == "nt":
        (dirpath / f"{name}.cmd").write_text(f'@python "%~dp0{name}.py" %*\r\n', encoding="utf-8")
    else:
        exe = dirpath / name
        exe.write_text(f'#!/usr/bin/env python3\n{body}', encoding="utf-8")
        exe.chmod(0o755)
    return dirpath


def _with_path(dirpath, fn, exclusive=False):
    old = os.environ.get("PATH", "")
    os.environ["PATH"] = str(dirpath) if exclusive else str(dirpath) + os.pathsep + old
    try:
        return fn()
    finally:
        os.environ["PATH"] = old


_gl_ok = '''
import sys, json, pathlib
a = sys.argv[1:]
src = a[a.index("--source") + 1]
rep = pathlib.Path(a[a.index("--report-path") + 1])
rep.write_text(json.dumps([{"RuleID": "generic-api-key", "File": src + "/a.dart",
                            "StartLine": 3, "Description": "硬编码密钥",
                            "Secret": "SECRET_TOKEN_SHOULD_NOT_LEAK"}]), encoding="utf-8")
'''
_sg_ok = '''
import sys, json
targets = [x for x in sys.argv[1:] if x.endswith("lib")]
src = targets[0] if targets else sys.argv[-1]
print(json.dumps({"version": "1.0", "results": [{"check_id": "swallowed-exception",
  "path": src + "/main.dart", "start": {"line": 7, "col": 3},
  "extra": {"message": "吞异常", "severity": "WARNING"}}], "errors": []}))
'''
_sg_bad = '''
import sys
sys.stderr.write("boom")
sys.exit(3)
'''
_npm_ok = '''
import sys, json
print(json.dumps({"auditReportVersion": 3, "vulnerabilities": {
  "left-pad": {"name": "left-pad", "severity": "high",
               "via": [{"title": "Prototype Pollution", "severity": "high"}]}}}))
'''
_gl_crash = '''
import sys
sys.stderr.write("scan failed")
sys.exit(1)
'''

_bin_ok = Path(tempfile.mkdtemp()) / "bin_ok"
_fake_bin(_bin_ok, "gitleaks", _gl_ok)
_fake_bin(_bin_ok, "semgrep", _sg_ok)
_fake_bin(_bin_ok, "npm", _npm_ok)
_sg_cfg = Path(tempfile.mkdtemp()) / "rules.yml"
_sg_cfg.write_text("rules: []\n", encoding="utf-8")

_eyef = _with_path(_bin_ok, lambda: vibe_lens.scan(
    _eye_root, _dtmp() / "eyeout", analyze=True,
    labels_path=_dtmp() / "el.json", rules_path=_dtmp() / "er.json",
    semgrep_config=_sg_cfg, eyes_net=True))
_eyef_all = _eyef
_eyef = _eyef_all
_eyf = [x for x in _eyef.get("analyzer_findings") or []]
_gl = [x for x in _eyf if x.get("tool") == "gitleaks"]
check("装了 gitleaks 就跑：命中带仓内相对路径 + 行号 + 规则 id",
      bool(_gl) and _gl[0].get("file") == "lib/a.dart" and _gl[0].get("line") == 3
      and _gl[0].get("code") == "generic-api-key", str(_gl[:1]))
check("密钥值不进报告（--redact 摘掉；findings 里不许出现）",
      "SECRET_TOKEN_SHOULD_NOT_LEAK" not in json.dumps(_eyef, ensure_ascii=False))
_sg = [x for x in _eyf if x.get("tool") == "semgrep"]
check("装了 semgrep + 给了规则就跑：结果归一成 file/line/code（check_id 去配置前缀）",
      bool(_sg) and _sg[0].get("file") == "lib/main.dart" and _sg[0].get("line") == 7
      and _sg[0].get("code") == "swallowed-exception", str(_sg[:1]))
_npmf = [x for x in _eyf if x.get("tool") == "npm audit"]
check("npm audit 解析出依赖漏洞（没有 file:line 就写 package.json + 行 0，不编行号）",
      bool(_npmf) and _npmf[0].get("file") == "package.json" and _npmf[0].get("line") == 0
      and _npmf[0].get("code", "").startswith("npm-audit/high/left-pad"), str(_npmf[:1]))

_caps = {c["key"]: c for c in _eyef.get("capabilities") or []}
check("跑过的能力写 ran（logic.smells / security.secrets / deps.vuln 三个都跑过）",
      {k: _caps[k]["status"] for k in ("logic.smells", "security.secrets", "deps.vuln")}
      == {"logic.smells": "ran", "security.secrets": "ran", "deps.vuln": "ran"},
      str({k: _caps[k]["status"] for k in _caps}))

# 没给规则配置：semgrep 不跑，但也不许说成"跑了 0 条"
_nocfg = _with_path(_bin_ok, lambda: vibe_lens.scan(
    _eye_root, _dtmp() / "eyeout2", analyze=True,
    labels_path=_dtmp() / "el2.json", rules_path=_dtmp() / "er2.json"))
_ncaps = {c["key"]: c for c in _nocfg.get("capabilities") or []}
check("没给 semgrep 规则配置 = installed（说清缺什么），不是 ran、也不是 missing",
      _ncaps["logic.smells"]["status"] == "installed" and "规则" in _ncaps["logic.smells"]["detail"],
      str(_ncaps.get("logic.smells")))
check("没给配置时 semgrep 一条 findings 都不产出（不冒充跑过）",
      not [x for x in _nocfg.get("analyzer_findings") or [] if x.get("tool") == "semgrep"],
      str([x.get("tool") for x in _nocfg.get("analyzer_findings") or []]))

# 跑崩：退出码 1、没报告 → installed（"跑了但没跑成"），不是 ok 0 条
_bin_bad = Path(tempfile.mkdtemp()) / "bin_bad"
_fake_bin(_bin_bad, "gitleaks", _gl_crash)
_fake_bin(_bin_bad, "semgrep", _sg_bad)
_fake_bin(_bin_bad, "npm", _npm_ok)
_bad = _with_path(_bin_bad, lambda: vibe_lens.scan(
    _eye_root, _dtmp() / "eyeout3", analyze=True,
    labels_path=_dtmp() / "el3.json", rules_path=_dtmp() / "er3.json",
    semgrep_config=_sg_cfg, eyes_net=True))
_bcaps = {c["key"]: c for c in _bad.get("capabilities") or []}
check("工具跑崩 = installed + 说清没跑成（绝不当成 0 条 ok）",
      _bcaps["security.secrets"]["status"] == "installed"
      and "没跑成" in _bcaps["security.secrets"]["detail"]
      and not [x for x in _bad.get("analyzer_findings") or [] if x.get("tool") == "gitleaks"],
      str(_bcaps.get("security.secrets")))

# 没装：一个工具都不在 PATH 里
_empty_bin = Path(tempfile.mkdtemp()) / "bin_empty"
_empty_bin.mkdir(parents=True)
# 没装：把三只眼"藏起来"（只遮 which，不动 PATH——PATH 一空连 node/git 都没了，
# 那是另一件事：机器上没 node 时 js_gate 会崩，记在 state 挂账里）
_real_which = vibe_lens.shutil.which
vibe_lens.shutil.which = lambda name, *a, **k: (
    None if name in ("gitleaks", "semgrep", "npm") else _real_which(name, *a, **k))
try:
    _none = vibe_lens.scan(_eye_root, _dtmp() / "eyeout4", analyze=True,
                           labels_path=_dtmp() / "el4.json", rules_path=_dtmp() / "er4.json")
finally:
    vibe_lens.shutil.which = _real_which
_nc2 = {c["key"]: c for c in _none.get("capabilities") or []}
check("没装就说 missing 并带装法（三个都不是 ran）",
      all(_nc2[k]["status"] == "missing" and _nc2[k].get("hint")
          for k in ("logic.smells", "security.secrets", "deps.vuln")),
      str({k: _nc2[k]["status"] for k in _nc2}))

# 联网开关：npm audit 默认不跑（要联网），带 --eyes-net 才跑
_nonet = _with_path(_bin_ok, lambda: vibe_lens.scan(
    _eye_root, _dtmp() / "eyeout5", analyze=True,
    labels_path=_dtmp() / "el5.json", rules_path=_dtmp() / "er5.json",
    semgrep_config=_sg_cfg))
_netcaps = {c["key"]: c for c in _nonet.get("capabilities") or []}
check("npm audit 默认不跑（要联网）：installed + 说清要 --eyes-net",
      _netcaps["deps.vuln"]["status"] == "installed" and "--eyes-net" in _netcaps["deps.vuln"]["detail"],
      str(_netcaps.get("deps.vuln")))

# ---- Python 探测器（P2 自审：产品自己也是一门语言）----
# 现在扫自己 0 个产品文件（只认 Dart/TS 标记），P2 的目标是"它能把 vibe-lens 自己列进 findings"。
# 夹具用一个最小 src-layout 仓：入口 + 被引用 + 孤儿 + 测试，四种状态都要分得清。
_py_root = Path(tempfile.mkdtemp()) / "pyfix"
(_py_root / "src").mkdir(parents=True)
(_py_root / "test").mkdir()
(_py_root / "pyproject.toml").write_text('[project]\nname = "pyfix"\nversion = "0.0.0"\n', encoding="utf-8")
(_py_root / "src" / "main.py").write_text(
    "from helper import go\n\nif __name__ == '__main__':\n    go()\n", encoding="utf-8")
(_py_root / "src" / "helper.py").write_text("def go():\n    return 1\n", encoding="utf-8")
(_py_root / "src" / "orphan.py").write_text("def nobody():\n    return 2\n", encoding="utf-8")
(_py_root / "test" / "test_helper.py").write_text(
    "from helper import go\n\ndef test_go():\n    assert go() == 1\n", encoding="utf-8")
_pyout = _dtmp() / "pyout"
_pyf = vibe_lens.scan(_py_root, _pyout, analyze=False,
                      labels_path=_dtmp() / "pl.json", rules_path=_dtmp() / "pr.json")
check("Python 仓被认出来了：语言 py / 源码根 src / 包名取自 pyproject",
      _pyf["languages"] == ["py"] and _pyf["totals"]["source_files"] == 3
      and _pyf["per_package"][0]["name"] == "pyfix",
      f'{_pyf["languages"]} {_pyf["totals"]} {[p["name"] for p in _pyf["per_package"]]}')
_py_graph = json.loads((_pyout / "graph.json").read_text(encoding="utf-8"))
_py_edges = {(e["source"], e["target"]) for e in _py_graph["edges"]}
check("Python 的 import 成边（from helper import go → src/helper.py）",
      ("src/main.py", "src/helper.py") in _py_edges, str(sorted(_py_edges)))
check("带 __main__ 守卫的文件是入口，被它引用的不算死码",
      _pyf["totals"]["reachable_from_main"] == 2
      and "src/helper.py" not in _pyf["orphans"] + _pyf["test_only"],
      f'reachable={_pyf["totals"]["reachable_from_main"]} orphans={_pyf["orphans"]}')
check("没人 import 的 Python 文件被点名成孤儿",
      _pyf["totals"]["orphans"] == 1 and _pyf["orphans"] == ["src/orphan.py"],
      str(_pyf["orphans"]))
check("test/ 是测试目录，不算产品文件（也不进图上节点）",
      all(not f.startswith("test/") for f in _pyf["files"]), str(_pyf["files"]))

# Python 的独立眼线：python -m compileall 报语法错（带 file:line）
_pybad_root = Path(tempfile.mkdtemp()) / "pybad"
(_pybad_root / "src").mkdir(parents=True)
(_pybad_root / "pyproject.toml").write_text('[project]\nname = "pybad"\n', encoding="utf-8")
(_pybad_root / "src" / "broken.py").write_text("def f(:\n    pass\n", encoding="utf-8")
_pybad = vibe_lens.scan(_pybad_root, _dtmp() / "pybadout", analyze=True,
                        labels_path=_dtmp() / "pbl.json", rules_path=_dtmp() / "pbr.json")
_pyeye = [x for x in _pybad.get("analyzer_findings") or [] if x.get("tool") == "python -m compileall"]
check("Python 眼线跑 compileall：语法错带 file:line，不是一句「没报」",
      bool(_pyeye) and _pyeye[0].get("file") == "src/broken.py" and _pyeye[0].get("line") == 1,
      str(_pyeye[:1]))
_pybad_caps = {c["key"]: c for c in _pybad.get("capabilities") or []}
check("Python 仓的能力清单不说谎：类型/语法那项写着 python -m compileall 跑过",
      _pybad_caps.get("logic.types", {}).get("status") == "ran"
      and "compileall" in json.dumps(_pybad_caps.get("logic.types"), ensure_ascii=False),
      str(_pybad_caps.get("logic.types")))

# 自审例外：边界 6 的只读约束是给**别人的仓**的；对自己（VIBE_HOME）不设——
# 否则 --repo . 会连自己的 labels/ out/ 都不许写，自审根本跑不起来。
try:
    vibe_lens.guard_paths(ROOT, out_dir=ROOT / "out" / "_probe",
                          labels_path=ROOT / "labels" / "x.json")
    _self_ok = True
except ValueError:
    _self_ok = False
check("自审例外：对自己的 out/ · labels/ 不设只读约束（--repo . 能跑）", _self_ok)

# 占位符不能在自己注入的内容里再被替换一次（自审时真踩过：本仓 template.html 源码里就写着 __DATA__，
# 链式 replace 把注入的 JSON 截断成 "Unexpected identifier" —— 页面整页空白）
_ph_root = Path(tempfile.mkdtemp()) / "phrepo"
(_ph_root / "lib").mkdir(parents=True)
(_ph_root / "pubspec.yaml").write_text("name: phrepo\n", encoding="utf-8")
(_ph_root / "lib" / "main.dart").write_text(
    'void main() {}\nconst marker = "__DATA__";\nconst m2 = "__STAMP__";\n', encoding="utf-8")
_ph_out = _dtmp() / "phout"
_ph = vibe_lens.scan(_ph_root, _ph_out, analyze=False,
                     labels_path=_dtmp() / "phl.json", rules_path=_dtmp() / "phr.json")
_ph_page = (_ph_out / "phrepo-map.html").read_text(encoding="utf-8")
check("源码里写着占位符（__DATA__）也不会把页面脚本弄坏（单次替换，不是链式 replace）",
      (_ph.get("_gate") or {}).get("status") == "ran" and (_ph.get("_gate") or {}).get("fails") == []
      and "const marker = " in _ph_page and _ph_page.count("const G = {") == 1,
      f"gate={_ph.get('_gate')}")

# ---- 改动体检（P3）：两次提交之间动了什么 ----
# 问题来自"贴近 code review 的那一半"：diff 能给分组数字，但说不出"这次碰了枢纽 / 新长死码 / 越没越红线"。
# 夹具：真建一个 git 仓，提交两次，第二次删一个死码、加一个新死码、改一个枢纽、加一个测试。
_aud_root = Path(tempfile.mkdtemp()) / "audrepo"
(_aud_root / "lib").mkdir(parents=True)
(_aud_root / "test").mkdir()
(_aud_root / "pubspec.yaml").write_text("name: audrepo\n", encoding="utf-8")
(_aud_root / "lib" / "hub.dart").write_text("String hub() => 'H';\n", encoding="utf-8")
for i in range(10):      # 扇入 10 = 枢纽（HUB_FANIN）
    (_aud_root / "lib" / f"user{i:02d}.dart").write_text(
        "import 'hub.dart';\nString u%d() => hub();\n" % i, encoding="utf-8")
(_aud_root / "lib" / "main.dart").write_text(
    "import 'user00.dart';\nvoid main() { u0(); }\n", encoding="utf-8")
(_aud_root / "lib" / "old_dead.dart").write_text("String gone() => 'x';\n", encoding="utf-8")


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


_git(_aud_root, "init", "-q")
_git(_aud_root, "config", "user.email", "t@t")
_git(_aud_root, "config", "user.name", "t")
_git(_aud_root, "add", "-A")
_git(_aud_root, "commit", "-q", "-m", "first")
_aud_out = _dtmp() / "aud1"
_aud_prev = vibe_lens.scan(_aud_root, _aud_out, analyze=False,
                           labels_path=_dtmp() / "al1.json", rules_path=_dtmp() / "ar1.json")
(_aud_root / "lib" / "old_dead.dart").unlink()
(_aud_root / "lib" / "new_dead.dart").write_text("String fresh() => 'y';\n", encoding="utf-8")
(_aud_root / "lib" / "hub.dart").write_text("String hub() => 'H2';\n", encoding="utf-8")
(_aud_root / "test" / "hub_test.dart").write_text(
    "import 'package:audrepo/hub.dart';\nvoid main() { hub(); }\n", encoding="utf-8")
_git(_aud_root, "add", "-A")
_git(_aud_root, "commit", "-q", "-m", "second")
_aud_out2 = _dtmp() / "aud2"
_aud = vibe_lens.scan(_aud_root, _aud_out2, analyze=False,
                      labels_path=_dtmp() / "al2.json", rules_path=_dtmp() / "ar2.json",
                      diff_path=_aud_out / "findings.json")
_audit = ((_aud.get("diff") or {}).get("audit") or {})
check("改动体检能跑：两次快照之间算得出改了哪些文件",
      _audit.get("available") is True and _audit.get("changed", {}).get("total") == 4,
      str(_audit.get("changed")))
check("体检点名「碰了哪个枢纽」（不是只说改了 N 个文件）",
      [h["file"] for h in _audit.get("hubs_touched") or []] == ["lib/hub.dart"], str(_audit.get("hubs_touched")))
check("体检分清「新长的死码」与「消掉的死码」",
      [d["file"] for d in (_audit.get("dead") or {}).get("new") or []] == ["lib/new_dead.dart"]
      and [d["file"] for d in (_audit.get("dead") or {}).get("cleared") or []] == ["lib/old_dead.dart"],
      str(_audit.get("dead")))
check("分类按「文件在不在盘上」判删除，文档/配置不混进产品（这次：产品 2 / 测试 1 / 删除 1）",
      (_audit.get("changed") or {}).get("product") == 2
      and (_audit.get("changed") or {}).get("deleted") == 1,
      str(_audit.get("changed")))
check("体检报「测试动没动」（这次动了）", (_audit.get("changed") or {}).get("tests") == 1,
      str(_audit.get("changed")))
_aud_line = _audit.get("headline") or ""
check("体检给人话标题（含枢纽与死码，不是一堆键名）",
      "枢纽" in _aud_line and "死码" in _aud_line, _aud_line)
_aud_same = vibe_lens.scan(_aud_root, _dtmp() / "aud3", analyze=False,
                           labels_path=_dtmp() / "al3.json", rules_path=_dtmp() / "ar3.json",
                           diff_path=_aud_out2 / "findings.json")
_audit2 = ((_aud_same.get("diff") or {}).get("audit") or {})
check("同一棵树重扫：体检说「没有改动」而不是编一段",
      _audit2.get("available") is False and "同一棵树" in (_audit2.get("why") or ""), str(_audit2))
_story2 = vibe_lens.diff_story({"same_tree": False, "verdict": "无变化", "totals": {"improved": 0, "worsened": 0},
                                "clones": {"resolved": [], "new": [], "kept": 0, "grew": False}})
check("树变了但发现没变时，标题不许说「同一棵树」（那是两件事）",
      "树变了" in _story2["headline"], _story2["headline"])

# ---- 机器接口（P4 #10）：MCP over stdio + findings 键契约 ----
# 设计稿 docs/design/machine-interface.md 的三条：契约是 schema / 只读本地不联网 / 三入口。
# 测试直接对孩子进程说 JSON-RPC，不 import 服务器内部——测的是"真能对话"，不是"函数存在"。
_mcp_fixture = ROOT / "testdata" / "fixture"
_mcp_msgs = [
    {"jsonrpc": "2.0", "id": 1, "method": "initialize",
     "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                "clientInfo": {"name": "self_check", "version": "0"}}},
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
     "params": {"name": "vibe_lens_health", "arguments": {"repo": str(_mcp_fixture)}}},
    {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
     "params": {"name": "no_such_tool", "arguments": {}}},
    {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
     "params": {"name": "vibe_lens_health", "arguments": {}}},   # 缺 repo：不许猜
]
_mcp = subprocess.run([sys.executable, str(ROOT / "src" / "vibe_lens.py"), "--mcp"],
                      input="".join(json.dumps(m, ensure_ascii=False) + "\n" for m in _mcp_msgs)
                      + "这不是 JSON\n",
                      capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
_mcp_resp = {}
for ln in (_mcp.stdout or "").splitlines():
    ln = ln.strip()
    if not ln.startswith("{"):
        continue
    try:
        msg = json.loads(ln)
    except ValueError:
        continue
    if msg.get("id") is not None:
        _mcp_resp[msg["id"]] = msg
_ini = (_mcp_resp.get(1) or {}).get("result") or {}
check("MCP 握手：回 protocolVersion + serverInfo.name=vibe-lens",
      bool(_ini.get("protocolVersion")) and (_ini.get("serverInfo") or {}).get("name") == "vibe-lens",
      str(_ini)[:200])
_tools = (((_mcp_resp.get(2) or {}).get("result") or {}).get("tools")) or []
_names = sorted(t.get("name") for t in _tools)
check("MCP 工具面就是设计里的三个入口（scan 的读数 / trace / diff），不多不少",
      _names == ["vibe_lens_diff", "vibe_lens_health", "vibe_lens_trace"], str(_names))
_schema = next((t.get("inputSchema") or {} for t in _tools if t.get("name") == "vibe_lens_health"), {})
check("工具参数是显式 schema：repo 必填（语义字段不给默认值）",
      "repo" in (_schema.get("properties") or {}) and "repo" in (_schema.get("required") or []),
      str(_schema)[:200])
_health_txt = (((_mcp_resp.get(3) or {}).get("result") or {}).get("content") or [{}])[0].get("text") or ""
try:
    _health_obj = json.loads(_health_txt)
except ValueError:
    _health_obj = {}
check("调用返回机器可读的摘要（源文件数 + 健康摘要 + 快照），不是一段散文",
      (_health_obj.get("totals") or {}).get("source_files") == 7
      and bool((_health_obj.get("health") or {}).get("numbers"))
      and "repo_head" in (_health_obj.get("snapshot") or {}),   # 非 git 仓时可以是 None，但键必须在
      str(_health_obj)[:300])
_bad_tool = _mcp_resp.get(4) or {}
check("未注册的工具名必须报错（不是静默返回空）",
      bool(_bad_tool.get("error")) or ((_bad_tool.get("result") or {}).get("isError") is True),
      str(_bad_tool)[:200])
_missing_arg = _mcp_resp.get(5) or {}
check("缺必填参数（repo）必须报错——工具不替调用方猜仓",
      bool(_missing_arg.get("error")) or ((_missing_arg.get("result") or {}).get("isError") is True),
      str(_missing_arg)[:200])
check("坏 JSON 只回一条错误，服务器不退出（stdout 里后续响应还在）",
      bool(_mcp_resp.get(1)) and bool(_mcp_resp.get(2)), f"rc={_mcp.returncode}")

# findings 的稳定键：设计稿承诺"这些键不挪位、不改语义"——少一个就是机器接口断了
_key_out = _dtmp() / "keys"
_key_f = vibe_lens.scan(ROOT / "testdata" / "fixture", _key_out, analyze=False,
                        labels_path=_dtmp() / "kl.json", rules_path=_dtmp() / "kr.json")
_stable = ("schema_version", "snapshot", "repo", "languages", "files", "totals",
           "health", "signals", "rules", "capabilities")
_missing = [k for k in _stable if k not in _key_f]
check("findings 的机器接口契约：10 个稳定键一个都不少", _missing == [], str(_missing))

# ---- 修复单（#7）：findings → 给 agent 的处方（独立产物，不进判定）----
# 设计稿 docs/design/fix-tickets.md：五段一张单（id/kind/where/why/done）、不写代码、不排总分。
_tk_out = _dtmp() / "tk"
_tk = vibe_lens.scan(ROOT / "testdata" / "fixture", _tk_out, analyze=False,
                     labels_path=_dtmp() / "tkl.json", rules_path=_dtmp() / "tkr.json")
_tk_doc = json.loads((_tk_out / "tickets.json").read_text(encoding="utf-8"))
_tks = _tk_doc.get("tickets") or []
check("修复单落成独立产物：schema_version + 有单子 + md 也写了",
      _tk_doc.get("schema_version") == 1 and len(_tks) > 0
      and (_tk_out / "tickets.md").is_file(),
      f'count={len(_tks)} keys={list(_tk_doc)}')
_fields_ok = all(all(t.get(k) for k in ("id", "kind", "where", "why", "done")) for t in _tks)
check("一张单五段齐全（id/kind/where/why/done，done 不许空）", _fields_ok,
      str([sorted(t) for t in _tks[:1]]))
# where 必须能回源：dead/clone/hub 是文件，cycle 是两个成员
_where_ok = True
for t in _tks:
    if t["kind"] in ("cycle", "clone"):
        sides = []
        for s in str(t["where"]).split("↔"):
            s = s.strip()
            head, _, tail = s.rpartition(":")
            sides.append(head if tail.isdigit() else s)
        _where_ok = _where_ok and all((ROOT / "testdata" / "fixture" / s).exists() or
                                      (ROOT / "testdata" / "fixture" / s).is_dir() for s in sides if s)
    else:
        _where_ok = _where_ok and (ROOT / "testdata" / "fixture" / t["where"]).exists()
check("每张单的 where 都能回源到真文件（不是编的路径）", _where_ok, str(_tks[:2]))
# id 必须对得回 findings 的稳定身份
_dead_ids = set(_tk.get("orphans") or []) | set(_tk.get("test_only") or []) | set(_tk.get("script_only") or [])
_dead_ids |= {d["file"] for d in _tk.get("transitive_dead") or []}
_clone_ids = {c["id"] for c in _tk.get("clones_human") or []}
_hub_files = {s["file"] for s in _tk.get("signals") or [] if s.get("kind") == "hub" and not s.get("acked")}
_cyc_keys = {tuple(sorted(s.get("pair") or [])) for s in _tk.get("signals") or []
             if str(s.get("kind", "")).startswith("cycle") and not s.get("acked") and not s.get("structural")}
_unknown = []
for t in _tks:
    i = t["id"]
    if i.startswith("dead|"):
        ok = i.split("|", 1)[1] in _dead_ids
    elif i.startswith("clone|"):
        ok = i.split("|", 1)[1] in _clone_ids
    elif i.startswith("hub|"):
        ok = i.split("|", 1)[1] in _hub_files
    elif i.startswith("cycle|"):
        parts = i.split("|")
        ok = tuple(sorted(parts[2:])) in _cyc_keys
    else:
        ok = True       # redline 目前夹具里没有；有红线时另测
    if not ok:
        _unknown.append(i)
check("修复单的 id 全部对得回 findings 的稳定身份（不新造身份）", _unknown == [], str(_unknown))

_tk_clean = _dtmp() / "tkclean_repo"
(_tk_clean / "lib").mkdir(parents=True)
(_tk_clean / "pubspec.yaml").write_text("name: tkclean\n", encoding="utf-8")
(_tk_clean / "lib" / "main.dart").write_text("import 'helper.dart';\nvoid main() { h(); }\n", encoding="utf-8")
(_tk_clean / "lib" / "helper.dart").write_text("void h() {}\n", encoding="utf-8")
_tk_out2 = _dtmp() / "tkclean"
_tk_clean_scan = vibe_lens.scan(_tk_clean, _tk_out2, analyze=False,
                                labels_path=_dtmp() / "tl.json", rules_path=_dtmp() / "tr.json")
_tk_doc2 = json.loads((_tk_out2 / "tickets.json").read_text(encoding="utf-8"))
check("干净仓产出零张单（不硬凑），文件仍然写出",
      _tk_doc2.get("tickets") == [] and (_tk_out2 / "tickets.md").is_file(),
      str(_tk_doc2.get("tickets")))
check("修复单不进判定：findings 里只有指针（count/file），没有 tickets 内容",
      isinstance(_tk.get("_tickets"), dict) and _tk["_tickets"].get("count") == len(_tks)
      and _tk["_tickets"].get("file") == "tickets.json" and "tickets" not in _tk,
      str(_tk.get("_tickets")))

# ---- token 级克隆（#2）：改了名字的复制粘贴 ----
# 设计稿 docs/design/token-clones.md：独立 kind、不混进人工克隆、默认只报数不劝修、白名单带理由。
_tok_root = Path(tempfile.mkdtemp()) / "tokrepo"
(_tok_root / "lib").mkdir(parents=True)
(_tok_root / "pubspec.yaml").write_text("name: tokrepo\n", encoding="utf-8")
(_tok_root / "lib" / "main.dart").write_text("import 'alpha.dart';\nimport 'beta.dart';\n"
                                             "void main() { a(); b(); }\n", encoding="utf-8")
_alpha = ["void a() {", "  final items = <String>[];", "  for (var i = 0; i < 3; i++) {",
          "    items.add('alpha $i');", "    items.add('extra $i');", "  }",
          "  if (items.isEmpty) {", "    return;", "  }",
          "  final total = items.length;", "  print(items.join(','));", "  print(total);", "}"]
_beta = ["void b() {", "  final rows = <String>[];", "  for (var k = 0; k < 3; k++) {",
         "    rows.add('beta $k');", "    rows.add('extra $k');", "  }",
         "  if (rows.isEmpty) {", "    return;", "  }",
         "  final count = rows.length;", "  print(rows.join('|'));", "  print(count);", "}"]
(_tok_root / "lib" / "alpha.dart").write_text("\n".join(_alpha) + "\n", encoding="utf-8")
(_tok_root / "lib" / "beta.dart").write_text("\n".join(_beta) + "\n", encoding="utf-8")
_tok_out = _dtmp() / "tok"
_tokf = vibe_lens.scan(_tok_root, _tok_out, analyze=False,
                       labels_path=_dtmp() / "tkl.json", rules_path=_dtmp() / "tkr.json")
_toks = _tokf.get("clones_token") or []
check("改了名字的复制粘贴抓得到：逐字克隆 0、token 克隆 ≥1",
      (_tokf.get("clones_human") or []) == [] and len(_toks) >= 1,
      f'human={len(_tokf.get("clones_human") or [])} token={len(_toks)}')
check("token 克隆是独立 kind：id 前缀 tok-、不混进 clones_human",
      all(str(c["id"]).startswith("tok-") for c in _toks)
      and all(c["id"] not in {x["id"] for x in _tokf.get("clones_human") or []} for c in _toks),
      str([c["id"] for c in _toks]))
check("token 克隆只报数、不进健康摘要的分量（重复那一格仍是人工簇数）",
      [n for n in _tokf["health"]["numbers"] if n["key"] == "dup"][0]["value"]
      == len(_tokf.get("clones_human") or []),
      str([n for n in _tokf["health"]["numbers"] if n["key"] == "dup"]))
check("每簇至少有 2 个成员（同文件滑窗自己叠自己不算克隆）",
      all(len(c["members"]) >= 2 for c in (_tokf.get("clones_token") or []))
      and all(len(c["members"]) >= 2 for c in (_tokf.get("clones_human") or [])),
      str([[len(c["members"]) for c in _tokf.get("clones_token") or []]]))

# 逐字拷贝不该被 token 再报一遍（同一段重复，两种读法只留一种）
_tokdup_out = _dtmp() / "tokdup"
_tokdup = vibe_lens.scan(ROOT / "testdata" / "fixture", _tokdup_out, analyze=False,
                         labels_path=_dtmp() / "tdl.json", rules_path=_dtmp() / "tdr.json")
_human_spans = {frozenset((m["file"], m["start"], m["end"]) for m in c["members"])
                for c in _tokdup.get("clones_human") or []}
check("逐字克隆不会被 token 再报一遍（同一段重复只留一种读法）",
      not ({frozenset((m["file"], m["start"], m["end"]) for m in c["members"])
            for c in _tokdup.get("clones_token") or []} & _human_spans),
      f'human={len(_human_spans)} token={len(_tokdup.get("clones_token") or [])}')

# 白名单：显式、带理由与署名；缺署名必须抛
_ign = _dtmp() / "tok-ignore.json"
_ign.write_text(json.dumps({"repo": "tokrepo", "entries": [
    {"file": "lib/alpha.dart", "anchor": "void a() {", "why": "这两段是同一份模板的两个实例",
     "by": "self_check", "at": "2026-12-08T17:45+08:00"}]}, ensure_ascii=False), encoding="utf-8")
_tokf2 = vibe_lens.scan(_tok_root, _dtmp() / "tok2", analyze=False,
                        labels_path=_dtmp() / "tkl2.json", rules_path=_dtmp() / "tkr2.json",
                        token_ignore_path=_ign)
_ex = [c for c in _tokf2.get("clones_token") or [] if c.get("exempt")]
check("白名单命中要标出来（豁免 = 已豁免 + 理由），并且报出豁免了几条",
      len(_ex) >= 1 and bool(_ex[0].get("why")) and (_tokf2.get("clones_token_exempt") or 0) >= 1,
      str(_ex[:1]))
_bad_ign = _dtmp() / "tok-ignore-bad.json"
_bad_ign.write_text(json.dumps({"repo": "tokrepo", "entries": [
    {"file": "lib/alpha.dart", "anchor": "void a() {", "why": "缺署名"}]}, ensure_ascii=False),
    encoding="utf-8")
try:
    vibe_lens.scan(_tok_root, _dtmp() / "tok3", analyze=False,
                   labels_path=_dtmp() / "tkl3.json", rules_path=_dtmp() / "tkr3.json",
                   token_ignore_path=_bad_ign)
    _ign_raised = False
except ValueError:
    _ign_raised = True
check("白名单条目缺署名（by/at）必须抛——豁免也是一种判断", _ign_raised)

# ---- 时间线与热点（#8）：churn 叠结论 ----
# 设计稿 docs/design/timeline-hotspots.md：只看 churn 次数；热点 = churn 高 ∩ 有严重结论；
# 只有一次快照时趋势说"没有基线"，不编。
_ht_root = Path(tempfile.mkdtemp()) / "hotrepo"
(_ht_root / "lib").mkdir(parents=True)
(_ht_root / "pubspec.yaml").write_text("name: hotrepo\n", encoding="utf-8")
(_ht_root / "lib" / "main.dart").write_text("import 'busy.dart';\nvoid main() { busy(); }\n", encoding="utf-8")
(_ht_root / "lib" / "orphan.dart").write_text("void nobody() {}\n", encoding="utf-8")
(_ht_root / "lib" / "busy.dart").write_text("void busy() {}\n", encoding="utf-8")


def _ht_git(*args):
    return subprocess.run(["git", "-C", str(_ht_root), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


_ht_git("init", "-q")
_ht_git("config", "user.email", "t@t")
_ht_git("config", "user.name", "t")
_ht_git("add", "-A")
_ht_git("commit", "-q", "-m", "init")
for i in range(9):      # orphan 与 busy 都被改 10 次：只有 orphan 挂着"死码"这条结论
    (_ht_root / "lib" / "orphan.dart").write_text(f"void nobody() {{}}\n// touch {i}\n", encoding="utf-8")
    (_ht_root / "lib" / "busy.dart").write_text(f"void busy() {{}}\n// touch {i}\n", encoding="utf-8")
    _ht_git("add", "-A")
    _ht_git("commit", "-q", "-m", f"touch {i}")
_ht_out = _dtmp() / "hot"
_ht = vibe_lens.scan(_ht_root, _ht_out, analyze=False,
                     labels_path=_dtmp() / "htl.json", rules_path=_dtmp() / "htr.json")
_hot = _ht.get("hotspots") or {}
check("热点=churn 高 ∩ 有严重结论：改了 10 次的死码文件入选、健康的同频文件不入选",
      [h["file"] for h in _hot.get("items") or []] == ["lib/orphan.dart"]
      and "死码" in "".join((_hot.get("items") or [{}])[0].get("why") or []),
      str(_hot.get("items")))
check("每条热点带 churn 与「为什么是热点」的证据（不是只有文件名）",
      (_hot.get("items") or [{}])[0].get("churn") == 10
      and bool((_hot.get("items") or [{}])[0].get("why")),
      str((_hot.get("items") or [{}])[0]))
check("只有一次快照：趋势说「没有基线」，不编在变好/变差",
      (_ht.get("timeline") or {}).get("available") is False
      and "两次" in ((_ht.get("timeline") or {}).get("why") or ""),
      str(_ht.get("timeline")))
_ht2 = vibe_lens.scan(_ht_root, _dtmp() / "hot2", analyze=False,
                      labels_path=_dtmp() / "htl2.json", rules_path=_dtmp() / "htr2.json",
                      diff_path=_ht_out / "findings.json")
_tl = _ht2.get("timeline") or {}
check("两次快照：趋势给真实数字（克隆簇 from→to，快照数 2）",
      _tl.get("available") is True and (_tl.get("clone_clusters") or {}).get("to")
      == len(_ht2.get("clones_human") or []),
      str(_tl))
# 非 git 仓：churn 算不了，写原因，不抛也不编 0
_ng_out = _dtmp() / "ng"
_ng = vibe_lens.scan(ROOT / "testdata" / "fixture", _ng_out, analyze=False,
                     labels_path=_dtmp() / "ngl.json", rules_path=_dtmp() / "ngr.json")
check("非 git 仓：热点写「算不了 + 原因」，不是 0 次",
      (_ng.get("hotspots") or {}).get("available") is False
      and bool((_ng.get("hotspots") or {}).get("why")),
      str(_ng.get("hotspots")))

# ---- 运行时透视（#9）：用户给的 coverage 点亮"跑过"，自己不跑测试 ----
# 设计稿 docs/design/runtime-coverage.md：工具**永不执行目标仓代码**；没跑过 ≠ 死码；
# 静态死码 ∩ 跑过 = 动态入口（单列，不进建议删除）。
_cov_root = Path(tempfile.mkdtemp()) / "covrepo"
(_cov_root / "lib").mkdir(parents=True)
(_cov_root / "pubspec.yaml").write_text("name: covrepo\n", encoding="utf-8")
(_cov_root / "lib" / "main.dart").write_text("import 'used.dart';\nvoid main() { u(); }\n", encoding="utf-8")
(_cov_root / "lib" / "used.dart").write_text("void u() {}\nvoid extra() {}\n", encoding="utf-8")
(_cov_root / "lib" / "nobody.dart").write_text("void ghost() {}\n", encoding="utf-8")
_cov_file = _dtmp() / "lcov.info"
_cov_file.write_text(
    "SF:" + str(_cov_root / "lib" / "used.dart") + "\nDA:1,3\nDA:2,0\nend_of_record\n"
    "SF:" + str(_cov_root / "lib" / "nobody.dart") + "\nDA:1,1\nend_of_record\n", encoding="utf-8")
_cov_out = _dtmp() / "cov"
_cov = vibe_lens.scan(_cov_root, _cov_out, analyze=False, labels_path=_dtmp() / "cl.json",
                      rules_path=_dtmp() / "cr.json", coverage_path=_cov_file)
_covd = _cov.get("coverage") or {}
check("coverage 解析成「哪些文件跑过 + 各几行」",
      _covd.get("available") is True and (_covd.get("files") or {}).get("lib/used.dart", {}).get("covered_lines") == 1
      and (_covd.get("files") or {}).get("lib/nobody.dart", {}).get("covered_lines") == 1,
      str(_covd)[:300])
_node_rt = {n["id"]: n.get("runtime")
            for n in json.loads((_cov_out / "graph.json").read_text(encoding="utf-8"))["nodes"]}
check("节点带上 runtime 三态：跑过的 hit、没数据 unknown",
      _node_rt.get("lib/used.dart") == "hit" and _node_rt.get("lib/nobody.dart") == "hit",
      str({k: v for k, v in _node_rt.items() if k.startswith("lib/")}))
check("静态死码 ∩ 运行时跑过 = 动态入口（矛盾单列，不混进孤儿）",
      [c["file"] for c in (_covd.get("contradictions") or [])] == ["lib/nobody.dart"]
      and _cov.get("orphans") == ["lib/nobody.dart"],
      str(_covd.get("contradictions")))
check("修复单不给「动态入口」开删除单：那张单写清运行时跑过、别急着删",
      any(t["where"] == "lib/nobody.dart" and "动态入口" in (t.get("why") or "")
          for t in (json.loads((_cov_out / "tickets.json").read_text(encoding="utf-8")).get("tickets") or [])),
      str([t for t in json.loads((_cov_out / "tickets.json").read_text(encoding="utf-8")).get("tickets") or []
           if t["where"] == "lib/nobody.dart"])[:200])
_nc_out = _dtmp() / "nc"
_nc = vibe_lens.scan(ROOT / "testdata" / "fixture", _nc_out, analyze=False,
                     labels_path=_dtmp() / "ncl.json", rules_path=_dtmp() / "ncr.json")
check("没给 coverage：三态全 unknown，写「没提供」而不是 0% 覆盖",
      (_nc.get("coverage") or {}).get("available") is False
      and all(n.get("runtime") == "unknown"
              for n in json.loads((_nc_out / "graph.json").read_text(encoding="utf-8"))["nodes"]),
      str(_nc.get("coverage")))
_bad_cov = _dtmp() / "bad.lcov"
_bad_cov.write_text("这不是 coverage\n", encoding="utf-8")
try:
    vibe_lens.scan(_cov_root, _dtmp() / "bc", analyze=False, labels_path=_dtmp() / "bl.json",
                   rules_path=_dtmp() / "br.json", coverage_path=_bad_cov)
    _cov_raised = False
except ValueError:
    _cov_raised = True
check("不认识的 coverage 格式必须抛（不许静默当 0）", _cov_raised)

# ---- 二维降噪（#12）：视图不改判据；模板里必须有钻取/矩阵与无头钩子 ----
_tpl = (ROOT / "src" / "template.html").read_text(encoding="utf-8")
check("模板里有矩阵视图与板块钻取（视图层，不改判据）",
      'id="matrix"' in _tpl and "function openMatrix" in _tpl and "function drillToModule" in _tpl,
      "matrix/drill missing")
check("矩阵/钻取有无头验收入口（#matrix / #drill）——否则截图验不了交互",
      '"#matrix"' in _tpl and '"#drill"' in _tpl, "hooks missing")

# ---- 目标验收面板：判「承诺」那一半，和体检分两段摆在页面上（不合成一个分）----
_no_goals_page = (_fixture_out / "fixture-map.html").read_text(encoding="utf-8")
check("没给验收单时页面明说「未提供验收单 → 判不了」，不是静默隐藏",
      "未提供验收单" in _no_goals_page and "GOALS = {}" in _no_goals_page)
check("目标面板有无头验收入口（#selftest-goals）——否则截图验不了交互",
      '"#selftest-goals"' in _tpl, "hook missing")
_goals_demo = {
    "schema_version": 1,
    "snapshot": {"commit": "abc123", "evaluated_at": "2026-12-09T12:00:00"},
    "totals": {"pass": 1, "fail": 1, "unmeasured": 1},
    "items": [
        {"id": "G1", "goal": "可播 ≥175/193", "kind": "artifact", "state": "pass",
         "issues": [], "read": {"value": 180}, "blocker": None},
        {"id": "G2", "goal": "换源救得回", "kind": "artifact", "state": "fail",
         "issues": [{"kind": "value_below", "detail": "可播 104 < 175"}], "read": None, "blocker": None},
        {"id": "G3", "goal": "能过日子", "kind": "manual", "state": "unmeasured",
         "issues": [{"kind": "needs_human", "detail": "搜索多久出结果？"}], "read": None, "blocker": None},
    ],
}
_goals_out = Path(tempfile.mkdtemp()) / "fixture"
vibe_lens.scan(FIXTURE, _goals_out, analyze=False, labels_path=_dtmp() / "gpl.json",
               rules_path=_dtmp() / "gpr.json", goals=_goals_demo)
_goals_page = (_goals_out / "fixture-map.html").read_text(encoding="utf-8")
check("验收单注进页面：id / 目标 / 判不了的原因都在（人是看图判断的）",
      "G1" in _goals_page and "可播 ≥175/193" in _goals_page and "可播 104 < 175" in _goals_page,
      "goals data missing")
check("页面上有目标验收面板与渲染函数（与体检分开两段，不合成达成率）",
      'id="goals"' in _goals_page and "function renderGoals" in _goals_page
      and "达成率" not in _goals_page, "panel missing")

# ---- 信任面板（可观测性 v1）：把"查了什么 / 没查什么 / 凭什么信 / 下一步"压成一份数据 ----
# 设计动机（2026-12-10）：vibe coding 最大的问题是看不见，不是写错。面板要能回答"我能不能信这次体检"。
_tr = _tk.get("trust") or {}
check("信任面板落进 findings：四段齐全（查了什么/没查什么/凭什么信/下一步）",
      _tr.get("schema_version") == 1 and all(k in _tr for k in ("checked", "unknown", "evidence", "next")),
      str(list(_tr))[:200])
check("没查什么要具体点名（这次没跑眼线 + 没给 coverage）",
      any("眼线" in u.get("text", "") or "--no-analyze" in u.get("text", "") for u in _tr.get("unknown") or [])
      and any("coverage" in u.get("text", "") for u in _tr.get("unknown") or []),
      str(_tr.get("unknown"))[:300])
check("凭什么信带取数时刻与只读证据（不是一句「相信我们」）",
      bool((_tr.get("evidence") or {}).get("scanned_at")) and "target_writes" in (_tr.get("evidence") or {}),
      str(_tr.get("evidence"))[:200])
_tk_ids = [t["id"] for t in (json.loads((_tk_out / "tickets.json").read_text(encoding="utf-8")).get("tickets") or [])]
check("下一步直接取自修复单（前 3 张，不另编一份建议）",
      [n.get("id") for n in (_tr.get("next") or [])] == _tk_ids[:3], str(_tr.get("next"))[:300])
_tpl_trust = (ROOT / "src" / "template.html").read_text(encoding="utf-8")
check("页面有信任面板的钩子与折叠入口（#selftest-trust）",
      'id="trust"' in _tpl_trust and "renderTrust" in _tpl_trust and "#selftest-trust" in _tpl_trust,
      "trust hooks missing")
check("信任面板进了产物页（页面里的 F.trust 不是空的）",
      '"trust"' in (_tk_out / "fixture-map.html").read_text(encoding="utf-8"),
      "page missing trust")

# ---- 止血（v0.6.19）：未查 ≠ 通过 / 注入必须转义 / 评测锚 HEAD ----
# 审计结论：页面在"只跑了一只眼线"时给「无 ✅」，让人误以为安全。这一段钉住它。
_tpl_audit = (ROOT / "src" / "template.html").read_text(encoding="utf-8")
check("未查不许画成通过：页面不再出现「无 ✅」这句",
      "无 ✅" not in _tpl_audit, "template 仍在用「无 ✅」")
check("未查要说清：面板里写明「只覆盖跑过的」并给没查的清单",
      "只覆盖跑过的" in _tpl_audit and "capSpoken" in _tpl_audit, "missing honest hint")
check("注入必须转义：所有 JSON 占位符都过 _embed()（含 __FINDINGS__）",
      "def _embed(" in (ROOT / "src" / "vibe_lens.py").read_text(encoding="utf-8")
      and '"__FINDINGS__": _embed(' in (ROOT / "src" / "vibe_lens.py").read_text(encoding="utf-8"),
      "findings 未转义")
_emb = getattr(vibe_lens, "_embed", None)
check("_embed 真的把 </ 转掉（页面不会被 </script> 提前截断）",
      _emb is not None and '</script><b>' not in _emb({"x": "</script><b>"})
      and '\\/script' in _emb({"x": "</script><b>"}),
      "no _embed" if _emb is None else str(_emb({"x": "</script><b>"}))[:120])
check("评测输出带 HEAD 锚（换台机器也能说清标的是哪一版）",
      "HEAD" in (ROOT / "eval" / "precision.py").read_text(encoding="utf-8"), "precision 无 HEAD")

print("=" * 40)
if failures:
    print(f"SELF-CHECK FAIL：{len(failures)} 项不过 -> {failures}")
    sys.exit(1)
print("SELF-CHECK PASS：全部断言通过")
