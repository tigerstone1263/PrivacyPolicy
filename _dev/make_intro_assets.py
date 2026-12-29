"""만드는 중인 앱(build.INTROS)의 소개 페이지에 쓸 그림을 만든다.

  python3 _dev/make_intro_assets.py shots <App> <lang> <이름=원본.png> ...   앱 화면 → <App>/assets/img/shots/<lang>/<이름>.webp
  python3 _dev/make_intro_assets.py icon  <App> <원본.png>                    아이콘 세 개(app-icon 192, apple-touch-icon 180, favicon 64)
  OG_PORT=<포트> python3 _dev/make_intro_assets.py og <App> <lang>            공유 이미지 og-<lang>.png (저장소 루트에서 http.server 가 떠 있어야 한다)

앱 화면은 세로면 폭 720, 가로면 폭 1280 으로 줄이고 250KB 를 넘지 않게 품질을 낮춘다(check_site.py 의 한도).
만든 크기는 build.INTROS 의 hero·features 에 적는다.
"""
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
LIMIT = 250_000


def shots(app, lang, pairs):
    out = ROOT / app / "assets" / "img" / "shots" / lang
    out.mkdir(parents=True, exist_ok=True)
    for pair in pairs:
        name, src = pair.split("=", 1)
        im = Image.open(src).convert("RGB")
        width = 1280 if im.width > im.height else 720
        if im.width > width:
            im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
        for q in (86, 80, 72, 64, 56, 48):
            buf = io.BytesIO()
            im.save(buf, "WEBP", quality=q, method=6)
            if buf.tell() <= LIMIT:
                break
        (out / f"{name}.webp").write_bytes(buf.getvalue())
        print(f'("{name}.webp", {im.width}, {im.height}),  # {buf.tell() // 1000}KB q{q}')


def icon(app, src):
    out = ROOT / app / "assets" / "img"
    out.mkdir(parents=True, exist_ok=True)
    im = Image.open(src).convert("RGBA")
    if im.width != im.height:
        sys.exit(f"아이콘 원본이 정사각형이 아님: {im.size}")
    for name, size in (("app-icon.png", 192), ("apple-touch-icon.png", 180), ("favicon.png", 64)):
        small = im.resize((size, size), Image.LANCZOS)
        if name != "app-icon.png":  # 홈 화면·탭 아이콘은 투명한 곳이 검게 나오지 않게 흰 바탕에 올린다
            flat = Image.new("RGBA", small.size, "#ffffff")
            flat.alpha_composite(small)
            small = flat.convert("RGB")
        small.save(out / name, optimize=True)
        print("wrote", (out / name).relative_to(ROOT))


CARD = """<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<style>body{{margin:0;width:1200px;height:630px;overflow:hidden;background:#fafafa;color:#191919;
font-family:"Pretendard Variable",Pretendard,"Apple SD Gothic Neo",sans-serif}}
.og{{position:absolute;left:80px;top:64px;width:{copy_w}px}}
.og p{{display:flex;align-items:center;gap:16px;margin:0;font-size:34px;font-weight:800;letter-spacing:-.03em}}
.og p img{{border-radius:16px}}
.og h1{{font-size:{h1}px;line-height:1.2;margin:26px 0 0;font-weight:800;letter-spacing:-.045em}}
.shot{{position:absolute;{place};border:6px solid #161616;background:#161616;box-shadow:0 24px 48px rgba(0,0,0,.14)}}</style></head>
<body><div class="og"><p><img src="{a}/img/app-icon.png" width="72" height="72">{brand}</p><h1>{title}</h1></div>
<img class="shot" src="{shot}">
</body></html>"""


def og(app_name, lang):
    app = next(a for a in build.INTROS if a["name"] == app_name)
    s = json.loads((app["strings"] / f"{lang}.json").read_text(encoding="utf-8"))
    front = app["hero"][0][0]
    if app["wide"]:  # 가로 화면: 오른쪽 아래에 크게, 제목은 왼쪽 위
        place, copy_w, h1 = "right:-60px;bottom:-40px;width:760px;border-radius:22px;transform:rotate(-3deg)", 700, 60
    else:            # 세로 화면: 오른쪽에 세워서 아래가 잘리게
        place, copy_w, h1 = "right:110px;top:70px;width:330px;border-radius:40px;transform:rotate(4deg)", 640, 64
    html = CARD.format(lang=lang, a=app["assets"], brand=app["title"], title=s["hero_title"], place=place, copy_w=copy_w,
                       h1=h1, shot=f"{app['shots']}/{lang}/{front}")
    tmp = ROOT / "_dev" / f"_og_{app_name}.html"
    out = ROOT / app["assets"].lstrip("/") / "img" / f"og-{lang}.png"
    tmp.write_text(html, encoding="utf-8")
    port = os.environ.get("OG_PORT", "8765")
    try:
        for _ in range(3):  # 헤드리스 Chrome 이 가끔 exit 2 로 끝난다 — 다시 찍으면 된다
            with tempfile.TemporaryDirectory() as prof:
                r = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--virtual-time-budget=5000",
                                    f"--user-data-dir={prof}", "--window-size=1200,630", f"--screenshot={out}",
                                    f"http://127.0.0.1:{port}/_dev/{tmp.name}"], capture_output=True)
            if r.returncode == 0 and out.exists():
                break
        else:
            sys.exit("Chrome 으로 찍지 못함")
    finally:
        tmp.unlink()
    im = Image.open(out).convert("RGB")
    if im.size != (1200, 630):
        im = im.crop((0, 0, 1200, 630))
    im.save(out, optimize=True)
    print("wrote", out.relative_to(ROOT), im.size)


if __name__ == "__main__":
    cmd, args = sys.argv[1], sys.argv[2:]
    {"shots": lambda: shots(args[0], args[1], args[2:]), "icon": lambda: icon(args[0], args[1]),
     "og": lambda: og(args[0], args[1])}[cmd]()
