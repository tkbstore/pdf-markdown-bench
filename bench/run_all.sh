#!/bin/sh
# PDF 変換の比較を、まっさらな環境で最初から最後まで回す。Mac（Apple シリコン）と Linux で動く。
#
#   sh bench/run_all.sh            # docling も含めて全部（docling は初回にモデルを取る）
#   BENCH_LIGHT=1 sh bench/run_all.sh   # docling を外す
#
# 要るもの: uv（https://docs.astral.sh/uv/）。あると測れる道具が増えるもの: java 11 以上（opendataloader-pdf）、pdftotext（poppler）
# テスト用: BENCH_LOCAL_JP=DIR BENCH_JP_CHAPTERS=01,02 と BENCH_LOCAL_OLMOCR=DIR で、取ってあるデータを使う
# 結果: bench/results/日付-機械名/ に env.json・synthetic.json・olmocr.json・jp_stat.json・report.md
# 結果は消さない: 結果フォルダはリポジトリの中に置き、このスクリプトは消さない。途中で止まっても、もう一度回せば続きから
# 作業フォルダ: uv のキャッシュ・Python 本体・Hugging Face のキャッシュ（docling のモデルを含む）。BENCH_WORK を指定すれば
#   そこに置いて残す（続きを回すとき取り直さずに済む）。指定しなければ一時フォルダに置き、終わったら消す
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
SUFFIX=$(uname -s | tr A-Z a-z)-$(uname -m)
# 途中で止まった回（report.md が無い結果フォルダ）があれば、日付が変わっていてもそこに続きを書く
OUT=$(ls -d "$HERE"/results/*-"$SUFFIX" 2>/dev/null | while read d; do [ -f "$d/report.md" ] || echo "$d"; done | tail -1)
[ -n "$OUT" ] || OUT="$HERE/results/$(date +%Y-%m-%d)-$SUFFIX"
if [ -n "${BENCH_WORK:-}" ]; then WORK="$BENCH_WORK"; mkdir -p "$WORK"   # 指定した作業フォルダは消さない
else
  WORK=$(mktemp -d "${TMPDIR:-/tmp}/docread-bench.XXXXXX")
  [ -n "${BENCH_KEEP:-}" ] || trap 'rm -rf "$WORK"' EXIT
fi
mkdir -p "$OUT"
export UV_CACHE_DIR="$WORK/uv-cache" UV_PYTHON_INSTALL_DIR="$WORK/uv-python" UV_PYTHON_PREFERENCE=only-managed HF_HOME="$WORK/hf"

# 1. 環境: uv.lock どおりに作り直す（--frozen は lock と違えば止まる）
export UV_PROJECT_ENVIRONMENT="$WORK/venv"
if [ -n "${BENCH_LIGHT:-}" ]; then uv sync --frozen --python 3.13; else uv sync --frozen --python 3.13 --extra model; fi
PY="$WORK/venv/bin/python"
uv pip install --python "$PY" --no-deps olmocr==0.4.27   # 公式の採点コードだけ使う（重い依存は入れない）

# 2. 速さ用 PDF のフォント（IPAex ゴシック。PyPI の配布物から SHA256 を確かめて取り出す）
export DOCREAD_FONT_PROP=$("$PY" fetch_font.py "$WORK/font")

# 途中で止まったときは、同じフォルダでもう一度回すと、結果ができている段は飛ばす（その回の環境は env-再開時刻.json に残す）
if [ -s "$OUT/env.json" ]; then "$PY" env_info.py "$OUT/env-resume-$(date +%H%M%S).json"; else "$PY" env_info.py "$OUT/env.json"; fi
# 3. 合成の見本（狙った弱点と速さ）
stage() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $*" >> "$OUT/stages.log"; }
[ -s "$OUT/synthetic.json" ] || { stage synthetic; BENCH_TMP="$WORK" "$PY" bench.py "$OUT/synthetic.json"; }
# 4. 日本語の実物: 日本の統計（PDF と Excel）
[ -s "$OUT/jp_stat.json" ] || { stage jp_stat; "$PY" public/jp_stat.py "$WORK/jp_stat" "$OUT/jp_stat.json" ${BENCH_LOCAL_JP:+--local "$BENCH_LOCAL_JP" --chapters "$BENCH_JP_CHAPTERS"}; }
# 5. 英語の実物: olmOCR-bench（数式以外の5種）
[ -s "$OUT/olmocr.json" ] || { stage olmocr; "$PY" public/olmocr_bench.py "$WORK/olmocr" "$OUT/olmocr.json" ${BENCH_LOCAL_OLMOCR:+--local "$BENCH_LOCAL_OLMOCR"}; }
stage done
# 6. 表にまとめる
"$PY" report.py "$OUT"
echo "結果: $OUT/report.md"
