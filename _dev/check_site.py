"""홈페이지 정적 검사. 통과하면 OK, 실패하면 이유를 출력하고 exit 1."""
import hashlib
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "_dev"
sys.dont_write_bytecode = True  # _dev/__pycache__ 가 저장소에 끼지 않게
sys.path.insert(0, str(DEV))
import build  # noqa: E402  주소 규칙(GROUPS·POLICY_PAGES·known_paths)을 빌드와 같은 곳에서 읽는다

SITE = "https://tigerstone1263.com"
CSS = ROOT / "assets" / "css" / "app.css"          # 앱 페이지 공용 CSS
STUDIO_PAGES = {"ko": "index.html", "en": "en/index.html", "zh": "zh/index.html"}
STUDIO_CSS = ROOT / "assets" / "css" / "studio.css"
APPS = build.APPS
AE = build.APP["AbsoluteEar"]
PA = build.APP["PitchAcademy"]
DL = build.DAILICK
INTROS = build.INTROS


def pages(app):
    return {l: build.out_file(app["base"], l) for l in build.LANGS}


def all_app_pages():
    return ([rel for app in APPS for rel in pages(app).values()] + ["Dailick/index.html"]
            + [build.out_file(app["base"], l) for app in INTROS for l in build.langs(app)])


def store_ids(app):
    return f"apps.apple.com/app/id{app['app_store_id']}", f"id={app['play_id']}"


FORBIDDEN_TEXT = ["나리", "₩", "$", "원/월"]
# 앱 동작보다 과장되거나 앱 화면 용어와 다른 표현 (앱마다)
FORBIDDEN_BY_APP = {
    "PitchAcademy": {
        "ko": ["바로 열기", "하트 없이 열어요", "계정을 연동", "원하는 곡을 반복", "진도를 나눠", "박자를 듣고 맞히는", "코드 진행", "걱정 없이 광고 없이",
               "Absolute Ear", "인피니트 노트", "아이와 학부모", "두 갈래로"],
        "en": ["Unlock the next chapter", "Music mode", "Made for", "pieces you choose", "share progress", "hear and match the beat",
               "Absolute Ear", "Infinite Note", "Kids"],
        "zh": ["直接解锁下一章", "反复听播放列表", "想听的曲子", "分享进度", "对节奏", "Absolute Ear", "无限音符", "孩子"],
    },
    # Absolute Ear(3.0.1)에는 소리·진단·주간 리그·마이크 시창이 없다 — 분리 전(3.x) 문구가 남으면 안 된다
    "AbsoluteEar": {
        "ko": ["여우", "진단", "리그", "마이크", "Pitch Academy", "피치 아카데미", "코드 진행", "인피니트 노트", "하트"],
        "en": ["fox", "Sori", "placement", "league", "microphone", "Pitch Academy", "Infinite Note", "heart"],
        "zh": ["狐狸", "小狸", "小音", "诊断", "联赛", "联盟", "麦克风", "Pitch Academy", "音准学院", "无限音符", "爱心"],
    },
    # Chord Crush 는 퍼즐이다. 시창·리그·마이크가 없고, 게임 기록은 새 기기로 옮길 수 없다(약관 3조)
    "ChordCrush": {
        "ko": ["여우", "진단", "리그", "마이크", "시창", "새 기기에서", "Pitch Academy", "피치 아카데미", "Absolute Ear", "인피니트 노트"],
        "en": ["fox", "Sori", "placement", "league", "microphone", "sight-singing", "new device", "Pitch Academy", "Absolute Ear", "Infinite Note"],
        "zh": ["狐狸", "小狸", "小音", "诊断", "联赛", "联盟", "麦克风", "视唱", "新设备", "Pitch Academy", "音准学院", "Absolute Ear", "无限音符"],
    },
}
# FAQ 에 있어야 하는 구독 이름(무료 표현만 남으면 오해)
# Pitch Academy 는 구독 상품 이름이 따로 없다(화면에는 '구독'만) — '인피니트 노트'를 쓰면 안 된다
# Absolute Ear 3.0.1 화면에 보이는 구독 이름은 'Premium'('인피니트 노트'는 화면에 없다)
SUBSCRIPTION = {"AbsoluteEar": r"Premium", "PitchAcademy": r"(구독하면|subscribe for|订阅后)",
                "ChordCrush": r"(구독하면|you subscribe|订阅后)"}

errors = []
notes = []  # 실패는 아니지만 알릴 것(통과해도 출력한다)


def fail(msg):
    errors.append(msg)


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []  # (href, attrs)
        self.scripts = []
        self.text = []
        self.attrs_all = []
        self.title_text = []
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.attrs_all.append((tag, a))
        if tag == "a":
            self.links.append(a.get("href", ""))
        if tag == "script":
            self.scripts.append(a.get("src"))
        if tag in ("script", "style"):
            self._skip += 1
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in ("script", "style"):
            self._skip -= 1

    def handle_data(self, data):
        if self._in_title:
            self.title_text.append(data)
        if not self._skip:
            self.text.append(data)


def parse(path):
    p = Page()
    p.feed(path.read_text(encoding="utf-8"))
    return p


def check_policy_files():
    hashes = json.loads((DEV / "policy_hashes.json").read_text())
    for name, digest in hashes.items():
        f = ROOT / name
        if not f.exists():
            fail(f"정책 파일 없음: {name}")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != digest:
            fail(f"정책 파일이 바뀜: {name}")


def check_page(app, lang, rel):
    tag = f"[{app['name']}/{lang}]"
    path = ROOT / rel
    if not path.exists():
        fail(f"{tag} {rel} 없음")
        return None
    p = parse(path)
    links = p.links
    app_store, play = store_ids(app)
    if app["released"]:
        # App Store 는 pt(provider token)가 있을 때만 구역 태그를 단다 (build.APP_STORE_PT)
        tagged = [(play, "Google Play")] + ([(app_store, "App Store")] if any("pt=" in h for h in links) else [])
        for store, label in tagged:
            for zone in ("hero", "footer-cta"):
                if not any(store in h and zone in h for h in links):
                    fail(f"{tag} {label} 링크에 {zone} 태그 없음")
        if sum(app_store in h for h in links) < 2:
            fail(f"{tag} App Store 링크가 히어로·마지막 구역에 모두 있어야 함")
    elif any("apps.apple.com" in h or "play.google.com" in h for h in links):
        # 아직 스토어에 없는 앱 — 열리지 않는 스토어 주소로 보내지 않는다
        fail(f"{tag} 출시 전 앱인데 스토어 링크가 있음")
    for h in links:
        if "apps.apple.com" in h and "ct=" in h and "pt=" not in h:
            fail(f"{tag} App Store ct 는 pt 없이 집계되지 않음: {h}")
        if "play.google.com" in h and "utm_campaign%3D" not in h:
            fail(f"{tag} Play 링크에 utm_campaign 없음: {h}")
        if h.startswith("javascript:"):
            fail(f"{tag} JS 링크 사용: {h}")
        for other in APPS:
            if other is not app and any(i and i in h for i in (other["app_store_id"], other["play_id"])):
                fail(f"{tag} 다른 앱({other['title']})의 스토어 링크: {h}")
    for need in (f"{app['base']}PrivacyPolicy", f"{app['base']}TermsOfService", "mailto:tigerstone1263@gmail.com"):
        if need not in links:
            fail(f"{tag} 링크 없음: {need}")
    if any("privacyPolicy.html" in h for h in links):
        fail(f"{tag} 다른 앱 정책(privacyPolicy.html) 링크됨")
    text = "".join(p.text)
    for w in FORBIDDEN_TEXT + FORBIDDEN_BY_APP[app["name"]][lang]:
        if w in text:
            fail(f"{tag} 금지 문자열 포함: {w}")
    for src in p.scripts:
        if src and src.startswith(("http:", "https:", "//")):
            fail(f"{tag} 외부 스크립트: {src}")
    if "Google Play" not in text or "Google LLC" not in text or "Apple Inc." not in text:
        fail(f"{tag} 스토어 상표 고지 없음")
    navs = [a for t, a in p.attrs_all if t == "nav"]
    if any(not a.get("aria-label") for a in navs):
        fail(f"{tag} aria-label 없는 nav")
    for t, a in p.attrs_all:
        if t == "a" and a.get("data-lang") and not a.get("lang"):
            fail(f"{tag} 언어 링크에 lang 속성 없음: {a.get('href')}")
    check_sections(app, lang, path.read_text(encoding="utf-8"))
    check_mascot(app, lang, path.read_text(encoding="utf-8"))
    return p


SECTIONS = ["hero", "try", "features", "audience", "faq", "cta", "footer"]


def check_sections(app, lang, html):
    """요금 비교 구역은 두지 않는다 (설치 전환 목적 — 사용자 결정). 구독 안내는 FAQ 에서만."""
    tag = f"[{app['name']}/{lang}]"
    ids = [i for i in re.findall(r'<(?:section|footer)[^>]*\bid="([\w-]+)"', html)]
    ids = [i for i in ids if i in SECTIONS or i == "plans"]
    if ids != SECTIONS:
        fail(f"{tag} 구역 순서/개수 불일치: {ids}")
    faq = re.search(r'id="faq".*?</section>', html, re.S)
    n = len(re.findall(r"<details", faq.group(0))) if faq else 0
    if not 5 <= n <= 7:
        fail(f"{tag} FAQ {n}개 (5~7개여야 함)")
    if faq and not re.search(SUBSCRIPTION[app["name"]], faq.group(0)):
        fail(f"{tag} FAQ 에 구독 안내가 없음 (무료 표현만 남으면 오해)")


HTML_LANG = {"ko": "ko", "en": "en", "zh": "zh-Hans"}


def hreflang(app):
    b = app["base"]
    return {"ko": SITE + b, "en": SITE + b + "en/", "zh-Hans": SITE + b + "zh/", "x-default": SITE + b}


def check_lang_meta(app, lang, p):
    tag = f"[{app['name']}/{lang}]"
    html_tag = next((a for t, a in p.attrs_all if t == "html"), {})
    if html_tag.get("lang") != HTML_LANG[lang]:
        fail(f"{tag} <html lang> = {html_tag.get('lang')}")
    alts = {a.get("hreflang"): a.get("href") for t, a in p.attrs_all
            if t == "link" and a.get("rel") == "alternate"}
    if alts != hreflang(app):
        fail(f"{tag} hreflang 불일치: {alts}")
    if not any(t == "script" and a.get("src") == "/assets/js/lang.js" for t, a in p.attrs_all):
        fail(f"{tag} lang.js 없음")
    if html_tag.get("data-base") != app["base"]:
        fail(f"{tag} <html data-base> = {html_tag.get('data-base')} (lang.js 가 묶음 주소를 읽는 곳)")


