#!/bin/sh
# 下载 xiu-ze/Poetry (Chinese-Poetry-Corpus) 先秦至清 CSV 到本目录。
# 数据体积约 229 MiB, 不纳入 git; 重新构建数据库前执行本脚本即可。
set -eu
cd "$(dirname "$0")"
COMMIT=d6e780604e63900aca86c18b27c5c15627578401
BASE="https://raw.githubusercontent.com/xiu-ze/Poetry/$COMMIT/%E8%AF%97%E6%AD%8C%E6%95%B0%E6%8D%AE%E9%9B%86"
fetch() {
  src=$(python3 -c 'import sys,urllib.parse; print(urllib.parse.quote(sys.argv[1]))' "$1.csv")
  [ -s "$2" ] || curl -fL --retry 3 -o "$2" "$BASE/$src"
  echo "$2 $(wc -c < "$2")"
}
fetch 先秦 01_xianqin.csv
fetch 秦 02_qin.csv
fetch 汉 03_han.csv
fetch 魏晋 04_weijin.csv
fetch 南北朝 05_nanbeichao.csv
fetch 隋 06_sui.csv
fetch 唐 07_tang.csv
fetch 宋_1 08_song_1.csv
fetch 宋_2 08_song_2.csv
fetch 宋_3 08_song_3.csv
fetch 辽 09_liao.csv
fetch 金 10_jin.csv
fetch 元 11_yuan.csv
fetch 明_1 12_ming_1.csv
fetch 明_2 12_ming_2.csv
fetch 明_3 12_ming_3.csv
fetch 明_4 12_ming_4.csv
fetch 清_1 13_qing_1.csv
fetch 清_2 13_qing_2.csv
fetch 清_3 13_qing_3.csv
