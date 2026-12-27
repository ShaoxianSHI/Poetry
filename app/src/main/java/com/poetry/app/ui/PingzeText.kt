package com.poetry.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.poetry.app.data.TextUtils

// 平仄四态配色(沿用宣纸/朱砂/青绿的暖色系)
private val TonePing = Color(0xFF2E6F66)      // 平: 青绿
private val ToneZe = Color(0xFFB2432E)        // 仄: 朱砂红
private val ToneFlexible = Color(0xFF8A8478)  // ○ 可平可仄: 灰
private val ToneUnknown = Color(0xFFCC9A1F)   // ？ 存疑: 黄

/** 「平仄」按钮文字: 选中时给「平」「仄」两个字分别加上对应色调的背景色 */
@Composable
fun PingzeChipLabel(selected: Boolean) {
    if (!selected) {
        Text("平仄", style = MaterialTheme.typography.labelMedium)
        return
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        ToneBadgeChar("平", TonePing)
        Spacer(Modifier.width(2.dp))
        ToneBadgeChar("仄", ToneZe)
    }
}

@Composable
private fun ToneBadgeChar(text: String, color: Color) {
    Text(
        text = text,
        modifier = Modifier
            .background(color, RoundedCornerShape(4.dp))
            .padding(horizontal = 4.dp, vertical = 1.dp),
        style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.Bold),
        color = Color.White,
    )
}

private fun toneColor(tone: Char?): Color? = when (tone) {
    '平' -> TonePing
    '仄' -> ToneZe
    '○' -> ToneFlexible
    '？', '?' -> ToneUnknown
    else -> null
}

/** 平仄图例 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PingzeLegend() {
    FlowRow(
        horizontalArrangement = Arrangement.spacedBy(14.dp),
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        listOf(
            '平' to "平声",
            '仄' to "仄声",
            '○' to "可平可仄",
            '？' to "存疑",
        ).forEach { (tone, label) ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(
                    Modifier
                        .size(6.dp)
                        .background(toneColor(tone) ?: Color.Gray, CircleShape),
                )
                Spacer(Modifier.width(4.dp))
                Text(
                    label,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

/**
 * 平仄逐字视图: 每个字正下方放一个圆点, 颜色区分 平/仄/可平可仄/存疑。
 * 按字分格使用 FlowRow 自动换行, 保证点始终位于字正下方。
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PingzePoemLines(
    lines: List<String>,
    pingzeLines: List<String>,
    terms: List<String>,
) {
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        lines.forEachIndexed { idx, line ->
            if (line.isBlank()) {
                Spacer(Modifier.height(4.dp))
                return@forEachIndexed
            }
            val pz = pingzeLines.getOrNull(idx).orEmpty()
            val ranges = remember(line, terms) { findHighlightRanges(line, terms) }
            // 每个字配对应平仄字符(标点不参与对位, 无圆点)
            val cells = remember(line, pz) {
                var ti = 0
                line.map { ch ->
                    val isTok = TextUtils.isTokenChar(ch.lowercaseChar())
                    val tone = if (isTok) pz.getOrNull(ti) else null
                    if (isTok) ti++
                    ch to tone
                }
            }
            FlowRow(
                horizontalArrangement = Arrangement.Start,
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                cells.forEachIndexed { ci, (ch, tone) ->
                    val matched = ranges.any { ci in it }
                    PingzeCharCell(ch = ch, tone = tone, matched = matched)
                }
            }
        }
    }
}

@Composable
private fun PingzeCharCell(ch: Char, tone: Char?, matched: Boolean) {
    val color = toneColor(tone)
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Text(
            text = ch.toString(),
            style = TextStyle(
                fontFamily = FontFamily.Serif,
                fontSize = 20.sp,
                lineHeight = 30.sp,
                letterSpacing = 0.sp,
                color = if (matched) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,
                fontWeight = if (matched) FontWeight.Bold else FontWeight.Normal,
            ),
            modifier = Modifier.padding(horizontal = 1.dp),
            textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(4.dp))
        Box(
            Modifier
                .size(6.dp)
                .then(
                    if (color != null) {
                        Modifier.background(color, CircleShape)
                    } else {
                        Modifier
                    },
                ),
        )
    }
}
