#!/usr/bin/env python3
"""日本語の実物の PDF で比べる: 総務省統計局『日本の統計』の章ごとの PDF と、同じ表の Excel（正解）。

  python3 jp_stat.py WORK_DIR OUT_JSON [--chapters 02,03] [--local DIR]

- 取るもの: https://www.stat.go.jp/data/nenkan/{ED}nenkan/ の章の PDF（pdf/NN.pdf）と、章のページに並ぶ表の Excel。
  各ファイルの SHA256 を結果に残す（統計局がファイルを差し替えたら分かる）。利用は政府標準利用規約（第2.0版）
- 正解: Excel の数値のセル。表示の小数の桁は Excel の表示形式に合わせる。3桁以上の数字だけを使う（1桁・2桁は偶然一致が多い）。
  行のつながりは、Excel で隣り合う列の2つがともに3桁以上のときだけ数える
- 採点（章ごとに、出力の中の数字の並びと比べる。カンマは外し、△・▲・－ の負の印は見ない）
  1. 数値の再現率: 正解の数値が出力に出た割合（同じ値は出た回数まで）
  2. 行のつながり: 正解の同じ行で隣り合う2つの数値が、出力でも隣り合って出た割合（列が混ざると落ちる）
  3. 表の形: 2 のうち、Markdown の表の同じ行（| で始まる行）の中で隣り合った割合
- 正解の上限の確認: どの道具でも数値の再現率が 50% 未満の表は「PDF と Excel の中身がずれる表」として集計から外し、数を残す
- 速さ: 章の PDF を1回ずつ変換した合計時間を総ページ数で割る
"""
import argparse, random, collections, glob, hashlib, json, os, re, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import tools as T
import speed as SP

ED = os.environ.get("JPSTAT_EDITION", "76")  # 日本の統計2026
BASE = f"https://www.stat.go.jp/data/nenkan/{ED}nenkan/"
NUM = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


def get(url, dst):
    if not os.path.exists(dst):
        req = urllib.request.Request(url, headers={"User-Agent": "docread-bench"})
        with urllib.request.urlopen(req, timeout=60) as r, open(dst, "wb") as f:
            f.write(r.read())
        time.sleep(0.3)  # 相手のサーバーに優しく
    return dst


def fetch(work, chapters):
    os.makedirs(work, exist_ok=True)
    out = {}
    for ch in chapters:
        d = os.path.join(work, ch); os.makedirs(d, exist_ok=True)
        html = open(get(BASE + f"{ch}.html", os.path.join(d, "index.html")), encoding="utf-8", errors="replace").read()
        xs = sorted(set(re.findall(r'href="[^"]*?(zuhyou/[^"/]+\.xlsx)"', html)))
        pdf = get(BASE + f"pdf/{ch}.pdf", os.path.join(d, f"{ch}.pdf"))
        out[ch] = {"pdf": pdf, "xlsx": [get(BASE + x, os.path.join(d, os.path.basename(x))) for x in xs]}
    return out


def decimals(fmt):
    sec = (fmt or "General").split(";")[0]
    m = re.search(r"0\.(0+)", sec)
    return len(m.group(1)) if m else 0, "%" in sec


def truth_rows(xlsx):
    import openpyxl
    wb = openpyxl.load_workbook(xlsx, data_only=True)
    rows = []
    for ws in wb.worksheets:
        for r in ws.iter_rows():
            vals = []
            for c in r:
                v = c.value
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    continue
                d, pct = decimals(c.number_format)
                if pct:
                    v *= 100
                s = f"{abs(v):.{d}f}" if (d or isinstance(v, float)) else str(abs(int(v)))
                if not d and isinstance(v, float) and float(v).is_integer():
                    s = str(abs(int(v)))
                vals.append(s if len(s.replace(".", "")) >= 3 else None)  # 短い数は対にしない（間に挟まると隣でなくなる）
            if any(vals):
                rows.append(vals)
    return rows


def tokens(text):
    return [m.group(0).replace(",", "") for m in NUM.finditer(text)]


def score(text, rows):
    toks = tokens(text)
    have = collections.Counter(toks)
    need = collections.Counter(v for r in rows for v in r if v)
    found = sum(min(n, have[v]) for v, n in need.items())
    pairs = set(zip(toks, toks[1:]))
    tpairs = set()
    for line in text.splitlines():
        if line.lstrip().startswith("|"):
            tt = tokens(line)
            tpairs |= set(zip(tt, tt[1:]))
    gp = [(a, b) for r in rows for a, b in zip(r, r[1:]) if a and b]
    return {"values": sum(need.values()), "found": found, "pairs": len(gp),
            "pairs_adjacent": sum(p in pairs for p in gp), "pairs_in_md_row": sum(p in tpairs for p in gp)}


