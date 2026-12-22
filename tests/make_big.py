"""速度用: 図（ノイズ画像）入りの長い PDF と、新聞風の日本語2段組み PDF を作る"""
import os, random, io, sys
from reportlab import rl_config
rl_config.invariant = 1  # 作成日時などを入れず、同じ入力なら同じバイト列にする
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph, Table, TableStyle, Image as RLImage, PageBreak, Spacer, FrameBreak, NextPageTemplate)
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib import colors
from PIL import Image
import numpy as np
# 日本語フォント。DOCREAD_FONT_PROP で差し替えられる（bench/fetch_font.py が取る IPAex ゴシックなら Mac でも同じ PDF になる）
pdfmetrics.registerFont(TTFont('IPAPG', os.environ.get('DOCREAD_FONT_PROP', '/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf')))
OUT=sys.argv[1]; random.seed(1); np.random.seed(1)
en = ParagraphStyle('e', fontName='Helvetica', fontSize=10, leading=13)
h = ParagraphStyle('h', fontName='Helvetica-Bold', fontSize=14, leading=18)
W,H=A4
def noise_png(w=1400,h=900):
    arr=(np.random.rand(h,w,3)*255).astype('uint8'); b=io.BytesIO(); Image.fromarray(arr).save(b,'PNG'); b.seek(0); return b
LOREM=("Large language models are evaluated on retrieval tasks where the context includes long documents. "
       "We measure accuracy as a function of context length and report results across five benchmarks. ")*6
story=[]
for p in range(50):
    story.append(Paragraph(f"Section {p+1}. Experimental results", h)); story.append(Paragraph(LOREM, en))
    if p%3==0:
        story.append(RLImage(noise_png(), width=150*mm, height=95*mm))
    else:
        data=[['Model','Acc','F1','Latency']]+[[f'm{i}',f'{random.uniform(50,99):.1f}',f'{random.uniform(40,95):.2f}',f'{random.randint(10,900)}ms'] for i in range(8)]
        story.append(Table(data, style=TableStyle([('GRID',(0,0),(-1,-1),0.4,colors.grey)])))
    story.append(PageBreak())
doc=BaseDocTemplate(f'{OUT}/big_en_50p.pdf', pagesize=A4, pageTemplates=[PageTemplate(frames=[Frame(20*mm,20*mm,W-40*mm,H-40*mm)])])
doc.build(story)

# 新聞風: 全幅の見出し → 2段（間 4mm / 3mm）→ 段落の長さはばらばら
b=ParagraphStyle('b', fontName='IPAPG', fontSize=9.5, leading=14, firstLineIndent=9.5)
hj=ParagraphStyle('hj', fontName='IPAPG', fontSize=18, leading=24)
def news(path, gap):
    m=15*mm; head_h=25*mm; colw=(W-2*m-gap*mm)/2
    ft=Frame(m,H-m-head_h,W-2*m,head_h,id='T')
    fl=Frame(m,m,colw,H-2*m-head_h,id='L',leftPadding=0,rightPadding=0)
    fr=Frame(m+colw+gap*mm,m,colw,H-2*m-head_h,id='R',leftPadding=0,rightPadding=0)
    sents=["地方の飲食店で予約の電子化が進んでいる。","人手不足を背景に、電話予約を減らしたい店が増えた。","ある店主は「夜の電話が半分になった」と話す。",
           "一方で、高齢の常連客からは使い方が分からないという声もある。","自治体は来年度、導入費の一部を補助する方針だ。","補助の対象は従業員20人以下の店に限られる。"]
    paras=[''.join(random.choice(sents) for _ in range(random.randint(3,9))) for _ in range(14)]
    story=[Paragraph("予約の電子化、地方の飲食店に広がる",hj),FrameBreak()]+[Paragraph(x,b) for x in paras]
    BaseDocTemplate(path,pagesize=A4,pageTemplates=[PageTemplate(frames=[ft,fl,fr])]).build(story)
    return paras
import json
for g in [3,4,6]:
    json.dump(news(f'{OUT}/news_{g}mm.pdf',g), open(f'{OUT}/news_{g}mm.json','w'), ensure_ascii=False)
print('done')
