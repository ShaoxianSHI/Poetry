package com.poetry.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.foundation.clickable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.poetry.app.data.AuthorItem
import com.poetry.app.data.PoemDetail
import com.poetry.app.data.PoemSummary
import kotlinx.coroutines.launch

private const val LIST_PAGE_SIZE = 30

/**
 * 作者详情页状态：提升到页面外保存，进入诗词详情再返回时保留已加载列表、作者简介与滚动位置。
 */
class AuthorDetailState {
    val poems = mutableStateListOf<PoemSummary>()
    val listState = LazyListState()
    var author by mutableStateOf<AuthorItem?>(null)
    var loading by mutableStateOf(false)
    var endReached by mutableStateOf(false)
}

@Composable
fun AuthorDetailScreen(
    authorId: Long,
    name: String,
    state: AuthorDetailState,
    onBack: () -> Unit,
    onOpenPoem: (Long) -> Unit,
) {
    val repo = rememberRepository()
    LaunchedEffect(authorId) {
        if (state.author == null) {
            state.author = repo.getAuthor(authorId)
        }
    }
    val a = state.author
    if (a == null) {
        // 等作者信息(含简介)加载完再渲染列表: 避免简介异步插入到列表顶部时
        // LazyColumn 锚定原第一项(诗作)导致页面看起来不在最上面
        AuthorLoadingScaffold(title = name, onBack = onBack)
        return
    }
    val subtitle = listOfNotNull(
        a.dynasty?.takeIf { it.isNotBlank() },
        "${a.poemCount.formatCount()} 首",
    ).joinToString(" · ")
    PagedPoemScaffold(
        key = authorId,
        state = state,
        title = name,
        subtitle = subtitle,
        onBack = onBack,
        total = a.poemCount,
        bio = a.bio,
        loadPage = { limit, offset -> repo.poemsByAuthor(authorId, limit, offset) },
        onOpenPoem = onOpenPoem,
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AuthorLoadingScaffold(title: String, onBack: () -> Unit) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Text(
                        title,
                        style = MaterialTheme.typography.titleLarge.copy(
                            fontFamily = FontFamily.Serif,
                            fontWeight = FontWeight.Bold,
                        ),
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "返回")
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.background,
                ),
            )
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { padding ->
        Box(
            Modifier
                .fillMaxSize()
                .padding(padding),
            contentAlignment = Alignment.Center,
        ) {
            CircularProgressIndicator()
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PagedPoemScaffold(
    key: Any,
    state: AuthorDetailState,
    title: String,
    subtitle: String,
    onBack: () -> Unit,
    total: Int?,
    bio: String? = null,
    loadPage: suspend (Int, Int) -> List<PoemSummary>,
    onOpenPoem: (Long) -> Unit,
) {
    val poems = state.poems
    val listState = state.listState
    val scope = rememberCoroutineScope()

    fun loadNext() {
        if (state.loading || state.endReached) return
        state.loading = true
        scope.launch {
            try {
                val page = loadPage(LIST_PAGE_SIZE, poems.size)
                if (page.isEmpty()) {
                    state.endReached = true
                } else {
                    poems.addAll(page)
                    val t = total
                    if (t != null && poems.size >= t) state.endReached = true
                }
            } catch (_: Throwable) {
                state.endReached = true
            } finally {
                state.loading = false
            }
        }
    }

    LaunchedEffect(key) {
        // 从诗词详情返回时 state 已有数据与滚动位置，不再重置
        if (state.poems.isEmpty() && !state.endReached) {
            state.loading = false
            loadNext()
        }
    }

    val shouldLoadMore by remember {
        derivedStateOf {
            val lastVisible = listState.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: 0
            lastVisible >= poems.size - 6
        }
    }
    LaunchedEffect(shouldLoadMore, poems.size) {
        if (shouldLoadMore && !state.endReached) loadNext()
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(
                            title,
                            style = MaterialTheme.typography.titleLarge.copy(
                                fontFamily = FontFamily.Serif,
                                fontWeight = FontWeight.Bold,
                            ),
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        if (subtitle.isNotBlank()) {
                            Text(
                                subtitle,
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "返回")
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.background,
                ),
            )
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { padding ->
        Box(
            Modifier
                .fillMaxSize()
                .padding(padding),
        ) {
        LazyColumn(
            state = listState,
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (!bio.isNullOrBlank()) {
                item(key = "bio") {
                    Surface(
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(14.dp),
                        color = MaterialTheme.colorScheme.surfaceContainerLow,
                    ) {
                        Column(Modifier.padding(horizontal = 14.dp, vertical = 12.dp)) {
                            Text(
                                "作者简介",
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.primary,
                            )
                            Spacer(Modifier.height(6.dp))
                            Text(
                                bio,
                                style = MaterialTheme.typography.bodyMedium.copy(lineHeight = 23.sp),
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
            }
            items(poems, key = { it.id }) { poem ->
                PoemListCard(poem, onClick = { onOpenPoem(poem.id) })
            }
            if (state.loading || poems.isEmpty()) {
                item(key = "loading") {
                    Box(
                        Modifier
                            .fillMaxWidth()
                            .padding(16.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp)
                    }
                }
            } else if (state.endReached) {
                item(key = "end") {
                    Text(
                        "— 已经到底了 —",
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(8.dp),
                        textAlign = TextAlign.Center,
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
            VerticalScrollbar(
                listState = listState,
                modifier = Modifier
                    .align(Alignment.CenterEnd)
                    .padding(vertical = 4.dp),
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PoemDetailScreen(
    poemId: Long,
    terms: List<String>,
    onBack: () -> Unit,
    onAuthorClick: (Long, String) -> Unit,
) {
    val repo = rememberRepository()
    var poem by remember { mutableStateOf<PoemDetail?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var showPingze by remember(poemId) { mutableStateOf(false) }
    var showVariants by remember(poemId) { mutableStateOf(false) }

    LaunchedEffect(poemId) {
        error = null
        poem = null
        showPingze = false
        showVariants = false
        try {
            poem = repo.getPoem(poemId)
            if (poem == null) error = "未找到这首诗词"
        } catch (t: Throwable) {
            error = t.message ?: "加载失败"
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("诗词详情", style = MaterialTheme.typography.titleMedium) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "返回")
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.background,
                ),
            )
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { padding ->
        val p = poem
        when {
            error != null -> Box(
                Modifier
                    .fillMaxSize()
                    .padding(padding)
                    .padding(32.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    "加载失败：$error",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
            }

            p == null -> Box(
                Modifier
                    .fillMaxSize()
                    .padding(padding),
                contentAlignment = Alignment.Center,
            ) {
                CircularProgressIndicator()
            }

            else -> {
                val hlColor = MaterialTheme.colorScheme.primary
                val hlBg = MaterialTheme.colorScheme.primary.copy(alpha = 0.10f)
                val lineStyle = MaterialTheme.typography.bodyLarge.copy(
                    fontFamily = FontFamily.Serif,
                    fontSize = 20.sp,
                    lineHeight = 34.sp,
                    letterSpacing = 0.5.sp,
                )
                Column(
                    Modifier
                        .fillMaxSize()
                        .padding(padding)
                        .verticalScroll(rememberScrollState())
                        .padding(horizontal = 20.dp, vertical = 8.dp),
                ) {
                    val title = remember(p.title, terms) {
                        buildHighlighted(p.title.ifBlank { "（无题）" }, terms, hlColor, hlBg)
                    }
                    Text(
                        text = title,
                        style = MaterialTheme.typography.headlineSmall.copy(
                            fontFamily = FontFamily.Serif,
                            fontWeight = FontWeight.Bold,
                            lineHeight = 34.sp,
                        ),
                    )
                    Spacer(Modifier.height(10.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        val dyn = p.dynasty
                        if (!dyn.isNullOrBlank()) {
                            MetaPill(dyn)
                            Spacer(Modifier.width(8.dp))
                        }
                        val genre = p.genre
                        if (!genre.isNullOrBlank()) {
                            MetaPill(genre)
                            Spacer(Modifier.width(8.dp))
                        }
                        Row(
                            modifier = Modifier
                                .clip(RoundedCornerShape(8.dp))
                                .clickable { onAuthorClick(p.authorId, p.author) }
                                .padding(horizontal = 4.dp, vertical = 4.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                p.author,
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
                        val pingze = p.pingze
                        if (pingze != null) {
                            Spacer(Modifier.weight(1f))
                            FilterChip(
                                selected = showPingze,
                                onClick = { showPingze = !showPingze },
                                label = { PingzeChipLabel(showPingze) },
                                colors = FilterChipDefaults.filterChipColors(
                                    containerColor = Color.Transparent,
                                    selectedContainerColor = Color.Transparent,
                                ),
                            )
                        }
                    }
                    Spacer(Modifier.height(16.dp))
                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                    Spacer(Modifier.height(18.dp))

                    val lines = remember(p.content) { p.content.split('\n') }
                    val pingzeLines = p.pingze
                    if (showPingze && pingzeLines != null) {
                        PingzeLegend()
                        Spacer(Modifier.height(12.dp))
                        PingzePoemLines(
                            lines = lines,
                            pingzeLines = pingzeLines,
                            terms = terms,
                        )
                    } else {
                        val body = remember(p.content, terms) {
                            buildHighlighted(p.content, terms, hlColor, hlBg)
                        }
                        SelectionContainer {
                            Text(text = body, style = lineStyle)
                        }
                    }

                    if (p.variants.isNotEmpty()) {
                        Spacer(Modifier.height(22.dp))
                        Surface(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { showVariants = true },
                            shape = RoundedCornerShape(12.dp),
                            color = MaterialTheme.colorScheme.surfaceContainerHigh,
                        ) {
                            Row(
                                Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Column(Modifier.weight(1f)) {
                                    Text(
                                        "异文 · ${p.variants.size} 个版本",
                                        style = MaterialTheme.typography.titleSmall,
                                        color = MaterialTheme.colorScheme.primary,
                                    )
                                    Spacer(Modifier.height(2.dp))
                                    Text(
                                        "查看不同版本的用字差异（${p.variants.joinToString("、") { it.sources.first() }} 等）",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                                Text(
                                    "查看 ›",
                                    style = MaterialTheme.typography.labelMedium,
                                    color = MaterialTheme.colorScheme.secondary,
                                )
                            }
                        }
                    }

                    Spacer(Modifier.height(24.dp))
                    val source = p.sourceLabel
                    if (source != null) {
                        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                        Spacer(Modifier.height(12.dp))
                        Text(
                            "出处：$source",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Spacer(Modifier.height(36.dp))
                }

                if (showVariants && p.variants.isNotEmpty()) {
                    VariantDialog(
                        content = p.content,
                        variants = p.variants,
                        onDismiss = { showVariants = false },
                    )
                }
            }
        }
    }
}
