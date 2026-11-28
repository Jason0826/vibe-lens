#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
vibe-lens — vibe coder 的代码体检仪：死代码候选 + 克隆簇 + 全景沙盘。

对目标仓库只读；产物写在 vibe-lens 自己的 out/ 下（或 --out 指定处）。

用法:
    python src/vibe_lens.py --repo <仓库路径> [--no-analyze] [--out <目录>]

v0.1 支持 Dart/Flutter 包（pubspec.yaml + lib/）；Java/TS 在路上（ROADMAP）。
"""
import argparse, hashlib, json, os, re, subprocess, sys, datetime
from pathlib import Path
from collections import defaultdict, deque

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DIRECTIVE_RE = re.compile(r"^\s*(?:import|export|part)\s+['\"]([^'\"]+)['\"]", re.M)
NAME_RE = re.compile(r"^name:\s*([^\s#]+)", re.M)
SKIP_DIRS = {"build", ".dart_tool", "vendor", "node_modules", ".git", "windows", "linux", "macos", "web"}
GEN_SEGMENT = "/generated/"          # 路径里带 generated 段的克隆簇单列，不算人工代码
WIN = 8                              # 至少 8 行有效代码才算克隆
ROLLUP_LIMIT = 2                     # 板块收拢：≤2 个 dart 文件的目录并入父级（定义单点，规则 6）

# ---------- 文件发现 ----------

def dart_files(root: Path):
    return sorted(p for p in root.rglob("*.dart"))

def find_packages(repo: Path):
    """仓库里每个 pubspec.yaml 算一个 Dart 包，返回 [(pkg_root, name)]。"""
    out = []
    for pub in sorted(repo.rglob("pubspec.yaml")):
        if any(part in SKIP_DIRS for part in pub.parts):
            continue
        text = pub.read_text(encoding="utf-8", errors="replace")
        m = NAME_RE.search(text)
        if not m:
            continue
        out.append((pub.parent, m.group(1)))
    return out

def rel_repo(p: Path, repo: Path):
    return p.relative_to(repo).as_posix()

def fingerprint(repo: Path):
    """只读证据：目标仓 .dart / pubspec.yaml 的 (字节, 修改时间)。
    扫描前后对比一致 = 零写入（边界 6 的机器可证版，规则 10 假设写进代码）。"""
    out = {}
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in files:
            if fn.endswith(".dart") or fn == "pubspec.yaml":
                p = Path(root) / fn
                try:
                    st = p.stat()
                    out[p.relative_to(repo).as_posix()] = (st.st_size, st.st_mtime_ns)
                except OSError:
                    pass
    return out

# ---------- import 图 ----------

def analyze_imports(repo, pkg, lib, pkg_name, fileset):
    edges, imported_by = {}, defaultdict(set)
    for f in fileset:
        text = f.read_text(encoding="utf-8", errors="replace")
        targets = set()
        for m in DIRECTIVE_RE.finditer(text):
            spec = m.group(1)
            if spec.startswith("dart:"):
                continue
            if spec.startswith("package:"):
                p, _, rest = spec[len("package:"):].partition("/")
                if p != pkg_name:
                    continue
                t = (lib / rest).resolve()
            else:
                t = (f.parent / spec).resolve()
            if t in fileset and t != f:
                targets.add(t)
        edges[f] = targets
        for t in targets:
            imported_by[t].add(f)
    return edges, imported_by

def bfs(seeds, edges):
    seen = set(seeds)
    q = deque(seeds)
    while q:
        for nxt in edges.get(q.popleft(), ()):
            if nxt not in seen:
                seen.add(nxt); q.append(nxt)
    return seen

def assign_modules(lib_files, rel):
    """板块 = 目录；≤ROLLUP_LIMIT 个文件的目录递归并入父级（取舍数报进 findings，规则 18）。
    板块键用原始目录（全仓唯一）；显示名美化归脸。返回 ({文件posix: 板块}, 收拢文件数)。"""
    files_of, parent_of = {}, {}
    for f in lib_files:
        p = rel(f)
        d = "/".join(p.split("/")[:-1]) or "/"
        files_of.setdefault(d, []).append(p)
        parent_of[d] = "/".join(d.split("/")[:-1]) if "/" in d else None
    depth = lambda d: 0 if d == "/" else d.count("/") + 1
    merged = 0
    for d in sorted(files_of.keys(), key=lambda x: -depth(x)):
        p = parent_of.get(d)
        # 只并入真实存在的父板块（有直接文件）；父级只是"路过目录"时不并——
        # 否则小目录会一路溶进远房祖先（contract/generated 会消失进 ui 大板块）
        if p is None or p not in files_of or len(files_of[d]) > ROLLUP_LIMIT:
            continue
        files_of[p].extend(files_of[d])
        merged += len(files_of[d])
        del files_of[d]
    return {x: d for d, fs in files_of.items() for x in fs}, merged

def find_sccs(edges, rel):
    """文件级 import 环：Kosaraju 强连通分量，>1 才是环。环在扩展时最容易越缠越大。"""
    adj, radj, nodes = defaultdict(list), defaultdict(list), set()
    for a, ts in edges.items():
        for b in ts:
            adj[a].append(b); radj[b].append(a); nodes.add(a); nodes.add(b)
    sys.setrecursionlimit(max(10000, len(nodes) + 100))
    seen, order = set(), []
    def dfs(u):
        seen.add(u)
        for v in adj[u]:
            if v not in seen: dfs(v)
        order.append(u)
    for u in nodes:
        if u not in seen: dfs(u)
    comp = {}
    def dfsr(u, c):
        comp[u] = c
        for v in radj[u]:
            if v not in comp: dfsr(v, c)
    c = 0
    for u in reversed(order):
        if u not in comp: c += 1; dfsr(u, c)
    groups = defaultdict(list)
    for u, k in comp.items(): groups[k].append(u)
    return [sorted(rel(f) for f in gs) for gs in groups.values() if len(gs) > 1]

# ---------- 克隆检测 ----------

PUNCT = re.compile(r"^[\s{}\[\]();,]+$")
LINE_COMMENT = re.compile(r"//.*$")

def norm_lines(text):
    """[(原始行号, 归一化文本)]——跳过空行/纯标点/注释，保留真实行号。"""
    out = []
    for no, raw in enumerate(text.splitlines(), 1):
        line = LINE_COMMENT.sub("", raw).strip()
        if not line or PUNCT.match(line):
            continue
        out.append((no, re.sub(r"\s+", " ", line)))
    return out

def find_clones(files, rel):
    table = defaultdict(list)   # hash -> [(file, norm_idx, first_orig, last_orig, window_texts)]
    for f in files:
        lines = norm_lines(f.read_text(encoding="utf-8", errors="replace"))
        for i in range(0, max(0, len(lines) - WIN + 1)):
            window = lines[i:i+WIN]
            h = hashlib.md5("\n".join(t for _, t in window).encode()).hexdigest()[:12]
            table[h].append((f, i, window[0][0], window[-1][0], [t for _, t in window]))
    blocks = []
    for h, occ in table.items():
        if len(occ) < 2:
            continue
        by_file = defaultdict(list)
        for f, i, fa, fb, w in occ:
            by_file[f].append((i, fa, fb, w))
        entries = []
        for f, spans in by_file.items():
            spans.sort()
            ei, efa, efb, ew = spans[0]
            for i, fa, fb, w in spans[1:]:
                if i == ei + 1:
                    efb, ew, ei = fb, ew + w, i
                else:
                    entries.append((f, efa, efb, ew)); ei, efa, efb, ew = i, fa, fb, w
            entries.append((f, efa, efb, ew))
        if len(entries) >= 2:
            blocks.append(entries)
    clusters = []
    for entries in blocks:
        placed = False
        for c in clusters:
            if any(f == pf and not (b < pa or a > pb) for (f, a, b, _) in entries for (pf, pa, pb, _) in c):
                c.extend(entries); placed = True; break
        if not placed:
            clusters.append(list(entries))
    result = []
    for c in clusters:
        members = [{"file": rel(f), "start": a, "end": b, "lines": b - a + 1, "sample": w[:3]}
                   for f, a, b, w in c]
        files_in = {m["file"] for m in members}
        result.append({
            "span": max(m["lines"] for m in members),
            "cross_file": len(files_in) > 1,
            "all_generated": all(GEN_SEGMENT in "/" + f for f in files_in),
            "members": members,
        })
    result.sort(key=lambda c: -c["span"])
    return result

# ---------- dart analyze ----------

def dart_analyze(pkg: Path):
    try:
        r = subprocess.run(["dart", "analyze", "--format", "machine", "."],
                           cwd=pkg, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=300)
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        return None, f"dart analyze 不可用: {type(e).__name__}"
    items = []
    for line in (r.stdout or "").splitlines():
        parts = line.split("•")
        if len(parts) >= 7 and parts[0] in ("WARNING", "INFO"):
            code, file, ln, msg = parts[2], parts[3], parts[4], parts[6]
            if code.startswith(("unused_", "dead_code")):
                items.append({"code": code, "file": file, "line": int(ln) if ln.isdigit() else 0, "message": msg})
    return items, None

# ---------- 出厂语法门 ----------

def js_gate(html_path):
    """HTML 内联脚本必须通过 node --check 才算出厂。
    （2026-11-28 事故：未加引号的 z-index 键让整页脚本静默炸掉——防它再犯。）"""
    import re as _re, subprocess as _sp, tempfile as _tmp
    html = Path(html_path).read_text(encoding="utf-8")
    fails = []
    for i, block in enumerate(_re.findall(r"(?s)<script>(.*?)</script>", html)):
        with _tmp.TemporaryDirectory() as td:
            p = Path(td) / f"blk{i}.js"
            p.write_text(block, encoding="utf-8")
            r = _sp.run(["node", "--check", str(p)], capture_output=True, text=True)
            if r.returncode != 0:
                lines = (r.stderr or "").strip().splitlines()
                fails.append(f"块{i}: {lines[-1] if lines else '未知错误'}")
    return fails

# ---------- 单包扫描 ----------

def scan_package(repo, pkg, pkg_name, analyze):
    lib = pkg / "lib"
    if not lib.is_dir():
        return None
    lib_files = dart_files(lib)
    if not lib_files:
        return None
    fileset = set(lib_files)
    edges, imported_by = analyze_imports(repo, pkg, lib, pkg_name, fileset)
    main_file = (lib / "main.dart").resolve()

    test_roots = dart_files(pkg / "test") + dart_files(pkg / "integration_test")
    standalone = dart_files(pkg / "tool") + dart_files(pkg / "bin")

    prod = bfs([main_file], edges) if main_file in fileset else set()
    test_reach = bfs(test_roots, edges) if test_roots else set()

    rel = lambda p: rel_repo(p, repo)
    orphans, transitive_dead, test_only = [], [], []
    for f in lib_files:
        if f == main_file or f in prod:
            continue
        if not imported_by.get(f):
            orphans.append(f)
        elif f in test_reach:
            test_only.append(f)
        else:
            transitive_dead.append(f)

    clones = find_clones(lib_files, rel)
    human = [c for c in clones if not c["all_generated"]]
    generated = [c for c in clones if c["all_generated"]]

    owner, mods_merged = assign_modules(lib_files, rel)
    mout = defaultdict(set)
    for a, ts in edges.items():
        ma = owner.get(rel(a))
        for b in ts:
            mb = owner.get(rel(b))
            if ma and mb and ma != mb:
                mout[ma].add(mb)
    cyc_mods = sorted((x, y) for x in mout for y in mout[x]
                      if x < y and x in mout.get(y, set()))

    warnings, err = (None, None)
    if analyze:
        warnings, err = dart_analyze(pkg)

    nodes = [{"id": rel(f), "lines": len(f.read_text(encoding="utf-8", errors="replace").splitlines()),
              "module": owner[rel(f)],
              "status": ("entry" if f == main_file else "orphan" if f in orphans
                         else "dead" if f in transitive_dead else "testonly" if f in test_only else "ok")}
             for f in lib_files]
    edges_out = [{"source": rel(a), "target": rel(b)} for a, ts in edges.items() for b in ts]

    return {
        "name": pkg_name, "root": rel(pkg),
        "totals": {"dart_files": len(lib_files),
                   "reachable_from_main": len(prod & fileset),
                   "orphans": len(orphans), "transitive_dead": len(transitive_dead),
                   "test_only": len(test_only),
                   "standalone_scripts": len(standalone)},
        "orphans": [rel(f) for f in orphans],
        "transitive_dead": [{"file": rel(f), "referenced_by": [rel(x) for x in imported_by[f]]}
                            for f in transitive_dead],
        "test_only": [rel(f) for f in test_only],
        "standalone_scripts": [rel(f) for f in standalone],
        "clones_human": human, "clones_generated_count": len(generated),
        "modules_merged": mods_merged,
        "cycles_file": find_sccs(edges, rel),
        "cycles_module": cyc_mods,
        "analyzer_unused": warnings, "analyzer_error": err,
        "graph": {"nodes": nodes, "edges": edges_out},
    }

# ---------- 主入口 ----------

def scan(repo: Path, out_dir: Path, analyze: bool):
    repo = repo.resolve()
    out_dir = Path(out_dir).resolve()
    if out_dir.is_relative_to(repo):
        raise ValueError(f"产物目录不能在被测仓库内部（边界 6：对目标仓零写入）: {out_dir} ⊆ {repo}")
    fp_before = fingerprint(repo)
    packages = [r for r in (scan_package(repo, p, n, analyze) for p, n in find_packages(repo)) if r]
    merged_clones = sorted([c for p in packages for c in p["clones_human"]], key=lambda c: -c["span"])
    findings = {
        "repo": str(repo), "packages": [p["name"] for p in packages],
        "totals": {k: sum(p["totals"][k] for p in packages)
                   for k in ("dart_files", "reachable_from_main", "orphans",
                             "transitive_dead", "test_only", "standalone_scripts")},
        "orphans": [o for p in packages for o in p["orphans"]],
        "transitive_dead": [d for p in packages for d in p["transitive_dead"]],
        "test_only": [t for p in packages for t in p["test_only"]],
        "clones_human": merged_clones,
        "clones_generated_count": sum(p["clones_generated_count"] for p in packages),
        "analyzer_unused": [w for p in packages for w in (p["analyzer_unused"] or [])],
        "analyzer_error": next((p["analyzer_error"] for p in packages if p["analyzer_error"]), None),
        "analyzer_ran": analyze,   # 边界规则20：没跑 analyze 时报告必须说"没跑"，不许冒充"无警告"
        "per_package": [{k: p[k] for k in ("name", "root", "totals", "analyzer_error")} for p in packages],
    }
    all_nodes = [n for p in packages for n in p["graph"]["nodes"]]
    mods = {}
    for n in all_nodes:
        e = mods.setdefault(n["module"], [0, 0]); e[0] += 1; e[1] += n["lines"]
    findings["modules"] = [{"module": k, "files": v[0], "lines": v[1]}
                           for k, v in sorted(mods.items(), key=lambda kv: (-kv[1][0], kv[0]))]
    findings["modules_merged"] = sum(p["modules_merged"] for p in packages)
    findings["structure"] = {"cycles_file": [c for p in packages for c in p["cycles_file"]],
                             "cycles_module": [c for p in packages for c in p["cycles_module"]]}
    fp_after = fingerprint(repo)
    changed = sorted(k for k in set(fp_before) | set(fp_after)
                     if fp_before.get(k) != fp_after.get(k))
    findings["scan_stats"] = {
        "files_fingerprinted": len(fp_before),
        "bytes_read_est": sum(v[0] for v in fp_before.values()),
        "target_writes": len(changed),
        "changed_files": changed[:20],
        "read_only_verified": not changed,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    graph = {"repo": findings["repo"],
             "nodes": [n for p in packages for n in p["graph"]["nodes"]],
             "edges": [e for p in packages for e in p["graph"]["edges"]]}
    (out_dir / "graph.json").write_text(json.dumps(graph, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "findings.json").write_text(json.dumps(findings, ensure_ascii=False, indent=1), encoding="utf-8")

    tpl = (Path(__file__).resolve().parent / "template.html").read_text(encoding="utf-8")
    stamp = json.dumps({"built": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "repo": str(repo)}, ensure_ascii=False)
    html = (tpl.replace("__DATA__", json.dumps(graph, ensure_ascii=False))
               .replace("__FINDINGS__", json.dumps(findings, ensure_ascii=False))
               .replace("__TITLE__", f"{repo.name} 代码沙盘")
               .replace("__STAMP__", stamp))
    (out_dir / f"{repo.name}-map.html").write_text(html, encoding="utf-8")
    findings["_gate"] = js_gate(out_dir / f"{repo.name}-map.html")
    return findings

def main():
    ap = argparse.ArgumentParser(description="vibe-lens 代码体检")
    ap.add_argument("--repo", required=True, help="目标仓库路径（只读）")
    ap.add_argument("--no-analyze", action="store_true", help="跳过 dart analyze")
    ap.add_argument("--out", default=None, help="产物目录（默认 out/<仓库名>/）")
    args = ap.parse_args()

    repo = Path(args.repo)
    if not repo.is_dir():
        sys.exit(f"仓库不存在: {repo}")
    out_dir = Path(args.out) if args.out else Path(__file__).resolve().parent.parent / "out" / repo.name
    f = scan(repo, out_dir, analyze=not args.no_analyze)

    t = f["totals"]
    print(f"dart 文件 {t['dart_files']} | main 可达 {t['reachable_from_main']} | 独立脚本 {t['standalone_scripts']}")
    print(f"孤儿(零引用) {t['orphans']} | 传递死码 {t['transitive_dead']} | 仅测试引用 {t['test_only']}")
    print(f"人工克隆簇 {len(f['clones_human'])} | 生成物克隆簇 {f['clones_generated_count']}(不计)")
    if f["analyzer_error"]:
        print(f"analyzer: {f['analyzer_error']}")
    else:
        print(f"analyzer unused 警告 {len(f['analyzer_unused'])}")
    print(f"输出 -> {out_dir}")

if __name__ == "__main__":
    main()
