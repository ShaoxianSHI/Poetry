#!/usr/bin/env python3
"""构建预置诗词数据库 (SQLite + FTS5 bigram)。

流程:
  1. 读取 dataset/volumes/*.json 原始数据
  2. OpenCC t2s 繁转简 (title / content / author / collection_info)
  3. 规范化入库: dynasties / authors / collections / poems
  4. 正文与标题切成二元组(bigram)写入 FTS5 (contentless, detail=none)
  5. VACUUM + ANALYZE, 自检查询正确性与性能
  6. 输出 brotli 压缩的数据库到 app/src/main/assets/poetry.db.br + meta

用法:
  tools/.venv/bin/python tools/build_db.py [--input dataset/volumes] [--out tools/out/poetry.db]
"""
import argparse
import csv
import glob
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import uuid as uuidlib
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import brotli
import opencc

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = ROOT / "dataset" / "volumes"
DEFAULT_OUT = ROOT / "tools" / "out" / "poetry.db"
ASSET_DIR = ROOT / "app" / "src" / "main" / "assets"
DATA_DIR = ROOT / "tools" / "data"
# chinese-poetry/chinese-poetry@b8594f81 预处理产物 (作者简介 / 补缺 / 平仄 / 异文)
BIOS_FILE = DATA_DIR / "cp_bios.json"
SUPPLEMENT_FILES = [
    DATA_DIR / "cp_supplement.json",   # chinese-poetry 核对后真缺的条目 (杜牧《清明》)
    DATA_DIR / "mao_poems.json",       # 毛泽东诗词 126 首 (Sam-byte1/jinzhao-android@6eb0f0ee, MIT)
]
PINGZE_FILE = DATA_DIR / "cp_pingze.bin"
VARIANTS_FILE = DATA_DIR / "cp_variants.json"
CIPAI_FILE = DATA_DIR / "cipai_map.json"
# xiu-ze/Poetry (Chinese-Poetry-Corpus) 补充语料: 先秦至清 (不含近现代/当代)
XIUZE_DIR = ROOT / "dataset" / "xiuze"
XIUZE_COMMIT = "d6e780604e63900aca86c18b27c5c15627578401"
XIUZE_FILES = [
    "01_xianqin.csv", "02_qin.csv", "03_han.csv", "04_weijin.csv",
    "05_nanbeichao.csv", "06_sui.csv", "07_tang.csv",
    "08_song_1.csv", "08_song_2.csv", "08_song_3.csv",
    "09_liao.csv", "10_jin.csv", "11_yuan.csv",
    "12_ming_1.csv", "12_ming_2.csv", "12_ming_3.csv", "12_ming_4.csv",
    "13_qing_1.csv", "13_qing_2.csv", "13_qing_3.csv",
]
# 统一朝代时间顺序 (同时作为 dynasties.id 顺序, 首页按 id 排序展示)
DYNASTY_ORDER = [
    "先秦", "秦", "汉", "魏晋", "南北朝", "隋", "唐", "五代",
    "宋", "辽", "金", "元", "明", "清", "现代",
]
# 原库朝代名 -> 统一朝代名
DYNASTY_RENAME = {"周": "先秦", "晋": "魏晋"}
DB_VERSION = 5
EXPECTED_RECORDS = 369597

# cp_variants.json 里的来源编码 -> 展示名
VARIANT_SOURCE_NAMES = {
    "1": "全唐诗", "2": "全宋诗", "3": "全宋词", "4": "御定全唐诗",
    "5": "元曲", "6": "花间集", "7": "南唐二主词", "8": "纳兰性德",
    "9": "曹操诗集", "A": "唐诗三百首", "B": "宋词三百首",
    "C": "诗经", "D": "楚辞",
}


# ----------------------------------------------------------------------------
# 文本处理
# ----------------------------------------------------------------------------

def is_token_char(ch: str) -> bool:
    """CJK 表意文字 / 汉字扩展区 / 〇 / ASCII 字母数字 -> 参与 bigram。其余(标点、空白、括号等)作为断句边界。"""
    o = ord(ch)
    return (
        0x4E00 <= o <= 0x9FFF        # CJK Unified Ideographs
        or 0x3400 <= o <= 0x4DBF     # Ext A
        or 0xF900 <= o <= 0xFAFF     # Compatibility Ideographs
        or 0x20000 <= o <= 0x2EBEF   # Ext B-F
        or 0x30000 <= o <= 0x323AF   # Ext G-H
        or o == 0x3007               # 〇
        or 0x30 <= o <= 0x39         # 0-9
        or 0x61 <= o <= 0x7A         # a-z (调用前已 lower)
    )


