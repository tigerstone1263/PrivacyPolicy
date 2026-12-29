"""문구 JSON 을 템플릿에 채워 페이지 묶음(루트·앱 폴더)마다 언어별 index.html 을 만든다.

템플릿의 {{key}} 는 문구 JSON 값으로, {{@name}} 은 아래 계산값으로 채운다.
JSON 에 없는 키가 템플릿(또는 계산값이 쓰는 문구)에 있으면 KeyError 로 빌드를 멈춘다.
같이 만드는 것: 앱 폴더의 정책 페이지(_dev/policy 원본 복사), 옛 /get/ 사본, sitemap.xml, 404.html(대소문자 틀린 주소 구제).
"""
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "_dev"
LANGS = ("ko", "en", "zh")
HREFLANG = {"ko": "ko", "en": "en", "zh": "zh-Hans"}
SITE = "https://tigerstone1263.com"
# App Store Connect 의 provider token(개발자 계정 하나에 하나). ct(캠페인)는 pt 와 함께여야 집계되므로 없으면 태그를 달지 않는다.
APP_STORE_PT = None

# 앱마다 한 묶음. 템플릿(_dev/template.html)과 공용 CSS·JS(/assets/)는 함께 쓰고, 문구·앱 화면·아이콘·스토어 정보만 다르다.
# released=False 인 앱은 스토어 버튼 자리에 '출시 예정'을 두고 스토어 주소·App Store 배너·설치 QR 을 넣지 않는다
# (스토어에 아직 없는 주소로 보내지 않으려고). 출시하는 날 True 로 바꾸고 빌드한다.
# mascot=True 인 앱만 소리(Pitch Academy 마스코트)를 첫 화면·청음 맛보기·마지막 구역에 둔다.
# hidden=True 인 앱은 아직 내보이지 않는다(소유자 결정 2026-12-29: 스토어에 나온 앱과 심사 중인 Pitch Academy 만 보인다).
# 스튜디오 첫 화면의 카드·앱 이름 띠·소개 문장과 sitemap 에서 빠지고, 그 앱의 페이지에는 검색에 나오지 않게 noindex 가 붙는다.
# 페이지와 방침·약관 주소는 그대로 열린다 — 스토어 심사와 앱이 그 주소를 쓴다. 내보일 때는 hidden 을 지우고
# 스튜디오 문구(_dev/studio/strings)의 description 에 앱을 더한다. 스토어에 나온 앱을 숨겨 두면 check_site.py 가 막는다.
APPS = [
    {
        "name": "PitchAcademy", "title": "Pitch Academy",
        "base": "/PitchAcademy/", "assets": "/PitchAcademy/assets",
        "template": DEV / "template.html", "strings": DEV / "apps" / "PitchAcademy" / "strings",
        "app_store_id": "6834616378", "play_id": "com.tigerstone.pitchacademy",
        "released": False, "mascot": True, "qr": False, "theme_color": "#2c3048",
        # 첫 화면 큰 글자(워드마크) 크기. 'Absolute Ear' 가 19.5vw 에 꼭 맞으므로 Chrome 으로 잰 글자 폭 비율로 줄인다
        # (Pretendard 700, 자간 -0.075em: Absolute Ear 511.8px / Pitch Academy 608.7px @100px)
        "wordmark_vw": 16.4,
    },
    {
        "name": "AbsoluteEar", "title": "Absolute Ear",
        "base": "/AbsoluteEar/", "assets": "/AbsoluteEar/assets",
        "template": DEV / "template.html", "strings": DEV / "apps" / "AbsoluteEar" / "strings",
        "app_store_id": "6739764701", "play_id": "com.tigerstone.AbsoluteEar",
        "released": True, "mascot": False, "qr": True, "theme_color": "#2c3048",
        "wordmark_vw": 19.5,
    },
    {
        "name": "ChordCrush", "title": "Chord Crush",
        "base": "/ChordCrush/", "assets": "/ChordCrush/assets",
        "template": DEV / "template.html", "strings": DEV / "apps" / "ChordCrush" / "strings",
        # 스토어에 아직 등록하지 않아 App Store 번호가 없다. 출시하는 날 채운다
        "app_store_id": None, "play_id": None,
        "released": False, "mascot": False, "qr": False, "theme_color": "#2c3048",
        "wordmark_vw": 19.3,  # 글자 폭 515.4px @100px
        "hidden": True,
    },
]
APP = {a["name"]: a for a in APPS}


def app_store_url(app, zone):
    url = f"https://apps.apple.com/app/id{app['app_store_id']}"
    if APP_STORE_PT:
        return f"{url}?pt={APP_STORE_PT}&ct=homepage-{zone}"
    return url


def play_url(app, zone):
    return (f"https://play.google.com/store/apps/details?id={app['play_id']}"
            f"&referrer=utm_source%3Dhomepage%26utm_medium%3Dweb%26utm_campaign%3D{zone}")


ARROW = ('<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
         'stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M12 5l7 7-7 7"/></svg>')


