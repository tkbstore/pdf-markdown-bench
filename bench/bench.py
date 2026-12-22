#!/usr/bin/env python3
"""合成の見本で、狙った弱点（表・画像ページ・狭い段組み）と速さを比べる。

  python3 bench/bench.py OUT_JSON      （ふつうは run_all.sh から呼ぶ）

1. 見本: samples/ の小さい PDF（tests/make_samples.py で作ったもの。SHA256SUMS で中身を確かめる）と、
   tests/make_big.py が固定の乱数で作る英語50ページ・約80MB（フォントは DOCREAD_FONT_PROP）
2. 道具ごとに 1回空回ししてから N 回測り、中央値（ミリ秒）を出す
3. 中身を確かめる: 表19行が1行まるごと Markdown の表に出たか、表のセルの文字が出たか、
   画像ページ入りで止まらないか、狭い2段組み・3段組みで列が混ざらないか
入っていない道具は「未導入」として飛ばす。顧客データは使わない。
"""
import datetime, json, os, platform, re, shutil, statistics, subprocess, sys, tempfile, time
from importlib import metadata

import hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(HERE, "..", "tests")
SAMPLES = os.path.join(HERE, "samples")
sys.path.insert(0, HERE)
OUT = sys.argv[1]
N = int(os.environ.get("BENCH_N", "5"))

LEFT = "【左列】" + "左の列には市場の動向を書きます。外食産業の客数は回復し、予約の電子化が進んでいます。" * 9
RIGHT = "【右列】" + "右の列には当社の施策を書きます。代理店との提携を広げ、地方の店舗にも導入を進めます。" * 9
norm = lambda s: re.sub(r"\s+", "", s)


import tools as T


# ---------------------------------------------------------------- 計測
def run(fn, path):
    try:
        fn(path)  # 空回し（読み込みやキャッシュを済ませる）
    except Exception as e:
        return {"status": type(e).__name__, "detail": str(e)[:120]}
    ts, out = [], None
    for _ in range(N):
        t = time.perf_counter()
        out = fn(path)
        ts.append((time.perf_counter() - t) * 1000)
    return {"status": "ok", "ms_median": round(statistics.median(ts), 1), "ms_all": [round(x, 1) for x in ts], "out": out}


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    for line in open(os.path.join(SAMPLES, "SHA256SUMS")):
        want, f = line.split()
        if sha256(os.path.join(SAMPLES, f)) != want:
            sys.exit(f"samples/{f} の中身が SHA256SUMS と違います")
    work = tempfile.mkdtemp(prefix="docread-bench-", dir=os.environ.get("BENCH_TMP"))
    try:
        _run(work)
    finally:
        shutil.rmtree(work, ignore_errors=True)   # 約80MBの速さ用PDFを残さない


def _run(work):
    subprocess.run([sys.executable, os.path.join(TESTS, "make_big.py"), work], check=True, stdout=subprocess.DEVNULL)
    truth = json.load(open(os.path.join(SAMPLES, "truth_tables.json")))
    rows = [tuple(r) for t in truth for r in t[1:]]
    cells = [c for r in rows for c in r]

    def table_rows(md):
        got = {tuple(c.strip() for c in l.strip().strip("|").split("|")) for l in md.splitlines() if l.strip().startswith("|")}
        return sum(r in got for r in rows)

    files = [
        ("jp_tables_fixedpitch.pdf", "日本語5ページ・表3つ19行（IPAゴシック）"),
        ("jp_tables_proportional.pdf", "同（IPA Pゴシック）"),
        ("big_en_50p.pdf", "英語50ページ・表と図入り・約80MB"),
        ("jp_mixed_scan.pdf", "日本語4ページ、うち p.3 が画像だけ"),
        ("gap_2mm.pdf", "日本語2段組み、列の間 2mm"),
        ("three_2mm.pdf", "日本語3段組み、列の間 2mm"),
    ]
    where = lambda f: os.path.join(work if f.startswith("big") else SAMPLES, f)
    inputs = {f: sha256(where(f)) for f, _ in files}
    results = []
    for name, fn, pkg, kind, cat in T.selected():
        v = T.version(name, pkg)
        if v is None:
            results.append({"tool": name, "status": "未導入"})
            continue
        for f, label in files:
            path = where(f)
            r = run(fn, path)
            out = r.pop("out", None)
            rec = {"tool": name, "version": v, "output": kind, "category": cat, "file": f, "label": label, **r}
            if out is not None:
                n = norm(out)
                if "tables" in f:
                    rec["table_rows_exact"] = f"{table_rows(out)}/{len(rows)}"
                    rec["table_cells_found"] = f"{sum(c in out for c in cells)}/{len(cells)}"
                if f == "jp_mixed_scan.pdf":
                    # 文字のある3ページの本文（同じ文）が何回出たか。各ページ先頭の「Nページ目」の行は、
                    # ページの上端の行をヘッダーとして消す道具があるので数えない
                    rec["pages_with_text"] = min(3, n.count("売上合計は4,567,890円でした"))
                if f == "gap_2mm.pdf":
                    rec["columns_intact"] = norm(LEFT) in n and norm(RIGHT) in n
                if f == "three_2mm.pdf":
                    rec["columns_intact"] = all(norm(x) in n for x in [
                        "【一列目】" + "一列目には市場の動向を書きます。外食の客数は回復しました。" * 8,
                        "【二列目】" + "二列目には当社の施策を書きます。代理店との提携を広げます。" * 8,
                        "【三列目】" + "三列目には来期の課題を書きます。採用と教育に力を入れます。" * 8])
            results.append(rec)
            print(name, f, rec.get("ms_median", rec["status"]), file=sys.stderr)
    json.dump({"runs": N, "inputs_sha256": inputs, "results": results}, open(OUT, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
