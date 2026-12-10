#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
vibe-lens — vibe coder 的代码体检仪：死代码候选 + 克隆簇 + 全景沙盘。

对目标仓库只读；产物写在 vibe-lens 自己的 out/ 下（或 --out 指定处）。

用法:
    python src/vibe_lens.py --repo <仓库路径> [--no-analyze] [--out <目录>]
    python src/vibe_lens.py --repo <仓库路径> --trace <关键词>    # 功能反查（只读查询，不写产物）
    python src/vibe_lens.py --repo <仓库路径> --trace <关键词> --trace-json   # 同一份结果给机器

v0.1 支持 Dart/Flutter 包（pubspec.yaml + lib/）；Java/TS 在路上（ROADMAP）。
"""
import argparse, contextlib, fnmatch, hashlib, io, itertools, json, os, re, shlex, shutil, subprocess, sys, datetime, tempfile
from pathlib import Path
from collections import defaultdict, deque

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# 版本号只在这一处声明：CHANGELOG.md 顶部必须与它一致（self_check 会对账，
# 防"代码一处、文档一处"的漂移，规则 6/27）。发版时改这里 + CHANGELOG + 打 tag。
VERSION = "0.6.19"

DIRECTIVE_RE = re.compile(r"^\s*(?:import|export|part)\s+['\"]([^'\"]+)['\"]", re.M)
NAME_RE = re.compile(r"^name:\s*([^\s#]+)", re.M)
SKIP_DIRS = {"build", "dist", "coverage", ".dart_tool", "vendor", "node_modules", ".git", "windows", "linux", "macos", "web"}
GEN_SEGMENT = "/generated/"          # 生成物判据①：路径里带 generated 段（不用读文件就知道）
GEN_MARKER = "GENERATED"             # 生成物判据②：头部标记（生成器盖章的惯例，大小写不猜）
GEN_MARKER_LINES = 3                 # 只认头 3 行；判据取严的那一侧（理由见 is_generated）
WIN = 8                              # 至少 8 行有效代码才算克隆
DEAD_REF_SHOW = 5                    # 每个死码候选最多列几条点名（其余报数，取舍可见，规则 18）
# 死码候选的"名字"：文件名（脚本/测试常按路径点它）+ 文件里定义的类/枚举/mixin/typedef
SYMBOL_RE = re.compile(r"\b(?:class|mixin|enum|typedef|extension)\s+([A-Za-z_][A-Za-z0-9_]*)")
TEST_NAME_RE = re.compile(r"^[ \t]*(?:test|testWidgets|group)\s*\(\s*['\"](.+?)['\"]", re.M)
ROLLUP_LIMIT = 2                     # 板块收拢：≤2 个 dart 文件的目录并入父级（定义单点，规则 6）

# ---------- 语言探测器：一门语言一套"怎么读"，判据共用同一份图 ----------
# 2026-12-06（池 4）：Dart 能用档 + TS/JS 第一个产品级。死活 / 克隆 / 环 / 规则 / 反查 / 健康摘要
# 全都只吃「文件 + 边」，所以加一门语言 = 加一个探测器，判据一个都不改。
# 探测器里只放"读法"：包标记、源码根、入口、import 语法、解析、符号名——不放任何判定。

TS_IMPORT_RE = re.compile(
    r"""(?:\bfrom\s*|\bimport\s*\(\s*|\brequire\s*\(\s*|\bimport\s+)(['"])([^'"\n]+)\1""")
# TS 的"名字"：顶层声明（export 与否都算）。锚在行首，别把函数体里的局部变量也算进点名清单。
TS_SYMBOL_RE = re.compile(
    r"^[ \t]*(?:export\s+)?(?:declare\s+)?(?:default\s+)?(?:async\s+)?(?:abstract\s+)?"
    r"(?:class|function|const|let|var|interface|type|enum)\s+([A-Za-z_$][\w$]*)", re.M)
# 根 package.json 的 scripts 里"按路径点名"的入口（node packages/cli/src/cli.ts demo）。
ROOT_SCRIPT_PATH_RE = re.compile(r"[\w./\\-]+\.(?:[cm]?[jt]sx?|dart)")
# Python：两种 import 写法都算（import a.b / from .mod import x）；行号按语句起始行算。
# `from . import x` 也要认——那是最常见的包内相对引用，漏了会把同目录文件报成孤儿。
PY_IMPORT_RE = re.compile(
    r"^[ \t]*(?:from[ \t]+(?P<from>[.\w]+)[ \t]+import|import[ \t]+(?P<imp>[.\w]+(?:[ \t]*,[ \t]*[.\w]+)*))",
    re.M)
PY_SYMBOL_RE = re.compile(r"^[ \t]*(?:class|def)[ \t]+([A-Za-z_]\w*)", re.M)
# 入口约定：带 `if __name__ == "__main__"` 守卫的文件就是可执行入口（Python 没有 main.dart 那种单一约定）。
PY_MAIN_RE = re.compile(r"^[ \t]*if[ \t]+__name__[ \t]*==[ \t]*['\"]__main__['\"]", re.M)
PY_NAME_RE = re.compile(r"""^[ \t]*name[ \t]*=[ \t]*['"]([^'"]+)['"]""", re.M)


class Detector:
    """一个语言的读法。判据不认识语言，只认这里产出的文件与边。"""
    lang = ""
    marker = ""
    source_dir = ""
    test_dirs = ()
    side_dirs = ()
    exts = ()
    symbol_re = None

    def package_name(self, manifest_text):
        m = NAME_RE.search(manifest_text)                  # pubspec: name: x
        if m:
            return m.group(1)
        try:                                               # package.json: {"name": "x"}
            v = json.loads(manifest_text).get("name")
        except ValueError:
            return None
        return v if isinstance(v, str) and v.strip() else None

    def files(self, root: Path):
        if not root.is_dir():
            return []
        return sorted(p for p in root.rglob("*")
                      if p.is_file() and p.suffix in self.exts
                      and not any(part in SKIP_DIRS for part in p.parts))

    def imports(self, text):
        raise NotImplementedError

    def resolve(self, f, spec, pkg, name, registry):
        raise NotImplementedError

    def entries(self, pkg, src_root, hints=()):
        raise NotImplementedError

    def entry_file(self, pkg):
        got = self.entries(pkg, pkg / self.source_dir)
        return got[0] if got else None

    def analyze(self, repo, pkg):
        """独立眼线（Dart 有 analyzer，TS 有 tsc；都没有的语言如实说"没有"）。"""
        return eye_result("（没有独立眼线）", (None, "missing", "这门语言还没有独立眼线"))


class DartDetector(Detector):
    lang = "dart"
    marker = "pubspec.yaml"
    source_dir = "lib"
    test_dirs = ("test", "integration_test")
    side_dirs = ("tool", "bin")
    exts = (".dart",)
    symbol_re = SYMBOL_RE

    def imports(self, text):
        for m in DIRECTIVE_RE.finditer(text):
            yield m.group(1).strip(), text.count("\n", 0, m.start()) + 1

    def resolve(self, f, spec, pkg, name, registry):
        """package:本包/x → lib/x；package:别的包/x → 那个包的 lib/x（跨包边）；相对 → f.parent/x。"""
        if spec.startswith("dart:"):
            return None
        if spec.startswith("package:"):
            p, _, rest = spec[len("package:"):].partition("/")
            if p == name:
                return (pkg / self.source_dir / rest).resolve()
            hit = registry.get(p)
            return (hit[0] / hit[1].source_dir / rest).resolve() if hit else None
        return (f.parent / spec).resolve()

    def entries(self, pkg, src_root, hints=()):
        main = src_root / "main.dart"
        return [main.resolve()] if main.is_file() else []

    def analyze(self, repo, pkg):
        return eye_result("dart analyze", dart_analyze(pkg))


class TsDetector(Detector):
    lang = "ts"
    marker = "package.json"
    source_dir = "src"
    test_dirs = ("test", "tests", "__tests__")
    side_dirs = ("scripts", "bin", "tool")
    exts = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
    symbol_re = TS_SYMBOL_RE

    def imports(self, text):
        for m in TS_IMPORT_RE.finditer(text):
            yield m.group(2).strip(), text.count("\n", 0, m.start()) + 1

    def _try(self, base: Path):
        """NodeNext 的写法：'./x.js' 的真实文件是 x.ts；'./dir' 是 dir/index.ts。"""
        cands = [base]
        if base.suffix in (".js", ".jsx", ".mjs", ".cjs"):
            cands += [base.with_suffix(e) for e in (".ts", ".tsx", ".mts", ".cts")]
        cands += [Path(str(base) + e) for e in self.exts]
        for c in cands:
            if c.is_file():
                return c.resolve()
        for e in self.exts:
            c = base / ("index" + e)
            if c.is_file():
                return c.resolve()
        return None

    def resolve(self, f, spec, pkg, name, registry):
        if spec.startswith("."):
            return self._try(f.parent / spec)
        # 裸包名：先认本仓的 workspace 包（@scope/name 或 name，可带子路径），否则是外部依赖。
        parts = spec.split("/")
        for cut in (2, 1):
            if len(parts) < cut:
                continue
            cand = "/".join(parts[:cut])
            hit = registry.get(cand)
            if not hit:
                continue
            root, det = hit
            rest = spec[len(cand):].lstrip("/")
            if rest:
                return self._try(root / det.source_dir / rest) or self._try(root / rest)
            return det.entry_file(root)
        return None

    def _strings(self, v):
        if isinstance(v, str):
            yield v
        elif isinstance(v, list):
            for x in v:
                yield from self._strings(x)
        elif isinstance(v, dict):
            for x in v.values():
                yield from self._strings(x)

    def entries(self, pkg, src_root, hints=()):
        """入口：package.json 的 main/module/exports/bin + src/index.*（约定）+ 根 scripts 点名的路径。
        npm 仓的真实入口常常只写在根 scripts 里（node packages/cli/src/cli.ts）——不认它，
        cli.ts 就会被报成孤儿（假死码）。根 scripts 指向包外的路径不算这个包的入口。"""
        out = []
        manifest_path = pkg / "package.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            manifest = {}
        vals = [manifest.get("main"), manifest.get("module")]
        vals += list(self._strings(manifest.get("exports")))
        vals += list(self._strings(manifest.get("bin")))
        for v in vals:
            f = self._try(pkg / v) if isinstance(v, str) and not v.startswith("..") else None
            if f and f not in out:
                out.append(f)
        f = self._try(src_root / "index")
        if f and f not in out:
            out.append(f)
        for h in hints:
            r = self._try(Path(h))
            if r and r.is_relative_to(pkg) and r not in out:
                out.append(r)
        return out

    def analyze(self, repo, pkg):
        # TS 的眼线是**仓级**的（tsc 的检查单位是 tsconfig 项目）：scan() 统一跑一次，
        # 这里返回 None，表示"这只眼不按包算"——不是"没跑"。
        return None


class PyDetector(Detector):
    """Python（P2 自审）：src-layout + pyproject.toml。
    入口不靠文件名（没有 main.py 这种单一约定），靠 `if __name__ == "__main__"` 守卫——
    那是这门语言自己的"我是入口"声明（规则 8：语法不推语义，这里用的是语法本身）。"""
    lang = "py"
    marker = "pyproject.toml"
    source_dir = "src"
    test_dirs = ("test", "tests")
    side_dirs = ("tool", "scripts", "bin", "eval")
    exts = (".py",)
    symbol_re = PY_SYMBOL_RE

    def package_name(self, manifest_text):
        m = PY_NAME_RE.search(manifest_text)
        return m.group(1) if m else None

    def imports(self, text):
        for m in PY_IMPORT_RE.finditer(text):
            line = text.count("\n", 0, m.start()) + 1
            if m.group("from"):
                yield m.group("from"), line
            else:
                for mod in m.group("imp").split(","):
                    mod = mod.strip()
                    if mod:
                        yield mod, line

    def resolve(self, f, spec, pkg, name, registry):
        """相对引用按 Python 的规则数点（. = 当前目录，.. = 上一级）；
        绝对引用先看 src-layout（src/x.py），再看包根（x.py），最后当外部依赖。"""
        if spec.startswith("."):
            dots = len(spec) - len(spec.lstrip("."))
            base = f.parent
            for _ in range(dots - 1):
                base = base.parent
            rest = spec.lstrip(".")
            return self._try_mod(base / rest.replace(".", "/")) if rest else None
        mod = spec.replace(".", "/")
        for base in (pkg / self.source_dir, pkg):
            hit = self._try_mod(base / mod)
            if hit:
                return hit
        return None

    def _try_mod(self, base: Path):
        for c in (base.with_suffix(".py"), base / "__init__.py"):
            if c.is_file():
                return c.resolve()
        return None

    def entries(self, pkg, src_root, hints=()):
        out = []
        for f in self.files(src_root):
            try:
                if PY_MAIN_RE.search(f.read_text(encoding="utf-8", errors="replace")):
                    out.append(f.resolve())
            except OSError:
                continue
        return out

    def analyze(self, repo, pkg):
        return eye_result("python -m compileall", py_compile_check(repo, pkg / self.source_dir))


DETECTORS = (DartDetector(), TsDetector(), PyDetector())
SOURCE_SUFFIXES = tuple(e for d in DETECTORS for e in d.exts)
MANIFEST_NAMES = tuple(d.marker for d in DETECTORS)


def detector_for(rel_path):
    """按扩展名找探测器（只用于"这文件用什么读法"这类小事：名字口径、测试目录判定）。"""
    ext = Path(rel_path).suffix
    return next((d for d in DETECTORS if ext in d.exts), None)


def all_source_files(repo: Path):
    """全仓源码文件（跳过 SKIP_DIRS）。只用于"不在任何包内的那些"的诚实计数。"""
    out = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in files:
            if os.path.splitext(fn)[1] in SOURCE_SUFFIXES:
                out.append(Path(root) / fn)
    return out


def find_packages(repo: Path):
    """仓里每个包：Dart 认 pubspec.yaml，TS/JS 认 package.json。返回 [(root, name, detector)]。
    同一个目录两种标记都有时 Dart 优先——加一门语言不许改动原有口径。"""
    out, seen = [], set()
    for det in DETECTORS:
        for m in sorted(repo.rglob(det.marker)):
            if any(part in SKIP_DIRS for part in m.parts):
                continue
            root = m.parent
            if root in seen:
                continue
            name = det.package_name(m.read_text(encoding="utf-8", errors="replace"))
            if not name:
                continue
            seen.add(root)
            out.append((root, name, det))
    return out


def root_script_hints(repo: Path):
    """根 package.json 的 scripts 里按路径点名的脚本（绝对路径）。npm 仓的"真实入口"常在这儿。"""
    p = repo / "package.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return []
    out = []
    for v in (data.get("scripts") or {}).values():
        out.extend((repo / h).resolve() for h in ROOT_SCRIPT_PATH_RE.findall(str(v)))
    return out


def analyzed_packages(pkg_defs):
    """真正会产生分析的包：有源码根、且源码根里有源文件（与 scan_package 同一个口径）。
    包外文件的「包内」边界就按这个算：根 package.json 没有 src/ 时它不算包，
    它下面的 scripts/ 就是包外（soulbridge 的 55 个根脚本就是这么来的）。"""
    return [(p, n, d) for p, n, d in pkg_defs if d.files(p / d.source_dir)]


def outside_source_files(repo, pkg_roots):
    """不在任何（真扫过的）包内的源文件。"""
    return [f for f in all_source_files(repo) if not any(f.is_relative_to(r) for r in pkg_roots)]


def outside_dependents(repo, outside, fileset, registry):
    """包外源文件里「依赖本仓产品代码」的那些：印成边、进图，**只当依赖者**。

    口径只有这一处（规则 6）：
      · 依赖者 = 沿 import 走能走到任何一个包内源文件（直接或传递）；
      · 走不到的 → 不进图（改了产品代码也波及不到它），但**报数**，不假装扫过（规则 18/20）；
      · 它自己的死活**不判**：包外脚本多半由命令行点名（node scripts/x.mjs），没有 import 它是正常的，
        把它报成孤儿就是假死码（与"按根 scripts 点名认入口"同一个道理）。

    返回 {"files": {绝对路径: 行数}, "edges": [(a, b)], "total": 包外文件总数}。
    """
    rel = lambda p: rel_repo(p, repo)
    outside_set = set(outside)
    edges, inbound, lines = {f: set() for f in outside}, defaultdict(set), {}
    for f in outside:
        det = detector_for(rel(f))
        if det is None:
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lines[f] = len(text.splitlines())
        for spec, _line in det.imports(text):
            t = det.resolve(f, spec, repo, repo.name, registry)
            if t is None or t == f:
                continue
            if t in fileset or t in outside_set:
                edges[f].add(t)
                inbound[t].add(f)
    # 反向走一次（不逐个 BFS）：从"直接 import 了包内文件"的包外文件出发，沿"谁 import 我"
    # 往上走——走到的每个包外节点都（传递地）能连到产品代码。
    seeds = {u for t in fileset for u in inbound.get(t, ()) if u in outside_set}
    connected, q = set(), deque(seeds)
    while q:
        x = q.popleft()
        if x in connected:
            continue
        connected.add(x)
        q.extend(inbound.get(x, ()))
    # 边只留两端都有节点的：脚本的"叶子帮手"（只被脚本 import、自己不 import 产品代码）不在范围内——
    # 产品改动波及不到它，把它画进来只会让图变糊；但边指向不存在的节点会让沙盘直接崩（悬空边）。
    inside_nodes = connected | fileset
    return {"files": {f: lines.get(f, 0) for f in connected},
            "edges": [(a, b) for a in connected for b in edges[a] if b in inside_nodes],
            "total": len(outside)}

def rel_repo(p: Path, repo: Path):
    return p.relative_to(repo).as_posix()

def is_generated(rel_path: str, text: str) -> bool:
    """生成物的**唯一判据**（两半，满足任一即算）：

    ① 路径里带 `/generated/` 段——最便宜也最常见（生成器一般就往那儿写）；
    ② 否则看头部 3 行有没有 `GENERATED` 标记（生成器盖章的惯例）。

    「打标」不等于「过滤」：文件照样进扫描、照样报行数，只是**不进人工枢纽候选**
    （扇入天然很大的契约/常量表会把每轮都变成假警报），改成单列一栏。
    koi 的 agent 反馈原话：「生成物我认，但它别跟人工枢纽混在一张榜上」。

    判据刻意取严（只认前 3 行、只认大写）：把人工代码误判成生成物 = 把它从检查里
    **藏起来**（更坏）；把生成物漏判成人工 = 多一条看得见的噪声（可接受）。
    两个方向的代价不对等，所以不确定时不打标。
    """
    if GEN_SEGMENT in "/" + rel_path:
        return True
    return any(GEN_MARKER in ln for ln in text.splitlines()[:GEN_MARKER_LINES])

# ---------- 语义标注：板块"各管什么"（人/agent 的判断，不是机器推断） ----------
# 存在 vibe-lens 自己这边（labels/<仓库名>.json），目标仓一个字节都不写。
# 键 = 板块键（仓内相对目录）→ 换机器、换绝对路径都不丢。

LABELS_DIR = Path(__file__).resolve().parent.parent / "labels"

def default_labels_path(repo: Path) -> Path:
    return LABELS_DIR / f"{repo.name}.json"

def load_labels(path: Path):
    """标注库。文件不存在 = 没标注（返回 None）；文件读坏 = 抛错。两种事不许混（规则 11）。"""
    path = Path(path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"标注文件不是合法 JSON：{path} -> {e}")
    labels = data.get("labels")
    if not isinstance(labels, dict):
        raise ValueError(f"标注文件缺 labels 对象：{path}")
    for k, v in labels.items():
        if not isinstance(v, dict) or not str(v.get("text") or "").strip():
            raise ValueError(f"标注 {k!r} 缺 text 字段（空标注不算标注）：{path}")
        if not v.get("by"):
            raise ValueError(f"标注 {k!r} 没写 by（谁说的这个板块干什么，必须留名）：{path}")
    return data

def set_labels(path: Path, repo: Path, items, by: str):
    """写/更新标注（唯一写入点）。items = {板块键: 职责文本}。by 必填：标注要留名。"""
    if not by:
        raise ValueError("set_labels 必须给 by（标注要留名，规则 7）")
    for k, v in items.items():
        if not str(v or "").strip():
            raise ValueError(f"板块 {k!r} 的职责文本为空——空标注不算标注")
    path = Path(path)
    data = load_labels(path) or {"repo": Path(repo).name, "labels": {}}
    at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    for k, v in items.items():
        data["labels"][k] = {"text": v.strip(), "by": by, "at": at}
    data["repo"] = Path(repo).name
    data["updated"] = at
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return data

# ---------- 声明式架构规则：把意图写下来，扫描器当法官 ----------
# 图能算"依赖往哪流"，算不出"该不该"。所以两件事分开管：
#   红线（deny）  你写「pages 不许 import ui」→ 机器查违规；违规就是违规，除非写进 except
#   认领（ack）  你写「这个环/这个枢纽是设计如此」→ 它从"结构异常"走进"已认领"，理由留在图上
# 规则库落在 vibe-lens 自己家（rules/<仓库名>.json），**目标仓一个字节不写**（边界 6）。
# 没有规则文件 ≠ 架构没问题：报告写"未声明（判不了）"，绝不写"通过"（规则 20 空样本不是判决）。

RULES_DIR = Path(__file__).resolve().parent.parent / "rules"
HUB_FANIN = 10           # lib 内被 ≥ 这么多文件直接 import 算"枢纽"：要么认领，要么拆
RULES_VERSION = 1
SCHEMA_VERSION = 7        # 形状版本：v7 起 _gate 从 list 变成 {status,fails,reason}（没装 node 是 missing，不是崩）
                          # v6（2026-12-08）：死码多一档 script_only（仅脚本引用），板块环多 structural 标记
                          # v5（2026-12-07）：独立眼线统一成一只眼——analyzer_unused / analyzer_error /
                          # analyzer_note 退场，改成 analyzer_off / analyzer_ran / analyzer_findings /
                          # analyzer_errors，per_package[].analyzer 带 status（ok / failed / missing）。
                          # TS 也有眼线了（tsc --noEmit），"这个仓没有 Dart 包"这种含糊说法退场
                          # v4（2026-12-06）：包外依赖者接线——新增 findings.outside（total/connected/
                          # unconnected，只当依赖者、不判死活）、graph 节点多一种 status="outside"；
                          # scan_stats.outside_packages 退场（同一个数现在归 findings.outside 一处）
                          # v3（2026-12-06）：totals.dart_files → totals.source_files（TS 产品级，
                          # 同一个字段不能再叫 dart）；新增 languages / per_package[].lang / analyzer_note
                          # v2 起带 findings.files（本次扫描的文件清单）——对比时要分清「文件被删掉」和
                          # 「文件被修好」，只靠死码名单分不出来（两者在名单里都是"不在了"）
# 沙盘里内嵌一份可搜的源码：输入关键词当场反查，不用回命令行（"看得见"是产品的一半）。
# 总量超上限就不内嵌，界面降级成只搜路径——降级要如实写在页面上，不许静默少一块能力。
SEARCH_EMBED_LIMIT = 8 * 1024 * 1024

def build_search_index(lib_texts, edges, test_files, side_files, outside_files=(), limit: int = SEARCH_EMBED_LIMIT):
    """给界面用的搜索索引：{文件: 源码} + **与命令行反查同一份依赖边**（lib/脚本/测试/包外都在内）。
    总量超上限时不内嵌，带 reason 返回（界面据此降级并说明，规则 18 取舍可见）。
    为什么连脚本和测试的边也带：命令行 --trace 的波及面就是这么算的，页面少一块就会给出
    两个不同的数——同一个问题两个答案，比没有答案更糟。
    包外依赖者（outside_files）同理：它们在图上有节点，波及面里要按"包外"单独说一句。"""
    total = sum(len(t.encode("utf-8")) for t in lib_texts.values())
    base = {"bytes": total, "limit": limit, "files": len(lib_texts),
            "tests": len(test_files), "scripts": len(side_files),
            "outside": len(outside_files), "edges": len(edges)}
    if total > limit:
        return dict(base, embedded=False,
                    reason=f"源码共 {total / 1048576:.1f} MB，超过内嵌上限 {limit / 1048576:.0f} MB"
                           "——本页只搜路径；内容反查请用命令行 --trace")
    return dict(base, embedded=True, texts=dict(sorted(lib_texts.items())),
                edge_list=edges, test_files=sorted(test_files), side_files=sorted(side_files),
                outside_files=sorted(outside_files))

def default_rules_path(repo: Path) -> Path:
    return RULES_DIR / f"{Path(repo).name}.json"

def load_rules(path: Path, repo_name: str = None):
    """规则库。文件不存在 = 没声明（返回 None）；读坏/缺字段/版本不认识 = 抛错。两种事不许混（规则 11）。
    repo_name 给了就校验文件属于谁——两份同名 checkout 或拷来的规则文件不该静默套到别的仓上。"""
    path = Path(path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"规则文件不是合法 JSON：{path} -> {e}")
    if not isinstance(data, dict):
        raise ValueError(f"规则文件顶层必须是对象：{path}")
    ver = data.get("version", RULES_VERSION)
    if ver != RULES_VERSION:
        raise ValueError(f"规则库版本 {ver} 不认识（本工具只认 {RULES_VERSION}）——别猜，先升工具")
    if repo_name and data.get("repo") and data["repo"] != repo_name:
        raise ValueError(f"这份规则库属于 {data['repo']!r}，不是 {repo_name!r}：{path}"
                         "——别把别的仓的红线套到这个仓上")
    deny, acks = data.get("deny", []), data.get("acks", [])
    if not isinstance(deny, list) or not isinstance(acks, list):
        raise ValueError(f"规则文件的 deny / acks 必须是数组：{path}")
    for r in deny:
        tos = r.get("to")
        if not r.get("from") or not tos or not str(r.get("why") or "").strip():
            raise ValueError(f"deny 规则缺 from/to/why（没有理由的红线不是红线）：{r!r}")
        if not isinstance(tos, list):
            raise ValueError(f"deny 规则的 to 必须是数组：{r!r}")
        if "except" in r and not isinstance(r["except"], list):
            raise ValueError(f"deny 规则的 except 必须是数组（仓内相对路径的 glob 列表）：{r!r}")
    for a in acks:
        if a.get("kind") not in ("cycle-module", "cycle-file", "hub"):
            raise ValueError(f"认领的 kind 只会是 cycle-module / cycle-file / hub：{a!r}")
        if not str(a.get("why") or "").strip():
            raise ValueError(f"认领必须写理由（why）：{a!r}")
        if a["kind"] == "hub":
            if not str(a.get("file") or "").strip():
                raise ValueError(f"hub 认领要给 file（非空路径）：{a!r}")
            continue
        pair = a.get("pair")
        if not (isinstance(pair, list) and len(pair) >= 2 and all(str(x).strip() for x in pair)):
            raise ValueError(f"{a['kind']} 认领要给 pair（板块环正好两项；文件环把环里文件都写上）: {a!r}")
        if a["kind"] == "cycle-module" and len(pair) != 2:
            raise ValueError(f"板块环只能两项（A | B）：{a!r}")
    return data

def parse_rule_arg(raw: str):
    """--set-rule 的写法（一条命令一条规则）：
         deny: A -> B[,C] |except: glob1,glob2 = 为什么这条红线存在
         ack-cycle: A | B = 为什么这个板块环是设计如此（正好两项）
         ack-cycle-file: a.dart | b.dart [| c.dart …] = 为什么这个文件环是设计如此
                        （find_sccs 报的 SCC 里有几个文件就写几个）
         ack-hub: 文件路径 = 为什么它该是枢纽
    `|except:` 有位置要求（必须在 = 前）；放错位置、写空、少项都抛错——不许静默失效。"""
    head, sep, why = raw.partition("=")
    if not sep:
        raise ValueError(f"--set-rule 必须带「= 理由」，收到：{raw!r}")
    if "|except:" in why:
        raise ValueError(f"|except: 要写在「= 理由」前面（放后面会静默失效）：{raw!r}")
    why = why.strip()
    if not why:
        raise ValueError(f"--set-rule 的理由不能为空（没有理由的红线不是红线）：{raw!r}")
    body, has_except, tail = head.partition("|except:")
    kind, _, payload = body.partition(":")
    kind, payload = kind.strip(), payload.strip()
    excepts = [g.strip() for g in tail.split(",") if g.strip()] if has_except else []
    if has_except and not excepts:
        raise ValueError(f"|except: 后面要跟至少一个仓内相对路径 glob：{raw!r}")
    if kind == "deny":
        fr, arrow, to = payload.partition("->")
        if not arrow or not fr.strip() or not to.strip():
            raise ValueError(f"deny 要写成 「deny: A -> B[,C] = 理由」，收到：{raw!r}")
        if "|" in to:
            raise ValueError(f"deny 的 to 里别写 |（那是认领的分隔符）：{raw!r}")
        tos = [t.strip() for t in to.split(",") if t.strip()]
        if not tos:
            # 写成「-> ,」会产出 to: []，load_rules 拒收 → 规则库被写坏（评审判定的原话）
            raise ValueError(f"deny 的 to 不能是空的（写成 A -> B[,C]）：{raw!r}")
        return {"kind": "deny", "from": fr.strip(), "to": tos,
                "except": excepts, "why": why}
    if kind == "ack-hub":
        if not payload or "|" in payload:
            raise ValueError(f"ack-hub 要写成 「ack-hub: 文件路径 = 理由」，收到：{raw!r}")
        return {"kind": "hub", "file": payload, "why": why}
    if kind in ("ack-cycle", "ack-cycle-file"):
        parts = [p.strip() for p in payload.split("|") if p.strip()]
        if len(parts) < 2 or (kind == "ack-cycle" and len(parts) != 2):
            raise ValueError(f"{kind} 要写成 「{kind}: A | B = 理由」"
                             + ("（板块环正好两项）" if kind == "ack-cycle" else "（文件环把环里文件都写上）")
                             + f"，收到：{raw!r}")
        return {"kind": "cycle-module" if kind == "ack-cycle" else "cycle-file",
                "pair": parts, "why": why}
    raise ValueError(f"不认识的规则类型 {kind!r}（deny / ack-cycle / ack-cycle-file / ack-hub）")

def set_rule(path: Path, repo: Path, raw: str, by: str):
    """写/更新一条规则（唯一写入点）。同一条（同类同键）重复写 = 覆盖理由，不会长出两条。"""
    if not by:
        raise ValueError("set_rule 必须给 by（规则要留名，规则 7）")
    item = parse_rule_arg(raw)
    path = Path(path)
    data = load_rules(path, Path(repo).name) or {"repo": Path(repo).name, "version": RULES_VERSION,
                                                "deny": [], "acks": []}
    data["version"] = RULES_VERSION
    at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    if item["kind"] == "deny":
        same = [r for r in data["deny"]
                if r["from"] == item["from"] and sorted(r["to"]) == sorted(item["to"])]
        slot = same[0] if same else None
        if slot is None:
            used = [int(r["id"][1:]) for r in data["deny"]
                    if str(r.get("id", "")).startswith("D") and r["id"][1:].isdigit()]
            slot = {"id": f"D{max(used) + 1 if used else 1}"}
            data["deny"].append(slot)
        slot.update({"from": item["from"], "to": item["to"],
                     "except": item.get("except") or [], "why": item["why"],
                     "by": by, "at": at})
    else:
        def same_ack(a):
            if a.get("kind") != item["kind"]:
                return False
            return a.get("file") == item.get("file") if item["kind"] == "hub" \
                else sorted(a.get("pair") or []) == sorted(item.get("pair") or [])
        same = [a for a in data["acks"] if same_ack(a)]
        slot = same[0] if same else None
        if slot is None:
            used = [int(a["id"][1:]) for a in data["acks"]
                    if str(a.get("id", "")).startswith("A") and a["id"][1:].isdigit()]
            slot = {"id": f"A{max(used) + 1 if used else 1}"}
            data["acks"].append(slot)
        slot.update({"kind": item["kind"], "why": item["why"], "by": by, "at": at})
        if item["kind"] == "hub":
            slot["file"] = item["file"]; slot.pop("pair", None)
        else:
            slot["pair"] = item["pair"]; slot.pop("file", None)
    data["repo"] = Path(repo).name
    data["updated"] = at
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return data

def _guard_alive(repo, guard):
    """认领里写的"仓内守卫"还在不在：只检查文件存在且非空，**不替人跑门禁**（工具只读、零依赖）。
    守卫没了 = 这条认领失去保护，要按 stale 点名——这正是它能管的退化信号（规则 12/49）。"""
    if not guard:
        return None
    try:
        p = Path(repo) / guard
        return p.is_file() and p.stat().st_size > 0
    except OSError:
        return False


def cycle_shape(relation, module_files, edges_by_dir, module_out=None):
    """一条板块环是「结构性」还是「真缠绕」。返回 (structural, 理由)。

    为什么要有这一刀（2026-12-07 评测读数）：koi 10 条开放环全是同一类噪声——判据要能把它们
    分出来（别占待处理清单），但**不能把真缠绕一起降噪**。两条机械判据：
      ① 父子板块：一个板块是另一个的子目录。父目录既装着内核/杂项，又装着子板块，
         子板块 import 父目录里的通用件（failure / types / spacing）就成环——板块粒度问题，
         不是两个设计模块互相缠绕。
      ② 组装根接线：某个方向的所有 import 都出自**同一个文件**，且那个文件自己也 import 了
         ≥3 个板块（它是个组装根，不是"只导出一次"的普通文件），且对面板块有 ≥2 个文件。
         把接线挪到组装层（或拆出 composition 模块）环就消失。
    两个文件互引、或一个普通文件只 import 对方一次，都**不算**结构性——那是真缠绕。
    """
    if not relation:
        return False, None
    if relation.startswith("父子"):
        return True, ("父子板块：父目录同时装着内核/杂项与子板块，环由板块粒度造成"
                      "（不是两个设计模块缠绕）")
    module_out = module_out or {}
    for (a, b), edges in edges_by_dir.items():
        srcs = {src for src, _ in edges}
        if len(srcs) != 1:
            continue
        src = next(iter(srcs))
        if len(module_files.get(b) or ()) < 2 or len(module_out.get(src) or ()) < 3:
            continue
        return True, (f"组装根接线：{a} → {b} 的 import 全出自 {src}"
                      f"（它自己 import 了 {len(module_out[src])} 个板块；{b} 有 {len(module_files[b])} 个文件）"
                      "；把接线挪到组装层即消失")
    return False, None


def evaluate_rules(rules, modules, nodes, edges, cycles_file, cycles_module, path, repo_name, generated,
                   repo=None):
    """把规则库套到扫描结果上。返回 findings['rules'] + findings['signals']。
    signals = 环与枢纽的信号流；被认领的仍在名单里（带理由），只是不算"待处理"。
    generated = {仓内相对路径: 是否生成物}（判据在 is_generated，这里只消费）。
    生成物枢纽不进 signals（它们不算"待处理"），单列在 hubs_generated——但**认领照样生效**：
    把一条正确的认领变成"空洞认领"等于逼用户删掉自己的判断（koi 的 A1 就是这种）。
    空样本不是判决：没声明规则就是 verdict=undeclared，不是 pass。"""
    known = {m["module"] for m in modules}
    mod_of = {n["id"]: n["module"] for n in nodes}
    deny = (rules or {}).get("deny", [])
    acks = (rules or {}).get("acks", [])
    violations, orphan_deny, excepted = [], [], 0
    for r in deny:
        tos = list(r["to"])
        missing = [m for m in [r["from"], *tos] if m not in known]
        if missing:
            # 规则指向不存在的板块 = 这条红线在空转（改造/改名后最容易发生），必须点名
            orphan_deny.append({"id": r.get("id"), "from": r["from"], "to": tos,
                                "missing": missing, "why": r.get("why")})
        for e in edges:
            a, b = e["source"], e["target"]
            if mod_of.get(a) != r["from"] or mod_of.get(b) not in tos:
                continue
            if any(fnmatch.fnmatch(a, g) for g in r.get("except") or []):
                excepted += 1   # 例外放行了多少条必须报出来：全 pass 且没有这个数，就是不可复核
                continue
            violations.append({"rule": r.get("id"), "from_file": a, "to_file": b,
                               "from_module": r["from"], "to_module": mod_of.get(b),
                               "why": r.get("why")})
    violations.sort(key=lambda v: (v["from_file"], v["to_file"]))
    # 枢纽：lib 内被 ≥HUB_FANIN 个文件直接 import（扇入只数 lib，脚本/测试不算架构）
    fan_in = defaultdict(int)
    for e in edges:
        fan_in[e["target"]] += 1
    hubs_all = [{"file": f, "fan_in": n} for f, n in sorted(fan_in.items(), key=lambda kv: (-kv[1], kv[0]))
                if n >= HUB_FANIN and f in mod_of]
    # 生成物的扇入天然很大（契约/常量表/客户端），混进来等于每轮都报一次假警报。
    # 默认排除出"人工枢纽候选"，但**不删除**：单列一栏，扇入照报，认领照样生效。
    hubs = [h for h in hubs_all if not generated.get(h["file"])]
    hubs_generated = [h for h in hubs_all if generated.get(h["file"])]
    ack_map = {}
    for a in acks:
        key = ("hub", a["file"]) if a["kind"] == "hub" else (a["kind"], tuple(sorted(a["pair"])))
        ack_map[key] = a
    signals, used, broken_guards = [], set(), []

    def ack_state(kind, key):
        """返回 (认领对象 or None, 这条认领是否真的生效)。守卫文件没了就不生效——认领失去保护。"""
        a = ack_map.get(key)
        if not a:
            return None, False
        used.add(key)
        alive = _guard_alive(repo, a.get("guard"))
        if alive is False:
            broken_guards.append({"id": a.get("id"), "kind": kind, "key": a.get("file") or a.get("pair"),
                                  "guard": a.get("guard"), "why": a.get("why")})
            return a, False
        return a, True

    # 板块粒度/接线方式 —— 板块环分档要用（判据在 cycle_shape 一处）
    module_files = defaultdict(set)
    for n in nodes:
        module_files[n["module"]].add(n["id"])
    mod_dir_edges = defaultdict(list)
    module_out = defaultdict(set)
    for e in edges:
        ma, mb = mod_of.get(e["source"]), mod_of.get(e["target"])
        if ma and mb and ma != mb:
            mod_dir_edges[(ma, mb)].append((e["source"], e["target"]))
            module_out[e["source"]].add(mb)

    for pair in cycles_module:
        a, live = ack_state("cycle-module", ("cycle-module", tuple(sorted(pair))))
        members = tuple(sorted(pair))
        relation = _relation(members[0], members[1])
        sub = {(x, y): v for (x, y), v in mod_dir_edges.items() if x in members and y in members}
        structural, structural_why = cycle_shape(relation, module_files, sub, module_out)
        signals.append({"kind": "cycle-module", "pair": list(pair),
                        "acked": live, "why": (a or {}).get("why"), "by": (a or {}).get("by"),
                        "guard": (a or {}).get("guard"),
                        "guard_alive": _guard_alive(repo, (a or {}).get("guard")),
                        "relation": relation,
                        "structural": structural, "structural_why": structural_why})
    for pair in cycles_file:
        a, live = ack_state("cycle-file", ("cycle-file", tuple(sorted(pair))))
        signals.append({"kind": "cycle-file", "pair": list(pair),
                        "acked": live, "why": (a or {}).get("why"), "by": (a or {}).get("by")})
    for h in hubs:
        a, live = ack_state("hub", ("hub", h["file"]))
        signals.append({"kind": "hub", "file": h["file"], "fan_in": h["fan_in"],
                        "acked": live, "why": (a or {}).get("why"), "by": (a or {}).get("by")})
    # 生成物枢纽：照样过 ack_state（否则一条正确的认领会退化成"空洞认领"），只是不进 signals
    gen_hubs_out = []
    for h in hubs_generated:
        a, live = ack_state("hub", ("hub", h["file"]))
        gen_hubs_out.append({"file": h["file"], "fan_in": h["fan_in"],
                             "acked": live, "why": (a or {}).get("why"), "by": (a or {}).get("by")})
    orphan_acks = [{"id": a.get("id"), "kind": a["kind"], "key": a.get("file") or a.get("pair"),
                    "why": a.get("why")}
                   for a in acks if ((("hub", a["file"]) if a["kind"] == "hub"
                                      else (a["kind"], tuple(sorted(a["pair"])))) not in used)]
    open_signals = [s for s in signals if not s["acked"] and not s.get("structural")]
    # 判定四态：违规 / 空转 / 通过 / 未声明。
    # 注意两条不许糊：① 没声明规则（或一条红线都没立、只有认领）→ undeclared，不是通过；
    # ② 红线指向已消失的板块 / 认领的守卫文件没了 → stale，那段保护根本不存在（规则 20）。
    verdict = ("undeclared" if (rules is None or not deny) else
               "violated" if violations else
               "stale" if (orphan_deny or orphan_acks or broken_guards) else "pass")
    return {
        "path": str(path), "repo": repo_name,
        "exists": rules is not None, "version": RULES_VERSION,
        "deny_declared": len(deny), "violations": violations,
        "violations_count": len(violations),
        "files_in_violation": len({v["from_file"] for v in violations}),
        # 被 except 放行的条数：pass 必须能被复核——否则一条 `|except: *` 就能造出无法检查的"全过"
        "excepted_count": excepted,
        "orphan_deny": orphan_deny,
        "acks_declared": len(acks), "acks_applied": len(used), "orphan_acks": orphan_acks,
        "hub_threshold": HUB_FANIN,
        # 生成物枢纽单列：不进"待处理"，但要看得见（不然它们就从报告里消失了，规则 18）
        "hubs_generated": gen_hubs_out,
        # 结构性环单列：不进"待处理"，但也不许消失（取舍要可见）——理由在 cycle_shape 一处
        "structural_cycles": [{"pair": s["pair"], "why": s.get("structural_why")}
                              for s in signals if s.get("structural")],
        "signals_open": len(open_signals), "signals_acked": sum(1 for s in signals if s["acked"]),
        "guards_broken": broken_guards,
        "verdict": verdict,
    }, signals

def fingerprint(repo: Path):
    """只读证据：目标仓源码与清单文件（.dart / .ts 等 + pubspec.yaml / package.json）的 (字节, 修改时间)。
    扫描前后对比一致 = 零写入（边界 6 的机器可证版，规则 10 假设写进代码）。
    指纹必须覆盖"真正被读过的那些文件"——只盯 .dart 的指纹对 TS 仓是空头支票。"""
    out = {}
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in files:
            if os.path.splitext(fn)[1] not in SOURCE_SUFFIXES and fn not in MANIFEST_NAMES:
                continue
            p = Path(root) / fn
            try:
                st = p.stat()
                out[p.relative_to(repo).as_posix()] = (st.st_size, st.st_mtime_ns)
            except OSError:
                pass
    return out

# ---------- import 图 ----------

VIBE_HOME = Path(__file__).resolve().parent.parent   # vibe-lens 自己的仓根（"我家"）


def guard_paths(repo, out_dir=None, labels_path=None, rules_path=None, goals_path=None):
    """产物/标注/规则三类写入面都不许落在被测仓内部（边界 6）。
    唯一判定点：scan() 与 main() 写盘之前都先过这一关——**先校验再写**，
    否则 `--set-rule --rules <仓内路径>` 会先把文件写进目标仓，再抛错（评审判定：破坏了零写入承诺）。

    例外只有一处（P2 自审）：**被测仓就是 vibe-lens 自己**。那时 out/ · labels/ · rules/ 就是
    产品自己的家，写它们不是"往别人的仓里写"。只读约束是给别人的仓的，不是给自己的。"""
    repo = Path(repo).resolve()
    if repo == VIBE_HOME:
        return
    for what, p in (("产物目录", out_dir), ("标注库", labels_path), ("规则库", rules_path),
                    ("验收单", goals_path)):
        if p is None:
            continue
        p = Path(p).resolve()
        if p.is_relative_to(repo):
            raise ValueError(f"{what}不能落在被测仓库内部（边界 6：对目标仓零写入）: {p} ⊆ {repo}")

def analyze_imports(repo, pkg, det, pkg_name, fileset, registry=None, sources=None):
    """建边。fileset = 允许成为目标的**全仓**文件集；sources = 这一轮要读的文件（默认 = fileset）。
    两者分开是因为跨包：一个包的边要对齐全仓解析，但只该读这个包自己的文件（否则每包都算一遍全仓）。
    解析归探测器（语言各一套）；边本身是全仓统一的一份——跨包红线才判得出来。"""
    edges, imported_by = {}, defaultdict(set)
    for f in (sources if sources is not None else fileset):
        text = f.read_text(encoding="utf-8", errors="replace")
        targets = set()
        for spec, _line in det.imports(text):
            t = det.resolve(f, spec, pkg, pkg_name, registry or {})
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

def _relation(a, b):
    """两个板块的结构关系：父子 / 同父并列 / 不同分支。
    同样一句"互相 import"，父子是"子目录回引父"（常常是正常的），并列才是真的跨层缠绕——
    这层信息决定要不要断，不该让读代码的人自己去推（koi 的 agent 第 5 条）。"""
    if a == b:
        return "自环"
    if b.startswith(a + "/"):
        return f"父子（{b} 在 {a} 下）"
    if a.startswith(b + "/"):
        return f"父子（{a} 在 {b} 下）"
    pa = a.rsplit("/", 1)[0] if "/" in a else "/"
    pb = b.rsplit("/", 1)[0] if "/" in b else "/"
    if pa == pb:
        return f"同父并列（都在 {pa} 下）"
    return f"不同分支（{pa} ↔ {pb}）"


def _mutual(edges, members):
    """这些节点在给定边集里还两两互达吗（用来判断"删掉这条边，环还在不在"）。"""
    adj = defaultdict(set)
    for a, b in edges:
        if a in members and b in members:
            adj[a].add(b)

    def reach(s, t):
        seen, stack = set(), [s]
        while stack:
            n = stack.pop()
            if n == t:
                return True
            for m in adj[n]:
                if m not in seen:
                    seen.add(m)
                    stack.append(m)
        return False

    return all(reach(x, y) for x in members for y in members if x != y)


def find_sccs(edges):
    """import 环：Kosaraju 强连通分量，>1 才是环。键原样返回（这里是仓内相对路径）。
    在**全仓**的边上算：跨包的环（包 A 的板块 ↔ 包 B 的板块）也算得出来。
    环在扩展时最容易越缠越大，所以它是最该先被看见的那个信号。"""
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
    for u in sorted(nodes):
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
    return sorted(sorted(gs) for gs in groups.values() if len(gs) > 1)

# ---------- 功能反查：关键词 → 命中文件 → 反向 import 闭包 → 受影响的测试 ----------
# 回答"这功能在哪、改它会碰到谁"。**只做到文件级**：方法级的跨语言调用链要给每门语言写一套
# 分析器再设解析率门槛，那笔账在文件级答案被人核对过之前不划算（候选池 1 的取舍，规则 52）。
# 它不猜语义：命中靠关键词，闭包靠 import——所以答案可核对（错的能当场看出来）。
#
# 范围写死在这里，也打进输出：别让读者自己猜答案盖住了哪。
#   命中  只扫 lib/（生产代码；tool/ 和测试里的同一个词不算"功能住在这"）
#   依赖  反向闭包扫这个包里所有 dart 文件：lib/ + tool/ + bin/ + test/ + integration_test/
#         ——脚本 import 了命中文件，它一样会被改坏；只算 lib 会低估近四成（koi 实测）

TRACE_LIMIT = 5          # 命中最多列 5 个，其余报数（取舍可见，规则 18）
TRACE_HIT_CAP = 20       # 内容命中计分封顶：一个词出现 200 次不该压过路径命中
TRACE_HUB_FANIN = 10     # fan_in ≥ 它就叫"枢纽"（生成物/契约/客户端会把影响面放大）
TRACE_SHOW_NAMES = 6     # 每个板块最多列几个文件名
TRACE_SHOW_TESTS = 10    # 最多列几个测试文件名

def trace_hits(files, kw, rel):
    """命中 = 路径含关键词，或内容含关键词。计分：路径命中 3 分，内容每处 1 分（封顶）。"""
    out = []
    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        occ = text.lower().count(kw)
        path_hit = kw in rel(f).lower()
        if not (path_hit or occ):
            continue
        out.append({"file": rel(f), "path_hit": path_hit, "occurrences": occ,
                    "lines": len(text.splitlines()),
                    "generated": is_generated(rel(f), text),
                    "score": (3 if path_hit else 0) + min(occ, TRACE_HIT_CAP)})
    return out

def trace_query(repo, keyword, limit: int = TRACE_LIMIT):
    """反查：关键词 → 命中文件（≤limit）+ 反向闭包（谁依赖它们，含传递）+ 受影响测试。
    零命中返回空结果，那是"没找到"；空关键词抛错——两种事不许混（规则 11）。"""
    repo = Path(repo).resolve()
    if not str(keyword or "").strip():
        raise ValueError("反查关键词不能为空——空关键词等于查全部，不是一次查询")
    kw = keyword.strip().lower()
    rel = lambda p: rel_repo(p, repo)
    hits, impacted, tests, by_module = [], set(), set(), defaultdict(set)
    outside_impacted = set()
    packages, packages_without_src = [], []
    scope_hits, scope_deps = set(), set()
    # 包外依赖者只算一次（全仓视角）：它们可能 import 任何一个包的文件，塞进单包循环会算漏。
    pkg_defs = find_packages(repo)
    live = analyzed_packages(pkg_defs)
    registry, all_src = {}, []
    for p, name, det in live:
        registry.setdefault(name, (p, det))
        all_src.extend(f.resolve() for f in det.files(p / det.source_dir))
    dep = outside_dependents(repo, outside_source_files(repo, [p for p, _, _ in live]),
                             set(all_src), registry)
    dep_edges, outside_rel = defaultdict(set), {rel(f) for f in dep["files"]}
    for a, b in dep["edges"]:
        dep_edges[b].add(a)
    for pkg, pkg_name, det in pkg_defs:
        scope_hits.add(f"{det.source_dir}/")
        scope_deps.update(f"{d}/" for d in [det.source_dir, *det.side_dirs, *det.test_dirs])
        src_root = pkg / det.source_dir
        src_files = [p.resolve() for p in det.files(src_root)] if src_root.is_dir() else []
        if not src_files:
            packages_without_src.append(pkg_name)   # 有清单但没源码根（纯脚本包）
            continue
        packages.append(pkg_name)
        # 反向图的节点 = 这个包里所有源文件：源码根（生产）+ 脚本 + 测试。
        # 只算源码根会把"改了就断"的脚本漏掉（koi 实测低估近四成）——脚本也是依赖者。
        scripts = [p.resolve() for d in det.side_dirs for p in det.files(pkg / d)]
        test_files = [p.resolve() for d in det.test_dirs for p in det.files(pkg / d)]
        graph_files = src_files + scripts + test_files
        fileset, test_set = set(graph_files), set(test_files)
        _, imported_by = analyze_imports(repo, pkg, det, pkg_name, fileset)
        # 包外依赖者的边也并进来：不并的话"改了共享模块会波及哪些根脚本"这一步问不到（TS 第二刀的由来）。
        for b, srcs in dep_edges.items():
            imported_by[b].update(srcs)
        owner, _ = assign_modules(src_files, rel)
        pkg_hits = trace_hits(src_files, kw, rel)
        by_rel = {rel(f): f for f in src_files}
        src_set = set(src_files)
        for h in pkg_hits:
            h["module"] = owner.get(h["file"], "/")
            # fan_in = 直接被几个文件 import。数字大的那是枢纽（生成物/契约/客户端），
            # 它命中是因为"到处都提到它"，不代表功能长在那儿——不标出来，答案会被枢纽带偏。
            # fan_in 含脚本与测试的引用，所以另记 fan_in_side：不然"被 16 个文件引用"
            # 和下面影响面那句"范围 lib/ + tool/ + bin/"放在一起对不上账。
            importers = imported_by.get(by_rel[h["file"]], ())
            h["fan_in"] = len(importers)
            h["fan_in_side"] = sum(1 for f in importers if f not in src_set)
        hits.extend(pkg_hits)

        # 反向闭包：从命中文件出发沿"谁 import 我"往上走。传递依赖必须在内——
        # 只算一层的话，跨了两跳的页面会消失，而那正是最会崩的那一层。
        # 闭包不排除"自己也被命中"的文件：提到这个词 和 依赖这个文件 是两个问题，
        # 一个文件可以同时是两者（夹具里 main 就是），排掉它会让答案凭空少一块。
        seeds = {f for f in src_files if rel(f) in {h["file"] for h in pkg_hits}}
        closure, q = set(), deque(seeds)
        while q:
            for nxt in imported_by.get(q.popleft(), ()):
                if nxt in closure:
                    continue
                closure.add(nxt)
                q.append(nxt)
        for f in closure:
            r = rel(f)
            if f in test_set:
                tests.add(r)          # 测试单列，不和业务文件混成一个数字
            else:
                impacted.add(r)
                if r in outside_rel:
                    outside_impacted.add(r)
                by_module[owner.get(r) or (r.rsplit("/", 1)[0] if "/" in r else "/")].add(r)

    hits.sort(key=lambda h: (-h["score"], h["file"]))
    # 范围如实写：命中只在源码根里找，依赖者算源码 + 脚本 + 测试（目录名由探测器给）。
    return {
        "query": keyword.strip(), "packages": packages,
        "packages_without_lib": packages_without_src,
        "scope": {"hits": sorted(scope_hits), "dependents": sorted(scope_deps)},
        "hits": hits[:limit], "hits_all": hits, "hits_matched": len(hits),
        "hits_dropped": max(0, len(hits) - limit), "hits_limit": limit,
        "impact": {
            "count": len(impacted), "files": sorted(impacted),
            "outside": sorted(outside_impacted),
            "by_module": [{"module": m, "files": sorted(fs)}
                          for m, fs in sorted(by_module.items(), key=lambda kv: (-len(kv[1]), kv[0]))],
            "tests": sorted(tests),
        },
    }

def print_trace(tr):
    """给人看的那一份。机器读 trace_query 返回的 dict（--trace 不写任何产物：只读查询）。"""
    hits_scope = " / ".join(tr["scope"]["hits"]) or "源码根"
    deps_scope = " + ".join(tr["scope"]["dependents"]) or "源码根"
    print(f'反查「{tr["query"]}」· 包 {", ".join(tr["packages"]) or "（无）"}')
    if not tr["packages"]:
        if tr["packages_without_lib"]:
            print(f'  有包（{", ".join(tr["packages_without_lib"])}）但没有源码根——反查只把源码根')
            print("  当成「功能住的地方」，纯脚本包查不了（不是没命中，是查不了）")
        else:
            print("  这个仓里没有认识的包（Dart 认 pubspec.yaml + lib/，TS/JS 认 package.json + src/）")
            print("  ——不是没命中，是没得查")
        return
    if not tr["hits"]:
        print(f"  没命中：关键词在 {hits_scope} 的路径和内容里都没出现——是没找到，不是出错")
        print("  关键词是字面匹配：英文命名的代码里用中文词（如「起播」）命中不了，")
        print("  换代码里真实出现的词再试（如 play / start / launch）")
        return
    listed, dropped = len(tr["hits"]), tr["hits_dropped"]
    tail = f"，只列前 {listed}，余 {dropped} 个被舍" if dropped else ""
    print(f'  命中 {tr["hits_matched"]} 个文件{tail}（依据：路径命中 / 内容命中处数）')
    for h in tr["hits"]:
        why = " + ".join((["路径"] if h["path_hit"] else []) + ([f"内容 {h['occurrences']} 处"] if h["occurrences"] else []))
        tags = []
        if h["generated"]:
            tags.append("生成物")
        refs = (f"被 {h['fan_in']} 个文件直接引用"
                + (f"，含 {h['fan_in_side']} 个脚本/测试" if h["fan_in_side"] else ""))
        if h["fan_in"] >= TRACE_HUB_FANIN:
            tags.append("枢纽：" + refs)
        elif h["fan_in"]:
            tags.append(refs)
        print(f'    - {h["file"]}  [{h["module"]}] {h["lines"]} 行  ← {why}'
              + (f"  （{'·'.join(tags)}）" if tags else ""))
    imp = tr["impact"]
    n_out = len(imp.get("outside") or [])
    print(f'  改了它们会碰到 {imp["count"]} 个文件'
          f'（反向闭包含传递依赖，范围 {deps_scope}'
          + (" + 包外依赖者" if n_out else "")
          + f'；按命中的全部 {tr["hits_matched"]} 个文件算）')
    for m in imp["by_module"]:
        names = ", ".join(Path(x).name for x in m["files"][:TRACE_SHOW_NAMES])
        names += " …" if len(m["files"]) > TRACE_SHOW_NAMES else ""
        print(f'    {m["module"]}: {len(m["files"])} 个  {names}')
    if n_out:
        names = ", ".join(imp["outside"][:3]) + (" …" if n_out > 3 else "")
        print(f'    其中 {n_out} 个是包外依赖者（{names}）：它们 import 了这条链，'
              f'但自己的死活不判（脚本常由命令行点名）')
    also = [f for f in imp["files"] if f in {h["file"] for h in tr["hits_all"]}]
    if also:
        print(f'    其中 {len(also)} 个本身也在命中列表里（提到这个词 ≠ 不依赖它，两个都算）')
    gen = [h for h in tr["hits_all"] if h["generated"]]
    if gen:
        names = ", ".join(Path(g["file"]).name for g in gen[:3]) + (" …" if len(gen) > 3 else "")
        print(f'    注：命中里有 {len(gen)} 个生成物（{names}）——它们是枢纽，会把上面的数字放大；'
              f'这里报的是"可能波及"，不是"一定坏"')
    if imp["tests"]:
        shown = imp["tests"][:TRACE_SHOW_TESTS]
        print(f'  会被波及的测试 {len(imp["tests"])} 个'
              + (f"（只列前 {TRACE_SHOW_TESTS}）" if len(imp["tests"]) > TRACE_SHOW_TESTS else ""))
        for t in shown:
            print(f'    - {t}')
    else:
        print("  会被波及的测试：0 个（只说明没有测试 import 这条链，不等于改它不会坏）")

# ---------- 死码候选的"名字还活在哪里"（删之前先看这份点名清单） ----------
# import 图说"没人引用它"，但一个文件的名字还可能活在别处：测试的字符串里、脚本按路径调它、
# 注释与文档里。这些都不算 import，删之前必须看得见——koi 的 agent 的原话：
# "我删一个文件前，想知道有没有测试在字符串里点它的名、哪个脚本按路径找它。"
# 范围与反向图一致：本包的 lib/ + tool/ + bin/ + test/ + integration_test/（别的包不扫，写进 scope）。

def dead_references(dead_paths, texts, resolved=None):
    """{死码候选: {count, items, names}}。items 最多 DEAD_REF_SHOW 条，count 是全部。
    kind：import（真 import 它却没进图，罕见）/ test（测试里点名，附最近那条 test 名）/ name（其余）。
    名字口径按语言取（Dart 的 class/enum/… 与 TS 的顶层声明），判定不变——这只是"叫什么"。

    resolved（2026-12-07 评测补的口径）：{文件: 它真的解析到的目标集合}。名字口径只认文件名，
    于是 sourbridge 的 affect/rules.ts 被 `src/index.ts` 里 16 条 `./rules.ts`（**另一个文件**）
    误配成"这么多人在用"。凡是一行 import 里出现的同名，必须解析结果里真有它，才算点名。"""
    out = {}
    resolved = resolved or {}
    for rel_path in dead_paths:
        text = texts.get(rel_path) or ""
        det = detector_for(rel_path)
        sym = det.symbol_re if det else SYMBOL_RE
        stem = rel_path.rsplit("/", 1)[-1].split(".")[0]
        # "名字" = 文件名 + 它定义的符号。文件名带扩展名，避免 "gone" 这种常见词误报。
        names = {rel_path.rsplit("/", 1)[-1]} | set(sym.findall(text))
        pats = [re.compile(r"(?<![A-Za-z0-9_])" + re.escape(n) + r"(?![A-Za-z0-9_])") for n in sorted(names)]
        hits = []
        for other, otext in texts.items():
            if other == rel_path:            # 自己提到自己不算引用（否则死码永远自证还活着）
                continue
            lines = otext.splitlines()
            other_det = detector_for(other)
            is_test = any(f"/{d}/" in other for d in (other_det.test_dirs if other_det else ())) \
                or other.endswith("_test.dart") or ".test." in other or ".spec." in other
            test_names = [(m.start(), m.group(1)) for m in TEST_NAME_RE.finditer(otext)] if is_test else []
            start = 0
            for no, line in enumerate(lines, 1):
                if any(p.search(line) for p in pats):
                    specs = list(other_det.imports(line)) if other_det else []
                    is_import = bool(specs)
                    if is_import:
                        # 同名不同目录：这条 import 瞄准的是另一个文件 → 不算点名
                        same_name = [sp for sp, _ln in specs
                                     if sp.rsplit("/", 1)[-1].split(".")[0] == stem]
                        if same_name and rel_path not in resolved.get(other, ()):
                            start += len(line) + 1
                            continue
                    kind = "import" if is_import else ("test" if is_test else "name")
                    tn = None
                    if is_test:
                        before = [n for (mpos, n) in test_names if mpos <= start + len(line)]
                        tn = before[-1] if before else None
                    hits.append({"file": other, "line": no, "kind": kind,
                                 "text": line.strip()[:120], "test_name": tn})
                start += len(line) + 1
        hits.sort(key=lambda h: (h["file"], h["line"]))
        out[rel_path] = {"count": len(hits), "items": hits[:DEAD_REF_SHOW], "names": sorted(names)}
    return out

# ---------- 克隆检测 ----------

PUNCT = re.compile(r"^[\s{}\[\]();,]+$")
LINE_COMMENT = re.compile(r"//.*$")
# token 级克隆的归一化（#2）：标识符/字符串/数字都抹成占位符，抓"改了名字的复制粘贴"。
# 不抹关键字——那会让所有 if/for 骨架互相相等，噪声会把真信号埋掉。
TOKEN_STR = re.compile(r"'([^'\\\n]|\\.)*'|\"([^\"\\\n]|\\.)*\"")
TOKEN_NUM = re.compile(r"\b\d+(?:\.\d+)?\b")
TOKEN_ID = re.compile(r"[A-Za-z_$][\w$]*")
TOKEN_KEEP = {"if", "for", "while", "return", "final", "var", "const", "void", "await", "async",
              "import", "from", "export", "class", "extends", "implements", "try", "catch",
              "else", "switch", "case", "break", "continue", "throw", "new", "this", "super",
              "print", "true", "false", "null", "function", "let", "def", "async"}

def norm_tokens(text):
    """[(原始行号, 归一化文本)]——同 norm_lines 的口径，但把标识符/字符串/数字抹掉。"""
    out = []
    for no, raw in enumerate(text.splitlines(), 1):
        line = LINE_COMMENT.sub("", raw).strip()
        if not line or PUNCT.match(line):
            continue
        line = TOKEN_STR.sub("$STR", line)
        line = TOKEN_NUM.sub("$NUM", line)
        line = TOKEN_ID.sub(lambda m: m.group(0) if m.group(0) in TOKEN_KEEP else "$ID", line)
        out.append((no, re.sub(r"\s+", " ", line)))
    return out


def load_token_ignores(path: Path, repo_name: str = None):
    """token 克隆的白名单：每条必须带 file/anchor/why/by/at（豁免也是一种判断，规则 53）。
    文件不存在 = 没有白名单（返回 []），不是错误。"""
    p = Path(path)
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ValueError(f"白名单不是合法 JSON：{p}（{e}）") from e
    if repo_name and data.get("repo") and data["repo"] != repo_name:
        raise ValueError(f"这份白名单属于 {data['repo']!r}，不是 {repo_name!r}：{p}")
    out = []
    for i, e in enumerate(data.get("entries") or []):
        missing = [k for k in ("file", "anchor", "why", "by", "at") if not e.get(k)]
        if missing:
            raise ValueError(f"白名单第 {i + 1} 条缺字段：{', '.join(missing)}——豁免要留理由与署名")
        out.append(e)
    return out


def norm_lines(text):
    """[(原始行号, 归一化文本)]——跳过空行/纯标点/注释，保留真实行号。"""
    out = []
    for no, raw in enumerate(text.splitlines(), 1):
        line = LINE_COMMENT.sub("", raw).strip()
        if not line or PUNCT.match(line):
            continue
        out.append((no, re.sub(r"\s+", " ", line)))
    return out

def find_clones(files, rel, norm=None, id_prefix="clone"):
    """逐字克隆：同一段归一化文本在窗口里出现两次以上。
    norm / id_prefix 是给 token 级克隆复用的（同一套窗口与归并逻辑，只换"怎么读一行"）。"""
    norm = norm or norm_lines
    table = defaultdict(list)   # hash -> [(file, norm_idx, first_orig, last_orig, window_texts)]
    raws = {}                   # 原文行缓存：anchor 要用原文（归一化过的文本不能给人 grep）
    texts = {}                  # 同一份原文给"生成物"判据用（别为了打标再读一遍）
    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        raws[f] = text.splitlines()
        texts[f] = text
        lines = norm(text)
        for i in range(0, max(0, len(lines) - WIN + 1)):
            window = lines[i:i+WIN]
            h = hashlib.md5("\n".join(t for _, t in window).encode()).hexdigest()[:12]
            table[h].append((f, i, window[0][0], window[-1][0], [t for _, t in window]))
    by_rel = {rel(f): f for f in files}      # 相对路径 → 绝对路径：判据要吃原文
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
        # 同一文件内的重叠条目 = 滑动窗口的平移（173-181 / 174-182 / 175-183 是同一段）。
        # 不归并的话，一处重复会报成三条，人核的时候要把同一段读三遍，数字也虚高。
        groups = []
        for e in sorted(c, key=lambda x: (x[0], x[1])):
            for g in groups:
                if g[0][0] == e[0] and e[1] <= max(x[2] for x in g):
                    g.append(e)
                    break
            else:
                groups.append([e])
        kept = [max(g, key=lambda e: e[2] - e[1]) for g in groups]   # 每组只留最长的那条
        L = min(e[2] - e[1] + 1 for e in kept)                        # 裁齐到公共长度：区间就是那段重复本身
        if len(kept) < 2:
            continue          # 同文件内互相重叠的窗口被归并成一条：那不是"两处重复"，是滑窗的残影
        members = []
        for f, a, b, w in kept:
            raw = raws.get(f) or []
            # anchor = 这段的第一行原文：给人/给 agent 一个能直接 grep 的锚点，
            # 否则只有区间号，得肉眼翻文件找（koi 的 agent 反馈过这一条）
            anchor = raw[a - 1].strip()[:72] if 0 < a <= len(raw) else ""
            members.append({"file": rel(f), "start": a, "end": a + L - 1, "lines": L,
                            "anchor": anchor, "sample": w[:3]})
        files_in = {m["file"] for m in members}
        # 稳定 id：按**重复的内容**取哈希，行号上下挪动 id 不变（提交信息里能写"消掉 clone-xxxx"）
        biggest = max(kept, key=lambda e: e[2] - e[1])
        cid = f"{id_prefix}-" + hashlib.md5("\n".join(biggest[3]).encode()).hexdigest()[:12]
        result.append({
            "id": cid,
            "span": L,
            "cross_file": len(files_in) > 1,
            "all_generated": all(is_generated(f, texts[by_rel[f]]) for f in files_in),
            "members": members,
        })
    result.sort(key=lambda c: -c["span"])
    return result

# ---------- 独立眼线（analyzer）：图算"谁引用谁"，算不出"类型/死函数对不对" ----------
# 两种"跑不了"必须分开：**没装**（这门语言没有可用的工具）与**跑失败**（超时、退出码异常）。
# 它们都不是"没问题"——所以每只眼都报 status，报告按三类说：ok / failed / missing。

TS_ANALYZE_TIMEOUT = 120   # 秒：tsc 全量类型检查慢，但必须有个上限（超时要如实说"超时"）
TS_DIAG_RE = re.compile(r"^(.*?)\((\d+),(\d+)\): (error|warning) (TS\d+): (.*)$")

# ---------- 能力清单：成熟工具不进包，做成"你装了我才用" ----------
# 2026-12-07 用户拍板：第三方检查器（semgrep / gitleaks / eslint / npm audit…）**不随包分发**，
# 用户自己装。本工具只做三件事：探测有没有（不联网、不 npx）、有就跑、**没有就报缺哪一块**。
# status 三种：ran（这一轮跑过）/ installed（装了但没接入执行）/ missing（没装，带装法）。
EYE_CATALOG = (
    {"key": "logic.types", "label": "类型 / 语法错误", "langs": ("dart", "ts", "py"),
     "tool": "dart analyze / tsc --noEmit / python -m compileall", "probe": ("dart", "tsc", "python"),
     "hint": "Dart 装 dart SDK；TS 在仓里 npm i -D typescript；Python 用内置 compileall（只管语法）"},
    {"key": "logic.smells", "label": "逻辑味道（吞异常 / 空 catch / 相等比较）", "langs": ("dart", "ts", "py"),
     "tool": "semgrep", "probe": ("semgrep",),
     "hint": "pip install semgrep（规则包另装；本工具只负责调用，不联网拉规则）"},
    {"key": "security.secrets", "label": "硬编码密钥 / 凭据", "langs": ("dart", "ts", "py"),
     "tool": "gitleaks", "probe": ("gitleaks",),
     "hint": "装 gitleaks（官方 release 单文件；只读扫描）"},
    {"key": "security.sast", "label": "危险 API / 注入类问题", "langs": ("dart", "ts", "py"),
     "tool": "semgrep", "probe": ("semgrep",),
     "hint": "pip install semgrep"},
    {"key": "deps.vuln", "label": "依赖漏洞", "langs": ("ts",),
     "tool": "npm audit", "probe": ("npm",),
     "hint": "npm 自带；本工具只读 package-lock.json 跑 audit --json"},
)


def capability_report(repo: Path, pkg_defs, langs, analyzer_ran: bool, found_count: int, eyes=None):
    """能力清单：哪些检查现在能上岗、哪些装了没接、哪些根本没装（带装法）。
    它不产生新判定，只回答"这份报告盖住了哪几块"——缺哪块必须写在脸上（规则 20）。

    eyes（v0.6.5 起）：这一轮真跑过的第三方眼线，{key: (items, status, detail)}——
    status 只有 ok / failed / no-config / needs-net / missing。跑过 = ran（带条数）；
    跑了没跑成 = installed + 原因（绝不冒充 0 条）；没给配置 / 要联网 = installed + 缺什么。"""
    langs = set(langs)
    eyes = eyes or {}
    has = {
        "dart": shutil.which("dart") is not None,
        "tsc": any(c.is_file() for c in
                   [p / "node_modules" / "typescript" / "bin" / "tsc"
                    for p, _, d in pkg_defs if d.lang == "ts"]
                   + [repo / "node_modules" / "typescript" / "bin" / "tsc"]),
        "semgrep": shutil.which("semgrep") is not None,
        "gitleaks": shutil.which("gitleaks") is not None,
        "npm": shutil.which("npm") is not None,
        "python": True,        # 我们自己就跑在 Python 上（compileall 一定可用）
    }
    out = []
    for spec in EYE_CATALOG:
        if not (langs & set(spec["langs"])):
            continue
        probe_ok = any(has.get(p) for p in spec["probe"])
        if spec["key"] == "deps.vuln":       # 还要有依赖清单才跑得动
            probe_ok = probe_ok and ((repo / "package-lock.json").is_file()
                                     or (repo / "package.json").is_file())
        if spec["key"] == "logic.types":
            status = "ran" if analyzer_ran else ("installed" if probe_ok else "missing")
            detail = (f"这一轮跑了，{found_count} 条（明细见独立眼线）" if analyzer_ran
                      else "装了工具但这一轮没跑（--no-analyze 或没有可分析的项目文件）"
                      if probe_ok else spec["hint"])
        elif spec["key"] in eyes:
            items, st, why = eyes[spec["key"]]
            if st == "ok":
                status, detail = "ran", f"这一轮跑了，{len(items or [])} 条" + (f"（{why}）" if why else "")
            elif st == "failed":
                status, detail = "installed", f"跑了但没跑成：{why or '原因不明'}"
            else:                       # no-config / needs-net / missing
                status = "missing" if st == "missing" else "installed"
                detail = why or spec["hint"]
        else:
            status = "installed" if probe_ok else "missing"
            detail = ("装了，但这一轮没跑到它（--no-analyze 或工具没被调度）" if probe_ok else spec["hint"])
        out.append({"key": spec["key"], "label": spec["label"], "tool": spec["tool"],
                    "status": status, "detail": detail, "hint": spec["hint"]})
    return out

def eye_result(tool, got):
    """把一只眼的返回收成统一形状（三种状态 + 明细 + 为什么）。"""
    findings, status, detail = got
    return {"tool": tool, "status": status, "findings": findings or [],
            "total": len(findings or []), "detail": detail}

def dart_analyze(pkg: Path):
    try:
        r = subprocess.run(["dart", "analyze", "--format", "machine", "."],
                           cwd=pkg, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=300)
    except subprocess.TimeoutExpired:
        return None, "failed", "dart analyze 超时（>300 秒）——没跑完，不代表没有警告"
    except FileNotFoundError:
        return None, "missing", "没装 dart（PATH 里找不到）"
    items = []
    for line in (r.stdout or "").splitlines():
        parts = line.split("•")
        if len(parts) >= 7 and parts[0] in ("WARNING", "INFO"):
            code, file, ln, msg = parts[2], parts[3], parts[4], parts[6]
            if code.startswith(("unused_", "dead_code")):
                items.append({"file": file, "line": int(ln) if ln.isdigit() else 0,
                              "code": code, "message": msg})
    # dart analyze 的退出码：0 = 没问题，1 = 有问题（那是检查的结论，不是检查失败）
    if r.returncode not in (0, 1) and not items:
        first = ((r.stdout or r.stderr or "").strip().splitlines() or ["没输出"])[0]
        return None, "failed", f"dart analyze 退出码 {r.returncode}：{first}"
    return items, "ok", None

PY_COMPILE_RE = re.compile(r'File "(.+?)", line (\d+)')


def py_compile_check(repo: Path, root: Path):
    """Python 的独立眼线：`python -m compileall` 抓语法错（离线、内置，不装东西）。
    **它只声称"语法"**：Python 没有自带类型检查器，mypy/pyright 要么装要么联网——
    所以这里不冒充"类型没问题"（与 dart analyze / tsc 的差别写在 detail 里）。"""
    if not root.is_dir():
        return None, "missing", "没有源码根（src/ 不存在）"
    try:
        r = subprocess.run([sys.executable, "-m", "compileall", "-q", str(root)],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
    except subprocess.TimeoutExpired:
        return None, "failed", "python -m compileall 超时（>120 秒）——没跑完，不代表没语法错"
    items, seen = [], set()
    for m in PY_COMPILE_RE.finditer((r.stderr or "") + "\n" + (r.stdout or "")):
        rel = rel_repo(Path(m.group(1)), repo)
        if rel in seen:
            continue
        seen.add(rel)
        items.append({"file": rel, "line": int(m.group(2)), "severity": "error",
                      "code": "syntax-error", "message": "语法错误：这个文件根本编译不过"})
    if r.returncode != 0 and not items:
        first = ((r.stderr or r.stdout or "").strip().splitlines() or ["没输出"])[0]
        return None, "failed", f"python -m compileall 退出码 {r.returncode}：{first}"
    return items, "ok", None


def ts_analyze_repo(repo: Path, pkg_defs):
    """tsc --noEmit：TS 的独立眼线，**仓级跑一次**。

    为什么不像 Dart 那样每包跑：tsc 的检查单位是 tsconfig 项目（monorepo 的 tsconfig 常在仓根，
    soulbridge 就是），每包各跑一遍会把整仓类型检查跑成 N 遍，同一个诊断也会被算 N 次。
    找 tsc 只看 node_modules（不 npx、不联网——否则"没装"会被网络错误冒充）。"""
    cfg = repo / "tsconfig.json"
    if not cfg.is_file():
        cfg = next((p / "tsconfig.json" for p, _, d in pkg_defs
                    if d.lang == "ts" and (p / "tsconfig.json").is_file()), None)
    if cfg is None:
        return None, "missing", "找不到 tsconfig.json（仓根和包里都没有；tsc 不知道该检查哪些文件）"
    tsc = next((c for c in (cfg.parent / "node_modules" / "typescript" / "bin" / "tsc",
                            repo / "node_modules" / "typescript" / "bin" / "tsc") if c.is_file()), None)
    if tsc is None:
        return None, "missing", ("没装 typescript（找过仓根与 tsconfig 所在目录的 node_modules；"
                                 "装法：npm i -D typescript）")
    try:
        r = subprocess.run(["node", str(tsc), "--noEmit", "--pretty", "false", "-p", str(cfg)],
                           cwd=cfg.parent, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=TS_ANALYZE_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, "failed", (f"tsc 超时（>{TS_ANALYZE_TIMEOUT} 秒）——类型检查没跑完，"
                                f"不代表没有类型错误")
    except FileNotFoundError:
        return None, "failed", "node 不可用（找不到 node 可执行文件）"
    findings = []
    for line in (r.stdout or "").splitlines():
        m = TS_DIAG_RE.match(line.strip())
        if not m:
            continue
        try:
            rel = (cfg.parent / m.group(1)).resolve().relative_to(repo).as_posix()
        except ValueError:
            rel = m.group(1)      # 仓外的（依赖库里的类型）如实按 tsc 的写法留着
        findings.append({"file": rel, "line": int(m.group(2)), "col": int(m.group(3)),
                         "severity": m.group(4), "code": m.group(5),
                         "message": m.group(6).strip()})
    # tsc 用退出码 2 表示"有类型错误"——那是检查的结论，不是检查失败（与 dart 同一个口径）
    if r.returncode in (0, 2) or findings:
        return findings, "ok", None
    first = ((r.stderr or r.stdout or "").strip().splitlines() or ["没输出"])[0]
    return None, "failed", f"tsc 退出码 {r.returncode}：{first}"

# ---------- 第三方眼线的执行（"装了就跑"）----------
# 三条硬规矩（都是被杀过的教训）：
#   ① 工具不进包：只探测 PATH，不 npx、不自动装；没装就报 missing。
#   ② 跑不成要能区分"没跑成"和"0 条结论"：退出码异常 / 没产出报告 / JSON 坏了 → failed，
#      绝不冒充 ok 0 条（与 fake tsc 同一个口径）。
#   ③ 不把秘密抄进报告：gitleaks 一律 --redact，findings 只留规则 id 与位置，不写 match/secret。
EYE_TIMEOUT = 300
SG_RULE_CONFIG_NAMES = (".semgrep.yml", "semgrep.yml", ".semgrep.yaml", "semgrep.yaml")


def _tool_argv(path, *args):
    """拼 argv。Windows 上有的工具是 .cmd/.bat 包装（npm 就是 npm.cmd），
    CreateProcess 只认 .exe，必须经 cmd /c——否则"装了却说找不到"（真实踩过）。"""
    if path.lower().endswith((".cmd", ".bat")):
        return ["cmd", "/c", path, *args]
    return [path, *args]


def _run_eye(cmd, cwd, timeout=EYE_TIMEOUT):
    """跑一只眼。返回 (CompletedProcess | None, 错误说明 | None)。
    PYTHONUTF8=1：semgrep 在 Windows 上按 cp936 读规则文件，中文 message 会当场崩（实测 1.188）。"""
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    try:
        r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return None, f"超时（>{timeout} 秒），没跑完"
    except FileNotFoundError:
        return None, "工具不可用（PATH 里找不到）"
    return r, None


def _repo_rel(repo: Path, p: str) -> str:
    try:
        return Path(p).resolve().relative_to(repo.resolve()).as_posix()
    except (ValueError, OSError):
        return str(p).replace("\\", "/")


def gitleaks_analyze(repo: Path, roots=None):
    """硬编码密钥 / 凭据。gitleaks 自带规则，离线可跑；--redact 保证密钥不进报告。

    **按源码根扫**，不扫全盘：全盘会把 .git 的对象文件也走一遍（koi 实测 3.7 万文件、>2 分钟），
    而密钥的覆盖面本来就该是"本工具真读的那些产品代码"。扫了哪些根写在 detail 里——
    没扫的地方（.git / build / 第三方）不假装扫过（规则 18/20）。"""
    gl = shutil.which("gitleaks")
    if gl is None:
        return None, "missing", "没装 gitleaks（PATH 里找不到；官方 release 单文件）"
    roots = [Path(r) for r in (roots or [repo]) if Path(r).is_dir()]
    if not roots:
        return None, "missing", "没有可扫的源码根（没有分析到任何包）"
    items, scanned, failed = [], 0, []
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            scanned += len(filenames)
        report = Path(tempfile.mkdtemp(prefix="vibe_gl_")) / "gitleaks.json"
        r, err = _run_eye(_tool_argv(gl, "detect", "--no-git", "--redact", "--no-banner",
                                     "--source", str(root), "--report-format", "json",
                                     "--report-path", str(report), "--exit-code", "0"), repo)
        if err:
            failed.append(f"{_repo_rel(repo, str(root))}：{err}")
            continue
        if not report.is_file():
            first = ((r.stderr or r.stdout or "").strip().splitlines() or ["没输出"])[0]
            failed.append(f"{_repo_rel(repo, str(root))}：退出码 {r.returncode} 且没有报告（{first}）")
            continue
        try:
            data = json.loads(report.read_text(encoding="utf-8") or "[]")
        except json.JSONDecodeError as e:
            failed.append(f"{_repo_rel(repo, str(root))}：报告不是合法 JSON（{e}）")
            continue
        for x in data:
            if not isinstance(x, dict):
                continue
            items.append({"file": _repo_rel(repo, x.get("File") or ""),
                          "line": int(x.get("StartLine") or 0),
                          "severity": "error", "code": x.get("RuleID") or "gitleaks",
                          "message": (x.get("Description") or "疑似硬编码凭据") + "（值已抹掉）"})
    if failed and not items:
        return None, "failed", "；".join(failed[:2])
    detail = f"扫了 {len(roots)} 个源码根（约 {scanned} 个文件）"
    if failed:
        detail += f"；{len(failed)} 个根没扫成：{'；'.join(failed[:2])}"
    return items, "ok", detail


def semgrep_analyze(repo: Path, config: Path = None, roots=None):
    """逻辑味道 / 危险 API。**本工具不联网拉规则**：config 必须由调用方给（--semgrep-config）。
    没给 = installed（说清缺什么），不是 missing，也不是 ran。
    roots = 扫哪些目录（与 gitleaks 同一份覆盖口径：产品代码的源码根，不扫 .git/build）。"""
    sg = shutil.which("semgrep")
    if sg is None:
        return None, "missing", "没装 semgrep（PATH 里找不到；pip install semgrep）"
    if config is None:
        return None, "no-config", ("装了 semgrep，但没给规则配置——它不带规则（本工具也不联网拉规则）："
                                   "用 --semgrep-config <规则.yml 或目录> 指一份")
    cfg = Path(config)
    if not cfg.exists():
        return None, "failed", f"规则配置不存在：{cfg}"
    targets = [str(r) for r in (roots or [repo]) if Path(r).is_dir()] or [str(repo)]
    r, err = _run_eye(_tool_argv(sg, "--json", "--quiet", "--no-rewrite-rule-ids",
                                 "--config", str(cfg), *targets), repo)
    if err:
        return None, "failed", f"semgrep {err}"
    try:
        data = json.loads(r.stdout or "")
    except json.JSONDecodeError:
        first = ((r.stderr or r.stdout or "").strip().splitlines() or ["没输出"])[0]
        return None, "failed", f"semgrep 退出码 {r.returncode} 且输出不是合法 JSON：{first}"
    errors = data.get("errors") or []
    items = []
    for x in data.get("results") or []:
        extra = x.get("extra") or {}
        start = x.get("start") or {}
        items.append({"file": _repo_rel(repo, x.get("path") or ""),
                      "line": int(start.get("line") or 0),
                      "col": int(start.get("col") or 0),
                      "severity": (extra.get("severity") or "WARNING").lower(),
                      "code": x.get("check_id") or "semgrep",
                      "message": extra.get("message") or ""})
    if r.returncode not in (0, 1) and not items:
        return None, "failed", f"semgrep 退出码 {r.returncode}：{errors[:1] or '没输出'}"
    detail = f"扫了 {len(targets)} 个源码根"
    if errors:
        detail += f"；{len(errors)} 个文件没法解析（结论只覆盖能解析的）"
    return items, "ok", detail


def npm_audit_analyze(repo: Path, allow_network: bool):
    """依赖漏洞。npm audit 要联网（registry），所以默认**不跑**：--eyes-net 才跑。"""
    np = shutil.which("npm")
    if np is None:
        return None, "missing", "没装 npm（PATH 里找不到）"
    if not (repo / "package-lock.json").is_file():
        return None, "missing", "没有 package-lock.json，npm audit 跑不了（没有锁定版本可查）"
    if not allow_network:
        return None, "needs-net", "要联网查 registry（加 --eyes-net 才跑；默认不替你联网）"
    r, err = _run_eye(_tool_argv(np, "audit", "--json", "--audit-level=none"), repo, timeout=120)
    if err:
        return None, "failed", f"npm audit {err}"
    try:
        data = json.loads(r.stdout or "")
    except json.JSONDecodeError:
        first = ((r.stderr or r.stdout or "").strip().splitlines() or ["没输出"])[0]
        return None, "failed", f"npm audit 输出不是合法 JSON：{first}"
    vulns = data.get("vulnerabilities") or {}
    if not isinstance(vulns, dict):
        return None, "failed", "npm audit 的报告形状不认识（vulns 不是对象）"
    items = []
    for name, v in sorted(vulns.items()):
        if not isinstance(v, dict):
            continue
        sev = (v.get("severity") or "unknown").lower()
        titles = [x.get("title") for x in (v.get("via") or []) if isinstance(x, dict) and x.get("title")]
        items.append({"file": "package.json", "line": 0, "severity": sev,
                      "code": f"npm-audit/{sev}/{name}",
                      "message": titles[0] if titles else f"{name} 有已知漏洞"})
    return items, "ok", None



def js_gate(html_path):
    """HTML 内联脚本必须通过 node --check 才算出厂。
    （2026-11-28 事故：未加引号的 z-index 键让整页脚本静默炸掉——防它再犯。）

    返回 {"status": "ran"|"missing"|"failed", "fails": [...], "reason": str|None}：
    没装 node 是「没跑成」，不是「没有语法错误」，也不是崩溃（原则 11）。
    """
    import re as _re, subprocess as _sp, tempfile as _tmp
    html = Path(html_path).read_text(encoding="utf-8")
    fails = []
    for i, block in enumerate(_re.findall(r"(?s)<script>(.*?)</script>", html)):
        with _tmp.TemporaryDirectory() as td:
            p = Path(td) / f"blk{i}.js"
            p.write_text(block, encoding="utf-8")
            try:
                r = _sp.run(["node", "--check", str(p)], capture_output=True, text=True, timeout=60)
            except FileNotFoundError:
                return {"status": "missing", "fails": fails,
                        "reason": "没装 node（找不到 node 可执行文件）：出厂语法门没跑，不算通过"}
            except _sp.TimeoutExpired:
                return {"status": "failed", "fails": fails,
                        "reason": "node --check 超过 60 秒：没跑成，不算通过"}
            if r.returncode != 0:
                lines = (r.stderr or "").strip().splitlines()
                fails.append(f"块{i}: {lines[-1] if lines else '未知错误'}")
    return {"status": "ran", "fails": fails, "reason": None}

# ---------- 单包扫描 ----------

def scan_package(repo, pkg, pkg_name, det, analyze, fileset, owner, registry, hints=()):
    """扫一个包。fileset / owner / registry 是**全仓视角**：
    跨包 import 也必须成边，否则"包 A 的 pages 不许 import 包 B 的 ui"这类红线永远找不到违规、
    直接判 pass（评审判定：假的通过）。读法归探测器（det），判据不认识语言。"""
    src_root = pkg / det.source_dir
    if not src_root.is_dir():
        return None
    src_files = det.files(src_root)
    if not src_files:
        return None
    edges, imported_by = analyze_imports(repo, pkg, det, pkg_name, fileset, registry,
                                         sources=src_files)
    entries = [e for e in det.entries(pkg, src_root, hints) if e in fileset]
    entry_set = set(entries)

    test_roots = [f for d in det.test_dirs for f in det.files(pkg / d)]
    standalone = [f for d in det.side_dirs for f in det.files(pkg / d)]

    # 测试的 import 也要进图：只被测试引用的文件是"黄色候选"，不是零引用孤儿。
    # （2026-12-03 koi 上抓到的真事故：category_browse_page.dart 只被两个检查脚本 import，
    #   却被报成"零引用孤儿"——根因是测试的 import 从来没有进过图，test_only 永远是 0。）
    # 脚本（tool/ · bin/ · scripts/）的 import 同样要算**引用者**，但它和测试不是一回事：
    #   · 2026-12-07 评测标出的缺口：koi 的 engine_command.dart 被 ui/tool/supervisor_smoke.dart
    #     （S3 自动拉起烟测的驱动）真在用，却只报"仅测试引用"——删了烟测编不过。
    #   · 脚本是"活代码的弱证据"（它由人/命令行点名运行），所以单列 script_only，不混进 test_only。
    side_texts = {rel_repo(f, repo): f.read_text(encoding="utf-8", errors="replace")
                  for f in standalone + test_roots}

    def _seeds(roots):
        out = set()
        for tf in roots:
            for spec, _line in det.imports(side_texts[rel_repo(tf, repo)]):
                t = det.resolve(tf, spec, pkg, pkg_name, registry)
                if t in fileset:
                    out.add(t)
        return out

    prod = bfs(entries, edges) if entries else set()
    test_reach = bfs(_seeds(test_roots), edges) if test_roots else set()
    side_reach = bfs(_seeds(standalone), edges) if standalone else set()

    rel = lambda p: rel_repo(p, repo)
    orphans, transitive_dead, test_only, script_only = [], [], [], []
    for f in src_files:
        if f in entry_set or f in prod:
            continue
        if f in side_reach:
            script_only.append(f)    # 脚本到得了：活着，但活在一根命令行里
        elif f in test_reach:
            test_only.append(f)      # 测试到得了：黄色候选，不是孤儿
        elif not imported_by.get(f):
            orphans.append(f)
        else:
            transitive_dead.append(f)

    clones = find_clones(src_files, rel)
    human = [c for c in clones if not c["all_generated"]]
    generated = [c for c in clones if c["all_generated"]]
    # token 级克隆（#2）：同一套窗口/归并，只把"怎么读一行"换成抹掉标识符与字面量。
    # 独立 kind：不混进 clones_human、不进共变率、不进健康摘要（默认只报数不劝修）。
    clones_token = find_clones(src_files, rel, norm=norm_tokens, id_prefix="tok")
    human_spans = {frozenset((m["file"], m["start"], m["end"]) for m in c["members"]) for c in human}
    clones_token = [c for c in clones_token
                    if frozenset((m["file"], m["start"], m["end"]) for m in c["members"]) not in human_spans]

    analyzer = det.analyze(repo, pkg) if analyze else None

    # 源码只读一次：行数、沙盘内嵌搜索都用它（别为了两个用途读两遍）
    src_texts = {rel(f): f.read_text(encoding="utf-8", errors="replace") for f in src_files}
    # 搜索用边 = 与命令行反查同一份：lib/src 的边已在 edges 里；脚本与测试的边在这里补上
    # （脚本/测试不在图上，但它们是依赖者——口径不一致就会给出两个不同的波及面）
    ext = set(src_files) | set(standalone) | set(test_roots)
    search_edges = sorted({(rel(a), rel(b)) for a, ts in edges.items() for b in ts})
    for ef in standalone + test_roots:
        text = side_texts[rel(ef)]
        for spec, _line in det.imports(text):
            t = det.resolve(ef, spec, pkg, pkg_name, registry)
            if t in ext and t != ef:
                search_edges.append((rel(ef), rel(t)))
    # 已解析的 import 目标（rel → 被导入的 rel 集合）：点名清单用它区分
    # 「真的 import 了它」和「只是同名」（soulbridge 的 affect/rules.ts 被 src/rules.ts 的 16 条误配过）
    resolved = {}
    for _a, _b in search_edges:
        resolved.setdefault(_a, set()).add(_b)
    test_files = [rel(f) for f in test_roots]
    side_files = [rel(f) for f in standalone]

    nodes = []
    for f in src_files:
        r = rel(f)
        nodes.append({"id": r, "lines": len(src_texts[r].splitlines()), "module": owner[r],
                      "status": ("entry" if f in entry_set else "orphan" if f in orphans
                                 else "dead" if f in transitive_dead
                                 else "scriptonly" if f in script_only
                                 else "testonly" if f in test_only else "ok")})
    edges_out = [{"source": rel(a), "target": rel(b)} for a, ts in edges.items() for b in ts]

    return {
        "name": pkg_name, "root": rel(pkg), "lang": det.lang,
        "totals": {"source_files": len(src_files),
                   # 只数本包的文件：prod 会沿跨包边走，用全仓 fileset 求交会把别的包重复计进本包
                   "reachable_from_main": len(prod & set(src_files)),
                   "orphans": len(orphans), "transitive_dead": len(transitive_dead),
                   "test_only": len(test_only), "script_only": len(script_only),
                   "standalone_scripts": len(standalone)},
        "orphans": [rel(f) for f in orphans],
        "transitive_dead": [{"file": rel(f), "referenced_by": [rel(x) for x in imported_by[f]]}
                            for f in transitive_dead],
        "test_only": [rel(f) for f in test_only],
        "script_only": [rel(f) for f in script_only],
        # 死码候选的点名清单：删之前先看"名字还活在哪儿"（import 图答不了这个）
        # 四档都要：零引用孤儿 / 传递死码 / 仅脚本引用 / 仅测试引用（后两者的点名就是"谁 import 了它"）
        "dead_references": dead_references([rel(f) for f in orphans + transitive_dead + script_only + test_only],
                                           dict(src_texts, **side_texts), resolved),
        "standalone_scripts": [rel(f) for f in standalone],
        "clones_human": human, "clones_generated_count": len(generated),
        "clones_token": clones_token,
        "analyzer": analyzer,
        "graph": {"nodes": nodes, "edges": edges_out},
        "lib_texts": src_texts, "search_edges": search_edges,
        "test_files": test_files, "side_files": side_files,
    }

# ---------- 前后对比（--diff）：按 id 给「已解决 / 新增 / 恶化」 ----------
# koi 的问题："克隆零增长能不能当指标？"——只比总数看不出"消掉一个又长出一个"。
# 所以按**身份**比：克隆用内容 id（行号挪动不变）、死码与枢纽用仓内路径、
# 环用 (kind, 成员集合)、红线用 (规则, 边)。身份会变的那部分写在 note 里，不假装没有。

# 死码严重程度：数值越大越坏。对比要看"状态变化"，不是"在不在名单里"——
# 孤儿被接线救活是**改善**，被删掉是**已解决**，两件事不该挤进同一个篮子。
# 「仅脚本引用」比「仅测试引用」轻一档：脚本是活入口（人/命令行会跑它），测试是候选。
DEAD_RANK = {"ok": 0, "scriptonly": 1, "testonly": 2, "dead": 3, "orphan": 4}

def _dead_states(f):
    st = {p: "orphan" for p in f.get("orphans") or []}
    for d in f.get("transitive_dead") or []:
        st[d["file"]] = "dead"
    for p in f.get("test_only") or []:
        st[p] = "testonly"
    for p in f.get("script_only") or []:
        st[p] = "scriptonly"
    return st

def _cycle_keys(f):
    st = f.get("structure") or {}
    out = set()
    for kind, groups in (("cycle-module", st.get("cycles_module")),
                         ("cycle-file", st.get("cycles_file"))):
        for g in groups or []:
            out.add(f"{kind}|{' ↔ '.join(sorted(g))}")
    return out

def _hubs(f):
    """枢纽扇入表。生成物枢纽也算在内：它扇入变大同样是设计变了，只是不进"待处理"。"""
    return {s["file"]: s["fan_in"] for s in f.get("signals") or [] if s.get("kind") == "hub"} | \
           {h["file"]: h["fan_in"] for h in (f.get("rules") or {}).get("hubs_generated") or []}

def _violations(f):
    return {f"{v.get('rule')}|{v['from_file']} → {v['to_file']}"
            for v in (f.get("rules") or {}).get("violations") or []}

def _clone_sites(c):
    return [f"{m['file']}:{m['start']}-{m['end']}" for m in c.get("members") or []]

def load_previous_findings(path):
    """旧产物。文件不存在 = 指错路了（不能静默当成"没变化"）；读坏 = 抛。两件事分开（规则 11）。"""
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"--diff 指的文件不存在：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"--diff 的旧产物不是合法 JSON：{path} -> {e}")
    if not isinstance(data, dict):
        raise ValueError(f"--diff 的旧产物不是 findings 对象：{path}")
    return data

def diff_findings(prev, cur, prev_path=None):
    """两次扫描的差 → findings['diff']。口径不符就抛，不许拿两个不同形状的东西硬比。"""
    if "schema_version" not in prev:
        raise ValueError(f"旧的扫描产物里没有 schema_version：{prev_path}——不知道它是什么形状，不能比")
    if prev["schema_version"] != cur.get("schema_version"):
        raise ValueError(f"产物形状版本不同（上次 {prev['schema_version']}，本次 {cur.get('schema_version')}）"
                         f"——字段含义可能已经变了，不能硬比")
    prev_repo = str(prev.get("repo") or "")
    if prev_repo and Path(prev_repo).name != Path(cur["repo"]).name:
        raise ValueError(f"上次扫的是 {prev_repo}，这次是 {cur['repo']}——不同仓的数字没有共同口径")

    pc = {c["id"]: c for c in prev.get("clones_human") or []}
    cc = {c["id"]: c for c in cur.get("clones_human") or []}
    clones = {
        "resolved": [{"id": i, "span": pc[i].get("span"), "members": _clone_sites(pc[i])}
                     for i in sorted(set(pc) - set(cc))],
        "new": [{"id": i, "span": cc[i].get("span"), "members": _clone_sites(cc[i])}
                for i in sorted(set(cc) - set(pc))],
        "kept": len(set(pc) & set(cc)),
        # "克隆零增长"能不能当指标，就看这一格：新簇为 0 才叫零增长（消掉的另算）
        "grew": bool(set(cc) - set(pc)),
    }

    pdead, cdead = _dead_states(prev), _dead_states(cur)
    # 文件清单：没有它只能看到"不在死码名单里"，分不出「被删掉」和「被救活」——那是相反的两件事。
    pset = set(prev["files"]) if prev.get("files") is not None else None
    cset = set(cur["files"]) if cur.get("files") is not None else None
    dead = {"removed": [], "fixed": [], "improved": [], "worsened": [], "new": []}
    for f in sorted(set(pdead) | set(cdead)):
        a = DEAD_RANK.get(pdead.get(f, "ok"), 0)
        b = DEAD_RANK.get(cdead.get(f, "ok"), 0)
        if a == b:
            continue
        item = {"file": f, "before": pdead.get(f, "ok"), "after": cdead.get(f, "ok")}
        if b == 0:
            # 从死变活有两种：被接线救活（文件还在）/ 被删或搬走（文件没了）
            dead["fixed" if (cset is None or f in cset) else "removed"].append(item)
        elif b < a:
            dead["improved"].append(item)
        elif a == 0:
            # 变成死码也有两种：新文件本来就是死的（还没接线）/ 老文件刚断线（真退化）
            dead["new" if (pset is None or f not in pset) else "worsened"].append(item)
        else:
            dead["worsened"].append(item)

    pcy, ccy = _cycle_keys(prev), _cycle_keys(cur)
    cycles = {"resolved": sorted(pcy - ccy), "new": sorted(ccy - pcy), "kept": len(pcy & ccy)}

    ph, ch = _hubs(prev), _hubs(cur)
    hubs = {
        "worsened": [{"file": f, "fan_in_before": ph[f], "fan_in_after": ch[f]}
                     for f in sorted(ch) if f in ph and ch[f] > ph[f]],
        "improved": [{"file": f, "fan_in_before": ph[f], "fan_in_after": ch[f]}
                     for f in sorted(ch) if f in ph and ch[f] < ph[f]],
        "resolved": [{"file": f, "fan_in_before": ph[f]} for f in sorted(set(ph) - set(ch))],
        "new": [{"file": f, "fan_in": ch[f]} for f in sorted(set(ch) - set(ph))],
    }

    pv, cv = _violations(prev), _violations(cur)
    violations = {"resolved": sorted(pv - cv), "new": sorted(cv - pv), "kept": len(pv & cv)}

    improved = (len(clones["resolved"]) + len(dead["removed"]) + len(dead["fixed"])
                + len(dead["improved"]) + len(cycles["resolved"]) + len(hubs["resolved"])
                + len(hubs["improved"]) + len(violations["resolved"]))
    worsened = (len(clones["new"]) + len(dead["new"]) + len(dead["worsened"])
                + len(cycles["new"]) + len(hubs["new"]) + len(hubs["worsened"])
                + len(violations["new"]))
    verdict = ("无变化" if not improved and not worsened else
               "净改善" if improved > worsened else
               "净恶化" if worsened > improved else "有增有减")
    phead = (prev.get("snapshot") or {}).get("repo_head")
    chead = (cur.get("snapshot") or {}).get("repo_head")
    out = {
        "previous": {"path": str(prev_path) if prev_path else None,
                     "scanned_at": (prev.get("snapshot") or {}).get("scanned_at"),
                     "repo_head": phead},
        "current": {"scanned_at": (cur.get("snapshot") or {}).get("scanned_at"), "repo_head": chead},
        "same_tree": bool(phead) and phead == chead,
        "clones": clones, "dead": dead, "cycles": cycles, "hubs": hubs, "violations": violations,
        "totals": {"improved": improved, "worsened": worsened},
        "verdict": verdict,
        "note": "身份是内容哈希：克隆的内容改过就换 id，会同时出现在「已解决」和「新增」里——"
                "这是内容寻址的代价，不是口径错",
    }
    out["story"] = diff_story(out)
    return out

# 趋势人话（候选池 6）：数字早就有，缺的是"这一轮到底发生了什么"。
# 它不新增事实：每行都能在 diff 的分组里逐条核对；标题里的数与 totals 对账（规则 51）。
DIFF_STORY_ORDER = ("redline", "dead", "cycle", "hub", "clone")

# 改动体检（P3）：两次快照之间**动了什么**——不读 diff 内容，只算宏观形状。
# 问题来自"贴近 code review 的那一半"：分组数字说不出"这次碰了枢纽 / 新长死码 / 越没越红线"。
AUDIT_SHOW = 3          # 每类最多点名几个（取舍可见：多了就报数）


def git_changed_files(repo, from_head, to_head):
    """两个快照之间改了哪些文件（只读 git diff --name-only）。失败要说清为什么。"""
    try:
        r = subprocess.run(["git", "-C", str(repo), "diff", "--name-only", f"{from_head}..{to_head}"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as e:
        return None, f"git diff 跑不了（{type(e).__name__}）——改动体检算不了"
    if r.returncode != 0:
        first = ((r.stderr or "").strip().splitlines() or ["没输出"])[0]
        return None, f"git diff 退出码 {r.returncode}：{first}"
    return [ln.strip().replace("\\", "/") for ln in (r.stdout or "").splitlines() if ln.strip()], None


def _rel_if_inside(p: Path, repo: Path):
    try:
        r = p.resolve().relative_to(repo.resolve())
    except (ValueError, OSError):
        return None
    return str(r).replace("\\", "/")


def load_coverage(path: Path, repo: Path):
    """解析**用户给**的 coverage（本工具永不执行目标仓代码，所以不跑测试）。
    只认两种：lcov（`SF:` / `DA:`）与 coverage.py 的 XML（`<class filename=…>`）。别的格式直接抛。"""
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"coverage 文件不存在：{p}")
    text = p.read_text(encoding="utf-8", errors="replace")
    files, fmt = {}, None
    if "end_of_record" in text or text.lstrip().startswith("SF:"):
        fmt, cur = "lcov", None
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("SF:"):
                cur = _rel_if_inside(Path(line[3:].strip()), repo)
                if cur:
                    files.setdefault(cur, {"covered_lines": 0, "total_lines": 0})
            elif line.startswith("DA:") and cur:
                try:
                    _, cnt = line[3:].split(",", 1)
                    files[cur]["total_lines"] += 1
                    if int(cnt.split(",")[0]) > 0:
                        files[cur]["covered_lines"] += 1
                except ValueError:
                    continue
    elif "<coverage" in text:
        fmt = "coverage.xml"
        for m in re.finditer(r'<class[^>]*filename="([^"]+)"(.*?)</class>', text, re.S):
            rel = _rel_if_inside(repo / m.group(1), repo) or m.group(1).replace("\\", "/")
            hits = [int(h) for h in re.findall(r'<line[^>]*hits="(\d+)"', m.group(2))]
            files[rel] = {"covered_lines": sum(1 for h in hits if h > 0), "total_lines": len(hits)}
    else:
        raise ValueError(f"不认识的 coverage 格式（只认 lcov 的 SF:/DA: 或 coverage.py 的 <coverage> XML）：{p}")
    return {"source": str(p), "format": fmt, "files": files}


HOTSPOT_CHURN_MIN = 10     # 热点门槛：窗口内至少被改这么多次（定义单点，规则 6）
HOTSPOT_SHOW = 5           # 最多列几条，其余报数（取舍可见，规则 18）


def build_hotspots(findings, commits, window):
    """热点 = churn 高 ∩ 有严重结论。churn 只数"这个文件被改过几次"，不看改了几行——
    行数会奖励大重构、惩罚小修，方向是错的（design/timeline-hotspots.md 不可逆决定 1）。"""
    if commits is None:
        return {"available": False, "window": window, "min_churn": HOTSPOT_CHURN_MIN, "items": [],
                "why": "git 历史不可用（非 git 仓 / 空仓 / 只读受限）——churn 算不了，不是 0 次"}
    churn = defaultdict(int)
    for c in commits:
        for f in set(c.get("files") or []):
            churn[f] += 1
    sev = defaultdict(list)
    for f in findings.get("orphans") or []:
        sev[f].append("死码：孤儿")
    for f in findings.get("test_only") or []:
        sev[f].append("死码：仅测试引用")
    for f in findings.get("script_only") or []:
        sev[f].append("死码：仅脚本引用")
    for d in findings.get("transitive_dead") or []:
        sev[d.get("file")].append("死码：传递")
    for c in findings.get("clones_human") or []:
        for m in c.get("members") or []:
            sev[m.get("file")].append(f"重复：{c.get('id')}")
    for s in findings.get("signals") or []:
        if s.get("acked") or s.get("structural"):
            continue
        if s.get("kind") == "hub" and s.get("file"):
            sev[s["file"]].append(f"枢纽：扇入 {s.get('fan_in')}")
        elif str(s.get("kind") or "").startswith("cycle"):
            for f in s.get("pair") or []:
                sev[f].append("环成员")
    for v in (findings.get("rules") or {}).get("violations") or []:
        for k in ("from_file", "to_file"):
            if v.get(k):
                sev[v[k]].append("红线违规")
    items = [{"file": f, "churn": churn.get(f, 0), "why": sorted(set(why))[:4]}
             for f, why in sev.items() if churn.get(f, 0) >= HOTSPOT_CHURN_MIN]
    items.sort(key=lambda x: (-x["churn"], x["file"]))
    return {"available": True, "window": window, "min_churn": HOTSPOT_CHURN_MIN,
            "items": items[:HOTSPOT_SHOW], "total": len(items),
            "dropped": max(0, len(items) - HOTSPOT_SHOW)}


def build_timeline(dif):
    """趋势只在有两次快照时说话。一次快照说"历史上的 churn"可以，说"在变好/变差"不行（规则 20）。"""
    if not dif:
        return {"available": False, "snapshots": 1,
                "why": "只有一次快照——说「在变好/变差」至少要两次（存下这次的 findings.json，下次用 --diff 比）"}
    c = dif.get("clones") or {}
    kept = c.get("kept", 0)
    prev_n = kept + len(c.get("resolved") or [])
    cur_n = kept + len(c.get("new") or [])
    return {"available": True, "snapshots": 2,
            "from": (dif.get("previous") or {}).get("scanned_at"),
            "to": (dif.get("current") or {}).get("scanned_at"),
            "clone_clusters": {"from": prev_n, "to": cur_n}}



def change_audit(prev, cur, dif, repo):
    """这次改动的影响面：碰了哪些枢纽 / 新长或被救活的死码 / 越没越红线 / 生成物与测试动没动。
    只算"形状"，不评"写得对不对"（那是 code review 的活）。"""
    phead = (prev.get("snapshot") or {}).get("repo_head")
    chead = (cur.get("snapshot") or {}).get("repo_head")
    if not phead or not chead:
        return {"available": False, "why": "两次快照没记 git HEAD——算不出这次改了哪些文件"}
    if phead == chead:
        return {"available": False, "why": f"同一棵树（HEAD {chead[:12]}），没有改动可体检"}
    changed, err = git_changed_files(repo, phead, chead)
    if err:
        return {"available": False, "why": err}

    changed_set = set(changed)
    files = set(cur.get("files") or [])
    generated = set(cur.get("generated_files") or [])
    hubs = _hubs(cur)
    buckets = {"product": [], "tests": [], "outside": [], "other": [], "generated": [], "deleted": []}
    src_roots = []
    for p in cur.get("per_package") or []:
        det = next((d for d in DETECTORS if d.lang == p.get("lang")), None)
        if det is not None:
            root = (p.get("root") or "").strip("/")
            src_roots.append(f"{root}/{det.source_dir}".strip("/") if root not in ("", ".") else det.source_dir)
    for rel in changed:
        det = detector_for(rel)
        is_test = (any(f"/{d}/" in "/" + rel for d in (det.test_dirs if det else ()))
                   or rel.endswith("_test.dart") or ".test." in rel or ".spec." in rel)
        if rel in generated:
            buckets["generated"].append(rel)
        elif not (repo / rel).exists():
            # 「删掉了」要按文件在不在盘上判；不能拿"不在源码清单里"当删除（文档/配置也不在清单里）
            buckets["deleted"].append(rel)
        elif is_test:
            buckets["tests"].append(rel)
        elif rel in files:
            if src_roots and not any(rel == r or rel.startswith(r + "/") for r in src_roots):
                buckets["outside"].append(rel)    # 包外依赖者：在图上，但不是产品代码
            else:
                buckets["product"].append(rel)
        else:
            buckets["other"].append(rel)      # 文档 / 配置 / 模板 / 标注库：不是产品代码，但也是改动

    hubs_touched = [{"file": f, "fan_in": hubs[f]} for f in sorted(changed_set & set(hubs))]
    dead = dif.get("dead") or {}
    new_dead = [{"file": d["file"], "after": d["after"]}
                for d in (dead.get("new") or []) + (dead.get("worsened") or [])]
    cleared_dead = [{"file": d["file"], "before": d["before"]}
                    for d in (dead.get("removed") or []) + (dead.get("fixed") or [])]
    violations = (cur.get("rules") or {}).get("violations") or []
    red_touched = [v for v in violations
                   if v.get("from_file") in changed_set or v.get("to_file") in changed_set]
    red_declared = bool((cur.get("rules") or {}).get("deny_declared"))

    def names(items, field="file"):
        got = [Path(i[field]).name for i in items[:AUDIT_SHOW]]
        return "、".join(got) + (f" 等 {len(items)} 个" if len(items) > AUDIT_SHOW else "")

    bits = [f"动了 {len(changed)} 个文件（产品 {len(buckets['product'])} / 测试 {len(buckets['tests'])}"
            + (f" / 包外 {len(buckets['outside'])}" if buckets["outside"] else "")
            + (f" / 文档与配置 {len(buckets['other'])}" if buckets["other"] else "")
            + (f" / 生成物 {len(buckets['generated'])}" if buckets["generated"] else "")
            + (f" / 删除 {len(buckets['deleted'])}" if buckets["deleted"] else "") + "）"]
    bits.append(f"测试动了 {len(buckets['tests'])} 个" if buckets["tests"] else "测试没动")
    if hubs_touched:
        bits.append(f"碰到 {len(hubs_touched)} 个枢纽：{names(hubs_touched)}（改动波及面大，先看影响面）")
    else:
        bits.append("没碰到枢纽")
    if new_dead:
        bits.append(f"新长 {len(new_dead)} 个死码：{names(new_dead)}")
    if cleared_dead:
        bits.append(f"消掉 {len(cleared_dead)} 个死码（删掉或接上，明细看 diff）")
    if red_touched:
        bits.append(f"踩到 {len(red_touched)} 处红线")
    elif red_declared:
        bits.append("没越红线")
    else:
        bits.append("红线没立——越没越判不了（不是通过）")
    return {"available": True,
            "range": {"from_head": phead[:12], "to_head": chead[:12],
                      "from_at": (prev.get("snapshot") or {}).get("scanned_at"),
                      "to_at": (cur.get("snapshot") or {}).get("scanned_at")},
            "changed": {"total": len(changed), **{k: len(v) for k, v in buckets.items()}},
            "hubs_touched": hubs_touched,
            "dead": {"new": new_dead, "cleared": cleared_dead},
            "redlines": {"declared": red_declared, "touched": red_touched},
            "headline": "；".join(bits) + "。"}


def diff_story(dif):
    """一句标题 + 按严重度排的几行（每行带 kind/level/text）。
    点名最多两个 + "另有 N 个"（取舍可见，规则 18）；没变化就说没多也没少，别给一行空话。"""
    lines = []

    def add(kind, level, text):
        lines.append({"kind": kind, "level": level, "text": text})

    def head_names(items, key="file"):
        names = [x.get(key) for x in items if x.get(key)]
        shown = "、".join(names[:2])
        return shown + (f" 等 {len(names)} 个" if len(names) > 2 else "")

    vi = dif.get("violations") or {}
    if vi.get("new") or vi.get("resolved"):
        bits = []
        if vi.get("new"):
            bits.append(f"新踩 {len(vi['new'])} 处（{vi['new'][0]}）")
        if vi.get("resolved"):
            bits.append(f"解决 {len(vi['resolved'])} 处")
        add("redline", "bad" if vi.get("new") else "good", "红线：" + "，".join(bits))

    dd = dif.get("dead") or {}
    if any(dd.get(k) for k in ("fixed", "removed", "improved", "worsened", "new")):
        bits = []
        if dd.get("worsened"):
            bits.append(f"变严重 {len(dd['worsened'])} 个（{head_names(dd['worsened'])}）")
        if dd.get("new"):
            bits.append(f"新出现 {len(dd['new'])} 个（{head_names(dd['new'])}）")
        if dd.get("fixed"):
            bits.append(f"救活 {len(dd['fixed'])} 个（{head_names(dd['fixed'])}）")
        if dd.get("removed"):
            bits.append(f"删掉 {len(dd['removed'])} 个")
        if dd.get("improved"):
            bits.append(f"程度减轻 {len(dd['improved'])} 个")
        add("dead", "bad" if (dd.get("new") or dd.get("worsened")) else "good", "死码：" + "，".join(bits))

    cy = dif.get("cycles") or {}
    if cy.get("new") or cy.get("resolved"):
        bits = []
        if cy.get("new"):
            bits.append(f"新缠 {len(cy['new'])} 个（{cy['new'][0]}）")
        if cy.get("resolved"):
            bits.append(f"断开 {len(cy['resolved'])} 个（{cy['resolved'][0]}）")
        add("cycle", "bad" if cy.get("new") else "good", "环：" + "，".join(bits))

    hb = dif.get("hubs") or {}
    if any(hb.get(k) for k in ("worsened", "improved", "resolved", "new")):
        bits = []
        for k, word in (("worsened", "扇入变大"), ("improved", "扇入变小")):
            for h in hb.get(k) or []:
                bits.append(f"{h['file']} {word} {h['fan_in_before']} → {h['fan_in_after']}")
                break
        if hb.get("new"):
            bits.append(f"新出现 {len(hb['new'])} 个（{hb['new'][0]['file']}）")
        if hb.get("resolved"):
            bits.append(f"不再是枢纽 {len(hb['resolved'])} 个")
        add("hub", "bad" if (hb.get("worsened") or hb.get("new")) else "good", "枢纽：" + "，".join(bits))

    cl = dif.get("clones") or {}
    if cl.get("new") or cl.get("resolved"):
        bits = []
        if cl.get("new"):
            bits.append(f"新增 {len(cl['new'])} 簇（{cl['new'][0]['span']} 行）")
        if cl.get("resolved"):
            bits.append(f"消掉 {len(cl['resolved'])} 簇（{cl['resolved'][0]['span']} 行）")
        if not cl.get("grew"):
            bits.append(f"克隆零增长 ✓（未变 {cl.get('kept', 0)} 簇）")
        add("clone", "bad" if cl.get("new") else "good", "重复：" + "，".join(bits))

    order = {k: i for i, k in enumerate(DIFF_STORY_ORDER)}
    lines.sort(key=lambda x: order.get(x["kind"], 99))
    t = dif.get("totals") or {}
    if not lines:
        # "没多也没少"有两种：真的同一棵树 / 树变了但这几项没变——不许混成一句（规则 44）
        head = ("没多也没少（和上一次同一棵树）" if dif.get("same_tree")
                else "没多也没少（树变了，但这几项没变）")
    else:
        head = f'{dif.get("verdict")}：改善 {t.get("improved", 0)} 处 / 恶化 {t.get("worsened", 0)} 处'
    return {"verdict": dif.get("verdict"), "headline": head, "lines": lines,
            "counts": {"improved": t.get("improved", 0), "worsened": t.get("worsened", 0)}}

def print_diff(dif):
    """人话版：先一句趋势（这一轮发生了什么），再逐类给名单。"""
    p = dif["previous"]
    stamp = (p.get("scanned_at") or "未知时刻").replace("T", " ")[:16]
    story = dif.get("story") or {}
    print(f'对比上次（{stamp}，HEAD {(p.get("repo_head") or "未记录")[:8]}）：'
          f'{story.get("headline") or dif["verdict"]}')
    if not dif["same_tree"]:
        if not p.get("repo_head"):
            print("  注意：旧产物没记 HEAD（或目标不是 git 仓）——两次的来源对不上，数字按「不同时刻」读")
        else:
            print("  注意：两次的 HEAD 不同——差异里混进了这期间的提交，数字按「不同时刻」读（规则 44）")
    for ln in story.get("lines") or []:
        print(f'  · {ln["text"]}')
    au = dif.get("audit") or {}
    if au.get("available"):
        print(f'  改动体检：{au["headline"]}')
    elif au.get("why"):
        print(f'  改动体检：{au["why"]}')
    cl = dif["clones"]
    print(f'  克隆簇  已解决 {len(cl["resolved"])} / 新增 {len(cl["new"])} / 未变 {cl["kept"]}'
          + ("　克隆零增长 ✓（没有新簇）" if not cl["grew"] else "　⚠ 有新簇出现"))
    for c in cl["resolved"][:3]:
        print(f'    - 已解决 {c["id"]}（{c["span"]} 行）：{", ".join(c["members"][:2])}')
    for c in cl["new"][:3]:
        print(f'    + 新增 {c["id"]}（{c["span"]} 行）：{", ".join(c["members"][:2])}')
    dd = dif["dead"]
    print(f'  死码    救活 {len(dd["fixed"])} / 删掉 {len(dd["removed"])} / 程度减轻 {len(dd["improved"])}'
          f' / 变严重 {len(dd["worsened"])} / 新出现的死码 {len(dd["new"])}')
    for x in (dd["worsened"] + dd["new"])[:3]:
        print(f'    ⚠ {x["file"]}：{x["before"]} → {x["after"]}')
    for x in (dd["fixed"] + dd["removed"] + dd["improved"])[:3]:
        print(f'    ✓ {x["file"]}：{x["before"]} → {x["after"]}')
    cy = dif["cycles"]
    print(f'  环      已解决 {len(cy["resolved"])} / 新增 {len(cy["new"])} / 未变 {cy["kept"]}')
    for k in cy["new"][:3]:
        print(f'    ⚠ 新环 {k}')
    for k in cy["resolved"][:3]:
        print(f'    ✓ 环已断 {k}')
    hb = dif["hubs"]
    print(f'  枢纽    扇入变大 {len(hb["worsened"])} / 变小 {len(hb["improved"])}'
          f' / 已消失 {len(hb["resolved"])} / 新出现 {len(hb["new"])}')
    for h in hb["worsened"][:3]:
        print(f'    ⚠ {h["file"]} 扇入 {h["fan_in_before"]} → {h["fan_in_after"]}')
    vi = dif["violations"]
    print(f'  红线违规 已解决 {len(vi["resolved"])} / 新增 {len(vi["new"])} / 未变 {vi["kept"]}')
    print(f'  合计    改善 {dif["totals"]["improved"]} 处 / 恶化 {dif["totals"]["worsened"]} 处')

# ---------- 共变率：这段重复是"活代码"还是"早就各走各的" ----------
# koi 的判断（2026-12-03）：克隆的价值不在"看起来一样"，而在**改的时候是不是一起改**。
#   co_change = 同时改两处 / 改到任一处（近 window 个提交）
# 两处总是一起改 → 真重复（该抽成一处）；只有一边动 → 早就独立了（该拆簇，别再当重复报）。
# 只读 git log；不是 git 仓就说不可用，不猜（规则 11 / 20）。

HISTORY_WINDOW = 200      # 默认看最近多少个提交（定义单点）
MIN_CO_SAMPLES = 2        # 少于这么多个样本就不判（1 个样本分不出"一起改"还是"碰巧"）

def history_unavailable_reason(repo):
    """共变率为什么算不了（算得了返回 None）。
    必须要求"目标本身就是 git 仓根"：git 会沿目录往上找仓，扫一个子目录时会拿到**外层仓库**
    的历史——路径还对不上，算出来的共变率是张冠李戴。宁可说算不了（规则 11 / 45）。"""
    try:
        r = subprocess.run(["git", "-C", str(repo), "rev-parse", "--show-toplevel"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=30)
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as e:
        return f"git 不可用（{type(e).__name__}）——共变率算不了"
    if r.returncode != 0:
        return "不是 git 仓——共变率算不了，不猜"
    top = Path((r.stdout or "").strip())
    try:
        same = top.resolve() == Path(repo).resolve()
    except OSError:
        same = False
    if not same:
        return (f"目标不是 git 仓根（它在 {top.name} 这个仓里面）——"
                f"拿外层仓的历史算它会张冠李戴，所以不猜")
    return None

def git_touch_log(repo, window):
    """近 window 个提交里，每个提交改了哪些文件（仓内相对路径）。
    非 git 仓 / 没有 git / 没有提交 → None（"算不了"和"算出来是 0"是两件事）。"""
    try:
        r = subprocess.run(["git", "-C", str(repo), "log", f"-n{int(window)}", "--no-renames",
                            "--name-only", "--pretty=format:@@%H"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return None
    if r.returncode != 0:
        return None
    commits, cur = [], None
    for line in (r.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("@@"):
            cur = {"sha": line[2:], "files": []}
            commits.append(cur)
        elif line and cur is not None:
            cur["files"].append(line)
    return commits

def git_range_log(repo, file, start, end, window):
    """某个**行区间**被哪些提交改过（`git log -L 起,止:文件`，git 自己跟着这段走）。
    同文件内的重复只有这条路能判：文件级的"改了这个文件"分不出改的是哪一段。
    取不到返回 None（不是空集——"没改过"和"取不到"是两件事）。"""
    try:
        r = subprocess.run(["git", "-C", str(repo), "log", f"-n{int(window)}", "--no-patch",
                            "--pretty=format:%H", f"-L{int(start)},{int(end)}:{file}"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return None
    if r.returncode != 0:
        return None
    return {ln.strip() for ln in (r.stdout or "").splitlines() if len(ln.strip()) == 40}

def co_change(clones, commits, window, repo):
    """就地写 clone['co_change']，并按"该修的先后"重排：一起改的在前，无样本在最后。
    三种情况一律不判（rate=None），绝不拿 0 分冒充结论（规则 20）：
      · 样本 0 次 —— 窗口里根本没碰过
      · 样本 1 次 —— 太薄，分不出"一起改"还是"碰巧"（MIN_CO_SAMPLES）
      · 同文件内的重复而区间历史取不到 —— 说明白，不猜
    跨文件的用文件级提交（一次提交改到几处一目了然）；同文件内的改用行区间（git log -L）。"""
    for c in clones:
        members = {m["file"] for m in c["members"]}
        if len(members) < 2:
            sets, ok = [], True
            for m in c["members"]:
                s = git_range_log(repo, m["file"], m["start"], m["end"], window)
                if s is None:
                    ok = False
                    break
                sets.append(s)
            if not ok:
                c["co_change"] = {"window": window, "commits_touching": None,
                                  "commits_together": None, "rate": None,
                                  "reason": "同一文件内的重复：行区间历史取不到（git log -L 不可用），判不了"}
                continue
            touched = set().union(*sets)
            together = set.intersection(*sets)
        else:
            hit = [s for s in commits if members & set(s["files"])]
            touched = {s["sha"] for s in hit}
            together = {s["sha"] for s in hit if len(members & set(s["files"])) >= 2}
        n = len(touched)
        if n == 0:
            c["co_change"] = {"window": window, "commits_touching": 0, "commits_together": 0,
                              "rate": None, "reason": "窗口里一次都没碰过——无样本，判不了"}
        elif n < MIN_CO_SAMPLES:
            c["co_change"] = {"window": window, "commits_touching": n, "commits_together": len(together),
                              "rate": None,
                              "reason": f"样本太薄（只碰过 {n} 次）——分不出「一起改」还是「碰巧」，判不了"}
        else:
            c["co_change"] = {"window": window, "commits_touching": n,
                              "commits_together": len(together), "rate": len(together) / n}
    return sorted(clones, key=lambda c: (-(c["co_change"]["rate"]
                                           if c["co_change"]["rate"] is not None else -1), -c["span"]))

# ---------- 健康摘要：打开 3 秒的三个数字 + 最该看的三个点（候选池 5） ----------

HEALTH_TOP = 3            # 只给三个点：再多就不是"3 秒"了（候选总数照样报出来，取舍可见）
HEALTH_FOCUS_CAP = 30     # 一个点最多把多少个文件拖到地图上（其余在 detail 里报数）
# 严重度顺序就是这张表（唯一一处声明）：先看「自己声明过的方向被踩」，再看「以为有保护、其实没有」，
# 然后才是死码 / 重复 / 环 / 枢纽。level 只决定颜色，不参与排序；这里**不是**打分表——
# 它是"先看哪个"的顺序，不是一个可比较的健康分数（规则 49：只防退化，不追统一分数）。
HEALTH_KINDS = {
    "redline": {"rank": 0, "level": "bad", "label": "红线违规"},
    "stale": {"rank": 1, "level": "bad", "label": "空转的规则/认领"},
    "dead": {"rank": 2, "level": "warn", "label": "死码候选"},
    "clone": {"rank": 3, "level": "warn", "label": "重复"},
    "cycle": {"rank": 4, "level": "warn", "label": "环"},
    "hub": {"rank": 5, "level": "info", "label": "枢纽"},
}


def health_summary(findings):
    """把一份 findings 压成「三个数字 + 最该看的三个点」。

    它**不引入新事实**：每个数字都能从 findings 的其它字段复算，且带 parts
    （总数 = 各分量之和，规则 51 的聚合对账）。三条不许糊的边界：

    ① 判不了 ≠ 没问题：没立红线时结构数字记 level=unknown（0 违规不是通过，规则 20）；
    ② 取舍要可见：只列三个点，但报出候选几类、舍掉几类（规则 18）；
    ③ 每个点都要落到地图上（focus 指针），否则"先看这里"等于白说——点了得有反应。

    它是派生视图，所以不进 diff、不改 SCHEMA_VERSION：形状只增不改，旧产物照样能比。
    """
    orphans = findings.get("orphans") or []
    transitive = findings.get("transitive_dead") or []
    test_only = findings.get("test_only") or []
    script_only = findings.get("script_only") or []
    clones = findings.get("clones_human") or []
    rules = findings.get("rules") or {}
    signals = findings.get("signals") or []
    open_signals = [s for s in signals if not s.get("acked") and not s.get("structural")]
    open_cycles = [s for s in open_signals if str(s.get("kind") or "").startswith("cycle-")]
    open_hubs = [s for s in open_signals if s.get("kind") == "hub"]
    violations = rules.get("violations") or []

    def rate_of(c):
        return (c.get("co_change") or {}).get("rate")

    hot = [c for c in clones if rate_of(c) is not None and rate_of(c) >= 0.5]
    cold = [c for c in clones if rate_of(c) is not None and rate_of(c) < 0.5]
    unjudged = [c for c in clones if rate_of(c) is None]

    # parts 是**有序的**分量清单（不是字典）：总数 = 各分量之和（规则 51 的聚合对账），
    # 标签也只在这里定义一次——页面/终端只是渲染，不再各写一份中文名。
    dead_parts = [{"key": "orphans", "label": "孤儿", "value": len(orphans)},
                  {"key": "transitive_dead", "label": "传递死码", "value": len(transitive)},
                  {"key": "script_only", "label": "仅脚本引用", "value": len(script_only)},
                  {"key": "test_only", "label": "仅测试引用", "value": len(test_only)}]
    dup_parts = [{"key": "hot", "label": "一起改", "value": len(hot)},
                 {"key": "cold", "label": "各走各的", "value": len(cold)},
                 {"key": "unknown", "label": "判不了", "value": len(unjudged)}]
    risk_parts = [{"key": "redline", "label": "红线", "value": len(violations)},
                  {"key": "cycle", "label": "环", "value": len(open_cycles)},
                  {"key": "hub", "label": "枢纽", "value": len(open_hubs)}]
    rp = {p["key"]: p["value"] for p in risk_parts}

    def total(parts):
        return sum(p["value"] for p in parts)

    # 结构这一项：有红线被踩 = bad；只有环/枢纽 = warn；量不到任何东西又没立红线 = unknown。
    # 一条红线都没立时，「红线」这一格是**没测**而不是 0——所以数字带 unmeasured 清单：
    # value 只算量到的那些，缺口单独写出来（空样本不是判决，规则 20）。
    redline_unmeasured = not (rules.get("exists") and (rules.get("deny_declared") or 0) > 0)
    if rp["redline"]:
        risk_level = "bad"
    elif total(risk_parts):
        risk_level = "warn"
    elif redline_unmeasured:
        risk_level = "unknown"
    else:
        risk_level = "ok"
    numbers = [
        {"key": "dead", "label": "死码候选", "unit": "个", "value": total(dead_parts),
         "parts": dead_parts, "unmeasured": [],
         "level": "warn" if total(dead_parts) else "ok"},
        {"key": "dup", "label": "重复簇", "unit": "簇", "value": len(clones),
         "parts": dup_parts, "unmeasured": [],
         "level": "warn" if clones else "ok"},
        {"key": "risk", "label": "结构待处理", "unit": "处", "value": total(risk_parts),
         "parts": risk_parts, "unmeasured": ["redline"] if redline_unmeasured else [],
         "level": risk_level},
    ]

    # ---- 候选点：每种证据最多一个点（三个数字管"有多大"，三个点管"先看哪里"）----
    cands = []

    if violations:
        rules_hit = {v.get("rule") or "未编号" for v in violations}
        head = violations[0]
        detail = (f"{head.get('from_file')} → {head.get('to_file')}"
                  f"（{head.get('why') or '这条规则没写理由'}）")
        if len(violations) > 1:
            detail += f"；另有 {len(violations) - 1} 处"
        cands.append({
            "kind": "redline",
            "title": f"你立下的红线被踩 {len(violations)} 处（{'、'.join(sorted(rules_hit))}）",
            "detail": detail,
            "focus": {"type": "files", "files": list(dict.fromkeys(
                [v.get("from_file") for v in violations] + [v.get("to_file") for v in violations]
            ))[:HEALTH_FOCUS_CAP]},
        })

    stale_bits = []
    for d in rules.get("orphan_deny") or []:
        stale_bits.append(f"红线 {d.get('id')} 指向已消失的板块 {'、'.join(d.get('missing') or [])}")
    for a in rules.get("orphan_acks") or []:
        stale_bits.append(f"认领 {a.get('id')} 指向已消失的信号 {a.get('key')}")
    for g in rules.get("guards_broken") or []:
        stale_bits.append(f"认领 {g.get('id')} 的守卫文件 {g.get('guard')} 不在了")
    if stale_bits:
        detail = "；".join(stale_bits[:2]) + (f"；另有 {len(stale_bits) - 2} 条" if len(stale_bits) > 2 else "")
        cands.append({
            "kind": "stale",
            "title": f"{len(stale_bits)} 条规则/认领在空转——你以为有保护，其实没有",
            "detail": detail,
            "focus": {},
        })

    dead_files = list(orphans) + [d.get("file") for d in transitive] + list(script_only) + list(test_only)
    if dead_files:
        named = [f for f in dead_files if (findings.get("dead_references") or {}).get(f, {}).get("count")]
        detail = "、".join(dead_files[:2]) + (f" 等 {len(dead_files)} 个" if len(dead_files) > 2 else "")
        if named:
            detail += f"；其中 {len(named)} 个的名字还出现在测试/脚本里，删之前先看点名清单"
        cands.append({
            "kind": "dead",
            "title": (f"{len(dead_files)} 个：孤儿 {len(orphans)} / 传递死码 "
                      f"{len(transitive)} / 仅脚本引用 {len(script_only)} / 仅测试引用 {len(test_only)}"),
            "detail": detail,
            "focus": {"type": "files", "files": dead_files[:HEALTH_FOCUS_CAP]},
        })

    if clones:
        # 一起改的排前面（真该抽），判不了的次之，各走各的垫底——建议跟着证据走
        best = sorted(clones, key=lambda c: (-(rate_of(c) if rate_of(c) is not None else -1),
                                             -c.get("span", 0), c.get("id") or ""))[0]
        files = list(dict.fromkeys(m.get("file") for m in best.get("members") or []))
        r = rate_of(best)
        cc = best.get("co_change") or {}
        if r is None:
            verdict = f"共变率判不了：{cc.get('reason') or '没有历史'}——先当「长得像」看"
        elif r >= 0.5:
            verdict = (f"共变 {round(r * 100)}%（{cc.get('commits_together')}/"
                       f"{cc.get('commits_touching')} 次一起改）——真重复，该抽")
        else:
            verdict = (f"共变 {round(r * 100)}%——长得像但各走各的，"
                       f"别硬抽（它俩不是同一件事）")
        title = (f"{best.get('span')} 行逐字相同：{Path(files[0]).name}（同一文件里重复）"
                 if len(files) == 1
                 else f"{best.get('span')} 行逐字相同：{' ↔ '.join(Path(f).name for f in files[:2])}")
        detail = "、".join(files[:2]) + "；" + verdict
        if len(clones) > 1:
            detail = f"共 {len(clones)} 簇，先看最该动的一处——" + detail
        cands.append({
            "kind": "clone",
            "title": title,
            "detail": detail,
            "focus": {"type": "files", "files": files[:HEALTH_FOCUS_CAP]},
        })

    if open_cycles:
        cyc = open_cycles[0]
        pair = list(cyc.get("pair") or [])
        mod_cycle = cyc.get("kind") == "cycle-module"
        title = (f"板块环：{' ↔ '.join(pair)}" if mod_cycle
                 else f"文件环：{len(pair)} 个文件互相可达")
        if len(open_cycles) > 1:
            title += f"（共 {len(open_cycles)} 处环）"
        cuts = cyc.get("cut_candidates") or []
        best_cut = min(cuts, key=lambda c: c.get("edges_removed", 0)) if cuts else None
        if best_cut:
            site = (best_cut.get("edges") or [{}])[0]
            detail = (f"断点：{best_cut.get('direction')}"
                      f"（{best_cut.get('edges_removed')} 条 import），"
                      f"如 {site.get('file')}:{site.get('line')}")
        else:
            detail = "环会越缠越大：要么用回调/接口倒置断开，要么认领它并写清理由"
        cands.append({
            "kind": "cycle",
            "title": title,
            "detail": detail,
            "focus": ({"type": "modules", "modules": pair[:HEALTH_FOCUS_CAP]} if mod_cycle
                      else {"type": "files", "files": pair[:HEALTH_FOCUS_CAP]}),
        })

    if open_hubs:
        hub = sorted(open_hubs, key=lambda s: -int(s.get("fan_in") or 0))[0]
        cands.append({
            "kind": "hub",
            "title": f"{hub.get('file')} 被 {hub.get('fan_in')} 个文件直接引用",
            "detail": "要么拆（谁该留在外面），要么认领并写清为什么它该是枢纽",
            "focus": {"type": "files", "files": [hub.get("file")]},
        })

    cands.sort(key=lambda c: HEALTH_KINDS[c["kind"]]["rank"])
    top = cands[:HEALTH_TOP]
    for t in top:
        t["label"] = HEALTH_KINDS[t["kind"]]["label"]
        t["level"] = HEALTH_KINDS[t["kind"]]["level"]

    # ---- 备注：这里只放"判不了"和审计异常（不是威胁清单，威胁在三个数字与三个点里）----
    notes = []
    if redline_unmeasured:
        notes.append("架构方向没声明（没立红线）：红线那部分判不了——这里的 0 不是通过")
    if rules.get("verdict") == "stale" and stale_bits:
        notes.append("规则/认领空转：那段保护其实不存在——那部分判不了（不是通过）")
    # 独立眼线：三种"跑不了"分开说（显式关掉 / 没装 / 跑失败）——它们都不是"没问题"（规则 20）。
    errs = findings.get("analyzer_errors") or []
    if not findings.get("analyzer_ran"):
        if findings.get("analyzer_off"):
            why = "--no-analyze 显式关掉了"
        else:
            why = "；".join(f"{e['scope']} {e['tool']}：{e['detail']}" for e in errs) or "没有可跑的眼线"
        notes.append(f"独立眼线（analyzer）没跑成：{why}——没有第二双眼睛，这里空不代表无警告")
    elif errs:
        notes.append(f"有 {len(errs)} 个分析单元的眼线没跑成（{'、'.join(e['scope'] for e in errs)}）"
                     f"——那几块判不了，不是没问题")
    hist = findings.get("history") or {}
    if not hist.get("available"):
        notes.append(f"共变率算不了（{hist.get('reason') or '历史不可用'}）："
                     f"重复簇只能看形状，分不出真假重复")
    lab = findings.get("labels") or {}
    if lab.get("unlabeled"):
        notes.append(f"{len(lab['unlabeled'])}/{lab.get('total', 0)} 个板块还没写「各管什么」")
    if lab.get("orphan_labels"):
        notes.append(f"{len(lab['orphan_labels'])} 条标注指向已不存在的板块")
    out = findings.get("outside") or {}
    if out.get("total"):
        notes.append(f"包外 {out['total']} 个源文件：{out.get('connected', 0)} 个接进了图"
                     f"（只回答「谁依赖它」，不判死活）；{out.get('unconnected', 0)} 个"
                     f"不依赖本仓产品代码，未接线")
    miss = [c for c in findings.get("capabilities") or [] if c.get("status") == "missing"]
    stuck = [c for c in findings.get("capabilities") or [] if c.get("status") == "installed"
             and c.get("key") != "logic.types"]     # 类型眼线"没跑"由 analyzer 那条备注说
    if miss:
        names = "、".join(c["label"] for c in miss[:3])
        more = f" 等 {len(miss)} 项" if len(miss) > 3 else ""
        notes.append(f"{len(miss)} 项检查没上岗（{names}{more}）——装工具就能补，"
                     f"不是「查过没问题」")
    if stuck:
        bits = "、".join(f"{c['label']}：{c['detail'].split('：')[0].split('（')[0]}" for c in stuck[:2])
        notes.append(f"{len(stuck)} 项装了但没跑（{bits}）——那几块没查，不是没问题")
    stats = findings.get("scan_stats") or {}
    if stats and stats.get("read_only_verified") is False:
        notes.append(f"⚠ 只读审计异常：目标仓被改动 {stats.get('target_writes')} 处")

    return {"numbers": numbers, "top": top,
            "candidates": len(cands), "shown": len(top), "dropped": len(cands) - len(top),
            "notes": notes}


# ---------- 主入口 ----------

def git_head(repo: Path):
    """尽力读 HEAD 的 sha（只读，不改仓；非 git 仓返回 None）。
    只为了给快照一个身份：两次扫描能不能比，先得知道是不是同一棵树。"""
    head = repo / ".git" / "HEAD"
    try:
        txt = head.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if txt.startswith("ref:"):
        ref = repo / ".git" / txt[4:].strip()
        try:
            return ref.read_text(encoding="utf-8").strip()
        except OSError:
            return None
    return txt if len(txt) == 40 else None


def _embed(obj):
    """把 Python 对象嵌进 <script>：**所有** JSON 占位符都必须过这里。

    只转义 `</`（避免提前闭合 <script>）——仓内原文可能带 `</script>`（克隆片段/字符串常量），
    2026-12-10 审计指出 `__FINDINGS__` 当时没走这一步：一页会整页变黑，而 js_gate 在写盘之后才跑。
    """
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def scan(repo: Path, out_dir: Path, analyze: bool, labels_path: Path = None, rules_path: Path = None,
         diff_path: Path = None, history_window: int = 200,
         semgrep_config: Path = None, eyes_net: bool = False, token_ignore_path: Path = None,
         coverage_path: Path = None, goals=None):
    repo = repo.resolve()
    out_dir = Path(out_dir).resolve()
    labels_path = Path(labels_path).resolve() if labels_path else default_labels_path(repo)
    rules_path = Path(rules_path).resolve() if rules_path else default_rules_path(repo)
    guard_paths(repo, out_dir=out_dir, labels_path=labels_path, rules_path=rules_path)
    label_data = load_labels(labels_path)
    label_map = label_data["labels"] if label_data else {}
    rule_data = load_rules(rules_path, repo.name)
    fp_before = fingerprint(repo)
    # 全仓视角的依赖图：先把所有包与它们的源码根收齐，再逐包建边——
    # 这样跨包 import 也成边（跨包红线才判得出来），板块归属也只有一个来源。
    # 包由各自的探测器产出（Dart: pubspec+lib/，TS: package.json+src/），判定不认识语言。
    rel = lambda p: rel_repo(p, repo)
    pkg_defs = find_packages(repo)
    live = analyzed_packages(pkg_defs)
    # 包名 → (包根, 探测器) 用于**跨包解析**（同名包取第一个，行为可预期）；
    # all_src 则按包根逐个收——否则同名双包会漏掉一个包的文件，后面 owner[rel(f)] 直接 KeyError
    registry, all_src = {}, []
    for p, name, det in live:
        registry.setdefault(name, (p, det))
        all_src.extend(det.files(p / det.source_dir))
    fileset = set(all_src)
    hints = root_script_hints(repo)
    # 包外依赖者（TS 第二刀）：根 scripts/*.mjs 这类文件 import 了产品代码——不接进图，
    # "改这个共享模块会波及谁"就答不出来（soulbridge 有 55 个根脚本，其中 9 个直接 import 产品代码）。
    outside = outside_dependents(repo, outside_source_files(repo, [p for p, _, _ in live]),
                                 fileset, registry)
    global_owner, mods_merged = assign_modules(all_src + list(outside["files"]), rel)
    # 生成物表：全仓算一次，给规则判定（枢纽候选排除）与 findings 清单共用。
    # 判据只有 is_generated 一处；这里只负责"每个文件读一次原文"。
    generated = {rel(f): is_generated(rel(f), f.read_text(encoding="utf-8", errors="replace"))
                 for f in all_src}
    packages = [r for r in (scan_package(repo, p, n, det, analyze, fileset, global_owner, registry, hints)
                            for p, n, det in pkg_defs) if r]
    # 包外依赖者也是图上的节点：status="outside"（判据不认识它——不判死活，只回答"谁依赖谁"）
    outside_nodes = [{"id": rel(f), "lines": n, "module": global_owner[rel(f)], "status": "outside"}
                     for f, n in sorted(outside["files"].items())]
    # 独立眼线：Dart 按包跑（每个 pubspec 一个分析单元），TS 仓级跑一次（tsc 的检查单位是 tsconfig 项目）。
    eyes = [(p["name"], p["analyzer"]) for p in packages if p.get("analyzer")]
    if analyze and any(det.lang == "ts" for _, _, det in pkg_defs):
        eyes.append(("/", eye_result("tsc --noEmit", ts_analyze_repo(repo, pkg_defs))))
    # 第三方眼线（"装了就跑"）：仓级跑，离线优先；跑不成如实说，不冒充 0 条。
    eye_runs = {}      # capability key -> (items, status, detail)
    if analyze:
        roots = [p / det.source_dir for p, _, det in live]
        gl = gitleaks_analyze(repo, roots)
        sg = semgrep_analyze(repo, semgrep_config, roots)
        na = npm_audit_analyze(repo, eyes_net)
        for tool, got, cap_keys in (("gitleaks", gl, ("security.secrets",)),
                                    ("semgrep", sg, ("logic.smells", "security.sast")),
                                    ("npm audit", na, ("deps.vuln",))):
            items, st, detail = got
            if st in ("ok", "failed"):       # 只有真跑过（成功或跑崩）才进眼线名单
                eyes.append((repo.name, eye_result(tool, got)))
            for key in cap_keys:
                eye_runs[key] = got
    merged_clones = sorted([c for p in packages for c in p["clones_human"]], key=lambda c: -c["span"])
    # 共变率：只读 git log。不可用就说不可用——"算不了"不许印成"没问题"（规则 20）。
    why = history_unavailable_reason(repo) if history_window else "--no-history（显式关掉了）"
    commits = git_touch_log(repo, history_window) if (history_window and why is None) else None
    if commits is None and why is None:
        why = "git 没有返回任何提交（空仓 / 只读受限）——共变率算不了"
    history = {"available": commits is not None, "window": history_window,
               "commits_scanned": len(commits) if commits is not None else 0,
               "head": (commits[0]["sha"] if commits else None),
               "reason": None if commits is not None else why}
    if commits:
        merged_clones = co_change(merged_clones, commits, history_window, repo)
    else:
        for c in merged_clones:
            c["co_change"] = {"window": history_window, "commits_touching": None,
                              "commits_together": None, "rate": None,
                              "reason": "历史不可用，这段重复是活是死判不了"}
    # token 级克隆（#2）：跨包合并 + 白名单豁免。它**不进共变率、不进 diff、不进健康摘要**——
    # 默认只报数不劝修（设计稿 token-clones.md 的不可逆决定 1：先让 kind 站住，再谈进不进威胁清单）。
    merged_token = sorted([c for p in packages for c in p.get("clones_token") or []
                           if not c.get("all_generated")], key=lambda c: -c["span"])
    token_generated = sum(1 for p in packages for c in p.get("clones_token") or []
                          if c.get("all_generated"))
    ignores = load_token_ignores(token_ignore_path or (LABELS_DIR / "token-clone-ignore.json"),
                                 repo.name)
    for c in merged_token:
        mates = {(m["file"], m["anchor"]) for m in c["members"]}
        hit = next((e for e in ignores if (e["file"], e["anchor"]) in mates), None)
        c["kind"] = "token"
        c["exempt"] = bool(hit)
        c["why"] = hit.get("why") if hit else None
        c["by"] = hit.get("by") if hit else None
    findings = {
        "schema_version": SCHEMA_VERSION,
        "snapshot": {
            "scanned_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "repo_head": git_head(repo),
        },
        "repo": str(repo), "packages": [p["name"] for p in packages],
        # 这个仓用什么语言读的（多语言仓会有多个）——报告与页面要能说清"我读了哪些语言"
        "languages": sorted({p["lang"] for p in packages}),
        # 本次扫到的源文件清单（v2 起；v4 起 = **图上所有节点**，含包外依赖者）。
        # 对比时要用它分清「这个文件被删了」和「这个文件被修好了」——只看死码名单，两者都表现为"不在名单里"。
        "files": sorted(rel(f) for f in list(all_src) + list(outside["files"])),
        "totals": {k: sum(p["totals"][k] for p in packages)
                   for k in ("source_files", "reachable_from_main", "orphans",
                             "transitive_dead", "test_only", "script_only", "standalone_scripts")},
        "orphans": [o for p in packages for o in p["orphans"]],
        "transitive_dead": [d for p in packages for d in p["transitive_dead"]],
        "test_only": [t for p in packages for t in p["test_only"]],
        "script_only": [t for p in packages for t in p.get("script_only") or []],
        # 死码候选的点名清单（孤儿 + 传递死码）：删之前先看"名字还活在哪儿"——
        # import 图答不了这个（字符串里点名、脚本按路径调它，都不算 import）
        "dead_references": {k: v for p in packages for k, v in (p.get("dead_references") or {}).items()},
        "clones_human": merged_clones,
        # token 级克隆（#2）：独立 kind，只报数；白名单命中标 exempt 并报豁免条数
        "clones_token": merged_token,
        "clones_token_exempt": sum(1 for c in merged_token if c.get("exempt")),
        "clones_token_generated_count": token_generated,
        "history": history,
        "clones_generated_count": sum(p["clones_generated_count"] for p in packages),
        # 生成物清单（koi 的 agent 要的）：打标不是过滤，文件都还在，这份清单只是让
        # "为什么这条没进枢纽候选"有据可查——不然读者会以为漏了。
        "generated_files": sorted(k for k, v in generated.items() if v),
        # 独立眼线（v5）：一只眼三种状态（ok / failed / missing），明细带 file/line/code。
        # analyzer_ran 只表示"至少有一只眼跑完了"——没跑成的原因在 analyzer_errors 里，不许混成"无警告"。
        "analyzer_off": not analyze,
        "analyzer_ran": bool([1 for _, a in eyes if a["status"] == "ok"]),
        "analyzer_findings": [dict(f, scope=s, tool=a["tool"])
                              for s, a in eyes for f in a["findings"]],
        "analyzer_errors": [{"scope": s, "tool": a["tool"], "status": a["status"],
                            "detail": a["detail"]}
                           for s, a in eyes if a["status"] != "ok"],
        "per_package": [{k: p[k] for k in ("name", "root", "lang", "totals")} for p in packages],
        # 包外依赖者（v4）：报数 + 只当依赖者。它不进 totals / orphans——包外脚本没有 import 它
        # 是正常的（命令行点名），判它死活就是假死码。
        "outside": {
            "total": outside["total"],
            "connected": len(outside["files"]),
            "unconnected": outside["total"] - len(outside["files"]),
            "dead_judged": False,
            "why": "包外文件只当依赖者（谁 import 了产品代码），不判它自己的死活——"
                   "脚本多半由命令行点名，没有 import 它是正常的",
        },
    }
    # 能力清单：不产生判定，只回答"这份报告盖住了哪几块、缺的怎么补"（工具不进包，用户自己装）
    findings["capabilities"] = capability_report(
        repo, pkg_defs, findings["languages"], findings["analyzer_ran"],
        sum(1 for x in findings["analyzer_findings"]
            if x.get("tool") in ("dart analyze", "tsc --noEmit")), eyes=eye_runs)
    all_nodes = [n for p in packages for n in p["graph"]["nodes"]] + outside_nodes
    mods = {}
    for n in all_nodes:
        e = mods.setdefault(n["module"], [0, 0]); e[0] += 1; e[1] += n["lines"]
    findings["modules"] = [{"module": k, "files": v[0], "lines": v[1],
                            "label": (label_map.get(k) or {}).get("text"),
                            "label_by": (label_map.get(k) or {}).get("by"),
                            "label_at": (label_map.get(k) or {}).get("at")}
                           for k, v in sorted(mods.items(), key=lambda kv: (-kv[1][0], kv[0]))]
    known = {m["module"] for m in findings["modules"]}
    findings["labels"] = {
        "path": str(labels_path),
        "exists": label_data is not None,
        "labeled": sum(1 for m in findings["modules"] if m["label"]),
        "total": len(findings["modules"]),
        "unlabeled": [m["module"] for m in findings["modules"] if not m["label"]],
        # 陈旧标注 = 标注库指向已不存在的板块（改造/搬家后的漂移信号，必须点名）
        "orphan_labels": sorted(k for k in label_map if k not in known),
    }
    findings["modules_merged"] = mods_merged
    # 环在全仓的边上算：跨包的环（包 A 的板块 ↔ 包 B 的板块）也必须看得见。
    # 包外依赖者的边也在内：改了产品代码会不会波及某个脚本，就是靠这些边算出来的。
    all_edges = ([e for p in packages for e in p["graph"]["edges"]]
                 + [{"source": rel(a), "target": rel(b)} for a, b in outside["edges"]])
    edges_rel = defaultdict(set)
    for e in all_edges:
        edges_rel[e["source"]].add(e["target"])
    mout = defaultdict(set)
    for a, ts in edges_rel.items():
        ma = global_owner.get(a)
        for b in ts:
            mb = global_owner.get(b)
            if ma and mb and ma != mb:
                mout[ma].add(mb)
    findings["structure"] = {
        "cycles_file": find_sccs(edges_rel),
        "cycles_module": sorted((x, y) for x in mout for y in mout[x]
                                if x < y and x in mout.get(y, set())),
    }
    # 声明式架构规则：红线（deny）+ 认领（ack）。信号流给界面读，structure 里保留原始环数据。
    rules_out, signals = evaluate_rules(
        rule_data, findings["modules"], all_nodes, all_edges,
        findings["structure"]["cycles_file"], findings["structure"]["cycles_module"],
        rules_path, repo.name, generated, repo=repo)
    findings["rules"] = rules_out
    findings["signals"] = signals
    if diff_path:
        # 对比要在所有"身份"都就位之后做：克隆 id / 死码名单 / 环 / 枢纽 / 红线
        prev_snap = load_previous_findings(diff_path)
        findings["diff"] = diff_findings(prev_snap, findings, diff_path)
        # P3 改动体检：在"差了什么"之外回答"这次动了什么"（枢纽 / 死码 / 红线 / 测试）
        findings["diff"]["audit"] = change_audit(prev_snap, findings, findings["diff"], repo)

    # ---- 断点候选：环的价值全在"断哪条边" ----
    # koi 的 agent 反馈："ui ↔ pages 那个环，我 grep 了三次才定位到唯一的反向边。
    # 只报'你有个环'，等于把工作退回给我。" 所以这里逐条试删，只留"删完环就断"的那几条。
    file_ctx = {}
    for p, name, det in pkg_defs:
        src_root = p / det.source_dir
        if not src_root.is_dir():
            continue
        for f in det.files(src_root):
            file_ctx[rel(f)] = (f, p, name, det)

    def import_site(src_rel, dst_rel):
        ctx = file_ctx.get(src_rel)
        if not ctx:
            return None
        src_abs, pkg_root, name, det = ctx
        try:
            text = src_abs.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        for spec, line in det.imports(text):
            t = det.resolve(src_abs, spec, pkg_root, name, registry)
            if t is not None and rel(t) == dst_rel:
                return {"file": src_rel, "line": line, "import": spec}
        return None

    mod_edges = defaultdict(list)
    for e in all_edges:
        ma, mb = global_owner.get(e["source"]), global_owner.get(e["target"])
        if ma and mb and ma != mb:
            mod_edges[(ma, mb)].append((e["source"], e["target"]))
    for s in signals:
        # 已认领的环不再推荐断点：认领=“这个方向是我们定的”，再推“删那条边”等于自相矛盾
        # （koi 的 agent 明确反馈过：core ↔ rule 已认领，却每轮还推删 rule_adapter 那一行）
        if s["kind"] in ("cycle-module", "cycle-file") and (s["acked"] or s.get("structural")):
            s["cut_candidates"] = []
            continue
        if s["kind"] == "cycle-module":
            members = list(s["pair"])
            cands = []
            # 断点按"方向"给：模块之间的环，断一条文件 import 往往没用（同一个方向常有多条），
            # 所以候选 = 断掉 a→b 这一整条方向，并列出需要动的那几行。
            for a, b in itertools.permutations(members, 2):
                lst = mod_edges.get((a, b), [])
                if not lst:
                    continue
                rest = [k for k in mod_edges
                        if k != (a, b) and k[0] in members and k[1] in members]
                if _mutual(rest, set(members)):
                    continue          # 断掉这个方向环还在 → 不是断点
                sites = []
                for src, dst in lst:
                    site = import_site(src, dst) or {"file": src, "line": 0, "import": ""}
                    sites.append(dict(site, to=dst))
                cands.append({"direction": f"{a} -> {b}", "edges_removed": len(sites),
                              "edges": sites,
                              "note": f"断掉这一整条方向（{len(sites)} 条 import），{a} ↔ {b} 变单向"})
            s["cut_candidates"] = cands
        elif s["kind"] == "cycle-file":
            members = set(s["pair"])
            inner = [(e["source"], e["target"]) for e in all_edges
                     if e["source"] in members and e["target"] in members]
            cands = []
            for edge in inner:
                if _mutual([x for x in inner if x != edge], members):
                    continue
                site = import_site(*edge) or {"file": edge[0], "line": 0, "import": ""}
                cands.append({"direction": f"{edge[0]} -> {edge[1]}", "edges_removed": 1,
                              "edges": [dict(site, to=edge[1])], "note": "断这条，环变单向"})
            s["cut_candidates"] = cands[:6]
    # 沙盘反查要用的源码索引：给界面用，不进 findings.json 的明细（那里只记规模与是否内嵌）
    search = build_search_index({k: v for p in packages for k, v in p["lib_texts"].items()},
                                [e for p in packages for e in p["search_edges"]]
                                + [(rel(a), rel(b)) for a, b in outside["edges"]],
                                [f for p in packages for f in p["test_files"]],
                                [f for p in packages for f in p["side_files"]],
                                outside_files=[rel(f) for f in outside["files"]])
    findings["search"] = {k: search[k] for k in
                          ("embedded", "bytes", "limit", "files", "tests", "scripts",
                           "outside", "edges")}
    if not search["embedded"]:
        findings["search"]["reason"] = search["reason"]
    fp_after = fingerprint(repo)
    changed = sorted(k for k in set(fp_before) | set(fp_after)
                     if fp_before.get(k) != fp_after.get(k))
    # 只读审计（口径在 scan_stats 一处）：读了几个文件、写了目标仓几个字节。
    # 包外文件的数在 findings["outside"] 里（"几个接进了图"是分析结果，不是审计数字）。
    findings["scan_stats"] = {
        "files_fingerprinted": len(fp_before),
        "bytes_read_est": sum(v[0] for v in fp_before.values()),
        "target_writes": len(changed),
        "changed_files": changed[:20],
        "read_only_verified": not changed,
    }
    # 健康摘要放在最后算：它要读 labels / rules / history / outside 这些"判得了没有"的字段，
    # 少一个就会把"判不了"印成"没问题"（规则 20）。它只是派生视图，不进 diff。
    findings["health"] = health_summary(findings)

    out_dir.mkdir(parents=True, exist_ok=True)
    # 图库放在产物旁边（而不是靠 ../../vendor 相对路径）：--out 指到任意目录时页面也要能打开——
    # 靠相对路径的话，换个 out 目录页面就静默变成一张空白图（2026-12-07 真踩过）。
    vendor = Path(__file__).resolve().parent.parent / "vendor" / "cytoscape.min.js"
    if not vendor.is_file():
        raise ValueError(f"找不到图库文件（{vendor}）——产物页会是一张空白图，先修好再扫")
    shutil.copyfile(vendor, out_dir / "cytoscape.min.js")
    # 运行时透视（#9）：只解析用户给的 coverage（自己不跑测试）；节点三态标在图上。
    if coverage_path:
        cov = load_coverage(Path(coverage_path), repo)
        cov["available"] = True
    else:
        cov = {"available": False, "files": {},
               "why": "没提供 coverage 文件（--coverage）——「没跑过」判不了，不等于死码"}
    for n in all_nodes:
        rec = (cov.get("files") or {}).get(n["id"])
        n["runtime"] = "hit" if rec and rec.get("covered_lines", 0) > 0 else ("miss" if rec else "unknown")
    dead_all = (list(findings.get("orphans") or []) + list(findings.get("test_only") or [])
                + list(findings.get("script_only") or [])
                + [d["file"] for d in findings.get("transitive_dead") or []])
    cov["contradictions"] = [{"file": f, "static": ("orphan" if f in (findings.get("orphans") or [])
                                                    else "dead"), "runtime": "hit"}
                             for f in sorted(set(dead_all))
                             if ((cov.get("files") or {}).get(f) or {}).get("covered_lines", 0) > 0]
    findings["coverage"] = cov
    graph = {"repo": findings["repo"], "nodes": all_nodes, "edges": all_edges}
    (out_dir / "graph.json").write_text(json.dumps(graph, ensure_ascii=False, indent=1), encoding="utf-8")

    # 时间线 / 热点 / 修复单 / 信任面板：都要在渲染页面**之前**算好——页面里的 F 是这一刻的快照，
    # 也算进产出；晚了就只剩 findings.json 有、页面没有（两处不一致）。
    findings["hotspots"] = build_hotspots(findings, commits, history_window)
    findings["timeline"] = build_timeline(findings.get("diff"))
    _tk = build_tickets(findings, repo)
    (out_dir / "tickets.json").write_text(json.dumps(_tk, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "tickets.md").write_text(tickets_markdown(_tk, repo.name), encoding="utf-8")
    findings["_tickets"] = {"count": len(_tk["tickets"]), "file": "tickets.json"}
    findings["trust"] = build_trust(findings, goals, _tk)

    tpl = (Path(__file__).resolve().parent / "template.html").read_text(encoding="utf-8")
    stamp = json.dumps({"built": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "repo": str(repo)}, ensure_ascii=False)
    # **单次替换**：注入的内容自己可能带占位符（源码里就写着 __DATA__——本仓的 template.html 就是），
    # 链式 .replace 会把已经注入的 JSON 再替换一遍，把字符串截断成语法错误（2026-12-08 自审真踩过）。
    # 所有 JSON 占位符都必须过 _embed()：仓内原文可能带 </script>，不转义会提前闭合脚本。
    table = {
        "__DATA__": _embed(graph),
        "__FINDINGS__": _embed(findings),
        "__SRC__": _embed(search),
        # 目标验收：没有就注空对象，页面自己说"没有验收单 → 判不了"（降级不静默）
        "__GOALS__": _embed(goals) if goals else "{}",
        "__TITLE__": f"{repo.name} 代码沙盘",
        "__STAMP__": stamp,
    }
    html = re.sub(r"__DATA__|__FINDINGS__|__SRC__|__GOALS__|__TITLE__|__STAMP__",
                  lambda m: table[m.group(0)], tpl)
    (out_dir / f"{repo.name}-map.html").write_text(html, encoding="utf-8")
    # 语法门结果必须**落盘**：只活在内存里，报告和下一个 agent 就看不到"这次到底跑没跑门"（原则 47）。
    # 页面里嵌的 findings 不含 _gate（门检的就是这一页；加了它就成了"检的和发的不一致"）。
    findings["_gate"] = js_gate(out_dir / f"{repo.name}-map.html")
    # 语法门在页面渲染之后才跑（门检的就是那一页）；把结果补进 trust 再落盘，
    # 页面里的那一格显示"见 findings"——不假装它当时已经有值。
    if isinstance(findings.get("trust"), dict):
        findings["trust"].setdefault("checked", {})["gate"] = (findings["_gate"] or {}).get("status")
    (out_dir / "findings.json").write_text(json.dumps(findings, ensure_ascii=False, indent=1), encoding="utf-8")
    return findings

TICKET_SCHEMA = 1
# 单子的严重度顺序与健康摘要同源（红线 > 死码 > 重复 > 环 > 枢纽）；**不排跨 kind 总分**（规则 49）
TICKET_ORDER = ("redline", "dead", "script_only", "test_only", "clone", "cycle", "hub")


def _tk_refs(dead_refs, rel):
    """死码点名（谁还在提它的名字）——删之前必须看的那一行。"""
    got = dead_refs.get(rel) or {}
    items = got.get("items") or []
    if not items:
        return "没人点名"
    first = items[0]
    return (f"名字还出现在 {first.get('file')}:{first.get('line')}"
            f"（{first.get('kind')}）等 {got.get('count', len(items))} 处")


def _tk_clone_done(rate):
    if rate is None:
        return "共变率判不了（样本不足）：先确认各走各的或抽；抽完重扫，该簇消失且 diff.clones.grew == false"
    if rate >= 0.5:
        return "这是真重复：抽成公共件；重扫后该簇消失且 diff.clones.grew == false"
    return "共变率 <50%：长得像不等于重复，别硬抽；确认后重扫该簇不许再出现新的"


TRUST_SCHEMA = 1
TRUST_NEXT = 3             # 下一步最多列几张单（取舍可见，规则 18）


def build_trust(findings, goals, tickets):
    """信任面板（可观测性 v1）：回答"我能不能信这次体检"，不是再报一遍数字。

    四段固定：查了什么（checked）/ 没查什么（unknown，逐条给原因）/ 凭什么信（evidence，
    带取数时刻与只读证据）/ 下一步（next，直接取修复单前几张）。
    **没查什么必须点名**——"不知道哪里没查"正是 vibe coding 最缺的那种安全感。
    """
    rn = Path(findings.get("repo") or "").name
    caps = findings.get("capabilities") or []
    ran = [c for c in caps if c.get("status") == "ran"]
    unknown = []
    if findings.get("analyzer_off"):
        unknown.append({"kind": "eyes", "text": "独立眼线没跑（--no-analyze 显式关掉了）——类型/密钥/逻辑味道都没查"})
    for c in caps:
        if c.get("status") == "missing":
            unknown.append({"kind": "eye-missing", "text": f"{c.get('label')}：{c.get('detail')}"})
        elif c.get("status") == "installed" and c.get("key") != "logic.types":
            unknown.append({"kind": "eye-blocked", "text": f"{c.get('label')}：{c.get('detail')}"})
    cov = findings.get("coverage") or {}
    if not cov.get("available"):
        unknown.append({"kind": "coverage",
                        "text": "没给 coverage：动态入口未知——静态死码也可能是活代码（--coverage 可补）"})
    labels = findings.get("labels") or {}
    total_lab, labeled = labels.get("total") or 0, labels.get("labeled") or 0
    if labeled < total_lab:
        unknown.append({"kind": "labels",
                        "text": f"板块职责 {labeled}/{total_lab} 未标注——地图知道谁连谁，不知道它干嘛"})
    struct = (findings.get("rules") or {}).get("structural_cycles") or []
    if struct:
        unknown.append({"kind": "structural",
                        "text": f"{len(struct)} 条结构性环单列、不计待处理（口径：父子板块/组装根接线，不是真缠绕）"})
    tok = findings.get("clones_token") or []
    if tok:
        unknown.append({"kind": "token",
                        "text": f"{len(tok)} 簇 token 克隆只报数、不判该不该抽（默认不做建议）"})
    if goals:
        un = [i for i in goals.get("items") or [] if i.get("state") != "pass"]
        if un:
            head = "、".join(f"{i.get('id')}（{i.get('state')}）" for i in un[:2])
            unknown.append({"kind": "goals",
                            "text": f"承诺 {len(un)} 项没通过/判不了：{head}" + ("…" if len(un) > 2 else "")})
    else:
        unknown.append({"kind": "goals", "text": "没提供验收单（--goals）：承诺达成与这一格判不了，不是通过"})

    stats = findings.get("scan_stats") or {}
    nxt = [{"id": t["id"], "kind": t["kind"], "where": t["where"], "why": (t.get("why") or "")[:90]}
           for t in (tickets or {}).get("tickets", [])[:TRUST_NEXT]]
    if not nxt and (findings.get("capabilities") or []):
        miss = [c for c in caps if c.get("status") != "ran"]
        if miss:
            nxt = [{"id": f"tool:{c.get('tool')}", "kind": "tool", "where": c.get("tool"),
                    "why": f"装上就能补查：{c.get('label')}"} for c in miss[:TRUST_NEXT]]
    return {
        "schema_version": TRUST_SCHEMA,
        "headline": f"能看见一部分，另有 {len(unknown)} 处判不了",
        "checked": {
            "source_files": (findings.get("totals") or {}).get("source_files"),
            "modules": len(findings.get("modules") or []),
            "labels": {"labeled": labeled, "total": total_lab},
            "eyes_ran": len(ran), "eyes_total": len(caps),
            "coverage": bool(cov.get("available")),
            "gate": (findings.get("_gate") or {}).get("status"),
        },
        "unknown": unknown,
        "evidence": {
            "scanned_at": (findings.get("snapshot") or {}).get("scanned_at"),
            "repo_head": (findings.get("snapshot") or {}).get("repo_head"),
            "target_writes": stats.get("target_writes"),
            "files_fingerprinted": stats.get("files_fingerprinted"),
            "read_only_verified": stats.get("read_only_verified"),
            # 复算命令按仓名给，页面直接显示，读者能自己重算（规则 44）
            "recompute": [f"python src/vibe_lens.py --repo {rn} --no-analyze",
                          f"python eval/precision.py --repo {rn}"],
            "goals": (goals or {}).get("totals"),
        },
        "next": nxt,
    }



def build_tickets(findings, repo: Path):
    """findings → 修复单（docs/design/fix-tickets.md）。只消费既有判定，不新增判定、不写代码、不排总分。
    独立产物：out/<repo>/tickets.json + tickets.md；findings 里只留指针（count/file）。"""
    tickets, dead_refs = [], findings.get("dead_references") or {}
    rules = findings.get("rules") or {}
    for v in rules.get("violations") or []:
        tickets.append({
            "id": f"redline|{v.get('rule')}|{v.get('from_file')}->{v.get('to_file')}",
            "kind": "redline", "where": v.get("from_file") or "",
            "why": (f"红线「{v.get('rule')}」被踩：{v.get('from_file')} → {v.get('to_file')}"
                    f"（{v.get('why') or '规则库里的理由'}）"),
            "done": "改依赖方向，或把该方向写进规则库的 except 并给理由；重扫 rules.violations 为空且 verdict != violated",
            "evidence": {"rule": v.get("rule"), "from_file": v.get("from_file"), "to_file": v.get("to_file")},
        })
    for rel in findings.get("orphans") or []:
        tickets.append({
            "id": f"dead|{rel}", "kind": "dead", "where": rel,
            "why": f"零引用（没有任何文件 import 它）。{_tk_refs(dead_refs, rel)}",
            "done": "接上（重扫后不在 orphans）或删掉（files 里没有它）",
            "evidence": {"refs": (dead_refs.get(rel) or {}).get("items") or []},
        })
    for d in findings.get("transitive_dead") or []:
        rel = d.get("file")
        tickets.append({
            "id": f"dead|{rel}", "kind": "dead", "where": rel,
            "why": (f"传递死码：只被死文件 {', '.join(d.get('referenced_by') or [])} 引用。"
                    f"{_tk_refs(dead_refs, rel)}"),
            "done": "接上或删掉；重扫后不在 transitive_dead",
            "evidence": {"referenced_by": d.get("referenced_by") or [],
                         "refs": (dead_refs.get(rel) or {}).get("items") or []},
        })
    for rel in findings.get("script_only") or []:
        tickets.append({
            "id": f"dead|{rel}", "kind": "script_only", "where": rel,
            "why": (f"只有脚本（tool/ bin/ scripts/）在 import 它——脚本是活代码的弱证据，产品代码没人用。"
                    f"{_tk_refs(dead_refs, rel)}"),
            "done": "要么把它当库接进图（产品代码 import 它），要么把脚本当产品入口并认领；重扫后不在 script_only",
            "evidence": {"refs": (dead_refs.get(rel) or {}).get("items") or []},
        })
    for rel in findings.get("test_only") or []:
        tickets.append({
            "id": f"dead|{rel}", "kind": "test_only", "where": rel,
            "why": f"只被测试引用——可能是规格的机器可读副本，也可能是真死码。{_tk_refs(dead_refs, rel)}",
            "done": ("确认是规格副本 → 在 eval/labels 标「判不了」并写理由；否则删掉或接上；"
                     "重扫后不在 test_only"),
            "evidence": {"refs": (dead_refs.get(rel) or {}).get("items") or []},
        })
    for c in findings.get("clones_human") or []:
        members = c.get("members") or []
        rate = ((c.get("co_change") or {}).get("rate"))
        where = " ↔ ".join(f"{m.get('file', '')}:{m.get('start', '?')}" for m in members[:3])
        tickets.append({
            "id": f"clone|{c.get('id')}", "kind": "clone", "where": where,
            "why": (f"{c.get('span')} 行逐字近乎相同（{len(members)} 处）；"
                    f"共变率 {'判不了' if rate is None else f'{round(rate * 100)}%'}"
                    f"（{((c.get('co_change') or {}).get('commits_together'))}"
                    f"/{((c.get('co_change') or {}).get('commits_touching'))} 次一起改）"),
            "done": _tk_clone_done(rate),
            "evidence": {"clone_id": c.get("id"), "span": c.get("span"),
                         "members": [{"file": m.get("file"), "start": m.get("start"), "end": m.get("end")}
                                     for m in members],
                         "co_change": c.get("co_change")},
        })
    for s in findings.get("signals") or []:
        kind = str(s.get("kind") or "")
        if s.get("acked") or s.get("structural") or not kind.startswith("cycle"):
            continue
        pair = s.get("pair") or []
        cands = s.get("cut_candidates") or []
        cut = "；".join(f"{c.get('direction')}（断 {c.get('edges_removed')} 条）" for c in cands[:2])
        tickets.append({
            "id": f"cycle|{kind}|{'|'.join(sorted(pair))}", "kind": "cycle",
            "where": " ↔ ".join(pair),
            "why": f"{s.get('relation') or kind}：{len(pair)} 个成员互相 import。最小断点：{cut or '（没算）'}",
            "done": "按上面的方向断边；重扫后该环不在 signals（不是把规则放宽）",
            "evidence": {"pair": pair, "relation": s.get("relation"), "cut_candidates": cands},
        })
    for s in findings.get("signals") or []:
        if s.get("kind") != "hub" or s.get("acked"):
            continue
        rel = s.get("file")
        tickets.append({
            "id": f"hub|{rel}", "kind": "hub", "where": rel,
            "why": f"扇入 {s.get('fan_in')}（≥ 阈值）：被很多地方依赖的公共入口",
            "done": "认领（--set-rule \"ack-hub: 文件 = 凭什么\"，带署名），或拆到扇入 < 阈值；重扫后该条 acked=true",
            "evidence": {"fan_in": s.get("fan_in")},
        })
    order = {k: i for i, k in enumerate(TICKET_ORDER)}
    tickets.sort(key=lambda t: (order.get(t["kind"], 99), t["id"]))
    # 运行时透视（#9）：静态死码但运行跑过 = 动态入口，单子要拦一手"别急着删"
    covered = {c["file"] for c in (findings.get("coverage") or {}).get("contradictions") or []}
    for t in tickets:
        if t["kind"] in ("dead", "script_only", "test_only") and t["where"] in covered:
            t["why"] += "；但运行时跑过（动态入口）"
            t["done"] = ("运行时跑过：先确认测试真的在用它（反射/路由/字符串入口），再决定保留或接上；"
                         "别直接删——删了会静默坏一条链路")
    return {"schema_version": TICKET_SCHEMA, "repo": findings.get("repo"),
            "snapshot": findings.get("snapshot"), "tickets": tickets}


def tickets_markdown(doc, repo_name=""):
    """给人读的同一份单子：一张单一段，三段话（为什么 / 改哪 / 怎么算完）。"""
    ts = doc.get("tickets") or []
    snap = doc.get("snapshot") or {}
    lines = [f"# 修复单 · {repo_name or doc.get('repo') or ''}",
             f"",
             f"{len(ts)} 张（{snap.get('scanned_at') or '未知时刻'} 扫描；"
             f"HEAD {str(snap.get('repo_head') or '未记录')[:8]}）。"
             f"它只是**处方**：判定在 findings.json，动手归你/agent。", ""]
    if not ts:
        lines.append("这个仓没有要修的东西（零张单）。")
        return "\n".join(lines) + "\n"
    for i, t in enumerate(ts, 1):
        lines += [f"## {i:02d} · {t['kind']} · `{t['id']}`", "",
                  f"- **在哪**：`{t['where']}`",
                  f"- **为什么**：{t['why']}",
                  f"- **怎么算完**：{t['done']}", ""]
    return "\n".join(lines)



    """调用参数不合法（缺必填 / 工具名不认识）——按 MCP 的 -32602 回，不静默。"""


class _McpParamError(Exception):
    """调用参数不合法（缺必填 / 工具名不认识）——按 MCP 的 -32602 回，不静默。"""


MCP_PROTOCOL = "2024-11-05"


def _mcp_tools():
    """机器接口的工具面：三个入口，全只读。参数是显式 schema（语义字段不给默认值，规则 7）。"""
    repo = {"type": "string", "description": "目标仓路径（只读扫一遍，不写它）"}
    return [
        {"name": "vibe_lens_health",
         "description": "整个仓的体检摘要：源文件数、死码/重复/结构三组数字、最该看的点、眼线能力状态。",
         "inputSchema": {"type": "object", "properties": {"repo": repo},
                         "required": ["repo"], "additionalProperties": False}},
        {"name": "vibe_lens_trace",
         "description": "功能反查：关键词 → 命中文件 + 谁依赖它们 + 受影响的测试（只读）。",
         "inputSchema": {"type": "object", "properties": {
             "repo": repo, "keyword": {"type": "string", "description": "功能关键词，如 收藏 / play"}},
             "required": ["repo", "keyword"], "additionalProperties": False}},
        {"name": "vibe_lens_diff",
         "description": "和上一次的 findings.json 比：身份级差异 + 本次改动体检（碰了哪些枢纽 / 新长死码 / 红线）。",
         "inputSchema": {"type": "object", "properties": {
             "repo": repo, "prev": {"type": "string", "description": "上次 findings.json 的路径"}},
             "required": ["repo", "prev"], "additionalProperties": False}},
    ]


def _mcp_scan(repo_arg, prev=None):
    """在临时目录里扫一遍，读完就删——机器接口不落产物、不碰目标仓。
    扫描器自己的 print 全部改道 stderr：stdout 只许出协议消息，混一个字节就废掉整个通道。"""
    repo = Path(repo_arg)
    if not repo.is_dir():
        raise _McpParamError(f"仓库不存在：{repo}")
    out = Path(tempfile.mkdtemp(prefix="vibe_mcp_"))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            got = scan(repo, out, analyze=False, diff_path=(Path(prev) if prev else None))
    finally:
        shutil.rmtree(out, ignore_errors=True)
    return got


def _mcp_health(args):
    f = _mcp_scan(args["repo"])
    return {"repo": f["repo"], "snapshot": f["snapshot"], "languages": f["languages"],
            "totals": f["totals"], "health": f["health"],
            "capabilities": [{"key": c["key"], "label": c["label"], "status": c["status"],
                              "detail": c["detail"]} for c in f["capabilities"]]}


def _mcp_trace(args):
    repo = Path(args["repo"])
    if not repo.is_dir():
        raise _McpParamError(f"仓库不存在：{repo}")
    with contextlib.redirect_stdout(io.StringIO()):
        got = trace_query(repo, args["keyword"])
    return {"repo": str(repo), "keyword": args["keyword"], **got}


def _mcp_diff(args):
    f = _mcp_scan(args["repo"], prev=args["prev"])
    d = f.get("diff") or {}
    return {"repo": f["repo"], "snapshot": f["snapshot"],
            "previous": {k: (d.get("previous") or {}).get(k) for k in ("scanned_at", "repo_head")},
            "verdict": d.get("verdict"), "same_tree": d.get("same_tree"),
            "story": d.get("story"), "totals": d.get("totals"), "audit": d.get("audit"),
            "clones": d.get("clones"), "dead": d.get("dead"), "cycles": d.get("cycles"),
            "hubs": d.get("hubs"), "violations": d.get("violations")}


_MCP_HANDLERS = {"vibe_lens_health": _mcp_health, "vibe_lens_trace": _mcp_trace,
                 "vibe_lens_diff": _mcp_diff}
_MCP_REQUIRED = {"vibe_lens_health": ("repo",), "vibe_lens_trace": ("repo", "keyword"),
                 "vibe_lens_diff": ("repo", "prev")}


def _mcp_call(params):
    name = params.get("name")
    if name not in _MCP_HANDLERS:
        raise _McpParamError(f"没有这个工具：{name}（可用：{', '.join(sorted(_MCP_HANDLERS))}）")
    args = params.get("arguments") or {}
    if not isinstance(args, dict):
        raise _McpParamError("arguments 必须是对象")
    missing = [k for k in _MCP_REQUIRED[name] if not args.get(k)]
    if missing:
        raise _McpParamError(f"{name} 缺必填参数：{', '.join(missing)}——工具不替调用方猜")
    try:
        payload = _MCP_HANDLERS[name](args)
    except _McpParamError:
        raise
    except Exception as e:                     # 工具执行失败：isError，不是把异常崩给客户端
        return {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
            "isError": False}


def _mcp_send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def mcp_serve():
    """MCP over stdio：一行一个 JSON-RPC 消息。只读、本地、不联网（设计稿 machine-interface.md）。
    stdout 是协议通道——任何调试输出都必须改道 stderr，否则客户端会读到半行 JSON。"""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            _mcp_send({"jsonrpc": "2.0", "id": None,
                       "error": {"code": -32700, "message": "JSON 解析失败"}})
            continue
        mid, method = msg.get("id"), msg.get("method")
        if method is None or mid is None:
            continue                            # 响应消息 / 通知：都不需要回
        try:
            if method == "initialize":
                res = {"protocolVersion": MCP_PROTOCOL, "capabilities": {"tools": {}},
                       "serverInfo": {"name": "vibe-lens", "version": VERSION}}
            elif method == "ping":
                res = {}
            elif method == "tools/list":
                res = {"tools": _mcp_tools()}
            elif method == "tools/call":
                res = _mcp_call(msg.get("params") or {})
            else:
                _mcp_send({"jsonrpc": "2.0", "id": mid,
                           "error": {"code": -32601, "message": f"不认识的方法：{method}"}})
                continue
            _mcp_send({"jsonrpc": "2.0", "id": mid, "result": res})
        except _McpParamError as e:
            _mcp_send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": str(e)}})
        except Exception as e:
            _mcp_send({"jsonrpc": "2.0", "id": mid,
                       "error": {"code": -32603, "message": f"服务器内部错误：{type(e).__name__}: {e}"}})


# ===== 目标验收（goals）：判"承诺"，不判"代码" =====
# 和 findings 是两把不同的尺子：findings 回答"代码烂没烂"（本工具自己算），
# goals 回答"当初说的事做到没有"（本工具不算，只判别人交上来的证据）。
# 三条硬边界：① 不调用模型（判定必须可复算）；② 默认不执行命令（--goals-run 才跑）；
# ③ 证据不新鲜就不判——旧代码上取的数字不能当这一代的结论。
GOALS_SCHEMA_VERSION = 1
GOAL_STATES = ("pass", "fail", "unmeasured")
GOAL_COMMAND_TIMEOUT = 600          # 秒：命令类判据的默认上限（超时 = 判不了，不是失败）
GOALS_DIR = Path(__file__).resolve().parent.parent / "goals"   # 验收单是知识文件，住 vibe-lens 自己家
GOAL_OPS = {
    ">=": lambda a, b: a >= b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    "<": lambda a, b: a < b,
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
}


def default_goals_path(repo: Path) -> Path:
    return GOALS_DIR / f"{repo.name}.json"


def _json_path_get(obj, path: str):
    """取 `$.a.b[2].c` 这种路径。形状不对/取不到都算"判不了"，不猜默认值（规则 7）。"""
    if not isinstance(path, str) or not path.startswith("$."):
        raise ValueError(f"指标路径要写成 $.a.b 的形式，收到：{path!r}")
    cur = obj
    for part in path[2:].split("."):
        name, _, idx = part.partition("[")
        if name:
            if not isinstance(cur, dict) or name not in cur:
                return None
            cur = cur[name]
        if idx:
            if not idx.endswith("]"):
                raise ValueError(f"指标路径的序号要写成 [n]：{part!r}")
            try:
                i = int(idx[:-1])
            except ValueError:
                raise ValueError(f"指标路径的序号不是整数：{part!r}")
            if not isinstance(cur, list) or not (-len(cur) <= i < len(cur)):
                return None
            cur = cur[i]
    return cur


def load_goals(path: Path, repo_name: str = None):
    """读验收单。形状不对 / 属于别的仓，都直接抛——拷来的验收单不许静默套过来。"""
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"验收单不存在: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ValueError(f"验收单不是合法 JSON（{path}）：{e}")
    if data.get("schema_version") != GOALS_SCHEMA_VERSION:
        raise ValueError(f"验收单口径不认识（schema_version={data.get('schema_version')!r}，"
                         f"本工具认 {GOALS_SCHEMA_VERSION}）：{path}")
    if repo_name and data.get("repo") not in (None, repo_name):
        raise ValueError(f"验收单属于另一个仓（{data.get('repo')!r} ≠ {repo_name!r}）：{path}")
    goals = data.get("goals")
    if not isinstance(goals, list) or not goals:
        raise ValueError(f"验收单里没有 goals：{path}")
    seen = set()
    for i, g in enumerate(goals):
        where = f"第 {i + 1} 条"
        if not isinstance(g, dict):
            raise ValueError(f"{where}不是对象：{g!r}")
        gid = g.get("id")
        if not gid or not isinstance(gid, str):
            raise ValueError(f"{where}缺 id")
        if gid in seen:
            raise ValueError(f"验收单里 id 重复：{gid}（一条判断一个 id）")
        seen.add(gid)
        if not g.get("goal"):
            raise ValueError(f"{where}（{gid}）缺 goal 一句话")
        kind = g.get("kind")
        if kind not in ("artifact", "command", "manual"):
            raise ValueError(f"{where}（{gid}）kind 只能是 artifact / command / manual，收到：{kind!r}")
        if kind == "manual" and not g.get("question"):
            raise ValueError(f"{gid} 是 manual 类，必须给 question（要人回答什么）")
        if kind == "artifact":
            if not g.get("evidence"):
                raise ValueError(f"{gid} 是 artifact 类，必须给 evidence（证据文件，仓内相对路径）")
            m = g.get("metric")
            if not isinstance(m, dict):
                raise ValueError(f"{gid} 是 artifact 类，必须给 metric")
            if m.get("op") not in GOAL_OPS:
                raise ValueError(f"{gid} 的比较符不认识：{m.get('op')!r}（认 {', '.join(GOAL_OPS)}）")
            if not isinstance(m.get("value"), (int, float)):
                raise ValueError(f"{gid} 的 metric.value 必须是数字")
            if "denominator" in m and not (isinstance(m["denominator"], int) and m["denominator"] > 0):
                raise ValueError(f"{gid} 的 denominator 必须是正整数")
        elif kind == "command":
            if not g.get("cmd"):
                raise ValueError(f"{gid} 是 command 类，必须给 cmd（登记过的命令，不跑任意 shell）")
    return data


def _goal_head_commit(repo: Path):
    """目标仓 HEAD 的 (sha, 提交时间)；不是 git 仓就返回 (None, None)——判不了就如实说。"""
    try:
        sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, timeout=15, encoding="utf-8",
                             errors="replace")
        if sha.returncode != 0:
            return None, None
        ts = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%ct"],
                            capture_output=True, text=True, timeout=15, encoding="utf-8",
                            errors="replace")
        if ts.returncode != 0 or not ts.stdout.strip().isdigit():
            return sha.stdout.strip(), None
        return sha.stdout.strip(), datetime.datetime.fromtimestamp(int(ts.stdout.strip()))
    except (OSError, subprocess.SubprocessError):
        return None, None


def _goal_eval_artifact(g, repo: Path, head_time):
    """artifact 类：只读一份已有的证据，不跑任何东西。"""
    issues = []
    ev_rel = g["evidence"]
    ev = (repo / ev_rel).resolve()
    if not ev.is_relative_to(repo.resolve()):
        issues.append({"kind": "evidence_outside_repo", "detail": f"证据不在仓内: {ev_rel}"})
        return "unmeasured", issues, None
    if not ev.is_file():
        issues.append({"kind": "missing_evidence", "detail": f"证据不存在: {ev_rel}"})
        return "unmeasured", issues, None
    try:
        doc = json.loads(ev.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        issues.append({"kind": "bad_evidence", "detail": f"证据不是合法 JSON: {type(e).__name__}"})
        return "unmeasured", issues, None
    ev_at = datetime.datetime.fromtimestamp(ev.stat().st_mtime)
    read = {"evidence_at": ev_at.isoformat(timespec="seconds")}
    if head_time and ev_at < head_time:
        issues.append({"kind": "stale_evidence",
                       "detail": f"证据早于 HEAD 提交：{ev_at:%Y-%m-%d %H:%M} < {head_time:%Y-%m-%d %H:%M}"})
    m = g["metric"]
    got = _json_path_get(doc, m["path"])
    read["value"] = got
    read["path"] = m["path"]
    if got is None:
        issues.append({"kind": "metric_missing", "detail": f"证据里取不到 {m['path']}"})
        return "unmeasured", issues, read
    if not isinstance(got, (int, float)):
        issues.append({"kind": "metric_not_number", "detail": f"{m['path']} 不是数字：{got!r}"})
        return "unmeasured", issues, read
    if "denominator" in m:
        read["denominator_declared"] = m["denominator"]
        if m.get("denominator_path"):
            got_den = _json_path_get(doc, m["denominator_path"])
            read["denominator_evidence"] = got_den
            if got_den is not None and got_den != m["denominator"]:
                issues.append({"kind": "denominator_drift",
                               "detail": f"分母变了：声明 {m['denominator']}，证据 {got_den}——两个口径不许硬比"})
    if any(i["kind"] in ("stale_evidence", "denominator_drift") for i in issues):
        # 数字也许对，但口径/时效对不上：这时候下"通过"或"失败"都是在骗人
        return "unmeasured", issues, read
    return ("pass" if GOAL_OPS[m["op"]](got, m["value"]) else "fail"), issues, read


def _goal_run_command(cmd: str, repo: Path, timeout: int):
    argv = shlex.split(cmd, posix=(os.name != "nt"))
    try:
        p = subprocess.run(argv, cwd=str(repo), capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except FileNotFoundError as e:
        return None, f"命令不存在（{e}）"
    except subprocess.TimeoutExpired:
        return "timeout", f"超时 {timeout}s"


def evaluate_goals(doc, repo: Path, run_commands: bool = False):
    """按验收单逐条判三态。命令类默认不跑（--goals-run 才跑），跑了就按退出码判。"""
    repo = Path(repo).resolve()
    head_sha, head_time = _goal_head_commit(repo)
    started = datetime.datetime.now()
    cache = {}          # 同一条命令只跑一次（一个判断一个动作，规则 39）
    commands_run = 0
    items = []
    for g in doc["goals"]:
        kind = g["kind"]
        issues, read = [], None
        if kind == "manual":
            # 人的判断也是判据的一种；机器只能如实说"这一格等你自己画钩"，不许替人画
            state, issues = "unmeasured", [{"kind": "needs_human", "detail": g["question"]}]
        elif kind == "artifact":
            state, issues, read = _goal_eval_artifact(g, repo, head_time)
        else:
            cmd = g["cmd"]
            if not run_commands:
                state, issues = "unmeasured", [{"kind": "not_run",
                                                "detail": f"未执行（要 --goals-run 才跑）：{cmd}"}]
            else:
                if cmd not in cache:
                    timeout = g.get("timeout") or GOAL_COMMAND_TIMEOUT
                    cache[cmd] = _goal_run_command(cmd, repo, timeout)
                    commands_run += 1
                code, tail = cache[cmd]
                if code == "timeout":
                    state, issues = "unmeasured", [{"kind": "timeout", "detail": tail}]
                elif code is None:
                    state, issues = "unmeasured", [{"kind": "missing_command", "detail": tail}]
                elif code == 0:
                    state = "pass"
                else:
                    state = "fail"
                    issues = [{"kind": "nonzero_exit", "detail": f"退出码 {code}",
                               "tail": tail.strip().splitlines()[-3:]}]
                read = {"cmd": cmd, "exit": code}
        item = {"id": g["id"], "goal": g["goal"], "kind": kind, "state": state,
                "issues": issues, "read": read, "blocker": g.get("blocker")}
        items.append(item)
    totals = {s: sum(1 for i in items if i["state"] == s) for s in GOAL_STATES}
    return {
        "schema_version": GOALS_SCHEMA_VERSION,
        "snapshot": {"commit": head_sha,
                     "commit_time": head_time.isoformat(timespec="seconds") if head_time else None,
                     "evaluated_at": started.isoformat(timespec="seconds")},
        "run_commands": bool(run_commands),
        "commands_run": commands_run,
        "frozen_at": doc.get("frozen_at"),
        "totals": totals,
        "items": items,
    }


def print_goals(res, goals_path=None):
    t = res["totals"]
    print(f"验收单{'：' + str(goals_path) if goals_path else ''}"
          f"（{len(res['items'])} 条；PASS {t['pass']} / FAIL {t['fail']} / 判不了 {t['unmeasured']}）")
    for i in res["items"]:
        mark = {"pass": "PASS", "fail": "FAIL", "unmeasured": "判不了"}[i["state"]]
        extra = ""
        if i["state"] != "pass" and i["issues"]:
            extra = " — " + "；".join(x["detail"] for x in i["issues"][:2])
        blocker = f"（等外因：{i['blocker']}）" if i.get("blocker") and i["state"] != "pass" else ""
        print(f"  · [{mark}] {i['id']} {i['goal']}{extra}{blocker}")
    if not res["run_commands"]:
        print("  提示：命令类判据未执行（加 --goals-run 才跑）；证据类只判「新不新鲜、口径对不对」。")
    return res


GOAL_STATE_LABEL = {"pass": "通过", "fail": "失败", "unmeasured": "判不了"}
# 两次对账的桶（顺序 = 讲人话的顺序：先坏消息，后好消息；规则 49 只防退化）
GOAL_DIFF_ORDER = ("worsened", "unverifiable", "still_bad", "fixed", "still_unmeasured", "stable_pass")
GOAL_BUCKET_LABEL = {"worsened": "恶化", "unverifiable": "失去结论", "still_bad": "仍然失败",
                     "fixed": "修复", "still_unmeasured": "仍然判不了", "stable_pass": "一直通过"}
# 状态迁移 → 桶：判断"这次算好还是坏"只在这张表里（定义单点）
# 特别注意 ("pass","unmeasured")：从有结论变成没结论是**退化**，不是"没变化"——
# 这正是"证据过期了但没人发现"最容易被当成好消息的地方。
_GOAL_TRANSITIONS = {
    ("pass", "pass"): "stable_pass",
    ("pass", "fail"): "worsened",
    ("pass", "unmeasured"): "unverifiable",
    ("fail", "pass"): "fixed",
    ("fail", "fail"): "still_bad",
    ("fail", "unmeasured"): "unverifiable",
    ("unmeasured", "pass"): "fixed",
    ("unmeasured", "fail"): "worsened",
    ("unmeasured", "unmeasured"): "still_unmeasured",
}


def diff_goals(prev, cur):
    """两份 goals.json 按 id 对账：哪条变好、变坏、失去结论，以及目标本身变没变。
    口径不同的产物直接拒比（两个不同尺子量出来的数不许硬比，规则 44）。"""
    if not isinstance(prev, dict) or not isinstance(cur, dict):
        raise ValueError("对账要两份 goals.json（旧的 + 新的）")
    for what, doc in (("旧", prev), ("新", cur)):
        if doc.get("schema_version") != GOALS_SCHEMA_VERSION:
            raise ValueError(f"{what}产物的口径不认识（schema_version={doc.get('schema_version')!r}）；"
                             f"本工具只比同口径的两份")
    if prev.get("repo") != cur.get("repo"):
        raise ValueError(f"两份产物不是同一个仓（{prev.get('repo')!r} ≠ {cur.get('repo')!r}），不许硬比")
    prev_items = prev.get("items") or []
    cur_items = cur.get("items") or []
    prev_by = {i["id"]: i for i in prev_items}
    cur_by = {i["id"]: i for i in cur_items}
    if len(prev_by) != len(prev_items) or len(cur_by) != len(cur_items):
        raise ValueError("产物里有重复的 id——一份验收单里一条判断只该有一个 id")
    items = []
    for gid, c in cur_by.items():
        p = prev_by.get(gid)
        if p is None:
            continue
        key = (p.get("state"), c.get("state"))
        bucket = _GOAL_TRANSITIONS.get(key)
        if bucket is None:
            raise ValueError(f"{gid} 的状态不认识：{key!r}（只认 pass/fail/unmeasured）")
        items.append({"id": gid, "goal": c.get("goal"), "from": key[0], "to": key[1], "bucket": bucket})
    counts = {b: sum(1 for i in items if i["bucket"] == b) for b in GOAL_DIFF_ORDER}
    added = [gid for gid in cur_by if gid not in prev_by]
    removed = [gid for gid in prev_by if gid not in cur_by]
    # 对账（规则 51）：每条 id 恰好进一个桶或一类目标变更，差一个就是丢样本
    if len(items) + len(added) + len(removed) != len(set(prev_by) | set(cur_by)):
        raise ValueError("对账不齐：条数对不上（丢样本或重复计数），这份对比不能用")
    prev_commit = (prev.get("snapshot") or {}).get("commit")
    cur_commit = (cur.get("snapshot") or {}).get("commit")
    return {
        "schema_version": GOALS_SCHEMA_VERSION,
        "prev": {"commit": prev_commit, "evaluated_at": (prev.get("snapshot") or {}).get("evaluated_at")},
        "cur": {"commit": cur_commit, "evaluated_at": (cur.get("snapshot") or {}).get("evaluated_at")},
        "same_commit": bool(prev_commit) and prev_commit == cur_commit,
        "counts": counts,
        "items": items,
        "goal_changes": {"added": added, "removed": removed},
    }


def print_goals_diff(dif):
    c = dif["counts"]
    head = " / ".join(f"{GOAL_BUCKET_LABEL[b]} {c[b]}" for b in GOAL_DIFF_ORDER if c[b])
    print(f"目标对账：{head or '没有可比的变化'}" + ("（同一棵树重扫）" if dif["same_commit"] else ""))
    for i in dif["items"]:
        if i["bucket"] in ("stable_pass", "still_unmeasured", "still_bad"):
            continue        # 没动静的只进计数，不逐条刷屏（取舍可见：计数就是全量）
        print(f"  · {GOAL_BUCKET_LABEL[i['bucket']]} {i['id']}："
              f"{GOAL_STATE_LABEL[i['from']]} → {GOAL_STATE_LABEL[i['to']]}")
    ch = dif["goal_changes"]
    if ch["added"] or ch["removed"]:
        # 目标本身变了，不是项目变好——必须和人有关（验收单是承诺，改承诺要走人的修订）
        print(f"  目标变更：新增 {len(ch['added'])} 条 / 移除 {len(ch['removed'])} 条"
              f"——这是目标本身变了，不算进展")
        for gid in ch["added"][:5]:
            print(f"    + {gid}")
        for gid in ch["removed"][:5]:
            print(f"    - {gid}")


def main():
    ap = argparse.ArgumentParser(description="vibe-lens 代码体检")
    # --version 放在 --repo 之前：argparse 遇到它就立刻打印并退出，所以单独问版本不用给 --repo
    ap.add_argument("--version", action="version", version=f"vibe-lens {VERSION}",
                    help="打印版本号（与 CHANGELOG 顶部同一个数）")
    ap.add_argument("--repo", default=None, help="目标仓库路径（只读；--mcp 模式下由工具参数给）")
    ap.add_argument("--mcp", action="store_true",
                    help="以 MCP 服务器身份跑在 stdin/stdout 上（机器接口：health / trace / diff；只读本地）")
    ap.add_argument("--no-analyze", action="store_true", help="跳过独立眼线（analyzer / tsc / semgrep / gitleaks）")
    ap.add_argument("--semgrep-config", default=None, metavar="PATH",
                    help="semgrep 的规则文件或目录（本工具不联网拉规则；不给就报「缺规则配置」）")
    ap.add_argument("--eyes-net", action="store_true",
                    help="允许需要联网的眼线（npm audit 查 registry）跑；默认不替你联网")
    ap.add_argument("--token-ignore", default=None, metavar="PATH",
                    help="token 克隆的白名单（默认 labels/token-clone-ignore.json；每条要带理由与署名）")
    ap.add_argument("--coverage", default=None, metavar="PATH",
                    help="用户跑完测试给的 coverage（lcov 或 coverage.py XML）；本工具自己不跑测试")
    ap.add_argument("--goals", default=None, metavar="PATH",
                    help="目标验收单（默认 goals/<仓库名>.json）：判「当初说的事做到没有」，与 findings 分开")
    ap.add_argument("--goals-run", action="store_true",
                    help="允许执行验收单里的命令类判据（默认只判证据，不跑任何命令）")
    ap.add_argument("--goals-diff", default=None, metavar="旧goals.json",
                    help="和上一次的 goals.json 对账：哪条恶化/修复/失去结论，以及目标本身有没有变")
    ap.add_argument("--out", default=None, help="产物目录（默认 out/<仓库名>/）")
    ap.add_argument("--labels", default=None, help="标注库文件（默认 labels/<仓库名>.json）")
    ap.add_argument("--set-label", action="append", default=[], metavar="板块=职责",
                    help="写入/更新一条板块职责标注（可重复；只写 vibe-lens 自己的标注库）")
    ap.add_argument("--label-by", default="cli",
                    help="标注留名：谁敲的这条命令（写进标注库的 by 字段，默认 cli）")
    ap.add_argument("--rules", default=None, help="规则库文件（默认 rules/<仓库名>.json）")
    ap.add_argument("--set-rule", action="append", default=[], metavar="规则",
                    help="写入/更新一条架构规则，如 「deny: A -> B = 为什么」（可重复；只写 vibe-lens 自己的规则库）")
    ap.add_argument("--rule-by", default="cli", help="规则留名：谁定的这条红线（写进 by 字段）")
    ap.add_argument("--trace", default=None, metavar="关键词",
                    help="功能反查：关键词 → 命中文件 + 谁依赖它们 + 受影响的测试（只读，不写产物）")
    ap.add_argument("--trace-json", action="store_true",
                    help="反查结果按 JSON 打到标准输出（给机器读，含完整名单）")
    ap.add_argument("--diff", default=None, metavar="旧findings.json",
                    help="和上一次的 findings.json 比：按身份给「已解决 / 新增 / 恶化」（不写目标仓）")
    ap.add_argument("--history-window", type=int, default=HISTORY_WINDOW, metavar="N",
                    help=f"共变率看最近多少个提交（默认 {HISTORY_WINDOW}；0 = 不算）")
    args = ap.parse_args()

    if args.mcp:
        mcp_serve()
        return
    if not args.repo:
        ap.error("--repo 是必填的（只有 --mcp 模式由工具参数给）")

    # 先 resolve：`--repo .` 时 Path(".").name 是空串，产物会掉进 out/ 根上（真踩过）。
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        sys.exit(f"仓库不存在: {repo}")
    if args.trace_json and args.trace is None:
        sys.exit("--trace-json 要跟 --trace <关键词> 一起用（它只是换个输出格式）")
    if args.trace is not None and (args.set_label or args.set_rule):
        sys.exit("--trace 是只读查询，--set-label / --set-rule 是写知识：一次只做一件（别让写操作藏在查询后面）")
    if args.trace is not None:
        # 反查是查询，不是扫描：只读 import 图，不写任何产物，也不跑克隆/analyze
        try:
            tr = trace_query(repo, args.trace)
        except ValueError as e:      # 与本文件其它错误一致：走 sys.exit 说人话，不甩 traceback
            sys.exit(str(e))
        if args.trace_json:
            print(json.dumps(tr, ensure_ascii=False, indent=1))
        else:
            print_trace(tr)
        return
    labels_path = Path(args.labels) if args.labels else default_labels_path(repo.resolve())
    rules_path = Path(args.rules) if args.rules else default_rules_path(repo.resolve())
    goals_path = Path(args.goals) if args.goals else default_goals_path(repo.resolve())
    out_dir = Path(args.out) if args.out else Path(__file__).resolve().parent.parent / "out" / repo.name
    # 先校验再写：四类写入面都不许落在目标仓里（评审判定：先写后校验 = 281 字节真的写进了病人）
    try:
        guard_paths(repo, out_dir=out_dir, labels_path=labels_path, rules_path=rules_path,
                    goals_path=goals_path)
    except ValueError as e:
        sys.exit(str(e))
    if args.set_label:
        items = {}
        for raw in args.set_label:
            mod, sep, text = raw.partition("=")
            if not sep or not mod.strip() or not text.strip():
                sys.exit(f"--set-label 要写成 「板块=一句话职责」，收到：{raw!r}")
            items[mod.strip()] = text.strip()
        written = set_labels(labels_path, repo, items, by=args.label_by)
        print(f"标注已写入 {labels_path}（共 {len(written['labels'])} 条）")
    if args.set_rule:
        data = None
        for raw in args.set_rule:
            try:
                data = set_rule(rules_path, repo, raw, by=args.rule_by)
            except ValueError as e:
                sys.exit(str(e))
        print(f"规则已写入 {rules_path}（{len(data['deny'])} 条红线 / {len(data['acks'])} 条认领）")
    # 目标验收先算：面板要把同一份判定画进页面（页面只渲染，不另算一遍；规则 39）
    gres = None
    if args.goals or goals_path.is_file():
        try:
            gdoc = load_goals(goals_path, repo_name=repo.name)
            gres = evaluate_goals(gdoc, repo, run_commands=args.goals_run)
            if args.goals_diff:
                prev_path = Path(args.goals_diff)
                if not prev_path.is_file():
                    raise ValueError(f"用来对账的旧产物不存在: {prev_path}")
                try:
                    prev_doc = json.loads(prev_path.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError) as e:
                    raise ValueError(f"旧产物不是合法 JSON（{prev_path}）：{e}")
                gres["diff"] = diff_goals(prev_doc, gres)
        except ValueError as e:
            sys.exit(str(e))
    try:
        f = scan(repo, out_dir, analyze=not args.no_analyze, labels_path=labels_path,
                 rules_path=rules_path, diff_path=Path(args.diff) if args.diff else None,
                 history_window=args.history_window,
                 semgrep_config=Path(args.semgrep_config) if args.semgrep_config else None,
                 eyes_net=args.eyes_net,
                 token_ignore_path=Path(args.token_ignore) if args.token_ignore else None,
                 coverage_path=Path(args.coverage) if args.coverage else None,
                 goals=gres)
    except ValueError as e:
        # 坏规则文件 / 坏 JSON / 规则库属于别的仓 / 旧产物口径不符：都给一句人话，不甩 traceback
        sys.exit(str(e))

    t = f["totals"]
    print(f"源文件 {t['source_files']}（{', '.join(f['languages']) or '无'}）"
          f" | main 可达 {t['reachable_from_main']} | 独立脚本 {t['standalone_scripts']}")
    print(f"孤儿(零引用) {t['orphans']} | 传递死码 {t['transitive_dead']} | "
          f"仅脚本引用 {t.get('script_only', 0)} | 仅测试引用 {t['test_only']}")
    _refs = {k: v for k, v in (f.get("dead_references") or {}).items() if v.get("count")}
    if _refs:
        print(f"  死码点名 {len(_refs)} 个（名字还活在别处，删之前先看）：")
        for _k, _v in list(_refs.items())[:3]:
            _first = (_v.get("items") or [{}])[0]
            print(f'    · {_k}：{_v["count"]} 处，如 {_first.get("file")}:{_first.get("line")}'
                  + (f'（测试「{_first["test_name"]}」）' if _first.get("test_name") else ""))
    print(f"人工克隆簇 {len(f['clones_human'])} | 生成物克隆簇 {f['clones_generated_count']}(不计)"
          f" | 生成物文件 {len(f['generated_files'])} 个（单列，仍计入上面的总数）")
    h = f["history"]
    if h["available"]:
        rates = [(c["co_change"] or {}).get("rate") for c in f["clones_human"]]
        judged = [r for r in rates if r is not None]
        hot = sum(1 for r in judged if r >= 0.5)
        none = len(rates) - len(judged)
        print(f"共变率 近 {h['commits_scanned']} 个提交：一起改 {hot} 簇 / 各自演进 {len(judged) - hot} 簇"
              + (f" / 无样本 {none} 簇" if none else ""))
        for c in f["clones_human"][:3]:
            cc = c["co_change"] or {}
            if cc.get("rate") is None:
                continue
            print(f'    · 共变 {round(cc["rate"] * 100)}%（{cc["commits_together"]}/{cc["commits_touching"]} 次一起改）'
                  f' · {c["span"]} 行 × {len(c["members"])} 处')
    else:
        print(f"共变率：{h['reason']}")
    lb = f["labels"]
    print(f"板块职责标注 {lb['labeled']}/{lb['total']}"
          + (f"，陈旧标注 {len(lb['orphan_labels'])} 条（板块已不存在）" if lb["orphan_labels"] else "")
          + (f"，未标注 {len(lb['unlabeled'])} 个" if not lb["exists"] else ""))
    if not lb["exists"]:
        print(f"  提示：标注库还没有——{labels_path}；用 --set-label 「板块=职责」写入")
    elif lb["unlabeled"]:
        print(f"  提示：{len(lb['unlabeled'])} 个板块没写职责——先读实现（至少读到公开契约/类名）再写，"
              f"句子要能回答「改它会波及谁」，写完带 --label-by 留名")
    rd = f["rules"]
    print(f"结构标识 待处理 {rd['signals_open']} 处 / 已认领 {rd['signals_acked']} 处"
          + (f" / 结构性环 {len(rd['structural_cycles'])} 条（板块粒度或组装根接线，不计待处理）"
             if rd["structural_cycles"] else "")
          + (f"，空洞认领 {len(rd['orphan_acks'])} 条（信号已不存在）" if rd["orphan_acks"] else ""))
    if rd["hubs_generated"]:
        # 不进"待处理"但必须看得见：否则读者会以为这几条被漏掉了（规则 18）
        names = ", ".join(Path(h["file"]).name + (f"({h['fan_in']})" if h["fan_in"] else "")
                          for h in rd["hubs_generated"][:4])
        more = f" 等 {len(rd['hubs_generated'])} 个" if len(rd["hubs_generated"]) > 4 else ""
        print(f"  生成物枢纽 {len(rd['hubs_generated'])} 个（不算人工枢纽，扇入是它的性质）：{names}{more}")
    if rd["verdict"] == "undeclared":
        # 空样本不是判决（规则 20）：没声明就是判不了，不许印成"通过"
        why = ("没声明规则" if not rd["exists"]
               else f"规则库里 0 条红线（只有 {rd['acks_declared']} 条认领——认领不等于方向声明）")
        print(f"架构规则 {why} → 架构方向判不了（不是通过）——{rules_path}")
        if rd["orphan_acks"] or rd["orphan_deny"]:
            print(f"  另有空转：陈旧规则 {len(rd['orphan_deny'])} 条 / 空洞认领 {len(rd['orphan_acks'])} 条")
        print('  写法：--set-rule "deny: 板块A -> 板块B = 为什么"；认领信号：--set-rule "ack-hub: 文件 = 为什么"')
    else:
        print(f"架构规则 {rd['deny_declared']} 条红线 → 违规 {rd['violations_count']} 处"
              + (f"（涉及 {rd['files_in_violation']} 个文件）" if rd["violations_count"] else "")
              + (f"，被 except 放行 {rd['excepted_count']} 处" if rd["excepted_count"] else "")
              + (f"，陈旧规则 {len(rd['orphan_deny'])} 条（指向的板块已不存在）" if rd["orphan_deny"] else ""))
        if rd["verdict"] == "stale":
            print("  判定 stale：有红线/认领指向已不存在的板块或信号——那部分判不了（不是通过）")
    if f.get("analyzer_off"):
        print("独立眼线：--no-analyze 显式关掉了——不代表没问题")
    elif f["analyzer_ran"]:
        _n = len(f["analyzer_findings"])
        print(f"独立眼线 {_n} 条" + ("" if _n else "（没报）") + "（明细 findings.json）")
        for e in f.get("analyzer_errors") or []:
            print(f"  但 {e['scope']} 没跑成（{e['tool']}，{e['status']}）：{e['detail']}")
    else:
        print("独立眼线：没跑成——" + ("；".join(
            f"{e['scope']} {e['tool']}：{e['detail']}" for e in (f.get("analyzer_errors") or []))
            or "没有可跑的眼线"))
    _out = f.get("outside") or {}
    if _out.get("total"):
        print(f"包外源文件 {_out['total']}：{_out.get('connected', 0)} 个依赖本仓产品代码"
              f"（已接进图，只算依赖者、不判死活）"
              + (f"；{_out['unconnected']} 个自成一体（改了产品代码也波及不到，未接线）"
                 if _out.get("unconnected") else ""))
    _caps = f.get("capabilities") or []
    if _caps:
        ran = [c for c in _caps if c["status"] == "ran"]
        inst = [c for c in _caps if c["status"] == "installed"]
        miss = [c for c in _caps if c["status"] == "missing"]
        print(f"能力清单 {len(_caps)} 项：跑过 {len(ran)} / 装了待接 {len(inst)} / 没装 {len(miss)}")
        for c in inst:
            print(f"  · {c['label']}：{c['tool']} 已装（{c['detail']}）")
        for c in miss:
            print(f"  · 缺「{c['label']}」——{c['tool']} 没装：{c['hint']}")
    if f.get("diff"):
        print_diff(f["diff"])
    _tkinfo = f.get("_tickets") or {}
    if _tkinfo:
        first = ""
        try:
            doc = json.loads((out_dir / _tkinfo["file"]).read_text(encoding="utf-8"))
            ts = doc.get("tickets") or []
            first = "（先看：" + ts[0]["id"] + "）" if ts else ""
        except (OSError, ValueError):
            pass
        print(f"修复单 {_tkinfo['count']} 张{first} -> {out_dir / 'tickets.md'}")
    if f.get("clones_token"):
        _ex = f.get("clones_token_exempt") or 0
        print(f"token 克隆 {len(f['clones_token'])} 簇（改了名字的复制粘贴；只报数，不劝修"
              + (f"；白名单豁免 {_ex}" if _ex else "") + "）")
    _hot = f.get("hotspots") or {}
    if _hot.get("available") and _hot.get("items"):
        first = _hot["items"][0]
        print(f"热点 {_hot['total']} 处（churn ≥ {_hot['min_churn']} 且挂着结论）；"
              f"先看 {first['file']}（改过 {first['churn']} 次：{'、'.join(first['why'])}）"
              + (f"；另有 {_hot['dropped']} 处未列" if _hot.get("dropped") else ""))
    _tr = f.get("trust") or {}
    if _tr:
        print(f"信任：{_tr.get('headline')}（页面顶部「信任面板」可展开，机器读 findings.trust）")
        for u in (_tr.get("unknown") or [])[:3]:
            print(f"  · 没查：{u.get('text')}")
        if len(_tr.get("unknown") or []) > 3:
            print(f"  · 另有 {len(_tr['unknown']) - 3} 处缺口，展开看")
    print(f"输出 -> {out_dir}")
    # 目标验收：和上面的体检**分开两段**——体检判"代码"（本工具自己算），验收判"承诺"（只判证据）。
    # 两段不合成一个分数（统一分数只会诱导刷分，规则 49/50）。判定在 scan 之前就算好了，这里只落盘与打印。
    if gres is not None:
        (out_dir / "goals.json").write_text(json.dumps(gres, ensure_ascii=False, indent=1), encoding="utf-8")
        print_goals(gres, goals_path)
        if "diff" in gres:
            print_goals_diff(gres["diff"])
    elif args.goals_run:
        print("验收单：没有 goals 文件（默认 goals/<仓库名>.json），--goals-run 空转")
    elif args.goals_run:
        print("验收单：没有 goals 文件（默认 goals/<仓库名>.json），--goals-run 空转")

if __name__ == "__main__":
    main()
