# Poetry

原生 Android 诗词阅读/检索应用（Kotlin + Jetpack Compose），内置 369,724 首简体中文诗词曲赋的离线 SQLite 数据库（含毛泽东诗词 126 首）。

## 技术栈

- Kotlin 2.4.21 / AGP 9.5.3 / Gradle 9.6.0（AGP 内置 Kotlin）
- Jetpack Compose（BOM 2026.12.00，Material 3）
- `androidx.sqlite:sqlite-bundled`：自带 SQLite（FTS5 支持；Android 系统 SQLite 未编译 FTS5）
- `org.brotli:dec`：首次启动解压 `assets/poetry.db.br`
- `minSdk 30` / `compileSdk 37.2` / `targetSdk 37`

## 项目结构

```
dataset/                 原始数据（open-chinese/poetry-collection@9005ef8 的 volumes/，未改动）
tools/
  build_db.py            离线数据构建脚本（OpenCC 繁转简 → 规范化 → FTS5 bigram → 补缺/简介/平仄/异文 → brotli）
  requirements.txt       Python 依赖（opencc-python-reimplemented, brotli）
  data/                  第三方预处理产物（chinese-poetry 的作者简介/补缺/平仄/异文 + 毛泽东诗词，说明见 data/README.md）
  out/poetry.db          生成的未压缩数据库（gitignore，约 172 MiB）
app/src/main/
  assets/poetry.db.br    压缩后的预置数据库（约 84.6 MiB）
  assets/poetry.db.meta  version / size / sha256 / records
  java/com/poetry/app/
    PoetryApplication.kt, MainActivity.kt, MainViewModel.kt
    data/  Models.kt, TextUtils.kt, PoetryDatabase.kt, PoetryRepository.kt
    ui/    Theme.kt, Highlight.kt, Variants.kt, Root.kt, SearchScreen.kt,
           AuthorsScreen.kt, BrowseScreens.kt, Components.kt
```

## 数据库

预置库由 `tools/build_db.py` 生成，App 只读访问；首次启动解压到 `databases/poetry.db`（约 10 秒），之后直接使用。

### 表结构

```sql
dynasties(id INTEGER PK, name TEXT UNIQUE, poem_count INTEGER)
authors(id INTEGER PK, name TEXT UNIQUE, dynasty_id INTEGER, poem_count INTEGER, bio TEXT)
collections(id INTEGER PK, collection TEXT, volume TEXT, section TEXT, chapter TEXT)
poems(id INTEGER PK, uuid BLOB(16), title TEXT, author_id INTEGER,
      dynasty_id INTEGER, collection_id INTEGER, content TEXT, cipai TEXT)
  CREATE INDEX idx_poems_author ON poems(author_id);  -- 按作者
  CREATE INDEX idx_poems_title  ON poems(title);      -- 标题精确/前缀
  CREATE INDEX idx_poems_cipai  ON poems(cipai);      -- 按词牌
cipai_stats(name TEXT PK, poem_count INTEGER)         -- 各词牌数量（首页热门词牌）
t2s_map(src TEXT PK, dst TEXT)                        -- 3,751 个逐字繁→简映射（查询时转换用户输入）
poem_pingze(poem_id INTEGER PK, data BLOB)            -- 平仄：每行 1 字节长度 + 2bit/字（平0 仄1 ○2 ？3）
poem_variants(poem_id INTEGER PK, data TEXT)          -- 异文："来源|位置:本库字>异文;..."（按正文 token 序号）
meta(key TEXT PK, value TEXT)
```

### 全文索引（FTS5 bigram）

```sql
CREATE VIRTUAL TABLE poem_fts USING fts5(
  title, content,
  content='', detail=none, columnsize=0,
  tokenize="unicode61 remove_diacritics 0"
);
```

- 入库前把标题/正文在标点处断句、切成重叠二元组（`春眠不觉晓` → `春眠 眠不 不觉 觉晓`），`rowid = poems.id`。
- `content=''` 不存原文副本，`detail=none` 只存 docid 倒排表，`columnsize=0` 不存列词数。
- 查询：所有词项长度 ≥ 2 时用 bigram 的 `AND` 取候选，再回表 `LIKE` 精确校验（`detail=none` 不支持短语查询，长词可能有假阳性）；含单字词项时整体回退 `LIKE` 全表扫描。
- 高亮在 App 层完成（`ui/Highlight.kt`）：定位关键词位置后用 `AnnotatedString + SpanStyle` 着色加粗；列表摘要取首个命中附近约 96 字。
- 繁转简在构建期用 OpenCC `t2s` 完成（标题/正文/作者/出处），数据库只存简体；用户输入繁体时用 `t2s_map` 在查询前转换。

### chinese-poetry 数据增强

数据来源：`chinese-poetry/chinese-poetry@b8594f81`（MIT），预处理产物见 `tools/data/README.md`。