def roll_button(cls, href, label, aria):
    """글자가 굴러 바뀌고 화살표 칩이 도는 알약 버튼 (MotionSites text-roll). 두 번째 글자는 장식이라 aria-hidden."""
    return (f'<a class="{cls} btn-roll" href="{href}" aria-label="{aria}">'
            f'<span class="btn-roll__label"><span class="btn-roll__inner"><span>{label}</span>'
            f'<span aria-hidden="true">{label}</span></span></span>'
            f'<span class="btn-roll__chip" aria-hidden="true">{ARROW}</span></a>')


def badges(app, s, zone):
    """스토어 버튼: 공식 배지 대신 흑백 텍스트 버튼(로고 없음 — 상표 지침상 로고는 공식 배지에서만 쓴다).
    아직 스토어에 없는 앱은 링크 없는 '출시 예정' 표시 하나(문구 soon_label)."""
    if not app["released"]:
        return f'<span class="store-soon">{s["soon_label"]}</span>'
    apple = roll_button("store-btn store-btn--apple", app_store_url(app, zone), "App Store", s["badge_apple_alt"])
    play = roll_button("store-btn store-btn--play", play_url(app, zone), "Google Play", s["badge_play_alt"])
    return apple + play  # 모든 언어 App Store 먼저 (zh 는 spec 상 필수)


def hero_lines(title):
    """첫 화면 제목을 줄마다 blur-rise 로 차례로 올린다 (250ms 에서 시작, 줄마다 170ms 간격)."""
    lines = title.split("<br>")
    return "".join(f'<span class="in-blur h1-line" style="--d:{250 + i * 170}ms">{ln}</span>' for i, ln in enumerate(lines))


# 묶음의 한국어 페이지에만 넣는 언어 안내 띠. 문구는 안내받을 사람의 언어로 쓴다.
LANG_BANNER = """<div id="lang-banner" class="lang-banner" hidden>
  <p data-for="en" lang="en">This page is also available in English. <a class="lang-banner-link" href="{base}en/" lang="en" data-lang="en">View in English →</a></p>
  <p data-for="zh" lang="zh-Hans">本页面也有中文版。<a class="lang-banner-link" href="{base}zh/" lang="zh-Hans" data-lang="zh">查看中文版 →</a></p>
  <button type="button" class="lang-banner-close" aria-label="닫기 / Close">×</button>
</div>"""

# 루트: TigerStone1263 스튜디오 페이지. 스크롤 무대의 앱 화면은 소리가 나오는 Pitch Academy 의 언어별 캡처다.
STUDIO = {
    "name": "TigerStone1263",
    "base": "/",
    "assets": "/assets",
    "shots": "/PitchAcademy/assets/img/shots",
    "template": DEV / "studio" / "template.html",
    "strings": DEV / "studio" / "strings",
}
# Dailick: 음감 훈련 앱이 아니라 릭 연습 앱이라 청음 맛보기 대신 12키 링을 둔다 → 템플릿이 따로다(껍데기 CSS·JS 는 함께 쓴다).
# 앱이 한국어뿐이고 대한민국에만 내므로 페이지도 한국어 하나다(langs).
# policy: /Dailick/PrivacyPolicy·TermsOfService 를 POLICY_PAGES 에 더하는 날 True 로 바꾸면 아래쪽에 두 링크가 생긴다
# (앱 저장소 docs/release-checklist.md 5절: 전문가 검토를 마치기 전에는 올리지 않는다).
DAILICK = {
    "name": "Dailick", "title": "Dailick",
    "base": "/Dailick/", "assets": "/Dailick/assets", "langs": ("ko",),
    "template": DEV / "apps" / "Dailick" / "template.html", "strings": DEV / "apps" / "Dailick" / "strings",
    "app_store_id": None, "play_id": "com.tigerstone.dailick",
    "released": False, "policy": False, "theme_color": "#ffffff", "wordmark_vw": 30, "hidden": True,
}
# 12키 링의 자료: 앱이 그린 그대로의 악보 외곽선(assets/web/notation.html)과 음 높이(viewLick). 순서는 앱의 링과 같다
# (다시 만들 때: 앱의 viewLick·toScore 가 낸 12키 ABC 를 앱의 assets/web/notation.html draw(id, abc, 330) 에 넣어 나온 외곽선을 모은다)
# 앱 화면(assets/img/shots/ko)은 앱 저장소 main 526097c 를 440×956(담기만 440×766) 3배로 띄워 찍고 폭 720 으로 줄인 것이다.
# 앱 아이콘이 아직 없어 assets/img 의 아이콘 세 개는 사이트용 임시 표시(오선 위 음표 하나)다 — 아이콘이 정해지면 바꾼다
DAILICK_KEYS = DEV / "apps" / "Dailick" / "keys.json"


