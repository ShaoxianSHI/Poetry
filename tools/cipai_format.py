"""词牌格律排版: 按词谱统一词作的标点与分行。

数据来源(由 tools/build_cipai_patterns.py 预生成为 tools/data/cipai_patterns.json):
  - 龙榆生《唐宋词格律》(wmjordan/longyusheng.org 的 唐宋词格律.xml，153 调/203 格)
  - 钦定词谱 (hulbji/couyun 的 ci_list/cipai_*.json，817 调/2289 格，MIT)

排版标准:
  - 只使用「，」和「。」(原词谱的顿号「、」也统一为逗号);
  - 每一「句」(词谱中以句号断开的句子) 单独一行, 句内各分句用逗号连接, 行末用句号;
  - 即形如「……，……，……。」的「逗号 + 句号」形式, 不再出现全句号或一句/两句任意回车。
"""
import json
import os
import re
import xml.etree.ElementTree as ET

# 常见别名(词谱未收的别名/异体字) -> 词谱中的名称; 仅当字数结构能匹配时才生效
ALIASES = {
    "兵要望江南": ["望江南"],
    "浣溪纱": ["浣溪沙"],
    "醉落魄": ["一斛珠"],
    "贺新凉": ["贺新郎"],
    "扫花游": ["扫地游"],
    "丑奴儿": ["采桑子"],
    "减兰": ["减字木兰花"],
    "菩萨鬘": ["菩萨蛮"],
    "渔父词": ["渔歌子"],
    "望蓬莱": ["望江南"],
    "双调望江南": ["望江南"],
    "减字浣溪沙": ["浣溪沙"],
    "雨中花": ["夜行船"],
    "豆叶黄": ["忆王孙"],
    "满路花": ["促拍满路花"],
    "渔家傲引": ["渔家傲"],
    "安阳好": ["忆江南"],
    "百字谣": ["念奴娇"],
    "醉落拓": ["一斛珠"],
    "思越人": ["鹧鸪天"],
    "思佳客": ["鹧鸪天"],
    "千叶莲": ["鹧鸪天"],
    "于中好": ["鹧鸪天"],
    "早春怨": ["捣练子"],
    "渔父词": ["渔父", "渔歌子"],
    "渔歌": ["渔父", "渔歌子"],
    "渔父歌": ["渔父", "渔歌子"],
    "渔父图": ["渔父", "渔歌子"],
    "金风玉露相逢曲": ["鹊桥仙"],
    "𦶟心香": ["行香子"],
    "爇心香": ["行香子"],
}

PUNCT_CHARS = set("，。！？；：、,.!?;:")
SENT_END = set("。！？!?")
COMMA_LIKE = set("，、,;；：:")

# ---------- 龙榆生词谱解析 ----------

LONGYU_SLOTS = set("＋－│去！～")


def parse_longyu_pattern(pat):
    """解析龙榆生格律串 -> (lines, total_chars)。

    lines: [[(segments_tuple, end_punct('，'/'。')), ...], ...]
    segments 是「、」分隔的分句字数; 每个句末标点为 '，' 或 '。'.
    """
    lines = []
    line = []
    clause = []
    seg = 0
    depth = 0
    total = 0

    def flush_clause(p):
        nonlocal clause, seg
        if seg > 0:
            clause.append(seg)
            seg = 0
        if clause:
            line.append((tuple(clause), p))
            clause = []

    def flush_line():
        nonlocal line
        if line:
            lines.append(line)
            line = []

    for ch in pat:
        if ch in "（(":
            depth += 1
            continue
        if ch in "）)":
            depth = max(0, depth - 1)
            continue
        if depth > 0:
            continue
        if ch in LONGYU_SLOTS:
            seg += 1
            total += 1
        elif ch == "、":
            if seg > 0:
                clause.append(seg)
                seg = 0
        elif ch == "，":
            flush_clause("，")
        elif ch == "。":
            flush_clause("。")
            flush_line()
        elif ch in "％＊☆＆★＃｛｝［］[]ˇ \t\r\n":
            continue
        # unknown symbol ignored
    flush_clause("。")
    flush_line()
    # 仅保留以句号收尾的完整行(避免异常残留)
    lines = [ln for ln in lines if ln]
    if lines and lines[-1][-1][1] != "。":
        last = lines[-1]
        lines[-1] = last[:-1] + [(last[-1][0], "。")]
    return lines, total


def parse_longyu_xml(xml_text, cc=None):
    """解析 唐宋词格律.xml -> {name: [template, ...]}。xml_text 需已解码。"""
    text = re.sub(r"^<\?xml[^>]*\?>", "", xml_text, count=1)
    root = ET.fromstring(text)
    by_name = {}
    for ci in root.iter("词牌"):
        names = []
        for n in ci.findall("名称"):
            if n.text and n.text.strip():
                nm = n.text.strip()
                if cc is not None:
                    nm = cc.convert(nm)
                names.append(nm)
        pats = []
        for g in ci.findall(".//格律"):
            if not g.text:
                continue
            t = parse_longyu_pattern(g.text.strip())
            if t[1] > 0:
                pats.append(t)
        if not names or not pats:
            continue
        for nm in names:
            by_name.setdefault(nm, []).extend(pats)
    return by_name


