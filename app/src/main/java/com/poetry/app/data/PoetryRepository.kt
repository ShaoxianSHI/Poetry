package com.poetry.app.data

import androidx.sqlite.SQLiteStatement
import kotlin.random.Random

class PoetryRepository(private val database: PoetryDatabase) {

    @Volatile
    private var t2sMap: Map<String, String>? = null

    /** 预热: 打开数据库并加载繁->简字表 */
    suspend fun ensureReady() {
        t2s()
    }

    private suspend fun t2s(): Map<String, String> {
        t2sMap?.let { return it }
        val loaded = database.query { conn ->
            val m = HashMap<String, String>(8192)
            conn.prepare("SELECT src, dst FROM t2s_map").use { st ->
                while (st.step()) m[st.getText(0)] = st.getText(1)
            }
            m
        }
        t2sMap = loaded
        return loaded
    }

    // ------------------------------------------------------------------ 搜索

    /**
     * 多条件搜索, 条件之间 AND:
     *  - KEYWORD: FTS5 bigram 取候选 -> 回表 LIKE 精确校验; 含单字词项时回退 LIKE 全表扫描
     *  - TITLE / AUTHOR / DYNASTY: LIKE 短语匹配
     */
    suspend fun search(conditions: List<SearchCondition>, limit: Int, offset: Int): SearchOutcome {
        if (conditions.isEmpty()) return SearchOutcome(emptyList(), emptyList(), 0, true, false)
        val t2s = t2s()
        val keywordTerms = ArrayList<String>()
        val titleTerms = ArrayList<String>()
        val authorTerms = ArrayList<String>()
        val cipaiTerms = ArrayList<String>()
        val dynastyTerms = ArrayList<String>()
        for (c in conditions) {
            when (c.field) {
                SearchField.KEYWORD -> keywordTerms.addAll(TextUtils.parseTerms(c.value, t2s))
                SearchField.TITLE -> TextUtils.normalizePhrase(c.value, t2s).takeIf { it.isNotEmpty() }?.let { titleTerms.add(it) }
                SearchField.AUTHOR -> TextUtils.normalizePhrase(c.value, t2s).takeIf { it.isNotEmpty() }?.let { authorTerms.add(it) }
                SearchField.CIPAI -> TextUtils.normalizePhrase(c.value, t2s).takeIf { it.isNotEmpty() }?.let { cipaiTerms.add(it) }
                SearchField.DYNASTY -> TextUtils.normalizePhrase(c.value, t2s).takeIf { it.isNotEmpty() }?.let { dynastyTerms.add(it) }
            }
        }
        val kw = keywordTerms.distinct()
        val titles = titleTerms.distinct()
        val authors = authorTerms.distinct()
        val cipais = cipaiTerms.distinct()
        val dynasties = dynastyTerms.distinct()
        val highlight = (kw + titles + cipais).distinct()
        if (kw.isEmpty() && titles.isEmpty() && authors.isEmpty() && cipais.isEmpty() && dynasties.isEmpty()) {
            return SearchOutcome(emptyList(), emptyList(), 0, true, false)
        }

        val clauses = ArrayList<String>()
        val args = ArrayList<Any>()
        if (kw.isNotEmpty()) {
            clauses.add(kw.joinToString(" AND ") { "(p.title LIKE ? OR p.content LIKE ?)" })
            for (t in kw) {
                args.add("%$t%")
                args.add("%$t%")
            }
        }
        for (t in titles) {
            clauses.add("p.title LIKE ? ESCAPE '\\'")
            args.add("%${escapeLike(t)}%")
        }
        for (a in authors) {
            clauses.add("a.name LIKE ? ESCAPE '\\'")
            args.add("%${escapeLike(a)}%")
        }
        for (cp in cipais) {
            clauses.add("p.cipai = ?")
            args.add(cp)
        }
        for (d in dynasties) {
            clauses.add("d.name LIKE ? ESCAPE '\\'")
            args.add("%${escapeLike(d)}%")
        }
        val where = clauses.joinToString(" AND ")
        val useFts = kw.isNotEmpty() && kw.all { it.length >= 2 }
        val likeFallback = kw.any { it.length == 1 }

        return if (useFts) {
            val expr = TextUtils.buildFtsExpression(kw)
            val pageSql = """
                SELECT p.id, p.title, a.name, d.name, p.content, c.collection
                FROM poem_fts
                JOIN poems p ON p.id = poem_fts.rowid
                JOIN authors a ON a.id = p.author_id
                LEFT JOIN dynasties d ON d.id = p.dynasty_id
                LEFT JOIN collections c ON c.id = p.collection_id
                WHERE poem_fts MATCH ? AND $where
                ORDER BY p.id
                LIMIT ? OFFSET ?
            """.trimIndent()
            val countSql = """
                SELECT count(*)
                FROM poem_fts
                JOIN poems p ON p.id = poem_fts.rowid
                JOIN authors a ON a.id = p.author_id
                LEFT JOIN dynasties d ON d.id = p.dynasty_id
                WHERE poem_fts MATCH ? AND $where
            """.trimIndent()
            database.query { conn ->
                val list = conn.prepare(pageSql).use { st ->
                    bindAll(st, listOf(expr) + args + listOf(limit.toLong(), offset.toLong()))
                    val out = ArrayList<PoemSummary>(limit)
                    while (st.step()) out.add(st.readPoemSummary())
                    out
                }
                val total = conn.prepare(countSql).use { st ->
                    bindAll(st, listOf(expr) + args)
                    st.step()
                    st.getLong(0).toInt()
                }
                SearchOutcome(highlight, list, total, true, false)
            }
        } else {
            val pageSql = """
                SELECT p.id, p.title, a.name, d.name, p.content, c.collection
                FROM poems p
                JOIN authors a ON a.id = p.author_id
                LEFT JOIN dynasties d ON d.id = p.dynasty_id
                LEFT JOIN collections c ON c.id = p.collection_id
                WHERE $where
                ORDER BY p.id
                LIMIT ? OFFSET ?
            """.trimIndent()
            val countSql = """
                SELECT count(*)
                FROM poems p
                JOIN authors a ON a.id = p.author_id
                LEFT JOIN dynasties d ON d.id = p.dynasty_id
                WHERE $where
            """.trimIndent()
            database.query { conn ->
                val list = conn.prepare(pageSql).use { st ->
                    bindAll(st, args + listOf(limit.toLong(), offset.toLong()))
                    val out = ArrayList<PoemSummary>(limit)
                    while (st.step()) out.add(st.readPoemSummary())
                    out
                }
                val total = conn.prepare(countSql).use { st ->
                    bindAll(st, args)
                    st.step()
                    st.getLong(0).toInt()
                }
                SearchOutcome(highlight, list, total, false, likeFallback)
            }
        }
    }