# 만드는 중인 앱의 소개 페이지. 틀(_dev/intro_template.html)과 /assets/css/intro.css 를 함께 쓰고, 문구와 앱 화면만 다르다.
# 스토어에 아직 없고 출시일도 정하지 않았으므로 스토어 버튼 자리는 모두 '만드는 중'이고(문구 soon_label, 첫 화면 카드는
# 스튜디오 문구 making_label), 방침·약관 쪽은 없다(앱을 스토어에 올릴 때 만든다).
#   key: 스튜디오 첫 화면 카드 문구의 머리말(<key>_line·_desc·_more)
#   wide: 가로로 하는 게임이면 True(휴대폰 틀 대신 가로 화면 틀)
#   hero: 첫 화면에 놓는 앱 화면 두 장(앞, 뒤). features: 기능 카드마다 앱 화면 한 장. (파일 이름, 폭, 높이)
#   faq: 자주 묻는 질문 개수
#   forbidden: 이 페이지에 쓰면 안 되는 말과 까닭(check_site.py 가 막는다)
#   app_store_id·play_id: 이미 스토어에 있는 앱만 적는다 — 그러면 '만드는 중' 자리에 스토어 버튼 두 개가 놓인다
#   links: 아래쪽에 더 두는 링크 (문구 키, 주소). 방침·약관처럼 이 틀 밖에 이미 있는 쪽을 가리킨다
def intro(name, title, key, langs, wordmark_vw, hero, features, faq, forbidden, wide=False,
          app_store_id=None, play_id=None, links=(), hidden=False):
    return {
        "name": name, "title": title, "key": key, "base": f"/{name}/", "assets": f"/{name}/assets", "langs": langs,
        "template": DEV / "intro_template.html", "strings": DEV / "apps" / name / "strings",
        "app_store_id": app_store_id, "play_id": play_id, "released": bool(app_store_id and play_id),
        "theme_color": "#ffffff", "wordmark_vw": wordmark_vw, "wide": wide, "hero": hero, "features": features,
        "faq": faq, "forbidden": forbidden, "links": links, "hidden": hidden,
    }


INTROS = [
    # Pitch Runner: 두 스토어에 이미 있는 게임(Unity, 저장소 ~/Pitch Runner2). 게임 화면은 영어뿐이고, 소개는 한국어 한 쪽이다.
    # 앱 화면(assets/img/shots/ko)은 게임 저장소 Builds/Store/1.0.6/iphone-large/ko 의 스토어 그림에서 문구와 틀을 빼고
    # 게임 화면만 잘라 낸 것이다(1090×2268, 아래 끝은 스토어 그림에서 잘려 있다). 1.0.6 의 새 디자인이다.
    # 문구는 스토어에 있는 1.0.5 와 1.0.6 에 모두 있는 것만 말한다 — 1.0.6 에서 새로 생기는 것(절대음감 모드, 정전,
    # 멜로디 질주, 보너스 구간, 틀린 문제 다시 듣기)은 forbidden 으로 막아 두었다. 1.0.6 이 스토어에 나오면 풀고 더한다.
    # 방침은 스토어에 걸린 루트의 /PitchRunner.html, 약관은 다른 저장소(TermsOfService)의 쪽이다.
    intro("PitchRunner", "Pitch Runner", "pr", ("ko",), 19.4,
          app_store_id="6759845986", play_id="com.TigerStone.PitchRunner",
          links=(("footer_privacy", "/PitchRunner.html"),
                 ("footer_terms", "https://tigerstone1263.github.io/TermsOfService/PitchRunnerTerms.html")),
          hero=(("combo.webp", 720, 1498), ("howto.webp", 720, 1498)),
          features=[("howto.webp", 720, 1498), ("fever.webp", 720, 1498), ("stages.webp", 720, 1498),
                    ("instruments.webp", 720, 1498)],
          faq=5,
          forbidden={"절대음감": "1.0.6 에서 생기는 모드다(스토어는 아직 1.0.5)", "정전": "1.0.6 에서 생긴다",
                     "멜로디": "멜로디 질주는 1.0.6 에서 생긴다", "보너스": "1.0.6 에서 생긴다",
                     "다시 듣": "틀린 문제 다시 듣기가 1.0.5 에 있는지 확인되지 않았다"}),
    # Silent Knight: 저장소·Unity 프로젝트 이름은 EarAction 이지만 게임 제목은 Silent Knight 다(게임 저장소
    # docs/superpowers/specs/2026-12-22-title-scene-design.md, 한국어판도 영어 그대로). 화면의 글이 한국어뿐이라 한국어 한 쪽.
    # 앱 화면(assets/img/shots/ko)은 게임 저장소 docs/pictures 의 실제 게임 화면(2026-12-24 ~ 12-29)이고,
    # 게임에 아이콘이 아직 없어 아이콘 세 개는 게임 안 깃발에 쓰는 왕국 문장(하프와 검)이다 — 아이콘이 정해지면 바꾼다.
    intro("SilentKnight", "Silent Knight", "sk", ("ko",), 19.8, wide=True, hidden=True,
          hero=(("castle.webp", 1280, 720), ("bridge-done.webp", 1180, 663)),
          features=[("fight.webp", 1280, 720), ("sword-art.webp", 900, 506), ("bridge.webp", 1180, 663),
                    ("pet.webp", 640, 360)],
          faq=4,
          forbidden={"EarAction": "프로젝트 이름이지 게임 제목이 아니다", "늑대 왕": "아직 게임에 들어가지 않았다(작업 중)",
                     "20시간": "목표일 뿐이다", "게임패드": "지원하는지 확인되지 않았다", "Steam": "출시할 곳을 아직 알리지 않는다",
                     "스팀": "출시할 곳을 아직 알리지 않는다"}),
    # HearO: 앱 화면이 한국어뿐이라 한국어 한 쪽. 앱 화면(assets/img/shots/ko)은 앱 저장소 feat/growth-g4b dbcb85f 를
    # macOS 디버그 빌드로 띄워 800×450 3배로 찍은 것이다(봇이 한 판을 실제로 했다). 유령과 보스는 지금 앱이 그리는 그대로 단색 원이다.
    # 앱 아이콘이 아직 Flutter 기본값이라 아이콘 세 개는 게임 화면에서 캐릭터를 잘라 낸 것이다 — 아이콘이 정해지면 바꾼다.
    intro("HearO", "HearO", "ho", ("ko",), 30, wide=True, hidden=True,
          hero=(("play.webp", 1280, 720), ("home.webp", 1280, 720)),
          features=[("boss.webp", 1280, 720), ("modes.webp", 1280, 720), ("levelup.webp", 1280, 720),
                    ("clear.webp", 1280, 720)],
          faq=4,
          forbidden={"단조": "아직 없는 지역이다(계획)", "반음": "아직 없는 지역이다(계획)", "랭킹": "없는 기능이다(계획)",
                     "광고": "넣을지와 방식이 출시 때 정해진다", "보석": "상품이 스토어에 등록되지 않았다",
                     "30초": "앱 안내 문구가 틀렸다(코드는 단계마다 60초)"}),
]
for _a in (*APPS, DAILICK, *INTROS):
    _a["shots"] = f"{_a['assets']}/img/shots"
