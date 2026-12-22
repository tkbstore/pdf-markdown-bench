"""日本語テスト書類を作る（顧客データは使わない。数字は乱数で作った架空のもの）

使い方: python3 make_samples.py OUT_DIR
必要: reportlab, pillow, openpyxl, python-docx, python-pptx, IPA ゴシック（fonts-ipafont-gothic）
"""
import json, random, io, sys
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, PageBreak, Spacer, Frame, PageTemplate, BaseDocTemplate, FrameBreak
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from PIL import Image, ImageDraw, ImageFont

OUT = sys.argv[1]
random.seed(20261213)
pdfmetrics.registerFont(TTFont('IPAG', '/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf'))
pdfmetrics.registerFont(TTFont('IPAPG', '/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf'))

def styles(font):
    return (ParagraphStyle('b', fontName=font, fontSize=10.5, leading=16),
            ParagraphStyle('h', fontName=font, fontSize=16, leading=22, spaceAfter=8))

BODY = ("当社の第3四半期の売上は、主力の飲食店向けサービスが堅調に推移したことで前年同期を上回りました。"
        "一方で、地方拠点の人件費が想定を超えて増えたため、営業利益率はわずかに低下しています。"
        "来期は既存顧客への追加提案と、新しい販売代理店との提携を進める計画です。")

regions = ['東京', '大阪', '名古屋', '福岡', '札幌', '仙台', '広島']
products = ['予約管理', '在庫連携', '顧客分析', '多店舗管理', '決済連携', 'メニュー翻訳']
months = ['4月', '5月', '6月', '7月', '8月', '9月']

def tables():
    t1 = [['地域', '売上（千円）', '前年比', '店舗数']] + [[r, f"{random.randint(1000,99999):,}", f"{random.uniform(85,135):.1f}%", str(random.randint(3,120))] for r in regions]
    t2 = [['製品', '契約数', '解約数', '単価（円）']] + [[p, str(random.randint(10,900)), str(random.randint(0,40)), f"{random.randint(980,49800):,}"] for p in products]
    t3 = [['月', '新規', '継続', '合計']]
    for m in months:
        a, b = random.randint(5,80), random.randint(100,900)
        t3.append([m, str(a), str(b), str(a+b)])
    return [t1, t2, t3]

def tstyle(font):
    return TableStyle([('FONTNAME',(0,0),(-1,-1),font),('FONTSIZE',(0,0),(-1,-1),10),
                       ('GRID',(0,0),(-1,-1),0.5,colors.grey),('BACKGROUND',(0,0),(-1,0),colors.lightgrey)])

def tables_pdf(path, font):
    b, h = styles(font)
    ts = tables()
    story = []
    titles = ['地域別の売上', '製品別の契約', '月別の顧客数']
    for page in range(5):
        story.append(Paragraph(f"第{page+1}章 四半期報告", h))
        story.append(Paragraph(BODY, b)); story.append(Spacer(1, 6*mm))
        if page < 3:
            story.append(Paragraph(titles[page], b))
            story.append(Table(ts[page], style=tstyle(font)))
            story.append(Spacer(1, 6*mm))
        story.append(Paragraph(BODY, b))
        if page < 4: story.append(PageBreak())
    SimpleDocTemplate(path, pagesize=A4, title='テスト四半期報告').build(story)
    return ts

def twocol_pdf(path, gutter_mm, font='IPAPG'):
    b, h = styles(font)
    W, H = A4; m = 18*mm
    colw = (W - 2*m - gutter_mm*mm) / 2
    f1 = Frame(m, m, colw, H-2*m, id='L', leftPadding=0, rightPadding=0)
    f2 = Frame(m+colw+gutter_mm*mm, m, colw, H-2*m, id='R', leftPadding=0, rightPadding=0)
    doc = BaseDocTemplate(path, pagesize=A4, pageTemplates=[PageTemplate(frames=[f1, f2])])
    left = "【左列】" + "左の列には市場の動向を書きます。外食産業の客数は回復し、予約の電子化が進んでいます。" * 9
    right = "【右列】" + "右の列には当社の施策を書きます。代理店との提携を広げ、地方の店舗にも導入を進めます。" * 9
    doc.build([Paragraph(left, b), FrameBreak(), Paragraph(right, b)])

