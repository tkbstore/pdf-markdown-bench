"""比べる道具の呼び出し口。どれも「PDF のパス → 文字列（Markdown か文字だけ）」にそろえる。

入っていない道具は available() が False を返し、結果に「未導入」と残す。
重い準備（モデルの読み込み・JVM 以外の初期化）は1回だけにして、空回しで済ませる。
"""
import functools, os, shutil, subprocess, sys, tempfile
from importlib import metadata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skill", "scripts"))


def t_anydoc(p):
    import anydoc
    return anydoc.to_markdown(p)

LAST = {}  # 直前の呼び出しの補足（docread が飛ばした・直したページ）。結果に残す


def t_docread(p):
    import docread
    r = docread.convert(p)
    LAST.update(skipped=r.skipped_pages, repaired=r.repaired_column_pages)
    return r.markdown

def t_pymupdf4llm(p):
    import pymupdf4llm
    return pymupdf4llm.to_markdown(p, use_ocr=False)  # 既定は OCR あり。比べる条件をそろえて切る

def t_pymupdf_text(p):
    import pymupdf
    with pymupdf.open(p) as d:
        return "\n".join(pg.get_text() for pg in d)

def t_markitdown(p):
    from markitdown import MarkItDown
    return MarkItDown().convert(p).text_content

def t_pdfplumber(p):
    import pdfplumber
    out = []
    with pdfplumber.open(p) as d:
        for pg in d.pages:
            out.append(pg.extract_text() or "")
            for tb in pg.extract_tables():
                out.append("\n".join("|" + "|".join((c or "").replace("\n", "") for c in row) + "|" for row in tb))
    return "\n".join(out)

def t_pypdfium2(p):
    import pypdfium2 as pdfium
    d = pdfium.PdfDocument(p)
    try:
        return "\n".join(d[i].get_textpage().get_text_range() for i in range(len(d)))
    finally:
        d.close()

def t_pdftotext(p):
    return subprocess.run(["pdftotext", "-layout", p, "-"], capture_output=True, text=True, check=True).stdout

@functools.lru_cache(None)
def _liteparse():
    import liteparse
    return liteparse.LiteParse(output_format="markdown", ocr_enabled=False, quiet=True)

def t_liteparse(p):
    return _liteparse().parse(p).text

def t_kreuzberg(p):
    import kreuzberg
    return kreuzberg.extract_file_sync(p, config=kreuzberg.ExtractionConfig(output_format="markdown")).content

def t_opendataloader(p):
    # Java の CLI を毎回起こす（公式の Python 入口がこの形）。JVM の起動時間も込みで測る
    import opendataloader_pdf as odl
    d = tempfile.mkdtemp(prefix="odl-")
    try:
        odl.convert(p, output_dir=d, format="markdown", quiet=True)
        md = [f for f in os.listdir(d) if f.endswith(".md")]
        return open(os.path.join(d, md[0]), encoding="utf-8").read() if md else ""
    finally:
        shutil.rmtree(d, ignore_errors=True)

@functools.lru_cache(None)
def _docling(ocr):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    opts = PdfPipelineOptions(do_ocr=ocr)
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})

def t_docling(p):
    return _docling(False).convert(p).document.export_to_markdown()

def t_docling_ocr(p):
    return _docling(True).convert(p).document.export_to_markdown()  # docling の既定（OCR あり）


# (名前, 関数, 版を調べるパッケージ名, 出すもの, 種類)
# 種類: rule = 決まった規則で文字の位置から組み立てる / model = 配置を見る学習済みモデルを使う（OCR なし）
#       ocr = 画像の中の文字も読む（参考。ほかと条件が違うので順位には混ぜない）
# 設定は既定のまま。変えたのは OCR を切った所だけ（liteparse・pymupdf4llm・docling）。
# pdfplumber は表を出す既定の口が無いので、extract_tables() の結果を | 区切りの行にしている（区切り線なし）
TOOLS = [
    ("anydoc", t_anydoc, "firecrawl-anydoc", "Markdown（表あり）", "rule"),
    ("docread", t_docread, None, "Markdown（表あり）", "rule"),
    ("liteparse", t_liteparse, "liteparse", "Markdown（表あり）", "rule"),
    ("opendataloader-pdf", t_opendataloader, "opendataloader-pdf", "Markdown（表あり、Java。毎回 JVM を起動）", "rule"),
    ("kreuzberg", t_kreuzberg, "kreuzberg", "Markdown（見出しあり。表は文に崩れる）", "rule"),
    ("markitdown", t_markitdown, "markitdown", "Markdown（PDF の表は崩れやすい）", "rule"),
    ("pdfplumber", t_pdfplumber, "pdfplumber", "文字＋表（表は別に取り出す）", "rule"),
    ("pymupdf get_text", t_pymupdf_text, "pymupdf", "文字だけ", "rule"),
    ("pypdfium2", t_pypdfium2, "pypdfium2", "文字だけ", "rule"),
    ("pdftotext -layout", t_pdftotext, None, "文字だけ（毎回別プロセス）", "rule"),
    ("pymupdf4llm", t_pymupdf4llm, "pymupdf4llm", "Markdown（表あり、配置モデル）", "model"),
    ("docling", t_docling, "docling", "Markdown（表あり、配置・表モデル）", "model"),
    ("docling+OCR", t_docling_ocr, "docling", "Markdown（docling の既定。OCR あり。エンジンは docling が自動で選ぶ）", "ocr"),
]
NAMES = [t[0] for t in TOOLS]


def version(name, pkg):
    """版を返す。入っていなければ None。"""
    if name == "docread":
        import docread
        return getattr(docread, "__version__", "?")
    if name.startswith("pdftotext"):
        if not shutil.which("pdftotext"):
            return None
        r = subprocess.run(["pdftotext", "-v"], capture_output=True, text=True)
        s = (r.stderr or r.stdout).splitlines()
        return s[0].split()[-1] if s else "?"
    if name == "opendataloader-pdf" and not shutil.which("java"):
        return None
    try:
        return metadata.version(pkg)
    except Exception:
        return None


def selected():
    """BENCH_TOOLS=anydoc,docread のように絞れる。"""
    want = os.environ.get("BENCH_TOOLS")
    keep = set(want.split(",")) if want else None
    return [t for t in TOOLS if keep is None or t[0] in keep]