GROUPS = [STUDIO, *APPS, DAILICK, *INTROS]


def langs(g):
    return g.get("langs", LANGS)


def hidden(g):
    return bool(g.get("hidden"))


# 스튜디오 첫 화면의 Chord Crush·Dailick 카드. 숨긴 앱이면 내지 않는다(studio_computed)
CARD_ChordCrush = """        <article class="app-card app-card--cc reveal">
          <div class="app-head">
            <img class="app-icon" src="/ChordCrush/assets/img/app-icon.png" alt="" width="72" height="72">
            <div>
              <h3>Chord Crush</h3>
              <p class="app-line">{{cc_line}}</p>
            </div>
          </div>
          <p class="app-desc">{{cc_desc}}</p>
          <div class="app-actions">
            <a class="app-more" href="/ChordCrush/{{@app_lang_path}}">{{cc_more}} <span aria-hidden="true">→</span></a>
            <div class="store-btns">{{@badges_ChordCrush}}</div>
          </div>
        </article>
"""
CARD_Dailick = """        <article class="app-card app-card--dl reveal">
          <div class="app-head">
            <img class="app-icon" src="/Dailick/assets/img/app-icon.png" alt="" width="72" height="72">
            <div>
              <h3>Dailick</h3>
              <p class="app-line">{{dl_line}}</p>
            </div>
          </div>
          <p class="app-desc">{{dl_desc}}</p>
          <div class="app-actions">
            <a class="app-more" href="/Dailick/"{{dl_hreflang}}>{{dl_more}} <span aria-hidden="true">→</span></a>
            <div class="store-btns">{{@badges_Dailick}}</div>
          </div>
        </article>
"""


