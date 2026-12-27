package com.poetry.app.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight

/** 在文本中找出所有关键词出现位置(忽略 ASCII 大小写), 返回合并后的闭区间列表 */
fun findHighlightRanges(text: String, terms: List<String>): List<IntRange> {
    if (text.isEmpty() || terms.isEmpty()) return emptyList()
    val ranges = ArrayList<IntRange>()
    for (term in terms) {
        if (term.isEmpty()) continue
        var from = 0
        while (true) {
            val idx = text.indexOf(term, from, ignoreCase = true)
            if (idx < 0) break
            ranges.add(idx until (idx + term.length))
            from = idx + term.length
        }
    }
    if (ranges.isEmpty()) return emptyList()
    ranges.sortBy { it.first }
    val merged = ArrayList<IntRange>()
    for (r in ranges) {
        val last = merged.lastOrNull()
        if (last != null && r.first <= last.last + 1) {
            merged[merged.size - 1] = last.first..maxOf(last.last, r.last)
        } else {
            merged.add(r)
        }
    }
    return merged
}

/** 用 SpanStyle 给关键词加高亮(颜色/背景/加粗) */
fun buildHighlighted(
    text: String,
    terms: List<String>,
    color: Color,
    background: Color? = null,
    bold: Boolean = true,
): AnnotatedString {
    val ranges = findHighlightRanges(text, terms)
    return buildAnnotatedString {
        append(text)
        if (ranges.isNotEmpty()) {
            val style = SpanStyle(
                color = color,
                background = background ?: Color.Unspecified,
                fontWeight = if (bold) FontWeight.Bold else null,
            )
            for (r in ranges) addStyle(style, r.first, r.last + 1)
        }
    }
}

/** 按给定区间列表高亮文本 (用于异文对比) */
fun buildRangedHighlighted(
    text: String,
    ranges: List<IntRange>,
    color: Color,
    background: Color,
): AnnotatedString {
    return buildAnnotatedString {
        append(text)
        if (ranges.isNotEmpty()) {
            val style = SpanStyle(color = color, background = background, fontWeight = FontWeight.Bold)
            for (r in ranges) {
                if (r.first >= 0 && r.last < text.length && r.first <= r.last) {
                    addStyle(style, r.first, r.last + 1)
                }
            }
        }
    }
}

/** 列表页摘要: 优先取第一个命中位置附近的一段文字, 没有命中则取开头 */
fun buildSnippet(content: String, terms: List<String>, maxLen: Int = 96): String {
    val flat = content.replace('\n', ' ').replace(Regex(" +"), " ").trim()
    if (flat.isEmpty()) return ""
    if (flat.length <= maxLen) return flat
    var firstIdx = -1
    for (t in terms) {
        val i = flat.indexOf(t, ignoreCase = true)
        if (i >= 0 && (firstIdx < 0 || i < firstIdx)) firstIdx = i
    }
    if (firstIdx < 0) return flat.take(maxLen) + "…"
    var start = (firstIdx - maxLen / 3).coerceAtLeast(0)
    var end = (start + maxLen).coerceAtMost(flat.length)
    if (end == flat.length) start = (end - maxLen).coerceAtLeast(0)
    val prefix = if (start > 0) "…" else ""
    val suffix = if (end < flat.length) "…" else ""
    return prefix + flat.substring(start, end).trim() + suffix
}