def check_meta(app, lang, p):
    tag = f"[{app['name']}/{lang}]"
    metas = {(a.get("property") or a.get("name")): a.get("content") for t, a in p.attrs_all if t == "meta"}
    for k in ("description", "og:title", "og:description", "og:image", "og:url", "twitter:card"):
        if not metas.get(k):
            fail(f"{tag} meta {k} 없음")
    if metas.get("twitter:card") != "summary_large_image":
        fail(f"{tag} twitter:card 값 오류")
    if metas.get("og:site_name") != app["title"]:
        fail(f"{tag} og:site_name = {metas.get('og:site_name')}")
    # App Store 배너는 스토어에 있는 앱만(없는 앱 id 를 걸면 사파리가 엉뚱한 배너를 띄우거나 아무것도 안 뜬다)
    want = f"app-id={app['app_store_id']}" if app["released"] else None
    if (metas.get("apple-itunes-app") or None) != want:
        fail(f"{tag} apple-itunes-app = {metas.get('apple-itunes-app')} (기대 {want})")
    img = (metas.get("og:image") or "").replace(SITE, "")
    if img and not (ROOT / img.lstrip("/")).exists():
        fail(f"{tag} og:image 파일 없음: {img}")
    if img and not img.startswith(app["assets"] + "/"):
        fail(f"{tag} og:image 가 이 앱의 이미지가 아님: {img}")
    links = {a.get("rel"): a.get("href") for t, a in p.attrs_all if t == "link"}
    if links.get("canonical") != hreflang(app)[HTML_LANG[lang]]:
        fail(f"{tag} canonical 오류: {links.get('canonical')}")
    for rel in ("icon", "apple-touch-icon"):
        href = links.get(rel)
        if not href or not (ROOT / href.lstrip("/")).exists():
            fail(f"{tag} {rel} 없음")
        elif not href.startswith(app["assets"] + "/img/"):
            # 루트 /favicon.png 는 스튜디오(TigerStone 호랑이)다 — 앱 페이지는 자기 앱 아이콘을 쓴다
            fail(f"{tag} {rel} 가 이 앱의 아이콘이 아님: {href}")
    if not "".join(p.title_text).strip():
        fail(f"{tag} title 없음")


SHOTS = ["phone-hero", "feat-ear", "feat-staff", "feat-create", "game-map"]


def check_shot_resolution(app):
    """폰 화면은 최대 300 CSS px 로 보이므로 2~3배 화면에서 선명하려면 폭 720px 이상, 파일은 250KB 이하."""
    from PIL import Image
    shots = app["assets"] + "/img/shots"
    for lang, rel in pages(app).items():
        for n in SHOTS:
            f = ROOT / shots.lstrip("/") / lang / f"{n}.webp"
            if not f.exists():
                fail(f"{shots}/{lang}/{n}.webp 없음")
                continue
            w = Image.open(f).size[0]
            if w < 720:
                fail(f"{shots}/{lang}/{n}.webp 폭 {w}px (720 이상이어야 선명)")
            if f.stat().st_size > 250_000:
                fail(f"{shots}/{lang}/{n}.webp {f.stat().st_size // 1000}KB (250KB 이하)")
        # 언어 페이지는 자기 앱·자기 언어의 앱 화면만 쓴다
        html = (ROOT / rel).read_text(encoding="utf-8")
        for m in re.findall(r'(/[\w/]+/img/shots/)(\w+)/', html):
            if m[0] != shots + "/" or m[1] != lang:
                fail(f"[{app['name']}/{lang}] 다른 앱이나 다른 언어({m[0]}{m[1]}) 앱 화면을 쓴다")
        if f"{shots}/{lang}/" not in html:
            fail(f"[{app['name']}/{lang}] 자기 언어 앱 화면이 없다")


APP_SORI = Path.home() / "abp" / "pitch_academy" / "assets" / "images" / "mascot" / "sori.webp"


def check_lang_banner(app, lang, p):
    """묶음의 한국어 페이지에만 숨겨진 안내 띠가 있고, 띠의 링크는 고른 언어를 기억하는 data-lang 링크여야 한다."""
    tag = f"[{app['name']}/{lang}]"
    banner = [a for t, a in p.attrs_all if t == "div" and a.get("id") == "lang-banner"]
    if lang != "ko":
        if banner:
            fail(f"{tag} 안내 띠는 한국어 페이지에만 있어야 함")
        return
    if len(banner) != 1 or "hidden" not in banner[0]:
        fail(f"{tag} 숨겨진 #lang-banner 없음")
    for target in ("en", "zh"):
        if not any(t == "a" and a.get("data-lang") == target and a.get("href") == f"{app['base']}{target}/" and a.get("class") == "lang-banner-link"
                   for t, a in p.attrs_all):
            fail(f"{tag} 안내 띠에 {target} 링크 없음")


def check_design(app, lang, p, html):
    """디자인 골격: 상단 내비, 등장 애니메이션 스크립트, 구역 머리말, 청음 맛보기, 스토어 버튼(또는 출시 예정)."""
    tag = f"[{app['name']}/{lang}]"
    a_ = app["assets"]
    if not any(t == "nav" and "topnav" in (a.get("class") or "") and a.get("aria-label") for t, a in p.attrs_all):
        fail(f"{tag} aria-label 있는 상단 내비(.topnav) 없음")
    if not any(t == "a" and a.get("href") == "#cta" and "nav-cta" in (a.get("class") or "") for t, a in p.attrs_all):
        fail(f"{tag} 내비 다운로드 버튼(#cta) 없음")
    # 소리 소개 구역은 뺐다(2026-10-31 사용자 결정) — 동작 영상·#sori 링크가 남으면 안 된다
    if any(t == "video" for t, a in p.attrs_all) or any(t == "a" and a.get("href") == "#sori" for t, a in p.attrs_all):
        fail(f"{tag} 소리 소개 구역의 영상이나 #sori 링크가 남아 있음")
    # 청음 맛보기: 앱과 같은 세 음정 보기, 결과 안내는 스크린리더에 읽힘
    ivs = [a.get("data-iv") for t, a in p.attrs_all if t == "button" and a.get("data-iv")]
    if ivs != ["maj3", "p4", "p5"]:
        fail(f"{tag} 청음 맛보기 보기 버튼 불일치: {ivs}")
    if not any(a.get("aria-live") == "polite" and "try-feedback" in (a.get("class") or "") for t, a in p.attrs_all):
        fail(f"{tag} 청음 맛보기 결과에 aria-live 없음")
    sec_try = re.search(r'<section id="try".*?</section>', html, re.S)
    if sec_try:
        bare = re.sub(r'<span[^>]*aria-hidden="true"[^>]*>.*?</span>', '', sec_try.group(0), flags=re.S)
        for g in ("▶", "↻", "→"):
            if g in bare:
                fail(f"{tag} 청음 맛보기에 스크린리더가 읽는 기호 {g} (aria-hidden 으로 감싸야 함)")
        if 'class="try-fallback"' not in sec_try.group(0):
            fail(f"{tag} 체험을 못 할 때의 안내(try-fallback) 없음")
        if 'role="status"' not in sec_try.group(0):
            fail(f"{tag} 결과 문장에 role=status 없음")
        # 무대: 마스코트 앱은 상태별 그림 4장, 아니면 문제 음역(G3~D5)을 모두 덮는 건반
        frames = re.findall(r'data-frame-(\w+)="([^"]+)"', sec_try.group(0))
        if app["mascot"]:
            if sorted(k for k, _ in frames) != sorted(build.TRY_POSES) or any(not v.startswith(a_ + "/img/poses/") for _, v in frames):
                fail(f"{tag} 청음 맛보기 소리 그림(data-frame-*) 불일치: {frames}")
        else:
            keys = {int(m) for m in re.findall(r'class="key key--[wb]" data-m="(\d+)"', sec_try.group(0))}
            if frames or keys != set(range(55, 75)):
                fail(f"{tag} 청음 맛보기 건반이 G3~D5(55~74)를 덮지 않음: {sorted(keys)}")
    if not any(t == "script" and a.get("src") == "/assets/js/eartest.js" and "defer" in a for t, a in p.attrs_all):
        fail(f"{tag} eartest.js(defer) 없음")
    # 데스크톱 QR → /<앱>/get/ (기기에 맞는 스토어로 이동). 스토어에 있는 앱만
    has_qr = any(t == "img" and a.get("src") == f"{a_}/img/qr-get.svg" for t, a in p.attrs_all)
    if has_qr != bool(app["qr"] and app["released"]):
        fail(f"{tag} 설치 QR 이 {'없음' if not has_qr else '출시 전 앱에 있음'}")
    if not any(t == "script" and a.get("src") == "/assets/js/reveal.js" and "defer" in a for t, a in p.attrs_all):
        fail(f"{tag} reveal.js(defer) 없음")
    # 첫 화면 폰 두 장은 표시 크기(≤270px)에 맞는 작은 이미지를 srcset 으로, 앞 폰은 우선 로드
    for t, a in p.attrs_all:
        if t == "img" and "phone" in (a.get("class") or "").split():
            if "480w" not in (a.get("srcset") or "") or not a.get("sizes"):
                fail(f"{tag} 히어로 폰 이미지에 srcset/sizes 없음: {a.get('src')}")
            if "phone-front" in a.get("class") and a.get("fetchpriority") != "high":
                fail(f"{tag} 앞 폰(LCP)에 fetchpriority=high 없음")
    for zone in ("hero", "cta"):
        m = re.search(rf'<section id="{zone}".*?</section>', html, re.S)
        z = m.group(0) if m else ""
        btns = re.findall(r'<a class="store-btn[^"]*".*?</a>', z, re.S)
        soon = len(re.findall(r'<span class="store-soon">', z))
        if app["released"]:
            if len(btns) != 2 or soon:
                fail(f"{tag} {zone} 구역 스토어 버튼 {len(btns)}개 (2개여야 함)")
            elif not all("btn-roll__chip" in b and "btn-roll__inner" in b for b in btns):
                fail(f"{tag} {zone} 스토어 버튼이 굴러가는 알약 버튼이 아님")
        elif btns or soon != 1:
            fail(f"{tag} {zone} 구역: 출시 전 앱은 '출시 예정' 하나만 (버튼 {len(btns)}, 표시 {soon})")
    if re.search(r"radial-gradient|linear-gradient|backdrop-filter", CSS.read_text(encoding="utf-8")):
        fail(f"{tag} 그라데이션·블러 장식 사용 (흑백·평면 톤 유지)")
    cards = re.findall(r'<article class="fcard', html)
    if len(cards) != 4:
        fail(f"{tag} 기능 카드 {len(cards)}개 (4개여야 함)")
    # MotionSites 업그레이드 뼈대: 시그니처 워드마크, 굴러가는 알약 버튼, 쌓이는 기능 카드, 등장 모션, 질감
    hero = re.search(r'<section id="hero".*?</section>', html, re.S)
    hero_html = hero.group(0) if hero else ""
    # 워드마크는 장식 — 실제 글자로 두면 접근성 대비 검사에 걸리므로 CSS 의사 요소(data-text)로 그린다
    if f'<div class="hero-wordmark" aria-hidden="true" data-text="{app["title"]}" style="--word-vw:{app["wordmark_vw"]}"></div>' not in hero_html:
        fail(f"{tag} 첫 화면 시그니처 워드마크 없음(장식은 data-text 의사 요소로)")
    css = CSS.read_text(encoding="utf-8")
    m = re.search(r"@keyframes riseIn \{([^}]*\})", css)
    if not m or "opacity" in m.group(1):
        fail("첫 화면 폰(LCP) 등장 애니메이션이 투명도를 바꿈 — LCP 가 늦어진다")
    if len(re.findall(r'class="in-blur[ "]', hero_html)) < 2:
        fail(f"{tag} 제목 줄별 blur-rise 등장 없음")
    slots = re.findall(r'<div class="stack-slot" style="--i:\d">\s*<article class="fcard', html)
    if len(slots) != 4:
        fail(f"{tag} 쌓이는 기능 카드 슬롯 {len(slots)}개 (4개여야 함)")
    # 스크롤 연출: 무대(hero-stage)와 자막, cine.js(defer). 긴 활주로 높이는 JS 가 cine-on 을 달 때만 (JS 없으면 정적 첫 화면)
    if '<div class="hero-stage">' not in hero_html or 'class="hero-caption"' not in hero_html:
        fail(f"{tag} 첫 화면 연출 무대·자막 없음")
    if not any(t == "script" and a.get("src") == "/assets/js/cine.js" and "defer" in a for t, a in p.attrs_all):
        fail(f"{tag} cine.js(defer) 없음")
    css_all = re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css_all):
        if "--runway" in body and "height" in body and ".cine-on" not in sel:
            fail(f"연출 활주로 높이가 cine-on 없이 걸림: {sel.strip()}")
    if '<div class="page-grain" aria-hidden="true"></div>' not in html:
        fail(f"{tag} 종이 질감 레이어 없음")
    for sec in ("try", "audience", "features", "faq"):
        m = re.search(rf'<section id="{sec}".*?</h2>', html, re.S)
        if not m or 'class="eyebrow"' not in m.group(0):
            fail(f"{tag} {sec} 구역 제목 위에 eyebrow 없음")