# 스토어에 등록된 루트 정책 파일은 바이트 하나도 바꾸지 않는다(policy_hashes.json) — 옛 앱 버전과 스토어 등록이 그 주소를 연다.
# 앱 폴더의 정책 주소는 _dev/policy 의 원본을 바이트 그대로 복사한다. 내용은 원본에서 고치고 빌드한다.
# (_dev 는 GitHub Pages(Jekyll)가 내보내지 않으므로 원본 주소는 공개되지 않는다)
POLICY_PAGES = {
    "AbsoluteEar/PrivacyPolicy.html": DEV / "policy" / "PrivacyPolicy.html",
    "AbsoluteEar/TermsOfService.html": DEV / "policy" / "TermsOfService.html",
    "PitchAcademy/PrivacyPolicy.html": DEV / "policy" / "PitchAcademy" / "PrivacyPolicy.html",
    "PitchAcademy/TermsOfService.html": DEV / "policy" / "PitchAcademy" / "TermsOfService.html",
    # Chord Crush 원본은 손으로 고치지 않는다 — 앱 저장소(~/abp/chord_crush2)의 tool/build_legal_pages.py 가 만든다
    "ChordCrush/PrivacyPolicy.html": DEV / "policy" / "ChordCrush" / "PrivacyPolicy.html",
    "ChordCrush/TermsOfService.html": DEV / "policy" / "ChordCrush" / "TermsOfService.html",
    # 나란 원본도 앱 저장소(~/abp/naran)의 tool/build_legal_pages.py 가 만든다
    "Naran/PrivacyPolicy.html": DEV / "policy" / "Naran" / "PrivacyPolicy.html",
    "Naran/TermsOfService.html": DEV / "policy" / "Naran" / "TermsOfService.html",
}
# 빌드하지 않고 그대로 내보내는 쪽. 나란의 초대 링크를 앱 없이 열면 보인다(미리보기 그림은 _dev/naran/og.html 을 찍은 것)
# Naran/index.html 은 앱 소개. 한 파일에 한국어와 영어가 있고, 방과 앱 화면 그림은 나란 앱을 가상 데이터로 그린 것이다
STATIC_PAGES = ["Naran/index.html", "Naran/invite.html"]
# 그 가운데 검색에 나와야 하는 주소. 언어별 주소가 따로 없다
SINGLE_URL_PAGES = ["/Naran/"]
# 원본에 남은 소유자 결정 자리. 게시 전에 모두 채운다(check_site.py --publish 가 막는다)
POLICY_PLACEHOLDER = "[OWNER DECISION"
# 옛 QR 주소(/get/)는 앱 폴더 것과 같은 내용으로 둔다 — 한 번 더 이동시키지 않으려고.
GET_COPY = ("AbsoluteEar/get/index.html", "get/index.html")
# 404 구제 대상이 되는, 페이지 묶음 밖의 정식 주소
EXTRA_PATHS = ["/AbsoluteEar/get/", "/get/", "/AbsoluteEar/PrivacyPolicy", "/AbsoluteEar/TermsOfService",
               "/PitchAcademy/PrivacyPolicy", "/PitchAcademy/TermsOfService",
               "/ChordCrush/PrivacyPolicy", "/ChordCrush/TermsOfService",
               "/Naran/", "/Naran/PrivacyPolicy", "/Naran/TermsOfService", "/Naran/invite",
               "/AbsoluteEarPolicy.html", "/termsOfService.html", "/privacyPolicy.html", "/PitchRunner.html"]


def lang_path(base, lang):
    return base if lang == "ko" else f"{base}{lang}/"


def out_file(base, lang):
    return lang_path(base, lang).lstrip("/") + "index.html"


def alternates(base):
    rows = [(HREFLANG[l], SITE + lang_path(base, l)) for l in LANGS] + [("x-default", SITE + base)]
    return "\n".join(f'<link rel="alternate" hreflang="{h}" href="{u}">' for h, u in rows)


def common(lang, s, g):
    base = g["base"]
    return {
        "lang": lang,
        "base": base,
        "a": g["assets"],
        "app_lang_path": "" if lang == "ko" else f"{lang}/",
        "url": SITE + lang_path(base, lang),
        "alternates": alternates(base),
        "site": SITE,
        "shots": f"{g['shots']}/{lang}",
        "lang_banner": LANG_BANNER.format(base=base) if lang == "ko" else "",
        "robots": '<meta name="robots" content="noindex">\n' if hidden(g) else "",
        **{f"cur_{l}": 'aria-current="true"' if l == lang else "" for l in LANGS},
    }


TRY_POSES = ("idle", "listen", "yes", "no")


def app_computed(lang, s, app):
    """앱 페이지: 스토어 버튼(또는 출시 예정), App Store 배너, 마스코트·설치 QR 처럼 앱마다 있고 없는 조각."""
    a = app["assets"]
    c = common(lang, s, app)
    c.update({
        "brand": app["title"],
        "wordmark_vw": str(app["wordmark_vw"]),
        "theme_color": app["theme_color"],
        "itunes_meta": (f'<meta name="apple-itunes-app" content="app-id={app["app_store_id"]}">'
                        if app["released"] else ""),
        "badges_hero": badges(app, s, "hero"),
        "badges_cta": badges(app, s, "footer-cta"),
        "badges_try": badges(app, s, "try"),
        "hero_lines": hero_lines(s["hero_title"]),
        "hero_mascot": (f'<img class="hero-sori" src="{a}/img/sori.webp" alt="" width="440" height="431">'
                        if app["mascot"] else ""),
        "cta_mascot": (f'<img class="cta-sori" src="{a}/img/sori.webp" alt="" width="440" height="431" loading="lazy">'
                       if app["mascot"] else ""),
        "cta_qr": (f'<div class="cta-qr"><img src="{a}/img/qr-get.svg" alt="" width="112" height="112" loading="lazy">'
                   f'<p>{s["cta_qr"]}</p></div>' if app["qr"] and app["released"] else ""),
    })
    if app["mascot"]:
        c["try_frames"] = " ".join(f'data-frame-{p}="{a}/img/poses/try-{p}.webp"' for p in TRY_POSES)
        c["try_stage"] = f'<img src="{a}/img/poses/try-idle.webp" alt="" width="600" height="450" loading="lazy">'
    else:
        c["try_frames"] = ""
        c["try_stage"] = KEYS
    return c


