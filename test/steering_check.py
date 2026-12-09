#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""steering 自检：把 AGENTS.md 里"别做错"的几条变成机器判据。

管四件事（都是原先只在 AGENTS.md 里写着的句子）：
  1. 生成块：<!-- BEGIN: principles ... sha256=… --> 的哈希必须与块内容一致（"别手改"）；
  2. 链接：AGENTS.md 与 docs/design/README.md 里的仓内相对链接必须指向真文件（"先读什么"不能指向空气）；
  3. 工作单：docs/work/<slug>/ 的 shape / review / ship 必须齐五段与署名（四段循环的落盘形状）；
  4. 体量：手写部分（生成块之外）≤ HANDWRITTEN_BUDGET，防止把检查能管的事又抄回提示词。

`--brief`：只打印 docs/state.md 的「新会话怎么开工」+「下一件」开头，替代整读 40KB 交接文档。
"""

import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENTS = ROOT / "AGENTS.md"
STATE = ROOT / "docs" / "state.md"
DESIGN_INDEX = ROOT / "docs" / "design" / "README.md"
WORK = ROOT / "docs" / "work"

BLOCK_RE = re.compile(
    r"<!-- BEGIN: principles \(generated\) sha256=(\S+) -->\n([\s\S]*?)\n<!-- END: principles -->"
)
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")

HANDWRITTEN_BUDGET = 8 * 1024  # 字节；生成块不算（它是分发器写的，不是手写膨胀）
BRIEF_BUDGET = 4 * 1024  # `--brief` 的输出上限；超了说明"接手须知"又在膨胀

# 工作单必须能回答的问题（四段循环的机器面；判断质量仍是人工 review）
SHAPE_SECTIONS = ["为什么改", "影响面", "验收判据", "不可逆决定", "对抗评审", "未决问题"]
REVIEW_SECTIONS = ["范围对比"]
SHIP_SECTIONS = ["交付证据", "数字与复算", "回滚"]

failures = []


def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def headings(text):
    return [m.group(1).strip() for m in re.finditer(r"^#{1,6}\s+(.+)$", text, re.M)]


def relative_links(md):
    for target in LINK_RE.findall(md):
        if re.match(r"^(?:https?:|mailto:|#)", target):
            continue
        yield target.split("#", 1)[0]


def check_principles_block():
    text = AGENTS.read_text(encoding="utf-8")
    m = BLOCK_RE.search(text)
    if not m:
        # 允许没有生成块（消融/精简后的合法状态）：没有块就没有"别手改"的对象
        check("AGENTS 没有生成块（合法：未接线）", True)
        outside = text
        check(
            f"AGENTS 手写部分 ≤ {HANDWRITTEN_BUDGET // 1024}KB",
            len(outside.encode("utf-8")) <= HANDWRITTEN_BUDGET,
            f"{len(outside.encode('utf-8'))} 字节",
        )
        return len(outside.encode("utf-8"))
    declared, body = m.group(1), m.group(2).strip()
    actual = hashlib.sha256(body.encode("utf-8")).hexdigest()
    check("生成块未被手改（哈希对得上）", actual == declared, f"声明 {declared[:12]}… / 实际 {actual[:12]}…")
    outside = text[: m.start()] + text[m.end():]
    check(
        f"AGENTS 手写部分 ≤ {HANDWRITTEN_BUDGET // 1024}KB",
        len(outside.encode("utf-8")) <= HANDWRITTEN_BUDGET,
        f"{len(outside.encode('utf-8'))} 字节",
    )
    return len(outside.encode("utf-8"))


def check_links():
    for md_file in [AGENTS, DESIGN_INDEX]:
        md = md_file.read_text(encoding="utf-8")
        bad = []
        for target in relative_links(md):
            path = (md_file.parent / target).resolve()
            if not path.exists():
                bad.append(target)
        check(f"{md_file.relative_to(ROOT)} 的仓内链接都指向真文件", not bad, ", ".join(bad))


def check_work_items():
    if not WORK.is_dir():
        check("docs/work 存在", False)
        return
    items = sorted(p for p in WORK.iterdir() if p.is_dir())
    check("docs/work 至少一张工作单", bool(items))
    for item in items:
        shape = item / "shape.md"
        if not shape.exists():
            check(f"{item.name}/shape.md 存在", False)
            continue
        text = shape.read_text(encoding="utf-8")
        fm = re.match(r"^---\n([\s\S]*?)\n---\n", text)
        meta = fm.group(1) if fm else ""
        check(
            f"{item.name}/shape.md 有署名与时间（slug/author/created）",
            all(re.search(rf"^{k}:\s*\S+", meta, re.M) for k in ("slug", "author", "created")),
        )
        check(
            f"{item.name}/shape.md 六段齐全",
            all(h in headings(text) for h in SHAPE_SECTIONS),
            ", ".join(h for h in SHAPE_SECTIONS if h not in headings(text)),
        )
        review = item / "review.md"
        if review.exists():
            check(f"{item.name}/review.md 先比范围", all(h in headings(review.read_text(encoding="utf-8")) for h in REVIEW_SECTIONS))
        ship = item / "ship.md"
        if ship.exists():
            check(
                f"{item.name}/ship.md 有证据与复算",
                all(h in headings(ship.read_text(encoding="utf-8")) for h in SHIP_SECTIONS),
            )


def check_design_docs():
    """docs/design/README.md 说每篇设计固定五节；这里只查两节能机器判的（规则 37：写出通过线）。"""
    docs = sorted(p for p in (ROOT / "docs" / "design").glob("*.md") if p.name != "README.md")
    index = (ROOT / "docs" / "design" / "README.md").read_text(encoding="utf-8")
    for doc in docs:
        text = doc.read_text(encoding="utf-8")
        hs = headings(text)
        check(f"design/{doc.name} 有「不可逆决定」与「验收线」", all(any(h.startswith(x) for h in hs) for x in ("不可逆决定", "验收线")))
        check(f"design/{doc.name} 出现在设计索引里", doc.name in index)


def check_state():
    text = STATE.read_text(encoding="utf-8")
    hs = headings(text)
    for want in ("新会话怎么开工", "下一件"):
        check(f"docs/state.md 有「{want}」", any(h.startswith(want) for h in hs))
    # 规则 27 的机器面：现状文档的"最后核对"必须与代码里的 VERSION 同步。
    # 以前这一段只在文字里，实测出现过"状态头 0.6.16、判据段还写 0.6.11"的漂移。
    version = re.search(r'^VERSION = "([^"]+)"', (ROOT / "src" / "vibe_lens.py").read_text(encoding="utf-8"), re.M)
    head_line = next((ln for ln in text.splitlines()[:10] if "最后核对" in ln), "")
    check("docs/state.md 的「最后核对」与 VERSION 同一个版本",
          bool(version) and f"v{version.group(1)}" in head_line)


def section(text, title):
    """取 `## title…` 到下一个同级标题之间的正文。"""
    m = re.search(rf"^## {re.escape(title)}[^\n]*$", text, re.M)
    if not m:
        return ""
    rest = text[m.end():]
    nxt = re.search(r"^## ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def brief():
    text = STATE.read_text(encoding="utf-8")
    out = []
    for title in ("新会话怎么开工", "下一件"):
        body = section(text, title).strip()
        if body:
            out.append(f"## {title}\n{body}")
    merged = "\n\n".join(out)
    if len(merged.encode("utf-8")) > BRIEF_BUDGET:
        merged = merged.encode("utf-8")[:BRIEF_BUDGET].decode("utf-8", "ignore") + "\n…（截断；详见 docs/state.md）"
    print(merged)


if __name__ == "__main__":
    if "--brief" in sys.argv:
        brief()
        sys.exit(0)
    check_state()
    check_principles_block()
    check_links()
    check_design_docs()
    check_work_items()
    print(f"\n{'PASS' if not failures else 'FAIL'}  steering 检查：{len(failures)} 项失败")
    sys.exit(1 if failures else 0)
