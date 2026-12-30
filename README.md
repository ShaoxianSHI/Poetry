# Poetry

原生 Android 诗词阅读/检索应用（Kotlin + Jetpack Compose），内置约 98 万首简体中文诗词曲赋的离线 SQLite 数据库（先秦至清 + 现代毛泽东诗词）。

## 功能

- **搜索**：支持关键词（FTS5 全文索引）、标题、作者、词牌、朝代等条件胶囊，多个条件可 AND 组合；关键词高亮，繁体输入自动转简体。
- **首页**：常用关键词、作者、词牌、朝代快捷入口。
- **作者**：按作品数排序的分页作者列表，含作者简介与作品列表。
- **详情**：标题、朝代、作者、正文（可选中复制）、出处；支持平仄显示与异文对照。
- **随机**：全屏随机诗词流，上滑下一首、下滑回看。

## 技术栈

- Kotlin / Jetpack Compose（Material 3）
- `androidx.sqlite:sqlite-bundled`（FTS5 全文检索）
- `org.brotli:dec`（首次启动解压预置数据库）
- minSdk 30 / compileSdk 37.2 / targetSdk 37

## 项目结构

```
dataset/          原始语料与下载脚本（数据不入 git）
tools/            离线数据库构建、校验与词谱处理脚本
app/              Android 应用
  src/main/assets/poetry.db.br   压缩预置库（不入 git）
  src/main/assets/poetry.db.meta 版本/大小/校验和
```

数据库为只读 SQLite，首次启动时解压到应用私有目录。核心表与索引：

- `poems`（标题、作者、朝代、正文、词牌、体裁）、`authors`、`dynasties`、`collections`
- `poem_fts`（FTS5 bigram 全文索引）
- `poem_pingze`（平仄）、`poem_variants`（异文）、`poem_validation`（结构校验）
- `cipai_stats`（词牌统计）、`t2s_map`（繁转简映射）、`meta`

数据构建脚本 `tools/build_db.py` 会完成繁转简、去重与异文合并、体裁与结构校验、词牌统一排版、FTS 索引生成及 brotli 压缩。

## 开发

准备源数据（详见 `dataset/README.md`、`tools/data/README.md`）：

- `dataset/volumes/`：open-chinese/poetry-collection 的 volumes
- `dataset/xiuze/`：运行 `sh dataset/xiuze/download.sh` 下载
- `tools/data/`：chinese-poetry 预处理产物

构建数据库与 APK（需要 JDK 17+，并在 `local.properties` 配置 `sdk.dir`）：

```bash
python3 -m venv tools/.venv
tools/.venv/bin/pip install -r tools/requirements.txt
tools/.venv/bin/python tools/build_db.py        # 约 17 分钟

./gradlew :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

## 数据来源与许可

- [open-chinese/poetry-collection](https://github.com/open-chinese/poetry-collection)（MIT）
- [chinese-poetry/chinese-poetry](https://github.com/chinese-poetry/chinese-poetry)（MIT）
- [Sam-byte1/jinzhao-android](https://github.com/Sam-byte1/jinzhao-android)（MIT，毛泽东诗词）
- [xiu-ze/Poetry](https://github.com/xiu-ze/Poetry)（未声明 license）
- [OpenCC](https://github.com/BYVoid/OpenCC)（繁简转换）

仓库只保存代码、文档与脚本；诗词源数据与生成的数据库均不入 git，可按上述步骤在本地重新下载/构建。
