package com.poetry.app.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.AssistChip
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.InputChip
import androidx.compose.material3.InputChipDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SuggestionChip
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.poetry.app.MainViewModel
import com.poetry.app.Route
import com.poetry.app.SearchUiState
import com.poetry.app.data.AuthorItem
import com.poetry.app.data.CipaiItem
import com.poetry.app.data.DynastyItem
import com.poetry.app.data.PoemSummary
import com.poetry.app.data.SearchCondition
import com.poetry.app.data.SearchField

/** 数据库中实际高频出现的名词/意象词(按正文词频挑选) */
private val KEYWORDS = listOf(
    "春风", "明月", "白云", "故人",
    "东风", "秋风", "梅花", "青山",
)

/** 首页推荐的最知名作者 */
private val FAMOUS_AUTHORS = listOf("李白", "杜甫", "苏轼", "白居易")

@Composable
fun SearchScreen(vm: MainViewModel, listState: LazyListState) {
    val state by vm.searchState.collectAsStateWithLifecycle()
    val dynasties by vm.dynasties.collectAsStateWithLifecycle()
    val cipaiList by vm.cipaiList.collectAsStateWithLifecycle()
    val randomLoading by vm.randomLoading.collectAsStateWithLifecycle()
    val focusManager = LocalFocusManager.current
    val keyboardController = LocalSoftwareKeyboardController.current
    val inputFocusRequester = remember { FocusRequester() }

    // 点击条件胶囊进入编辑: 自动聚焦输入框并弹出键盘
    LaunchedEffect(state.editingCondition) {
        if (state.editingCondition != null) {
            inputFocusRequester.requestFocus()
            keyboardController?.show()
        }
    }

    // 条件变化时回到结果顶部; 从详情返回时条件未变, 保留原来的滚动位置
    var lastScrolledConditions by remember { mutableStateOf(state.conditions) }
    LaunchedEffect(state.conditions) {
        if (lastScrolledConditions != state.conditions) {
            lastScrolledConditions = state.conditions
            listState.scrollToItem(0)
        }
    }
    // 条件清空回到首页时重置滚动位置, 下次搜索从顶部开始
    LaunchedEffect(state.conditions.isEmpty()) {
        if (state.conditions.isEmpty()) {
            lastScrolledConditions = emptyList()
            listState.scrollToItem(0)
        }
    }

    Column(Modifier.fillMaxSize()) {
        Column(
            Modifier
                .fillMaxWidth()
                .padding(start = 16.dp, end = 16.dp, top = 10.dp, bottom = 4.dp),
        ) {
            Text(
                "Poetry",
                style = MaterialTheme.typography.headlineMedium.copy(
                    fontFamily = FontFamily.Serif,
                    fontWeight = FontWeight.Bold,
                ),
                color = MaterialTheme.colorScheme.primary,
            )
            Spacer(Modifier.height(8.dp))
            SearchInputRow(
                input = state.input,
                field = state.field,
                focusRequester = inputFocusRequester,
                onInputChange = vm::onInputChange,
                onFieldChange = vm::onFieldChange,
                onAdd = {
                    focusManager.clearFocus()
                    vm.addConditionFromInput()
                },
            )
            if (state.conditions.isNotEmpty()) {
                Spacer(Modifier.height(8.dp))
                ActiveConditionsRow(
                    conditions = state.conditions,
                    editing = state.editingCondition,
                    onEdit = vm::editCondition,
                    onRemove = vm::removeCondition,
                    onClearAll = vm::clearConditions,
                )
            }
        }

        when {
            state.conditions.isEmpty() -> SearchLanding(
                dynasties = dynasties,
                cipaiList = cipaiList,
                randomLoading = randomLoading,
                onKeywordClick = vm::selectKeyword,
                onAuthorClick = vm::selectAuthor,
                onCipaiClick = vm::selectCipai,
                onDynastyClick = { vm.selectDynasty(it.name) },
                onRandom = vm::openRandomPoem,
            )

            state.loading && state.poems.isEmpty() ->
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator()
                }

            state.error != null ->
                Box(Modifier.fillMaxSize().padding(32.dp), contentAlignment = Alignment.Center) {
                    Text(
                        "搜索出错：${state.error}",
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        textAlign = TextAlign.Center,
                    )
                }

            else -> SearchResults(
                state = state,
                listState = listState,
                onAuthorClick = { vm.push(Route.Author(it.id, it.name)) },
                onPoemClick = { vm.openPoem(it.id, state.highlightTerms) },
                onLoadMore = vm::loadMoreSearch,
            )
        }
    }
}

// ---------------------------------------------------------------------------- 输入区

