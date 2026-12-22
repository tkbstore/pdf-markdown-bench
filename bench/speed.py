"""速さを、決まった見本で何回か測る（正確さを測る全件の1回とは別）。

- 見本: 乱数の種を固定して選ぶ（BENCH_SPEED_SAMPLE 件、既定は呼び出し側が決める）
- 回数: BENCH_SPEED_PASSES（既定 3）。回ごとに道具の順番を混ぜる（同じ並びだと温まり方の偏りが残る）
- 1回目の前に、道具ごとに見本の1件目で空回しする
- 結果: 1ページあたりのミリ秒の中央値と、最小・最大
"""
import os, random, statistics, time


def pick(files, n, seed=0):
    files = sorted(files)
    if n >= len(files):
        return files
    return sorted(random.Random(seed).sample(files, n))


def measure(tools, files, pages_of, passes=None):
    """tools: [(名前, 関数)]、files: パスのリスト、pages_of: パス → ページ数"""
    passes = passes or int(os.environ.get("BENCH_SPEED_PASSES", "3"))
    pages = sum(pages_of[f] for f in files)
    for _name, fn in tools:
        try:
            fn(files[0])
        except Exception:
            pass
    per = {name: [] for name, _ in tools}
    rng = random.Random(1)
    for i in range(passes):
        order = list(tools)
        rng.shuffle(order)  # 回ごとに順番を混ぜる（種は固定）
        for name, fn in order:
            t = time.perf_counter()
            for f in files:
                try:
                    fn(f)
                except Exception:
                    pass
            per[name].append((time.perf_counter() - t) * 1000 / pages)
    return {name: {"ms_per_page_median": round(statistics.median(v), 1),
                   "ms_per_page_min": round(min(v), 1), "ms_per_page_max": round(max(v), 1),
                   "passes": len(v), "files": len(files), "pages": pages}
            for name, v in per.items()}
