#!/usr/bin/env python3
"""速さ用の大きい PDF を作るための日本語フォント（IPAex ゴシック）を、PyPI の japanize-matplotlib 1.1.3 から取り出す。

  python3 fetch_font.py DIR   → DIR/ipaexg.ttf のパスを出す

配布物の SHA256 を確かめる。フォントは IPA フォントライセンス v1.0（同じ配布物に入っている）。
"""
import hashlib, io, os, sys, tarfile, urllib.request

URL = "https://files.pythonhosted.org/packages/source/j/japanize-matplotlib/japanize-matplotlib-1.1.3.tar.gz"
SHA = "e89e7d9e109820962650e59a130403b59b33915fde3871a265a5891d9bf5e079"

d = sys.argv[1]
os.makedirs(d, exist_ok=True)
out = os.path.join(d, "ipaexg.ttf")
if not os.path.exists(out):
    data = urllib.request.urlopen(URL, timeout=60).read()
    if hashlib.sha256(data).hexdigest() != SHA:
        sys.exit("japanize-matplotlib の配布物の SHA256 が違います")
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        open(out, "wb").write(t.extractfile("japanize-matplotlib-1.1.3/japanize_matplotlib/fonts/ipaexg.ttf").read())
print(out)
