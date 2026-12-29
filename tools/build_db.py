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
import unicodedata
import uuid as uuidlib
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import brotli
import opencc

import poem_rules as PR
import cipai_format as CF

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
CIPAI_PATTERNS_FILE = DATA_DIR / "cipai_patterns.json"   # 龙榆生/钦定词谱排版模板 (tools/build_cipai_patterns.py 生成)
NALAN_FILE = DATA_DIR / "cp_nalan.json"            # chinese-poetry 纳兰词(按原段落补全标点)
PUNCT_FIXES_FILE = DATA_DIR / "punct_fixes.json"   # 个别旧版缺标点篇目的手工校正(正文 token 指纹 -> 规范标点正文)
ERRATUM_FILE = DATA_DIR / "erratum.json"           # 校验失败篇目的勘误(按 poem_id 校正 title/content/cipai/genre; 数据来自古籍/权威站点)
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
DB_VERSION = 9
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


TITLE_OCR_FIXES = {
    "蝶恋1925花": "蝶恋花",
    "—剪梅": "一剪梅",
    "二\uf92c神": "二郎神",
    "䔍山溪": "蓦山溪",
    "凤凰昼上忆吹箫": "凤凰台上忆吹箫",
}


def normalize_title(t: str) -> str:
    t = re.sub(r"\s+", " ", t or "").strip()
    for bad, good in TITLE_OCR_FIXES.items():
        t = t.replace(bad, good)
    # 词牌名前后夹带的 OCR 数字(如「309月华清」)
    t = re.sub(r"^\d+(?=[\u4e00-\u9fff])", "", t)
    return t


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
    return PR.extract_cipai_prefix(title)


# 旧版 xiu-ze 替换时跳过的体裁(曲/文/联等另行处理, 避免改动其特殊标点)
XIUZE_REPLACE_EXCLUDE = {"曲", "联", "文", "赋", "辞赋", "偈颂", "赞", "琴操", "鼓吹曲"}
PROSE_GENRES = {"赋", "文", "赞", "铭", "颂", "偈颂", "联", "其他", "新诗"}


def load_known_cipai() -> set:
    if not CIPAI_FILE.exists():
        return set()
    vals = json.loads(CIPAI_FILE.read_text(encoding="utf-8")).get("poems", {}).values()
    # 过滤原映射中个别被截断成单字的错误词牌名(如「大」「红」)
    return {v for v in vals if isinstance(v, str) and len(v) >= 2}


def load_pingze_ids(path: Path) -> set:
    """只解析 poem_pingze 里的 poem_id 集合(用于判断旧库某首是否有平仄行数据)。"""
    if not path.exists():
        return set()
    raw = path.read_bytes()
    ids = set()
    pos = 0
    prev = 0
    n = len(raw)
    while pos < n:
        shift = 0
        val = 0
        while True:
            b = raw[pos]
            pos += 1
            val |= (b & 0x7F) << shift
            if b < 0x80:
                break
            shift += 7
        poem_id = prev + val
        prev = poem_id
        shift = 0
        blen = 0
        while True:
            b = raw[pos]
            pos += 1
            blen |= (b & 0x7F) << shift
            if b < 0x80:
                break
            shift += 7
        ids.add(poem_id)
        pos += blen
    return ids


def _nalan_key(title: str, cc: opencc.OpenCC) -> str:
    return re.sub(r"[\s·・•．.]+", "", cc.convert(title or "")).replace("著", "着")


def load_nalan_index(cc: opencc.OpenCC) -> dict:
    if not NALAN_FILE.exists():
        return {}
    src = json.loads(NALAN_FILE.read_text(encoding="utf-8"))
    idx = {}
    for r in src:
        paras = []
        for p in r.get("para") or []:
            pp = re.sub(r"\s+", "", cc.convert((p or "").replace("\xa0", " ")).strip())
            if pp:
                paras.append(pp)
        key = _nalan_key(r.get("title") or "", cc)
        if key and paras:
            idx[key] = paras
    return idx


