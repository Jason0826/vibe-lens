#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# @tool name: vibe-lens-precision
# @tool desc: 按人工标注算每条发现的精确率（真 / 假 / 判不了）
# @tool when: 想知道"报出来的有几条是真的"，或复核标注集是否还跟得上扫描结果
# @tool cmd: python eval/precision.py --repo koi
# @tool kind: verify
"""精确率标注（候选池 P0 的第二半）：给每条开放发现标「真 / 假 / 判不了」，按标注算精确率。

为什么要有它：注入实验（`eval/inject_recall.py`）量的是**召回**——埋进去的问题抓到没；
这一半量的是**精确率**——报出来的有多少是真问题。只有召回，等于"能查"；只报"查到 12 条"
而不说其中几条站得住，用户没法判断该不该动手。

## 口径（判的就是下面这一句，每个 kind 各一句）

| kind | 工具主张 | 真 | 假 | 判不了 |
|---|---|---|---|---|
| dead | 产品代码里没人引用它 | 确实没有产品引用（该删/该接） | 有引用、工具没认出来 | 只在仓外被引用 / 反射调用 |
| clone | 这几段逐行近乎相同 | 真重复，抽出来更划算 | 长得像但语义不同（不该合） | 该不该抽看演进方向 |
| cycle | 这些板块/文件互相 import 成环 | 环该拆（拆掉有收益） | 环是真的但不该拆（聚合/设计如此） | 要仓主定方向 |
| hub | 扇入 ≥ 阈值，是被很多人依赖的公共入口 | 确实是公共入口（合理，改它要小心） | 阈值误伤（常数表/生成物/配置） | 不知道 |

判的是**这条发现的建议动作对不对**（不是数字算得对不对）：说"该删"的地方删了会不会坏、
说"该抽"的地方抽出来是不是更清楚。判不了 = 要仓主定方向，单列，不进分母。

四个 kind 的主张不同，**不合并成一个总分**（规则 51：不能把不同统计量平均到一处）——
所以只报每个 kind 的精确率 + 一个共同的"标注覆盖率"。

## 标注集

`eval/labels/<仓>.json`，键是发现的稳定身份（`dead|<文件>` / `clone|<克隆 id>` /
`cycle|module|A↔B` / `cycle|file|A|B` / `hub|<文件>`），每条要留 `verdict` + `why` + `by` + `at`
（规则 53：判断要能回答"谁说的、凭什么"）。已认领（acked）的信号不进清单——认领过的事
不再要人判，那是规则库的活。

发现没了、标注还留着 = **陈旧标注**，会被点名（和"陈旧规则/空洞认领"同一类处理）。

用法：
  python eval/precision.py --repo koi          # 读 out/koi/findings.json + eval/labels/koi.json
  python eval/precision.py --repo soulbridge --json
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

KINDS = ("dead", "clone", "cycle", "hub")
CLAIMS = {
    "dead": "产品代码里没人引用它（只剩脚本或测试在用；建议删，或者接上）",
    "clone": "这几段逐行近乎相同（该抽，或者确认各走各的）",
    "cycle": "这些板块/文件互相 import 成环（该拆）",
    "hub": "扇入 ≥ 阈值，是被很多地方依赖的公共入口",
}
VERDICTS = {"true": "真", "false": "假", "unclear": "判不了"}


def _signal_key(sig):
    """信号 → 标注键。hub 按文件，环按成员（排序后拼）。"""
    kind = sig.get("kind")
    if kind == "hub":
        return f"hub|{sig.get('file')}"
    if kind == "cycle-module":
        return "cycle|module|" + "↔".join(sorted(sig.get("pair") or []))
    if kind == "cycle-file":
        return "cycle|file|" + "|".join(sorted(sig.get("members") or sig.get("pair") or []))
    return None


def collect(findings):
    """从 findings 里收**开放**发现：已认领的不算（认领过的事不再要人判）。"""
    items = {}
    acked = set()
    structural = set()
    for sig in findings.get("signals") or []:
        if sig.get("acked"):
            acked.add(_signal_key(sig))
        if sig.get("structural"):
            structural.add(_signal_key(sig))

    def put(kind, key, label):
        # 不认识 / 已认领 / 结构性（板块粒度或组装根接线，不算待处理）都不是"要人判"的发现
        if key in acked or key in structural or not key or key.endswith("|"):
            return
        items.setdefault(key, {"kind": kind, "key": key, "label": label})

    for path in findings.get("orphans") or []:
        put("dead", f"dead|{path}", path)
    for d in findings.get("transitive_dead") or []:
        path = d.get("file")
        put("dead", f"dead|{path}", f"{path}（被 {', '.join(d.get('referenced_by') or [])} 引用）")
    for path in findings.get("test_only") or []:
        put("dead", f"dead|{path}", f"{path}（只有测试引用）")
    # v6 起死码多一档：只被脚本（tool/ · bin/ · scripts/）引用——脚本是活入口，仍是"要不要删"的候选
    for path in findings.get("script_only") or []:
        put("dead", f"dead|{path}", f"{path}（只有脚本引用）")

    for c in findings.get("clones_human") or []:
        members = c.get("members") or []
        where = " / ".join(f"{m.get('file')}:{m.get('start')}" for m in members)
        put("clone", f"clone|{c.get('id')}", f"{c.get('span')} 行 · {where}")

    for sig in findings.get("signals") or []:
        key = _signal_key(sig)
        if sig.get("kind") == "hub":
            put("hub", key, f"{sig.get('file')}（扇入 {sig.get('fan_in')}）")
        elif sig.get("kind", "").startswith("cycle"):
            members = sorted(sig.get("pair") or sig.get("members") or [])
            put("cycle", key, " ↔ ".join(members))

    # 环的权威清单在 structure 里；signals 里没有的（老产物、或信号被筛掉）也要收，
    # 否则一条环既不进清单也不进"未标注"，会凭空消失。
    st = findings.get("structure") or {}
    for pair in st.get("cycles_module") or []:
        members = sorted(pair)
        put("cycle", "cycle|module|" + "↔".join(members), " ↔ ".join(members))
    for members in st.get("cycles_file") or []:
        members = sorted(members)
        put("cycle", "cycle|file|" + "|".join(members), " ↔ ".join(members))
    return list(items.values())


def score(items, labels):
    """按标注算每个 kind 的精确率。判不了的进分母外（单列），未标注的单独点名。"""
    by_kind = {}
    unlabeled = []
    for it in items:
        b = by_kind.setdefault(it["kind"], {"total": 0, "labeled": 0, "true": 0, "false": 0,
                                           "unclear": 0, "unlabeled": 0, "precision": None})
        b["total"] += 1
        lab = (labels.get("findings") or {}).get(it["key"])
        if not lab:
            b["unlabeled"] += 1
            unlabeled.append(it["key"])
            continue
        b["labeled"] += 1
        b[lab["verdict"]] += 1

    for b in by_kind.values():
        denom = b["true"] + b["false"]
        b["precision"] = round(b["true"] / denom, 3) if denom else None  # 无样本不给分（规则 20）

    keys = {it["key"] for it in items}
    stale = sorted(k for k in (labels.get("findings") or {}) if k not in keys)
    total = len(items)
    labeled = total - len(unlabeled)
    return {
        "total": total,
        "labeled": labeled,
        "coverage": round(labeled / total, 3) if total else None,
        "unlabeled": unlabeled,
        "stale": stale,
        "by_kind": {k: by_kind[k] for k in KINDS if k in by_kind},
    }


def load_labels(path, repo=None):
    """读标注集并校验：坏 JSON / 认错仓 / 键不认识 / verdict 不认识 / 缺署名依据 都抛。"""
    p = Path(path)
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"标注文件不是合法 JSON：{p}（{e}）") from None
    if not isinstance(doc, dict):
        raise ValueError(f"标注文件顶层必须是对象：{p}")
    got = doc.get("repo")
    if not isinstance(got, str) or not got.strip():
        raise ValueError(f"标注文件缺 repo（不许套用到别的仓）：{p}")
    if repo is not None and got != repo:
        raise ValueError(f"标注库属于「{got}」，不是「{repo}」：{p}")
    findings = doc.get("findings")
    if not isinstance(findings, dict):
        raise ValueError(f"标注文件缺 findings 字典：{p}")
    for key, lab in findings.items():
        kind, _, rest = key.partition("|")
        if kind not in KINDS or not rest:
            raise ValueError(f"标注键不认识：{key}（只收 dead|… / clone|… / cycle|… / hub|…）")
        if not isinstance(lab, dict):
            raise ValueError(f"标注 {key} 必须是对象")
        if lab.get("verdict") not in VERDICTS:
            raise ValueError(f"标注 {key} 的 verdict 不认识：{lab.get('verdict')!r}（只收 true/false/unclear）")
        for field in ("why", "by", "at"):
            val = lab.get(field)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"标注 {key} 缺 {field}（判断要留依据、署名与时间）")
    return doc


def print_score(repo, sc, labels_path):
    print(f"精确率标注 · {repo}（标注集 {labels_path}）")
    cov = "—" if sc["coverage"] is None else f"{sc['coverage'] * 100:.0f}%"
    print(f"开放发现 {sc['total']} 条：已标注 {sc['labeled']} / 未标注 {len(sc['unlabeled'])}（覆盖 {cov}）")
    for kind, b in sc["by_kind"].items():
        denom = b["true"] + b["false"]
        prec = "无样本" if b["precision"] is None else f"{b['precision']:.3f} ({b['true']}/{denom})"
        print(f"  {kind:<6} 真 {b['true']} · 假 {b['false']} · 判不了 {b['unclear']} · "
              f"未标注 {b['unlabeled']}  → 精确率 {prec}")
        print(f"         主张：{CLAIMS[kind]}")
    if sc["unlabeled"]:
        print(f"  ！没标注 {len(sc['unlabeled'])} 条（这些不算通过）：")
        for key in sc["unlabeled"]:
            print(f"      {key}")
    if sc["stale"]:
        print(f"  ！陈旧标注 {len(sc['stale'])} 条（发现已经不在了，该回收）：")
        for key in sc["stale"]:
            print(f"      {key}")
    print("合计不报总分：四个 kind 的主张不同，平均起来没有意义（规则 51）")


def main() -> int:
    ap = argparse.ArgumentParser(description="按人工标注算精确率")
    ap.add_argument("--repo", required=True, help="仓名（对应 out/<仓>/findings.json 与 eval/labels/<仓>.json）")
    ap.add_argument("--out", default=str(ROOT / "out"), help="产物根目录")
    ap.add_argument("--labels", default=str(ROOT / "eval" / "labels"), help="标注集目录")
    ap.add_argument("--json", action="store_true", help="只打印 JSON（给机器看）")
    args = ap.parse_args()

    findings_path = Path(args.out) / args.repo / "findings.json"
    labels_path = Path(args.labels) / f"{args.repo}.json"
    if not findings_path.is_file():
        print(f"找不到扫描结果：{findings_path}（先跑 python src/vibe_lens.py --repo <仓> --no-analyze）")
        return 2
    if not labels_path.is_file():
        print(f"找不到标注集：{labels_path}（这个仓还没标过；标注是人工活，别自动生成）")
        return 2

    findings = json.loads(findings_path.read_text(encoding="utf-8"))
    # findings.repo 是绝对路径；标注集按仓名存。两者对不上就是拿错了产物（宁可报错也不猜）。
    fname = Path(str(findings.get("repo") or "")).name
    if fname and fname != args.repo:
        print(f"扫描结果属于「{fname}」，不是「{args.repo}」：{findings_path}")
        return 2
    labels = load_labels(labels_path, args.repo)
    # HEAD 锚（2026-12-10 审计）：精确率是关于"某一版代码"的陈述。只核仓名不够——
    # 同一仓隔天再跑，发现集合变了，数字就该变；换台机器复算前先对一下 HEAD。
    head = (findings.get("snapshot") or {}).get("repo_head") or "未记录"
    sc = score(collect(findings), labels)

    if args.json:
        print(json.dumps({"repo": args.repo, "head": head, **sc}, ensure_ascii=False, indent=2))
    else:
        print(f"取数 HEAD {str(head)[:8]}（标注要对得上这一版；换台机器先核 HEAD）")
        print_score(args.repo, sc, labels_path)

    if sc["unlabeled"] or sc["stale"]:
        if not args.json:
            print("FAIL：标注集没跟上扫描结果（补标注 / 回收陈旧条目后再跑）")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
