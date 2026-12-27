package com.poetry.app.data

/**
 * 中文检索文本处理, 与 tools/build_db.py 中的 bigram 切分规则保持一致:
 *  - CJK 表意文字 / 扩展区 / 〇 / ASCII 字母数字 参与 bigram
 *  - 其余字符(标点、空白、括号等)作为断句边界
 */
object TextUtils {

    /** 含增补平面汉字(Ext B+)的完整 token 判断, 与 tools/build_db.py 的 is_token_char 一致 */
    fun isTokenCodePoint(cp: Int): Boolean {
        return cp in 0x4E00..0x9FFF ||
            cp in 0x3400..0x4DBF ||
            cp in 0xF900..0xFAFF ||
            cp in 0x20000..0x2EBEF ||
            cp in 0x30000..0x323AF ||
            cp == 0x3007 ||
            cp in 0x30..0x39 ||
            cp in 0x61..0x7A
    }

    fun isTokenChar(ch: Char): Boolean = isTokenCodePoint(ch.code)

    /** 字符串中 token 字符的个数(按 Unicode 码点计, 增补平面汉字算 1 个) */
    fun tokenCount(s: String): Int {
        var count = 0
        var i = 0
        while (i < s.length) {
            val cp = s.codePointAt(i)
            if (isTokenCodePoint(Character.toLowerCase(cp))) count++
            i += Character.charCount(cp)
        }
        return count
    }

    /** '春眠不觉晓，处处闻啼鸟。' -> ["春眠","眠不","不觉","觉晓","处处","处闻","闻啼","啼鸟"] */
    fun bigrams(text: String): List<String> {
        val out = ArrayList<String>(text.length)
        var prev = '\u0000'
        var prevOk = false
        for (raw in text) {
            val ch = raw.lowercaseChar()
            if (isTokenChar(ch)) {
                if (prevOk) out.add("$prev$ch")
                prev = ch
                prevOk = true
            } else {
                prevOk = false
            }
        }
        return out
    }

    /** 逐字套用 t2s_map 把繁体输入转成简体 */
    fun simplify(raw: String, t2s: Map<String, String>): String {
        val sb = StringBuilder(raw.length)
        for (c in raw) {
            val mapped = t2s[c.toString()]
            if (mapped != null) sb.append(mapped) else sb.append(c)
        }
        return sb.toString()
    }

    /**
     * 把用户输入拆成检索词项列表:
     *  1. 逐字套用 t2s_map 把繁体输入转成简体
     *  2. 在标点/空白处断开, 得到若干词项(纯 CJK/字母数字, 已小写)
     */
    fun parseTerms(raw: String, t2s: Map<String, String>): List<String> {
        val simplified = simplify(raw, t2s)
        val terms = ArrayList<String>()
        val sb = StringBuilder()
        for (raw in simplified) {
            val ch = raw.lowercaseChar()
            if (isTokenChar(ch)) {
                sb.append(ch)
            } else if (sb.isNotEmpty()) {
                terms.add(sb.toString())
                sb.clear()
            }
        }
        if (sb.isNotEmpty()) terms.add(sb.toString())
        return terms.distinct()
    }

    /** 作者搜索用: 去掉标点空白后拼成一个词 */
    fun normalizeQuery(raw: String, t2s: Map<String, String>): String =
        parseTerms(raw, t2s).joinToString("")

    /** 标题/作者/朝代条件用: 繁转简并合并多余空白, 保留词内空格与标点 */
    fun normalizePhrase(raw: String, t2s: Map<String, String>): String =
        simplify(raw, t2s).replace(Regex("\\s+"), " ").trim()

    /**
     * 把词项(每个长度 >= 2)转换成 FTS5 MATCH 表达式.
     * detail=none 不支持短语查询, 因此用 bigram 之间的 AND 得到候选集,
     * 再由调用方回表用 LIKE 精确校验。
     */
    fun buildFtsExpression(terms: List<String>): String =
        terms.joinToString(" AND ") { term ->
            val toks = bigrams(term)
            "(" + toks.joinToString(" AND ") { "\"$it\"" } + ")"
        }
}
