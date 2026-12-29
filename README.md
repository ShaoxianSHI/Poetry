# Poetry

原生 Android 诗词阅读/检索应用（Kotlin + Jetpack Compose），内置 1,103,186 首简体中文诗词曲赋的离线 SQLite 数据库（先秦至清 + 现代毛泽东诗词 126 首）。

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
| 作者简介 | 11,750 / 39,221 位（含手工补充的毛泽东简介） | 全唐诗/全宋诗作者小传 + 全宋词词人简介，按作者朝代消歧，OpenCC 转简 |
| 平仄 | 260,412 首 | 全唐诗/全宋诗逐字平仄，按正文行对齐；原始 JSON 104 MiB → 打包 4.9 MiB（入库 6.7 MiB）；勘误/去重后正文改动或重复剔除的旧平仄行对齐失效，已跳过 |
| 词牌 | 89,561 首 / 2,342 个词牌 | 21,474 首来自全宋词/花间集/南唐/宋词三百首正文比对、纳兰性德、毛泽东词；67,100 首来自 xiu-ze 词作（标题任意位置的词牌识别 + 标题缺词牌时按词谱格律回推）；旧库词卷按标题/词谱补全；异名归并（如 大江东去→念奴娇、重叠金→菩萨蛮）；《望远行》等误归歌行/杂言者按词牌改正；正文存于 `poems.cipai` |
| 异文 | 46,236 首 / 46,347 组 | 与全唐诗、全宋诗、全宋词、御定全唐詩、元曲、花间集、南唐二主词、纳兰性德、曹操诗集、唐诗三百首、宋词三百首、诗经、楚辞逐字比对，只存差异字 |

> 与 chinese-poetry 正文重合度：87.8% 文本完全一致，其余主要是异体字/异文/断句差异；人工核验后真正缺失仅《清明》1 首。

### xiu-ze/Poetry 补充语料

数据来源：`xiu-ze/Poetry`（Chinese-Poetry-Corpus，commit `d6e78060`），原始 CSV 位于 `dataset/xiuze/`（约 229 MiB，**不入 git**，可用 `dataset/xiuze/download.sh` 重新下载），说明见 `dataset/xiuze/README.md`。

- 读取先秦至清 20 个 CSV 共 952,796 条；OpenCC 转简、清理站点残留（`评注（点击查看或隐藏评注）`、`诗经名物图解：…`、分章标记、URL 编码残留），缺字 `�`/`■` 统一为 `□`，正文按句末标点分行。
- 按去标点后的正文指纹与现有库去重：追加 733,554 首（重复 219,239 首）；其中 6 条为李煜重复异文本，清理后 xiu-ze 实际入库 **733,548 首**。
- 按朝代实际入库：明 294,279、清 246,567、宋 89,678、元 68,856、唐 16,671、金 8,312、南北朝 4,678、魏晋 2,379、隋 938、汉 741、先秦 397、辽 25、五代 18、秦 9。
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
| 词 | 词 | 必须有词牌（`cipai`）：可从标题任意位置识别，标题只题事由时按词谱格律（字数+句读）回推；统一排版：只用逗号「，」和句号「。」、以句号断句分行；缺词牌/排版不符记为校验问题 |
| 曲 | 曲 | 曲牌体/剧曲，可加衬字，句法灵活 |
| 韵文/其他 | 赋、文、赞、铭、颂、偈颂、联 | 韵散结合或应用文体，只校验非空、标点存在 |
| 特殊 | **残篇** | 残句/断句/佚句/缺词文/存目/短句（≤10 字且无标点）；不要求完整句数与标点 |
| 其他 | 新诗、其他 | 未归入以上类别 |

校验问题码（`poem_validation.issues`）：`empty` 正文为空、`end_punct` 末尾缺标点、`no_sentence_punct` 缺句末标点、`line_punct` 行尾缺标点、`sentence_punct` 句末标点数量不足、`meter` 句数/字数不符格律、`no_cipai` 词缺词牌、`no_punct` 缺标点、`incomplete_text` 正文残缺（缺词文/缺字）、`ci_format` 词排版非统一格式。（原 `cipai_title` 启发式已取消：大量词作标题只题事由，词牌由词谱回推确定。）