def check_try_frames():
    """청음 맛보기의 소리 프레임 4장은 모두 같은 배경(음정 카테고리 #b6c6d8)이어야 한다 — 상태마다 색이 바뀌면 안 됨."""
    from PIL import Image
    for app in APPS:
        if not app["mascot"]:
            continue
        for name in build.TRY_POSES:
            im = Image.open(ROOT / app["assets"].lstrip("/") / "img" / "poses" / f"try-{name}.webp").convert("RGB")
            w, h = im.size
            for x, y in ((3, 3), (w - 4, 3), (3, h - 4), (w - 4, h - 4)):
                px = im.getpixel((x, y))
                if max(abs(a - b) for a, b in zip(px, (0xB6, 0xC6, 0xD8))) > 6:
                    fail(f"{app['name']} try-{name}.webp 배경이 음정 카테고리 색이 아님: {px}")
                    break


def check_zh_store_order():
    """중국어 페이지는 기기와 상관없이 App Store 먼저 — 기기별 강조 규칙은 zh 를 빼고 걸어야 한다."""
    css = CSS.read_text(encoding="utf-8")
    for sel in re.findall(r"([^{}]*\.os-(?:android|ios)[^{}]*)\{", css):
        for part in sel.split(","):
            if ".os-" in part and ':not([lang^="zh"])' not in part:
                fail(f"기기별 스토어 강조가 중국어 페이지에도 걸림: {part.strip()}")


def check_reveal_needs_js():
    """등장 애니메이션은 <html class="js"> 일 때만 숨긴다 — JS 가 없으면 내용이 처음부터 보여야 한다."""
    css = CSS.read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if ".reveal" in sel and "opacity: 0" in body and not all(part.strip().startswith(".js ") for part in sel.split(",")):
            fail(f"JS 없이도 숨겨지는 reveal 규칙: {sel.strip()}")


def check_mascot(app, lang, html):
    """마스코트 그림은 앱 원본 소리여야 한다 (생성 그림은 생김새가 달라 사용자 반려). 소리는 Pitch Academy 에만 있다."""
    srcs = re.findall(r'<img class="(?:hero|cta)-sori" src="([^"]+)"', html)
    if app["mascot"]:
        if len(srcs) != 2 or any(s != f"{app['assets']}/img/sori.webp" for s in srcs):
            fail(f"[{app['name']}/{lang}] 히어로·CTA 마스코트가 sori.webp 가 아님: {srcs}")
    elif srcs or re.search(r'sori[\w-]*\.(?:webp|png|webm|mov)|class="[^"]*\bsori|data-sori|/img/poses/', html):
        fail(f"[{app['name']}/{lang}] 소리가 없는 앱인데 페이지에 소리가 있음")


def check_mascot_matches_app():
    from PIL import Image, ImageChops, ImageStat
    if not APP_SORI.exists():
        notes.append(f"앱 원본 소리 그림이 없어 비교를 건너뜀: {APP_SORI}")
        return
    site = Image.open(ROOT / PA["assets"].lstrip("/") / "img" / "sori.webp").convert("RGBA")
    app = Image.open(APP_SORI).convert("RGBA")
    app = app.crop(app.getbbox())
    a, b = site.resize((64, 64)), app.resize((64, 64))
    diff = sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 4
    if diff > 6:
        fail(f"sori.webp 가 앱 원본과 다름 (평균 차이 {diff:.1f})")


# Dailick 페이지에 쓰면 안 되는 말과 까닭
DAILICK_FORBIDDEN = {
    "데일릭": "다른 출원인의 상표 '데일릭 (DAILIQ)' 심사 결과를 아직 모른다(앱 저장소 store/listing_ko.md 1절)",
    "듣고 따기": "첫 버전에 없는 기능이다(다음 업데이트)", "채보": "첫 버전에 없는 기능이다(다음 업데이트)",
    "광고": "넣을지 정하는 중이라 있다고도 없다고도 쓰지 않는다",
    "₩": "가격은 스토어가 보여 준다", "$": "가격은 스토어가 보여 준다", "원/월": "가격은 스토어가 보여 준다",
    "Absolute Ear": "다른 앱", "Pitch Academy": "다른 앱", "피치 아카데미": "다른 앱",
}
DAILICK_SECTIONS = ["hero", "ring", "features", "audience", "faq", "cta", "footer"]


def check_dailick():
    """Dailick 소개: 한국어 한 쪽. 12키 링, 앱 화면 6장, 출시 예정 표시, 방침·약관 링크는 두 쪽을 올린 뒤에만."""
    rel, a_ = "Dailick/index.html", DL["assets"]
    path = ROOT / rel
    if not path.exists():
        fail(f"{rel} 없음")
        return
    html, p, tag = path.read_text(encoding="utf-8"), parse(path), "[Dailick]"
    text = "".join(p.text) + "".join(p.title_text) + "".join(a.get("content") or "" for t, a in p.attrs_all if t == "meta")
    for w, why in DAILICK_FORBIDDEN.items():
        if w in text:
            fail(f"{tag} 쓰면 안 되는 말 '{w}': {why}")
    head = next((a for t, a in p.attrs_all if t == "html"), {})
    if head.get("lang") != "ko":
        fail(f"{tag} <html lang> = {head.get('lang')}")
    if "lang.js" in html or "data-lang=" in html or "hreflang=" in html:
        fail(f"{tag} 한국어뿐인 페이지에 언어 바꾸기가 있음")
    metas = {(a.get("property") or a.get("name")): a.get("content") for t, a in p.attrs_all if t == "meta"}
    links = {a.get("rel"): a.get("href") for t, a in p.attrs_all if t == "link"}
    for k in ("description", "og:title", "og:description", "og:image", "og:url", "twitter:card"):
        if not metas.get(k):
            fail(f"{tag} meta {k} 없음")
    if links.get("canonical") != SITE + DL["base"] or metas.get("og:url") != SITE + DL["base"]:
        fail(f"{tag} canonical·og:url 오류")
    img = (metas.get("og:image") or "").replace(SITE, "")
    if not img.startswith(a_ + "/") or not (ROOT / img.lstrip("/")).exists():
        fail(f"{tag} og:image 가 없거나 이 앱의 이미지가 아님: {img}")
    ids = [i for i in re.findall(r'<(?:section|footer)[^>]*\bid="([\w-]+)"', html)]
    if ids != DAILICK_SECTIONS:
        fail(f"{tag} 구역 순서/개수 불일치: {ids}")
    stores = [h for h in p.links if "apps.apple.com" in h or "play.google.com" in h]
    if not DL["released"] and (stores or html.count('<span class="store-soon">') != 2 or "apple-itunes-app" in metas):
        fail(f"{tag} 출시 전에는 스토어 링크 없이 '출시 예정' 두 곳(첫 화면·마지막)만: {stores}")
    # 방침·약관: 두 쪽이 다 올라간 뒤에만 링크한다(먼저 걸면 404)
    has = [f"Dailick/{n}.html" in build.POLICY_PAGES for n in ("PrivacyPolicy", "TermsOfService")]
    linked = [f"/Dailick/{n}" in p.links for n in ("PrivacyPolicy", "TermsOfService")]
    if DL["policy"] != all(has) or linked != [DL["policy"]] * 2:
        fail(f"{tag} 방침·약관 쪽(있음 {has}), 아래쪽 링크({linked}), build.DAILICK['policy']({DL['policy']})가 서로 맞지 않음")
    if "mailto:tigerstone1263@gmail.com" not in p.links or "Google LLC" not in text or "Apple Inc." not in text:
        fail(f"{tag} 문의 메일이나 스토어 상표 고지 없음")
    if not 5 <= html.count("<details") <= 7 or "Dailick Pro" not in text:
        fail(f"{tag} FAQ 개수나 구독 안내가 맞지 않음")
    for src in p.scripts:
        if src and src.startswith(("http:", "https:", "//")):
            fail(f"{tag} 외부 스크립트: {src}")
    if any(not a.get("aria-label") for t, a in p.attrs_all if t == "nav"):
        fail(f"{tag} aria-label 없는 nav")
    # 링: 12칸, 앱과 같은 순서, 모두 키보드로 누를 수 있고 읽히는 이름이 있다
    cells = [a for t, a in p.attrs_all if t == "g" and "rk" in (a.get("class") or "").split()]
    if len(cells) != 12 or any(a.get("role") != "button" or a.get("tabindex") != "0" or not a.get("aria-label") for a in cells):
        fail(f"{tag} 12키 링 칸이 12개가 아니거나 버튼으로 읽히지 않음 ({len(cells)}개)")
    m = re.search(r'<script type="application/json" id="ring-data">(.*?)</script>', html, re.S)
    if not m or [k["k"] for k in json.loads(m.group(1))["keys"]] != [k["k"] for k in json.loads(build.DAILICK_KEYS.read_text(encoding="utf-8"))["keys"]]:
        fail(f"{tag} 링 자료가 keys.json 과 다름")
    css = "".join(re.sub(r"/\*.*?\*/", "", (ROOT / a_.lstrip("/") / "css" / "dailick.css").read_text(encoding="utf-8"), flags=re.S))
    if re.search(r"gradient|backdrop-filter", css):
        fail(f"{tag} 그라데이션·블러 장식 사용 (흑백·평면 톤 유지)")
    from PIL import Image
    for t, a in p.attrs_all:
        src = a.get("src") or ""
        if t == "img" and "/img/shots/" in src:
            f = ROOT / src.lstrip("/")
            if not src.startswith(f"{a_}/img/shots/ko/") or not f.exists():
                fail(f"{tag} 앱 화면이 없거나 다른 앱 것임: {src}")
                continue
            im = Image.open(f)
            if (a.get("srcset") is None and im.size != (int(a["width"]), int(a["height"]))) or f.stat().st_size > 250_000:
                fail(f"{tag} {f.name} 크기 {im.size}·{f.stat().st_size // 1000}KB (태그의 크기와 같고 250KB 이하)")