def repair_nalan_content(title: str, content: str, nalan_index: dict, cc: opencc.OpenCC) -> str:
    """按 chinese-poetry 纳兰词原段落边界给旧版(无句末标点)补上标点与换行, 保留旧版用字。"""
    paras = nalan_index.get(_nalan_key(title, cc))
    if not paras:
        return content
    old_tokens = [ch for ch in content if PR.is_poem_char(ch)]
    lens = []
    marks = []
    for p in paras:
        n = sum(1 for ch in p if PR.is_poem_char(ch))
        if not n:
            continue
        lens.append(n)
        marks.append(p[-1] if p[-1] in "。！？；：" else "。")
    if not lens or sum(lens) != len(old_tokens):
        return content
    out = []
    pos = 0
    pi = 0
    cum = 0
    for ch in content:
        if PR.is_poem_char(ch):
            out.append(ch)
            pos += 1
            if pi < len(lens) and pos == cum + lens[pi]:
                cum += lens[pi]
                out.append(marks[pi])
                pi += 1
        elif ch in "\n\r":
            continue
        elif "\u2460" <= ch <= "\u2473" or "\u3251" <= ch <= "\u325f":
            continue  # 去掉脚注圈号
        else:
            out.append(ch)
    return normalize_content(split_sentence_lines("".join(out)))


def infer_cipai_from_title(title, content, longyu, couyun, require_match=True):
    """旧库中未进词牌映射的唐五代词: 标题即词牌且正文结构能匹配词谱时补判为词。"""
    if PR.title_marker_genre(title):
        return None
    head = re.split(r"[\s·・]+", (title or "").strip(), 1)[0]
    if not head:
        return None
    pats = longyu.get(head) or couyun.get(head)
    target = head
    if not pats:
        for alt in CF.ALIASES.get(head, []):
            pats = longyu.get(alt) or couyun.get(alt)
            if pats:
                target = alt
                break
    if not pats:
        return None
    if require_match:
        toks, _ = CF.tokenize_content(content)
        if not any(t[1] == len(toks) for t in pats):
            return None
    return target


CIPAI_EXTRA_NAMES = {"金风玉露相逢曲", "𦶟心香", "爇心香", "慢卷䌷", "慢卷紬", "幔卷䌷", "祔陵歌"}
# 同一词牌的异名/OCR 常见写法归并到规范词牌名
CIPAI_CANON = {
    "重叠金": "菩萨蛮",
    "大江东去": "念奴娇",
    "金风玉露相逢曲": "鹊桥仙",
    "渔父词": "渔父",
    "渔父图": "渔父",
    "渔父歌": "渔父",
    "渔歌": "渔父",
    "渔父乐": "渔父",
    "导引曲": "导引",
    "探春": "探春慢",
}
# 这些是组诗/总题的一部分而非词牌名, 不能作为词牌匹配
CIPAI_BAD_NAMES = {
    "发引", "导引曲", "明堂", "陵歌", "虞主回京四首", "嘉祐元年四曲", "嘉祐七年四曲",
    "祫享太庙", "亲耕籍田四首", "亲耕藉田四首", "祔庙导引一首", "郊祀大礼四首",
    "高宗祀大礼鼓吹歌曲五首", "宁宗郊祀大礼四首", "治平二年南郊鼓吹歌曲四曲",
    "天圣二年南郊鼓吹歌曲三曲", "籍田明道二年四曲", "藉田明道二年四曲",
    "元丰二年慈圣光献皇后发引四首", "八年神宗灵驾发引四首", "庄献明肃皇后恭谢太庙",
    "高宗梓宫发引三首", "显仁皇后上同发引三首", "宁宗皇帝发引三首",
}
CIPAI_BAD_RE = re.compile(r"(其[一二三四五六七八九十百]+$|[一二三四五六七八九十百千\d]+(?:首|曲|阕|章|篇|回)$|第[一二三四五六七八九十\d]+体$)")
CIPAI_SERIAL_RE = re.compile(r"(?:[一二三四五六七八九十百千\d]+(?:首|阕|章|曲)|其[一二三四五六七八九十]+)$")
# 词谱格律回推词牌时, 同格异名时的优先规范名
CIPAI_INFER_PREFER = [
    "水调歌头", "水龙吟", "沁园春", "蝶恋花", "念奴娇", "减字木兰花", "望江南",
    "渔父", "相见欢", "导引", "天仙子", "柳梢青", "添声杨柳枝", "长亭怨慢",
    "探春慢", "浣溪沙", "菩萨蛮", "满江红", "临江仙", "西江月", "鹧鸪天",
]


def canonical_cipai_name(name, known_set=None):
    if not name:
        return name
    n = CIPAI_CANON.get(name, name)
    if n != name:
        return n
    base = CIPAI_SERIAL_RE.sub("", n)
    if base != n and len(base) >= 2 and (known_set is None or base in known_set):
        n = CIPAI_CANON.get(base, base)
    return n


