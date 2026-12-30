package com.poetry.app.ui

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.pager.PagerDefaults
import androidx.compose.foundation.pager.PagerSnapDistance
import androidx.compose.foundation.pager.VerticalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.poetry.app.MainViewModel
import com.poetry.app.Route
import com.poetry.app.data.PoemDetail

/**
 * 随机诗词流: 全屏一页一首, 上滑切换下一首随机诗词, 下滑回看之前刷过的诗词。
 * 序列保存在 MainViewModel 的内存中, 不做持久化; 退出/重新打开软件后清空。
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun RandomScreen(vm: MainViewModel) {
    val ids by vm.randomIds.collectAsStateWithLifecycle()
    val loading by vm.randomLoading.collectAsStateWithLifecycle()
    val error by vm.randomError.collectAsStateWithLifecycle()
    val idsState = rememberUpdatedState(ids)
    val initialPage = remember { vm.randomCurrentIndex.value.coerceAtLeast(0) }
    val pagerState = rememberPagerState(
        initialPage = initialPage,
        pageCount = { maxOf(idsState.value.size + 1, 1) },
    )
    // 官方 PagerDefaults.flingBehavior: 高速 fling 一定翻页; 低速拖动默认要超过 50% 页面才翻页,
    // 这里调到 20% 让"滑得远"也能触发翻页 (AndroidX PagerScrollingTest 也用 0.2f)。
    val pagerFlingBehavior = PagerDefaults.flingBehavior(
        state = pagerState,
        pagerSnapDistance = PagerSnapDistance.atMost(1),
        snapPositionalThreshold = 0.2f,
    )

    LaunchedEffect(Unit) { vm.ensureRandomFeed() }

    LaunchedEffect(pagerState, ids.size) {
        if (ids.isEmpty()) return@LaunchedEffect
        snapshotFlow { pagerState.settledPage }.collect { page ->
            val currentIds = vm.randomIds.value
            if (currentIds.isEmpty()) return@collect
            val index = page.coerceIn(0, currentIds.lastIndex)
            vm.onRandomPageChanged(index)
            if (page >= currentIds.lastIndex) {
                vm.appendRandomPoem()
            }
        }
    }

    if (ids.isEmpty()) {
        RandomPlaceholder(
            loading = loading || error == null,
            error = error,
            onRetry = vm::appendRandomPoem,
        )
        return
    }

    Box(Modifier.fillMaxSize()) {
        VerticalPager(
            state = pagerState,
            modifier = Modifier.fillMaxSize(),
            beyondViewportPageCount = 1,
            flingBehavior = pagerFlingBehavior,
        ) { page ->
            val currentIds = idsState.value
            val id = currentIds.getOrNull(page)
            if (id != null) {
                RandomPoemPage(
                    poemId = id,
                    onAuthorClick = { authorId, name -> vm.push(Route.Author(authorId, name)) },
                    onOpenDetail = { vm.openPoem(id) },
                )
            } else {
                RandomPlaceholder(
                    loading = loading,
                    error = error,
                    onRetry = vm::appendRandomPoem,
                )
            }
        }
    }
}

@Composable
private fun RandomPlaceholder(
    loading: Boolean,
    error: String?,
    onRetry: () -> Unit,
) {
    Box(
        Modifier
            .fillMaxSize()
            .padding(32.dp),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            if (loading) {
                CircularProgressIndicator(Modifier.size(28.dp), strokeWidth = 2.5.dp)
                Spacer(Modifier.height(12.dp))
                Text(
                    "正在随机挑选一首诗词…",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            } else {
                Text(
                    error ?: "暂时没有找到诗词",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
                Spacer(Modifier.height(12.dp))
                Button(onClick = onRetry) { Text(if (error != null) "重试" else "加载下一首") }
            }
        }
    }
}

@Composable
private fun RandomPoemPage(
    poemId: Long,
    onAuthorClick: (Long, String) -> Unit,
    onOpenDetail: () -> Unit,
) {
    val repo = rememberRepository()
    var poem by remember(poemId) { mutableStateOf<PoemDetail?>(null) }
    var error by remember(poemId) { mutableStateOf<String?>(null) }
    var reloadKey by remember(poemId) { mutableStateOf(0) }

    LaunchedEffect(poemId, reloadKey) {
        error = null
        poem = null
        try {
            val loaded = repo.getPoem(poemId)
            if (loaded == null) error = "未找到这首诗词" else poem = loaded
        } catch (t: Throwable) {
            error = t.message ?: "加载失败"
        }
    }

    when {
        error != null -> Box(
            Modifier
                .fillMaxSize()
                .padding(32.dp),
            contentAlignment = Alignment.Center,
        ) {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text(
                    "加载失败：$error",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
                Spacer(Modifier.height(12.dp))
                Button(onClick = { reloadKey++ }) { Text("重试") }
            }
        }

        poem == null -> Box(
            Modifier.fillMaxSize(),
            contentAlignment = Alignment.Center,
        ) {
            CircularProgressIndicator()
        }

        else -> RandomPoemContent(poem = poem!!, onAuthorClick = onAuthorClick, onOpenDetail = onOpenDetail)
    }
}

@Composable
private fun RandomPoemContent(
    poem: PoemDetail,
    onAuthorClick: (Long, String) -> Unit,
    onOpenDetail: () -> Unit,
) {
    val lineHeight = 34.sp
    val lineStyle = MaterialTheme.typography.bodyLarge.copy(
        fontFamily = FontFamily.Serif,
        fontSize = 20.sp,
        lineHeight = lineHeight,
        letterSpacing = 0.5.sp,
    )
    // 不在 Pager 页内嵌同方向 verticalScroll: AndroidX PagerNestedScrollContentTest 表明
    // 同方向可滚动子项会吃掉高速 fling, 导致 Pager 不翻页。长诗放不下时提供"查看全文"进详情页。
    Column(
        Modifier
            .fillMaxSize()
            .padding(horizontal = 24.dp, vertical = 18.dp),
    ) {
        Text(
            poem.title.ifBlank { "（无题）" },
            style = MaterialTheme.typography.headlineSmall.copy(
                fontFamily = FontFamily.Serif,
                fontWeight = FontWeight.Bold,
                lineHeight = 34.sp,
            ),
        )
        Spacer(Modifier.height(10.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            val dyn = poem.dynasty
            if (!dyn.isNullOrBlank()) {
                MetaPill(dyn)
                Spacer(Modifier.width(8.dp))
            }
            val genre = poem.genre
            if (!genre.isNullOrBlank()) {
                MetaPill(genre)
                Spacer(Modifier.width(8.dp))
            }
            Row(
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .clickable { onAuthorClick(poem.authorId, poem.author) }
                    .padding(horizontal = 4.dp, vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    poem.author,
                    style = MaterialTheme.typography.titleSmall.copy(fontFamily = FontFamily.Serif),
                    color = MaterialTheme.colorScheme.primary,
                )
                Spacer(Modifier.width(2.dp))
                Text(
                    "›",
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
        }
        Spacer(Modifier.height(16.dp))
        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
        Spacer(Modifier.height(20.dp))

        var truncated by remember(poem.id) { mutableStateOf(false) }
        BoxWithConstraints(
            Modifier
                .fillMaxWidth()
                .weight(1f),
        ) {
            val lineHeightDp = with(LocalDensity.current) { lineHeight.toDp() }
            val maxLines = ((maxHeight - 40.dp) / lineHeightDp).toInt().coerceAtLeast(1)
            SelectionContainer {
                Text(
                    text = poem.content,
                    style = lineStyle,
                    maxLines = maxLines,
                    overflow = TextOverflow.Ellipsis,
                    onTextLayout = { result -> truncated = result.hasVisualOverflow },
                )
            }
            if (truncated) {
                TextButton(
                    onClick = onOpenDetail,
                    modifier = Modifier.align(Alignment.BottomEnd),
                ) {
                    Text("查看全文")
                }
            }
        }

        Spacer(Modifier.height(8.dp))
        val source = poem.sourceLabel
        if (source != null) {
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            Spacer(Modifier.height(12.dp))
            Text(
                "出处：$source",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Spacer(Modifier.height(4.dp))
    }
}