# ---------- 钦定词谱解析 ----------

COUYUN_TOK_RE = re.compile(r"([平仄中]+)((?:换[平仄]?[韵叶]|叠韵?|重|句|读|韵|叶)?)")


def parse_couyun_token_string(s):
    toks = []
    pos = 0
    for m in COUYUN_TOK_RE.finditer(s):
        if m.start() != pos:
            return None
        toks.append((len(m.group(1)), m.group(2)))
        pos = m.end()
    if pos != len(s):
        return None
    return toks


def parse_couyun_variant(v):
    sep = v.get("ge_lyu_sep") or []
    clauses = []
    cur = []
    total = 0
    for s in sep:
        toks = parse_couyun_token_string(s)
        if toks is None:
            return None
        for ln, mark in toks:
            total += ln
            cur.append(ln)
            if mark == "读":
                continue
            if mark == "句":
                clauses.append((tuple(cur), "，"))
            elif mark in ("韵", "叶", "叠", "重", "换韵", "换叶", "换平韵", "换仄韵"):
                clauses.append((tuple(cur), "。"))
            else:
                return None
            cur = []
    if cur:
        return None
    lines = []
    line = []
    for c in clauses:
        line.append(c)
        if c[1] == "。":
            lines.append(line)
            line = []
    if line:
        lines.append(line)
    if not lines:
        return None
    # 末行没有句号时补句号
    if lines[-1][-1][1] != "。":
        last = lines[-1]
        lines[-1] = last[:-1] + [(last[-1][0], "。")]
    return lines, total


def parse_couyun_dir(couyun_dir, cc=None):
    """解析 couyun/ci_pu 目录 -> ({name: [template, ...]}, variant_count)。"""
    index_path = os.path.join(couyun_dir, "ci_index.json")
    idx = json.loads(open(index_path, encoding="utf-8").read())
    by_name = {}
    nvar = 0
    for item in idx:
        names = []
        for x in item.get("names", []):
            nm = x.strip()
            if cc is not None:
                nm = cc.convert(nm)
            if nm:
                names.append(nm)
        path = os.path.join(couyun_dir, "ci_list", f"cipai_{item['idx']}.json")
        if not os.path.exists(path):
            continue
        try:
            variants = json.loads(open(path, encoding="utf-8").read())
        except Exception:
            continue
        pats = []
        for v in variants:
            t = parse_couyun_variant(v)
            if t and t[1] > 0:
                pats.append(t)
                nvar += 1
        if not names or not pats:
            continue
        for nm in names:
            by_name.setdefault(nm, []).extend(pats)
    return by_name, nvar


def patterns_to_json(longyu, couyun, meta=None):
    def enc(by_name):
        out = {}
        for name, pats in by_name.items():
            enc_pats = []
            for lines, total in pats:
                enc_lines = []
                for line in lines:
                    enc_lines.append([[list(segs), mark] for segs, mark in line])
                enc_pats.append(enc_lines)
            out[name] = enc_pats
        return out

    obj = {"version": 1, "longyu": enc(longyu), "couyun": enc(couyun)}
    if meta:
        obj["meta"] = meta
    return obj


def load_patterns_file(path):
    """读取 cipai_patterns.json -> (longyu_by_name, couyun_by_name)。"""
    if not os.path.exists(path):
        return {}, {}
    obj = json.loads(open(path, encoding="utf-8").read())

    def dec(d):
        out = {}
        for name, pats in d.items():
            plist = []
            for enc_pats in pats:
                lines = []
                total = 0
                for enc_line in enc_pats:
                    line = []
                    for segs, mark in enc_line:
                        seg_t = tuple(int(x) for x in segs)
                        total += sum(seg_t)
                        line.append((seg_t, mark))
                    lines.append(line)
                plist.append((lines, total))
            out[name] = plist
        return out

    return dec(obj.get("longyu", {})), dec(obj.get("couyun", {}))


# ---------- 实际词作排版 ----------

def tokenize_content(content):
    """把词作拆成 (汉字/占位符 token 列表, {累计token位置: 原标点串})。

    只把标点与空白当作分隔符; 其他字符(含 □、○、生僻字)均视为正文字符。
    """
    tokens = []
    bounds = {}
    pending = ""
    pos = 0
    for ch in content or "":
        if ch.isspace():
            continue
        if ch in PUNCT_CHARS:
            pending += ch
        else:
            if pending and tokens:
                bounds[pos] = pending
                pending = ""
            tokens.append(ch)
            pos += 1
    if pending and tokens:
        bounds[pos] = pending
    return tokens, bounds


