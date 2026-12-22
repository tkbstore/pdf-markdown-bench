#!/usr/bin/env python3
"""公開ベンチ olmOCR-bench（Allen AI、ODC-BY）で道具を比べる。英語の実物の PDF 1ページずつ。

  python3 olmocr_bench.py WORK_DIR OUT_JSON [--local DIR]

- 取るもの: 数式以外の5種（multi_column 読む順、table_tests 表、headers_footers ヘッダー・フッターを入れない、
  long_tiny_text 小さい文字、old_scans 古いスキャン）。数式の2種は数式を LaTeX で出す道具向けなので外す
- 版を固定: 環境変数 OLMOCR_BENCH_REV（既定は下の REV）。取れた版の番号と各 PDF の SHA256 を結果に残す
- 採点: olmocr パッケージの公式の採点コード（olmocr.bench）をそのまま呼ぶ。合格率は種類ごとの平均と、
  公式と同じ「種類ごとの合格率の平均」（baseline を含む）。数式を外しているので公式の総合点とは比べられない
- 速さ: 道具ごとに全 PDF を1回ずつ変換した合計時間（1回目の空回しは別の1枚で済ませる）
"""
import argparse, glob, hashlib, json, os, random, shutil, sys, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import tools as T
import speed as SP

REPO = "allenai/olmOCR-bench"
REV = os.environ.get("OLMOCR_BENCH_REV", "eaa828947384ffce68f08c223a0f5f4e2f2df624")
SPLITS = ["multi_column", "table_tests", "headers_footers", "long_tiny_text", "old_scans"]


def pdfs_of(jsonl):
    """jsonl の各テストが指す PDF（pdfs/ からの相対パス。例 tables/xxx.pdf）。フォルダ名は種類名と同じとは限らない"""
    return {json.loads(l)["pdf"] for l in open(jsonl, encoding="utf-8") if l.strip()}