def sha256(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work"); ap.add_argument("out")
    ap.add_argument("--chapters", default=",".join(f"{i:02d}" for i in range(1, 31)))
    ap.add_argument("--local", help="章ごとのフォルダ（NN/NN.pdf と *.xlsx）を置いた場所（テスト用）")
    a = ap.parse_args()
    chs = a.chapters.split(",")
    if a.local:
        data = {ch: {"pdf": os.path.join(a.local, ch, f"{ch}.pdf"), "xlsx": sorted(glob.glob(os.path.join(a.local, ch, "*.xlsx")))} for ch in chs}
    else:
        data = fetch(os.path.join(a.work, "download"), chs)
    from pypdf import PdfReader
    pages = {ch: len(PdfReader(d["pdf"]).pages) for ch, d in data.items()}
    truth = {ch: {os.path.basename(x): truth_rows(x) for x in d["xlsx"]} for ch, d in data.items()}

    per = {}  # 道具 -> 章 -> 表 -> 点
    speed = {}
    for name, fn, pkg, kind, cat in T.selected():
        v = T.version(name, pkg)
        if v is None:
            speed[name] = {"status": "未導入"}
            continue
        try:
            fn(data[chs[0]]["pdf"])  # 空回し
        except Exception:
            pass
        total, errs, per[name] = 0.0, [], {}
        for ch, d in data.items():
            t = time.perf_counter()
            try:
                text = fn(d["pdf"]) or ""
            except Exception as e:
                text = ""; errs.append(f"{ch}: {type(e).__name__}: {str(e)[:100]}")
            total += time.perf_counter() - t
            per[name][ch] = {x: score(text, rows) for x, rows in truth[ch].items() if rows}
        n = sum(pages.values())
        speed[name] = {"status": "ok", "version": v, "kind": kind, "category": cat, "pages": n,
                       "total_s": round(total, 2), "ms_per_page": round(total * 1000 / n, 1), "errors": errs}
        print(name, speed[name]["ms_per_page"], file=sys.stderr)

    # 正解の上限の確認: どの道具でも 50% 未満の表は外す
    ok_tools = [t for t in per]
    excluded = []
    for ch in data:
        for x in truth[ch]:
            if not truth[ch][x]:
                continue
            best = max((per[t][ch][x]["found"] / per[t][ch][x]["values"]) for t in ok_tools) if ok_tools else 0
            if best < 0.5:
                excluded.append(f"{ch}/{x}")
    summary = {}
    for t in ok_tools:
        agg = collections.Counter()
        for ch in data:
            for x, s in per[t][ch].items():
                if f"{ch}/{x}" not in excluded:
                    agg.update(s)
        pct = lambda a, b: round(100 * a / b, 1) if b else None
        # 95%区間: 表を単位に引き直す（種を固定）
        items = [s for ch in data for x, s in per[t][ch].items() if f"{ch}/{x}" not in excluded]
        rng = random.Random(0)
        boot = {"value_recall": [], "row_adjacency": [], "md_table_rows": []}
        for _ in range(1000):
            b = collections.Counter()
            for _ in items:
                b.update(rng.choice(items))
            boot["value_recall"].append(pct(b["found"], b["values"]))
            boot["row_adjacency"].append(pct(b["pairs_adjacent"], b["pairs"]))
            boot["md_table_rows"].append(pct(b["pairs_in_md_row"], b["pairs"]))
        ci = {}
        for k, v in boot.items():
            v = sorted(x for x in v if x is not None)
            if len(v) >= 900:
                ci[k] = [v[int(0.025 * len(v))], v[int(0.975 * len(v)) - 1]]
        summary[t] = {"value_recall": pct(agg["found"], agg["values"]),
                      "row_adjacency": pct(agg["pairs_adjacent"], agg["pairs"]),
                      # 表の形: 隣り合う数値の組「全部」のうち、Markdown の表の同じ行に入った割合（分母は row_adjacency と同じ）
                      "md_table_rows": pct(agg["pairs_in_md_row"], agg["pairs"]), "ci95": ci, **agg}
        print(t, summary[t]["value_recall"], summary[t]["row_adjacency"], summary[t]["md_table_rows"], file=sys.stderr)

    # 速さ: 決まった章で何回か、順番をずらして測る
    sample = SP.pick(list(data), int(os.environ.get("BENCH_SPEED_SAMPLE_JP", "5")))
    timing = SP.measure([(n, f) for n, f, *_ in T.selected() if speed.get(n, {}).get("status") == "ok"],
                        [data[ch]["pdf"] for ch in sample], {data[ch]["pdf"]: pages[ch] for ch in sample})

    json.dump({"dataset": {"source": BASE, "edition": ED, "chapters": chs, "pdf_pages": pages,
                           "xlsx_files": sum(len(d["xlsx"]) for d in data.values()),
                           "tables": sum(1 for ch in truth for x in truth[ch] if truth[ch][x]),
                           "tables_excluded": excluded, "terms": "政府標準利用規約（第2.0版）",
                           "sha256": {os.path.relpath(p, a.work if not a.local else a.local): sha256(p)
                                      for d in data.values() for p in [d["pdf"], *d["xlsx"]]}},
               "speed": speed, "timing": {"sample_chapters": sample, "results": timing},
               "summary": summary, "per_table": per},
              open(a.out, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
