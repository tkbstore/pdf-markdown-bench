#!/usr/bin/env python3
"""docread: PDF・Word・Excel・パワポなどを手元だけで Markdown にする「つなぎ」。

anydoc (firecrawl/anydoc, MIT) で変換し、PDF は pdf-inspector (firecrawl/pdf-inspector, MIT)
で事前に調べて、anydoc だけでは困る次の2つを処理する。

1. 文字データのない画像ページ: anydoc は1枚でもあると全体を変換しない。
   → 画像ページを飛ばして残りのページを変換し、画像ページは番号と画像ファイルの場所を警告に出す。
2. 狭い段組み: 左右の列の行が同じ高さに並ぶと、anydoc が左右の行を横につなげることがある。
   → 文字の位置から列の境目を見つけ、anydoc の出力で実際に左右がつながったページだけ、
     列ごとに切り出し直す。

ファイルは外へ送らない。anydoc の ocr="hosted"（Firecrawl へ送る）は使わない。

使い方:
  docread FILE [FILE ...] [--pages 3-7,10] [-o out.md] [--images-dir DIR] [--json] [--keep-spaces]
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tempfile
import time
from dataclasses import dataclass, field

__version__ = "0.1.1"

try:
    import anydoc
except ImportError:  # pragma: no cover
    sys.exit("anydoc がありません: pip install firecrawl-anydoc pdf-inspector pypdf")

TEXT_EXT = {".txt", ".md", ".markdown", ".json", ".yaml", ".yml", ".tsv", ".log"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic"}

# CJK 文字（かな・漢字・全角記号・全角英数）
_CJK = r"　-ヿ㐀-䶿一-鿿豈-﫿＀-￯"


@dataclass
class Result:
    path: str
    kind: str
    markdown: str = ""
    pages: int | None = None
    warnings: list[str] = field(default_factory=list)
    skipped_pages: list[int] = field(default_factory=list)
    repaired_column_pages: list[int] = field(default_factory=list)
    ms: float = 0.0
    _joins: list = field(default_factory=list, repr=False)


# ---------------------------------------------------------------- 共通の後処理

def line_break_joins(items) -> list[tuple[str, str]]:
    """PDF の文字位置から「ある行の末尾」と「次の行の頭」の組を集める（どちらも日本語のときだけ）。"""
    pairs = []
    rows = sorted((t for t in items if t.item_type == "text" and t.text.strip()), key=lambda t: (t.page, -round(t.y), t.x))
    for a, b in zip(rows, rows[1:]):
        if a.page != b.page or round(a.y) == round(b.y):
            continue
        ta, tb = a.text.rstrip(), b.text.lstrip()
        if ta and tb and re.match(rf"[{_CJK}]", ta[-1]) and re.match(rf"[{_CJK}]", tb[0]):
            pairs.append((ta[-6:], tb[:6]))
    return pairs


def join_cjk_line_breaks(md: str, pairs: list[tuple[str, str]]) -> tuple[str, int]:
    """PDF の改行位置で日本語の間に入った半角スペースだけを消す。

    消すのは「行末 + 半角スペース + 次の行頭」がそのまま出力に現れた所だけ。
    「氏名 山田 太郎」のように元から空いているスペースは残る。
    """
    n = 0
    for tail, head in dict.fromkeys(pairs):
        pat = tail + " " + head
        if pat in md:
            n += md.count(pat)
            md = md.replace(pat, tail + head)
    return md, n


def unwrap(text: str) -> str:
    """列ごとに読み直した文の、行末の改行をつなぐ（日本語どうしは詰め、それ以外は半角スペース）。"""
    paras = re.split(r"\n\s*\n", text.strip())
    out = []
    for p in paras:
        p = re.sub(rf"(?<=[{_CJK}])\n(?=[{_CJK}])", "", p)
        out.append(re.sub(r"\s*\n\s*", " ", p))
    return "\n\n".join(out)


def parse_pages(spec: str, total: int) -> list[int]:
    """'3-5,9' → [3,4,5,9]（1始まり）。"""
    pages: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            lo, hi = int(a or 1), int(b or total)
            if lo > hi:
                raise ValueError(f"ページ指定 {part} は逆向きです（{hi}-{lo} のように小さい方から）")
            pages.extend(range(lo, hi + 1))
        else:
            pages.append(int(part))
    bad = [p for p in pages if p < 1 or p > total]
    if bad:
        raise ValueError(f"ページ {bad} はありません（全 {total} ページ）")
    return sorted(dict.fromkeys(pages))


# ---------------------------------------------------------------- PDF: 段組みの検出

def find_gutters(items, page_w: float | None = None):
    """1ページ分の文字位置から、列の境目（x の範囲）と列が並ぶ行の組を返す。

    行（同じ高さ）ごとに、幅の広い文字列どうしのすき間を集め、同じ位置に5行以上
    すき間があれば列の境目とみなす。表のセルは短いので数えない。
    """
    lines: dict[int, list] = {}
    if page_w is None:  # ページ幅が分からないときは文字の広がりで代用する
        xs = [it.x for it in items if it.item_type == "text"] or [0]
        xe = [it.x + it.width for it in items if it.item_type == "text"] or [1]
        page_w = max(xe) - min(xs)
    for it in items:
        if it.item_type != "text" or not it.text.strip() or abs(it.rotation) > 1:
            continue
        lines.setdefault(round(it.y), []).append(it)
    min_w = page_w * 0.18
    gaps = []  # (center, start, end, y, left_text, right_text)
    for y, row in lines.items():
        row.sort(key=lambda t: t.x)
        for a, b in zip(row, row[1:]):
            g0, g1 = a.x + a.width, b.x
            if g1 - g0 < -1 or a.width < min_w or b.width < min_w:
                continue
            gaps.append(((g0 + g1) / 2, g0, g1, y, a.text, b.text))
    gaps.sort()
    clusters, cur = [], []
    for g in gaps:
        if cur and g[0] - cur[-1][0] > 6:
            clusters.append(cur)
            cur = []
        cur.append(g)
    if cur:
        clusters.append(cur)
    return [c for c in clusters if len(c) >= 5]


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s)


def columns_mixed(md: str, clusters) -> bool:
    """anydoc の出力で、左の列の行の直後に右の列の行が来ている（横につながった）かを見る。

    そのままつながる場合と、表の形（| で区切った行）に並べられる場合の両方を見る。
    3段組みのように境目が2つ以上あるときは、どれか1つでつながっていれば混ざりとみなす。
    """
    flat = _norm(md)
    for cluster in clusters:
        hits = 0
        for _, _, _, _, left, right in cluster:
            l, r = _norm(left), _norm(right)
            if len(l) >= 4 and len(r) >= 4 and ((l[-8:] + r[:8]) in flat or (l[-8:] + "|" + r[:8]) in flat):
                hits += 1
        if hits >= 2:
            return True
    return False


def _gutter_x(cluster) -> float:
    return sorted(c[0] for c in cluster)[len(cluster) // 2]


def column_regions(clusters, page_w: float, page_h: float, items=None):
    """列の帯（上下）と各列の範囲を、pdf-inspector の座標（左上原点）で返す。

    境目が複数（3段組みなど）でも扱う。帯は「列が並ぶ行」から始め、どの境目も
    またがない行まで上下に広げる（段落の最後の短い行も列に含めるため）。
    """
    gxs = sorted(_gutter_x(c) for c in clusters)
    ys = [c[3] for cl in clusters for c in cl]
    hi, lo = max(ys), min(ys)
    if items:
        rows: dict[int, list] = {}
        for it in items:
            if it.item_type == "text" and it.text.strip():
                rows.setdefault(round(it.y), []).append(it)
        crosses = {y: any(t.x < gx - 1 and t.x + t.width > gx + 1 for t in r for gx in gxs) for y, r in rows.items()}
        order = sorted(rows)
        for y in [y for y in order if y < lo][::-1]:  # 下へ
            if crosses[y]:
                break
            lo = y
        for y in [y for y in order if y > hi]:  # 上へ
            if crosses[y]:
                break
            hi = y
    top = max(0.0, page_h - hi - 20)  # 左上原点に直す。行の高さぶん余白をとる
    bottom = min(page_h, page_h - lo + 8)
    regs = []
    if top > 1:
        regs.append([0, 0, page_w, top])
    edges = [0.0] + gxs + [page_w]
    for x0, x1 in zip(edges, edges[1:]):
        regs.append([x0, top, x1, bottom])
    if bottom < page_h - 1:
        regs.append([0, bottom, page_w, page_h])
    return regs, (lo, hi, gxs)


def crossing_lines(items, lo: float, hi: float, gxs: list[float]) -> int:
    """列の帯の中で、境目をまたいでいる（列どうしがすでに1つにつながった）文字列の数。"""
    return sum(
        1 for t in items
        if t.item_type == "text" and lo <= round(t.y) <= hi
        and any(t.x < gx - 1 and t.x + t.width > gx + 1 for gx in gxs)
    )


# ---------------------------------------------------------------- PDF 本体

def _subset_pdf(reader, pages_1idx: list[int]) -> bytes:
    import pypdf

    w = pypdf.PdfWriter()
    for p in pages_1idx:
        w.add_page(reader.pages[p - 1])
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def _save_page_images(reader, page: int, out_dir: str, stem: str, label: int) -> list[str]:
    """作業 PDF の page ページ目の画像を書き出す。ファイル名には元のページ番号 label を使う。"""
    saved = []
    try:
        imgs = reader.pages[page - 1].images
        for i, im in enumerate(imgs):
            ext = os.path.splitext(im.name)[1] or ".png"
            path = os.path.join(out_dir, f"{stem}_p{label}_{i + 1}{ext}")
            with open(path, "wb") as f:
                f.write(im.data)
            saved.append(path)
    except Exception:
        pass
    return saved


def convert_pdf(path: str, pages_spec: str | None, images_dir: str | None) -> Result:
    import pdf_inspector as pi

    res = Result(path=path, kind="pdf")
    _reader = {}

    def get_reader(p=None):
        # pypdf は読み込みに 0.1 秒ほどかかるので、ページを切り出すときだけ使う
        import pypdf

        key = p or path
        if key not in _reader:
            _reader[key] = pypdf.PdfReader(key)
        return _reader[key]

    tmp = None
    if pages_spec:
        r0 = get_reader()
        if r0.is_encrypted:
            raise anydoc.EncryptedError("パスワード付きの PDF です")
        total = len(r0.pages)
        wanted = parse_pages(pages_spec, total)
        tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
        tmp.write(_subset_pdf(r0, wanted))
        tmp.close()
        work_path = tmp.name
    else:
        work_path = path

    try:
        # 1) pdf-inspector で各ページを調べる
        info = pi.extract_pages_markdown(work_path)
        n = len(info.pages)
        if not pages_spec:
            total, wanted = n, list(range(1, n + 1))
        page_map = wanted  # 作業 PDF の i ページ目(1始まり) = 元の page_map[i-1] ページ
        res.pages = total
        reader = None
        ocr_pages = set(info.pages_needing_ocr)
        reasons = {r.page: r.reasons for r in info.ocr_reasons_by_page}

        # 2) まず anydoc で全体を変換
        whole = None
        suspect: set[int] = set()
        try:
            whole = anydoc.to_markdown(work_path)
        except anydoc.NeedsOcrError as e:
            ocr_pages |= set(e.pages)
        except anydoc.UnsupportedError:
            pass  # 全体では扱えない。下でページごとに試す
        if whole is not None:
            # anydoc が文字にできたページは捨てない。pdf-inspector だけが「画像かも」と見たページは警告だけにする
            suspect, ocr_pages = ocr_pages, set()

        # 3) 段組みの検出
        items = pi.extract_text_with_positions(work_path)
        res._joins = line_break_joins(items)
        by_page: dict[int, list] = {}
        for it in items:
            by_page.setdefault(it.page, []).append(it)
        col_info = {}
        for p in range(1, n + 1):
            if p in ocr_pages or p not in by_page or not find_gutters(by_page[p]):
                continue
            box = get_reader(work_path).pages[p - 1].mediabox
            pw, ph = float(box.width), float(box.height)
            clusters = find_gutters(by_page[p], pw)
            if clusters:
                col_info[p] = (clusters, pw, ph, by_page[p])

        unsupported: set[int] = set()

        def anydoc_pages(ps: list[int]) -> str:
            reader = get_reader(work_path)
            try:
                return anydoc.to_markdown_bytes(_subset_pdf(reader, ps), "pdf")
            except (anydoc.NeedsOcrError, anydoc.UnsupportedError):
                # pdf-inspector が見逃した画像ページか、anydoc が扱えないページ。1ページずつに落とす
                out = []
                for q in ps:
                    try:
                        out.append(anydoc.to_markdown_bytes(_subset_pdf(reader, [q]), "pdf"))
                    except anydoc.NeedsOcrError:
                        ocr_pages.add(q)
                        out.append(f"\n> [p.{page_map[q - 1]}: 文字データのないページ（空白か画像だけ）。文字にできませんでした]\n")
                    except anydoc.UnsupportedError:
                        unsupported.add(q)
                        out.append(f"\n> [p.{page_map[q - 1]}: 変換できない作りのページです。文字にできませんでした]\n")
                return "\n\n".join(out)

        # どのページが「つながった」か: 全体の出力があればそれで判定、なければページごと
        mixed_pages = []
        for p, (cl, pw, ph, _it) in col_info.items():
            md_p = whole if whole is not None else anydoc_pages([p])
            if columns_mixed(md_p, cl):
                mixed_pages.append(p)

        special = sorted(ocr_pages | set(mixed_pages))
        partly: list[int] = []
        if not special and whole is not None:
            md = whole
        else:
            # 4) 特別なページの前後で区切って変換し直す
            chunks, run = [], []
            for p in range(1, n + 1):
                if p not in special:
                    run.append(p)
                    continue
                if run:
                    chunks.append(anydoc_pages(run))
                    run = []
                orig = page_map[p - 1]
                if p in ocr_pages:
                    note = f"> [p.{orig}: 文字データのないページ（空白か画像だけ）。ここは文字にしていません"
                    if images_dir:
                        os.makedirs(images_dir, exist_ok=True)
                        stem = os.path.splitext(os.path.basename(path))[0]
                        saved = _save_page_images(get_reader(work_path), p, images_dir, stem, orig)
                        if saved:
                            note += "。画像: " + ", ".join(saved)
                    chunks.append(note + "]")
                else:
                    cl, pw, ph, its = col_info[p]
                    regs, (lo, hi, gxs) = column_regions(cl, pw, ph, its)
                    if crossing_lines(its, lo, hi, gxs):
                        partly.append(page_map[p - 1])
                    texts = pi.extract_text_in_regions(work_path, [(p - 1, regs)])[0].regions
                    body = "\n\n".join(unwrap(t.text) for t in texts if t.text.strip())
                    chunks.append(f"<!-- p.{orig}: 段組みを列ごとに読み直したページ（表や見出しの形は落ちます） -->\n\n{body}")
            if run:
                chunks.append(anydoc_pages(run))
            md = "\n\n".join(chunks)

        # 5) 警告
        res.skipped_pages = [page_map[p - 1] for p in sorted(ocr_pages)]
        res.repaired_column_pages = [page_map[p - 1] for p in sorted(mixed_pages)]
        if res.skipped_pages:
            why = sorted({r for p in ocr_pages for r in reasons.get(p, [])})
            res.warnings.append(
                f"p.{_fmt(res.skipped_pages)} は文字データがない（空白か画像だけ{': ' + ', '.join(why) if why else ''}）ので飛ばしました。"
                "中身が必要なら、そのページを画像として見てください"
                + ("（--images-dir で画像を書き出せます）" if not images_dir else "")
            )
        if unsupported:
            res.skipped_pages = sorted(set(res.skipped_pages) | {page_map[p - 1] for p in unsupported})
            res.warnings.append(f"p.{_fmt([page_map[p - 1] for p in sorted(unsupported)])} は変換できない作りのページでした。中身が必要なら、そのページを画像として見てください")
        suspect -= ocr_pages
        if suspect:
            res.warnings.append(
                f"p.{_fmt([page_map[p - 1] for p in sorted(suspect)])} は画像が大きく、画像の中の文字は読めていない可能性があります（文字データの部分は変換しました）"
            )
        if res.repaired_column_pages:
            res.warnings.append(
                f"p.{_fmt(res.repaired_column_pages)} は狭い段組みで列どうしが混ざっていたので、列ごとに読み直しました。"
                "このページの表や見出しの形は崩れている可能性があります"
            )
        if partly:
            res.warnings.append(
                f"p.{_fmt(partly)} は列の間がとても狭く、PDF の中で左右がすでに1行につながった行があります。"
                "その行は直せていないので、数字や文の確認が要るときは元のページを見てください"
            )
        if pages_spec:
            res.warnings.insert(0, f"全 {total} ページのうち p.{_fmt(wanted)} だけ変換しました")
        res.pages = len(wanted)
        res.markdown = md
        return res
    finally:
        if tmp:
            os.unlink(tmp.name)


def _fmt(pages: list[int]) -> str:
    """[1,2,3,7] → '1-3, 7'"""
    out, i = [], 0
    while i < len(pages):
        j = i
        while j + 1 < len(pages) and pages[j + 1] == pages[j] + 1:
            j += 1
        out.append(str(pages[i]) if i == j else f"{pages[i]}-{pages[j]}")
        i = j + 1
    return ", ".join(out)


# ---------------------------------------------------------------- 入口

def convert(path: str, pages: str | None = None, images_dir: str | None = None, keep_spaces: bool = False) -> Result:
    t0 = time.perf_counter()
    ext = os.path.splitext(path)[1].lower()
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    if ext in TEXT_EXT:
        with open(path, encoding="utf-8", errors="replace") as f:
            res = Result(path=path, kind="text", markdown=f.read())
    elif ext in IMAGE_EXT:
        res = Result(path=path, kind="image", warnings=["画像ファイルです。文字にはせず、画像として直接見てください"])
    else:
        fmt = anydoc.format_from_path(path)
        with open(path, "rb") as f:
            head = f.read(8)
        if fmt == "pdf" or head.startswith(b"%PDF"):
            res = convert_pdf(path, pages, images_dir)
        else:
            res = Result(path=path, kind=fmt or ext.lstrip("."))
            res.markdown = anydoc.to_markdown(path)
            if pages:
                res.warnings.append("--pages は PDF だけに効きます。全体を変換しました")
    if not keep_spaces and res.markdown and res._joins:
        res.markdown, _n = join_cjk_line_breaks(res.markdown, res._joins)
    if res.kind not in ("text", "image") and not res.markdown.strip():
        res.warnings.append("変換結果が空でした。画像だけの書類か、中身の読めない形式かもしれません")
    res.ms = (time.perf_counter() - t0) * 1000
    return res


def render(res: Result) -> str:
    head = f"<!-- docread {__version__}: {os.path.basename(res.path)}"
    if res.pages:
        head += f" / {res.pages}ページ"
    head += f" / {len(res.markdown):,}文字 / {res.ms:.0f}ms -->"
    lines = [head]
    for w in res.warnings:
        lines.append(f"> [注意] {w}")
    return "\n".join(lines) + "\n\n" + res.markdown.strip() + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="docread", description="書類を手元で Markdown にする（外へ送らない）")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--pages", help="PDF のページ指定（例: 3-7,10）")
    ap.add_argument("-o", "--output", help="書き出し先（1ファイルのとき）。なければ標準出力")
    ap.add_argument("--images-dir", help="画像だけのページの画像を書き出すフォルダ")
    ap.add_argument("--json", action="store_true", help="結果を JSON で出す")
    ap.add_argument("--keep-spaces", action="store_true", help="日本語の改行位置のスペースを消さない")
    ap.add_argument("--version", action="version", version=__version__)
    a = ap.parse_args(argv)

    code, outs = 0, []
    for f in a.files:
        try:
            r = convert(f, a.pages, a.images_dir, a.keep_spaces)
            for w in r.warnings:
                print(f"[docread] {os.path.basename(f)}: {w}", file=sys.stderr)
            outs.append(r)
        except Exception as e:  # 1ファイルの失敗で全体を止めない
            code = 1
            msg = f"{type(e).__name__}: {e}"
            if "encrypt" in msg.lower():
                msg = "パスワード付きの書類です。パスワードを外したものを渡してください"
            print(f"[docread] {f}: 変換できませんでした: {msg}", file=sys.stderr)
            outs.append(Result(path=f, kind="error", warnings=[f"変換できませんでした: {msg}"]))
    if a.json:
        text = json.dumps([{k: v for k, v in r.__dict__.items() if not k.startswith('_')} for r in outs], ensure_ascii=False, indent=1)
    else:
        text = "\n\n".join(render(r) for r in outs)
    if a.output:
        with open(a.output, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