#### 校验失败篇目勘误与标点整理

- **李煜《破阵子》缺句**：完整本 id=84410（五代、词、破阵子，六行「四十年来家国，三千里地山河。／凤阁龙楼连霄汉，玉树琼枝作烟萝。／几曾识干戈。／一旦归为臣虏，沈腰潘鬓销磨。／最是仓皇辞庙日，教坊犹奏别离歌。／垂泪对宫娥。」）保留；原缺句错本 id=83623（杂言诗）及后主煜重复本 id=44119（破陈子）已随李煜重复篇目清理一并剔除。
- **勘误文件**：新增 `tools/data/erratum.json`（已纳入 git），共 **168 条**：旧库/补遗 43 条（按 `poem_id`）、xiu-ze 125 条（按原正文 token 指纹 blake2b 匹配，避免旧库去重变化导致 id 漂移）。每条可校正 `title`/`content`/`cipai`/`genre` 并附 `note`；来源为古籍原集、`全唐诗`/`全宋诗`/`全宋词`、四库全书本、维基文库、搜韵/古诗文网等可追溯文本。另含作者异名 `author_aliases`、作者朝代 `author_dynasties` 与重复篇目 `drop_poem_ids` 配置。
- **旧库 63 首**：
  - 句读/标点：21 首近体诗/排律原句号误作逗号或行末缺标点，按「两句一联」在原行内校正（保留原换行以维持平仄对齐）；高适《闺情》、吉播/王益/轩辕伟《题云居上寺》、王绩《解六合丞还》等按完整本去除校记/赝注；苏轼《欧阳晦夫惠琴枕》修正书名号造成的行末标点错误。
  - 缺字/OCR/脱文：《为刘洪作 其二》据《太平广记》补「谁觉夕阳低」；曾协「=无风月三千首」→「愧」；洪适「荼？」→「荼䕷」；戴复古「崚嶒:忍饥面」→「崚嶒忍饥面」；陈杰「晚风吹\ue000𫁂䅉」→「䆉稏（OpenCC 作𫁂䅉）」；陈舜俞「*中」→「个中」；陈宓据校记补「放」；宋徽宗《怪石》据《全宋诗》补齐 6 个缺字；实在不可确考者（项安世、辛弃疾、董嗣杲、戴煜、曾巩、章清、钱伯言等）统一以「□」存缺并在构建时按字数计 1 字，不再因缺字符号误报格律。
  - 体裁/词牌：段成式等《游长安诸寺联句》3 首归「联」；《为刘洪作》等补残句；李煜《谢新恩》按完整本归词、补词牌；毛泽东《湘江漫游联句（残篇）》归残篇、《赠尼克松》补句号、《续李白〈梁甫吟〉》归杂言诗；旧库词卷被截断为「大」「红」「双」「凌・金人捧露盘」的 14 首补全为「大酺」「鞓红」「双㶉𫛶」「金人捧露盘」。
