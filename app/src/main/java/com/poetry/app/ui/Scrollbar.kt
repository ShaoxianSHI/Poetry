package com.poetry.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/**
 * 列表滚动条 (LazyColumn 用): 内容超出可视区域时在右侧显示一个细长滑块, 支持拖动。
 * 用法: 放在包住 LazyColumn 的 Box 里, Modifier.align(Alignment.CenterEnd)。
 */
@Composable
fun VerticalScrollbar(
    listState: LazyListState,
    modifier: Modifier = Modifier,
    width: Dp = 16.dp,
    thumbWidth: Dp = 4.dp,
    thumbColor: Color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.45f),
) {
    val state by rememberUpdatedState(listState)
    val minThumbPx = with(androidx.compose.ui.platform.LocalDensity.current) { 24.dp.toPx() }

    Canvas(
        modifier = modifier
            .fillMaxHeight()
            .width(width)
            .pointerInput(Unit) {
                detectDragGestures { change, dragAmount ->
                    change.consume()
                    val info = state.layoutInfo
                    val visible = info.visibleItemsInfo
                    val totalCount = info.totalItemsCount
                    if (totalCount <= visible.size || visible.isEmpty()) return@detectDragGestures
                    val viewport = (info.viewportEndOffset - info.viewportStartOffset).toFloat()
                    if (viewport <= 0f) return@detectDragGestures
                    val avgH = visible.sumOf { it.size }.toFloat() / visible.size
                    val totalH = avgH * totalCount
                    if (totalH <= viewport) return@detectDragGestures
                    val thumbH = (viewport * visible.size / totalCount).coerceIn(minThumbPx, viewport)
                    val track = (viewport - thumbH).coerceAtLeast(1f)
                    val maxScroll = (totalH - viewport).coerceAtLeast(1f)
                    state.dispatchRawDelta(dragAmount.y * maxScroll / track)
                }
            },
    ) {
        val info = listState.layoutInfo
        val visible = info.visibleItemsInfo
        val totalCount = info.totalItemsCount
        if (totalCount <= 0 || visible.isEmpty()) return@Canvas
        val viewport = (info.viewportEndOffset - info.viewportStartOffset).toFloat()
        if (viewport <= 0f) return@Canvas
        // 内容未超出可视区域时不显示滚动条
        if (totalCount <= visible.size) return@Canvas

        // 用 连续的项目进度 (index + 首项已滚出比例) 计算滑块位置, 避免按平均项高估算导致的步进跳动
        val thumbH = (viewport * visible.size / totalCount).coerceIn(minThumbPx, viewport)
        val first = visible.first()
        val itemFraction = if (first.size > 0) {
            (-first.offset).toFloat() / first.size
        } else {
            0f
        }
        val progress = ((first.index + itemFraction.coerceIn(0f, 1f)) / totalCount).coerceIn(0f, 1f)
        val track = (viewport - thumbH).coerceAtLeast(0f)
        val top = track * progress
        val tw = thumbWidth.toPx()
        val left = (size.width - tw) / 2f

        drawRoundRect(
            color = thumbColor,
            topLeft = Offset(left, top),
            size = Size(tw, thumbH),
            cornerRadius = CornerRadius(tw / 2f, tw / 2f),
        )
    }
}