    private fun escapeLike(s: String): String =
        s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    // ------------------------------------------------------------------ 作者

    suspend fun searchAuthors(rawQuery: String, limit: Int = 5): List<AuthorItem> {
        val q = TextUtils.normalizeQuery(rawQuery, t2s())
        if (q.isEmpty()) return emptyList()
        val sql = """
            SELECT a.id, a.name, d.name, a.poem_count
            FROM authors a
            LEFT JOIN dynasties d ON d.id = a.dynasty_id
            WHERE a.name LIKE ?
            ORDER BY CASE WHEN a.name = ? THEN 0 ELSE 1 END, a.poem_count DESC
            LIMIT ?
        """.trimIndent()
        return database.query { conn ->
            conn.prepare(sql).use { st ->
                bindAll(st, listOf("%$q%", q, limit.toLong()))
                val out = ArrayList<AuthorItem>()
                while (st.step()) out.add(st.readAuthor())
                out
            }
        }
    }

    suspend fun listAuthors(limit: Int, offset: Int): List<AuthorItem> {
        val sql = """
            SELECT a.id, a.name, d.name, a.poem_count
            FROM authors a
            LEFT JOIN dynasties d ON d.id = a.dynasty_id
            ORDER BY a.poem_count DESC, a.id ASC
            LIMIT ? OFFSET ?
        """.trimIndent()
        return database.query { conn ->
            conn.prepare(sql).use { st ->
                bindAll(st, listOf(limit.toLong(), offset.toLong()))
                val out = ArrayList<AuthorItem>(limit)
                while (st.step()) out.add(st.readAuthor())
                out
            }
        }
    }

    suspend fun countAuthors(): Int = database.query { conn ->
        conn.prepare("SELECT count(*) FROM authors").use { st ->
            st.step()
            st.getLong(0).toInt()
        }
    }

