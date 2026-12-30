# 第三方数据产物（来自 chinese-poetry/chinese-poetry）

来源：<https://github.com/chinese-poetry/chinese-poetry>，commit `b8594f81a89752241442f2ce267d6f66f96704ee`（MIT License）。
`tools/build_db.py` 在构建预置数据库时读取本目录文件。

| 文件 | 内容 | 体积 |
| :--- | :--- | ---: |
| `cp_bios.json` | 作者简介（全唐诗作者小传 3,675 条 + 全宋诗作者小传 8,934 条 + 全宋词词人简介 1,563 条），已 OpenCC 繁转简，按姓名合并为 `{name: {tang/song/ci: text}}`，共 12,213 个姓名 | 3.34 MiB |
| `cp_supplement.json` | 补缺诗词：现有库真正缺少的条目（目前仅 杜牧《清明》，来源《水墨唐诗》） | <1 KiB |
| `cp_pingze.bin` | 平仄（`strains/`）：按现有库正文逐字对齐并打包，260,444 首诗词；构建时对勘误后分行字数变化或重复剔除的旧篇目跳过其旧平仄；全局去重时将 47,184 首同音异体字异本（行字数一致）的平仄迁移到保留本，最终库中 255,342 首。二进制格式：`varint(delta poem_id) + varint(len) + blob`；blob 为若干行 `[1字节长度][2bit/字 小端: 平=0 仄=1 ○=2 ？=3]` | 4.90 MiB |
| `cp_variants.json` | 异文：与 chinese-poetry 各版本（全唐诗/全宋诗/全宋词/御定全唐詩/元曲/花间集/南唐二主词/纳兰性德/曹操诗集/唐诗三百首/宋词三百首/诗经/楚辞）逐字比对后的差异字，键为现有库 `uuid` 十六进制；46,246 首诗、46,357 组差异（构建时跳过正文经勘误改动/重复剔除的旧库诗，入库 46,236 首/46,347 组）。每条 `[来源编码串, "位置:本库字>异文;..."]`，位置为正文 token 字序号，`>异文` 前为空表示异文多出字。全局去重时既有异文按保留本重新定位，并追加合并异本的差异，最终 `poem_variants` 为 125,933 首 / 162,534 组 | 2.54 MiB |
| `mao_poems.json` | 毛泽东诗词 126 首（含 4 首存疑篇目，来源集合标记为「毛泽东诗词（存疑）」）：来自 [Sam-byte1/jinzhao-android](https://github.com/Sam-byte1/jinzhao-android) commit `6eb0f0ee` 的 `assets/data/poems.json`（MIT License，诗词原文属公共领域），朝代记为「现代」，`volume`=诗体/词牌类别，`section`=创作时间 | 53 KiB |
| `cipai_map.json` | 词牌映射：`{uuid_hex: 词牌名}`，共 21,474 首词（全宋词 + 花间集/南唐二主词 + 宋词三百首按正文比对；纳兰性德 251 首、毛泽东词 41 首按词牌名单/词条类别匹配），1,471 个词牌；另附 `top` 为词频前 8 名 | 0.97 MiB |
| `cp_nalan.json` | 纳兰词原段落数据（来自 chinese-poetry `纳兰性德/纳兰性德诗集.json`，258 条）：`para` 数组保留原词分段；构建时按 `para` 字数边界为旧库 257 首纳兰词补回缺失的句末标点与换行（保留旧库用字） | 78 KiB |
| `punct_fixes.json` | 个别旧版缺标点篇目的手工校正：`{正文 token 指纹 hex: 规范标点正文}`，目前仅屈原《云中君》1 条（正文 token 序列与旧版完全一致，只补标点） | <1 KiB |
| `erratum.json` | 数据校正配置（已纳入 git）：`poems` 按旧库/补遗 `poem_id`（43 条），`xiuze` 按原正文 token 指纹 blake2b hex（125 条，避免旧库去重变化造成 id 漂移）；可覆盖 `title`/`content`/`cipai`/`genre` 并附 `note` 记录依据，缺字统一作 `□`；另含 `author_aliases`（后主煜→李煜）、`author_dynasties`（李煜→五代）、`drop_poem_ids`（李煜重复篇目 92 条） | 47 KiB |
| `cipai_patterns.json` | 词牌格律排版模板（不入 git，由 `tools/build_cipai_patterns.py` 生成）：龙榆生《唐宋词格律》153 调/203 格（264 个名称含别名）+ 钦定词谱 817 调/2289 格（845 个名称含别名），保存每个词牌各体的分句字数与「，/。」位置；`tools/cipai_format.py` 据此统一词作排版 | 0.58 MiB |

`cp_bios.json` 中另含一条手工补充的「毛泽东」简介（`manual` 字段）。
`tools/poem_rules.py` 定义诗词体裁分类（`genre`）与结构校验规则（`poem_validation`）：分类综合来源体裁提示（xiu-ze 体裁列）、卷次（李白/杜甫等全唐诗、全宋词、元曲）、词牌、标题标志（竹枝/采莲曲/水鼓子宫辞/高兴歌酒赋/父母恩重赞/【越调】等）与分句字数；校验关注近体诗句数/字数、句末标点数、词牌是否缺失、词排版（`ci_format`：统一为逗号+句号、句号分行）等。`build_db.py` 在分类/排版前应用 `erratum.json` 勘误，并执行作者异名合并、作者朝代覆盖与重复篇目剔除；全部篇目入库后再执行全库全局去重（完全重复 + 少量字差异近重复，按 token 编辑距离、组诗保护与规范本优先级合并，被合并异本用字差异写入 `poem_variants`，同音异体字异本迁移平仄；FTS 在去重后统一构建），并重算作者/朝代/体裁/词牌统计；词牌可从标题任意位置识别，标题缺词牌时按 `cipai_patterns.json` 的「字数 + 句读位置完全一致」回推，并归并常见异名（`大江东去`→`念奴娇`、`渔父词`→`渔父` 等）。近体诗句读错误由 `normalize_couplet_punctuation` 在原行内修正（保留顿号、不改文字/换行）。

`cipai_patterns.json` 的来源与生成：
- 龙榆生《唐宋词格律》XML：`https://raw.githubusercontent.com/wmjordan/longyusheng.org/master/唐宋词格律.xml`（UTF-16；提供 153 调 203 格的句读、顿号与逗号/句号位置）
- 钦定词谱：`https://github.com/hulbji/couyun`（MIT）的 `couyun/ci_pu/ci_index.json` 与 `ci_list/cipai_*.json`（817 调 2289 格，按 `句/读/韵/叶/叠` 标记还原）
- 生成：`tools/.venv/bin/python tools/build_cipai_patterns.py --longyu <唐宋词格律.xml> --couyun <couyun/ci_pu>`

补充说明：
- 平仄只保留能与现有库正文逐行对齐的 260,444 首（约 70.5%，唐/宋诗为主；全局去重后入库 255,342 首）；`data/` 原始 JSON 104 MiB，打包后 4.9 MiB。
- 作者简介匹配规则（构建时执行）：作者朝代=唐 取 tang → ci → song；=宋 取 ci → song → tang；五代等按别名合并后匹配。全局去重后最终 11,565 / 38,906 位作者有简介（`cp_bios.json` 仅包含有传记者，其余新作者无简介）。
- chinese-poetry 异文仅收录与现有库正文相似度 ≥ 0.85 的同诗版本；标点、换行不参与比较。全局去重异文来自被合并且用字不同的近重复篇目（完全同正文不产生异文行；短篇 d<=1~3，长篇 d<=min(6, ~6%)），来源标注为原出处（御定全唐诗/旧库/xiu-ze 等，跨作者附原署名）。
- 生成脚本基于上述 commit 的原始仓库文件（`全唐诗/poet.*.json`、`宋词/ci.song.*.json`、`御定全唐詩/json/*.json`、`元曲/`、`五代诗词/`、`纳兰性德/`、`曹操诗集/`、`唐诗三百首`、`宋词三百首`、`诗经/`、`楚辞/`、`全唐诗/authors.*.json`、`宋词/author.song.json`、`strains/json/*.json`、`水墨唐诗/shuimotangshi.json`），逐条与 `dataset/volumes/` 构建出的数据库比对生成。
