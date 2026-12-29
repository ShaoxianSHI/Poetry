"""诗词体裁分类与结构校验规则。

分类参考:
  - 古体诗 (古诗/古风): 诗经、楚辞、四言诗、五言古诗、七言古诗、杂言诗、乐府诗、歌行
  - 近体诗 (格律诗): 五/七言绝句、五/七言律诗、五/七言排律 (另收六言绝句)
  - 词 (按词牌填写)、曲
  - 其他韵文: 赋、文、赞、铭、颂、偈颂、联
  - 残篇: 残句/断句/缺文/存目/仅有诗句
"""
import re

# 结构校验中参与计数的汉字(不含标点/空白/括号注)
def is_poem_char(ch):
    o = ord(ch)
    return (
        0x4E00 <= o <= 0x9FFF
        or 0x3400 <= o <= 0x4DBF
        or 0xF900 <= o <= 0xFAFF
        or 0x20000 <= o <= 0x2EBEF
        or 0x30000 <= o <= 0x323AF
        or o == 0x3007
    )


# 一句之内的断句标点; 顿号(、)不作断句(避免拆开并列词)
CLAUSE_SPLIT_RE = re.compile(r"[，。！？；：,.!?;:\r\n]+")
BRACKET_RE = re.compile(r"（[^）]*）|\([^)]*\)|【[^】]*】|\[[^\]]*\]")
SENT_END_CHARS = "。！？!?"
END_PUNCT_CHARS = "。！？；：，、.!?;:,.…—」』”’）)】》"
LIST_LIKE_END = "。！？；：，、.!?;:,..."


def strip_notes(content):
    """去掉括号注释后再做格律统计。

    - （…）/(…) 视为校记/缺字说明, 整体去掉;
    - [字]/【字】 是底本用字(校补字), 保留括号内文字, 只去掉括号符号。
    """
    text = re.sub(r"（[^）]*）|\([^)]*\)", "", content or "")
    return re.sub(r"[\[\]【】]", "", text)


PLACEHOLDER_CHARS = "□○■�▢"


def is_meter_char(ch):
    o = ord(ch)
    # ∴ 是王夫之诗中以符号入诗的字(如「哭笑双遮∴字眼」), 按一字计
    return is_poem_char(ch) or ch in PLACEHOLDER_CHARS or ch == "∴" or 0xE000 <= o <= 0xF8FF


def clause_lengths(content):
    """按标点切分为句/片，返回每个分句的字数(忽略空串, 缺字占位符按 1 字计)。"""
    text = strip_notes(content)
    out = []
    for part in CLAUSE_SPLIT_RE.split(text):
        n = sum(1 for ch in part if is_meter_char(ch))
        if n:
            out.append(n)
    return out


def han_count(content):
    return sum(1 for ch in strip_notes(content) if is_meter_char(ch))


def extract_cipai_prefix(title):
    """从 xiu-ze/词标题的「词牌 题目」或「词牌·题目」中取词牌名。"""
    t = (title or "").strip()
    m = re.match(r"^([\u4e00-\u9fff]{2,6})(?:$|[\s·・•．.])", t)
    if not m:
        return None
    name = m.group(1)
    if name in ("失调名",):
        return None
    return name


def match_known_cipai(title, names):
    """标题以已知词牌开头时返回最长匹配(用于标题无分隔符的词, 如「杨柳枝寿杯词十八首」)。"""
    t = (title or "").strip()
    for L in range(min(8, len(t)), 1, -1):
        if t[:L] in names:
            return t[:L]
    return None


def punct_count(content):
    return len(re.findall(r"[，。！？；：、,.!?;:]", content or ""))


