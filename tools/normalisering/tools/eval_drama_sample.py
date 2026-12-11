#!/usr/bin/env python3
"""
eval_drama_sample.py - mini gold standard for the 1500-1730 drama task.

    python tools/normalisering/tools/eval_drama_sample.py make  w27 [--n 200]
    python tools/normalisering/tools/eval_drama_sample.py score w27

`make` draws N Danish verse lines spread evenly over the play into
resources/golden-standard/drama/<key>_sample.tsv (n, orig, machine, gold).
An editor fills `gold` with the line modernized by hand by the LHS
guidelines, word for word (same number of words as `orig`; write a word
that LHS splits or joins with _ , e.g. til_gavn).

`score` compares machine and gold word by word, for the words the editor
changed or the machine changed, and reports precision and recall **per LHS
section** (taken from reg/@type in the modern TEI), not as one aggregate.
"""
from __future__ import annotations

import argparse
import collections
import csv
import sys
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lang_guard as lg                     # noqa: E402

T = "{http://www.tei-c.org/ns/1.0}"
XL = "{http://www.w3.org/XML/1998/namespace}lang"
GOLD = ROOT / "resources" / "golden-standard" / "drama"


def modern_lines(stem: str) -> dict:
    tree = etree.parse(str(ROOT / "output" / "drama" / f"{stem}_modern.xml"))
    out = {}
    for l in tree.iter(T + "l"):
        if l.get(XL) == "la":
            continue
        orig, mach, cls = [], [], []

        def walk(e):
            for piece, el in ([(e.text, None)] if e.text else []):
                for w in piece.split():
                    orig.append(w); mach.append(w); cls.append("")
            for c in e:
                n = etree.QName(c).localname if isinstance(c.tag, str) else ""
                if n == "choice":
                    o, r = c.find(T + "orig"), c.find(T + "reg")
                    # a word may be glued to punctuation in the tail: keep words whole
                    orig.append(o.text); mach.append(r.text)
                    cls.append(r.get("type", "").replace("lhs", "§").replace("_", "."))
                elif n not in ("note", "") :
                    walk(c)
                if c.tail:
                    tail = c.tail
                    if n == "choice" and tail and not tail[0].isspace() and orig:
                        first, _, tail = tail.partition(" ")
                        orig[-1] += first; mach[-1] += first
                    for w in tail.split():
                        orig.append(w); mach.append(w); cls.append("")
        walk(l)
        out[l.get("n")] = (orig, mach, cls)
    return out


def make(key: str, n: int) -> None:
    info = lg.work_info(key)
    lines = modern_lines(info["stem"])
    keys = [k for k in lines if lines[k][0]]
    step = max(1, len(keys) // n)
    pick = keys[::step][:n]
    GOLD.mkdir(parents=True, exist_ok=True)
    path = GOLD / f"{key}_sample.tsv"
    if path.exists():
        sys.exit(f"{path} exists; not overwritten (it may hold an editor's work)")
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["n", "orig", "machine", "gold"])
        for k in pick:
            o, m, _ = lines[k]
            w.writerow([k, " ".join(o), " ".join(m), ""])
    print(f"{len(pick)} lines -> {path}")


def score(key: str) -> None:
    info = lg.work_info(key)
    lines = modern_lines(info["stem"])
    stat = collections.defaultdict(lambda: collections.Counter())
    done = 0
    for row in csv.DictReader(open(GOLD / f"{key}_sample.tsv", encoding="utf-8"), delimiter="\t"):
        if not row["gold"].strip():
            continue
        o, m, cls = lines[row["n"]]
        g = row["gold"].split()
        if len(g) != len(o):
            print(f"  skip l {row['n']}: {len(g)} gold words for {len(o)} words")
            continue
        done += 1
        for ow, mw, gw, c in zip(o, m, g, cls):
            gw = gw.replace("_", " ")
            c = c or "unchanged"
            norm = lambda s: s.strip(".,;:!?()").lower()     # punctuation is out of scope
            if norm(mw) != norm(ow):
                stat[c]["machine_changed"] += 1
                stat[c]["correct"] += norm(mw) == norm(gw)
            if norm(gw) != norm(ow):
                stat[c]["gold_changed"] += 1
                stat[c]["found"] += norm(mw) == norm(gw)
    print(f"{done} gold lines scored")
    print(f"{'class':12} {'precision':>10} {'recall':>8}   n(machine) n(gold)")
    for c, s in sorted(stat.items()):
        p = s["correct"] / s["machine_changed"] if s["machine_changed"] else float("nan")
        r = s["found"] / s["gold_changed"] if s["gold_changed"] else float("nan")
        print(f"{c:12} {p:10.1%} {r:8.1%}   {s['machine_changed']:10} {s['gold_changed']:7}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["make", "score"])
    ap.add_argument("key")
    ap.add_argument("--n", type=int, default=200)
    a = ap.parse_args()
    make(a.key, a.n) if a.cmd == "make" else score(a.key)