- **xiu-ze 551 首**：
  - **缺句/缺联/缺字**：以搜韵、国学梦、古诗文网、四库全书本、地方诗文集等比对补全；约 90 首明末清初诗（王佐、郭之奇、陈琏、何绛、韩上桂、梁元柱、区大相、张穆、湛若水等）原数据集常脱漏首联/中二联/尾联，逐首补回（如郭之奇《登滕王阁步丘琼山南昌第一楼之韵》三首、王佐《别陈廷器》等）；OCR 噪声（`Y`/`e`/`u`/`●`/`◍`/`ㄠ`/`⾙`/`Λ`/`ㄚ`/`ヰ`/兼容汉字）按原集校正，不可考者统一作「□」。
  - **词缺词牌 439 首**：改为在标题任意位置识别词牌（支持「题水仙册子十二首 望江南 其一」「原注…鬲溪梅令」等复杂标题），标题缺词牌时用《龙榆生词谱》/《钦定词谱》按「字数 + 句读位置完全一致」回推（如陶安 8 首《水调歌头》、1 首《水龙吟》；查慎行《沁园春》《减字木兰花》；弘历/玄烨《天仙子》《柳梢青》《添声杨柳枝》；张令仪《望江南》《渔父》；赵秉文《渔父》；无名氏《导引》等）。结果 305 首归「词」，其余 134 首按实际体裁归「乐府诗」98（竹枝词、采莲曲、敦煌《水鼓子宫辞》《高兴歌酒赋》等）、「杂言诗」14（宝塔诗/一字至七字诗）、「赞」13（《十种缘父母恩重赞》）、「曲」7（【越调】【中吕】【正宫】元曲）、「七言律诗」1、「残篇」1（苏轼《句》）。
  - **异名归并**：`渔父词/渔父图/渔歌→渔父`、`导引曲→导引`、`重叠金→菩萨蛮`、`大江东去→念奴娇`、`金风玉露相逢曲→鹊桥仙`、`探春→探春慢`；过滤「明堂」「嘉祐元年四曲」「虞主回京四首」等组诗总题被误作词牌的名称；标题 OCR（`蝶恋1925花`→`蝶恋花`、`—剪梅`→`一剪梅`、`二郎神`→`二郎神`、`䔍山溪`→`蓦山溪`、`309月华清`→`月华清`等）在 `normalize_title` 中统一。
- **标点与校验规则**：新增 `normalize_couplet_punctuation` 在原行内按两句一联修正逗号/句号（不拆分顿号、不改文字与换行，兼容有平仄数据者），共修正 435 首；`∴`（王夫之诗「哭笑双遮∴字眼」）按一字计入格律；`残篇`标题（如「（残篇）」）归残篇。
- **校验结果**：1,103,186 首中 **0 首**未通过结构校验（`poem_validation` 为空表；`validate_db.py --check` 逐首对拍 1,103,186 首、0 不一致）。体裁分布：七言律诗 254,065、七言绝句 219,199、五言律诗 189,036、五言古诗 94,032、词 89,905、五言绝句 42,931、七言古诗 37,399、曲 32,636、杂言诗 26,923、五言排律 23,121、乐府诗 16,496、联 14,449、偈颂 14,149、歌行 12,424、残篇 10,132、四言诗 7,911、六言诗 5,659、七言排律 5,573、赞 3,401、赋 2,406、楚辞 472、颂 335、诗经 305、铭 134、文 77、其他 15、新诗 1。

#### 作者异名与重复篇目清理（李煜）

- **问题**：旧库中李煜作品分属两个作者实体——「后主煜」（《全唐诗》卷二/卷四五，54 首，朝代标唐）与「李煜」（《御定全唐诗》卷八/卷八八九、《南唐二主词》、补编等，111 首；朝代混标唐/五代）。同时存在大量重复：`御定全唐诗` 一条常合并多首或截断（如《渔父》《忆江南》《菩萨蛮》《浪淘沙》《虞美人》合并本、卷八 35 字残本），`xiu-ze` 又以异文重复收录，导致同一首词出现唐/五代多个版本。
- **处理**：在 `erratum.json` 中设置 `author_aliases: {"后主煜": "李煜"}`、`author_dynasties: {"李煜": "五代"}`、`drop_poem_ids`（92 条：旧库 86 条 + xiu-ze 6 条）。合并后李煜仅 **1 个作者实体**，朝代统一为「五代」，共 **73 首**（词 45、残篇 8、七律 6、五律 5、五绝 4、七绝 3、七古 1、铭 1），且无重复篇目。
- **保留/剔除原则**：每首作品保留较完整、干净、词牌体裁正确的一版；剔除合并多首或截断的《御定全唐诗》条、重复的后主煜/南唐二主词/xiu-ze 异文本；如《书灵筵手巾》《病中感怀》取简化用字本（憔悴），《感怀 其一》取「潸然」本，《谢新恩·樱花落尽阶前月》取「憔悴」本，《后庭花破子》取「天教长少年」本；《望远行》由歌行改为词牌「望远行」。
- **简介**：合并 `cp_bios` 中「后主煜」（全唐诗小传）与「李煜」简介，李煜作者页现显示「煜，字重光，南唐元宗子……」。
- **其他同类问题**：排查还发现李璟（嗣主璟/南唐嗣主李璟/李璟）、王衍（后主衍/蜀主王衍/王衍）等也存在异名分列与重复，暂未在本轮合并（涉及跨作者归属辨析），后续可按同一配置机制清理。

