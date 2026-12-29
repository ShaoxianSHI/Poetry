#!/usr/bin/env python3
"""生成 tools/data/cipai_patterns.json (词牌格律排版模板, 不入 git)。

数据来源:
  - 龙榆生《唐宋词格律》XML (wmjordan/longyusheng.org):
      https://raw.githubusercontent.com/wmjordan/longyusheng.org/master/唐宋词格律.xml
      (UTF-16 编码, 153 调/203 格; 提供逗号/句号句读与分词结构)
  - 钦定词谱 JSON (hulbji/couyun, MIT):
      https://github.com/hulbji/couyun 的 couyun/ci_pu/ (817 调/2289 格; 提供句/读/韵标记)

用法:
  tools/.venv/bin/python tools/build_cipai_patterns.py \
      --longyu /path/to/longyusheng.org/唐宋词格律.xml \
      --couyun /path/to/couyun/couyun/ci_pu
"""
import argparse
import json
import sys
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cipai_format as CF

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "tools" / "data" / "cipai_patterns.json"


def read_longyu(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "gb18030"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="ignore")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--longyu", type=Path, required=True)
    ap.add_argument("--couyun", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    cc = opencc.OpenCC("t2s")
    longyu = CF.parse_longyu_xml(read_longyu(args.longyu), cc)
    couyun, nvar = CF.parse_couyun_dir(str(args.couyun), cc)
    obj = CF.patterns_to_json(longyu, couyun, meta={
        "longyu_names": len(longyu),
        "couyun_names": len(couyun),
        "couyun_variants": nvar,
    })
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"longyu names={len(longyu)} couyun names={len(couyun)} variants={nvar} size={args.out.stat().st_size/1048576:.2f} MiB -> {args.out}")


if __name__ == "__main__":
    main()