# 만드는 중인 앱의 소개 페이지 어디에도 쓰면 안 되는 말과 까닭(앱마다 더 있는 것은 build.INTROS 의 forbidden)
INTRO_FORBIDDEN = {
    "₩": "가격은 정해지지 않았고, 정해지면 스토어가 보여 준다", "$": "가격은 정해지지 않았고, 정해지면 스토어가 보여 준다",
    "작곡": "어느 앱에도 없는 기능이다",
}
INTRO_SECTIONS = ["hero", "features", "faq", "cta", "footer"]


def check_intro(app, lang):
    """만드는 중인 앱의 소개: 앱 화면은 그 앱 것, 스토어 링크 없이 '출시 예정', 방침·약관 링크 없음(쪽이 아직 없다)."""
    rel, a_ = build.out_file(app["base"], lang), app["assets"]
    path, tag = ROOT / rel, f"[{app['name']}/{lang}]"
    if not path.exists():
        fail(f"{rel} 없음")
        return
    html, p = path.read_text(encoding="utf-8"), parse(path)
    text = "".join(p.text) + "".join(p.title_text) + "".join(a.get("content") or "" for t, a in p.attrs_all if t == "meta")
    for w, why in {**INTRO_FORBIDDEN, **app["forbidden"]}.items():
        if w in text:
            fail(f"{tag} 쓰면 안 되는 말 '{w}': {why}")
    head = next((a for t, a in p.attrs_all if t == "html"), {})
    if head.get("lang") != HTML_LANG[lang] or head.get("data-base") != app["base"]:
        fail(f"{tag} <html lang/data-base> = {head}")
    if len(build.langs(app)) == 1 and ("lang.js" in html or "data-lang=" in html or "hreflang=" in html):
        fail(f"{tag} 한 언어뿐인 페이지에 언어 바꾸기가 있음")
    metas = {(a.get("property") or a.get("name")): a.get("content") for t, a in p.attrs_all if t == "meta"}
    links = {a.get("rel"): a.get("href") for t, a in p.attrs_all if t == "link"}
    for k in ("description", "og:title", "og:description", "og:image", "og:url", "twitter:card"):
        if not metas.get(k):
            fail(f"{tag} meta {k} 없음")
    url = SITE + build.lang_path(app["base"], lang)
    if links.get("canonical") != url or metas.get("og:url") != url:
        fail(f"{tag} canonical·og:url 오류")
    from PIL import Image
    img = (metas.get("og:image") or "").replace(SITE, "")
    if not img.startswith(a_ + "/") or not (ROOT / img.lstrip("/")).exists():
        fail(f"{tag} og:image 가 없거나 이 앱의 이미지가 아님: {img}")
    elif Image.open(ROOT / img.lstrip("/")).size != (1200, 630):
        fail(f"{tag} og:image 가 1200×630 이 아님")
    ids = re.findall(r'<(?:section|footer)[^>]*\bid="([\w-]+)"', html)
    if ids != INTRO_SECTIONS:
        fail(f"{tag} 구역 순서/개수 불일치: {ids}")
    stores = [h for h in p.links if "apps.apple.com" in h or "play.google.com" in h]
    if app["released"]:  # 스토어에 있는 앱: 첫 화면과 마지막에 스토어 버튼 두 개씩, App Store 배너, 상표 고지
        want = sorted([f"https://apps.apple.com/app/id{app['app_store_id']}"] * 2 +
                      [build.play_url(app, z) for z in ("hero", "footer-cta")])
        if sorted(stores) != want or '<span class="store-soon">' in html:
            fail(f"{tag} 스토어 버튼이 첫 화면·마지막에 두 개씩이 아니거나 주소가 다름: {stores}")
        if metas.get("apple-itunes-app") != f"app-id={app['app_store_id']}" or "Google LLC" not in text or "Apple Inc." not in text:
            fail(f"{tag} App Store 배너나 스토어 상표 고지가 없음")
    elif stores or html.count('<span class="store-soon">') != 2 or "apple-itunes-app" in metas:
        fail(f"{tag} 출시 전에는 스토어 링크 없이 '만드는 중' 두 곳(첫 화면·마지막)만: {stores}")
    # 방침·약관: build.INTROS 의 links 에 적은 것만 건다. 사이트 안의 주소는 파일이 있어야 한다
    listed = [href for _, href in app["links"]]
    for h in p.links:
        if ("PrivacyPolicy" in h or "TermsOfService" in h or h.endswith(".html")) and h not in listed:
            fail(f"{tag} build.INTROS 의 links 에 없는 문서 링크: {h}")
    for href in listed:
        if href not in p.links or (href.startswith("/") and not (ROOT / href.lstrip("/")).exists()):
            fail(f"{tag} 아래쪽 링크가 없거나 가리키는 파일이 없음: {href}")
    if "mailto:tigerstone1263@gmail.com" not in p.links:
        fail(f"{tag} 문의 메일 없음")
    if html.count("<details") != app["faq"] or html.count('<article class="fcard') != len(app["features"]):
        fail(f"{tag} FAQ·기능 카드 개수가 build.INTROS 와 다름")
    for src in p.scripts:
        if src and src.startswith(("http:", "https:", "//")):
            fail(f"{tag} 외부 스크립트: {src}")
    if any(not a.get("aria-label") for t, a in p.attrs_all if t == "nav"):
        fail(f"{tag} aria-label 없는 nav")
    shots = [a for t, a in p.attrs_all if t == "img" and "/img/shots/" in (a.get("src") or "")]
    if len(shots) != 2 + len(app["features"]):
        fail(f"{tag} 앱 화면 {len(shots)}장 (첫 화면 2장 + 기능 카드마다 1장이어야 함)")
    for a in shots:
        src = a["src"]
        f = ROOT / src.lstrip("/")
        if not src.startswith(f"{a_}/img/shots/{lang}/") or not f.exists():
            fail(f"{tag} 앱 화면이 없거나 다른 앱 것임: {src}")
            continue
        im = Image.open(f)
        if im.size != (int(a["width"]), int(a["height"])) or f.stat().st_size > 250_000:
            fail(f"{tag} {f.name} 크기 {im.size}·{f.stat().st_size // 1000}KB (태그의 크기와 같고 250KB 이하)")
        if app["wide"] != (im.width > im.height):
            fail(f"{tag} {f.name} 방향이 build.INTROS 의 wide({app['wide']})와 다름")
    if any(a.get("alt") is None for t, a in p.attrs_all if t == "img"):
        fail(f"{tag} alt 없는 img")


def check_intro_css():
    css = re.sub(r"/\*.*?\*/", "", (ROOT / "assets" / "css" / "intro.css").read_text(encoding="utf-8"), flags=re.S)
    if re.search(r"gradient|backdrop-filter|#[0-9a-fA-F]{3,8}\b|rgb", css):
        fail("[intro.css] 색·그라데이션·블러를 더함 (페이지의 색은 앱 화면에서만 나온다)")


def check_hidden():
    """숨긴 앱의 페이지는 검색에 나오지 않게 noindex 가 있고, 보이는 앱의 페이지에는 없다. 스토어에 나온 앱은 숨기지 않는다."""
    mark = '<meta name="robots" content="noindex">'
    for g in (*APPS, DL, *INTROS):
        if build.hidden(g) and g["released"]:
            fail(f"[{g['name']}] 스토어에 나온 앱인데 hidden 이다 — build.py 에서 hidden 을 지우고 스튜디오 소개 문장에 더한다")
        for lang in build.langs(g):
            html = (ROOT / build.out_file(g["base"], lang)).read_text(encoding="utf-8")
            if (mark in html) != build.hidden(g):
                fail(f"[{g['name']}/{lang}] noindex 가 hidden({build.hidden(g)})과 맞지 않음")


def check_sitemap():
    f = ROOT / "sitemap.xml"
    if not f.exists():
        fail("sitemap.xml 없음")
        return
    xml = f.read_text(encoding="utf-8")
    want = [SITE + build.lang_path(g["base"], l) for g in build.GROUPS if not build.hidden(g) for l in build.langs(g)]
    single = [SITE + p for p in build.SINGLE_URL_PAGES]
    want += single
    if sorted(re.findall(r"<loc>([^<]+)</loc>", xml)) != sorted(want):
        fail(f"sitemap 주소 불일치: {re.findall(r'<loc>([^<]+)</loc>', xml)}")
    for url in want:
        if f"<loc>{url}</loc>" not in xml:
            fail(f"sitemap 에 {url} 없음")
    for block in re.findall(r"<url>(.*?)</url>", xml, re.S):
        if any(f"<loc>{url}</loc>" in block for url in single):  # 한 주소에 두 언어가 있어 언어별 주소가 없다
            continue
        alts = dict(re.findall(r'hreflang="([^"]+)" href="([^"]+)"', block))
        one = [g for g in build.GROUPS if len(build.langs(g)) == 1 and f"<loc>{SITE}{g['base']}</loc>" in block]
        if one:  # 언어가 하나뿐이라 가리킬 다른 언어가 없다
            if alts:
                fail(f"sitemap: {one[0]['name']} 은 한 언어뿐인데 hreflang 이 있음: {sorted(alts)}")
            continue
        if set(alts) != {"ko", "en", "zh-Hans", "x-default"}:
            fail(f"sitemap hreflang 불완전: {sorted(alts)}")
    if not (ROOT / "robots.txt").exists():
        fail("robots.txt 없음")


STUDIO_FORBIDDEN = ["작곡", "compos", "作曲", "创作", "나리", "₩", "$"]
SORI_CLIPS = ["idle", "listen", "celebrate", "wave"]