#### 词牌统一与排版标准

- **体裁统一**：原构建先分类后应用 `cipai_map`，导致一批唐五代词（如冯延巳、李煜、温庭筠的《菩萨蛮》）被误判为「杂言诗/七言古诗」。现改为分类前先加载词牌映射，并对未入映射的标题即词牌的唐五代词用词谱结构匹配/来源提示补判（+878 首）；除残篇 15 首、题作「相和歌辞/杂曲歌辞」的乐府诗 6 首外，带词牌的篇目全部归为「词」。
- **排版标准**：全部词作统一为「**逗号 + 句号**」形式——只保留「，」和「。」（原词谱的顿号也统一为逗号），按词谱断句并在每个句末用句号分行，不再出现全句号或一句/两句随意回车。
- **词谱依据**：`tools/cipai_format.py` 使用两份词谱模板（`tools/data/cipai_patterns.json`，由 `tools/build_cipai_patterns.py` 生成）：
  - 龙榆生《唐宋词格律》（wmjordan/longyusheng.org 的 XML，153 调 203 格，264 个名称含别名）——覆盖 62,992 首；
  - 钦定词谱（hulbji/couyun，MIT，817 调 2,289 格）——覆盖 15,796 首；
  - 其余 11,155 首（小令/别名/长调变体/残损）按统一回退规则处理：已有句号分行、行内逗号，全句号原文按两句一行合并成「……，……。」。
- 例：《浣溪沙》按龙榆生格律排成「7，7，7。／7，7。／7。」，《菩萨蛮》为四行「7，7。／5，5。／5，5。／5，5。」，《念奴娇》《水调歌头》每句一行、句内逗号、行末句号；同一词牌在旧库/xiu-ze 中的不同排版已全部统一，所有 89,905 首词均通过格式校验（0 条 `ci_format` 问题）。

### 数据与体积

| 项 | 数值 |
| :--- | :--- |
| 记录数 | 1,103,186（旧库 369,511 + 补缺 1 + 毛泽东诗词 126 + xiu-ze 733,548；已剔除李煜重复 92 条） |
| 作者 / 朝代 / 出处 | 39,221 / 15 / 1,093 |
| 体裁 / 校验 | 27 种体裁；0 首未通过结构校验（`poem_validation` 为空表） |
| 预置库未压缩 | 552.1 MiB（578,957,312 字节）：poems 316.8、FTS 141.2、标题索引 37.9、体裁索引 20.6、作者索引 11.7、词牌索引 10.3、平仄 6.7、作者 3.6、异文 1.4 |
| `poetry.db.br`（assets，不入 git） | 263.2 MiB（276,014,111 字节，brotli -q 11） |
| 首次启动解压后装机占用 | 约 552 MiB |
| debug APK | 约 301.3 MiB（315,935,742 字节，含 assets、未 minify） |

构建脚本自带校验：记录数一致、`PRAGMA integrity_check`、FTS5 integrity-check、FTS 与 LIKE 全量对拍（明月/春风/相思/静夜思/复照青苔/多词/三字词）、残留繁体检查。

## 功能

- **搜索**（结构化条件胶囊）：输入框最左侧下拉选择搜索对象（关键词 / 标题 / 作者 / 词牌 / 朝代），输入内容后点右侧放大镜（或输入法回车）生成一个条件胶囊并立即搜索；多个胶囊条件 AND 组合（如 `词牌：浣溪沙` + `朝代：宋`）；点击条件胶囊会把该条件载入输入框进入编辑（自动聚焦、高亮胶囊，再次搜索时原位替换，输入清空后点搜索取消编辑），点击胶囊尾部 × 或「清除条件」可移除；返回键仍逐条移除最近添加的条件。关键词条件走 FTS5 bigram，标题/作者走 LIKE 短语匹配，词牌精确匹配，朝代按名称匹配，单字关键词回退 LIKE 全表扫描；关键词高亮（标题、摘要、详情正文）。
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
