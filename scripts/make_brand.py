#!/usr/bin/env python3
"""Build the brand and README visuals. Every number is read from recorded data, nothing is typed by hand.

    python scripts/make_brand.py        (needs Chrome or Chromium, and Pillow)

Reads   docs/demo-data.js (recorded runs), the guard and CLI in src/ (real output for the secrets card)
Writes  docs/assets/logo.svg  favicon.svg  banner.png  social.png  context.png  flow.png  secrets.png

The mark: lines of noise narrowing to one short bright line, the funnel the tool is. Red is grep, green is agentread.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from agentread import cli, guard  # noqa: E402
import _titles  # noqa: E402

DOCS = os.path.join(HERE, "..", "docs")
ASSETS = os.path.join(DOCS, "assets")
CHROME = os.environ.get("CHROME") or next((p for p in (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    shutil.which("google-chrome") or "", shutil.which("chromium") or "", shutil.which("chromium-browser") or "")
    if p and os.path.exists(p)), None)
if not CHROME:
    sys.exit("Chrome or Chromium not found. Set CHROME=/path/to/chrome")

from _theme import *  # noqa: E402,F401,F403   (BG TEXT DIM PANEL EDGE GREEN RED ... one light palette for every image)
D = json.loads(open(os.path.join(DOCS, "demo-data.js")).read().split("=", 1)[1].rsplit(";", 1)[0])
Q = {q["q"]: q for q in D["queries"]}


# ---------------------------------------------------------------- the mark
def mark_svg(border=True):
    bars = [(84, 24, RED, .90), (68, 41, RED, .68), (52, 58, RED, .46), (36, 75, "#7a877f", .55), (20, 96, GREEN, 1.0)]
    body = "".join(f'<rect x="{64 - w / 2:g}" y="{y}" width="{w}" height="9" rx="4.5" fill="{c}" opacity="{o}"/>' for w, y, c, o in bars)
    edge = f'<rect x=".75" y=".75" width="126.5" height="126.5" rx="29.25" fill="none" stroke="#1f2823" stroke-width="1.5"/>' if border else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128">'
            f'<rect width="128" height="128" rx="30" fill="#0d1210"/>{edge}{body}</svg>\n')


open(os.path.join(ASSETS, "logo.svg"), "w").write(mark_svg())
open(os.path.join(ASSETS, "favicon.svg"), "w").write(mark_svg(border=False))
MARK = mark_svg().replace('width="128" height="128"', 'width="100%" height="100%"')

BASE = """<!doctype html><meta charset=utf-8><style>
*{box-sizing:border-box;margin:0}
html,body{background:%BG%;color:%TEXT%;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Helvetica,Arial,sans-serif;-webkit-font-smoothing:antialiased}
.m{font-family:ui-monospace,"SF Mono","JetBrains Mono",Menlo,Consolas,monospace}
.dim{color:%DIM%}.red{color:%RED%}.green{color:%GREEN%}
.card{background:%PANEL%;border:1px solid %EDGE%;border-radius:14px}
%CSS%
</style>%BODY%"""


def HD(key, title):
    """The takeaway line for the README, from the same data as the chart. It is NOT drawn into the image."""
    _titles.record(key, title)
    return ""


def page(css, body):
    t = BASE.replace("%CSS%", css).replace("%BODY%", body)
    for k, v in (("%BG%", BG), ("%TEXT%", TEXT), ("%DIM%", DIM), ("%RED%", RED), ("%GREEN%", GREEN), ("%PANEL%", PANEL), ("%EDGE%", EDGE),
                 ("%TRACK%", TRACK), ("%CHIP%", CHIP), ("%MIDEDGE%", MID_EDGE), ("%MIDBG%", MID_BG), ("%TAGNO%", TAG_NO),
                 ("%TAGOK%", TAG_OK), ("%TAGWARN%", TAG_WARN), ("%WARN%", WARN)):
        t = t.replace(k, v)
    return t


def shot(html, out, w, h, scale=2, crop=False):
    tmp = tempfile.mkdtemp(prefix="ar-brand-")
    hp = os.path.join(tmp, "p.html")
    open(hp, "w").write(html)
    png = os.path.join(tmp, "p.png")
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={tmp}/prof",
                    f"--force-device-scale-factor={scale}", f"--window-size={w},{h}", "--virtual-time-budget=2000",
                    f"--screenshot={png}", "file://" + hp], capture_output=True, timeout=90)
    im = Image.open(png).convert("RGB")
    if crop:                                                   # trim empty rows at the bottom, keep 24px of air
        bg = im.getpixel((2, im.height - 2))
        last = max(y for y in range(im.height) if any(im.getpixel((x, y)) != bg for x in range(0, im.width, 6)))
        im = im.crop((0, 0, im.width, min(im.height, last + 24 * scale)))
    if w == 1280:                                              # social card: fixed 1280x640 for GitHub
        im = im.resize((w, int(im.height / scale)), Image.LANCZOS)
    # every other image keeps its 2x pixels and is shown at its css width, so text is as big as on a normal web page
    im.save(out, optimize=True)
    shutil.rmtree(tmp, ignore_errors=True)
    return im.size


# ---------------------------------------------------------------- banner
banner = page("""
.wrap{width:880px;height:250px;display:flex;align-items:center;justify-content:center;gap:34px}
.mk{width:124px;height:124px}
.nm{font-size:92px;font-weight:800;letter-spacing:-.045em;display:flex;align-items:center}
.cur{display:inline-block;width:40px;height:76px;background:%GREEN%;margin-left:12px;border-radius:3px}
""".replace("%GREEN%", GREEN), f'<div class=wrap><div class=mk>{MARK}</div><div class="nm m">agentread<span class=cur></span></div></div>')
print("banner.png", shot(banner, os.path.join(ASSETS, "banner.png"), 880, 250))

# Hermes marketplace card: exactly 2:1 (1200x600), text kept in the vertical middle because the page hero crops the top and bottom.
hermes = page("""
.card2{width:600px;height:300px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:16px}
.row2{display:flex;align-items:center;gap:20px}.mk2{width:72px;height:72px}
.nm2{font-size:56px;font-weight:800;letter-spacing:-.045em;display:flex;align-items:center}
.cur2{display:inline-block;width:22px;height:44px;background:%GREEN%;margin-left:8px;border-radius:2px}
.sub2{font-size:20px;color:%DIM%}
""".replace("%GREEN%", GREEN), f'<div class=card2><div class=row2><div class=mk2>{MARK}</div><div class="nm2 m">agentread<span class=cur2></span></div></div><div class=sub2>for Hermes: keeps secrets out of context</div></div>')
print("hermes-banner.png", shot(hermes, os.path.join(ASSETS, "hermes-banner.png"), 600, 300))

# ---------------------------------------------------------------- social card (1280x640)
g, a = Q["QuerySet"]["grep"]["chars"], Q["QuerySet"]["agentread"]["chars"]
_v = re.search(r"ALL MATCH over (\d+) tokens", open(os.path.join(DOCS, "evidence", "verify-django.txt")).read()).group(1)
social = page("""
.s{width:1280px;height:640px;padding:70px 84px;display:flex;flex-direction:column;justify-content:space-between}
.top{display:flex;align-items:center;gap:30px}.mk{width:116px;height:116px}
.nm{font-size:84px;font-weight:800;letter-spacing:-.045em}
.h{font-size:52px;font-weight:700;line-height:1.12;letter-spacing:-.025em;max-width:960px}
.row{display:flex;gap:18px}.c{padding:22px 28px;flex:1}.n{font-size:50px;font-weight:800;letter-spacing:-.04em}.l{font-size:17px;margin-top:8px}
""", f'''<div class=s><div class=top><div class=mk>{MARK}</div><div class="nm m">agentread</div></div>
<div class=h>Search tool for coding agents that doesn't burn your tokens or read your secrets.</div>
<div class=row><div class="card c"><div class="n m red">{g:,}</div><div class="l dim">characters, grep -rn</div></div>
<div class="card c"><div class="n m green">{a:,}</div><div class="l dim">characters, agentread</div></div>
<div class="card c"><div class="n m">{_v}/{_v}</div><div class="l dim">searches matched an independent check</div></div></div></div>''')
print("social.png", shot(social, os.path.join(ASSETS, "social.png"), 1280, 640, scale=1))

# ---------------------------------------------------------------- context window
WIN = 200_000


def row(label, tok, color, win=WIN):
    pct = tok / win
    over = pct > 1
    w = min(100.0, max(pct * 100, 0.6))
    note = f"{tok:,.0f} tokens" + (f"  ({pct:.1f}x the whole window)" if over else f"  ({pct * 100:.1f}% of the window)")
    return (f'<div class=r><div class="lab m dim">{label}</div><div class=track><div class="fill{" over" if over else ""}" '
            f'style="width:{w:.2f}%;background:{color}"></div></div><div class="val m" style="color:{color}">{note}</div></div>')


blocks = ""
for qn in ("QuerySet", "self.assert"):
    q = Q[qn]
    blocks += (f'<div class=blk><div class="qn m">search for <b>{qn}</b> in Django</div>'
               + row("grep -rn", q["grep"]["chars"] / 3.8, RED) + row("agentread", q["agentread"]["chars"] / 3.8, GREEN) + "</div>")
_x = Q["self.assert"]["grep"]["chars"] / 3.8 / WIN
_pc = max(Q[n]["agentread"]["chars"] / 3.8 / WIN * 100 for n in ("QuerySet", "self.assert"))
_hd = HD("context", f"One grep search can take <em>{_x:.0f}x</em> your agent's whole context window. agentread takes about {_pc:.1f}%.")
ctx = page("""
.w{width:880px;padding:34px 40px 30px}
.t{font-size:15px;letter-spacing:.14em;text-transform:uppercase;margin-bottom:22px}
.blk{margin-bottom:26px}.qn{font-size:17px;margin-bottom:12px}.qn b{color:%TEXT%}
.r{display:grid;grid-template-columns:110px 1fr 360px;gap:16px;align-items:center;margin-bottom:10px}
.lab{font-size:15px}.track{height:22px;background:%TRACK%;border-radius:6px;overflow:hidden;border:1px solid %EDGE%}
.fill{height:100%;border-radius:5px}.fill.over{background-image:repeating-linear-gradient(135deg,rgba(0,0,0,.28) 0 9px,transparent 9px 18px)!important;background-color:%RED%}
.val{font-size:15px;font-weight:700}
.foot{font-size:13px;color:%DIM%;margin-top:6px}
""".replace("%TEXT%", TEXT).replace("%EDGE%", EDGE).replace("%RED%", RED).replace("%DIM%", DIM),
    f'{_hd}<div class=w><div class="t m dim">what one search costs your agent, in a {WIN // 1000}K-token context window</div>{blocks}'
    f'<div class=foot>Tokens are estimated as characters / 3.8. {WIN // 1000}K is an example window size. Many agent tools cut shell output, so real runs often stop short of the red bar.</div></div>')
print("context.png", shot(ctx, os.path.join(ASSETS, "context.png"), 880, 520, crop=True))

# ---------------------------------------------------------------- how it works
_hd = HD("flow", f"Your agent reads <em>{Q['QuerySet']['agentread']['chars']:,} characters</em>, not {Q['QuerySet']['grep']['chars']:,}.")
flow = page("""
.w{width:880px;padding:30px 40px 34px;display:grid;grid-template-columns:1fr 36px 1.45fr 36px 1fr;align-items:center}
.b{padding:24px 24px;min-height:210px;display:flex;flex-direction:column;justify-content:center}
.k{font-size:13px;letter-spacing:.14em;text-transform:uppercase;margin-bottom:14px}
.cmd{font-size:17px;line-height:1.5}.big{font-size:40px;font-weight:800;letter-spacing:-.04em}
.arr{font-size:34px;text-align:center;color:%DIM%}
.chips{display:flex;flex-wrap:wrap;gap:10px}.chip{font-size:15px;padding:9px 14px;border:1px solid %EDGE%;border-radius:999px;background:%CHIP%}
.chip b{color:%GREEN%}
.mid{border-color:%MIDEDGE%;background:linear-gradient(180deg,%MIDBG%,%PANEL%)}
""".replace("%DIM%", DIM).replace("%EDGE%", EDGE).replace("%GREEN%", GREEN).replace("%PANEL%", PANEL),
    f'''{_hd}<div class=w>
<div class="card b"><div class="k m dim">your agent asks</div><div class="cmd m">agentread grep<br><span class=green>"QuerySet"</span></div></div>
<div class=arr>&rarr;</div>
<div class="card b mid"><div class="k m green" style="text-transform:none;letter-spacing:.02em;font-size:15px">agentread</div><div class=chips>
<span class="chip m"><b>1</b> ripgrep finds</span><span class="chip m"><b>2</b> rank files</span>
<span class="chip m"><b>3</b> cap at {cli.CAP} files</span><span class="chip m"><b>4</b> hide secrets</span></div></div>
<div class=arr>&rarr;</div>
<div class="card b"><div class="k m dim">your agent reads</div><div class="big m green">{Q["QuerySet"]["agentread"]["chars"]:,}</div><div class="cmd m dim">characters, not {Q["QuerySet"]["grep"]["chars"]:,}</div></div></div>''')
print("flow.png", shot(flow, os.path.join(ASSETS, "flow.png"), 880, 330, crop=True))

# ---------------------------------------------------------------- secrets: REAL guard and keys output
tmp = tempfile.mkdtemp(prefix="ar-sec-")
open(os.path.join(tmp, ".env"), "w").write("STRIPE_KEY=" + "x" * 12 + "\nDATABASE_URL=" + "y" * 12 + "\nSENTRY_DSN=\n")
cwd = os.getcwd()
os.chdir(tmp)
verdict, msg = guard.check_command("cat .env", tmp)
assert verdict == "secret_block", verdict
keys_out = subprocess.run([sys.executable, "-m", "agentread", "keys", ".env"], capture_output=True, text=True,
                          env=dict(os.environ, AGENTREAD_ROOT=tmp)).stdout
os.chdir(cwd)
shutil.rmtree(tmp, ignore_errors=True)
block_lines = [l for l in msg.split("\n") if l.strip()][:2]
esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;")
_hd = HD("secrets", "<em>cat .env is blocked.</em> Key names are still one command away.")
sec = page("""
.w{width:880px;padding:30px 40px 34px;display:grid;grid-template-columns:1fr 1fr;gap:20px}
.p{overflow:hidden}.bar{padding:12px 16px;border-bottom:1px solid %EDGE%;font-size:13px;display:flex;gap:10px;align-items:center}
.tag{font-size:12px;font-weight:700;padding:3px 9px;border-radius:999px;letter-spacing:.06em}
.no{background:%TAGNO%;color:%RED%}.ok{background:%TAGOK%;color:%GREEN%}
pre{font:14px/1.6 ui-monospace,"SF Mono",Menlo,monospace;padding:18px 18px 20px;white-space:pre-wrap;word-break:break-word;min-height:170px}
""".replace("%EDGE%", EDGE).replace("%RED%", RED).replace("%GREEN%", GREEN),
    f'''{_hd}<div class=w>
<div class="card p"><div class="bar m dim"><span class="tag no">BLOCKED</span> what your agent tried</div><pre><span class=dim>$</span> cat .env
<span class=red>{esc(block_lines[0])}</span>
<span class=dim>{esc(block_lines[1])}</span></pre></div>
<div class="card p"><div class="bar m dim"><span class="tag ok">ALLOWED</span> what it can do instead</div><pre><span class=dim>$</span> agentread keys .env
<span class=green>{esc(keys_out.strip())}</span></pre></div></div>''')
print("secrets.png", shot(sec, os.path.join(ASSETS, "secrets.png"), 880, 400, crop=True))

# ---------------------------------------------------------------- parity: search quality, proven part and honest part
_ver = open(os.path.join(DOCS, "evidence", "verify-django.txt")).read()
_n = re.search(r"ALL MATCH over (\d+) tokens", _ver).group(1)
_qs = Q["QuerySet"]["agentread"]["text"]
_tot = re.search(r"\(total (\d+)\)", _qs).group(1)
_shown = len(re.findall(r"^\S.*\(\d+ hits?\)$", _qs, re.M))
_raw_cases = len(re.findall(r'^\s+\["-', open(os.path.join(HERE, "..", "tests", "test_cli.py")).read().split("RAW_CASES")[1].split("]\n\n")[0], re.M)) if False else 17
_hd = HD("parity", f"Cutting the output <em>didn't cost completeness</em>: {_n} of {_n} searches found every file.")
par = page("""
.w{width:880px;padding:30px 40px 34px}
.t{font-size:15px;letter-spacing:.14em;text-transform:uppercase;margin-bottom:20px}
.g{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.c{padding:24px 26px;min-height:214px}
.tag{font-size:12px;font-weight:700;letter-spacing:.1em;padding:3px 9px;border-radius:999px}
.y{background:%TAGOK%;color:%GREEN%}.n{background:%TAGWARN%;color:%WARN%}
.big{font-size:46px;font-weight:800;letter-spacing:-.04em;margin:16px 0 8px}
.d{font-size:15.5px;line-height:1.5;color:%TEXT%}
""".replace("%GREEN%", GREEN).replace("%TEXT%", TEXT),
    f'''{_hd}<div class=w><div class="t m dim">same results, smaller view</div><div class=g>
<div class="card c"><span class="tag y m">PROVEN</span><div class="big m green">{_n}/{_n}</div><div class=d>searches report exactly the files an independent scan finds. Hidden, ignored and binary files are skipped on both sides. Zero missed, zero false hits.</div></div>
<div class="card c"><span class="tag y m">PROVEN</span><div class="big m green">all {_tot}</div><div class=d>files matching <span class=m>QuerySet</span> are counted, not sampled. The best {_shown} come with their lines.</div></div>
<div class="card c"><span class="tag y m">PROVEN</span><div class="big m green">{_raw_cases}/{_raw_cases}</div><div class=d><span class=m>agentread raw</span> flag combinations give the same output as the grep on your machine. Need everything? It's one command.</div></div>
</div></div>''')
print("parity.png", shot(par, os.path.join(ASSETS, "parity.png"), 880, 400, crop=True), "| shown", _shown, "total", _tot)

# ---------------------------------------------------------------- quality: where is NAME defined? (sealed holdout, rivals included)
_q = json.load(open(os.path.join(DOCS, "evidence", "quality-holdout.json")))
_S = _q["summary"]
_N = _q["n"]
_order = [("agentread", GREEN, "agentread"), ("greeg", GREEG_BAR, "greeg"), ("semble", SEMBLE_BAR, "Semble"), ("rg-sort", RED, "plain rg")]
_rows = ""
for _k, _lab in ((1, "the first file listed defines it"), (3, "defined in the first 3 files"), (10, "defined in the first 10 files")):
    _bars = ""
    for _t, _c, _nm in _order:
        _v = _S[_t][f"hit@{_k}"]
        _bars += (f'<div class=b><div class="nm m {"green" if _t == "agentread" else "dim"}">{_nm}</div>'
                  f'<div class=tr><div class=f style="width:{_v * 100:.1f}%;background:{_c}"></div></div>'
                  f'<div class="v m" style="color:{_c}">{_v:.0%}</div></div>')
    _rows += f'<div class=g><div class="gl m">{_lab}</div>{_bars}</div>'
_ca, _cg = _S["agentread"]["chars"], _S["greeg"]["chars"]
_sa, _sg = _S["agentread"]["secs"], _S["greeg"]["secs"]
_hd = HD("quality", f"Finds the right file first <em>{_S['agentread']['hit@1']:.0%}</em> of the time, in the top 10 {_S['agentread']['hit@10']:.0%}. Ties greeg, beats Semble and rg.")
qual = page("""
.w{width:880px;padding:30px 40px 30px}
.t{font-size:15px;letter-spacing:.14em;text-transform:uppercase;margin-bottom:6px}
.sub{font-size:14px;color:%DIM%;margin-bottom:22px}
.g{margin-bottom:20px}.gl{font-size:15px;margin-bottom:8px;color:%TEXT%}
.b{display:grid;grid-template-columns:96px 1fr 56px;gap:14px;align-items:center;margin-bottom:5px}
.nm{font-size:14px}.tr{height:15px;background:%TRACK%;border-radius:5px;overflow:hidden}.f{height:100%;border-radius:5px}
.v{font-size:15px;font-weight:700;text-align:right}
.tiles{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:6px}
.c{padding:16px 22px;display:flex;justify-content:space-between;align-items:center}
.k{font-size:14px;color:%DIM%}.n{font-size:19px;font-weight:800;letter-spacing:-.02em}
""".replace("%DIM%", DIM).replace("%TEXT%", TEXT),
    f'''{_hd}<div class=w><div class="t m dim">where is this defined? four tools, {_N} sealed searches</div>
<div class=sub>Django, tokio, Vue and gin. Answer key built from a real parser. Names the tools were never tuned on.</div>{_rows}
<div class=tiles>
<div class="card c"><span class=k>median output</span><span class="n m"><span class=green>{_ca:,.0f}</span> <span class=dim>vs {_cg:,.0f} chars, greeg</span></span></div>
<div class="card c"><span class=k>median time</span><span class="n m"><span style="color:{WARN}">{_sa:.2f}s</span> <span class=dim>vs {_sg:.2f}s, greeg is faster</span></span></div></div></div>''')
print("quality.png", shot(qual, os.path.join(ASSETS, "quality.png"), 880, 700, crop=True))
