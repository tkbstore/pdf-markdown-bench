# pdf-markdown-bench

PDF を Markdown に変える道具12個を、公開データ2つ（総務省統計局『日本の統計』と Allen AI の olmOCR-bench）で比べた計測と、その結果。
環境を `uv.lock` で固定し、`sh bench/run_all.sh` 1本で、データの取得から計測・集計まで同じ手順をやり直せる。

*English summary below.*

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25558787.svg)](https://doi.org/10.5281/zenodo.25558787)

引用するときは DOI [10.5281/zenodo.25558787](https://doi.org/10.5281/zenodo.25558787)（v0.1.0、Zenodo に保存）を使う。書式は `CITATION.cff` にある。

解説記事（日本語）: [PDF を Markdown にする道具12個を、日本の統計と公開ベンチで比べた](https://zenn.dev/shotanagafuchi/articles/5d9767f58230ab)（Zenn、2026-12-23）

## 結果（2026-12-21、Apple M4 の Mac 1台）

全部の表は [bench/results/2026-12-21-darwin-arm64/report.md](bench/results/2026-12-21-darwin-arm64/report.md)。ここに書くのは、この機械・この版・この2つのデータでの結果。

| 道具 | 種類 | 英語の平均（95%区間） | 日本語の表の形（95%区間） | 速さ 日本語（ms／ページ） |
| --- | --- | ---: | ---: | ---: |
| docling 2.159.1 | モデル | 59.2（55.6〜62.3） | 90.1%（88.3〜91.9） | 2,953.5 |
| liteparse 2.26.0 | 規則 | 44.7（41.8〜47.5） | 74.6%（70.8〜78.1） | 9.2 |
| pymupdf4llm 2.2 | モデル | 42.8（39.6〜45.8） | 95.8%（94.2〜97.2） | 138.8 |
| opendataloader-pdf 2.7.0 | 規則 | 34.9（31.8〜38.0） | 50.2% | 31.6 |
| kreuzberg 4.10.4 | 規則 | 34.3（31.1〜37.1） | 3.0% | 10.8 |
| docread 0.1.1 | 規則 | 33.8（31.0〜36.5） | 82.8%（79.2〜86.1） | 14.6 |
| pypdfium2 5.15.2 | 文字だけ | 33.4（30.2〜36.2） | 0% | 1.7 |
| anydoc 0.2.5 | 規則 | 33.3（30.5〜36.0） | 82.8%（79.2〜86.1） | 4.1 |
| docling + OCR（参考） | OCR | 68.5（65.6〜71.3） | 90.1%（88.3〜91.9） | 2,473.1 |

- **英語**: olmOCR-bench の数式以外の5種（845ファイル）の合格率の平均。採点は olmocr 0.4.27 の公式コード。数式を外しているので公式の総合点とは比べられない
- **日本語の表の形**: Excel の同じ行で隣り合う数値の組が、出力の Markdown の表の同じ行に入った割合（30章・541表）。列や見出しが正しいかは見ていない
- **速さ**: 決まった見本（日本語5章・90ページ）で3回測った中央値。モデルの読み込みは含まない
- OCR（画像の中の文字を読む機能）は全部切ってそろえた。docling の既定（OCR あり）は参考として別に載せた

言えること:
- 英語（OCR なし）では docling が一番高い。liteparse と pymupdf4llm は区間が重なり、差は分けられない
- 日本語の表の行を一番保つのは pymupdf4llm。次が docling、anydoc、liteparse（章ごとに引き直しても順位は同じ）
- 表を出す道具で一番速いのは anydoc。日本語では pymupdf4llm が約35〜45倍、docling が数百倍（約600〜900倍）かかる。英語では差が小さく、それぞれ約17倍・約85倍
- anydoc は英語の845ファイル中217で何も出さなかった。うち157は文字データの無いページ、約60は文字データがあるのに出さなかったページ
- docling に OCR を足すと英語は 59.2 → 68.5（主に小さい文字と古いスキャン）、時間は約3.2倍

## 利害の開示

docread は、この計測をした 株式会社Tech Knowledge Base が作った道具（anydoc に、画像だけのページで止まらない・狭い段組みを分ける・警告を出す、を足したもの。[skill/scripts/docread.py](skill/scripts/docread.py)）。
日本語の表では anydoc と全く同じ結果で、時間は約3.5〜4倍。英語の差は区間の中で、良くなったとは言えない。
合成の見本（[bench/samples](bench/samples)）は docread が狙う弱点に合わせて作ったので、主な判断は公開データの2つで行った。

## やり直し方

要るもの: [uv](https://docs.astral.sh/uv/)。あれば測れる道具が増えるもの: Java 11 以上（opendataloader-pdf）、pdftotext（poppler）。

```sh
git clone https://github.com/tkbstore/pdf-markdown-bench
cd pdf-markdown-bench
sh bench/run_all.sh              # 全部（docling は初回にモデルを取る）
BENCH_LIGHT=1 sh bench/run_all.sh  # docling を外す
```

- 環境は `bench/uv.lock`（全ての依存の版とハッシュ）で固定。olmocr の採点コードだけは `--no-deps` で版を固定して入れる
- データは毎回配布元から取り直し、ファイルごとの SHA256 を結果に残す。データ自体はこのリポジトリに置いていない
- 結果は `bench/results/日付-OS-CPU/` に、env.json（機械・版）・各 JSON・report.md として出る。途中で止まったら同じコマンドで続きから回る
- 2026-12-21 の結果は、非公開の作業用リポジトリ（commit 4e25188）で測った。このリポジトリのコードは、その後に記録を足した版（1問ずつの合否を残す、速さを測る順番を回ごとに混ぜる など）を、置き場所を移したもの。数え方は同じ

## データと利用条件

- 『日本の統計 2026』（総務省統計局）: 章ごとの PDF と表の Excel。政府標準利用規約（第2.0版）
- olmOCR-bench（Allen AI）: Hugging Face の allenai/olmOCR-bench、ODC-BY 1.0。版 eaa828947384
- 比べた道具はそれぞれの利用条件に従う。pymupdf と pymupdf4llm は AGPL 3.0（pymupdf は Artifex の商用ライセンスもある）

## 範囲

機械は Mac 1台、計測は1回（速さは見本で3回）。日本語は1冊の統計書（文字データのある PDF、似た組み方）だけ。スキャン中心の書類・手書き・数式・帳票には広げられない。

## ライセンス

コードは [MIT](LICENSE)。

---

## English summary

A reproducible comparison of 12 PDF-to-Markdown tools on two public datasets: the Statistics Bureau of Japan's *Nihon no Tokei 2026* (日本の統計) (Japanese PDF chapters with the matching Excel tables as ground truth; 30 chapters, 541 tables) and Allen AI's olmOCR-bench (5 non-math splits, 845 files, scored with the official olmocr 0.4.27 code).
Cite as DOI [10.5281/zenodo.25558787](https://doi.org/10.5281/zenodo.25558787) (v0.1.0, archived on Zenodo; see `CITATION.cff`).
An article in Japanese walks through the results: https://zenn.dev/shotanagafuchi/articles/5d9767f58230ab
The environment is pinned with `uv.lock`; `sh bench/run_all.sh` re-downloads the data, verifies SHA256, runs every tool and writes a report.

Results (Apple M4 Mac, one run; speed is the median of 3 passes on a fixed sample; OCR disabled for all tools, docling with OCR shown as a reference):
- English (olmOCR-bench, mean of 5 splits): docling 59.2 is highest; liteparse 44.7 and pymupdf4llm 42.8 are not distinguishable (overlapping 95% CIs); anydoc 33.3, and it returned nothing for 217 of 845 files (157 have no text layer).
- Japanese tables (share of adjacent number pairs that land in the same Markdown table row): pymupdf4llm 95.8%, docling 90.1%, anydoc 82.8%, liteparse 74.6%.
- Speed on the Japanese sample: anydoc is the fastest tool that emits tables (4.1 ms/page); pymupdf4llm takes about 35–45x and docling several hundred times (about 600–900x) as long.
- Disclosure: docread is developed by Tech Knowledge Base, the authors of this benchmark.