    suspend fun getAuthor(authorId: Long): AuthorItem? = database.query { conn ->
        val sql = """
            SELECT a.id, a.name, d.name, a.poem_count, a.bio
            FROM authors a
            LEFT JOIN dynasties d ON d.id = a.dynasty_id
            WHERE a.id = ?
        """.trimIndent()
        conn.prepare(sql).use { st ->
            st.bindLong(1, authorId)
            if (st.step()) st.readAuthor() else null
        }
    }

    suspend fun poemsByAuthor(authorId: Long, limit: Int, offset: Int): List<PoemSummary> {
        val sql = """
            SELECT p.id, p.title, a.name, d.name, p.content, c.collection
            FROM poems p
            JOIN authors a ON a.id = p.author_id
            LEFT JOIN dynasties d ON d.id = p.dynasty_id
            LEFT JOIN collections c ON c.id = p.collection_id
            WHERE p.author_id = ?
            ORDER BY p.id
            LIMIT ? OFFSET ?
        """.trimIndent()
        return database.query { conn ->
            conn.prepare(sql).use { st ->
                bindAll(st, listOf(authorId, limit.toLong(), offset.toLong()))
                val out = ArrayList<PoemSummary>(limit)
                while (st.step()) out.add(st.readPoemSummary())
                out
            }
        }
    }

    // ------------------------------------------------------------------ 词牌 / 朝代

    suspend fun topCipai(limit: Int): List<CipaiItem> = database.query { conn ->
        conn.prepare("SELECT name, poem_count FROM cipai_stats ORDER BY poem_count DESC, name ASC LIMIT ?").use { st ->
            st.bindLong(1, limit.toLong())
            val out = ArrayList<CipaiItem>(limit)
            while (st.step()) out.add(CipaiItem(st.getText(0), st.getLong(1).toInt()))
            out
        }
    }

    suspend fun listDynasties(): List<DynastyItem> = database.query { conn ->
        // 按时间(历史朝代先后: 周 汉 晋 唐 宋 元 清 现代)排序
        conn.prepare("SELECT id, name, poem_count FROM dynasties ORDER BY id ASC").use { st ->
            val out = ArrayList<DynastyItem>()
            while (st.step()) out.add(DynastyItem(st.getLong(0), st.getText(1), st.getLong(2).toInt()))
            out
        }
    }

    suspend fun poemsByDynasty(dynastyId: Long, limit: Int, offset: Int): List<PoemSummary> {
        val sql = """
            SELECT p.id, p.title, a.name, d.name, p.content, c.collection
            FROM poems p
            JOIN authors a ON a.id = p.author_id
            LEFT JOIN dynasties d ON d.id = p.dynasty_id
            LEFT JOIN collections c ON c.id = p.collection_id
            WHERE p.dynasty_id = ?
            ORDER BY p.id
            LIMIT ? OFFSET ?
        """.trimIndent()
        return database.query { conn ->
            conn.prepare(sql).use { st ->
                bindAll(st, listOf(dynastyId, limit.toLong(), offset.toLong()))
                val out = ArrayList<PoemSummary>(limit)
                while (st.step()) out.add(st.readPoemSummary())
                out
            }
        }
    }

    // ------------------------------------------------------------------ 详情

    suspend fun getPoem(poemId: Long): PoemDetail? = database.query { conn ->
        val sql = """
            SELECT p.id, p.title, a.name, d.name, p.content,
                   c.collection, c.volume, c.section, c.chapter, a.id, p.genre
            FROM poems p
            JOIN authors a ON a.id = p.author_id
            LEFT JOIN dynasties d ON d.id = p.dynasty_id
            LEFT JOIN collections c ON c.id = p.collection_id
            WHERE p.id = ?
        """.trimIndent()
        val base = conn.prepare(sql).use { st ->
            st.bindLong(1, poemId)
            if (!st.step()) return@use null
            PoemDetail(
                id = st.getLong(0),
                authorId = st.getLong(9),
                title = st.getText(1),
                author = st.getText(2),
                dynasty = st.textOrNull(3),
                content = st.getText(4),
                genre = st.textOrNull(10),
                collection = st.textOrNull(5),
                volume = st.textOrNull(6),
                section = st.textOrNull(7),
                chapter = st.textOrNull(8),
            )
        } ?: return@query null

        val variants = conn.prepare("SELECT data FROM poem_variants WHERE poem_id = ?").use { st ->
            st.bindLong(1, poemId)
            if (st.step()) parseVariants(st.getText(0)) else emptyList()
        }
        val pingze = conn.prepare("SELECT data FROM poem_pingze WHERE poem_id = ?").use { st ->
            st.bindLong(1, poemId)
            if (st.step()) {
                val decoded = decodePingze(st.getBlob(0))
                val lineCount = base.content.split('\n').size
                if (decoded.size == lineCount) decoded else null
            } else null
        }
        base.copy(variants = variants, pingze = pingze)
    }