def check_studio(lang, rel):
    """루트(TigerStone1263) 페이지: 주소 메타, AE 로 가는 길, 스토어 버튼, 금지 표현, 연출 뼈대."""
    path = ROOT / rel
    if not path.exists():
        fail(f"[root/{lang}] {rel} 없음")
        return
    html = path.read_text(encoding="utf-8")
    p = parse(path)
    tag = f"[root/{lang}]"
    html_tag = next((a for t, a in p.attrs_all if t == "html"), {})
    if html_tag.get("lang") != HTML_LANG[lang] or html_tag.get("data-base") != "/":
        fail(f"{tag} <html lang/data-base> = {html_tag}")
    want = {"ko": SITE + "/", "en": SITE + "/en/", "zh-Hans": SITE + "/zh/", "x-default": SITE + "/"}
    alts = {a.get("hreflang"): a.get("href") for t, a in p.attrs_all if t == "link" and a.get("rel") == "alternate"}
    if alts != want:
        fail(f"{tag} hreflang 불일치: {alts}")
    links = {a.get("rel"): a.get("href") for t, a in p.attrs_all if t == "link"}
    if links.get("canonical") != want[HTML_LANG[lang]]:
        fail(f"{tag} canonical 오류: {links.get('canonical')}")
    metas = {(a.get("property") or a.get("name")): a.get("content") for t, a in p.attrs_all if t == "meta"}
    for k in ("description", "og:title", "og:description", "og:image", "og:url"):
        if not metas.get(k):
            fail(f"{tag} meta {k} 없음")
    img = (metas.get("og:image") or "").replace(SITE, "")
    if not img.startswith("/assets/") or not (ROOT / img.lstrip("/")).exists():
        fail(f"{tag} og:image 가 루트 전용 이미지가 아님: {img}")
    if not "".join(p.title_text).strip():
        fail(f"{tag} title 없음")
    # 앱으로 가는 길: 앱마다 카드 하나 — 같은 언어의 앱 페이지, 스토어 버튼 2개(utm studio) 또는 출시 예정
    cards = re.findall(r'<article class="app-card[^"]*".*?</article>', html, re.S)
    shown = [a for a in (*APPS, DL, *INTROS) if not build.hidden(a)]
    if len(cards) != len(shown):
        fail(f"{tag} 앱 카드 {len(cards)}개 ({len(shown)}개여야 함)")
    # 숨긴 앱(build 의 hidden): 첫 화면 어디에도 이름과 링크가 없다
    for app in (*APPS, DL, *INTROS):
        if build.hidden(app) and (f'"{app["base"]}' in html or app["title"] in html):
            fail(f"{tag} 숨긴 앱 {app['title']} 이 첫 화면에 보임")
    # 만드는 중인 앱: 그 언어 페이지가 있으면 그리로, 없으면 있는 언어 페이지로 보내며 그 언어를 밝힌다. 스토어 버튼 없이 '출시 예정'
    for app in INTROS:
        if build.hidden(app):
            continue
        to = lang if lang in build.langs(app) else build.langs(app)[0]
        card = next((c for c in cards if f'href="{build.lang_path(app["base"], to)}"' in c), "")
        if not card or (f'hreflang="{HTML_LANG[to]}"' in card) != (to != lang):
            fail(f"{tag} {app['title']} 카드가 없거나 가는 곳의 언어 표시(hreflang)가 틀림")
        elif app["released"] and not (card.count('class="store-btn ') == 2 and f"id{app['app_store_id']}" in card
                                      and app["play_id"] in card and "utm_campaign%3Dstudio" in card
                                      and '<span class="store-soon">' not in card):
            fail(f"{tag} {app['title']} 카드: 스토어 버튼 두 개(App Store, Play utm studio)가 아님")
        elif not app["released"] and ("store-btn " in card or '<span class="store-soon">' not in card):
            fail(f"{tag} {app['title']} 카드: 출시 전 앱은 '만드는 중'만")
        elif f'src="{app["assets"]}/img/app-icon.png"' not in card or app["title"] not in card:
            fail(f"{tag} {app['title']} 카드에 그 앱의 아이콘이나 이름이 없음")
    # Dailick 은 한국어 페이지 하나다: 다른 언어 카드는 한국어라고 밝히고(hreflang) 그리로 보낸다
    dl = next((c for c in cards if f'href="{DL["base"]}"' in c), "")
    if build.hidden(DL):
        pass
    elif not dl or ('hreflang="ko"' in dl) != (lang != "ko"):
        fail(f"{tag} Dailick 카드가 없거나 한국어 페이지 표시(hreflang)가 틀림")
    elif not DL["released"] and ("store-btn " in dl or '<span class="store-soon">' not in dl):
        fail(f"{tag} Dailick 카드: 출시 전 앱은 '출시 예정'만")
    for app in APPS:
        if build.hidden(app):
            continue
        card = next((c for c in cards if f'href="{build.lang_path(app["base"], lang)}"' in c), "")
        if not card:
            fail(f"{tag} 같은 언어 {app['title']} 페이지로 가는 카드 없음")
            continue
        app_store, play = store_ids(app)
        btns = re.findall(r'<a class="store-btn[^"]*".*?</a>', card, re.S)
        if app["released"]:
            if len(btns) != 2 or not all("btn-roll__chip" in b for b in btns):
                fail(f"{tag} {app['title']} 카드 스토어 버튼 {len(btns)}개 (굴러가는 알약 2개여야 함)")
            if not (play in card and "utm_campaign%3Dstudio" in card and app_store in card):
                fail(f"{tag} {app['title']} 카드 스토어 링크(Play utm studio·App Store) 없음")
        elif btns or '<span class="store-soon">' not in card:
            fail(f"{tag} {app['title']} 카드: 출시 전 앱은 '출시 예정'만")
    if "mailto:tigerstone1263@gmail.com" not in p.links:
        fail(f"{tag} 문의 메일 링크 없음")
    text = "".join(p.text)
    for w in STUDIO_FORBIDDEN:
        if w in text:
            fail(f"{tag} 금지 표현: {w}")
    if "Google LLC" not in text or "Apple Inc." not in text:
        fail(f"{tag} 스토어 상표 고지 없음")
    for src in p.scripts:
        if src and src.startswith(("http:", "https:", "//")):
            fail(f"{tag} 외부 스크립트: {src}")
    if any(not a.get("aria-label") for t, a in p.attrs_all if t == "nav"):
        fail(f"{tag} aria-label 없는 nav")
    for t, a in p.attrs_all:
        if t == "a" and a.get("data-lang") and not a.get("lang"):
            fail(f"{tag} 언어 링크에 lang 속성 없음: {a.get('href')}")
    # 연출 뼈대: 무대, 흩어지는 세 덩이 글자 Tiger·Stone·1263(장식이라 aria-hidden, h1 에 aria-label), 장면 3개, 소리 자리 2곳
    if '<section id="stage" class="stage" data-scene="0">' not in html:
        fail(f"{tag} 스크롤 무대 없음")
    if not re.search(r'<h1 class="mark" aria-label="TigerStone1263">', html) or html.count('class="mark-part') != 3:
        fail(f"{tag} TigerStone1263 글자 무대(세 덩이) 없음")
    for deco in ("iris", "big-num", "staff", "rings", "route", "marquee"):
        if not re.search(rf'<(?:div|svg) class="{deco}" aria-hidden="true"', html):
            fail(f"{tag} 장식 도형 {deco} 이 없거나 aria-hidden 이 아님")
    if html.count('class="line"') != 5:
        fail(f"{tag} 오선이 다섯 줄이 아님")
    if "© TigerStone1263" not in html or re.search(r"(?<![\w.@/])tigerstone(?![\w.@])", text):
        fail(f"{tag} 스튜디오 이름은 TigerStone1263 으로 쓴다")
    if len(re.findall(r'<li class="scene scene-\d">', html)) != 3:
        fail(f"{tag} 장면 3개가 아님")
    for spot in ("stage", "card"):
        if f'data-sori="{spot}"' not in html:
            fail(f"{tag} 소리 자리({spot}) 없음")
    # 소리 카드 자리는 Pitch Academy 카드 안에만(소리는 Pitch Academy 마스코트)
    pa_card = next((c for c in cards if 'href="' + build.lang_path(PA["base"], lang) + '"' in c), "")
    if 'data-sori="card"' not in pa_card:
        fail(f"{tag} 소리 카드 자리가 Pitch Academy 카드 밖에 있음")
    # 스크롤 무대의 앱 화면은 Pitch Academy 것이고, 무대에 그 앱 이름이 적혀 있어야 한다
    if re.search(r'/img/shots/', html) and not all(m == PA["assets"] for m in re.findall(r'(/[\w/]+?)/img/shots/', html)):
        fail(f"{tag} 스크롤 무대에 Pitch Academy 가 아닌 앱 화면")
    if not re.search(r'<p class="scene-app">[^<\s][^<]*</p>', html):
        fail(f"{tag} 스크롤 무대에 앱 이름 표시(scene-app) 없음")
    if html.count('class="sori-still"') != 2:
        fail(f"{tag} 소리 정지 그림(동작 줄이기·재생 실패 대비) 없음")
    if '<script src="/assets/js/studio.js" defer></script>' not in html:
        fail(f"{tag} studio.js(defer) 없음")
    for other in STUDIO_PAGES:
        if other != lang and f"/shots/{other}/" in html:
            fail(f"{tag} 다른 언어({other}) 앱 화면을 쓴다")
    banner = [a for t, a in p.attrs_all if t == "div" and a.get("id") == "lang-banner"]
    if (lang == "ko") != bool(banner):
        fail(f"{tag} 언어 안내 띠는 한국어 루트에만")
    if lang == "ko":
        for target in ("en", "zh"):
            if not any(t == "a" and a.get("data-lang") == target and a.get("href") == f"/{target}/" for t, a in p.attrs_all):
                fail(f"{tag} 안내 띠에 {target} 링크 없음")


def check_studio_assets():
    css = re.sub(r"/\*.*?\*/", "", STUDIO_CSS.read_text(encoding="utf-8"), flags=re.S)
    if re.search(r"radial-gradient|linear-gradient|conic-gradient|backdrop-filter|text-shadow", css):
        fail("studio.css: 그라데이션·블러 배경·글로우 사용 (흑백·평면 톤 유지)")
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if ".reveal" in sel and "opacity: 0" in body and not all(part.strip().startswith(".js ") for part in sel.split(",")):
            fail(f"studio.css: JS 없이도 숨겨지는 reveal 규칙: {sel.strip()}")
        if "height" in body and "svh" in body and ".stage" in sel and ".cine-on" not in sel:
            fail(f"studio.css: 활주로 높이가 cine-on 없이 걸림: {sel.strip()}")
        # 등장 애니메이션(fill both)이 스크롤로 바꾸는 투명도를 덮어쓰지 않게: 같은 규칙에 둘 다 두지 않는다
        if "animation:" in body and "var(--split" in body:
            fail(f"studio.css: 스크롤 투명도와 등장 애니메이션이 같은 요소에: {sel.strip()}")
    for sel in re.findall(r"([^{}]*\.os-(?:android|ios)[^{}]*)\{", css):
        for part in sel.split(","):
            if ".os-" in part and ':not([lang^="zh"])' not in part:
                fail(f"studio.css: 기기별 스토어 강조가 중국어 페이지에도 걸림: {part.strip()}")
    for name in SORI_CLIPS:
        for ext in ("webm", "mov"):
            f = ROOT / "assets" / "media" / f"sori-{name}.{ext}"
            if not f.exists():
                fail(f"소리 영상 없음: {f.relative_to(ROOT)}")
            elif f.stat().st_size > 260_000:
                fail(f"소리 영상 {f.name} {f.stat().st_size // 1000}KB (260KB 이하)")


PRIVACY = "AbsoluteEar/PrivacyPolicy.html"
TERMS = "AbsoluteEar/TermsOfService.html"
# 개인정보처리방침이 밝혀야 하는 받는 곳과 그 회사 정책 주소(링크로 걸려 있어야 한다)
POLICY_PROVIDERS = {
    "Google Firebase": "https://firebase.google.com/support/privacy",
    "Google AdMob": "https://policies.google.com/technologies/partner-sites",
    "RevenueCat": "https://www.revenuecat.com/privacy",
    "Amplitude": "https://amplitude.com/privacy",
    "Microsoft Clarity": "https://www.microsoft.com/privacy/privacystatement",
    "Meta App Events": "https://www.facebook.com/privacy/policy/",
    "Shorebird": "https://shorebird.dev/privacy",
}
# 앱(기존 앱 줄기) pubspec 의 패키지 → 개인정보처리방침에 나와야 하는 이름. 앱 저장소가 이 맥에 있을 때만 본다
APP_PUBSPEC = Path.home() / "abp" / "absolute_ear" / "pubspec.yaml"
SDK_DISCLOSURE = {
    "firebase_auth": "Firebase Authentication",
    "cloud_firestore": "Cloud Firestore",
    "firebase_messaging": "Firebase Cloud Messaging",
    "firebase_analytics": "Google Analytics for Firebase",
    "google_mobile_ads": "Google AdMob",
    "purchases_flutter": "RevenueCat",
    "amplitude_flutter": "Amplitude",
    "clarity_flutter": "Microsoft Clarity",
    "facebook_app_events": "Meta App Events",
    "shorebird_code_push": "Shorebird",
    "play_install_referrer": "install referrer",
}
# Pitch Academy: 소개 페이지 없이 정책 두 쪽만 둔다. 근거가 되는 앱 저장소는 ~/abp/pitch_academy
PA_PRIVACY = "PitchAcademy/PrivacyPolicy.html"
PA_TERMS = "PitchAcademy/TermsOfService.html"
# 스토어에 나가는 것은 출시 줄기(~/abp/pitch_academy-r103)다. 있으면 그쪽 pubspec 을 근거로 삼는다(main 은 옛 패키지가 남아 있다)
PA_PUBSPEC = next((p for p in (Path.home() / "abp" / "pitch_academy-r103" / "pubspec.yaml",
                               Path.home() / "abp" / "pitch_academy" / "pubspec.yaml") if p.exists()),
                  Path.home() / "abp" / "pitch_academy" / "pubspec.yaml")