@Composable
private fun SearchInputRow(
    input: String,
    field: SearchField,
    focusRequester: FocusRequester,
    onInputChange: (String) -> Unit,
    onFieldChange: (SearchField) -> Unit,
    onAdd: () -> Unit,
) {
    val interactionSource = remember { MutableInteractionSource() }
    val focused by interactionSource.collectIsFocusedAsState()
    val borderColor = if (focused) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.surface,
        border = BorderStroke(if (focused) 1.5.dp else 1.dp, borderColor),
    ) {
        Row(
            modifier = Modifier.padding(start = 4.dp, end = 2.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            FieldDropdown(field = field, onSelect = onFieldChange)
            Box(
                Modifier
                    .width(1.dp)
                    .height(22.dp)
                    .background(MaterialTheme.colorScheme.outlineVariant),
            )
            Box(
                Modifier
                    .weight(1f)
                    .padding(horizontal = 10.dp, vertical = 12.dp),
            ) {
                BasicTextField(
                    value = input,
                    onValueChange = onInputChange,
                    modifier = Modifier
                        .fillMaxWidth()
                        .focusRequester(focusRequester),
                    singleLine = true,
                    textStyle = MaterialTheme.typography.bodyLarge.copy(color = MaterialTheme.colorScheme.onSurface),
                    cursorBrush = SolidColor(MaterialTheme.colorScheme.primary),
                    interactionSource = interactionSource,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { onAdd() }),
                )
            }
            IconButton(onClick = onAdd) {
                Icon(
                    Icons.Default.Search,
                    contentDescription = "添加搜索条件",
                    tint = MaterialTheme.colorScheme.primary,
                )
            }
        }
    }
}

@Composable
private fun FieldDropdown(field: SearchField, onSelect: (SearchField) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    Box {
        Row(
            modifier = Modifier
                .clickable { expanded = true }
                .padding(start = 8.dp, end = 4.dp, top = 12.dp, bottom = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                field.label,
                style = MaterialTheme.typography.titleSmall,
                color = MaterialTheme.colorScheme.primary,
            )
            Icon(
                Icons.Default.ArrowDropDown,
                contentDescription = "选择搜索对象",
                tint = MaterialTheme.colorScheme.primary,
                modifier = Modifier.size(20.dp),
            )
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            SearchField.entries.forEach { f ->
                DropdownMenuItem(
                    text = {
                        Text(
                            f.label,
                            color = if (f == field) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,
                            fontWeight = if (f == field) FontWeight.SemiBold else FontWeight.Normal,
                        )
                    },
                    onClick = {
                        expanded = false
                        onSelect(f)
                    },
                )
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ActiveConditionsRow(
    conditions: List<SearchCondition>,
    editing: SearchCondition?,
    onEdit: (SearchCondition) -> Unit,
    onRemove: (SearchCondition) -> Unit,
    onClearAll: () -> Unit,
) {
    FlowRow(
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalArrangement = Arrangement.spacedBy(0.dp),
    ) {
        conditions.forEach { c ->
            val isEditing = c == editing
            InputChip(
                selected = true,
                onClick = { onEdit(c) },
                label = { Text("${c.field.label}：${c.value}") },
                colors = if (isEditing) {
                    InputChipDefaults.inputChipColors(
                        containerColor = MaterialTheme.colorScheme.primaryContainer,
                        labelColor = MaterialTheme.colorScheme.onPrimaryContainer,
                        trailingIconColor = MaterialTheme.colorScheme.onPrimaryContainer,
                    )
                } else {
                    InputChipDefaults.inputChipColors()
                },
                trailingIcon = {
                    Icon(
                        Icons.Default.Close,
                        contentDescription = "移除条件",
                        modifier = Modifier
                            .size(18.dp)
                            .clickable { onRemove(c) },
                    )
                },
            )
        }
        AssistChip(onClick = onClearAll, label = { Text("清除条件") })
    }
}

// ---------------------------------------------------------------------------- 首页(无条件下)

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SearchLanding(
    dynasties: List<DynastyItem>,
    cipaiList: List<CipaiItem>,
    randomLoading: Boolean,
    onKeywordClick: (String) -> Unit,
    onAuthorClick: (String) -> Unit,
    onCipaiClick: (String) -> Unit,
    onDynastyClick: (DynastyItem) -> Unit,
    onRandom: () -> Unit,
) {
    Column(
        Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp),
    ) {
        Spacer(Modifier.height(6.dp))
        Text("关键词", style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(6.dp))
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            KEYWORDS.chunked(4).forEach { rowItems ->
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    rowItems.forEach { tag ->
                        SuggestionChip(
                            onClick = { onKeywordClick(tag) },
                            modifier = Modifier.weight(1f),
                            label = {
                                Text(
                                    tag,
                                    modifier = Modifier.fillMaxWidth(),
                                    textAlign = TextAlign.Center,
                                )
                            },
                        )
                    }
                    repeat(4 - rowItems.size) {
                        Spacer(Modifier.weight(1f))
                    }
                }
            }
        }
        Spacer(Modifier.height(20.dp))

        Text("作者", style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(6.dp))
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            FAMOUS_AUTHORS.forEach { name ->
                SuggestionChip(
                    onClick = { onAuthorClick(name) },
                    modifier = Modifier.weight(1f),
                    label = {
                        Text(
                            name,
                            modifier = Modifier.fillMaxWidth(),
                            textAlign = TextAlign.Center,
                            fontFamily = FontFamily.Serif,
                        )
                    },
                )
            }
            repeat(4 - FAMOUS_AUTHORS.size) {
                Spacer(Modifier.weight(1f))
            }
        }
        Spacer(Modifier.height(20.dp))

        if (cipaiList.isNotEmpty()) {
            Text("词牌", style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.height(6.dp))
            // 与关键词/作者一致的 SuggestionChip; 自然宽度, 两端对齐铺满一行, 不换行不截断
            FlowRow(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalArrangement = Arrangement.spacedBy(2.dp),
            ) {
                cipaiList.take(4).forEach { c ->
                    SuggestionChip(
                        onClick = { onCipaiClick(c.name) },
                        label = {
                            Text(
                                c.name,
                                fontFamily = FontFamily.Serif,
                                maxLines = 1,
                                softWrap = false,
                            )
                        },
                    )
                }
            }
            Spacer(Modifier.height(20.dp))
        }

        Text("朝代", style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(6.dp))
        // 四列等宽网格, 与关键词/作者一致 (两端对齐)
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            dynasties.chunked(4).forEach { rowItems ->
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    rowItems.forEach { d ->
                        SuggestionChip(
                            onClick = { onDynastyClick(d) },
                            modifier = Modifier.weight(1f),
                            label = {
                                Text(
                                    d.name,
                                    modifier = Modifier.fillMaxWidth(),
                                    textAlign = TextAlign.Center,
                                )
                            },
                        )
                    }
                    // 末行不足 4 个时保持与上方相同的列宽 (留空列)
                    repeat(4 - rowItems.size) {
                        Spacer(Modifier.weight(1f))
                    }
                }
            }
        }
        Spacer(Modifier.height(24.dp))

        FilledTonalButton(
            onClick = onRandom,
            enabled = !randomLoading,
            modifier = Modifier
                .fillMaxWidth()
                .height(48.dp),
        ) {
            if (randomLoading) {
                CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
            } else {
                Icon(Icons.Default.Refresh, contentDescription = null, modifier = Modifier.size(18.dp))
            }
            Spacer(Modifier.width(8.dp))
            Text("随便读一首")
        }
        Spacer(Modifier.height(24.dp))
        Text(
            "共收录 1,103,278 首诗词曲赋，支持按标题、作者、诗句关键词检索。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Spacer(Modifier.height(16.dp))
    }
}

