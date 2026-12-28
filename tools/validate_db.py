#!/usr/bin/env python3
"""校对 SQLite 预置库的体裁分类与结构校验结果。

用法: tools/.venv/bin/python tools/validate_db.py [--db tools/out/poetry.db] [--check]
  --check  按 tools/poem_rules.py 重新逐首校验, 与 poem_validation 表对拍(约 20 秒)
"""
import argparse
import sqlite3
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import poem_rules as PR

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "tools" / "out" / "poetry.db"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)

    print("== 记录 / 体裁 ==")
    total = con.execute("SELECT count(*) FROM poems").fetchone()[0]
    print("poems:", total)
    rows = con.execute("SELECT genre, count(*) FROM poems GROUP BY genre ORDER BY 2 DESC").fetchall()
    known = set(PR.GENRE_RULES)
    for g, c in rows:
        mark = "" if g in known else "  <-- 未在 GENRE_RULES 中登记"
        print(f"  {str(g):8s} {c:7d}{mark}")
    null_genre = con.execute("SELECT count(*) FROM poems WHERE genre IS NULL").fetchone()[0]
    print("genre NULL:", null_genre)

    print("\n== 结构校验 (poem_validation) ==")
    vrows = con.execute("SELECT issues, count(*) FROM poem_validation GROUP BY issues ORDER BY 2 DESC").fetchall()
    vtotal = con.execute("SELECT count(*) FROM poem_validation").fetchone()[0]
    print("rows with issues:", vtotal, f"({vtotal / max(total, 1):.3%})")
    issue_counter = Counter()
    for key, c in vrows:
        for issue in key.split(","):
            issue_counter[issue] += c
    for issue, c in issue_counter.most_common():
        print(f"  {issue:20s} {c:5d}  {PR.ISSUE_NAMES.get(issue, '')}")

    if args.check:
        print("\n== 逐首对拍 (poem_rules.validate_poem vs poem_validation) ==")
        stored = dict(con.execute("SELECT poem_id, issues FROM poem_validation"))
        mismatches = 0
        checked = 0
        cur = con.execute("SELECT id, title, content, cipai, genre FROM poems")
        while True:
            batch = cur.fetchmany(20000)
            if not batch:
                break
            for pid, title, content, cipai, genre in batch:
                checked += 1
                computed = ",".join(PR.validate_poem(genre, title, content, cipai))
                saved = stored.get(pid, "")
                if computed != saved:
                    mismatches += 1
                    if mismatches <= 10:
                        print(f"  MISMATCH id={pid} {title!r} saved={saved!r} computed={computed!r}")
        print(f"checked={checked}, mismatches={mismatches}, stored_rows={len(stored)}")
        if mismatches:
            sys.exit(1)


if __name__ == "__main__":
    main()