| 内容 | 规模 | 说明 |
| :--- | :--- | :--- |
| 补缺 | +1 首 | 逐条比对 389,340 条后唯一确认的真缺条目：杜牧《清明》（来源《水墨唐诗》） |
| 毛泽东诗词 | +126 首 | 来自 `Sam-byte1/jinzhao-android@6eb0f0ee`（MIT），含 122 首 + 4 首存疑（出处标记「毛泽东诗词（存疑）」），朝代「现代」，出处含诗体/创作时间 |
| 作者简介 | 11,948 / 13,414 位（含手工补充的毛泽东简介） | 全唐诗/全宋诗作者小传 + 全宋词词人简介，按作者朝代消歧，OpenCC 转简 |
| 平仄 | 260,444 首 | 全唐诗/全宋诗逐字平仄，按正文行对齐；原始 JSON 104 MiB → 打包 4.9 MiB（入库 6.7 MiB） |
| 词牌 | 21,474 首 / 1,471 个词牌 | 全宋词/花间集/南唐/宋词三百首按正文比对，纳兰性德、毛泽东词按词牌名单与词条类别匹配；正文存于 `poems.cipai` |
| 异文 | 46,246 首 / 46,357 组 | 与全唐诗、全宋诗、全宋词、御定全唐詩、元曲、花间集、南唐二主词、纳兰性德、曹操诗集、唐诗三百首、宋词三百首、诗经、楚辞逐字比对，只存差异字 |

> 与 chinese-poetry 正文重合度：87.8% 文本完全一致，其余主要是异体字/异文/断句差异；人工核验后真正缺失仅《清明》1 首。

### 数据与体积

| 项 | 数值 |
| :--- | :--- |
| 记录数 | 369,724（370 卷 369,597 + 补缺 1 + 毛泽东诗词 126） |
| 作者 / 朝代 / 出处 | 13,414 / 8（新增「现代」）/ 1,093 |
| 预置库未压缩 | 176.2 MiB（184,803,328 字节）：poems 95.8、FTS 48.5、标题索引 12.4、平仄 6.7、作者 3.1、作者索引 3.9、异文 1.4 |
| `poetry.db.br`（assets） | 85.1 MiB（89,253,310 字节，brotli -q 11） |
| 首次启动解压后装机占用 | 约 172 MiB |
| debug APK | 约 123.2 MiB（129,174,942 字节，含 assets、未 minify） |

构建脚本自带校验：记录数一致、`PRAGMA integrity_check`、FTS5 integrity-check、FTS 与 LIKE 全量对拍（明月/春风/相思/静夜思/复照青苔/多词/三字词）、残留繁体检查。

## 功能

- **搜索**（结构化条件胶囊）：输入框最左侧下拉选择搜索对象（关键词 / 标题 / 作者 / 词牌 / 朝代），输入内容后点右侧放大镜（或输入法回车）生成一个条件胶囊并立即搜索；多个胶囊条件 AND 组合（如 `词牌：浣溪沙` + `朝代：宋`）；点胶囊或「清除条件」可移除。关键词条件走 FTS5 bigram，标题/作者走 LIKE 短语匹配，词牌精确匹配，朝代按名称匹配，单字关键词回退 LIKE 全表扫描；关键词高亮（标题、摘要、详情正文）。
- **首页快捷入口**（点击均直接添加对应条件胶囊并搜索）：「关键词」为数据库中实际最高频的名词/意象词：春风、明月、白云、故人、东风、秋风、梅花、青山；「作者」为李白、杜甫、苏轼、白居易；「词牌」为词作数量最多的浣溪沙、水调歌头、菩萨蛮、鹧鸪天；「朝代」按时间先后排列为周、汉、晋、唐、宋、元、清、现代（紧凑无数量）。
- **作者**：按作品数排序的作者列表（分页加载）→ 作者详情（作者简介 + 作品列表）。
- **详情**：标题、朝代、作者、正文（衬线字体，可选中复制）、出处；**平仄**开关（逐行显示平仄）；**异文**入口（有版本差异时显示，弹窗对照本库与各版本用字差异并高亮）。
- **随便读一首**：随机进入一首诗词。

## 开发

```bash
# 1) 构建数据库（需要 dataset/volumes/*.json 与 tools/data/*）
python3 -m venv tools/.venv
tools/.venv/bin/pip install -r tools/requirements.txt
tools/.venv/bin/python tools/build_db.py        # 约 4.8 分钟（brotli -q 11 占大部分）

# 2) 构建 APK
export ANDROID_HOME="$HOME/Library/Android/sdk"
./gradlew :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

`local.properties` 中配置 `sdk.dir`。JDK 17+（Android Studio 自带 JBR 即可）。

## 数据来源与许可

- 主数据集：[open-chinese/poetry-collection](https://github.com/open-chinese/poetry-collection)（MIT License），commit `9005ef8`
- 增强数据：[chinese-poetry/chinese-poetry](https://github.com/chinese-poetry/chinese-poetry)（MIT License），commit `b8594f81`
- 毛泽东诗词：[Sam-byte1/jinzhao-android](https://github.com/Sam-byte1/jinzhao-android)（MIT License），commit `6eb0f0ee`，`assets/data/poems.json`
- 繁简转换：[OpenCC](https://github.com/BYVoid/OpenCC) `t2s`

已知源数据问题：存在内容重复条目、少量拉丁字母/占位符（□、○）等录入噪声、14 条空标题、部分 `collection_info` 缺失；异文/平仄来自 chinese-poetry 的不同整理版本与自动标注，仅供阅读参考。