def threecol_pdf(path, gutter_mm, font='IPAPG'):
    b, h = styles(font)
    W, H = A4; m = 18*mm
    colw = (W - 2*m - 2*gutter_mm*mm) / 3
    frames = [Frame(m + i*(colw+gutter_mm*mm), m, colw, H-2*m, id=f'C{i}', leftPadding=0, rightPadding=0) for i in range(3)]
    doc = BaseDocTemplate(path, pagesize=A4, pageTemplates=[PageTemplate(frames=frames)])
    texts = ["【一列目】" + "一列目には市場の動向を書きます。外食の客数は回復しました。" * 8,
             "【二列目】" + "二列目には当社の施策を書きます。代理店との提携を広げます。" * 8,
             "【三列目】" + "三列目には来期の課題を書きます。採用と教育に力を入れます。" * 8]
    story = []
    for i, t in enumerate(texts):
        story.append(Paragraph(t, b))
        if i < 2: story.append(FrameBreak())
    doc.build(story)

def scan_page_png(text_lines):
    img = Image.new('L', (1240, 1754), 255)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype('/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf', 36)
    y = 150
    for line in text_lines:
        d.text((120, y), line, font=f, fill=0); y += 60
    bio = io.BytesIO(); img.save(bio, 'PNG'); bio.seek(0)
    return bio

def mixed_pdf(path):
    from reportlab.lib.utils import ImageReader
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    for i in range(4):
        if i == 2:
            c.drawImage(ImageReader(scan_page_png(["スキャンした請求書（画像のみ）", "合計 123,456円", "支払期限 2027年1月31日"])), 0, 0, W, H)
        else:
            c.setFont('IPAPG', 12)
            c.drawString(25*mm, H-30*mm, f"{i+1}ページ目：文字データのあるページです。")
            c.drawString(25*mm, H-40*mm, "売上合計は 4,567,890 円でした。")
        c.showPage()
    c.save()

def office_files(ts):
    import openpyxl, docx, pptx
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = '地域別売上'
    for row in ts[0]: ws.append(row)
    ws2 = wb.create_sheet('月別顧客数')
    for row in ts[2]: ws2.append(row)
    wb.save(f'{OUT}/jp_sales.xlsx')
    d = docx.Document(); d.add_heading('四半期報告（テスト）', 1); d.add_paragraph(BODY)
    t = d.add_table(rows=0, cols=4)
    for row in ts[1]:
        cells = t.add_row().cells
        for c, v in zip(cells, row): c.text = v
    d.save(f'{OUT}/jp_report.docx')
    p = pptx.Presentation(); s = p.slides.add_slide(p.slide_layouts[5]); s.shapes.title.text = '月別の顧客数'
    rows, cols = len(ts[2]), 4
    tbl = s.shapes.add_table(rows, cols, pptx.util.Inches(0.5), pptx.util.Inches(1.5), pptx.util.Inches(9), pptx.util.Inches(4)).table
    for r, row in enumerate(ts[2]):
        for c, v in enumerate(row): tbl.cell(r, c).text = v
    p.save(f'{OUT}/jp_slides.pptx')

ts = tables_pdf(f'{OUT}/jp_tables_fixedpitch.pdf', 'IPAG')
random.seed(20261213); tables_pdf(f'{OUT}/jp_tables_proportional.pdf', 'IPAPG')
twocol_pdf(f'{OUT}/jp_2col_6mm.pdf', 6)
twocol_pdf(f'{OUT}/jp_2col_15mm.pdf', 15)
for g in [1, 2, 3, 4, 5]:
    twocol_pdf(f'{OUT}/gap_{g}mm.pdf', g)
    twocol_pdf(f'{OUT}/gap_{g}mm_fixed.pdf', g, font='IPAG')
for g in [2, 4]:
    threecol_pdf(f'{OUT}/three_{g}mm.pdf', g)
mixed_pdf(f'{OUT}/jp_mixed_scan.pdf')
office_files(ts)
json.dump(ts, open(f'{OUT}/truth_tables.json', 'w'), ensure_ascii=False, indent=1)
print('ok', sum(len(t)-1 for t in ts), 'data rows')
