package com.poetry.app.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.poetry.app.data.PoemVariant
import com.poetry.app.data.TextUtils
import com.poetry.app.data.VariantOp

data class VariantRender(
    val text: String,
    val diffRanges: List<IntRange>,
)

private fun mergeRanges(ranges: List<IntRange>): List<IntRange> {
    if (ranges.isEmpty()) return emptyList()
    val sorted = ranges.sortedBy { it.first }
    val merged = ArrayList<IntRange>()
    for (r in sorted) {
        val last = merged.lastOrNull()
        if (last != null && r.first <= last.last + 1) {
            merged[merged.size - 1] = last.first..maxOf(last.last, r.last)
        } else {
            merged.add(r)
        }
    }
    return merged
}

private fun isTokenAt(s: String, index: Int): Boolean {
    val cp = s.codePointAt(index)
    return TextUtils.isTokenCodePoint(Character.toLowerCase(cp))
}

/**
 * 把某版本异文 ops 应用到当前正文: 得到该版本的文本(保留本库标点换行, 只替换不同的字),
 * 以及异文文本中不同字的位置区间。ops 的位置按 Unicode 码点(token)序号计。
 */
fun renderVariantText(content: String, ops: List<VariantOp>): VariantRender {
    val byPos = ops.groupBy { it.pos }
    val out = StringBuilder(content.length + 16)
    val ranges = ArrayList<IntRange>()
    var ti = 0
    var i = 0
    val n = content.length
    while (i < n) {
        val cp = content.codePointAt(i)
        val cpLen = Character.charCount(cp)
        if (isTokenAt(content, i)) {
            val here = byPos[ti]
            if (here == null) {
                out.append(content, i, i + cpLen)
                ti++
                i += cpLen
                continue
            }
            val consumed = here.sumOf { if (it.ours.isEmpty()) 0 else TextUtils.tokenCount(it.ours) }
            if (consumed == 0) {
                // 纯插入: 异文在当前位置多出字符
                for (op in here) {
                    val start = out.length
                    out.append(op.variant)
                    if (op.variant.isNotEmpty()) ranges.add(start until out.length)
                }
                out.append(content, i, i + cpLen)
                ti++
                i += cpLen
            } else {
                for (op in here) {
                    if (op.ours.isEmpty()) {
                        val start = out.length
                        out.append(op.variant)
                        if (op.variant.isNotEmpty()) ranges.add(start until out.length)
                    } else {
                        var skipped = 0
                        val need = TextUtils.tokenCount(op.ours)
                        while (i < n && skipped < need) {
                            if (isTokenAt(content, i)) {
                                val c2 = Character.charCount(content.codePointAt(i))
                                skipped++
                                i += c2
                            } else {
                                val c2 = Character.charCount(content.codePointAt(i))
                                out.append(content, i, i + c2)
                                i += c2
                            }
                        }
                        val start = out.length
                        out.append(op.variant)
                        if (op.variant.isNotEmpty()) ranges.add(start until out.length)
                    }
                }
                ti += consumed
            }
        } else {
            out.append(content, i, i + cpLen)
            i += cpLen
        }
    }
    return VariantRender(out.toString(), mergeRanges(ranges))
}

/** 当前正文中与异文不同的字的位置区间 (token 序号转正文下标) */
fun ourDiffRanges(content: String, ops: List<VariantOp>): List<IntRange> {
    val tokenPositions = ArrayList<Int>()
    var i = 0
    while (i < content.length) {
        if (isTokenAt(content, i)) tokenPositions.add(i)
        i += Character.charCount(content.codePointAt(i))
    }
    val ranges = ArrayList<IntRange>()
    for (op in ops) {
        if (op.ours.isEmpty()) continue
        val start = tokenPositions.getOrNull(op.pos) ?: continue
        val need = TextUtils.tokenCount(op.ours)
        val endPos = tokenPositions.getOrNull(op.pos + need - 1) ?: start
        val endExclusive = endPos + Character.charCount(content.codePointAt(endPos))
        ranges.add(start until endExclusive)
    }
    return mergeRanges(ranges)
}

/** 版本异文弹窗: 对照展示本库文本与各版本文字差异 */
@Composable
fun VariantDialog(
    content: String,
    variants: List<PoemVariant>,
    onDismiss: () -> Unit,
) {
    val hlColor = MaterialTheme.colorScheme.primary
    val hlBg = MaterialTheme.colorScheme.primary.copy(alpha = 0.12f)
    val bodyStyle = MaterialTheme.typography.bodyMedium.copy(
        fontFamily = FontFamily.Serif,
        fontSize = 16.sp,
        lineHeight = 26.sp,
    )
    AlertDialog(
        onDismissRequest = onDismiss,
        confirmButton = { TextButton(onClick = onDismiss) { Text("关闭") } },
        title = {
            Column {
                Text(
                    "版本异文",
                    style = MaterialTheme.typography.titleLarge.copy(fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold),
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    "本库与 chinese-poetry 各版本比对，仅列出用字不同处（标点以本库为准）",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        },
        text = {
            Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState())) {
                variants.forEachIndexed { index, v ->
                    val sourceLabel = v.sources.joinToString("、")
                    val render = remember(content, v.ops) { renderVariantText(content, v.ops) }
                    val ourRanges = remember(content, v.ops) { ourDiffRanges(content, v.ops) }
                    val ourAnnotated = remember(content, ourRanges) {
                        buildRangedHighlighted(content, ourRanges, hlColor, hlBg)
                    }
                    val varAnnotated = remember(render) {
                        buildRangedHighlighted(render.text, render.diffRanges, hlColor, hlBg)
                    }
                    Text(
                        sourceLabel,
                        style = MaterialTheme.typography.titleSmall,
                        color = MaterialTheme.colorScheme.secondary,
                    )
                    Spacer(Modifier.height(4.dp))
                    Text("本库", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(ourAnnotated, style = bodyStyle)
                    Spacer(Modifier.height(6.dp))
                    Text("异文（$sourceLabel）", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(varAnnotated, style = bodyStyle)
                    if (index < variants.lastIndex) {
                        HorizontalDivider(
                            modifier = Modifier.padding(vertical = 12.dp),
                            color = MaterialTheme.colorScheme.outlineVariant,
                        )
                    }
                }
            }
        },
    )
}