# Pitch Academy 는 시창(마이크)과 블루투스 MIDI 가 있다. 방침이 그 권한을 어떻게 쓰는지 밝혀야 한다
PA_SDK_DISCLOSURE = {**SDK_DISCLOSURE, "record": "Microphone (sight-singing)", "flutter_midi_command": "Bluetooth MIDI",
                     "home_widget": "home-screen widget"}
# 받는 곳 이름 → 그 SDK 패키지. 앱 pubspec 에서 빠진 SDK 는 방침에 없어도 된다(예: Meta SDK 를 빼기로 한 경우)
PROVIDER_PACKAGE = {"Google Firebase": "firebase_core", "Google AdMob": "google_mobile_ads", "RevenueCat": "purchases_flutter",
                    "Amplitude": "amplitude_flutter", "Microsoft Clarity": "clarity_flutter",
                    "Meta App Events": "facebook_app_events", "Shorebird": "shorebird_code_push"}
# 받는 곳 항목 밖(요약·제3자 제공·자동 수집 절)에서 그 회사를 가리키는 말. SDK 를 뺐으면 이 말도 없어야 한다
PROVIDER_WORD = {"Meta App Events": r"\bMeta\b|facebook"}
# 앱마다: 방침·약관 주소, 방침 제목, 약관 주소(방침이 링크해야 한다), 앱 pubspec, pubspec 패키지 → 방침에 나와야 하는 말
POLICY_APPS = [
    {"name": "Absolute Ear", "privacy": PRIVACY, "terms": TERMS, "terms_url": "/AbsoluteEar/TermsOfService",
     "pubspec": APP_PUBSPEC, "sdk": SDK_DISCLOSURE},
    {"name": "Pitch Academy", "privacy": PA_PRIVACY, "terms": PA_TERMS, "terms_url": "/PitchAcademy/TermsOfService",
     "pubspec": PA_PUBSPEC, "sdk": PA_SDK_DISCLOSURE},
]
# 지난 정책의 틀린 문장("기기에만 두고 수집하지 않는다")·템플릿 표기, 다른 앱 이름.
# Pitch Academy 쪽에는 Absolute Ear 방침에서 옮겨 오면 틀리는 말(마이크를 쓰지 않는다, 친선전)도 막는다
POLICY_FORBIDDEN = {
    PRIVACY: ["not collected by me", "privacypolicytemplate", "Real Absolute Pitch", "Pitch Academy", "피치 아카데미"],
    TERMS: ["Real Absolute Pitch", "Pitch Academy"],
    PA_PRIVACY: ["not collected by me", "privacypolicytemplate", "Real Absolute Pitch", "Absolute Ear", "AbsoluteEar",
                 "camera or microphone", "카메라, 마이크 권한을 요청하지", "friendly match", "친선전"],
    PA_TERMS: ["Real Absolute Pitch", "Absolute Ear", "AbsoluteEar"],
}
# 이용약관의 사용자 콘텐츠 조항(스토어 UGC 정책: 금지 콘텐츠·무관용·신고·차단·조치). 앱 화면 이름은 "Report"·"Block"
TERMS_UGC = ['id="user-content"', "User Content and Conduct", "Prohibited content", "Prohibited conduct",
             "zero tolerance", '"Report"', '"Block"', "Measures", "permanently banning", "tigerstone1263@gmail.com"]


def check_policy_pages():
    """앱 폴더의 정책 페이지는 _dev/policy 원본의 빌드 결과(바이트 그대로)다. 원본만 고치고 빌드한다.
    루트 정책 파일(옛 앱·스토어 등록이 여는 주소)은 바꾸지 않는다 — check_policy_files 가 해시로 지킨다."""
    for dst, src in build.POLICY_PAGES.items():
        out = ROOT / dst
        if not src.exists():
            fail(f"정책 원본 없음: {src.relative_to(ROOT)}")
            continue
        if not out.exists() or out.read_bytes() != src.read_bytes():
            fail(f"{dst} 이 원본 {src.relative_to(ROOT)} 과 다름 (python3 _dev/build.py 를 돌릴 것)")
        html = src.read_text(encoding="utf-8")
        for w in POLICY_FORBIDDEN.get(dst, []):
            if w in html:
                fail(f"{dst} 에 쓰면 안 되는 문구: {w}")
        ids = set(re.findall(r'\bid="([^"]+)"', html))
        for anchor in re.findall(r'href="#([^"]+)"', html):
            if anchor not in ids:
                fail(f"{dst} 의 쪽 안 링크 #{anchor} 가 가리키는 곳이 없음")
    for app in POLICY_APPS:
        check_policy_content(app)


def check_policy_content(app):
    """한 앱의 방침·약관 원본이 갖춰야 하는 것: 제목, 받는 곳과 정책 링크, 계정 삭제 안내, 약관 링크, 사용자 콘텐츠 조항."""
    PRIVACY, TERMS = app["privacy"], app["terms"]  # 아래 메시지가 그 앱의 주소를 말하게
    privacy_src, terms_src = build.POLICY_PAGES[PRIVACY], build.POLICY_PAGES[TERMS]
    if not privacy_src.exists() or not terms_src.exists():
        return  # 원본 없음은 check_policy_pages 가 이미 알렸다
    privacy = privacy_src.read_text(encoding="utf-8")
    p = Page()
    p.feed(privacy)
    text = " ".join("".join(p.text).split())
    title = f"{app['name']} Privacy Policy"
    if "".join(p.title_text).strip() != title or '<html lang="en">' not in privacy:
        fail(f"{PRIVACY}: 제목({title})·lang 오류")
    deps = None
    if app["pubspec"].exists():
        deps = set(re.findall(r"^  ([a-z0-9_]+):", app["pubspec"].read_text(encoding="utf-8"), re.M))
    for name, url in POLICY_PROVIDERS.items():
        if deps is not None and PROVIDER_PACKAGE[name] not in deps:
            # 앱이 뺀 SDK 를 방침이 아직 말하면 틀린 방침이다(이름·정책 링크, Meta 는 회사 이름만 나와도)
            if name in text or url in p.links or re.search(PROVIDER_WORD.get(name, r"(?!)"), text):
                fail(f"{PRIVACY}: 앱 pubspec 에 {PROVIDER_PACKAGE[name]} 가 없는데 방침이 {name} 을 말함")
            continue
        if name not in text or url not in p.links:
            fail(f"{PRIVACY}: 받는 곳 {name} 이 없거나 정책 링크({url})가 없음")
    # 계정 삭제 안내: Google Play 는 앱 없이도 삭제를 요청할 수 있는 웹 안내를 요구한다(#delete-account 를 콘솔에 적는다)
    if 'id="delete-account"' not in privacy or 'href="#delete-account"' not in privacy:
        fail(f"{PRIVACY}: 계정 삭제 구역(#delete-account)이나 첫 화면의 바로가기가 없음")
    for need in ("Account Management", "Delete Account", "Without the app", "not deleted automatically",
                 "does not cancel a subscription"):
        if need not in text:
            fail(f"{PRIVACY}: 계정 삭제 안내에 '{need}' 가 없음")
    if "mailto:tigerstone1263@gmail.com" not in " ".join(p.links) or app["terms_url"] not in p.links:
        fail(f"{PRIVACY}: 문의 메일 링크나 이용약관 링크({app['terms_url']})가 없음")
    for lang_id in ('<article id="ko" lang="ko">', '<article id="en" lang="en">'):
        if lang_id not in privacy:
            fail(f"{PRIVACY}: 한국어판·영어판 구역({lang_id})이 없음")
    terms = terms_src.read_text(encoding="utf-8")
    if "<title>Terms of Service</title>" not in terms:
        fail(f"{TERMS}: 탭 제목이 Terms of Service 가 아님")
    for need in TERMS_UGC:
        if need not in terms:
            fail(f"{TERMS}: 사용자 콘텐츠 조항에 '{need}' 가 없음")
    if f"anything you post in {app['name']} " not in terms:
        fail(f"{TERMS}: 사용자 콘텐츠 조항이 이 앱({app['name']})을 가리키지 않음")


def check_policy_matches_app():
    """앱 저장소(기존 앱 줄기)가 이 맥에 있으면, pubspec 이 쓰는 수집·전송 SDK 가 개인정보처리방침에 모두 나오는지 본다
    (예전 방침은 RevenueCat·Amplitude·Clarity·Meta 를 빠뜨렸다)."""
    for app in POLICY_APPS:
        src = build.POLICY_PAGES[app["privacy"]]
        if not app["pubspec"].exists() or not src.exists():
            continue
        deps = set(re.findall(r"^  ([a-z0-9_]+):", app["pubspec"].read_text(encoding="utf-8"), re.M))
        privacy = src.read_text(encoding="utf-8")
        for pkg, name in app["sdk"].items():
            if pkg in deps and name not in privacy:
                fail(f"{app['privacy']}: 앱이 쓰는 {pkg} 를 밝히지 않음('{name}' 없음)")


def check_policy_placeholders():
    """원본에 남은 소유자 결정 자리([OWNER DECISION: …], <mark>). 평소에는 알리기만 하고 --publish 면 실패한다
    (main 에 올리면 바로 공개되므로, 머지 전에 --publish 로 한 번 더 돌린다)."""
    left = []
    for dst, src in build.POLICY_PAGES.items():
        if not src.exists():
            continue
        html = src.read_text(encoding="utf-8")
        n = html.count(build.POLICY_PLACEHOLDER)
        if n or "<mark" in html:
            left.append(f"{dst} {n}곳" + ("" if n else "(<mark> 남음)"))
    if not left:
        return
    msg = "정책 페이지에 소유자 결정 자리가 남음: " + ", ".join(left)
    if "--publish" in sys.argv:
        fail(msg + " — 채운 뒤 게시할 것")
    else:
        notes.append(msg + " (게시 전 --publish 로 확인)")


