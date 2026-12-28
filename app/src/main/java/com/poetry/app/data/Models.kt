package com.poetry.app.data

data class PoemSummary(
    val id: Long,
    val title: String,
    val author: String,
    val dynasty: String?,
    val content: String,
    val collection: String?,
)

/** 一处版本异文: pos 为正文 token 字序号(从 0 起), ours 为空表示异文在此处多出 variant */
data class VariantOp(
    val pos: Int,
    val ours: String,
    val variant: String,
)

data class PoemVariant(
    val sources: List<String>,
    val ops: List<VariantOp>,
)

data class PoemDetail(
    val id: Long,
    val authorId: Long,
    val title: String,
    val author: String,
    val dynasty: String?,
    val content: String,
    /** 体裁: 五言绝句/七言律诗/词/曲/乐府诗/残篇等 (见 tools/poem_rules.py) */
    val genre: String? = null,
    val collection: String?,
    val volume: String?,
    val section: String?,
    val chapter: String?,
    val variants: List<PoemVariant> = emptyList(),
    /** 逐行平仄, 与正文各行一一对应; 无数据时为 null */
    val pingze: List<String>? = null,
) {
    val sourceLabel: String?
        get() {
            val parts = listOfNotNull(collection, volume, section, chapter).filter { it.isNotBlank() }
            return if (parts.isEmpty()) null else parts.joinToString(" · ")
        }
}

data class AuthorItem(
    val id: Long,
    val name: String,
    val dynasty: String?,
    val poemCount: Int,
    val bio: String? = null,
)

data class DynastyItem(
    val id: Long,
    val name: String,
    val poemCount: Int,
)

/** 搜索对象(输入框最左侧下拉选择) */
enum class SearchField(val label: String) {
    KEYWORD("关键词"),
    TITLE("标题"),
    AUTHOR("作者"),
    CIPAI("词牌"),
    DYNASTY("朝代"),
}

data class CipaiItem(
    val name: String,
    val count: Int,
)

/** 一个搜索条件胶囊 */
data class SearchCondition(val field: SearchField, val value: String)

data class SearchOutcome(
    /** 需要高亮的词(关键词词项 + 标题条件) */
    val terms: List<String>,
    val poems: List<PoemSummary>,
    val total: Int,
    val usedFts: Boolean,
    /** 是否因为单字关键词而退回 LIKE 全表扫描 */
    val likeFallback: Boolean = false,
)