def bigrams(text: str) -> str:
    """把文本切成以空格分隔的重叠二元组, 标点/空白处断开。

    '春眠不觉晓，处处闻啼鸟。' -> '春眠 眠不 不觉 觉晓 处处 处闻 闻啼 啼鸟'
    ASCII 字母数字也会被切分: 'abc' -> 'ab bc'
    """
    out = []
    append = out.append
    prev = ""
    prev_ok = False
    for ch in text.lower():
        if is_token_char(ch):
            if prev_ok:
                append(prev + ch)
            prev = ch
            prev_ok = True
        else:
            prev_ok = False
    return " ".join(out)


def normalize_title(t: str) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


def normalize_content(c: str) -> str:
    c = (c or "").replace("\r\n", "\n").replace("\r", "\n").replace("\u3000", " ")
    lines = [ln.strip() for ln in c.split("\n")]
    # 去掉首尾空行, 保留中间换行(诗的断句)
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def clean_field(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def content_digest(content: str) -> bytes:
    """去标点/空白/大小写后的正文指纹 (用于跨数据源去重; 不依赖标点差异)。"""
    key = "".join(ch for ch in content.lower() if is_token_char(ch))
    if not key:
        return b""
    return hashlib.blake2b(key.encode("utf-8"), digest_size=12).digest()


def clean_xiuze_content(content: str) -> str:
    """去掉 xiu-ze CSV 正文里夹带的站点/排版残留。"""
    content = content.replace("评注（点击查看或隐藏评注）", "")
    content = re.sub(r"诗经名物图解：[^。！？\n]*", "", content)
    content = re.sub(r"（[一二三四五六七八九十百零〇]+章）", "", content)
    # 站点图片名 / URL 编码残留 (如 "JJ1-020%20%E6%AF%9B..." / "JieJu")
    content = re.sub(r"(?:[A-Za-z0-9_-]|%[0-9A-Fa-f]{2}){4,}", "", content)
    # 缺字占位符统一为 □
    content = content.replace("\ufffd", "□").replace("■", "□")
    return content.strip()


def split_sentence_lines(content: str) -> str:
    """把整段正文按句末标点 (。！？) 分行, 与原库的行式排版一致。"""
    content = normalize_content(content)
    if "\n" in content:
        return content
    parts = re.split(r"(?<=[。！？])", content)
    lines: list[str] = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        # 句末右引号/右括号归到上一句
        m = re.match(r"^([”’」』）)\]】》]+)(.*)$", p)
        if m and lines:
            lines[-1] += m.group(1)
            p = m.group(2).strip()
            if not p:
                continue
        lines.append(p)
    return "\n".join(lines)


def extract_cipai_from_title(title: str):
    """xiu-ze 词条标题格式为 '词牌 题目' / '词牌' / '词牌 其X 题目'。"""
    m = re.match(r"^([\u4e00-\u9fff]{2,6})(?:$|[\s·・])", title)
    if not m:
        return None
    name = m.group(1)
    return None if name == "失调名" else name


# ----------------------------------------------------------------------------
# 数据库 schema
# ----------------------------------------------------------------------------

SCHEMA_SQL = """
PRAGMA page_size = 4096;

CREATE TABLE dynasties (
  id         INTEGER PRIMARY KEY,
  name       TEXT NOT NULL UNIQUE,
  poem_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE authors (
  id         INTEGER PRIMARY KEY,
  name       TEXT NOT NULL UNIQUE,
  dynasty_id INTEGER,
  poem_count INTEGER NOT NULL DEFAULT 0,
  bio        TEXT
);

CREATE TABLE collections (
  id         INTEGER PRIMARY KEY,
  collection TEXT NOT NULL,
  volume     TEXT,
  section    TEXT,
  chapter    TEXT
);

CREATE TABLE poems (
  id            INTEGER PRIMARY KEY,
  uuid          BLOB NOT NULL,
  title         TEXT NOT NULL,
  author_id     INTEGER NOT NULL,
  dynasty_id    INTEGER,
  collection_id INTEGER,
  content       TEXT NOT NULL,
  cipai         TEXT
);

CREATE TABLE cipai_stats (
  name       TEXT PRIMARY KEY,
  poem_count INTEGER NOT NULL
);

CREATE VIRTUAL TABLE poem_fts USING fts5(
  title, content,
  content='', detail=none, columnsize=0,
  tokenize="unicode61 remove_diacritics 0"
);

CREATE TABLE t2s_map (
  src TEXT PRIMARY KEY,
  dst TEXT NOT NULL
);

CREATE TABLE meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

-- 平仄: 每行 1 字节长度 + 2bit/字 (平=0 仄=1 ○=2 ？=3), 行序与正文行一一对应
CREATE TABLE poem_pingze (
  poem_id INTEGER PRIMARY KEY,
  data    BLOB NOT NULL
);

-- 异文: 每行 "来源1、来源2|位置:本库字>异文;..." (位置按正文 token 字序号, 异文为空表示插入)
CREATE TABLE poem_variants (
  poem_id INTEGER PRIMARY KEY,
  data    TEXT NOT NULL
);
"""

INDEX_SQL = """
CREATE UNIQUE INDEX idx_authors_name ON authors(name);
CREATE INDEX idx_poems_author    ON poems(author_id);
CREATE INDEX idx_poems_title     ON poems(title);
CREATE INDEX idx_poems_cipai     ON poems(cipai);
"""


# ----------------------------------------------------------------------------
# 构建
# ----------------------------------------------------------------------------

def convert_t2s_map(cc: opencc.OpenCC) -> dict:
    """生成逐字 繁->简 映射(用于 App 端把繁体输入查询词转成简体)。"""
    mapping = {}
    ranges = [(0x4E00, 0x9FFF), (0x3400, 0x4DBF), (0xF900, 0xFAFF)]
    for lo, hi in ranges:
        for cp in range(lo, hi + 1):
            ch = chr(cp)
            try:
                out = cc.convert(ch)
            except Exception:
                continue
            if len(out) == 1 and out != ch:
                mapping[ch] = out
    return mapping


def build(input_dir: Path, out_path: Path, skip_brotli: bool = False):
    t0 = time.time()
    files = sorted(glob.glob(str(input_dir / "volume_*.json")))
    if not files:
        sys.exit(f"no volume_*.json under {input_dir}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()

    cc = opencc.OpenCC("t2s")
    con = sqlite3.connect(str(out_path))
    con.execute("PRAGMA journal_mode = OFF")
    con.execute("PRAGMA synchronous = OFF")
    con.execute("PRAGMA temp_store = MEMORY")
    con.execute("PRAGMA cache_size = -512000")
    con.executescript(SCHEMA_SQL)

    dynasties: dict[str, int] = {name: i + 1 for i, name in enumerate(DYNASTY_ORDER)}
    dynasty_counts: Counter = Counter()
    authors: dict[str, int] = {}
    author_counts: Counter = Counter()
    author_dynasty: dict[int, Counter] = defaultdict(Counter)
    collections: dict[tuple, int] = {}
    coll_cache: dict[str, tuple] = {}
    seen_digests: set[bytes] = set()   # 已入库正文指纹, 用于去重/补充

    pid = 0
    uuid_to_pid: dict[str, int] = {}
    conv_author_cache: dict[str, str] = {}
    trad_left = Counter()          # 转换后仍可被 t2s 改变的字符(近似衡量残留繁体)
    all_out_chars = Counter()
    raw_records = 0
    empty_title = 0
    empty_content = 0
    invalid_uuid = 0

    insert_poem = "INSERT INTO poems(id, uuid, title, author_id, dynasty_id, collection_id, content) VALUES (?,?,?,?,?,?,?)"
    insert_fts = "INSERT INTO poem_fts(rowid, title, content) VALUES (?,?,?)"

    for fi, path in enumerate(files, 1):
        with open(path, encoding="utf-8") as fh:
            records = json.load(fh)
        raw_records += len(records)
        poem_rows = []
        fts_rows = []
        for r in records:
            pid += 1

            title = normalize_title(cc.convert(r.get("title") or ""))
            content = normalize_content(cc.convert(r.get("content") or ""))
            if not title:
                empty_title += 1
            if not content:
                empty_content += 1

            raw_author = r.get("author") or ""
            author = conv_author_cache.get(raw_author)
            if author is None:
                author = clean_field(cc.convert(raw_author))
                conv_author_cache[raw_author] = author
            aid = authors.get(author)
            if aid is None:
                aid = len(authors) + 1
                authors[author] = aid
            author_counts[aid] += 1

            dyn_raw = r.get("dynasty")
            # 原库中 460 首无朝代的花间集/南唐词记为五代; 周/晋 并入先秦/魏晋
            dyn_name = clean_field(cc.convert(dyn_raw)) if dyn_raw else "五代"
            dyn_name = DYNASTY_RENAME.get(dyn_name, dyn_name)
            did = None
            if dyn_name:
                did = dynasties.get(dyn_name)
                if did is None:
                    did = len(dynasties) + 1
                    dynasties[dyn_name] = did
                dynasty_counts[did] += 1
                author_dynasty[aid][did] += 1

            ci = r.get("collection_info")
            cid = None
            if ci:
                raw_key = json.dumps(ci, ensure_ascii=False, sort_keys=True)
                key = coll_cache.get(raw_key)
                if key is None:
                    key = (
                        clean_field(cc.convert(str(ci.get("collection") or ""))),
                        clean_field(cc.convert(str(ci.get("volume") or ""))) or None,
                        clean_field(cc.convert(str(ci.get("section") or ""))) or None,
                        clean_field(cc.convert(str(ci.get("chapter") or ""))) or None,
                    )
                    coll_cache[raw_key] = key
                cid = collections.get(key)
                if cid is None:
                    cid = len(collections) + 1
                    collections[key] = cid

            raw_uuid = r.get("uuid") or ""
            try:
                ub = uuidlib.UUID(raw_uuid).bytes
            except Exception:
                invalid_uuid += 1
                ub = raw_uuid.encode("utf-8")[:16].ljust(16, b"\x00")

            poem_rows.append((pid, ub, title, aid, did, cid, content))
            fts_rows.append((pid, bigrams(title), bigrams(content)))
            uuid_to_pid[ub.hex()] = pid
            dg = content_digest(content)
            if dg:
                seen_digests.add(dg)

            all_out_chars.update(title)
            all_out_chars.update(content)

        con.executemany(insert_poem, poem_rows)
        con.executemany(insert_fts, fts_rows)
        con.commit()
        if fi % 50 == 0 or fi == len(files):
            print(f"  [{fi:3d}/{len(files)}] {pid:7d} records  {time.time()-t0:6.1f}s", flush=True)

    print(f"  loaded {pid} poems in {time.time()-t0:.1f}s; inserting dictionaries ...", flush=True)

    # ---- 补遗: chinese-poetry 真缺条目 (杜牧《清明》) + 毛泽东诗词 126 首 ----
    supplement_records = 0
    for supp_file in SUPPLEMENT_FILES:
        if not supp_file.exists():
            continue
        for s in json.loads(supp_file.read_text(encoding="utf-8")):
            pid += 1
            supplement_records += 1
            title = normalize_title(cc.convert(s.get("title") or ""))
            content = normalize_content(cc.convert(s.get("content") or ""))
            author = clean_field(cc.convert(s.get("author") or ""))
            aid = authors.get(author)
            if aid is None:
                aid = len(authors) + 1
                authors[author] = aid
            author_counts[aid] += 1
            dyn_name = clean_field(cc.convert(s.get("dynasty") or "")) or None
            dyn_name = DYNASTY_RENAME.get(dyn_name, dyn_name) if dyn_name else None
            did = None
            if dyn_name:
                did = dynasties.get(dyn_name)
                if did is None:
                    did = len(dynasties) + 1
                    dynasties[dyn_name] = did
                dynasty_counts[did] += 1
                author_dynasty[aid][did] += 1
            key = (
                clean_field(cc.convert(s.get("collection") or "补遗")) or "补遗",
                clean_field(cc.convert(s.get("volume") or "")) or None,
                clean_field(cc.convert(s.get("section") or "")) or None,
                clean_field(cc.convert(s.get("chapter") or "")) or None,
            )
            cid = collections.get(key)
            if cid is None:
                cid = len(collections) + 1
                collections[key] = cid
            ub = hashlib.md5(f"supplement|{title}|{author}|{content}".encode("utf-8")).digest()
            con.execute(insert_poem, (pid, ub, title, aid, did, cid, content))
            con.execute(insert_fts, (pid, bigrams(title), bigrams(content)))
            uuid_to_pid[ub.hex()] = pid
            dg = content_digest(content)
            if dg:
                seen_digests.add(dg)
            all_out_chars.update(title)
            all_out_chars.update(content)
        con.commit()
        print(f"  supplement {supp_file.name}: cumulative +{supplement_records} poems", flush=True)

    # ---- 补充 xiu-ze/Poetry (Chinese-Poetry-Corpus) 先秦至清: 仅追加现有库没有的篇目 ----
    xiuze_total = 0
    xiuze_added = 0
    xiuze_dup_existing = 0
    xiuze_dup_self = 0
    xiuze_skipped = 0
    xiuze_cipai = 0
    xiuze_by_dyn: Counter = Counter()
    xiuze_cipai_added: Counter = Counter()
    if XIUZE_DIR.is_dir():
        print("  loading xiu-ze dataset ...", flush=True)
        known_cipai = set()
        if CIPAI_FILE.exists():
            known_cipai = set(json.loads(CIPAI_FILE.read_text(encoding="utf-8")).get("poems", {}).values())
        insert_poem_xz = (
            "INSERT INTO poems(id, uuid, title, author_id, dynasty_id, collection_id, content, cipai) "
            "VALUES (?,?,?,?,?,?,?,?)"
        )
        xiuze_seen: set[bytes] = set()
        batch_poem = []
        batch_fts = []
        for fn in XIUZE_FILES:
            path = XIUZE_DIR / fn
            if not path.exists():
                print(f"    WARNING missing {fn}", flush=True)
                continue
            with open(path, encoding="utf-8-sig", newline="") as fh:
                rd = csv.reader(fh)
                header = next(rd, None)
                for row in rd:
                    if len(row) != 5:
                        xiuze_skipped += 1
                        continue
                    xiuze_total += 1
                    title = normalize_title(cc.convert(row[0].strip()))
                    dyn_name = clean_field(cc.convert(row[1].strip()))
                    dyn_name = DYNASTY_RENAME.get(dyn_name, dyn_name)
                    author = clean_field(cc.convert(row[2].strip()))
                    genre = row[3].strip()
                    content = clean_xiuze_content(cc.convert(row[4].strip()))
                    dg = content_digest(content)
                    if not title or not author or not dg:
                        xiuze_skipped += 1
                        continue
                    if dg in seen_digests:
                        xiuze_dup_existing += 1
                        continue
                    if dg in xiuze_seen:
                        xiuze_dup_self += 1
                        continue
                    xiuze_seen.add(dg)
                    seen_digests.add(dg)
                    content = normalize_content(split_sentence_lines(content))

                    did = dynasties.get(dyn_name)
                    if did is None:
                        did = len(dynasties) + 1
                        dynasties[dyn_name] = did
                    dynasty_counts[did] += 1
                    xiuze_by_dyn[dyn_name] += 1

                    aid = authors.get(author)
                    if aid is None:
                        aid = len(authors) + 1
                        authors[author] = aid
                    author_counts[aid] += 1
                    author_dynasty[aid][did] += 1

                    cipai = None
                    if genre == "词":
                        cp = extract_cipai_from_title(title)
                        if cp and cp in known_cipai:
                            cipai = cp
                            xiuze_cipai += 1
                            xiuze_cipai_added[cp] += 1

                    pid += 1
                    ub = hashlib.blake2b(
                        f"xiuze|{title}|{author}|{content}".encode("utf-8"), digest_size=16
                    ).digest()
                    batch_poem.append((pid, ub, title, aid, did, None, content, cipai))
                    batch_fts.append((pid, bigrams(title), bigrams(content)))
                    all_out_chars.update(title)
                    all_out_chars.update(content)
                    xiuze_added += 1
                    if len(batch_poem) >= 20000:
                        con.executemany(insert_poem_xz, batch_poem)
                        con.executemany(insert_fts, batch_fts)
                        batch_poem.clear()
                        batch_fts.clear()
        if batch_poem:
            con.executemany(insert_poem_xz, batch_poem)
            con.executemany(insert_fts, batch_fts)
        con.commit()
        print(f"  xiu-ze: total {xiuze_total}, added {xiuze_added}, dup-existing {xiuze_dup_existing}, "
              f"dup-self {xiuze_dup_self}, skipped {xiuze_skipped}, cipai {xiuze_cipai} "
              f"({len(xiuze_cipai_added)} kinds)", flush=True)
        print(f"  xiu-ze added by dynasty: {dict(xiuze_by_dyn.most_common())}", flush=True)

    con.executemany(
        "INSERT INTO dynasties(id, name, poem_count) VALUES (?,?,?)",
        [(i, n, dynasty_counts.get(i, 0)) for n, i in dynasties.items()],
    )
    dyn_names = {i: n for n, i in dynasties.items()}

    # ---- 作者简介 (chinese-poetry 全唐诗/全宋诗作者小传 + 全宋词词人简介) ----
    bios = json.loads(BIOS_FILE.read_text(encoding="utf-8")) if BIOS_FILE.exists() else {}
    author_rows = []
    bio_count = 0
    for name, aid in authors.items():
        dc = author_dynasty.get(aid)
        did = dc.most_common(1)[0][0] if dc else None
        bio = None
        b = bios.get(name)
        if b:
            if b.get("manual"):
                bio = b["manual"]
            else:
                dyn_name = dyn_names.get(did)
                if dyn_name == "唐":
                    bio = b.get("tang") or b.get("ci") or b.get("song")
                elif dyn_name == "宋":
                    bio = b.get("ci") or b.get("song") or b.get("tang")
        if bio:
            bio_count += 1
        author_rows.append((aid, name, did, author_counts.get(aid, 0), bio))
    con.executemany("INSERT INTO authors(id, name, dynasty_id, poem_count, bio) VALUES (?,?,?,?,?)", author_rows)
    print(f"  authors: {len(author_rows)} (bio: {bio_count})", flush=True)
    con.executemany(
        "INSERT INTO collections(id, collection, volume, section, chapter) VALUES (?,?,?,?,?)",
        [(i, k[0], k[1], k[2], k[3]) for k, i in collections.items()],
    )

    # ---- 词牌名: 通过内容比对 全宋词/花间集/南唐/纳兰/毛词 得到的权威映射 (按 uuid 对齐) ----
    cipai_count = 0
    if CIPAI_FILE.exists():
        cmap = json.loads(CIPAI_FILE.read_text(encoding="utf-8")).get("poems", {})
        rows = []
        for uuid_hex, name in cmap.items():
            p = uuid_to_pid.get(uuid_hex)
            if p is not None:
                rows.append((name, p))
        con.executemany("UPDATE poems SET cipai = ? WHERE id = ?", rows)
        cipai_count = len(rows)
        print(f"  cipai: {cipai_count} poems", flush=True)
    con.execute(
        "INSERT INTO cipai_stats(name, poem_count) "
        "SELECT cipai, count(*) FROM poems WHERE cipai IS NOT NULL GROUP BY cipai"
    )

    con.executescript(INDEX_SQL)

    # ---- 平仄 (chinese-poetry strains, 2bit/字 打包, 260k+ 首) ----
    pingze_count = 0
    if PINGZE_FILE.exists():
        raw = PINGZE_FILE.read_bytes()
        rows = []
        pos = 0
        prev_id = 0
        n_raw = len(raw)
        while pos < n_raw:
            shift = 0
            val = 0
            while True:
                byte = raw[pos]
                pos += 1
                val |= (byte & 0x7F) << shift
                if byte < 0x80:
                    break
                shift += 7
            poem_id = prev_id + val
            prev_id = poem_id
            shift = 0
            blen = 0
            while True:
                byte = raw[pos]
                pos += 1
                blen |= (byte & 0x7F) << shift
                if byte < 0x80:
                    break
                shift += 7
            rows.append((poem_id, sqlite3.Binary(raw[pos:pos + blen])))
            pos += blen
        con.executemany("INSERT INTO poem_pingze(poem_id, data) VALUES (?,?)", rows)
        pingze_count = len(rows)
        print(f"  pingze: {pingze_count} poems ({len(raw)/1048576:.2f} MiB packed)", flush=True)

    # ---- 异文 (与 chinese-poetry 各版本的差异字) ----
    variants_count = 0
    if VARIANTS_FILE.exists():
        vd = json.loads(VARIANTS_FILE.read_text(encoding="utf-8"))["poems"]
        rows = []
        missing_uuid = 0
        for uuid_hex, entries in vd.items():
            poem_id = uuid_to_pid.get(uuid_hex)
            if poem_id is None:
                missing_uuid += 1
                continue
            lines = []
            for codes, ops in entries:
                names = "、".join(VARIANT_SOURCE_NAMES[c] for c in codes if c in VARIANT_SOURCE_NAMES)
                lines.append(f"{names}|{ops}")
            rows.append((poem_id, "\n".join(lines)))
        con.executemany("INSERT INTO poem_variants(poem_id, data) VALUES (?,?)", rows)
        variants_count = len(rows)
        print(f"  variants: {variants_count} poems (unmatched uuid: {missing_uuid})", flush=True)

    # 逐字 繁->简 映射
    tmap = convert_t2s_map(cc)
    con.executemany("INSERT INTO t2s_map(src, dst) VALUES (?,?)", list(tmap.items()))
    print(f"  t2s_map: {len(tmap)} chars", flush=True)

    # 近似检测残留繁体: 转换后的文本里, 若某字单独再过一次 t2s 会变化, 说明它可能是繁体残留
    for ch, cnt in all_out_chars.items():
        if not is_token_char(ch) or ch.isascii():
            continue
        try:
            out = cc.convert(ch)
        except Exception:
            continue
        if out != ch:
            trad_left[ch] = cnt

    con.execute("INSERT INTO poem_fts(poem_fts) VALUES('optimize')")
    con.commit()
    con.execute("VACUUM")
    con.execute("ANALYZE")
    con.commit()

    # 元信息写入数据库
    meta = {
        "version": str(DB_VERSION),
        "records": str(pid),
        "supplement": str(supplement_records),
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "open-chinese/poetry-collection@9005ef8 volumes/ + chinese-poetry/chinese-poetry@b8594f81 + Sam-byte1/jinzhao-android@6eb0f0ee (毛泽东诗词) + xiu-ze/Poetry@" + XIUZE_COMMIT[:8] + " (先秦至清)",
        "xiuze_commit": XIUZE_COMMIT,
        "xiuze_added": str(xiuze_added),
        "converter": "OpenCC t2s",
    }
    con.executemany("INSERT OR REPLACE INTO meta(key, value) VALUES (?,?)", list(meta.items()))
    con.commit()

    # ------------------------- 校验 -------------------------
    print("\n=== 校验 ===", flush=True)
    # 注: contentless FTS5 表不支持 count(*) / 全表扫描, 只能通过 MATCH 访问
    counts = {
        "poems": con.execute("SELECT count(*) FROM poems").fetchone()[0],
        "authors": con.execute("SELECT count(*) FROM authors").fetchone()[0],
        "dynasties": con.execute("SELECT count(*) FROM dynasties").fetchone()[0],
        "collections": con.execute("SELECT count(*) FROM collections").fetchone()[0],
        "bios": con.execute("SELECT count(*) FROM authors WHERE bio IS NOT NULL").fetchone()[0],
        "pingze": con.execute("SELECT count(*) FROM poem_pingze").fetchone()[0],
        "variants": con.execute("SELECT count(*) FROM poem_variants").fetchone()[0],
        "cipai_poems": con.execute("SELECT count(*) FROM poems WHERE cipai IS NOT NULL").fetchone()[0],
        "cipai_kinds": con.execute("SELECT count(*) FROM cipai_stats").fetchone()[0],
        "xiuze_added": xiuze_added,
    }
    print("  counts:", counts)
    print("  dynasties:", con.execute("SELECT id, name, poem_count FROM dynasties ORDER BY id").fetchall())
    print("  top cipai:", con.execute("SELECT name, poem_count FROM cipai_stats ORDER BY poem_count DESC, name ASC LIMIT 8").fetchall())
    assert counts["poems"] == raw_records + supplement_records + xiuze_added, "poems count mismatch"
    assert counts["pingze"] == pingze_count and counts["variants"] == variants_count
    print("  补缺 (杜牧《清明》等):", con.execute(
        "SELECT p.title, a.name, d.name, c.collection, p.content FROM poems p "
        "JOIN authors a ON a.id=p.author_id LEFT JOIN dynasties d ON d.id=p.dynasty_id "
        "LEFT JOIN collections c ON c.id=p.collection_id WHERE p.id > ? AND p.id <= ?",
        (raw_records, raw_records + supplement_records)).fetchall())
    print("  平仄样例:", con.execute("SELECT poem_id, hex(data) FROM poem_pingze LIMIT 1").fetchone())
    print("  异文样例:", con.execute("SELECT poem_id, data FROM poem_variants LIMIT 2").fetchall())
    print("  简介样例:", con.execute("SELECT name, substr(bio,1,50) FROM authors WHERE bio IS NOT NULL AND name='苏轼'").fetchone())
    if raw_records == EXPECTED_RECORDS:
        print("  records == 369597 ✓")
    else:
        print(f"  WARNING: records={raw_records} != expected {EXPECTED_RECORDS}")
    print(f"  raw records={raw_records}, empty titles={empty_title}, empty contents={empty_content}, invalid uuid={invalid_uuid}")
    print("  integrity:", con.execute("PRAGMA integrity_check").fetchone()[0])
    try:
        con.execute("INSERT INTO poem_fts(poem_fts, rank) VALUES('integrity-check', 1)")
        print("  fts integrity-check: ok")
    except Exception as e:
        print("  fts integrity-check skipped:", e)

    # FTS 与 LIKE 对拍
    def fts_query(terms):
        expr_parts = []
        for term in terms:
            toks = bigrams(term).split()
            if not toks:
                return [], 0.0
            expr_parts.append(" AND ".join('"%s"' % t for t in toks))
        expr = " AND ".join("(%s)" % p for p in expr_parts)
        where = " AND ".join("(p.title LIKE ? OR p.content LIKE ?)" for _ in terms)
        params = [expr] + [f"%{t}%" for t in terms for _ in (0, 1)]
        t = time.time()
        rows = con.execute(
            "SELECT p.id FROM poem_fts JOIN poems p ON p.id = poem_fts.rowid "
            "WHERE poem_fts MATCH ? AND " + where + " ORDER BY p.id", params
        ).fetchall()
        return [r[0] for r in rows], (time.time() - t) * 1000

    def like_query(terms):
        where = " AND ".join("(title LIKE ? OR content LIKE ?)" for _ in terms)
        params = [f"%{t}%" for t in terms for _ in (0, 1)]
        t = time.time()
        rows = con.execute("SELECT id FROM poems WHERE " + where + " ORDER BY id", params).fetchall()
        return [r[0] for r in rows], (time.time() - t) * 1000

    print("\n  FTS vs LIKE 对拍 (desktop SQLite):")
    for terms in (["明月"], ["春风"], ["相思"], ["静夜思"], ["复照青苔"], ["明月", "故乡"], ["不见人"]):
        a, ta = fts_query(terms)
        b, tb = like_query(terms)
        ok = a == b
        print(f"    {'+'.join(terms):10s} fts={len(a):5d} ({ta:6.2f} ms)  like={len(b):5d} ({tb:6.1f} ms)  {'OK' if ok else 'MISMATCH'}")
        assert ok, f"FTS/LIKE mismatch for {terms}"

    print("\n  残留繁体(近似, 前 20):")
    print("   ", "".join(ch for ch, _ in trad_left.most_common(20)), f"(共 {len(trad_left)} 种, {sum(trad_left.values())} 次)")

    row = con.execute(
        "SELECT p.title, a.name, d.name, p.content FROM poems p JOIN authors a ON a.id=p.author_id "
        "LEFT JOIN dynasties d ON d.id=p.dynasty_id WHERE p.id = 54500"
    ).fetchone()
    print("\n  样例:", row)
    con.close()

    # ------------------------- 输出 -------------------------
    db_size = out_path.stat().st_size
    with open(out_path, "rb") as fh:
        db_bytes = fh.read()
    sha = hashlib.sha256(db_bytes).hexdigest()
    print(f"\ndb: {out_path}  {db_size/1048576:.1f} MiB  sha256={sha[:16]}...")

    if skip_brotli:
        print("skip brotli")
        return

    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    br_path = ASSET_DIR / "poetry.db.br"
    t = time.time()
    # 优先使用 CLI (流式, 内存占用低), 否则用 python brotli
    cli = "/opt/homebrew/bin/brotli"
    if os.path.exists(cli):
        with open(br_path, "wb") as out_fh:
            subprocess.run([cli, "-q", "11", "-f", "-c", str(out_path)], stdout=out_fh, check=True)
    else:
        with open(br_path, "wb") as out_fh:
            out_fh.write(brotli.compress(db_bytes, quality=11))
    br_size = br_path.stat().st_size
    print(f"asset: {br_path}  {br_size/1048576:.1f} MiB  ({time.time()-t:.1f}s)")

    meta_path = ASSET_DIR / "poetry.db.meta"
    meta_path.write_text(
        f"version={DB_VERSION}\nsize={db_size}\nsha256={sha}\nrecords={pid}\n",
        encoding="utf-8",
    )
    print(f"meta : {meta_path}")
    print(f"done in {time.time()-t0:.1f}s")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--skip-brotli", action="store_true")
    args = ap.parse_args()
    build(args.input, args.out, args.skip_brotli)


if __name__ == "__main__":
    main()