def line_end_positions(template):
    lines, _ = template
    ends = []
    cum = 0
    for line in lines:
        for segs, _mark in line:
            cum += sum(segs)
        ends.append(cum)
    return ends


def _template_clause_positions(template):
    """pattern 全部标点位置(每个分句末) -> 用于同字数不同变体时的匹配打分。"""
    pos = []
    cum = 0
    for line in template[0]:
        for segs, _mark in line:
            for s in segs:
                cum += s
                pos.append(cum)
    return pos


def format_with_template(content, template, tokens=None, bounds=None):
    if tokens is None:
        tokens, bounds = tokenize_content(content)
    lines, total = template
    if len(tokens) != total:
        return None
    ends = line_end_positions(template)
    end_set = set(ends)
    has_comma = any(any(ch in COMMA_LIKE for ch in m) for m in bounds.values())
    out = []
    if has_comma:
        # 保留原词作内部逗号/顿号位置, 仅按词谱强制行末句号并统一为逗号+句号
        cur = []
        for i, ch in enumerate(tokens, 1):
            cur.append(ch)
            if i in end_set:
                cur.append("。")
                out.append("".join(cur))
                cur = []
            elif i in bounds:
                cur.append("，")
        if cur:
            out.append("".join(cur))
        return "\n".join(out)
    # 原文没有逗号(如全是句号): 完全按词谱分句
    pos = 0
    for line in lines:
        parts = []
        for segs, _mark in line:
            for s in segs:
                parts.append("".join(tokens[pos:pos + s]))
                pos += s
        out.append("，".join(parts) + "。")
    return "\n".join(out)


def choose_template(content, templates, tokens=None, bounds=None):
    if tokens is None:
        tokens, bounds = tokenize_content(content)
    n = len(tokens)
    cands = [t for t in templates if t[1] == n]
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0]
    ob = set(bounds)
    best = cands[0]
    best_score = -1
    for t in cands:
        pb = set(_template_clause_positions(t))
        score = len(pb & ob)
        if score > best_score:
            best_score = score
            best = t
    return best


def format_fallback(content, tokens=None, bounds=None):
    """没有词谱可依时的统一格式: 句号断句分行, 内部用逗号; 全句号原文按两句一行合并。"""
    if tokens is None:
        tokens, bounds = tokenize_content(content)
    if not tokens:
        return content
    total = len(tokens)
    sent_ends = sorted(p for p, m in bounds.items() if any(ch in SENT_END for ch in m))
    has_comma = any(any(ch in COMMA_LIKE for ch in m) for m in bounds.values())
    if has_comma and sent_ends:
        # 按原有句号/问号/叹号分行, 行内标点统一为逗号, 行末统一为句号
        end_set = set(sent_ends)
        out = []
        cur = []
        for i, ch in enumerate(tokens, 1):
            cur.append(ch)
            if i in end_set or i == total:
                cur.append("。")
                out.append("".join(cur))
                cur = []
            elif i in bounds:
                cur.append("，")
        if cur:
            out.append("".join(cur))
        return "\n".join(out)
    # 全是句号/无标点: 按原标点切成分句, 两句一行(最后单句成行)
    cuts = sorted(p for p in bounds.keys() if 0 < p < total)
    starts = [0] + cuts
    ends = cuts + [total]
    clauses = ["".join(tokens[s:e]) for s, e in zip(starts, ends) if e > s]
    if len(clauses) <= 1:
        return "".join(tokens) + "。"
    lines = []
    for i in range(0, len(clauses), 2):
        if i + 1 < len(clauses):
            lines.append(clauses[i] + "，" + clauses[i + 1] + "。")
        else:
            lines.append(clauses[i] + "。")
    return "\n".join(lines)


def _candidate_names(cipai, title):
    names = []
    if cipai:
        names.append(cipai)
    for part in re.split(r"[・·\s]+", (title or "").strip()):
        if part:
            names.append(part)
    # 去重保序
    out = []
    for n in names:
        if n and n not in out:
            out.append(n)
    return out


def format_ci(content, cipai, title, longyu, couyun):
    """返回 (排版后正文, 来源)。来源: 'longyu' / 'couyun' / 'fallback'。"""
    tokens, bounds = tokenize_content(content)
    names = _candidate_names(cipai, title)
    # 加别名候选
    ext = []
    for n in names:
        for a in ALIASES.get(n, []):
            if a not in names and a not in ext:
                ext.append(a)
    for name in names + ext:
        pats = longyu.get(name)
        if pats:
            t = choose_template(content, pats, tokens, bounds)
            if t is not None:
                fmt = format_with_template(content, t, tokens, bounds)
                if fmt:
                    return fmt, "longyu"
        pats = couyun.get(name)
        if pats:
            t = choose_template(content, pats, tokens, bounds)
            if t is not None:
                fmt = format_with_template(content, t, tokens, bounds)
                if fmt:
                    return fmt, "couyun"
    return format_fallback(content, tokens, bounds), "fallback"
