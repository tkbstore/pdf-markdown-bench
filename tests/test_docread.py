#!/usr/bin/env python3
"""docread の動作確認。日本語の見本書類を作って、期待どおりか確かめる。

  python3 tests/test_docread.py
"""
import json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skill", "scripts"))
import docread as dr  # noqa: E402

LEFT = "【左列】" + "左の列には市場の動向を書きます。外食産業の客数は回復し、予約の電子化が進んでいます。" * 9
RIGHT = "【右列】" + "右の列には当社の施策を書きます。代理店との提携を広げ、地方の店舗にも導入を進めます。" * 9
norm = lambda s: re.sub(r"\s+", "", s)
CJK_SPACE = re.compile(r"(?<=[\u3040-\u30ff\u3400-\u9fff]) (?=[\u3040-\u30ff\u3400-\u9fff])")
fails = 0


def check(name, cond, detail=""):
    global fails
    print(("ok  " if cond else "NG  ") + name + (f"  ({detail})" if detail and not cond else ""))
    fails += 0 if cond else 1


with tempfile.TemporaryDirectory() as d:
    subprocess.run([sys.executable, os.path.join(HERE, "make_samples.py"), d], check=True, stdout=subprocess.DEVNULL)
    truth = json.load(open(os.path.join(d, "truth_tables.json")))
    rows = [tuple(r) for t in truth for r in t[1:]]

    def table_rows(md):
        got = {tuple(c.strip() for c in l.strip().strip("|").split("|")) for l in md.splitlines() if l.startswith("|")}
        return sum(r in got for r in rows)

    for f in ["jp_tables_fixedpitch.pdf", "jp_tables_proportional.pdf"]:
        r = dr.convert(os.path.join(d, f))
        check(f"{f}: 表19行がすべて1行まるごと一致", table_rows(r.markdown) == 19, table_rows(r.markdown))
        check(f"{f}: 警告なし", not r.warnings, r.warnings)
        body = "\n".join(l for l in r.markdown.splitlines() if not l.startswith(("#", "|")))
        check(f"{f}: 日本語の間の改行スペースが消えている", not CJK_SPACE.search(body))

    r = dr.convert(os.path.join(d, "jp_mixed_scan.pdf"))
    check("画像ページ入り: 止まらずに変換", "4ページ目" in r.markdown and "1ページ目" in r.markdown)
    check("画像ページ入り: p.3 を飛ばしたと警告", r.skipped_pages == [3], r.skipped_pages)

    for g in [1, 2, 3]:
        r = dr.convert(os.path.join(d, f"gap_{g}mm_fixed.pdf"))
        n = norm(r.markdown)
        if r.repaired_column_pages:
            check(f"段組み {g}mm(等幅): 直したと警告", r.repaired_column_pages == [1])
        check(f"段組み {g}mm(等幅): 左右の列がそれぞれ1つながりで残る", norm(LEFT) in n and norm(RIGHT) in n)
    for g in [2, 3, 4, 5]:
        r = dr.convert(os.path.join(d, f"gap_{g}mm.pdf"))
        n = norm(r.markdown)
        check(f"段組み {g}mm: 左右の列がそれぞれ1つながりで残る", norm(LEFT) in n and norm(RIGHT) in n)
    r = dr.convert(os.path.join(d, "gap_1mm.pdf"))
    check("段組み 1mm: 直しきれない行があると警告する", len(r.warnings) == 2, r.warnings)

    for f, n_rows in [("jp_sales.xlsx", 13), ("jp_report.docx", 6), ("jp_slides.pptx", 6)]:
        r = dr.convert(os.path.join(d, f))
        check(f"{f}: 表{n_rows}行が一致", table_rows(r.markdown) == n_rows, table_rows(r.markdown))

    r = dr.convert(os.path.join(d, "jp_tables_fixedpitch.pdf"), pages="2-3")
    check("--pages 2-3: 第2章と第3章だけ", "第2章" in r.markdown and "第3章" in r.markdown and "第1章" not in r.markdown)

    # 元から空いているスペースは消さない（PDF と Word の両方）
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pdfmetrics.registerFont(TTFont("IPAG", "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"))
    sp = os.path.join(d, "spaces.pdf")
    c = canvas.Canvas(sp)
    c.setFont("IPAG", 12)
    c.drawString(72, 760, "氏名 山田 太郎　所属 営業部 第二課")
    c.drawString(72, 740, "住所 東京都 千代田区")
    c.save()
    r = dr.convert(sp)
    check("PDF: 「氏名 山田 太郎」のスペースが残る", "氏名 山田 太郎" in r.markdown and "東京都 千代田区" in r.markdown, r.markdown[-120:])
    import docx
    dp = os.path.join(d, "spaces.docx")
    doc = docx.Document(); doc.add_paragraph("氏名 山田 太郎"); doc.save(dp)
    r = dr.convert(dp)
    check("Word: 「氏名 山田 太郎」のスペースが残る", "氏名 山田 太郎" in r.markdown, r.markdown[-80:])

    # 3段組み（anydoc は表の形に並べてしまう）
    cols = ["【一列目】" + "一列目には市場の動向を書きます。外食の客数は回復しました。" * 8,
            "【二列目】" + "二列目には当社の施策を書きます。代理店との提携を広げます。" * 8,
            "【三列目】" + "三列目には来期の課題を書きます。採用と教育に力を入れます。" * 8]
    for g in [2, 4]:
        r = dr.convert(os.path.join(d, f"three_{g}mm.pdf"))
        n = norm(r.markdown)
        check(f"3段組み {g}mm: 3つの列がそれぞれ1つながりで残る", all(norm(t) in n for t in cols))
        check(f"3段組み {g}mm: 直したと警告", r.repaired_column_pages == [1], r.warnings)

    # ページ指定
    try:
        dr.convert(os.path.join(d, "jp_tables_fixedpitch.pdf"), pages="5-3")
        check("--pages 5-3: 逆向きだと分かるエラー", False, "エラーにならない")
    except ValueError as e:
        check("--pages 5-3: 逆向きだと分かるエラー", "逆向き" in str(e), str(e))
    imgs = os.path.join(d, "imgs")
    r = dr.convert(os.path.join(d, "jp_mixed_scan.pdf"), pages="3-4", images_dir=imgs)
    names = sorted(os.listdir(imgs)) if os.path.isdir(imgs) else []
    check("--pages 3-4 --images-dir: 画像の名前が元のページ番号（p3）", names and all("_p3_" in x for x in names), names)
    check("--pages 3-4: 飛ばしたページは元の番号で p.3", r.skipped_pages == [3], r.skipped_pages)

    # --json に内部の値が出ない
    out = subprocess.run([sys.executable, os.path.join(HERE, "..", "skill", "scripts", "docread.py"), sp, "--json"],
                         capture_output=True, text=True)
    check("--json: 読める JSON で、内部の値（_joins）を含まない", out.returncode == 0 and "_joins" not in out.stdout and json.loads(out.stdout), out.stderr[-200:])

print("失敗", fails)
sys.exit(1 if fails else 0)
