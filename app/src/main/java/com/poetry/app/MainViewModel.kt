package com.poetry.app

import android.app.Application
import android.util.Log
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.poetry.app.data.AuthorItem
import com.poetry.app.data.CipaiItem
import com.poetry.app.data.DynastyItem
import com.poetry.app.data.PoemSummary
import com.poetry.app.data.PoetryRepository
import com.poetry.app.data.SearchCondition
import com.poetry.app.data.SearchField
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

sealed interface DbState {
    data class Preparing(val progress: Float) : DbState
    data class Error(val message: String) : DbState
    data object Ready : DbState
}

sealed interface Route {
    data object SearchTab : Route
    data object RandomTab : Route
    data object AuthorsTab : Route
    data class Poem(val id: Long, val terms: List<String> = emptyList()) : Route
    data class Author(val id: Long, val name: String) : Route
}

data class SearchUiState(
    /** 输入框中正在输入的文字(尚未成为条件胶囊) */
    val input: String = "",
    /** 输入框最左侧下拉选中的搜索对象 */
    val field: SearchField = SearchField.KEYWORD,
    /** 已添加的搜索条件胶囊(AND 关系) */
    val conditions: List<SearchCondition> = emptyList(),
    /** 正在编辑的条件(点击胶囊进入编辑, 确认后原位替换); null 表示普通新增 */
    val editingCondition: SearchCondition? = null,
    val loading: Boolean = false,
    val loadingMore: Boolean = false,
    /** 需要高亮的词(关键词词项 + 标题条件) */
    val highlightTerms: List<String> = emptyList(),
    val poems: List<PoemSummary> = emptyList(),
    val total: Int = 0,
    val authorHits: List<AuthorItem> = emptyList(),
    val searched: Boolean = false,
    val usedFts: Boolean = true,
    val likeFallback: Boolean = false,
    val error: String? = null,
)

class MainViewModel(application: Application) : AndroidViewModel(application) {

    private val app = application as PoetryApplication
    private val repo: PoetryRepository = app.repository

    val dbState = MutableStateFlow<DbState>(DbState.Preparing(0f))
    val tab = MutableStateFlow<Route>(Route.SearchTab)
    val backStack = MutableStateFlow<List<Route>>(emptyList())
    val searchState = MutableStateFlow(SearchUiState())
    val dynasties = MutableStateFlow<List<DynastyItem>>(emptyList())
    val cipaiList = MutableStateFlow<List<CipaiItem>>(emptyList())
    /** 随机诗词序列(仅保存在内存中, 退出/重新打开应用即清空) */
    val randomIds = MutableStateFlow<List<Long>>(emptyList())
    val randomCurrentIndex = MutableStateFlow(0)
    val randomLoading = MutableStateFlow(false)
    val randomError = MutableStateFlow<String?>(null)

    private var searchJob: Job? = null
    private var prepareJob: Job? = null

    init {
        prepare()
    }

    // ------------------------------------------------------------------ 启动初始化

    fun prepare() {
        if (prepareJob?.isActive == true) return
        prepareJob = viewModelScope.launch {
            dbState.value = DbState.Preparing(0f)
            try {
                app.database.prepare { p -> dbState.value = DbState.Preparing(p) }
                repo.ensureReady()
                dynasties.value = repo.listDynasties()
                cipaiList.value = repo.topCipai(8)
                dbState.value = DbState.Ready
            } catch (t: Throwable) {
                if (t is CancellationException) throw t
                Log.e(TAG, "数据库初始化失败", t)
                dbState.value = DbState.Error(t.message ?: "数据库初始化失败")
            }
        }
    }

    // ------------------------------------------------------------------ 导航

    fun openTab(route: Route) {
        backStack.value = emptyList()
        tab.value = route
        if (route == Route.RandomTab) ensureRandomFeed()
    }

    fun push(route: Route) {
        backStack.update { it + route }
    }

    fun pop() {
        backStack.update { if (it.isEmpty()) it else it.dropLast(1) }
    }

    fun openPoem(id: Long, terms: List<String> = emptyList()) {
        push(Route.Poem(id, terms))
    }

