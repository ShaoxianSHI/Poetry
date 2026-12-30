package com.poetry.app.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.poetry.app.DbState
import com.poetry.app.MainViewModel
import com.poetry.app.Route

@Composable
fun RootScreen(vm: MainViewModel) {
    val dbState by vm.dbState.collectAsStateWithLifecycle()
    when (val s = dbState) {
        is DbState.Preparing -> PreparingScreen(s.progress)
        is DbState.Error -> ErrorScreen(s.message, onRetry = vm::prepare)
        DbState.Ready -> MainContent(vm)
    }
}

@Composable
private fun PreparingScreen(progress: Float) {
    Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(horizontal = 36.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            Text(
                "Poetry",
                style = MaterialTheme.typography.displaySmall.copy(fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold),
                color = MaterialTheme.colorScheme.primary,
            )
            Spacer(Modifier.height(6.dp))
            Text("诗词总集", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.height(44.dp))
            LinearProgressIndicator(
                progress = { progress.coerceIn(0f, 1f) },
                modifier = Modifier
                    .fillMaxWidth()
                    .height(6.dp)
                    .clip(RoundedCornerShape(3.dp)),
            )
            Spacer(Modifier.height(14.dp))
            val pct = (progress.coerceIn(0f, 1f) * 100).toInt()
            Text(
                if (progress < 1f) "首次启动，正在解压诗词数据库… $pct%" else "正在加载…",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun ErrorScreen(message: String, onRetry: () -> Unit) {
    Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(32.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            Text(
                "数据库初始化失败",
                style = MaterialTheme.typography.titleLarge,
                color = MaterialTheme.colorScheme.primary,
                textAlign = TextAlign.Center,
            )
            Spacer(Modifier.height(10.dp))
            Text(
                message,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
            Spacer(Modifier.height(24.dp))
            Button(onClick = onRetry) { Text("重试") }
        }
    }
}

@Composable
private fun MainContent(vm: MainViewModel) {
    val tab by vm.tab.collectAsStateWithLifecycle()
    val stack by vm.backStack.collectAsStateWithLifecycle()
    val searchState by vm.searchState.collectAsStateWithLifecycle()
    val current = stack.lastOrNull()
    // 提升到这里: 进入详情再返回时保留搜索结果 / 作者列表 / 作者详情列表的滚动位置
    val searchListState = rememberLazyListState()
    val authorsTabState = rememberAuthorsTabState()
    val authorDetailStates = remember { mutableMapOf<Long, AuthorDetailState>() }

    BackHandler(enabled = stack.isNotEmpty()) { vm.pop() }
    // 搜索页有搜索条件时, 返回键先移除最近添加的条件, 而不是直接退出
    BackHandler(
        enabled = stack.isEmpty() && tab == Route.SearchTab && searchState.conditions.isNotEmpty(),
    ) {
        vm.removeLastCondition()
    }

    if (current == null) {
        Scaffold(
            // 不在这里加 imePadding: 否则软键盘弹出时会把底部导航栏一起顶到键盘上方
            modifier = Modifier.fillMaxSize(),
            containerColor = MaterialTheme.colorScheme.background,
            bottomBar = {
                PoetryBottomBar(
                    selected = tab,
                    onSelect = { vm.openTab(it) },
                )
            },
        ) { padding ->
            Box(
                Modifier
                    .fillMaxSize()
                    .padding(padding),
            ) {
                when (tab) {
                    Route.RandomTab -> RandomScreen(vm)
                    Route.AuthorsTab -> AuthorsTabScreen(vm, authorsTabState)
                    else -> SearchScreen(vm, searchListState)
                }
            }
        }
    } else {
        when (current) {
            is Route.Poem -> PoemDetailScreen(
                poemId = current.id,
                terms = current.terms,
                onBack = { vm.pop() },
                onAuthorClick = { authorId, name -> vm.push(Route.Author(authorId, name)) },
            )
            is Route.Author -> AuthorDetailScreen(
                authorId = current.id,
                name = current.name,
                state = authorDetailStates.getOrPut(current.id) { AuthorDetailState() },
                onBack = { vm.pop() },
                onOpenPoem = { vm.openPoem(it) },
            )
            else -> Unit
        }
    }
}

/**
 * 悬浮圆角胶囊底栏: 形状与 Gallery-android / Health-android 的 Things 3 风格底栏一致
 * (28dp 圆角悬浮胶囊 + 1dp 描边 + 轻阴影, 选中项不使用指示条), 配色沿用本应用主题。
 */
@Composable
private fun PoetryBottomBar(
    selected: Route,
    onSelect: (Route) -> Unit,
) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 24.dp, vertical = 12.dp),
    ) {
        val navBarInset = WindowInsets.navigationBars
            .asPaddingValues()
            .calculateBottomPadding()
        val shape = RoundedCornerShape(28.dp)
        Box(
            modifier = Modifier
                .matchParentSize()
                .padding(bottom = navBarInset + 8.dp)
                .shadow(8.dp, shape, clip = false)
                .clip(shape)
                .background(MaterialTheme.colorScheme.surfaceContainer)
                .border(1.dp, MaterialTheme.colorScheme.outlineVariant, shape),
        )
        NavigationBar(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp),
            containerColor = Color.Transparent,
            tonalElevation = 0.dp,
        ) {
            val itemColors = NavigationBarItemDefaults.colors(
                selectedIconColor = MaterialTheme.colorScheme.primary,
                selectedTextColor = MaterialTheme.colorScheme.primary,
                indicatorColor = Color.Transparent,
                unselectedIconColor = MaterialTheme.colorScheme.onSurfaceVariant,
                unselectedTextColor = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            NavigationBarItem(
                selected = selected == Route.SearchTab,
                onClick = { onSelect(Route.SearchTab) },
                icon = { Icon(Icons.Default.Search, contentDescription = null) },
                label = { Text("搜索") },
                colors = itemColors,
            )
            NavigationBarItem(
                selected = selected == Route.RandomTab,
                onClick = { onSelect(Route.RandomTab) },
                icon = { Icon(Icons.Default.Refresh, contentDescription = null) },
                label = { Text("随机") },
                colors = itemColors,
            )
            NavigationBarItem(
                selected = selected == Route.AuthorsTab,
                onClick = { onSelect(Route.AuthorsTab) },
                icon = { Icon(Icons.Default.Person, contentDescription = null) },
                label = { Text("作者") },
                colors = itemColors,
            )
        }
    }
}