def build_cipai_matcher(longyu, couyun, known_cipai, extra_weak=None):
    """返回 (known_set, sorted_names); 用于从标题任意位置识别词牌名。"""
    raw = set(known_cipai) | set(longyu) | set(couyun) | set(CF.ALIASES) | CIPAI_EXTRA_NAMES
    names = set()
    for n in raw:
        if not isinstance(n, str) or len(n) < 2:
            continue
        if n in CIPAI_BAD_NAMES or CIPAI_BAD_RE.search(n):
            continue
        names.add(canonical_cipai_name(n))
    return names, sorted(names, key=len, reverse=True)


def build_template_index(longyu, couyun):
    """词谱格律索引: (总字数, 标点边界元组) -> 可能词牌名集合。"""
    index = defaultdict(set)
    for byname in (longyu, couyun):
        for name, pats in byname.items():
            for lines, total in pats:
                bounds = tuple(sorted(CF._template_clause_positions((lines, total))))
                index[(total, bounds)].add(name)
    return index


def infer_cipai_from_content(content, template_index):
    """按词谱格律(字数 + 句读位置完全一致)回推词牌; 仅用于来源标为「词」但标题缺词牌的作品。"""
    toks, bounds = CF.tokenize_content(content)
    names = template_index.get((len(toks), tuple(sorted(bounds))))
    if not names:
        return None
    for n in CIPAI_INFER_PREFER:
        if n in names:
            return canonical_cipai_name(n)
    for n in sorted(names, key=lambda x: (len(x), x)):
        return canonical_cipai_name(n)
    return None


def extract_cipai_from_title(title, known_set, sorted_names, longyu=None, couyun=None):
    """从标题中识别词牌名: 先按分隔符各段精确匹配, 再在整串标题中做最长子串匹配。

    支持「题水仙册子十二首 望江南 其一」「追和…其一 点绛唇」「明词总集…临江仙·…」
    以及 `凌歊/金人捧露盘`、`原注…鬲溪梅令` 等含别名/前缀的复杂标题。
    """
    t = normalize_title(title or "")
    if not t:
        return None
    if longyu is None:
        longyu = {}
    if couyun is None:
        couyun = {}
    parts = [p.strip() for p in re.split(r"[\s·・•．./／:：,，;；]+", t) if p.strip()]
    for p in parts:
        c = canonical_cipai_name(p, known_set)
        if c in known_set:
            return c
        q = re.sub(r"[（(].*$", "", p).strip()
        c = canonical_cipai_name(q, known_set)
        if c in known_set:
            return c
    for name in sorted_names:
        if len(name) >= 2 and name in t:
            pats = longyu.get(name) or couyun.get(name)
            if pats and len(name) < 3:
                continue
            return canonical_cipai_name(name, known_set)
    return None


def scan_xiuze(cc: opencc.OpenCC, known_cipai: set):
    """预扫描 xiu-ze CSV: 正文指纹 -> (标题, 朝代, 作者, 体裁, 按句分行的正文)。

    同时提炼 xiu-ze「词」标题前缀作为补充词牌名(用于旧库中缺失的词牌)。
    """
    xiuze_map = {}
    total = 0
    skipped = 0
    dup_internal = 0
    cipai_names = set()
    if not XIUZE_DIR.is_dir():
        return xiuze_map, total, skipped, dup_internal, cipai_names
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
                    skipped += 1
                    continue
                total += 1
                title = normalize_title(cc.convert(row[0].strip()))
                dyn_name = clean_field(cc.convert(row[1].strip()))
                dyn_name = DYNASTY_RENAME.get(dyn_name, dyn_name)
                author = clean_field(cc.convert(row[2].strip()))
                genre = row[3].strip()
                raw_content = clean_xiuze_content(cc.convert(row[4].strip()))
                dg = content_digest(raw_content)
                if not title or not author or not dg:
                    skipped += 1
                    continue
                if genre == "词":
                    cp = PR.extract_cipai_prefix(title)
                    if cp:
                        cipai_names.add(cp)
                if dg in xiuze_map:
                    dup_internal += 1
                    continue
                content = normalize_content(split_sentence_lines(raw_content))
                xiuze_map[dg] = (title, dyn_name, author, genre, content)
    return xiuze_map, total, skipped, dup_internal, cipai_names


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
  cipai         TEXT,
  genre         TEXT
);