def check_policy_dates():
    """공고일·시행일. 방침 12절은 '시행 7일 전까지 알린다', 약관은 '불리한 변경은 30일 전에 알린다'고 약속한다.
    늘 보는 것: 방침 한국어판·영어판과 약관의 공고일이 같고, 방침 시행일은 공고 7일 뒤 이후, 약관 시행일은 30일 뒤 이후.
    --publish 면 공고일이 오늘(머지해 공개하는 날)인지도 본다. 늦게 공개하면 날짜를 함께 고친다(RUNBOOK 7절)."""
    import datetime as dt
    check_new_app_policy_dates()
    policy = (DEV / "policy" / "PrivacyPolicy.html").read_text(encoding="utf-8")
    terms = (DEV / "policy" / "TermsOfService.html").read_text(encoding="utf-8")

    def iso(label, text):
        m = re.findall(label + r"\s*(\d{4}-\d{2}-\d{2})", text)
        return dt.date.fromisoformat(m[0]) if len(m) == 1 else None

    def long_date(label, text):
        m = re.findall(label + r"\s*([A-Z][a-z]+ \d{1,2}, \d{4})", text)
        return dt.datetime.strptime(m[0], "%B %d, %Y").date() if len(m) == 1 else None

    found = {
        "방침 공고일(한)": iso("공고일:", policy), "방침 시행일(한)": iso("시행일:", policy),
        "방침 공고일(영)": iso("Announced:", policy), "방침 시행일(영)": iso("Effective:", policy),
        "약관 공고일": long_date("Date of announcement:", terms), "약관 시행일": long_date("Effective date:", terms),
    }
    missing = [k for k, v in found.items() if v is None]
    if missing:
        fail("정책 날짜를 하나로 읽지 못함: " + ", ".join(missing))
        return
    announced = found["방침 공고일(한)"]
    if found["방침 공고일(영)"] != announced or found["약관 공고일"] != announced:
        fail(f"공고일이 서로 다름: 방침(한) {announced} / 방침(영) {found['방침 공고일(영)']} / 약관 {found['약관 공고일']}")
    if found["방침 시행일(영)"] != found["방침 시행일(한)"]:
        fail(f"방침 시행일이 한국어판과 영어판에서 다름: {found['방침 시행일(한)']} / {found['방침 시행일(영)']}")
    if found["방침 시행일(한)"] < announced + dt.timedelta(days=7):
        fail(f"방침 시행일 {found['방침 시행일(한)']} 이 공고일 {announced} 의 7일 뒤보다 이름(방침 12절)")
    if found["약관 시행일"] < announced + dt.timedelta(days=30):
        fail(f"약관 시행일 {found['약관 시행일']} 이 공고일 {announced} 의 30일 뒤보다 이름(약관의 30일 전 공지)")
    # 공개된 판(origin/main)과 같은 방침·약관은 이미 그 공고일로 공개된 것이라 오늘이 아니어도 된다.
    # 예전에는 방침을 한 번 공개하고 나면 다음 날부터 다른 것을 게시할 때마다 이 검사가 막았다
    if ("--publish" in sys.argv and announced != dt.date.today()
            and policy_changed_since_published("_dev/policy/PrivacyPolicy.html", "_dev/policy/TermsOfService.html")):
        fail(f"공고일 {announced} 이 오늘({dt.date.today()})이 아님 — 공개하는 날로 공고일·시행일을 함께 고칠 것(RUNBOOK 7절)")


def policy_changed_since_published(*paths):
    """[paths](저장소 기준 경로)가 공개된 판(origin/main)과 다른가. 공개된 판을 알 수 없으면(git·원격 없음) 다르다고 본다
    (모를 때는 날짜 검사를 건너뛰지 않는다)."""
    import subprocess
    try:
        r = subprocess.run(["git", "diff", "--quiet", "origin/main", "--", *paths], cwd=ROOT, capture_output=True)
    except OSError:
        return True
    return r.returncode != 0


def check_new_app_policy_dates():
    """Pitch Academy 는 새 앱이라 첫 방침·약관이다(이전 판이 없어 '7일·30일 전 공지'는 걸리지 않는다).
    날짜 자리가 아직 소유자 결정으로 남아 있으면 넘어간다(check_policy_placeholders 가 알리고 --publish 에서 막는다).
    채워졌으면: 방침 한국어판·영어판과 약관의 공고일이 같고, 시행일이 한국어판·영어판에서 같으며 공고일보다 이르지 않다."""
    import datetime as dt
    policy_src, terms_src = build.POLICY_PAGES[PA_PRIVACY], build.POLICY_PAGES[PA_TERMS]
    if not policy_src.exists() or not terms_src.exists():
        return
    policy, terms = policy_src.read_text(encoding="utf-8"), terms_src.read_text(encoding="utf-8")
    lines = [ln for ln in (policy + terms).splitlines()
             if re.match(r"\s*(<p[^>]*>)?(공고일:|시행일:|Announced:|Effective:|Date of announcement:|Effective date:)", ln)]
    if len(lines) != 6:
        fail(f"{PA_PRIVACY}·{PA_TERMS}: 공고일·시행일 줄이 6개가 아님({len(lines)}개)")
        return
    if any(build.POLICY_PLACEHOLDER in ln for ln in lines):
        return

    def one(pattern, text, fmt):
        m = re.findall(pattern, text)
        try:
            return dt.datetime.strptime(m[0], fmt).date() if len(m) == 1 else None
        except ValueError:
            return None

    found = {
        "방침 공고일(한)": one(r"공고일:\s*(\d{4}-\d{2}-\d{2})", policy, "%Y-%m-%d"),
        "방침 시행일(한)": one(r"시행일:\s*(\d{4}-\d{2}-\d{2})", policy, "%Y-%m-%d"),
        "방침 공고일(영)": one(r"Announced:\s*(\d{4}-\d{2}-\d{2})", policy, "%Y-%m-%d"),
        "방침 시행일(영)": one(r"Effective:\s*(\d{4}-\d{2}-\d{2})", policy, "%Y-%m-%d"),
        "약관 공고일": one(r"Date of announcement:\s*([A-Z][a-z]+ \d{1,2}, \d{4})", terms, "%B %d, %Y"),
        "약관 시행일": one(r"Effective date:\s*([A-Z][a-z]+ \d{1,2}, \d{4})", terms, "%B %d, %Y"),
    }
    missing = [k for k, v in found.items() if v is None]
    if missing:
        fail(f"{PA_PRIVACY}·{PA_TERMS}: 정책 날짜를 하나로 읽지 못함: " + ", ".join(missing))
        return
    announced = found["방침 공고일(한)"]
    # 방침과 약관은 따로 고친다(2026-12 방침만 개정). 공고일은 문서마다 본다: 방침은 한국어판과 영어판이 같아야 한다
    if found["방침 공고일(영)"] != announced:
        fail(f"Pitch Academy 방침 공고일이 한국어판과 영어판에서 다름: {announced} / {found['방침 공고일(영)']}")
    if found["방침 시행일(영)"] != found["방침 시행일(한)"]:
        fail(f"Pitch Academy 방침 시행일이 한국어판과 영어판에서 다름: {found['방침 시행일(한)']} / {found['방침 시행일(영)']}")
    if found["방침 시행일(한)"] < announced:
        fail(f"Pitch Academy 방침 시행일 {found['방침 시행일(한)']} 이 공고일 {announced} 보다 이름")
    if found["약관 시행일"] < found["약관 공고일"]:
        fail(f"Pitch Academy 약관 시행일 {found['약관 시행일']} 이 공고일 {found['약관 공고일']} 보다 이름")
    # 개정판(이전 방침 보관본이 있다)은 방침 12절대로 시행 7일 전까지 알린다. 보관본은 방침이 링크해야 한다
    archives = sorted(d for d in build.POLICY_PAGES if re.fullmatch(r"PitchAcademy/PrivacyPolicy-\d{4}-\d{2}-\d{2}\.html", d))
    if archives:
        if found["방침 시행일(한)"] < announced + dt.timedelta(days=7):
            fail(f"Pitch Academy 방침 시행일 {found['방침 시행일(한)']} 이 공고일 {announced} 의 7일 뒤보다 이름(방침 12절)")
        for d in archives:
            if f'href="/{d[:-5]}' not in policy:
                fail(f"Pitch Academy 방침이 이전 방침 보관본(/{d[:-5]})을 링크하지 않음")
    # 처음 공개하거나 고쳐서 다시 공개하는 날에는 공고일이 그날이어야 한다(Absolute Ear 와 같은 규칙)
    if ("--publish" in sys.argv and announced != dt.date.today()
            and policy_changed_since_published("_dev/policy/PitchAcademy")):
        fail(f"Pitch Academy 공고일 {announced} 이 오늘({dt.date.today()})이 아님 — 공개하는 날로 공고일·시행일을 함께 고칠 것")


def resolve(url_path):
    """GitHub Pages 가 그 주소에 내주는 파일. 끝이 / 면 index.html, 확장자가 없으면 .html 을 붙인다."""
    rel = url_path.split("#")[0].split("?")[0].lstrip("/")
    if rel == "" or rel.endswith("/"):
        return ROOT / rel / "index.html"
    f = ROOT / rel
    if "." not in rel.rsplit("/", 1)[-1]:
        return f.with_name(f.name + ".html")
    return f


def check_internal_refs():
    """만든 페이지 안의 모든 내부 주소(href·src·srcset·data-frame-*)가 실제 파일로 열려야 한다. 404 구제 목록도 같다."""
    files = list(STUDIO_PAGES.values()) + all_app_pages() + ["get/index.html", "AbsoluteEar/get/index.html", "404.html"] \
        + list(build.POLICY_PAGES) + build.STATIC_PAGES
    for rel in files:
        html = (ROOT / rel).read_text(encoding="utf-8")
        refs = re.findall(r'(?:href|src|data-frame-[a-z]+)="(/[^"/][^"]*|/)"', html)
        for srcset in re.findall(r'srcset="([^"]+)"', html):
            refs += [part.strip().split(" ")[0] for part in srcset.split(",")]
        for ref in refs:
            if ref.startswith("//"):
                continue
            if not resolve(ref).exists():
                fail(f"[{rel}] 열리지 않는 내부 주소: {ref}")
    known = build.known_paths(build.GROUPS)
    m = re.search(r"var KNOWN = (\[.*?\]);", (ROOT / "404.html").read_text(encoding="utf-8"))
    if not m or json.loads(m.group(1)) != known:
        fail("404.html 의 구제 목록이 build.known_paths 와 다름")
    for k in known:
        if not resolve(k).exists():
            fail(f"404 구제 목록의 주소가 열리지 않음: {k}")


def check_naran_intro():
    """나란 소개 쪽은 한 파일에 두 언어가 있다. 한쪽만 고치거나 스토어에 적은 주소가 깨지는 것을 막는다."""
    html = (ROOT / "Naran" / "index.html").read_text(encoding="utf-8")
    body = html.split("<body>", 1)[1]
    pairs = re.findall(r'<span lang="ko">(.*?)</span>(<span lang="en">(.*?)</span>)?', body, re.S)
    for ko, en, text in pairs:
        if not en or not text.strip():
            fail(f"[Naran] 영어가 없는 문구: {ko[:30]}")
        elif re.search(r"[가-힣]", text):
            fail(f"[Naran] 영어 자리에 한국어가 있음: {text[:30]}")
    if len(re.findall(r'<span lang="en">', body)) != len(pairs):
        fail("[Naran] 한국어가 없는 영어 문구가 있음")
    if body.count('class="tag"') != len(re.findall(r"<div><h2>", body.split('class="in say"', 1)[1].split("</section>", 1)[0])):
        fail("[Naran] 방의 이름표와 설명의 수가 다름")
    if 'id="delete-account"' not in body:
        fail("[Naran] Google Play에 적는 #delete-account 자리가 없음")
    if "mailto:tigerstone1263@gmail.com" not in body:
        fail("[Naran] 문의 메일이 없음")


