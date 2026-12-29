# Poetry

原生 Android 诗词阅读/检索应用（Kotlin + Jetpack Compose），内置 1,103,278 首简体中文诗词曲赋的离线 SQLite 数据库（先秦至清 + 现代毛泽东诗词 126 首）。

## 技术栈

- Kotlin 2.4.21 / AGP 9.5.3 / Gradle 9.6.0（AGP 内置 Kotlin）
- Jetpack Compose（BOM 2026.12.00，Material 3）
- `androidx.sqlite:sqlite-bundled`：自带 SQLite（FTS5 支持；Android 系统 SQLite 未编译 FTS5）
- `org.brotli:dec`：首次启动解压 `assets/poetry.db.br`
- `minSdk 30` / `compileSdk 37.2` / `targetSdk 37`

## 项目结构

```
dataset/                 原始数据（均不入 git，获取方式见「开发」/「数据来源」）
  volumes/               open-chinese/poetry-collection@9005ef8 的 volumes/（未改动）
  xiuze/                 xiu-ze/Poetry 先秦至清 CSV（约 229 MiB；用 download.sh 重新下载）
tools/
  build_db.py            离线数据构建脚本（OpenCC 繁转简 → 标点整理 → 体裁分类/结构校验 → FTS5 bigram → xiu-ze 去重补充 → 补缺/简介/平仄/异文 → brotli）
  poem_rules.py          诗词体裁分类、结构校验规则与标点规范化（五绝/七律/排律/词牌/乐府/残篇等）
  cipai_format.py        词牌排版：按龙榆生/钦定词谱统一词作为「逗号+句号」、句号分行，含回退规则
  build_cipai_patterns.py 生成 tools/data/cipai_patterns.json（龙榆生 XML + 钦定词谱 JSON）
  validate_db.py         校验结果汇总与逐首对拍脚本（--check 与 poem_validation 表对拍）
  requirements.txt       Python 依赖（opencc-python-reimplemented, brotli）
  data/                  第三方预处理产物（chinese-poetry 的作者简介/补缺/平仄/异文/纳兰段落 + 毛泽东诗词，*.json/*.bin 不入 git，说明见 data/README.md）
  out/poetry.db          生成的未压缩数据库（gitignore）
app/src/main/
  assets/poetry.db.br    压缩后的预置数据库（约 263 MiB，gitignore，构建生成）
  assets/poetry.db.meta  version / size / sha256 / records
  java/com/poetry/app/
    PoetryApplication.kt, MainActivity.kt, MainViewModel.kt
    data/  Models.kt, TextUtils.kt, PoetryDatabase.kt, PoetryRepository.kt
    ui/    Theme.kt, Highlight.kt, Variants.kt, Root.kt, SearchScreen.kt,
           AuthorsScreen.kt, BrowseScreens.kt, Components.kt
```

## 数据库

预置库由 `tools/build_db.py` 生成，App 只读访问；首次启动解压到 `databases/poetry.db`（约 30 秒），之后直接使用。

### 表结构