def studio_computed(lang, s, g):
    c = common(lang, s, g)
    c.update({f"badges_{app['name']}": badges(app, s, "studio") for app in (*APPS, DAILICK)})
    c["intro_cards"] = "".join(intro_card(app, lang, s) for app in INTROS if not hidden(app))
    shown = [app for app in (*APPS, DAILICK, *INTROS) if not hidden(app)]
    c["marquee"] = "".join(f"<span>TigerStone1263</span><span>{app['title']}</span>" for app in shown) * 2
    c["card_ChordCrush"] = "" if hidden(APP["ChordCrush"]) else render(CARD_ChordCrush, s, c)
    c["card_Dailick"] = "" if hidden(DAILICK) else render(CARD_Dailick, s, c)
    return c


def intro_card(app, lang, s):
    """스튜디오 첫 화면의 앱 카드. 다른 언어 페이지가 없는 앱은 가는 곳의 언어를 밝힌다(hreflang)."""
    k = app["key"]
    to = lang if lang in langs(app) else langs(app)[0]
    mark = "" if to == lang else f' hreflang="{HREFLANG[to]}"'
    card_badges = badges(app, s, "studio") if app["released"] else f'<span class="store-soon">{s["making_label"]}</span>'
    return f"""        <article class="app-card app-card--plain reveal">
          <div class="app-head">
            <img class="app-icon" src="{app['assets']}/img/app-icon.png" alt="" width="72" height="72">
            <div>
              <h3>{app['title']}</h3>
              <p class="app-line">{s[k + '_line']}</p>
            </div>
          </div>
          <p class="app-desc">{s[k + '_desc']}</p>
          <div class="app-actions">
            <a class="app-more" href="{lang_path(app['base'], to)}"{mark}>{s[k + '_more']} <span aria-hidden="true">→</span></a>
            <div class="store-btns">{card_badges}</div>
          </div>
        </article>
"""


# ---------- 만드는 중인 앱의 소개 페이지 ----------
def intro_shot(app, lang, shot, cls, alt, sizes=None, lazy=True):
    name, w, h = shot
    more = f' class="{cls}"' if cls else ""
    load = ' loading="lazy"' if lazy else ' fetchpriority="high"'
    return f'<img{more} src="{app["shots"]}/{lang}/{name}" alt="{alt}" width="{w}" height="{h}"{load}>'


def intro_computed(lang, s, app):
    c = common(lang, s, app)
    wide = " wide" if app["wide"] else ""
    front, back = app["hero"]
    cards = []
    for i, shot in enumerate(app["features"], 1):
        cards.append(f"""      <div class="stack-slot" style="--i:{i - 1}">
        <article class="fcard{wide}">
          <div class="fcard-copy">
            <p class="fcard-num">{i:02d} · {s[f'feat{i}_eyebrow']}</p>
            <h3>{s[f'feat{i}_t']}</h3>
            <p class="fcard-desc">{s[f'feat{i}_d']}</p>
          </div>
          <div class="fcard-shot{wide}">{intro_shot(app, lang, shot, "", s[f'feat{i}_alt'])}</div>
        </article>
      </div>""")
    c.update({
        "brand": app["title"], "wordmark_vw": str(app["wordmark_vw"]), "theme_color": app["theme_color"],
        "badges_hero": badges(app, s, "hero"), "badges_cta": badges(app, s, "footer-cta"),
        "hero_lines": hero_lines(s["hero_title"]),
        "studio_lang_path": "" if lang == "ko" else f"{lang}/",
        "itunes_meta": f'<meta name="apple-itunes-app" content="app-id={app["app_store_id"]}">\n' if app["released"] else "",
        "footer_links": "".join(f'      <a href="{href}">{s[k]}</a>\n' for k, href in app["links"]),
        "trademark": f'    <p class="trademark">{s["footer_tm"]}</p>\n' if app["released"] else "",
        "hero_visual": (f'      <div class="hero-visual{wide} in-rise" style="--d:350ms">\n'
                        f'        {intro_shot(app, lang, back, "phone phone-back", "")}\n'
                        f'        {intro_shot(app, lang, front, "phone phone-front", s["hero_shot_alt"], lazy=False)}\n'
                        f'      </div>'),
        "fcards": "\n".join(cards),
        "faq_items": "\n".join(f'        <details><summary>{s[f"faq{i}_q"]}</summary><p>{s[f"faq{i}_a"]}</p></details>'
                                for i in range(1, app["faq"] + 1)),
    })
    return c


# ---------- Dailick 의 12키 링 ----------
LICK_WORDS = ("레", "파", "라", "도", "시", "솔", "파", "미")  # 이동도 계이름: 어느 키에서나 같다


def key_name(k):
    return k[0] + {"": "", "b": "♭", "#": "♯"}[k[1:]]