def check_zh_spacing():
    d = {f"{g['name']}.{k}": v for g in build.GROUPS
         if "zh" in build.langs(g)
         for k, v in json.loads((g["strings"] / "zh.json").read_text(encoding="utf-8")).items()}
    for k, v in d.items():
        if re.search(r"[\u4e00-\u9fff，、。](</span>)? (<span[^>]*>)?[\u4e00-\u9fff]", v):
            fail(f"[zh] {k}: 한자 사이에 공백")


def check_string_keys():
    for g in build.GROUPS:
        check_string_keys_in(g["strings"], build.langs(g))


def check_string_keys_in(folder, langs):
    keys = {}
    for lang in langs:
        f = folder / f"{lang}.json"
        if f.exists():
            keys[lang] = set(json.loads(f.read_text(encoding="utf-8")))
        else:
            fail(f"문구 파일 없음: {lang}.json")
    base = keys.get("ko", set())
    for lang, k in keys.items():
        if k != base:
            fail(f"[{lang}] 키 불일치: 빠짐 {sorted(base - k)} / 남음 {sorted(k - base)}")


def temp_site(tmp):
    """빌드에 필요한 것만 임시 폴더로 복사하고, 고치지 않은 상태로는 빌드가 성공하는지 먼저 확인한다
    (필요한 파일이 빠져 엉뚱한 이유로 실패하면 '실패해야 하는' 검사가 거짓 통과한다)."""
    import shutil
    import subprocess
    shutil.copytree(DEV, tmp / "_dev")
    shutil.copytree(ROOT / "assets", tmp / "assets")
    for app in (*APPS, DL):
        shutil.copytree(ROOT / app["name"], tmp / app["name"])
    for name in json.loads((DEV / "policy_hashes.json").read_text()):
        shutil.copy(ROOT / name, tmp / name)
    r = subprocess.run([sys.executable, str(tmp / "_dev" / "build.py")], capture_output=True, text=True)
    if r.returncode != 0:
        fail("임시 폴더 빌드가 그대로도 실패함: " + (r.stderr.strip().splitlines() or ["?"])[-1])
        return False
    for f in [tmp / rel for rel in all_app_pages()]:
        f.unlink()
    return True


def check_build_rejects_missing_key():
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if not temp_site(tmp):
            return
        f = tmp / "_dev" / "apps" / "AbsoluteEar" / "strings" / "en.json"
        if not f.exists():
            fail("빌드 키 누락 검사: en.json 없음")
            return
        d = json.loads(f.read_text(encoding="utf-8"))
        d.pop("hero_title")
        f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        r = subprocess.run([sys.executable, str(tmp / "_dev" / "build.py")], capture_output=True)
        if r.returncode == 0:
            fail("문구 키가 빠져도 빌드가 성공함")


def check_icons():
    """루트 파비콘·홈 화면 아이콘은 스튜디오 것(TigerStone 호랑이)이고, 앱 아이콘과 같으면 안 된다.
    (사이트가 AE 하나였을 때 만든 AE 아이콘이 루트에 남아 모든 페이지 탭에 AE 가 떴다 — 2026-11-22 사용자 지적)"""
    from PIL import Image
    for name, size in (("favicon.png", 64), ("apple-touch-icon.png", 180)):
        root = ROOT / name
        if not root.exists() or Image.open(root).size != (size, size):
            fail(f"루트 {name} 가 없거나 {size}px 가 아님")
            continue
        for app in (*APPS, DL, *INTROS):
            f = ROOT / app["assets"].lstrip("/") / "img" / name
            if not f.exists() or Image.open(f).size != (size, size):
                fail(f"{app['name']} {name} 가 없거나 {size}px 가 아님")
            elif f.read_bytes() == root.read_bytes():
                fail(f"루트 {name} 가 {app['title']} 아이콘과 같음 (루트는 스튜디오 아이콘)")
    for rel in STUDIO_PAGES.values():
        html = (ROOT / rel).read_text(encoding="utf-8")
        if 'rel="icon" type="image/png" href="/favicon.png"' not in html or 'rel="apple-touch-icon" href="/apple-touch-icon.png"' not in html:
            fail(f"[root] {rel} 가 스튜디오 파비콘을 쓰지 않음")


def check_get_page():
    f = ROOT / "AbsoluteEar" / "get" / "index.html"
    if not f.exists():
        fail("AbsoluteEar/get/index.html 없음")
        return
    old = ROOT / "get" / "index.html"
    if not old.exists() or old.read_bytes() != f.read_bytes():
        fail("옛 QR 주소 get/index.html 이 AbsoluteEar/get/index.html 과 다름 (build.py 가 복사)")
    html = f.read_text(encoding="utf-8")
    for need in ("apps.apple.com/app/id6739764701", "id=com.tigerstone.AbsoluteEar", 'name="robots" content="noindex"'):
        if need not in html:
            fail(f"get/index.html 에 {need} 없음")
    if re.search(r'<script[^>]+src=', html):
        fail("get/index.html 에 외부 스크립트")
    # 설치 안내의 앱 그림·탭 아이콘은 Absolute Ear 아이콘(루트 /apple-touch-icon.png 는 스튜디오 호랑이)
    if 'src="/AbsoluteEar/assets/img/apple-touch-icon.png"' not in html or 'href="/AbsoluteEar/assets/img/favicon.png"' not in html:
        fail("get/index.html 의 앱 그림·파비콘이 Absolute Ear 아이콘이 아님")
    qr = ROOT / "AbsoluteEar" / "assets" / "img" / "qr-get.svg"
    if not qr.exists() or "<svg" not in qr.read_text(encoding="utf-8"):
        fail("AbsoluteEar/assets/img/qr-get.svg 없음")


def check_node_tests():
    import subprocess
    for t in ("test_eartest.js", "test_eartest_dom.js", "test_os.js", "test_cine.js", "test_404.js", "test_studio.js", "test_ring.js"):
        r = subprocess.run(["node", str(DEV / t)], capture_output=True, text=True)
        if r.returncode != 0:
            fail((r.stdout.strip() or r.stderr.strip().splitlines()[-1]) + f" ({t})")


def check_lang_js():
    import subprocess
    r = subprocess.run(["node", str(DEV / "test_lang.js")], capture_output=True, text=True)
    if r.returncode != 0:
        fail(r.stdout.strip() or r.stderr.strip())


CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
LAYOUTS = [(360, 1), (360, 1.15), (320, 1), (320, 1.15), (390, 1.15), (768, 1), (1024, 1), (1280, 1), (1440, 1)]


def check_layout():
    """실제 Chrome 으로 언어 × 폭마다 글자 넘침·가로 스크롤·배지 튀어나옴을 측정한다."""
    import html as htmllib
    import re
    import socket
    import subprocess
    import tempfile
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
    server = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "-b", "127.0.0.1"],
                              cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import time; time.sleep(0.8)
        targets = [(f"{app['name']}/{lang}", build.lang_path(app["base"], lang)) for app in APPS for lang in build.LANGS] + \
                  [("Dailick/ko", DL["base"])] + \
                  [(f"{app['name']}/{l}", build.lang_path(app["base"], l)) for app in INTROS for l in build.langs(app)] + \
                  [(f"root/{lang}", build.lang_path("/", lang)) for lang in STUDIO_PAGES] + \
                  [(f"policy/{Path(dst).with_suffix('').as_posix()}", "/" + dst) for dst in build.POLICY_PAGES] + \
                  [(f"static/{Path(rel).with_suffix('').as_posix()}", "/" + rel) for rel in build.STATIC_PAGES] + \
                  [("static/Naran/index en", "/Naran/index.html?lang=en")]
        for lang, path in targets:
            for w, scale in LAYOUTS:
                url = f"http://127.0.0.1:{port}/_dev/layout_check.html?w={w}&p={path}&scale={scale}"
                out = ""
                for _ in range(2):  # 헤드리스 Chrome 이 가끔 멈추면 한 번 더
                    with tempfile.TemporaryDirectory() as prof:
                        try:
                            out = subprocess.run([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={prof}",
                                                  "--lang=ko-KR", "--virtual-time-budget=8000", "--dump-dom", url],
                                                 capture_output=True, text=True, timeout=60).stdout
                        except subprocess.TimeoutExpired:
                            out = ""
                    if '<pre id="result">' in out and "pending" not in out:
                        break
                m = re.search(r'<pre id="result">(.*?)</pre>', out, re.S)
                res = htmllib.unescape(m.group(1)) if m else "결과 없음"
                if res == "pending" or res == "결과 없음":
                    fail(f"[{lang} {w}px x{scale}] 레이아웃 측정 실패")
                    continue
                for item in json.loads(res):
                    fail(f"[{lang} {w}px x{scale}] {item}")
    finally:
        server.terminate()


def check_build_requires_all_langs():
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if not temp_site(tmp):
            return
        (tmp / "_dev" / "apps" / "AbsoluteEar" / "strings" / "zh.json").unlink()
        r = subprocess.run([sys.executable, str(tmp / "_dev" / "build.py")], capture_output=True)
        if r.returncode == 0:
            fail("언어 JSON 이 없어도 빌드가 성공함")
        if any((tmp / rel).exists() for rel in all_app_pages()):
            fail("빌드가 실패했는데 일부 언어 html 을 써 버림")


def check_build_requires_policy_sources():
    """정책 원본이 없으면 빌드가 실패하고, 아무 파일도 쓰지 않아야 한다(옛 정책 사본이 그대로 남아 게시되지 않게)."""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if not temp_site(tmp):
            return
        stale = b"stale policy copy"
        for dst in build.POLICY_PAGES:
            (tmp / dst).write_bytes(stale)
        (tmp / "_dev" / "policy" / "TermsOfService.html").unlink()
        r = subprocess.run([sys.executable, str(tmp / "_dev" / "build.py")], capture_output=True)
        if r.returncode == 0:
            fail("정책 원본이 없어도 빌드가 성공함")
        if any((tmp / rel).exists() for rel in all_app_pages()) or \
                any((tmp / dst).read_bytes() != stale for dst in build.POLICY_PAGES):
            fail("정책 원본이 없어 빌드가 실패했는데 일부 파일을 써 버림")


def main():
    check_policy_files()
    check_policy_pages()
    check_policy_matches_app()
    check_policy_placeholders()
    check_policy_dates()
    check_internal_refs()
    check_naran_intro()
    check_build_requires_all_langs()
    check_build_requires_policy_sources()
    check_lang_js()
    check_node_tests()
    check_get_page()
    check_icons()
    check_string_keys()
    check_zh_spacing()
    check_build_rejects_missing_key()
    for lang, rel in STUDIO_PAGES.items():
        check_studio(lang, rel)
    check_studio_assets()
    for app in APPS:
        for lang, rel in pages(app).items():
            p = check_page(app, lang, rel)
            if p:
                check_lang_meta(app, lang, p)
                check_meta(app, lang, p)
                check_lang_banner(app, lang, p)
                check_design(app, lang, p, (ROOT / rel).read_text(encoding="utf-8"))
        check_shot_resolution(app)
    check_dailick()
    for app in INTROS:
        for lang in build.langs(app):
            check_intro(app, lang)
    check_intro_css()
    check_hidden()
    check_sitemap()
    check_mascot_matches_app()
    check_reveal_needs_js()
    check_zh_store_order()
    check_try_frames()
    if "--no-layout" not in sys.argv:
        check_layout()
    for n in notes:
        print("참고: " + n)
    if errors:
        print("\n".join(errors))
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