```sql
dynasties(id INTEGER PK, name TEXT UNIQUE, poem_count INTEGER)
authors(id INTEGER PK, name TEXT UNIQUE, dynasty_id INTEGER, poem_count INTEGER, bio TEXT)
collections(id INTEGER PK, collection TEXT, volume TEXT, section TEXT, chapter TEXT)
poems(id INTEGER PK, uuid BLOB(16), title TEXT, author_id INTEGER,
      dynasty_id INTEGER, collection_id INTEGER, content TEXT, cipai TEXT, genre TEXT)
  CREATE INDEX idx_poems_author ON poems(author_id);  -- 按作者
  CREATE INDEX idx_poems_title  ON poems(title);      -- 标题精确/前缀
  CREATE INDEX idx_poems_cipai  ON poems(cipai);      -- 按词牌
  CREATE INDEX idx_poems_genre  ON poems(genre);      -- 按体裁
poem_validation(poem_id INTEGER PK, issues TEXT)       -- 未通过结构校验的篇目与问题码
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
| 作者简介 | 11,751 / 39,222 位（含手工补充的毛泽东简介） | 全唐诗/全宋诗作者小传 + 全宋词词人简介，按作者朝代消歧，OpenCC 转简 |
| 平仄 | 260,444 首 | 全唐诗/全宋诗逐字平仄，按正文行对齐；原始 JSON 104 MiB → 打包 4.9 MiB（入库 6.7 MiB） |
| 词牌 | 89,225 首 / 2,729 个词牌 | 21,474 首来自全宋词/花间集/南唐/宋词三百首正文比对、纳兰性德、毛泽东词；66,746 首来自 xiu-ze「体裁=词」标题首段提取；旧库词卷 21,371 首按标题补全缺失词牌，另对未入映射的唐五代词按词谱匹配/来源提示补判 878 首；正文存于 `poems.cipai` |
| 异文 | 46,246 首 / 46,357 组 | 与全唐诗、全宋诗、全宋词、御定全唐詩、元曲、花间集、南唐二主词、纳兰性德、曹操诗集、唐诗三百首、宋词三百首、诗经、楚辞逐字比对，只存差异字 |

> 与 chinese-poetry 正文重合度：87.8% 文本完全一致，其余主要是异体字/异文/断句差异；人工核验后真正缺失仅《清明》1 首。

### xiu-ze/Poetry 补充语料

数据来源：`xiu-ze/Poetry`（Chinese-Poetry-Corpus，commit `d6e78060`），原始 CSV 位于 `dataset/xiuze/`（约 229 MiB，**不入 git**，可用 `dataset/xiuze/download.sh` 重新下载），说明见 `dataset/xiuze/README.md`。

- 读取先秦至清 20 个 CSV 共 952,796 条；OpenCC 转简、清理站点残留（`评注（点击查看或隐藏评注）`、`诗经名物图解：…`、分章标记、URL 编码残留），缺字 `�`/`■` 统一为 `□`，正文按句末标点分行。
- 按去标点后的正文指纹与现有库去重：追加 **733,554 首**（重复 219,239 首）。
- 按朝代追加：明 294,279、清 246,567、宋 89,673、元 68,856、唐 16,699、金 8,312、南北朝 4,678、魏晋 2,379、隋 939、汉 741、先秦 397、辽 25、秦 9。
- 朝代统一时间顺序（15 个）：先秦、秦、汉、魏晋、南北朝、隋、唐、五代、宋、辽、金、元、明、清、现代；原库「周」并入先秦、「晋」并入魏晋、原无朝代的 460 首花间集/南唐词记为五代。
- 新增作者约 2.6 万位（无简介）；新增篇目无平仄/异文数据。

### 体裁分类与结构校验

`tools/poem_rules.py` 把每首诗词归入一个体裁（`poems.genre`），并按体裁做结构校验；未通过的写入 `poem_validation`，详情页作者信息行展示体裁标签。

参考的分类框架：中国大百科全书「诗歌」条目与高校「古典诗歌体制」资料把古典诗歌分为**古体诗（古诗/古风、楚辞、乐府诗、歌行）**与**近体诗（绝句、律诗、排律，各分五/七言）**两大体系；词按词牌填写（调有定格、句有定数）；曲为曲牌体；另有赋、文、赞、铭、颂、偈颂、联等韵文。近体诗规则参考王力《诗词格律》：五绝 4 句 × 5 字、七绝 4 句 × 7 字、五律 8 句 × 5 字、七律 8 句 × 7 字、排律 10 句以上偶数句、两句一联、偶句押平声韵、中间两联对仗、讲究平仄粘对（本库校验**句数、每句字数、句末标点数/分行/标点完整性**，平仄与押韵仅作后续数据参考）。

| 大类 | 体裁 (`genre`) | 结构规则 |
| :--- | :--- | :--- |
| 近体诗 | 五言绝句 / 七言绝句 | 4 句，每句 5 / 7 字；两句一联，偶句押韵；通常 2 个句末标点 |
| 近体诗 | 五言律诗 / 七言律诗 | 8 句，每句 5 / 7 字；中间两联对仗，一韵到底；通常 4 个句末标点 |
| 近体诗 | 五言排律 / 七言排律 | 10 句以上偶数句，每句 5 / 7 字；除首尾联外对仗，一韵到底 |
| 古体诗 | 四言诗 / 五言古诗 / 七言古诗 | 通篇每句 4 / 5 / 7 字，不限句数，不讲究近体平仄对仗 |
| 古体诗 | 杂言诗 | 长短句杂用 |
| 古体诗 | 乐府诗 | 乐府旧题/新题、相和/杂曲/歌辞/竹枝词/琴操等，句式自由 |
| 古体诗 | 歌行 | 标题含歌/行/吟/谣/引，篇幅较长（≥8 分句），句式自由 |
| 古体诗 | 诗经 / 楚辞 | 诗经（四言为主，重章叠句）；楚辞（骚体，多「兮」字） |
| 词 | 词 | 必须有词牌（`cipai`），标题含词牌名，长短句；统一排版：只用逗号「，」和句号「。」、以句号断句分行；缺词牌/排版不符记为校验问题 |
| 曲 | 曲 | 曲牌体/剧曲，可加衬字，句法灵活 |
| 韵文/其他 | 赋、文、赞、铭、颂、偈颂、联 | 韵散结合或应用文体，只校验非空、标点存在 |
| 特殊 | **残篇** | 残句/断句/佚句/缺词文/存目/短句（≤10 字且无标点）；不要求完整句数与标点 |
| 其他 | 新诗、其他 | 未归入以上类别 |

校验问题码（`poem_validation.issues`）：`empty` 正文为空、`end_punct` 末尾缺标点、`no_sentence_punct` 缺句末标点、`line_punct` 行尾缺标点、`sentence_punct` 句末标点数量不足、`meter` 句数/字数不符格律、`no_cipai` 词缺词牌、`cipai_title` 标题未含词牌名、`no_punct` 缺标点、`incomplete_text` 正文残缺（缺词文/缺字）、`ci_format` 词排版非统一格式。

#### 本轮标点整理

- **纳兰性德词**：旧库 257 首来自 `volume_370`，段落合并时丢了句末标点（如「夜深千帐灯风一更」）。现按 chinese-poetry 纳兰词原 `para` 段落边界为 256 首补回缺失的标点与换行（`tools/data/cp_nalan.json`），保留旧库用字；剩余 1 首原已完整。
- **其它缺标点/缺句读**：与 xiu-ze 同篇（正文 token 相同）比对补全 100 首（86 首有平仄数据只注入标点、保持原分行以维持平仄逐行对齐；14 首无平仄数据采用 xiu-ze 分行），1 首无标点七律自动补「，。」并分行；屈原《云中君》按标准文本补标点（正文逐字一致）；67 首补末尾句号；1,921 首末尾为逗号/分号者改为句号；414 首近体诗/排律按「两句一联」规范分行与句末标点。
- **校验结果**：1,103,278 首中 **614 首**（0.056%）仍有结构/标点问题，绝大多数为原始录入残缺（「（缺词文）」、缺字「□」、唐词无词牌名等），全部保存在 `poem_validation` 表中可逐条查询。体裁分布：七言律诗 254,073、七言绝句 219,206、五言律诗 189,056、五言古诗 94,050、词 90,183、五言绝句 42,958、七言古诗 37,423、曲 32,628、杂言诗 26,914、五言排律 23,122、乐府诗 16,211、联 14,446、偈颂 14,149、歌行 12,453、残篇 10,134、四言诗 7,909、六言诗 5,655、七言排律 5,573、赞 3,388、赋 2,407、楚辞 472、颂 335、诗经 305、铭 135、文 77、其他 15、新诗 1。

#### 词牌统一与排版标准

- **体裁统一**：原构建先分类后应用 `cipai_map`，导致一批唐五代词（如冯延巳、李煜、温庭筠的《菩萨蛮》）被误判为「杂言诗/七言古诗」。现改为分类前先加载词牌映射，并对未入映射的标题即词牌的唐五代词用词谱结构匹配/来源提示补判（+878 首）；除残篇 15 首、题作「相和歌辞/杂曲歌辞」的乐府诗 6 首外，带词牌的篇目全部归为「词」。
- **排版标准**：全部词作统一为「**逗号 + 句号**」形式——只保留「，」和「。」（原词谱的顿号也统一为逗号），按词谱断句并在每个句末用句号分行，不再出现全句号或一句/两句随意回车。
- **词谱依据**：`tools/cipai_format.py` 使用两份词谱模板（`tools/data/cipai_patterns.json`，由 `tools/build_cipai_patterns.py` 生成）：
  - 龙榆生《唐宋词格律》（wmjordan/longyusheng.org 的 XML，153 调 203 格，264 个名称含别名）——覆盖 61,687 首；
  - 钦定词谱（hulbji/couyun，MIT，817 调 2,289 格）——覆盖 15,385 首；
  - 其余 13,111 首（小令/别名/长调变体/残损）按统一回退规则处理：已有句号分行、行内逗号，全句号原文按两句一行合并成「……，……。」。
- 例：《浣溪沙》按龙榆生格律排成「7，7，7。／7，7。／7。」，《菩萨蛮》为四行「7，7。／5，5。／5，5。／5，5。」，《念奴娇》《水调歌头》每句一行、句内逗号、行末句号；同一词牌在旧库/xiu-ze 中的不同排版已全部统一，所有 90,183 首词均通过格式校验（0 条 `ci_format` 问题）。

### 数据与体积

| 项 | 数值 |
| :--- | :--- |
| 记录数 | 1,103,278（370 卷 369,597 + 补缺 1 + 毛泽东诗词 126 + xiu-ze 733,554） |
| 作者 / 朝代 / 出处 | 39,222 / 15 / 1,093 |
| 体裁 / 校验 | 27 种体裁；614 首（0.056%）未通过结构校验，存于 `poem_validation` |
| 预置库未压缩 | 552.2 MiB（579,031,040 字节）：poems 316.8、FTS 141.2、标题索引 37.9、体裁索引 20.6、作者索引 11.7、词牌索引 10.3、平仄 6.7、作者 3.6、异文 1.4 |
| `poetry.db.br`（assets，不入 git） | 263.2 MiB（276,036,914 字节，brotli -q 11） |
| 首次启动解压后装机占用 | 约 552 MiB |
| debug APK | 约 301.3 MiB（315,958,546 字节，含 assets、未 minify） |

构建脚本自带校验：记录数一致、`PRAGMA integrity_check`、FTS5 integrity-check、FTS 与 LIKE 全量对拍（明月/春风/相思/静夜思/复照青苔/多词/三字词）、残留繁体检查。

## 功能

- **搜索**（结构化条件胶囊）：输入框最左侧下拉选择搜索对象（关键词 / 标题 / 作者 / 词牌 / 朝代），输入内容后点右侧放大镜（或输入法回车）生成一个条件胶囊并立即搜索；多个胶囊条件 AND 组合（如 `词牌：浣溪沙` + `朝代：宋`）；点胶囊或「清除条件」可移除。关键词条件走 FTS5 bigram，标题/作者走 LIKE 短语匹配，词牌精确匹配，朝代按名称匹配，单字关键词回退 LIKE 全表扫描；关键词高亮（标题、摘要、详情正文）。
- **首页快捷入口**（点击均直接添加对应条件胶囊并搜索）：「关键词」为数据库中实际最高频的名词/意象词：春风、明月、白云、故人、东风、秋风、梅花、青山；「作者」为李白、杜甫、苏轼、白居易；「词牌」为词作数量最多的浣溪沙、菩萨蛮、满江红、鹧鸪天；「朝代」按时间先后排列为先秦、秦、汉、魏晋、南北朝、隋、唐、五代、宋、辽、金、元、明、清、现代（紧凑无数量）。
- **作者**：按作品数排序的作者列表（分页加载）→ 作者详情（作者简介 + 作品列表）。
- **详情**：标题、朝代、作者、正文（衬线字体，可选中复制）、出处；**平仄**开关（逐行显示平仄）；**异文**入口（有版本差异时显示，弹窗对照本库与各版本用字差异并高亮）。
- **随便读一首**：随机进入一首诗词。

## 开发

```bash
# 0) 准备不入库的源数据（本地已有可跳过）
#    a. open-chinese/poetry-collection@9005ef8 的 volumes/ → dataset/volumes/
#    b. xiu-ze 先秦至清 CSV → dataset/xiuze/（脚本下载）
sh dataset/xiuze/download.sh                     # 下载 xiu-ze 先秦至清 CSV（约 229 MiB）
#    c. 词谱排版模板：由 tools/build_cipai_patterns.py 生成 tools/data/cipai_patterns.json，见 tools/data/README.md
#    d. tools/data/*.json / *.bin：其余由 chinese-poetry@b8594f81 预处理生成，见 tools/data/README.md