def fetch(dst):
    from huggingface_hub import snapshot_download, HfApi
    rev = REV
    try:
        sha = HfApi().dataset_info(REPO, revision=rev).sha
    except Exception as e:  # 固定した版が取れないときは最新を使い、その版の番号を残す
        print(f"版 {rev} が取れないので main を使います: {e}", file=sys.stderr)
        rev = "main"
        sha = HfApi().dataset_info(REPO, revision=rev).sha
    # 1. 問題（jsonl）だけ取り、2. そこに書かれた PDF のフォルダだけ取る
    path = snapshot_download(REPO, repo_type="dataset", revision=sha, local_dir=dst,
                             allow_patterns=[f"bench_data/{s}.jsonl" for s in SPLITS])
    src = os.path.join(path, "bench_data")
    dirs = {os.path.dirname(p) for s in SPLITS if os.path.exists(os.path.join(src, f"{s}.jsonl"))
            for p in pdfs_of(os.path.join(src, f"{s}.jsonl"))}
    snapshot_download(REPO, repo_type="dataset", revision=sha, local_dir=dst,
                      allow_patterns=[f"bench_data/pdfs/{d}/*" for d in sorted(dirs)])
    return src, sha


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work"); ap.add_argument("out")
    ap.add_argument("--local", help="取ってある bench_data のフォルダ（テスト用）")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    if a.local:
        src, rev = a.local, "local"
    else:
        src, rev = fetch(os.path.join(a.work, "download"))
    ev = os.path.join(a.work, "eval")
    shutil.rmtree(ev, ignore_errors=True)
    os.makedirs(os.path.join(ev, "pdfs"))
    missing, splits_missing = [], []
    for s in SPLITS:
        j = os.path.join(src, f"{s}.jsonl")
        if not os.path.exists(j):  # 種類ごと無いときは結果に残して続ける
            splits_missing.append(s)
            print(f"olmOCR-bench に {s}.jsonl がありません", file=sys.stderr)
            continue
        shutil.copy(j, ev)
        for p in pdfs_of(j):
            if not os.path.exists(os.path.join(src, "pdfs", p)):
                missing.append(p)
                continue
            os.makedirs(os.path.join(ev, "pdfs", os.path.dirname(p)), exist_ok=True)
            shutil.copy(os.path.join(src, "pdfs", p), os.path.join(ev, "pdfs", p))
    if missing:  # 欠けたまま採点すると合格率がずれるので止める
        sys.exit(f"olmOCR-bench のファイルが {len(missing)} 個足りません（例: {missing[:3]}）")
    pdfs = sorted(os.path.relpath(p, os.path.join(ev, "pdfs")) for p in glob.glob(os.path.join(ev, "pdfs", "**", "*.pdf"), recursive=True))
    manifest = {p: sha256(os.path.join(ev, "pdfs", p)) for p in pdfs}
    from pypdf import PdfReader
    npages = {p: len(PdfReader(os.path.join(ev, "pdfs", p)).pages) for p in pdfs}

    speed, errors, notes = {}, {}, {}
    for name, fn, pkg, kind, cat in T.selected():
        v = T.version(name, pkg)
        if v is None:
            speed[name] = {"status": "未導入"}
            continue
        cand = os.path.join(ev, name.replace(" ", "_"))
        try:
            fn(os.path.join(ev, "pdfs", pdfs[0]))  # 空回し
        except Exception:
            pass
        total, errs, empty, note = 0.0, [], 0, {"skipped": 0, "repaired": 0}
        for p in pdfs:
            T.LAST.clear()
            t = time.perf_counter()
            try:
                md = fn(os.path.join(ev, "pdfs", p)) or ""
            except Exception as e:
                md = ""
                errs.append(f"{p}: {type(e).__name__}: {str(e)[:100]}")
            total += time.perf_counter() - t
            # 前後の空白を落とす。採点コードは空白だけの出力を「文字が全部ある」と数えてしまうため
            # （pdftotext は画像だけのページで改ページ記号だけを出す）
            md = md.strip()
            empty += not md
            note["skipped"] += bool(T.LAST.get("skipped"))
            if T.LAST.get("skipped"):
                note.setdefault("skipped_files", []).append(p)
            note["repaired"] += bool(T.LAST.get("repaired"))
            base = os.path.splitext(p)[0]
            os.makedirs(os.path.join(cand, os.path.dirname(base)), exist_ok=True)
            for pg in range(1, npages[p] + 1):  # 1ページずつの PDF。複数ページなら全文を各ページに置く
                open(os.path.join(cand, f"{base}_pg{pg}_repeat1.md"), "w", encoding="utf-8").write(md)
        pages = sum(npages.values())
        speed[name] = {"status": "ok", "version": v, "kind": kind, "category": cat, "pages": pages,
                       "total_s": round(total, 2), "ms_per_page": round(total * 1000 / pages, 1),
                       "errors": len(errs), "empty_outputs": empty}
        errors[name] = errs
        if name == "docread":
            notes[name] = {"files_with_skipped_pages": note["skipped"], "files_with_repaired_columns": note["repaired"],
                           "skipped_files": note.get("skipped_files", [])}
        print(name, speed[name], file=sys.stderr)

    # 速さ: 見本で何回か、順番をずらして測る
    ok_tools = [(n, f) for n, f, *_ in T.selected() if speed.get(n, {}).get("status") == "ok"]
    sample = SP.pick(pdfs, int(os.environ.get("BENCH_SPEED_SAMPLE", "100")))
    timing = SP.measure(ok_tools, [os.path.join(ev, "pdfs", p) for p in sample],
                        {os.path.join(ev, "pdfs", p): npages[p] for p in sample})

    # 公式の採点コード
    from olmocr.bench.tests import load_tests, BaselineTest
    from olmocr.bench.benchmark import evaluate_candidate
    from olmocr.bench.utils import calculate_bootstrap_ci
    tests, group = [], {}
    for s in SPLITS:
        jf = os.path.join(ev, f"{s}.jsonl")
        if os.path.exists(jf):
            for t in load_tests(jf):
                tests.append(t); group[t.id] = s
    for p in pdfs:
        if not any(t.type == "baseline" and t.pdf == p for t in tests):
            t = BaselineTest(id=f"{p}_baseline", pdf=p, page=1, type="baseline")
            tests.append(t); group[t.id] = "baseline"
    scores = {}
    for name in speed:
        if speed[name]["status"] != "ok":
            continue
        cand = os.path.join(ev, name.replace(" ", "_"))
        _, _, cerr, _, _, _, res = evaluate_candidate(cand, tests, pdfs)
        passed = {}
        for p, pages in res.items():
            for pg, lst in pages.items():
                for t, ok, _ in lst:
                    passed[t.id] = ok
        by = {}
        for t in tests:
            g = by.setdefault(group[t.id], [])
            g.append(1.0 if passed.get(t.id) else 0.0)
        rates = {g: round(100 * sum(v) / len(v), 1) for g, v in by.items()}
        flat, sizes = [], []
        for g, v in by.items():
            flat += v; sizes.append(len(v))
        random.seed(0); np.random.seed(0)  # 区間を作り直せるよう種を固定
        ci = calculate_bootstrap_ci(flat, n_bootstrap=1000, ci_level=0.95, splits=sizes)
        main = [r for g, r in rates.items() if g != "baseline"]
        # 5種の平均の区間: 同じ PDF のテストはまとめて引き直す（テストは PDF ごとに似るので、1つずつ引くと区間が狭すぎる）
        rng = random.Random(0)
        per_pdf = {}
        for t in tests:
            if group[t.id] != "baseline":
                per_pdf.setdefault(group[t.id], {}).setdefault(t.pdf, []).append(1.0 if passed.get(t.id) else 0.0)
        boots = []
        for _ in range(1000):
            ms = []
            for g, d in per_pdf.items():
                keys = list(d)
                vals = [x for k in (rng.choice(keys) for _ in keys) for x in d[k]]
                ms.append(sum(vals) / len(vals))
            boots.append(100 * sum(ms) / len(ms))
        boots.sort()
        scores[name] = {"passed": {tid: int(ok) for tid, ok in sorted(passed.items())},  # 区間や差の検定を後から作り直せるよう1問ずつ残す
                        "by_split": rates, "n_tests": {g: len(v) for g, v in by.items()},
                        # 主に使う平均: 5種の平均（基本＝baseline を含めない。baseline は日本語の文字や画像の印で結果が変わるため）
                        "mean_5_splits": round(sum(main) / len(main), 1),
                        "ci95_5_splits_by_pdf": [round(boots[24], 1), round(boots[974], 1)],
                        # 公式と同じ数え方（baseline を含む）
                        "mean_of_splits": round(sum(rates.values()) / len(rates), 1),
                        "ci95": [round(100 * ci[0], 1), round(100 * ci[1], 1)], "candidate_errors": cerr[:5]}
        print(name, scores[name]["mean_of_splits"], file=sys.stderr)

    import importlib.metadata as md
    json.dump({"dataset": {"repo": REPO, "revision": rev, "splits": [s for s in SPLITS if s not in splits_missing], "splits_missing": splits_missing, "pdfs": len(pdfs),
                           "pages": sum(npages.values()), "license": "ODC-BY-1.0", "sha256": manifest},
               "scorer": {"package": "olmocr", "version": md.version("olmocr")},
               "speed": speed, "timing": {"sample": sample, "results": timing}, "scores": scores,
               "errors": errors, "notes": notes},
              open(a.out, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