// ---------------------------------------------------------------------------- 结果区

@Composable
private fun SearchResults(
    state: SearchUiState,
    listState: LazyListState,
    onAuthorClick: (AuthorItem) -> Unit,
    onPoemClick: (PoemSummary) -> Unit,
    onLoadMore: () -> Unit,
) {
    val conditionsKey = remember(state.conditions) { state.conditions.hashCode() }
    Box(Modifier.fillMaxSize()) {
    LazyColumn(
        state = listState,
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        if (state.authorHits.isNotEmpty()) {
            item(key = "author-hits") {
                Column {
                    Text("相关作者", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.height(6.dp))
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        state.authorHits.forEach { a ->
                            AuthorHitRow(a, onClick = { onAuthorClick(a) })
                        }
                    }
                }
            }
        }

        if (state.total > 0) {
            item(key = "header") {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        "找到 ${state.total.formatCount()} 首相关诗词",
                        style = MaterialTheme.typography.titleSmall,
                    )
                    if (state.likeFallback) {
                        Spacer(Modifier.width(6.dp))
                        Text(
                            "单字检索 · 全表扫描",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        } else if (!state.loading) {
            item(key = "empty") {
                Column(
                    Modifier
                        .fillMaxWidth()
                        .padding(vertical = 36.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Text("没有找到相关诗词", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.height(6.dp))
                    Text(
                        "试试更换关键词，或移除部分搜索条件",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }

        items(state.poems, key = { it.id }) { poem ->
            PoemResultCard(poem, state.highlightTerms, onClick = { onPoemClick(poem) })
        }

        if (state.poems.isNotEmpty() && state.poems.size < state.total) {
            item(key = "load-more") {
                LaunchedEffect(state.poems.size, conditionsKey) { onLoadMore() }
                Box(
                    Modifier
                        .fillMaxWidth()
                        .padding(8.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    if (state.loadingMore) {
                        CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
                    } else {
                        Text(
                            "加载更多…",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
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

@Composable
private fun AuthorHitRow(author: AuthorItem, onClick: () -> Unit) {
    Surface(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
        shape = RoundedCornerShape(12.dp),
        color = MaterialTheme.colorScheme.secondaryContainer.copy(alpha = 0.55f),
    ) {
        Row(
            Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                Text(
                    author.name,
                    style = MaterialTheme.typography.titleMedium.copy(fontFamily = FontFamily.Serif),
                    color = MaterialTheme.colorScheme.onSecondaryContainer,
                )
                val sub = listOfNotNull(
                    author.dynasty?.takeIf { it.isNotBlank() },
                    "${author.poemCount.formatCount()} 首作品",
                ).joinToString(" · ")
                Text(sub, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.75f))
            }
            Text(
                "查看 ›",
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.secondary,
            )
        }
    }
}
