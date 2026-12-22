#!/usr/bin/env python3
"""results/日付-機械名/ の JSON から report.md を作る。  python3 report.py RESULT_DIR"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tools as T

d = sys.argv[1]
J = lambda f: json.load(open(os.path.join(d, f))) if os.path.exists(os.path.join(d, f)) else None
env, syn, jp, ol = J("env.json"), J("synthetic.json"), J("jp_stat.json"), J("olmocr.json")
CAT = {t[0]: t[4] for t in T.TOOLS}
CAT_JP = {"rule": "規則", "model": "モデル", "ocr": "OCR（参考）"}
# 並べる順: 規則 → モデル → OCR（OCR は条件が違うので最後に参考として）
ORDER = [n for c in ("rule", "model", "ocr") for n in T.NAMES if CAT[n] == c]

L = [f"# PDF 変換の比較（{os.path.basename(d)}）", ""]
if env:
    L += [f"- 機械: {env['platform']} / {env['cpu']} × {env['cpus']} / メモリ {env['memory_gb']}GB / Python {env['python']}"
          + (f" / torch {env.get('torch')}（{env.get('torch_device')}）" if env.get("torch") else ""),
          f"- コード: git {env['git_commit'][:10] if env['git_commit'] else '?'}{'（手元の変更あり）' if env['git_dirty'] else ''} / uv.lock {env['uv_lock_sha256'][:12]}"
          + (f" / Tesseract {env.get('tesseract')} / RapidOCR {env.get('rapidocr')}" if env.get("tesseract") or env.get("rapidocr") else ""),
          f"- 作り直し: `sh bench/run_all.sh`（uv.lock どおりの環境を作り、データを取り直して全部測る）"]
    resumes = sorted(f for f in os.listdir(d) if f.startswith("env-resume-"))
    if resumes:
        rs = [json.load(open(os.path.join(d, f))) for f in resumes]
        same = all(r["git_commit"] == env["git_commit"] for r in rs)
        L.append(f"- 途中で止まり、{len(rs)}回続きから回した（{', '.join(r['date_utc'] for r in rs)} UTC。"
                 f"{'コードの版は最初と同じ' if same else 'コードの版が最初と違う'}）。結果ができていた段は飛ばした"
                 + ("。どの段をいつ回したかは stages.log" if os.path.exists(os.path.join(d, "stages.log")) else "。どの段をどちらの回で回したかは記録していない"))
L += ["- 利害の開示: docread は測った人が作った道具（anydoc に警告と段組みの直しを足したもの）。合成の見本は docread が狙う弱点（画像ページ・狭い段組み）に合わせて作ったので、主な判断は公開データの2つで行う",
      "- 種類: 規則＝文字の位置から決まった規則で組み立てる／モデル＝配置や表を学習済みモデルで見る（OCR なし）／OCR（参考）＝画像の中の文字も読む。OCR は条件が違うので順位に混ぜない",
      "- 設定: どれも既定。変えたのは OCR を切った所だけ（liteparse・pymupdf4llm・docling）。pdfplumber は表の既定の出口が無いので extract_tables() を | 区切りの行にしている",
      "- 速さ: 決まった見本で3回、回ごとに道具の順番を変えて測った中央値（最小〜最大）。モデルの読み込みは含まない。opendataloader-pdf と pdftotext は1ファイルごとに別のプログラムを起動する時間も含む",
      "- 範囲: この機械1台・この版・このデータでの結果。ほかの書類（スキャン中心・手書き・数式など）には広げられない", ""]
ver = {}
for src in (syn and syn["results"], ol and [dict(tool=k, **v) for k, v in ol["speed"].items()], jp and [dict(tool=k, **v) for k, v in jp["speed"].items()]):
    for r in src or []:
        if r.get("version"):
            ver[r["tool"]] = r["version"]


def spd(block, t):
    r = (block.get("timing") or {}).get("results", {}).get(t)
    if not r:
        return str(block["speed"].get(t, {}).get("ms_per_page", ""))
    return f"{r['ms_per_page_median']}（{r['ms_per_page_min']}〜{r['ms_per_page_max']}）"


if jp:
    ds = jp["dataset"]
    n_ok = ds["tables"] - len(ds["tables_excluded"])
    tm = jp.get("timing", {})
    L += ["## 日本語の実物: 『日本の統計』（総務省統計局）", "",
          f"- 章 {len(ds['chapters'])}個・{sum(ds['pdf_pages'].values())}ページ（文字データのある PDF）。"
          f"正解は同じ表の Excel {ds.get('xlsx_files', ds['tables'])}個のうち、数値の行がある {ds['tables']}個から、"
          f"どの道具でも数値が半分未満しか出ない {len(ds['tables_excluded'])}個（PDF と Excel がずれるとみた。目では確かめていない）を外した {n_ok}個",
          "- 数値の再現率: Excel の3桁以上の数値が出力に出た割合（章の出力全体から探す）。ほとんどの道具で上限に近く、差はほぼ出ない",
          "- 行のつながり: 同じ行で隣り合う数値の組のうち、出力でも隣に並んでいた割合",
          "- 表の形: 同じく隣り合う数値の組「全部」のうち、Markdown の表（| で始まる行）の同じ行に入った割合。列や見出しが合っているかは見ていない。文字だけを出す道具は仕組み上 0%",
          "- 括弧内は表を単位に引き直した95%区間" + (f"。速さの見本は第{', '.join(tm.get('sample_chapters', []))}章" if tm else ""), "",
          "| 種類 | 道具 | 版 | 数値の再現率 | 行のつながり | 表の形 | 速さ（ミリ秒／ページ） |", "| --- | --- | --- | ---: | ---: | ---: | ---: |"]
    for t in ORDER:
        s, sp = jp["summary"].get(t), jp["speed"].get(t, {})
        ci = (s or {}).get("ci95", {})
        f = lambda k: f"{s[k]}%" + (f"（{ci[k][0]}〜{ci[k][1]}）" if k in ci else "")
        if s:
            L.append(f"| {CAT_JP[CAT[t]]} | {t} | {ver.get(t, '')} | {f('value_recall')} | {f('row_adjacency')} | {f('md_table_rows')} | {spd(jp, t)} |")
        elif sp:
            L.append(f"| {CAT_JP[CAT[t]]} | {t} | {sp.get('status')} | | | | |")
    L.append("")

if ol:
    ds = ol["dataset"]
    splits = ds["splits"]
    jp_name = {"multi_column": "段組みの読む順", "table_tests": "表", "headers_footers": "ヘッダー除去", "long_tiny_text": "小さい文字", "old_scans": "古いスキャン", "baseline": "基本"}
    L += ["## 英語の実物: olmOCR-bench（Allen AI）", "",
          f"- 版 {ds['revision'][:12]}、数式以外の5種・{ds['pdfs']}ファイル。採点は olmocr {ol['scorer']['version']} の公式コード。数式を外しているので公式の総合点とは比べられない",
          "- 平均は5種の合格率の平均（括弧内は PDF を単位に引き直した95%区間）。公式は「基本」を含めて平均するので、その値も右に載せる",
          "- 「基本」は出力に日本語の文字があると落ち、画像の印だけでも通るので、道具どうしの比べには使わない",
          "- 空の出力は「入っていないはず」の問いに全部通る（ヘッダー除去・古いスキャンで点が出る）。出力が空だった数を載せる。古いスキャンは OCR の無い道具だとほぼ空の出力の点",
          "- 出力は前後の空白を落としてから採点した（空白だけの出力が「文字が全部ある」と数えられるのを防ぐ）", "",
          "| 種類 | 道具 | 平均（95%区間） | " + " | ".join(jp_name[s] for s in splits) + " | 公式の数え方 | 失敗／空 | 速さ（ミリ秒／ページ） |",
          "| --- | --- | ---: | " + " | ".join("---:" for _ in splits) + " | ---: | ---: | ---: |"]
    for t in ORDER:
        s, sp = ol["scores"].get(t), ol["speed"].get(t, {})
        if s:
            m = s.get("mean_5_splits", s["mean_of_splits"])
            ci = s.get("ci95_5_splits_by_pdf", s["ci95"])
            L.append(f"| {CAT_JP[CAT[t]]} | {t} | {m}（{ci[0]}〜{ci[1]}） | " + " | ".join(str(s['by_split'].get(x, '')) for x in splits)
                     + f" | {s['mean_of_splits']} | {sp.get('errors', '')}／{sp.get('empty_outputs', '')} | {spd(ol, t)} |")
    L.append("")
    plain = [ol["speed"][t]["empty_outputs"] for t in ("pymupdf get_text", "pypdfium2", "pdftotext -layout") if ol["speed"].get(t, {}).get("empty_outputs") is not None]
    if plain:
        L.append(f"- 文字だけを出す道具でも空になったファイルは {min(plain)}個（文字データの無いページ）。それより多く空のときは、その道具が文字データのあるページも出さなかった")
    if ol.get("notes", {}).get("docread"):
        n = ol["notes"]["docread"]
        L.append(f"- docread は文字にできないページに注意書きを入れるので「空」に数えない。注意書きだけになった（文字を出せなかった）ファイルは {n['files_with_skipped_pages']}個、段組みを読み直したファイルは {n['files_with_repaired_columns']}個")
    if "docling" in ol["scores"]:
        L.append("- docling は画像のページに画像の印を出すので「空」に数えない。文字を出せなかったファイルの数はこの表の値より多い")
    if "docling+OCR" in ol["scores"]:
        L.append("- docling+OCR の OCR エンジンは docling が自動で選ぶ（記録は env.json に両方の版。12-21 の実行の表示では RapidOCR）")
    L.append("")

if syn:
    res = syn["results"]
    by = {(r["tool"], r.get("file")): r for r in res}
    files = ["jp_tables_fixedpitch.pdf", "jp_tables_proportional.pdf", "big_en_50p.pdf"]
    L += ["## 合成の見本（狙った弱点）", "", f"- 1回空回ししてから {syn['runs']}回測った中央値（ミリ秒）",
          "- 画像ページ入りの見本は、文字のページに短い行が2つしかなく、opendataloader-pdf は既定でそれをヘッダーとして消す（スキャンで失敗したのではない）",
          "- kreuzberg は既定の Markdown 出力では表を文に崩す（数値は全部出ている）", "",
          "| 種類 | 道具 | 日本語5p 表（等幅） | 同（P） | 英語50p 80MB | 表19行が表の形で一致（等幅／P） | 画像ページ入り | 2段組み 2mm | 3段組み 2mm |",
          "| --- | --- | ---: | ---: | ---: | --- | --- | --- | --- |"]
    for t in ORDER:
        if (t, files[0]) not in by:
            continue
        a, b, big = (by[(t, f)] for f in files)
        m, g, th = by[(t, "jp_mixed_scan.pdf")], by[(t, "gap_2mm.pdf")], by[(t, "three_2mm.pdf")]
        mixed = f"止まる（{m['status']}）" if m["status"] != "ok" else f"文字ページの本文 {m['pages_with_text']}/3"
        col = lambda r: ("分かれたまま" if r.get("columns_intact") else "混ざる") if r["status"] == "ok" else r["status"]
        ms = lambda r: r.get("ms_median", r["status"])
        L.append(f"| {CAT_JP[CAT[t]]} | {t} | {ms(a)} | {ms(b)} | {ms(big)} | {a.get('table_rows_exact')}／{b.get('table_rows_exact')} | {mixed} | {col(g)} | {col(th)} |")
    L.append("")

open(os.path.join(d, "report.md"), "w").write("\n".join(L) + "\n")
print(os.path.join(d, "report.md"))