    /** 进入随机页时确保已有一首; 首次进入生成第 1 首 */
    fun ensureRandomFeed() {
        if (randomIds.value.isEmpty() && !randomLoading.value) appendRandomPoem()
    }

    /**
     * 向随机序列末尾追加一首新的随机诗词。
     * 序列只存在内存中: 不写入数据库/SharedPreferences, 退出或重新打开软件后自动清空。
     */
    fun appendRandomPoem() {
        if (randomLoading.value) return
        randomLoading.value = true
        randomError.value = null
        viewModelScope.launch {
            try {
                val exclude = randomIds.value.lastOrNull()?.let { setOf(it) } ?: emptySet()
                val id = repo.randomPoemId(exclude)
                if (id != null) {
                    randomIds.update { it + id }
                } else {
                    randomError.value = "暂时没有找到诗词"
                }
            } catch (e: CancellationException) {
                throw e
            } catch (t: Throwable) {
                Log.e(TAG, "随机诗词加载失败", t)
                randomError.value = t.message ?: "加载失败"
            } finally {
                randomLoading.value = false
            }
        }
    }

    fun onRandomPageChanged(index: Int) {
        if (index >= 0) randomCurrentIndex.value = index
    }

    // ------------------------------------------------------------------ 搜索

    fun onInputChange(text: String) {
        searchState.update { it.copy(input = text) }
    }

    fun onFieldChange(field: SearchField) {
        searchState.update { it.copy(field = field) }
    }

    /**
     * 点击条件胶囊: 把该条件载入输入框进入编辑状态, 不立即删除/重新搜索。
     * 再次点搜索时原位替换该条件; 若输入为空则取消编辑。
     */
    fun editCondition(cond: SearchCondition) {
        searchState.update {
            it.copy(
                input = cond.value,
                field = cond.field,
                editingCondition = cond,
            )
        }
    }

    /**
     * 放大镜 / 回车 / 搜索图标:
     * 输入框有文字 -> 新增条件, 或原位替换正在编辑的条件后搜索;
     * 输入框为空 -> 取消编辑(若有), 否则用已有条件重新搜索。
     */
    fun addConditionFromInput() {
        val st = searchState.value
        val value = st.input.trim()
        val editing = st.editingCondition
        if (value.isEmpty()) {
            if (editing != null) {
                // 清空输入后点搜索: 取消编辑, 保留原条件
                searchState.update { it.copy(editingCondition = null) }
                return
            }
            if (st.conditions.isNotEmpty()) launchSearch(st.conditions)
            return
        }
        val cond = SearchCondition(st.field, value)
        val newConditions = when {
            editing != null && editing in st.conditions -> {
                val idx = st.conditions.indexOf(editing)
                val replaced = st.conditions.toMutableList()
                replaced[idx] = cond
                replaced.distinct()
            }
            cond in st.conditions -> st.conditions
            else -> st.conditions + cond
        }
        searchState.update {
            it.copy(input = "", conditions = newConditions, editingCondition = null)
        }
        launchSearch(newConditions)
    }

    fun removeCondition(cond: SearchCondition) {
        val st = searchState.value
        val wasEditing = st.editingCondition == cond
        val newConditions = st.conditions - cond
        val clearInput = if (wasEditing) "" else st.input
        val restoreField = if (wasEditing) SearchField.KEYWORD else st.field
        if (newConditions.isEmpty()) {
            searchJob?.cancel()
            searchState.update {
                it.copy(
                    input = clearInput,
                    field = restoreField,
                    conditions = emptyList(),
                    editingCondition = null,
                    loading = false,
                    loadingMore = false,
                    poems = emptyList(),
                    total = 0,
                    highlightTerms = emptyList(),
                    authorHits = emptyList(),
                    searched = false,
                    error = null,
                )
            }
        } else {
            searchState.update {
                it.copy(
                    input = clearInput,
                    field = restoreField,
                    conditions = newConditions,
                    editingCondition = if (wasEditing) null else it.editingCondition,
                )
            }
            launchSearch(newConditions)
        }
    }

    /** 系统返回键: 删除最近添加的一个搜索条件; 没有条件时返回 false */
    fun removeLastCondition(): Boolean {
        val last = searchState.value.conditions.lastOrNull() ?: return false
        removeCondition(last)
        return true
    }