def dailick_staff(data):
    """C 메이저 악보. 스크립트가 없어도 보이고, ring.js 가 키를 바꿀 때 외곽선과 계이름 자리만 갈아 끼운다."""
    first, w = data["keys"][0], data["w"]
    lines = "".join(f'<line class="ln" x1="0" x2="{w + 1}" y1="{y}" y2="{y}"/>' for y in (0, 7.75, 15.5, 23.25, 31))
    ink = "".join('<path' + (f' data-n="{n}"' if n >= 0 else "") + f' d="M{x} {y}{data["glyphs"][g]}"/>'
                  for g, x, y, n in first["s"])
    words = "".join(f'<text x="{x}" y="77">{t}</text>' for x, t in zip(first["x"], LICK_WORDS))
    return (f'<svg class="ring-staff" viewBox="0 -30 {w + 1} 114" role="img" aria-label="{first["ko"]}">'
            f'{lines}<g class="ring-ink">{ink}</g>{words}</svg>')


def dailick_dial(data):
    """앱의 key_ring.dart 와 같은 모양: 안쪽 .3125, 바깥 .496, 칸 사이 .018 라디안. 맨 위가 C 이고 시계 방향으로 4도씩."""
    size, c = 320, 160
    inner, outer, gap, step = size * .3125, size * .496, .018, math.pi / 6

    def at(a, r):
        return f"{c + r * math.sin(a):.2f} {c - r * math.cos(a):.2f}"

    cells = []
    for i, k in enumerate(data["keys"]):
        a0, a1, m = i * step - step / 2 + gap, i * step + step / 2 - gap, (inner + outer) / 2
        x, y = c + m * math.sin(i * step), c - m * math.cos(i * step)
        now = i == 0
        cells.append(
            f'<g class="rk{" now" if now else ""}" role="button" tabindex="0" aria-pressed="{"true" if now else "false"}" aria-label="{k["ko"]}로 듣기">'
            f'<path d="M{at(a0, outer)}A{outer:.2f} {outer:.2f} 0 0 1 {at(a1, outer)}L{at(a1, inner)}A{inner:.2f} {inner:.2f} 0 0 0 {at(a0, inner)}Z"/>'
            f'<text x="{x:.1f}" y="{y:.1f}">{key_name(k["k"])}</text></g>')
    return f'<svg viewBox="0 0 {size} {size}" role="group" aria-label="12개 키">' + "".join(cells) + "</svg>"


def dailick_computed(lang, s, app):
    data = json.loads(DAILICK_KEYS.read_text(encoding="utf-8"))
    for k in data["keys"]:
        k["name"] = key_name(k["k"])
    c = common(lang, s, app)
    c.update({
        "brand": app["title"], "wordmark_vw": str(app["wordmark_vw"]), "theme_color": app["theme_color"],
        "badges_hero": badges(app, s, "hero"), "badges_cta": badges(app, s, "footer-cta"),
        "hero_lines": hero_lines(s["hero_title"]),
        "staff": dailick_staff(data), "dial": dailick_dial(data),
        "ring_data": json.dumps(data, ensure_ascii=False, separators=(",", ":")),
        "policy_links": (f'      <a href="{app["base"]}PrivacyPolicy">{s["footer_privacy"]}</a>\n'
                         f'      <a href="{app["base"]}TermsOfService">{s["footer_terms"]}</a>\n' if app["policy"] else ""),
    })
    return c


def computed(lang, s, g):
    if g is DAILICK:
        return dailick_computed(lang, s, g)
    if g in INTROS:
        return intro_computed(lang, s, g)
    return studio_computed(lang, s, g) if g is STUDIO else app_computed(lang, s, g)


# 마스코트가 없는 앱의 청음 맛보기 무대: 건반(G3~D5). 문제 음(근음 G3~G4, 윗음 ~D5)이 울릴 때 그 건반이 켜진다(eartest.js).
KEY_LOW, KEY_HIGH = 55, 74
BLACK = {1, 3, 6, 8, 10}


def keys_html():
    whites = [m for m in range(KEY_LOW, KEY_HIGH + 1) if m % 12 not in BLACK]
    n = len(whites)
    out = [f'<span class="key key--w" data-m="{m}"></span>' for m in whites]
    for i, m in enumerate(whites[:-1]):
        if (m + 1) % 12 in BLACK:
            out.append(f'<span class="key key--b" data-m="{m + 1}" style="--x:{(i + 1) / n:.4f}"></span>')
    return f'<div class="try-keys" style="--n:{n}">' + "".join(out) + "</div>"


KEYS = keys_html()


def render(template, strings, calc):
    def sub(m):
        key = m.group(1)
        if key.startswith("@"):
            return calc[key[1:]]
        return strings[key]

    return re.sub(r"\{\{\s*(@?[\w.-]+)\s*\}\}", sub, template)


def sitemap(groups):
    urls = []
    for g in groups:
        if hidden(g):  # 아직 내보이지 않는 앱
            continue
        if len(langs(g)) == 1:  # 언어가 하나면 서로 가리킬 다른 언어 주소가 없다
            urls.append(f"  <url>\n    <loc>{SITE + g['base']}</loc>\n  </url>")
            continue
        alts = [(HREFLANG[l], SITE + lang_path(g["base"], l)) for l in LANGS] + [("x-default", SITE + g["base"])]
        links = "\n".join(f'    <xhtml:link rel="alternate" hreflang="{h}" href="{u}"/>' for h, u in alts)
        for l in LANGS:
            urls.append(f"  <url>\n    <loc>{SITE + lang_path(g['base'], l)}</loc>\n{links}\n  </url>")
    urls += [f"  <url>\n    <loc>{SITE + p}</loc>\n  </url>" for p in SINGLE_URL_PAGES]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
            + "\n".join(urls) + "\n</urlset>\n")


