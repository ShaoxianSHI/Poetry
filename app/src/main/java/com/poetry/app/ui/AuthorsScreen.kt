package com.poetry.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.poetry.app.MainViewModel
import com.poetry.app.Route
import com.poetry.app.data.AuthorItem
import kotlinx.coroutines.launch

private const val AUTHORS_PAGE_SIZE = 60

/**
 * 作者列表状态: 提升到页面外保存, 从作者详情返回(或切换标签)时保留已加载数据和滚动位置。
 */
class AuthorsTabState {
    val items = mutableStateListOf<AuthorItem>()
    val listState = LazyListState()
    var total by mutableIntStateOf(0)
    var loading by mutableStateOf(false)
    var endReached by mutableStateOf(false)
}

@Composable
fun rememberAuthorsTabState(): AuthorsTabState = remember { AuthorsTabState() }

@Composable
fun AuthorsTabScreen(vm: MainViewModel, state: AuthorsTabState) {
    val repo = rememberRepository()
    val scope = rememberCoroutineScope()

    fun loadNext() {
        if (state.loading || state.endReached) return
        state.loading = true
        scope.launch {
            try {
                val page = repo.listAuthors(AUTHORS_PAGE_SIZE, state.items.size)
                if (page.isEmpty()) {
                    state.endReached = true
                } else {
                    state.items.addAll(page)
                    if (state.total == 0) state.total = repo.countAuthors()
                    if (state.items.size >= state.total) state.endReached = true
                }
            } catch (_: Throwable) {
                state.endReached = true
            } finally {
                state.loading = false
            }
        }
    }

    LaunchedEffect(Unit) {
        if (state.items.isEmpty()) loadNext()
    }

    val shouldLoadMore by remember {
        derivedStateOf {
            val lastVisible = state.listState.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: 0
            lastVisible >= state.items.size - 8
        }
    }
    LaunchedEffect(shouldLoadMore, state.items.size) {
        if (shouldLoadMore && !state.endReached) loadNext()
    }

    Column(Modifier.fillMaxSize()) {
        Column(
            Modifier
                .fillMaxWidth()
                .padding(start = 16.dp, end = 16.dp, top = 10.dp, bottom = 8.dp),
        ) {
            Text(
                "作者",
                style = MaterialTheme.typography.headlineMedium.copy(
                    fontFamily = FontFamily.Serif,
                    fontWeight = FontWeight.Bold,
                ),
                color = MaterialTheme.colorScheme.primary,
            )
            Spacer(Modifier.height(2.dp))
            Text(
                if (state.total > 0) "共 ${state.total.formatCount()} 位作者，按作品数量排序" else "按作品数量排序",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Box(Modifier.fillMaxSize()) {
        LazyColumn(
            state = state.listState,
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            itemsIndexed(state.items, key = { _, a -> a.id }) { index, author ->
                AuthorRow(
                    rank = index + 1,
                    author = author,
                    onClick = { vm.push(Route.Author(author.id, author.name)) },
                )
            }
            if (state.loading) {
                item(key = "loading") {
                    Box(
                        Modifier
                            .fillMaxWidth()
                            .padding(14.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
                    }
                }
            }
        }
            VerticalScrollbar(
                listState = state.listState,
                modifier = Modifier
                    .align(Alignment.CenterEnd)
                    .padding(vertical = 4.dp),
            )
        }
    }
}