# 1) 构建数据库（需要 dataset/volumes/*.json、dataset/xiuze/*.csv 与 tools/data/*）
python3 -m venv tools/.venv
tools/.venv/bin/pip install -r tools/requirements.txt
tools/.venv/bin/python tools/build_db.py        # 约 17 分钟（含 xiu-ze 预扫描 + 分类校验 + brotli -q 11）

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
- 补充语料：[xiu-ze/Poetry](https://github.com/xiu-ze/Poetry)（Chinese-Poetry-Corpus），commit `d6e78060`，README 说明「收集自互联网」，仓库未声明 license
- 繁简转换：[OpenCC](https://github.com/BYVoid/OpenCC) `t2s`

> **仓库只保存代码、文档与下载/构建脚本**：诗词源数据与生成库均不入 git（体积大且与预置库内容重复）——`dataset/volumes/`（151.5 MiB）、`dataset/xiuze/*.csv`（229 MiB）、`tools/data/*.json|*.bin`（约 12 MiB）与 `app/src/main/assets/poetry.db.br`（263.2 MiB）都在 `.gitignore` 中，按「开发」步骤可在本地重新下载/构建。

已知源数据问题：存在内容重复条目、少量拉丁字母/占位符（□、○）等录入噪声、14 条空标题、部分 `collection_info` 缺失；异文/平仄来自 chinese-poetry 的不同整理版本与自动标注，仅供阅读参考。