    /** 解析 poem_variants.data: 每行 "来源1、来源2|位置:本库字>异文;..." */
    private fun parseVariants(data: String): List<PoemVariant> {
        val out = ArrayList<PoemVariant>()
        for (line in data.split('\n')) {
            val bar = line.indexOf('|')
            if (bar <= 0) continue
            val sources = line.substring(0, bar).split('、').filter { it.isNotBlank() }
            val ops = ArrayList<VariantOp>()
            for (item in line.substring(bar + 1).split(';')) {
                val colon = item.indexOf(':')
                if (colon <= 0) continue
                val pos = item.substring(0, colon).toIntOrNull() ?: continue
                val gt = item.indexOf('>', colon + 1)
                if (gt < 0) continue
                ops.add(VariantOp(pos, item.substring(colon + 1, gt), item.substring(gt + 1)))
            }
            if (ops.isNotEmpty()) out.add(PoemVariant(sources, ops))
        }
        return out
    }

    /** 解码 poem_pingze.data: 每行 [1字节长度][每字2bit: 平0 仄1 ○2 ？3], 按 4 字/字节小端打包 */
    private fun decodePingze(blob: ByteArray): List<String> {
        val chars = charArrayOf('平', '仄', '○', '？')
        val out = ArrayList<String>()
        var i = 0
        while (i < blob.size) {
            val len = blob[i].toInt() and 0xFF
            i += 1
            val nBytes = (len + 3) / 4
            if (len == 0 || i + nBytes > blob.size) break
            val sb = StringBuilder(len)
            for (k in 0 until len) {
                val b = blob[i + k / 4].toInt() and 0xFF
                sb.append(chars[(b shr ((k % 4) * 2)) and 0x03])
            }
            i += nBytes
            out.add(sb.toString())
        }
        return out
    }

    suspend fun randomPoemId(excludeIds: Set<Long> = emptySet()): Long? {
        val maxId = database.query { conn ->
            conn.prepare("SELECT max(id) FROM poems").use { st ->
                if (st.step()) st.getLong(0) else 0L
            }
        }
        if (maxId <= 0L) return null
        repeat(12) {
            val cand = Random.nextLong(1L, maxId + 1L)
            if (cand in excludeIds) return@repeat
            val exists = database.query { conn ->
                conn.prepare("SELECT 1 FROM poems WHERE id = ?").use { st ->
                    st.bindLong(1, cand)
                    st.step()
                }
            }
            if (exists) return cand
        }
        // 极小概率随机命中大量空洞时, 回退为一次真正的随机行
        return database.query { conn ->
            conn.prepare("SELECT id FROM poems ORDER BY random() LIMIT 1").use { st ->
                if (st.step()) st.getLong(0) else null
            }
        }
    }

    // ------------------------------------------------------------------ helpers

    private fun bindAll(st: SQLiteStatement, args: List<Any>) {
        args.forEachIndexed { i, v ->
            when (v) {
                is String -> st.bindText(i + 1, v)
                is Long -> st.bindLong(i + 1, v)
                is Int -> st.bindLong(i + 1, v.toLong())
                else -> throw IllegalArgumentException("unsupported bind arg: $v")
            }
        }
    }

    private fun SQLiteStatement.textOrNull(index: Int): String? = if (isNull(index)) null else getText(index)

    private fun SQLiteStatement.readAuthor(): AuthorItem = AuthorItem(
        id = getLong(0),
        name = getText(1),
        dynasty = textOrNull(2),
        poemCount = getLong(3).toInt(),
        bio = if (getColumnCount() > 4) textOrNull(4) else null,
    )

    private fun SQLiteStatement.readPoemSummary(): PoemSummary = PoemSummary(
        id = getLong(0),
        title = getText(1),
        author = getText(2),
        dynasty = textOrNull(3),
        content = getText(4),
        collection = textOrNull(5),
    )
}