-- 结构校验: 仅存未通过「体裁结构校验规则」的篇目 (issues 为逗号分隔的问题码, 见 tools/poem_rules.py)
CREATE TABLE poem_validation (
  poem_id INTEGER PRIMARY KEY,
  issues  TEXT NOT NULL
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
CREATE INDEX idx_poems_genre     ON poems(genre);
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
    validation_rows: list = []         # (poem_id, "issue1,issue2")
    validation_issue_counts: Counter = Counter()
    validation_samples: dict = defaultdict(list)
    repair_stats: Counter = Counter()
    genre_counts: Counter = Counter()
    format_stats: Counter = Counter()
    replaced_content_ids: set[int] = set()   # 勘误替换正文的旧库/补遗篇目 (异文/平仄需重算或跳过)
    stale_pingze_ids: set[int] = set()      # 勘误后正文分行字数变化的旧库篇目 (旧平仄行对齐失效)
    dropped_old = 0
    dropped_supp = 0
    dropped_xiuze = 0

    pid = 0
    uuid_to_pid: dict[str, int] = {}
    conv_author_cache: dict[str, str] = {}
    trad_left = Counter()          # 转换后仍可被 t2s 改变的字符(近似衡量残留繁体)
    all_out_chars = Counter()
    raw_records = 0
    empty_title = 0
    empty_content = 0
    invalid_uuid = 0

    # 预加载: xiu-ze 语料(去重/体裁提示/标点模板)、平仄 poem_id、纳兰词原段落、手工标点校正
    print("  scanning xiu-ze dataset ...", flush=True)
    cipai_meta = json.loads(CIPAI_FILE.read_text(encoding="utf-8")) if CIPAI_FILE.exists() else {}
    uuid_cipai_map = cipai_meta.get("poems", {})
    known_cipai = load_known_cipai()
    longyu_patterns, couyun_patterns = CF.load_patterns_file(CIPAI_PATTERNS_FILE)
    xiuze_map, xiuze_total, xiuze_scan_skipped, xiuze_dup_internal, xiuze_cipai_names = scan_xiuze(cc, known_cipai)
    known_cipai_all = known_cipai | xiuze_cipai_names
    cipai_known_set, cipai_sorted_names = build_cipai_matcher(longyu_patterns, couyun_patterns, known_cipai_all)
    cipai_template_index = build_template_index(longyu_patterns, couyun_patterns)
    print(f"  cipai patterns: longyu {len(longyu_patterns)} names, couyun {len(couyun_patterns)} names"
          + ("" if longyu_patterns else "  WARNING: tools/data/cipai_patterns.json missing!"), flush=True)
    print(f"  xiu-ze scanned: raw {xiuze_total}, unique {len(xiuze_map)}, "
          f"skipped {xiuze_scan_skipped}, internal-dup {xiuze_dup_internal}, "
          f"cipai-names {len(known_cipai_all)} ({time.time()-t0:.1f}s)", flush=True)
    pingze_ids = load_pingze_ids(PINGZE_FILE)
    nalan_index = load_nalan_index(cc)
    punct_fixes = json.loads(PUNCT_FIXES_FILE.read_text(encoding="utf-8")) if PUNCT_FIXES_FILE.exists() else {}
    erratum_raw = json.loads(ERRATUM_FILE.read_text(encoding="utf-8")) if ERRATUM_FILE.exists() else {}
    errata = {int(k): v for k, v in (erratum_raw.get("poems") or {}).items()}
    errata_xiuze = erratum_raw.get("xiuze") or {}
    author_aliases = erratum_raw.get("author_aliases") or {}
    author_dynasties = erratum_raw.get("author_dynasties") or {}
    drop_poem_ids = {int(x) for x in (erratum_raw.get("drop_poem_ids") or [])}
    print(f"  preload: pingze_ids {len(pingze_ids)}, nalan src {len(nalan_index)}, punct fixes {len(punct_fixes)}, "
          f"errata old/supp {len(errata)}, xiuze {len(errata_xiuze)}, aliases {len(author_aliases)}, "
          f"dynasty fixes {len(author_dynasties)}, drop ids {len(drop_poem_ids)}", flush=True)

    insert_poem = (
        "INSERT INTO poems(id, uuid, title, author_id, dynasty_id, collection_id, content, cipai, genre) "
        "VALUES (?,?,?,?,?,?,?,?,?)"
    )
    insert_fts = "INSERT INTO poem_fts(rowid, title, content) VALUES (?,?,?)"

    def validate_and_record(poem_id, genre, title, content, cipai):
        if poem_id in drop_poem_ids:
            return []
        issues = PR.validate_poem(genre, title, content, cipai)
        if issues:
            validation_rows.append((poem_id, ",".join(issues)))
            for i in issues:
                validation_issue_counts[i] += 1
                if len(validation_samples[i]) < 6:
                    validation_samples[i].append((poem_id, title, genre, issues, content[:80]))
        return issues

    def finalize_poem_text(genre, title, content, cipai, is_pz, poem_id):
        """按体裁补全末尾标点并在无平仄数据时规范近体诗分行; 返回最终正文。"""
        nonlocal repair_stats
        if genre not in PROSE_GENRES and genre != "残篇":
            s = content.rstrip()
            if s and PR.is_meter_char(s[-1]):
                s += "。"
                repair_stats["append_period"] += 1
            elif s and s[-1] in "，,、；;：:":
                s = s[:-1] + "。"
                repair_stats["trailing_comma"] += 1
            content = s
            if genre in PR.REGULATED_METERS or genre in ("五言排律", "七言排律"):
                iv0 = PR.validate_poem(genre, title, content, cipai)
                if any(x in iv0 for x in ("sentence_punct", "line_punct", "end_punct")):
                    # 先只修正逗号/句号(保留文字与原有换行, 兼容有平仄数据的篇目)
                    nc = PR.normalize_couplet_punctuation(content)
                    if nc != content and content_digest(nc) == content_digest(content):
                        content = nc
                        repair_stats["couplet_punct"] += 1
                    elif not is_pz:
                        nc = PR.normalize_regulated_punctuation(genre, content)
                        if nc != content and content_digest(nc) == content_digest(content):
                            content = nc
                            repair_stats["norm_reg"] += 1
        return content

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
            author = author_aliases.get(author, author)
            aid = authors.get(author)
            if aid is None:
                aid = len(authors) + 1
                authors[author] = aid
            author_counts[aid] += 1

            dyn_raw = r.get("dynasty")
            # 原库中 460 首无朝代的花间集/南唐词记为五代; 周/晋 并入先秦/魏晋
            dyn_name = clean_field(cc.convert(dyn_raw)) if dyn_raw else "五代"
            dyn_name = DYNASTY_RENAME.get(dyn_name, dyn_name)
            dyn_name = author_dynasties.get(author, dyn_name)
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
            collection_name = None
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
                collection_name = key[0]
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

            # ---- 标点整理 ----
            dg0 = content_digest(content)
            hit = xiuze_map.get(dg0) if dg0 else None
            is_pz = pid in pingze_ids
            if author == "纳兰性德":
                nc = repair_nalan_content(title, content, nalan_index, cc)
                if nc != content:
                    content = nc
                    repair_stats["nalan"] += 1
            elif hit and not (84001 <= pid <= 105503) and not (360 <= fi <= 370):
                xz_title, xz_dyn, xz_author, xz_genre, xz_content = hit
                if xz_genre not in XIUZE_REPLACE_EXCLUDE and not re.search(r"[（(]案", xz_content):
                    if PR.punct_count(xz_content) > PR.punct_count(content):
                        if is_pz:
                            nc = PR.apply_punct_template(content, xz_content)
                            if nc != content and PR.punct_count(nc) > PR.punct_count(content):
                                content = nc
                                repair_stats["pz_template"] += 1
                        else:
                            content = xz_content
                            repair_stats["xz_replace"] += 1
            if not is_pz:
                ap = PR.auto_punctuate_plain(content)
                if ap != content:
                    content = ap
                    repair_stats["auto_punct"] += 1
            # 去掉句末脚注圈号(如 纳兰《卜算子》末尾 ②)
            stripped = re.sub(r"\s*[\u2460-\u2473\u3251-\u325f]+\s*$", "", content)
            if stripped != content:
                content = stripped
            dg_after = content_digest(content)
            fix = punct_fixes.get(dg_after.hex()) if dg_after else None
            if fix:
                content = fix
                repair_stats["punct_fix"] += 1

            # 校验失败篇目的勘误 (按 poem_id; 在分类/排版/校验前应用)
            efix = errata.get(pid)
            fixed_cipai = None
            fixed_genre = None
            if efix:
                if "title" in efix:
                    title = normalize_title(cc.convert(efix["title"]))
                if "content" in efix:
                    pre_content = content
                    content = normalize_content(cc.convert(efix["content"]))
                    if content_digest(content) != content_digest(pre_content):
                        replaced_content_ids.add(pid)
                    if pid in pingze_ids:
                        pre_lines = [PR.han_count(x) for x in pre_content.split("\n")]
                        new_lines = [PR.han_count(x) for x in content.split("\n")]
                        if pre_lines != new_lines:
                            stale_pingze_ids.add(pid)
                if "cipai" in efix:
                    fixed_cipai = efix["cipai"]
                if "genre" in efix:
                    fixed_genre = efix["genre"]
                repair_stats["erratum"] += 1

            # 旧库词卷(84001..105503 五代/全宋词)与纳兰词补充缺失词牌; 同时提前采用词牌映射以正确判定体裁
            cipai = None
            mapped_cp = uuid_cipai_map.get(ub.hex())
            if isinstance(mapped_cp, str) and len(mapped_cp) >= 2:
                cipai = mapped_cp
            if not cipai and (84001 <= pid <= 105503 or author == "纳兰性德"):
                cp = PR.extract_cipai_prefix(title) or PR.match_known_cipai(title, known_cipai_all)
                if cp:
                    cipai = cp
                    repair_stats["cipai_fill"] += 1
            if not cipai:
                cp = infer_cipai_from_title(title, content, longyu_patterns, couyun_patterns)
                if cp:
                    cipai = cp
                    repair_stats["cipai_infer"] += 1
            if not cipai and hit and hit[3] == "词":
                # xiu-ze 标注为词、标题也是词牌但正文为变体/残损的旧库词
                cp = infer_cipai_from_title(title, content, longyu_patterns, couyun_patterns, require_match=False)
                if cp:
                    cipai = cp
                    repair_stats["cipai_clue"] += 1
            if fixed_cipai is not None:
                cipai = fixed_cipai
            if cipai:
                cipai = canonical_cipai_name(cipai, cipai_known_set)
                if len(cipai) < 2:
                    cipai = None

            clue_genre = hit[3] if hit else None
            if fixed_genre is not None:
                genre = fixed_genre
            else:
                genre = PR.classify_poem(
                    title, content, cipai, clue_genre=clue_genre, volume_idx=fi,
                    dynasty=dyn_name, collection=collection_name, author=author, pid=pid,
                )
            content = finalize_poem_text(genre, title, content, cipai, is_pz, pid)
            if genre == "词":
                content, fmt_src = CF.format_ci(content, cipai, title, longyu_patterns, couyun_patterns)
                format_stats[fmt_src] += 1
            validate_and_record(pid, genre, title, content, cipai)
            genre_counts[genre] += 1

            if pid in drop_poem_ids:
                dropped_old += 1
            else:
                poem_rows.append((pid, ub, title, aid, did, cid, content, cipai, genre))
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
            author = author_aliases.get(author, author)
            efix = errata.get(pid)
            fixed_cipai = None
            fixed_genre = None
            if efix:
                if "title" in efix:
                    title = normalize_title(cc.convert(efix["title"]))
                if "content" in efix:
                    pre_content = content
                    content = normalize_content(cc.convert(efix["content"]))
                    if content_digest(content) != content_digest(pre_content):
                        replaced_content_ids.add(pid)
                fixed_cipai = efix.get("cipai")
                fixed_genre = efix.get("genre")
                repair_stats["erratum"] += 1
            aid = authors.get(author)
            if aid is None:
                aid = len(authors) + 1
                authors[author] = aid
            author_counts[aid] += 1
            dyn_name = clean_field(cc.convert(s.get("dynasty") or "")) or None
            dyn_name = DYNASTY_RENAME.get(dyn_name, dyn_name) if dyn_name else None
            dyn_name = author_dynasties.get(author, dyn_name)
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
            cipai = PR.match_known_cipai(title, known_cipai_all) if "·" in title else None
            if fixed_cipai is not None:
                cipai = fixed_cipai
            if fixed_genre is not None:
                genre = fixed_genre
            else:
                genre = PR.classify_poem(
                    title, content, cipai, clue_genre=None, volume_idx=0,
                    dynasty=dyn_name, collection=key[0], author=author, pid=pid,
                )
            content = finalize_poem_text(genre, title, content, cipai, False, pid)
            if genre == "词":
                content, fmt_src = CF.format_ci(content, cipai, title, longyu_patterns, couyun_patterns)
                format_stats[fmt_src] += 1
            validate_and_record(pid, genre, title, content, cipai)
            genre_counts[genre] += 1
            if pid in drop_poem_ids:
                dropped_supp += 1
            else:
                con.execute(insert_poem, (pid, ub, title, aid, did, cid, content, cipai, genre))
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
    xiuze_added = 0
    xiuze_dup_existing = 0
    xiuze_dup_self = xiuze_dup_internal
    xiuze_skipped = xiuze_scan_skipped
    xiuze_cipai = 0
    xiuze_by_dyn: Counter = Counter()
    xiuze_cipai_added: Counter = Counter()
    insert_poem_xz = (
        "INSERT INTO poems(id, uuid, title, author_id, dynasty_id, collection_id, content, cipai, genre) "
        "VALUES (?,?,?,?,?,?,?,?,?)"
    )
    if xiuze_map:
        print("  loading xiu-ze dataset into db ...", flush=True)
        batch_poem = []
        batch_fts = []
        for dg, (title, dyn_name, author, raw_genre, content) in xiuze_map.items():
            if dg in seen_digests:
                xiuze_dup_existing += 1
                continue
            seen_digests.add(dg)
            next_pid = pid + 1
            if next_pid in drop_poem_ids:
                pid = next_pid
                dropped_xiuze += 1
                continue

            author = author_aliases.get(author, author)
            dyn_name = author_dynasties.get(author, dyn_name)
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

            next_pid = pid + 1
            efix = errata_xiuze.get(content_digest(content).hex()) if content else None
            if efix is None:
                efix = errata.get(next_pid)
            fixed_cipai = None
            fixed_genre = None
            if efix:
                if "title" in efix:
                    title = normalize_title(cc.convert(efix["title"]))
                if "content" in efix:
                    content = normalize_content(cc.convert(efix["content"]))
                if "cipai" in efix:
                    fixed_cipai = efix["cipai"]
                if "genre" in efix:
                    fixed_genre = efix["genre"]
                repair_stats["erratum"] += 1

            genre = PR.canonical_from_xiuze(raw_genre, title, content)
            cipai = None
            if fixed_genre is not None:
                genre = fixed_genre
            if genre == "词":
                if fixed_cipai is not None:
                    cipai = fixed_cipai
                else:
                    cipai = extract_cipai_from_title(
                        title, cipai_known_set, cipai_sorted_names, longyu_patterns, couyun_patterns
                    )
                if not cipai and not re.match(r"^赞", title):
                    # 标题缺词牌时按词谱格律(字数+句读)回推; 宝塔诗不自动当「一七令」以与旧库杂言诗一致
                    inf = infer_cipai_from_content(content, cipai_template_index)
                    if inf and not (inf == "一七令" and "一七令" not in title):
                        cipai = inf
                if cipai:
                    cipai = canonical_cipai_name(cipai, cipai_known_set)
                if not cipai and fixed_genre is None:
                    # xiu-ze 将部分非词(竹枝/宝塔诗/赞/残句等)也归入「词」且标题无词牌/不合词谱
                    g2 = PR.classify_poem(
                        title, content, None, clue_genre=None, volume_idx=0,
                        dynasty=dyn_name, author=author, pid=next_pid,
                    )
                    if g2 != "词":
                        genre = g2
                if cipai:
                    xiuze_cipai += 1
                    xiuze_cipai_added[cipai] += 1
            content = finalize_poem_text(genre, title, content, cipai, False, next_pid)
            if genre == "词":
                content, fmt_src = CF.format_ci(content, cipai, title, longyu_patterns, couyun_patterns)
                format_stats[fmt_src] += 1
            pid = next_pid
            validate_and_record(pid, genre, title, content, cipai)
            genre_counts[genre] += 1

            ub = hashlib.blake2b(
                f"xiuze|{title}|{author}|{content}".encode("utf-8"), digest_size=16
            ).digest()
            batch_poem.append((pid, ub, title, aid, did, None, content, cipai, genre))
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

    # ---- 按实际入库篇目重新统计 (作者异名合并/朝代修正/重复剔除后) ----
    genre_counts = Counter({g: n for g, n in con.execute("SELECT genre, count(*) FROM poems GROUP BY genre")})
    dynasty_counts = Counter({d: n for d, n in con.execute("SELECT dynasty_id, count(*) FROM poems WHERE dynasty_id IS NOT NULL GROUP BY dynasty_id")})
    author_counts = Counter({a: n for a, n in con.execute("SELECT author_id, count(*) FROM poems GROUP BY author_id")})
    author_dynasty = defaultdict(Counter)
    # 按各作者首次出现(最小 poem_id)的顺序填充, 保持作者跨朝代时的原朝代取舍规则
    for aid, did, n in con.execute(
        "SELECT author_id, dynasty_id, count(*) FROM poems WHERE dynasty_id IS NOT NULL "
        "GROUP BY author_id, dynasty_id ORDER BY min(id)"
    ):
        author_dynasty[aid][did] = n

    # ---- 结构校验记录 ----
    if validation_rows:
        con.executemany("INSERT INTO poem_validation(poem_id, issues) VALUES (?,?)", validation_rows)
        con.commit()
    print(f"  genre counts: {dict(genre_counts.most_common())}", flush=True)
    print(f"  punctuation repairs: {dict(repair_stats)}", flush=True)
    print(f"  cipai format: {dict(format_stats)}", flush=True)
    print(f"  validation: {len(validation_rows)} rows with issues, by issue: {dict(validation_issue_counts)}", flush=True)
    for issue, rows in validation_samples.items():
        print(f"    [{issue}] e.g. {rows[:3]}", flush=True)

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
        # 合并同一作者的异名简介 (如 后主煜 → 李煜), 并按朝代优先取对应小传
        name_candidates = [name] + [alias for alias, canon in author_aliases.items() if canon == name]
        bio_sources = [bios[nm] for nm in name_candidates if isinstance(bios.get(nm), dict)]
        for b in bio_sources:
            if b.get("manual"):
                bio = b["manual"]
                break
        if bio is None and bio_sources:
            dyn_name = dyn_names.get(did)
            if dyn_name == "唐":
                order = ("tang", "ci", "song")
            elif dyn_name == "宋":
                order = ("ci", "song", "tang")
            elif dyn_name == "五代":
                order = ("tang", "ci", "song")
            else:
                order = ()
            for field in order:
                for b in bio_sources:
                    if b.get(field):
                        bio = b[field]
                        break
                if bio:
                    break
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
            if not isinstance(name, str) or len(name) < 2:
                continue  # 跳过被截断的单字错误词牌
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
            if poem_id not in stale_pingze_ids and poem_id not in drop_poem_ids:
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
            if poem_id in replaced_content_ids:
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
    actual_records = (raw_records - dropped_old) + (supplement_records - dropped_supp) + xiuze_added
    meta = {
        "version": str(DB_VERSION),
        "records": str(actual_records),
        "deduped_poems": str(dropped_old + dropped_supp + dropped_xiuze),
        "supplement": str(supplement_records),
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "open-chinese/poetry-collection@9005ef8 volumes/ + chinese-poetry/chinese-poetry@b8594f81 + Sam-byte1/jinzhao-android@6eb0f0ee (毛泽东诗词) + xiu-ze/Poetry@" + XIUZE_COMMIT[:8] + " (先秦至清)",
        "xiuze_commit": XIUZE_COMMIT,
        "xiuze_added": str(xiuze_added),
        "converter": "OpenCC t2s",
        "validation_issues": str(len(validation_rows)),
        "punctuation_repairs": json.dumps(dict(repair_stats), ensure_ascii=False, sort_keys=True),
        "cipai_format": json.dumps(dict(format_stats), ensure_ascii=False, sort_keys=True),
        "erratum": str(len(errata) + len(errata_xiuze)),
        "genre_rules": "tools/poem_rules.py",
        "genre_counts": json.dumps(dict(sorted(genre_counts.items(), key=lambda kv: -kv[1])), ensure_ascii=False),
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
        "genres": con.execute("SELECT count(DISTINCT genre) FROM poems").fetchone()[0],
        "no_genre": con.execute("SELECT count(*) FROM poems WHERE genre IS NULL").fetchone()[0],
        "validation_issues": con.execute("SELECT count(*) FROM poem_validation").fetchone()[0],
    }
    print("  counts:", counts)
    print(f"  dedupe: old {dropped_old}, supplement {dropped_supp}, xiuze {dropped_xiuze}, total dropped {dropped_old+dropped_supp+dropped_xiuze}")
    print("  genre counts:", con.execute("SELECT genre, count(*) FROM poems GROUP BY genre ORDER BY 2 DESC").fetchall())
    print("  validation by issue:", con.execute(
        "SELECT issues, count(*) FROM poem_validation GROUP BY issues ORDER BY 2 DESC LIMIT 15"
    ).fetchall())
    print("  repair stats:", dict(repair_stats))
    print("  dynasties:", con.execute("SELECT id, name, poem_count FROM dynasties ORDER BY id").fetchall())
    print("  top cipai:", con.execute("SELECT name, poem_count FROM cipai_stats ORDER BY poem_count DESC, name ASC LIMIT 8").fetchall())
    assert counts["poems"] == actual_records, "poems count mismatch"
    assert actual_records == (raw_records - dropped_old) + (supplement_records - dropped_supp) + xiuze_added
    assert counts["no_genre"] == 0, "some poems have no genre"
    assert counts["validation_issues"] == len(validation_rows)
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
        f"version={DB_VERSION}\nsize={db_size}\nsha256={sha}\nrecords={actual_records}\n",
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