    fun clearConditions() {
        searchJob?.cancel()
        searchState.update {
            it.copy(
                input = "",
                conditions = emptyList(),
                editingCondition = null,
                loading = false,
                loadingMore = false,
                poems = emptyList(),
                total = 0,
                highlightTerms = emptyList(),
                authorHits = emptyList(),
                searched = false,
                error = null,
            )
        }
    }

    /** 点击「关键词」词条: 直接添加一个关键词条件胶囊并搜索 */
    fun selectKeyword(term: String) = addPresetCondition(SearchCondition(SearchField.KEYWORD, term))

    /** 点击首页「作者」词条: 直接添加一个作者条件胶囊并搜索 */
    fun selectAuthor(name: String) = addPresetCondition(SearchCondition(SearchField.AUTHOR, name))

    /** 点击首页「词牌」词条: 直接添加一个词牌条件胶囊并搜索 */
    fun selectCipai(name: String) = addPresetCondition(SearchCondition(SearchField.CIPAI, name))

    /** 点击首页「朝代」词条: 直接添加一个朝代条件胶囊并搜索 */
    fun selectDynasty(name: String) = addPresetCondition(SearchCondition(SearchField.DYNASTY, name))

    private fun addPresetCondition(cond: SearchCondition) {
        val st = searchState.value
        val newConditions = if (cond in st.conditions) st.conditions else st.conditions + cond
        searchState.update { it.copy(input = "", conditions = newConditions) }
        launchSearch(newConditions)
    }

    private fun launchSearch(conditions: List<SearchCondition>) {
        searchJob?.cancel()
        searchState.update {
            it.copy(
                conditions = conditions,
                loading = true,
                loadingMore = false,
                poems = emptyList(),
                total = 0,
                authorHits = emptyList(),
                highlightTerms = emptyList(),
                searched = true,
                error = null,
            )
        }
        searchJob = viewModelScope.launch { runSearch(conditions) }
    }

    private suspend fun runSearch(conditions: List<SearchCondition>) {
        try {
            val outcome = repo.search(conditions, SEARCH_PAGE_SIZE, 0)
            val authorHits = if (conditions.none { it.field == SearchField.AUTHOR }) {
                conditions
                    .filter { it.field == SearchField.KEYWORD || it.field == SearchField.TITLE }
                    .flatMap { repo.searchAuthors(it.value, 3) }
                    .distinctBy { it.id }
                    .take(AUTHOR_HIT_LIMIT)
            } else {
                emptyList()
            }
            if (searchState.value.conditions != conditions) return
            searchState.update {
                it.copy(
                    loading = false,
                    highlightTerms = outcome.terms,
                    poems = outcome.poems,
                    total = outcome.total,
                    authorHits = authorHits,
                    searched = true,
                    usedFts = outcome.usedFts,
                    likeFallback = outcome.likeFallback,
                )
            }
        } catch (e: CancellationException) {
            throw e
        } catch (t: Throwable) {
            if (searchState.value.conditions == conditions) {
                searchState.update {
                    it.copy(loading = false, searched = true, error = t.message ?: "搜索失败")
                }
            }
        }
    }

    fun loadMoreSearch() {
        val st = searchState.value
        if (st.loading || st.loadingMore || st.conditions.isEmpty()) return
        if (st.poems.isEmpty() || st.poems.size >= st.total) return
        val conditions = st.conditions
        val offset = st.poems.size
        viewModelScope.launch {
            searchState.update { if (it.conditions == conditions) it.copy(loadingMore = true) else it }
            try {
                val outcome = repo.search(conditions, SEARCH_PAGE_SIZE, offset)
                searchState.update { cur ->
                    if (cur.conditions != conditions) cur.copy(loadingMore = false)
                    else cur.copy(poems = cur.poems + outcome.poems, loadingMore = false)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Throwable) {
                searchState.update { if (it.conditions == conditions) it.copy(loadingMore = false) else it }
            }
        }
    }

    companion object {
        private const val TAG = "PoetryInit"
        const val SEARCH_PAGE_SIZE = 20
        const val AUTHOR_HIT_LIMIT = 5
    }
}