def auto_punctuate_plain(content):
    """完全无标点的整段诗, 若可按 4/8 句 × 5/7 字分句则补上「，」「。」并分行。"""
    toks = [ch for ch in content if is_meter_char(ch)]
    n = len(toks)
    if re.search(r"[。！？!?]", content):
        return content
    cl = clause_lengths(content)
    if len(cl) == 4 and len(set(cl)) == 1 and cl[0] in (5, 7):
        pass
    elif len(cl) == 8 and len(set(cl)) == 1 and cl[0] in (5, 7):
        pass
    elif len(cl) == 1 and n in (20, 28, 40, 56):
        w = 5 if n in (20, 40) else 7
        cl = [w] * (n // w)
    else:
        return content
    lines = []
    pos = 0
    for i in range(0, len(cl), 2):
        a = "".join(toks[pos:pos + cl[i]])
        pos += cl[i]
        if i + 1 < len(cl):
            b = "".join(toks[pos:pos + cl[i + 1]])
            pos += cl[i + 1]
            lines.append(a + "，" + b + "。")
        else:
            lines.append(a + "。")
    return "\n".join(lines)


def _punct_after_map(text):
    m = {}
    ti = 0
    buf = ""
    for ch in text or "":
        if is_meter_char(ch):
            if buf:
                m[ti] = buf
                buf = ""
            ti += 1
        elif ch in "\n\r":
            continue
        else:
            buf += ch
    if buf:
        m[ti] = buf
    return m, ti


def apply_punct_template(old_content, template_content):
    """用同一首诗的规范标点版(仅标点)补全旧版缺失标点, 保留旧正文用字与原分行(平仄对齐不变)。"""
    if re.search(r"[\[\]【】（）()]", old_content or ""):
        return old_content
    pm, total = _punct_after_map(template_content)
    cnt = sum(1 for ch in old_content if is_meter_char(ch))
    if total != cnt:
        return old_content
    out = []
    ti = 0
    for ch in old_content:
        if is_meter_char(ch):
            out.append(ch)
            ti += 1
            out.append(pm.get(ti, ""))
        elif ch in "\n\r":
            out.append(ch)
    return "".join(out)


def canonical_from_xiuze(raw_genre, title, content):
    """把 xiu-ze CSV 的「体裁」映射为规范类型; 古风按结构细分。"""
    g = (raw_genre or "").strip()
    # 乐府歌辞/竹枝词等被 xiu-ze 归入词/古风, 按标题归乐府诗
    marker = title_marker_genre(title)
    if marker and g in ("词", "古风"):
        return marker
    direct = {
        "七言律诗": "七言律诗",
        "七言绝句": "七言绝句",
        "五言律诗": "五言律诗",
        "五言绝句": "五言绝句",
        "五言排律": "五言排律",
        "七言排律": "七言排律",
        "词": "词",
        "曲": "曲",
        "联": "联",
        "偈颂": "偈颂",
        "赞": "赞",
        "骚": "楚辞",
        "琴操": "乐府诗",
        "文": "文",
        "辞赋": "赋",
        "鼓吹曲": "乐府诗",
        "乐府曲辞": "乐府诗",
        "句": "残篇",
    }
    if g in direct:
        return direct[g]
    if g == "四言诗":
        cl = clause_lengths(content)
        return "四言诗" if cl and all(x == 4 for x in cl) else classify_by_structure(content, title)
    if g == "六言诗":
        cl = clause_lengths(content)
        return "六言诗" if cl and all(x == 6 for x in cl) else classify_by_structure(content, title)
    # 古风: 按句式细分为 四言/五古/七古/杂言/歌行
    genre = classify_by_structure(content, title, allow_pailv=False)
    if genre in ("五言古诗", "七言古诗", "杂言诗") and looks_like_gexing(title, content):
        return "歌行"
    return genre


def looks_like_gexing(title, content):
    t = (title or "").strip()
    # 去掉 "其一"/"其二" 等后缀再判断
    t = re.sub(r"\s+(其[一二三四五六七八九十百]+|\d+|一|二|三|四|五|六|七|八|九|十)$", "", t)
    if not re.search(r"(歌|行|吟|谣|引)$", t):
        return False
    return len(clause_lengths(content)) >= 8


def classify_by_structure(content, title=None, allow_pailv=False):
    """按分句字数分类(用于无体裁提示或古风细分)。"""
    cl = clause_lengths(content)
    if not cl:
        return "其他"
    n = len(cl)
    uniform = len(set(cl)) == 1
    L = cl[0] if uniform else None
    if uniform and L == 6:
        return "六言诗"
    if n == 4 and uniform and L == 5:
        return "五言绝句"
    if n == 4 and uniform and L == 7:
        return "七言绝句"
    if n == 8 and uniform and L == 5:
        return "五言律诗"
    if n == 8 and uniform and L == 7:
        return "七言律诗"
    if n >= 10 and n % 2 == 0 and uniform and L in (5, 7):
        t = title or ""
        if allow_pailv or "排律" in t or "韵" in t:
            return "五言排律" if L == 5 else "七言排律"
        return "五言古诗" if L == 5 else "七言古诗"
    if uniform and L == 4:
        return "四言诗"
    if uniform and L == 5:
        return "五言古诗"
    if uniform and L == 7:
        return "七言古诗"
    return "杂言诗"


def is_fragment_title(title, content):
    t = (title or "").strip()
    if re.search(r"（缺词文）|缺词文|（下缺）|（上缺）", content or ""):
        return True
    if "残篇" in t:
        return True
    if re.search(r"^(句|断句|残句|佚句|逸句|残篇|残诗)(\s|$|其|·|・)", t):
        return True
    if re.search(r"(断句|残句|佚句|逸句|残篇|残诗)$", t):
        return True
    if "存目" in t:
        return True
    return False


def title_marker_genre(title):
    """从标题判定明显非近体的体裁(乐府、联、偈颂、赞、铭、赋、颂)。"""
    t = (title or "").strip()
    if re.match(r"^【[^】]+】", t):
        return "曲"
    if re.match(
        r"^(相和歌辞|杂曲歌辞|杂歌谣辞|鼓吹曲辞|横吹曲辞|郊庙歌辞|燕射歌辞|"
        r"清商曲辞|舞曲歌辞|琴曲歌辞|近代曲辞|新乐府辞|琴操)", t
    ) or "乐府" in t or "歌辞" in t:
        return "乐府诗"
    if re.search(r"竹枝|采莲曲|棹歌|水鼓子宫辞|高兴歌酒赋", t):
        return "乐府诗"
    if "父母恩重赞" in t:
        return "赞"
    if re.search(r"一字至七字|一至七字|三五七言|一韵至七", t):
        return "杂言诗"
    if re.search(r"(联句|对联|集字联|[寿挽贺嘲]联|联)$", t):
        return "联"
    if "偈" in t or "颂古" in t:
        return "偈颂"
    if t.endswith("赞"):
        return "赞"
    if t.endswith("铭"):
        return "铭"
    if t.endswith("赋") and not t.startswith("赋得"):
        return "赋"
    if t.endswith("颂"):
        return "颂"
    if t.endswith("操"):
        return "乐府诗"
    return None


def classify_poem(title, content, cipai=None, clue_genre=None, volume_idx=0,
                  dynasty=None, collection=None, author=None, pid=None):
    """综合来源提示、标题、句式、词牌给出规范体裁。

    clue_genre: xiu-ze 原始体裁提示(可为 None)
    volume_idx: 原库 volumes 文件序号(1-based; 0 表示补遗/xiu-ze)
    pid: 原库 poems.id(用于精确定位词/曲所在卷段; 仅原库记录需要)
    """
    title = (title or "").strip()
    content = content or ""
    if is_fragment_title(title, content):
        return "残篇"
    # 原库中题作「相和歌辞/杂曲歌辞…」的乐府体, 即使同调有词牌名也归乐府诗
    if re.match(
        r"^(相和歌辞|杂曲歌辞|杂歌谣辞|鼓吹曲辞|横吹曲辞|郊庙歌辞|燕射歌辞|"
        r"清商曲辞|舞曲歌辞|琴曲歌辞|近代曲辞|新乐府辞)",
        title,
    ):
        return "乐府诗"
    # 原库 volume 1 的几组特殊合集
    if volume_idx == 1:
        if collection == "诗经":
            return "诗经"
        if collection == "离骚":
            return "楚辞"
        if collection == "论文":
            return "文"
    # 原库 84001..105503 为五代/全宋词 (含花间集/南唐二主词); 105504 起为全宋诗
    if pid is not None and 84001 <= pid <= 105503:
        return "词"
    # 原库 360-370 为元曲(卷 370 末尾含纳兰词)
    if 360 <= volume_idx <= 370 and dynasty != "清":
        return "曲"
    if cipai:
        return "词"
    # 没有任何标点且不足 11 字: 残句/断句
    if not re.search(r"[，。！？；：、,.!?;:]", content) and han_count(content) <= 10:
        return "残篇"
    # 原库现代补遗(毛泽东诗词): 标题前缀优先
    if dynasty == "现代" and "·" in title:
        prefix = title.split("·", 1)[0].strip()
        m = {
            "七律": "七言律诗", "七绝": "七言绝句", "五律": "五言律诗", "五绝": "五言绝句",
            "五古": "五言古诗", "七古": "七言古诗", "五言排律": "五言排律", "七言排律": "七言排律",
            "四言诗": "四言诗", "六言诗": "六言诗", "杂言诗": "杂言诗", "七言诗": "七言古诗",
            "五言诗": "五言古诗", "新体诗": "新诗", "七言古诗": "七言古诗", "五言绝句": "五言绝句",
            "七言绝句": "七言绝句", "七言律诗": "七言律诗", "五言律诗": "五言律诗",
            "七言古风": "七言古诗", "五言古风": "五言古诗", "古体诗": "古风", "七律·": "七言律诗",
        }
        if prefix in m:
            return m[prefix]
    # xiu-ze 体裁提示(原库中与 xiu-ze 重合的篇目也会借用到)
    if clue_genre:
        # xiu-ze 把部分唐乐府/声诗也标为「词」; 原库非词卷且无词牌时不据此判词
        if clue_genre == "词" and not cipai and not (
            author == "纳兰性德" or (pid is not None and 84001 <= pid <= 105503)
        ):
            clue_genre = None
        else:
            return canonical_from_xiuze(clue_genre, title, content)
    # 标题明显标志
    marker = title_marker_genre(title)
    if marker:
        return marker
    genre = classify_by_structure(content, title, allow_pailv=False)
    if genre in ("五言古诗", "七言古诗", "杂言诗") and looks_like_gexing(title, content):
        return "歌行"
    return genre


# 各体裁结构规则说明(供报告/README 引用)
GENRE_RULES = {
    "五言绝句": "4 句 × 5 字，两句一联，偶句押韵；通常 2 个句末标点",
    "七言绝句": "4 句 × 7 字，两句一联，偶句押韵；通常 2 个句末标点",
    "六言绝句": "4 句 × 6 字",
    "五言律诗": "8 句 × 5 字，中间两联对仗，一韵到底；通常 4 个句末标点",
    "七言律诗": "8 句 × 7 字，中间两联对仗，一韵到底；通常 4 个句末标点",
    "五言排律": "10 句以上偶数句 × 5 字，除首尾联外对仗，一韵到底",
    "七言排律": "10 句以上偶数句 × 7 字，除首尾联外对仗，一韵到底",
    "四言诗": "通篇每句 4 字",
    "六言诗": "通篇每句 6 字",
    "五言古诗": "通篇每句 5 字，不限句数，不讲究近体平仄对仗",
    "七言古诗": "通篇每句 7 字，不限句数，不讲究近体平仄对仗",
    "杂言诗": "长短句杂用",
    "乐府诗": "乐府旧题/新题，句式自由，可入乐或拟乐府",
    "歌行": "标题多含歌/行/吟/谣/引，篇幅较长，句式自由",
    "诗经": "四言为主，重章叠句，收录于《诗经》",
    "楚辞": "骚体，多用「兮」字，收录于《楚辞》",
    "词": "按词牌填写，标题含词牌名；长短句，分片",
    "曲": "曲牌体/剧曲，可加衬字，句法灵活",
    "赋": "铺陈体，韵散结合，多「兮」/对偶句",
    "文": "散文/论文/序记等",
    "赞": "赞体韵文",
    "铭": "铭体韵文",
    "颂": "颂体韵文",
    "偈颂": "佛教偈颂，四/五/七言不等",
    "联": "对联/联句",
    "残篇": "残句/断句/缺文/存目，不要求完整结构与标点",
    "新诗": "现代新体诗",
    "其他": "未分类",
}

REGULATED_METERS = {
    "五言绝句": (4, 5),
    "七言绝句": (4, 7),
    "六言绝句": (4, 6),
    "五言律诗": (8, 5),
    "七言律诗": (8, 7),
}


def validate_poem(genre, title, content, cipai=None):
    """返回结构校验问题码列表(空列表=通过)。"""
    issues = []
    content = content or ""
    title = title or ""
    if not content.strip():
        return ["empty"]
    if genre == "残篇":
        return issues
    clean = strip_notes(content).strip()
    if not clean:
        return ["empty"]
    prose_like = genre in ("赋", "文", "赞", "铭", "颂", "偈颂", "联", "其他", "新诗")
    if not prose_like:
        last = clean[-1]
        if last not in END_PUNCT_CHARS:
            issues.append("end_punct")
        if not re.search(r"[。！？!?；;]", clean):
            issues.append("no_sentence_punct")
        if "\n" in content:
            bad_line = False
            for line in content.split("\n"):
                ln = strip_notes(line).strip()
                if ln and ln[-1] not in END_PUNCT_CHARS:
                    bad_line = True
                    break
            if bad_line:
                issues.append("line_punct")
    cl = clause_lengths(content)
    if genre in REGULATED_METERS:
        count, width = REGULATED_METERS[genre]
        if len(cl) != count or any(x != width for x in cl):
            issues.append("meter")
        sm = len(re.findall(r"[。！？!?]", clean))
        if cl and len(cl) % 2 == 0 and sm < len(cl) // 2:
            issues.append("sentence_punct")
    elif genre in ("五言排律", "七言排律"):
        width = 5 if genre == "五言排律" else 7
        if len(cl) < 10 or len(cl) % 2 != 0 or any(x != width for x in cl):
            issues.append("meter")
        sm = len(re.findall(r"[。！？!?]", clean))
        if cl and len(cl) % 2 == 0 and sm < len(cl) // 2:
            issues.append("sentence_punct")
    elif genre == "四言诗":
        if cl and any(x != 4 for x in cl):
            issues.append("meter")
    elif genre == "五言古诗":
        if cl and any(x != 5 for x in cl):
            issues.append("meter")
    elif genre == "七言古诗":
        if cl and any(x != 7 for x in cl):
            issues.append("meter")
    elif genre == "词":
        if title.strip().startswith("失调名"):
            pass
        elif not cipai or len(cipai) < 2:
            issues.append("no_cipai")
        # 说明: 有部分词作标题只题事由而未含词牌(如查慎行《晓过清江浦》、陶安《应制次韵石城秦淮》),
        # 词牌可由词谱格律比对确定; 因而不再把「标题未含词牌名」单独判为结构错误。
        if not re.search(r"[。！？!?]", clean):
            issues.append("no_sentence_punct")
        ci_lines = [ln.strip() for ln in strip_notes(content).split("\n") if ln.strip()]
        if (not ci_lines or any(not ln.endswith("。") for ln in ci_lines)
                or re.search(r"[！？；：、,!?;:]", clean)):
            issues.append("ci_format")
    elif genre in ("曲", "乐府诗", "歌行", "诗经", "楚辞", "赋", "文", "赞", "铭", "颂", "偈颂", "联", "新诗", "其他"):
        if not re.search(r"[，。！？；：、,.!?;:]", clean):
            issues.append("no_punct")
    if "（缺" in content or "缺词文" in content:
        issues.append("incomplete_text")
    return sorted(set(issues))



def normalize_couplet_punctuation(content):
    """近体诗/排律: 按「两句一联」修正逗号/句号, 不改动文字与原有换行(保持平仄行对齐)。

    每联出句用「，」、对句用「。」；括号注释内的标点不参与分句。
    用于补齐原库录入时把句号误作逗号(或全逗号)的篇目。
    """
    s = content or ""
    if not s:
        return s
    out = []
    depth = 0
    clause_idx = 0
    last_tok_idx = len(out)
    for ch in s:
        if ch in "（(":
            depth += 1
            out.append(ch)
            continue
        if ch in "）)":
            depth = max(0, depth - 1)
            out.append(ch)
            continue
        if depth == 0 and ch in "，,。.！？!?；;：:":
            if clause_idx % 2 == 0:
                mark = "，"
            else:
                mark = ch if ch in "！？!?" else "。"
            out.append(mark)
            clause_idx += 1
            last_tok_idx = len(out)
        else:
            out.append(ch)
            if depth == 0 and not ch.isspace() and ch not in "【】[]《》「」『』“”‘’":
                last_tok_idx = len(out)
    text = "".join(out)
    # 末尾若缺句末标点则补句号
    stripped = text.rstrip()
    if stripped and stripped[-1] not in "。！？!?）)】]":
        # 若末尾是括号注(如（…）), 在其前补句号
        m = re.search(r"[（(][^）)]*[）)]$", stripped)
        if m:
            stripped = stripped[:m.start()].rstrip() + "。" + m.group(0)
        else:
            stripped = stripped + "。"
        text = stripped + text[len(text.rstrip()):]
    return text


def normalize_regulated_punctuation(genre, content):
    """近体诗/排律: 按「两句一联」规范标点与分行(仅当无括号注释且字数已合律时使用)。"""
    if genre not in REGULATED_METERS and genre not in ("五言排律", "七言排律"):
        return content
    if re.search(r"[（()）\[\]【】]", content):
        return content
    clauses = []
    ends = []
    for m in re.finditer(r"([^，,。.！？!?；;：:\r\n]+)([，,。.！？!?；;：:\r\n]*)", content):
        clause = m.group(1).strip()
        if not clause:
            continue
        clauses.append(clause)
        mark = ""
        for ch in m.group(2):
            if ch in "。！？!?":
                mark = ch
        ends.append(mark)
    if not clauses:
        return content
    lines = []
    n = len(clauses)
    for i in range(0, n, 2):
        a = clauses[i]
        if i + 1 < n:
            b = clauses[i + 1]
            end = ends[i + 1] if ends[i + 1] and ends[i + 1] in "。！？!?" else "。"
            lines.append(a + "，" + b + end)
        else:
            end = ends[i] if ends[i] and ends[i] in "。！？!?" else "。"
            lines.append(a + end)
    return "\n".join(lines)


ISSUE_NAMES = {
    "empty": "正文为空",
    "end_punct": "末尾缺标点",
    "no_sentence_punct": "缺少句末标点(。！？)",
    "line_punct": "行尾缺标点",
    "sentence_punct": "句末标点数量不足",
    "meter": "句数/字数不符格律",
    "no_cipai": "词缺少词牌",
    "cipai_title": "标题未含词牌名",
    "no_punct": "缺少标点",
    "incomplete_text": "正文残缺(缺词文/缺字)",
    "ci_format": "词排版非统一格式(逗号+句号、分行)",
}
