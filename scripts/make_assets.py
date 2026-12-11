#!/usr/bin/env python3
"""Build the README visuals from real data. Nothing here is typed by hand.

    python scripts/make_assets.py          (needs Chrome or Chromium, and Pillow)

Reads   docs/demo-data.js, docs/evidence/bench-django.txt, docs/evidence/verify-django.txt
Writes  docs/assets/hero.gif    animated replay (renders docs/demo.html frame by frame)
        docs/assets/stats.png   three number cards, each parsed from the evidence files
"""
import concurrent.futures as cf
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(HERE, "..", "docs")
ASSETS = os.path.join(DOCS, "assets")
os.makedirs(ASSETS, exist_ok=True)

CHROME = os.environ.get("CHROME") or next((p for p in (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    shutil.which("google-chrome") or "", shutil.which("chromium") or "", shutil.which("chromium-browser") or "") if p and os.path.exists(p)), None)
if not CHROME:
    sys.exit("Chrome or Chromium not found. Set CHROME=/path/to/chrome")


def shot(url, out, w, h, scale=2):
    prof = tempfile.mkdtemp(prefix="ar-chrome-")
    try:
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={prof}",
                        f"--force-device-scale-factor={scale}", f"--window-size={w},{h}", "--virtual-time-budget=2500",
                        f"--screenshot={out}", url], capture_output=True, timeout=90)
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    return out


# ---------- hero.gif ----------
W, OUT_W = 1240, 960


def content_height():
    """Render the final state in a tall window and find where the content really ends."""
    probe = tempfile.mkdtemp(prefix="ar-probe-")
    url = "file://" + os.path.abspath(os.path.join(DOCS, "demo.html")) + "?q=5&t=5.3&bare=1&theme=light"
    img = Image.open(shot(url, os.path.join(probe, "p.png"), W, 1100, 1)).convert("RGB")
    bg = img.getpixel((2, img.height - 2))
    last = max(y for y in range(img.height) if any(img.getpixel((x, y)) != bg for x in range(0, img.width, 5)))
    shutil.rmtree(probe, ignore_errors=True)
    return last + 30                          # breathing room under the verdict strip


H = content_height()
print("content height (css px):", H)
STEP, T_END = 0.3, 5.3
SEQ = [0, 5]                                   # QuerySet (typical), self.assert (the worst case)
frames = []                                    # (query index, t, hold_ms)
for q in SEQ:
    ts = [round(i * STEP, 2) for i in range(int(T_END / STEP))] + [T_END]
    frames += [(q, t, 2400 if t == T_END else int(STEP * 1000)) for t in ts]
tmp = tempfile.mkdtemp(prefix="ar-frames-")
page = "file://" + os.path.abspath(os.path.join(DOCS, "demo.html"))
jobs = []
with cf.ThreadPoolExecutor(max_workers=4) as ex:
    for i, (q, t, _) in enumerate(frames):
        jobs.append(ex.submit(shot, f"{page}?q={q}&t={t}&bare=1&theme=light", os.path.join(tmp, f"f{i:03d}.png"), W, H))
    paths = [j.result() for j in jobs]
imgs = []
for p in paths:
    im = Image.open(p).convert("RGB")
    imgs.append(im.resize((OUT_W, int(im.height * OUT_W / im.width)), Image.LANCZOS))