def known_paths(groups):
    return [lang_path(g["base"], l) for g in groups for l in langs(g)] + EXTRA_PATHS


# GitHub Pages 는 주소의 대소문자를 구분한다(/absoluteear → 404). 맥은 대소문자만 다른 폴더를 둘 수 없으므로
# 404 페이지에서 알려진 정식 주소로 보낸다. 비교 키: 소문자, .html·index.html·끝 / 를 뗀 것.
NOT_FOUND = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>404 · TigerStone1263</title>
<link rel="icon" type="image/png" href="/favicon.png">
<script>
(function () {
  var KNOWN = __KNOWN__;
  function key(p) { return p.toLowerCase().replace(/\\/index\\.html$/, '/').replace(/\\.html$/, '').replace(/\\/+$/, ''); }
  var here, to = null;
  try { here = key(decodeURI(location.pathname)); } catch (e) { here = key(location.pathname); }
  // 대소문자만 틀린 주소는 그 주소로 먼저 보낸다 — /PitchRunner/(소개)와 /PitchRunner.html(방침)은 아래 비교 키가 같다
  var raw = location.pathname.toLowerCase();
  for (var h = 0; h < KNOWN.length && !to; h++) if (KNOWN[h].toLowerCase() === raw) to = KNOWN[h];
  for (var i = 0; i < KNOWN.length && !to; i++) if (key(KNOWN[i]) === here) to = KNOWN[i];
  if (!to) {  // 앱 폴더 안의 모르는 주소는 그 앱 첫 화면으로(첫 화면이 있는 앱만 — 정책 쪽만 있는 앱은 보낼 곳이 없다)
    var seg = here.split('/')[1] || '';
    for (var j = 0; j < KNOWN.length && !to; j++) {
      var top = KNOWN[j].split('/')[1] || '';
      if (top && KNOWN[j] === '/' + top + '/' && top.toLowerCase() === seg) to = KNOWN[j];
    }
  }
  if (to && to !== location.pathname) location.replace(to + location.search + location.hash);
})();
</script>
<style>
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: #fafafa; color: #191919;
         font-family: -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Noto Sans KR", sans-serif; text-align: center; }
  h1 { font-size: 3rem; margin: 0 0 12px; letter-spacing: -0.03em; }
  p { margin: 6px 0; color: #6b6b6b; }
  a { color: #191919; font-weight: 700; }
</style>
</head>
<body>
<main>
  <h1>404</h1>
  <p>페이지를 찾을 수 없어요.</p>
  <p lang="en">Page not found.</p>
  <p lang="zh-Hans">找不到该页面。</p>
  <p><a href="/">tigerstone1263.com</a></p>
</main>
</body>
</html>
"""


def build(dev=DEV, root=ROOT):
    """모든 파일을 메모리에서 만든 뒤에만 쓴다 — 하나라도 실패하면 아무 파일도 바꾸지 않는다."""
    out = {}
    for g in GROUPS:
        tpl_path = dev / g["template"].relative_to(DEV)
        str_dir = dev / g["strings"].relative_to(DEV)
        template = tpl_path.read_text(encoding="utf-8")
        for lang in langs(g):
            src = str_dir / f"{lang}.json"
            if not src.exists():
                print(f"[{g['name']}/{lang}] 문구 파일 없음: {src.name}", file=sys.stderr)
                sys.exit(1)
            strings = json.loads(src.read_text(encoding="utf-8"))
            try:
                out[out_file(g["base"], lang)] = render(template, strings, computed(lang, strings, g))
            except KeyError as e:
                print(f"[{g['name']}/{lang}] 문구 키 없음: {e.args[0]}", file=sys.stderr)
                sys.exit(1)
    for dst, src in POLICY_PAGES.items():
        src = dev / src.relative_to(DEV)
        if not src.exists():
            print(f"[{dst}] 정책 원본 없음: _dev/{src.relative_to(dev).as_posix()}", file=sys.stderr)
            sys.exit(1)
        out[dst] = src.read_bytes()  # 바이트 그대로(줄바꿈·인코딩을 건드리지 않는다)
    out[GET_COPY[1]] = (root / GET_COPY[0]).read_text(encoding="utf-8")
    out["sitemap.xml"] = sitemap(GROUPS)
    out["404.html"] = NOT_FOUND.replace("__KNOWN__", json.dumps(known_paths(GROUPS)))
    for rel, text in out.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            f.write_bytes(text)
        else:
            f.write_text(text, encoding="utf-8")
        print(f"wrote {rel}")


if __name__ == "__main__":
    build()
