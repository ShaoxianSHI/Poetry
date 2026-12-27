package com.poetry.app.data

import android.content.Context
import androidx.sqlite.SQLiteConnection
import androidx.sqlite.driver.bundled.BundledSQLiteDriver
import androidx.sqlite.driver.bundled.SQLITE_OPEN_READONLY
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import org.brotli.dec.BrotliInputStream
import java.io.File
import java.io.FileOutputStream
import java.io.FilterInputStream
import java.io.IOException
import java.io.InputStream
import java.nio.file.AtomicMoveNotSupportedException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.util.UUID

/**
 * 管理预置诗词数据库:
 *  - 首次启动把 assets/poetry.db.br (brotli 压缩的 SQLite 文件) 解压到 databases/poetry.db
 *  - 通过 bundled SQLite 以只读方式打开并串行化访问
 */
class PoetryDatabase(private val context: Context) {

    private val driver = BundledSQLiteDriver()
    private val mutex = Mutex()
    private var connection: SQLiteConnection? = null

    /** 串行化首次解压: 前一次解压被取消后即使仍在收尾, 也不会与新一次解压同时写文件 */
    private val prepareMutex = Mutex()

    private fun dbFile(): File = context.getDatabasePath("poetry.db")

    private fun markerFile(): File = File(dbFile().parentFile, "poetry.db.version")

    private fun readMeta(): Map<String, String> {
        val text = context.assets.open("poetry.db.meta").bufferedReader(Charsets.UTF_8).use { it.readText() }
        val out = HashMap<String, String>()
        for (line in text.lineSequence()) {
            val i = line.indexOf('=')
            if (i > 0) out[line.substring(0, i).trim()] = line.substring(i + 1).trim()
        }
        return out
    }

    private fun isPrepared(): Boolean {
        val db = dbFile()
        val marker = markerFile()
        if (!db.exists() || !marker.exists()) return false
        val meta = runCatching { readMeta() }.getOrNull() ?: return false
        return marker.readText().trim() == meta["version"] && db.length().toString() == meta["size"]
    }

    /**
     * 确保数据库已解压, 回调进度 0f..1f (已按 0.5% 节流).
     *
     * 并发/取消安全:
     *  - prepareMutex 保证同一时刻只有一个解压流程在写文件
     *  - 每次解压使用独立的临时文件名, 完成后原子替换目标文件
     *  - 写文件循环响应协程取消, 取消时在 finally 中删除临时文件
     */
    suspend fun prepare(onProgress: (Float) -> Unit) = withContext(Dispatchers.IO) {
        prepareMutex.withLock {
            if (isPrepared()) {
                onProgress(1f)
            } else {
                decompressLocked(onProgress)
            }
        }
    }

    private suspend fun decompressLocked(onProgress: (Float) -> Unit) {
        val meta = readMeta()
        val version = meta["version"] ?: "1"
        val expectedSize = meta["size"]?.toLongOrNull()
        val target = dbFile()
        val dir = target.parentFile ?: throw IOException("数据库目录不可用")
        if (!dir.exists() && !dir.mkdirs()) throw IOException("无法创建数据库目录: $dir")
        // 清理上次异常中断留下的临时文件
        dir.listFiles { f -> f.name.startsWith("poetry.db.tmp") }?.forEach { it.delete() }

        val tmp = File(dir, "poetry.db.tmp.${UUID.randomUUID()}")
        try {
            val assetLen = runCatching { context.assets.openFd("poetry.db.br").use { it.length } }
                .getOrNull()
                ?.takeIf { it > 0 }
            var lastReported = -1f
            val report: (Float) -> Unit = { p ->
                val c = p.coerceIn(0f, 1f)
                if (c - lastReported >= 0.005f || c >= 1f) {
                    lastReported = c
                    onProgress(c)
                }
            }

            context.assets.open("poetry.db.br").use { rawIn ->
                val counted = if (assetLen != null) CountingInputStream(rawIn) else null
                BrotliInputStream(if (counted != null) counted else rawIn).use { input ->
                    FileOutputStream(tmp).use { out ->
                        val buf = ByteArray(1 shl 16)
                        var total = 0L
                        while (true) {
                            // 协程被取消(如 Activity 销毁)时立即中止, 由 finally 清理临时文件
                            currentCoroutineContext().ensureActive()
                            val n = input.read(buf)
                            if (n < 0) break
                            out.write(buf, 0, n)
                            total += n
                            if (counted != null && assetLen != null) {
                                report(counted.count.toFloat() / assetLen.toFloat())
                            } else if (expectedSize != null && expectedSize > 0) {
                                report(total.toFloat() / expectedSize.toFloat())
                            }
                        }
                        out.flush()
                        runCatching { out.fd.sync() }
                    }
                }
            }

            currentCoroutineContext().ensureActive()
            val actualSize = tmp.length()
            if (expectedSize != null && actualSize != expectedSize) {
                throw IOException("数据库解压后大小不符: $actualSize != $expectedSize")
            }
            moveIntoPlace(tmp, target)
            markerFile().writeText(version)
            onProgress(1f)
        } finally {
            if (tmp.exists()) tmp.delete()
        }
    }

    private fun moveIntoPlace(from: File, to: File) {
        try {
            Files.move(
                from.toPath(),
                to.toPath(),
                StandardCopyOption.REPLACE_EXISTING,
                StandardCopyOption.ATOMIC_MOVE,
            )
        } catch (_: AtomicMoveNotSupportedException) {
            Files.move(from.toPath(), to.toPath(), StandardCopyOption.REPLACE_EXISTING)
        }
    }

    /** 串行访问数据库连接 (bundled SQLite 连接非线程安全) */
    suspend fun <T> query(block: (SQLiteConnection) -> T): T = withContext(Dispatchers.IO) {
        mutex.withLock {
            val conn = connection ?: openLocked()
            block(conn)
        }
    }

    private fun openLocked(): SQLiteConnection {
        val file = dbFile()
        if (!file.exists()) throw IllegalStateException("数据库尚未初始化，请先完成首次解压")
        val conn = driver.open(file.absolutePath, SQLITE_OPEN_READONLY)
        connection = conn
        return conn
    }

    private class CountingInputStream(input: InputStream) : FilterInputStream(input) {
        var count: Long = 0L
            private set

        override fun read(): Int {
            val r = super.read()
            if (r >= 0) count++
            return r
        }

        override fun read(b: ByteArray, off: Int, len: Int): Int {
            val n = super.read(b, off, len)
            if (n > 0) count += n
            return n
        }
    }
}