mosaic = Image.new("RGB", (OUT_W, imgs[0].height * 3))
for k, idx in enumerate((len(imgs) // 4, len(imgs) // 2, len(imgs) - 1)):
    mosaic.paste(imgs[idx], (0, k * imgs[0].height))
pal = mosaic.quantize(colors=96, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
_p = pal.getpalette()[:96 * 3]                                  # Pillow matches colors on a coarse 5-bit grid, so ANY near-white
for _i in range(96):                                            # entry (248+) swallows the white page: snap them all to white
    if min(_p[_i * 3:_i * 3 + 3]) >= 248:
        _p[_i * 3:_i * 3 + 3] = [255, 255, 255]
pal.putpalette(_p)
q_imgs = [im.quantize(palette=pal, dither=Image.Dither.NONE) for im in imgs]
gif = os.path.join(ASSETS, "hero.gif")
q_imgs[0].save(gif, save_all=True, append_images=q_imgs[1:], duration=[f[2] for f in frames], loop=0, optimize=True, disposal=1)
print(f"hero.gif  {len(frames)} frames  {os.path.getsize(gif) / 1e6:.2f} MB  {OUT_W}x{imgs[0].height}")
shutil.rmtree(tmp, ignore_errors=True)

# ---------- stats.png: every number parsed from the evidence files ----------
bench = open(os.path.join(DOCS, "evidence", "bench-django.txt")).read()
verify = open(os.path.join(DOCS, "evidence", "verify-django.txt")).read()
pct = re.search(r"agentread vs capped grep: (\d+)% fewer chars", bench).group(1)
nq = re.search(r"over (\d+) queries", bench).group(1)
cap = re.search(r"cap assumption: ([\d,]+) chars", bench).group(1)
rows = re.findall(r"^\S.*?\s+[\d,]+\s+[\d,]+\s+[\d,]+\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)$", bench, re.M)
ag = sum(float(r[2]) for r in rows) / len(rows)
rg = sum(float(r[1]) for r in rows) / len(rows)
m = re.search(r"ALL MATCH over (\d+) tokens, (\d+) files", verify)
tokens, files = m.group(1), m.group(2)
cards = [
    (f"{pct}%", "fewer characters than grep", f"{nq} searches on Django, output cut at {cap}", "#3ddc84"),
    (f"{tokens}/{tokens}", "searches matched the oracle", f"checked against a plain Python scan of {int(files):,} files", "#3ddc84"),
    (f"{ag:.2f}s", "per search", f"the honest cost: plain rg takes {rg:.2f}s", "#ff6b5e"),
]
import _titles
_titles.record("stats", f"{pct}% less to read. No file missed in {tokens} checks. {ag:.2f}s a search.")
_q = {x["q"]: x for x in json.loads(open(os.path.join(DOCS, "demo-data.js")).read().split("=", 1)[1].rsplit(";", 1)[0])["queries"]}
_titles.record("hero", f"Same search on Django: grep sends up to {max(x['grep']['chars'] for x in _q.values()):,} characters, agentread at most {max(x['agentread']['chars'] for x in _q.values()):,}.")
head = ""
html = """<!doctype html><meta charset=utf-8><style>
html,body{margin:0;background:#0a0c0b;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Helvetica,Arial,sans-serif}
.row{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;padding:0;width:1240px}
.c{background:#101412;border:1px solid #1f2823;border-radius:14px;padding:26px 28px;color:#d9e0db}
.n{font:800 62px/1 ui-monospace,"SF Mono",Menlo,monospace;letter-spacing:-.04em}
.l{font-size:17px;font-weight:600;margin-top:12px}.s{font-size:13.5px;color:#7a877f;margin-top:8px;line-height:1.45}
</style>""" + head + """<div class=row>""" + "".join(
    f'<div class=c><div class=n style="color:{col}">{n}</div><div class=l>{l}</div><div class=s>{s}</div></div>' for n, l, s, col in cards) + "</div>"
import _theme as T
for old, new in (("#0a0c0b", T.BG), ("#101412", T.PANEL), ("#1f2823", T.EDGE), ("#d9e0db", T.TEXT),
                 ("#7a877f", T.DIM), ("#3ddc84", T.GREEN), ("#ff6b5e", T.RED)):
    html = html.replace(old, new)                       # the card markup was written with the dark colors
hp = os.path.join(tempfile.mkdtemp(), "stats.html")
open(hp, "w").write(html)
raw = shot("file://" + hp, os.path.join(tempfile.mkdtemp(), "stats.png"), 1240, 400, 2)
im = Image.open(raw).convert("RGB")
bg = im.getpixel((0, 0))
ink = [y for y in range(im.height) if any(im.getpixel((x, y)) != bg for x in range(0, im.width, 7))]
end = min(im.height, ink[-1] + 48)                      # 24 css px of air under the cards, like the other images
im.crop((0, 0, im.width, end)).resize((1240, int(end / 2))).save(os.path.join(ASSETS, "stats.png"), optimize=True)
print("stats.png ", [c[0] for c in cards])
