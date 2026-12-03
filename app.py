import re
import os
import io
import html
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta

import streamlit as st
import requests
import feedparser
from PIL import Image
from deep_translator import GoogleTranslator

st.set_page_config(page_title="축구 이적 루머 대시보드 V3.1", page_icon="⚽", layout="wide")

DEFAULT_GDRIVE_FOLDER = "https://drive.google.com/drive/folders/1jhKbgnrWEK3t0rQuP9OYTryYrI56Ujye"

# =====================================================================
# 1. 유럽 주요 축구 언론사 RSS (18곳) + 공신력(Tier)
# =====================================================================
FEEDS = {
    "BBC Sport (영국)": {"url": "https://feeds.bbci.co.uk/sport/football/rss.xml", "tier": 1, "note": "영국 공영방송, 최상위 공신력"},
    "The Athletic (글로벌)": {"url": "https://www.nytimes.com/athletic/rss/football/", "tier": 1, "note": "온스테인 등 1티어 기자진 포진"},
    "The Guardian (영국)": {"url": "https://www.theguardian.com/football/rss", "tier": 1, "note": "영국 정론지, 팩트 체크 우수"},
    "Sky Sports (영국)": {"url": "https://www.skysports.com/rss/11095", "tier": 2, "note": "영국 대표 스포츠 방송, 속보·신뢰도 균형"},
    "ESPN Soccer (글로벌)": {"url": "https://www.espn.com/espn/rss/soccer/news", "tier": 2, "note": "글로벌 스포츠 매체, 전반적 신뢰도 양호"},
    "Evening Standard (런던)": {"url": "https://www.standard.co.uk/sport/football/rss", "tier": 2, "note": "아스널·첼시·토트넘 등 런던 구단 강점"},
    "Football.london (런던)": {"url": "https://www.football.london/all-about/transfer-news?service=rss", "tier": 2, "note": "런던 구단 전담 기자(알레스데어 골드 등)"},
    "Football Italia (이탈리아)": {"url": "https://www.football-italia.net/feed/", "tier": 2, "note": "세리에A 현지 보도 종합"},
    "Football Espana (스페인)": {"url": "https://www.football-espana.net/feed", "tier": 2, "note": "라리가 현지 보도 종합"},
    "Diario AS (스페인)": {"url": "https://en.as.com/rss/soccer/index.xml", "tier": 2, "note": "스페인 주요 스포츠지 (레알·AT 강점)"},
    "GGFN (독일 분데스리가)": {"url": "https://www.getfootballnewsgermany.com/feed/", "tier": 2, "note": "독일 현지(키커·빌트·스카이독일) 종합"},
    "GFFN (프랑스 리그1)": {"url": "https://www.getfootballnewsfrance.com/feed/", "tier": 2, "note": "프랑스 현지(레퀴프·RMC) 종합"},
    "Get Football Benelux (네덜란드/벨기에)": {"url": "https://getfootballnewsbene.com/feed/", "tier": 2, "note": "에레디비시·주필러리그 유망주 이적 강점"},
    "Mirror Transfer (영국)": {"url": "https://www.mirror.co.uk/sport/football/transfer-news/?service=rss", "tier": 3, "note": "영국 타블로이드, 루머 비중 높음"},
    "talkSPORT (영국)": {"url": "https://talksport.com/football/feed/", "tier": 3, "note": "라디오 속보 빠름, 기자별 편차 큼"},
    "Metro Football (영국)": {"url": "https://metro.co.uk/sport/football/feed/", "tier": 3, "note": "타 매체 인용 루머 다수"},
    "Daily Mail Football (영국)": {"url": "https://www.dailymail.co.uk/sport/football/index.rss", "tier": 3, "note": "전담 기자(목벨 등) 제외하면 찌라시 주의"},
    "TEAMtalk (영국)": {"url": "https://www.teamtalk.com/feed", "tier": 3, "note": "이적 루머 전문, 교차 검증 필수"},
}

# =====================================================================
# 2. 유럽 주요 축구 기자 DB (30명) + 공신력(Tier)
# =====================================================================
JOURNALISTS = {
    "fabrizio romano": ("파브리지오 로마노", 1, "유럽 전역 / Here We Go"),
    "romano": ("파브리지오 로마노", 1, "유럽 전역 / Here We Go"),
    "david ornstein": ("데이비드 온스테인", 1, "EPL 최상위 / The Athletic"),
    "ornstein": ("데이비드 온스테인", 1, "EPL 최상위 / The Athletic"),
    "florian plettenberg": ("플로리안 플레텐베르크", 1, "독일 분데스리가 / Sky DE"),
    "plettenberg": ("플로리안 플레텐베르크", 1, "독일 분데스리가 / Sky DE"),
    "gianluca di marzio": ("잔루카 디 마르지오", 1, "이탈리아 세리에A / Sky IT"),
    "di marzio": ("잔루카 디 마르지오", 1, "이탈리아 세리에A / Sky IT"),
    "matteo moretto": ("마테오 모레토", 1, "스페인·이탈리아 / Relevo"),
    "moretto": ("마테오 모레토", 1, "스페인·이탈리아 / Relevo"),
    "paul joyce": ("폴 조이스", 1, "리버풀·에버튼 전담 / The Times"),
    "sami mokbel": ("사미 목벨", 1, "아스널·런던 구단 / BBC·Mail"),
    "mokbel": ("사미 목벨", 1, "아스널·런던 구단 / BBC·Mail"),
    "simon stone": ("사이먼 스톤", 1, "맨유·맨시티 / BBC"),
    "john percy": ("존 퍼시", 1, "미들랜즈(빌라·울브스 등) / Telegraph"),
    "alasdair gold": ("알레스데어 골드", 1, "토트넘 전담 / football.london"),
    "mario cortegana": ("마리오 코르테가나", 1, "레알 마드리드 전담 / The Athletic"),
    "cortegana": ("마리오 코르테가나", 1, "레알 마드리드 전담 / The Athletic"),
    "loic tanzi": ("로익 탄지", 1, "PSG·프랑스 리그1 / L'Equipe"),
    "fabrice hawkins": ("파브리스 호킨스", 1, "프랑스·PSG / RMC Sport"),
    "patrick berger": ("파트리크 베르거", 1, "도르트문트·분데스리가 / Sky DE"),
    "kerry hau": ("케리 하우", 1, "바이에른 뮌헨 / Sky DE"),
    "james ducker": ("제임스 더커", 1, "맨유·맨시티 / Telegraph"),
    "paul hirst": ("폴 허스트", 1, "맨유·맨시티 / The Times"),
    "matt law": ("맷 로", 2, "첼시·런던 구단 / Telegraph"),
    "ben jacobs": ("벤 제이콥스", 2, "EPL·사우디 리그"),
    "nizaar kinsella": ("니자르 킨셀라", 2, "첼시 전담 / BBC"),
    "kinsella": ("니자르 킨셀라", 2, "첼시 전담 / BBC"),
    "alfredo pedulla": ("알프레도 페둘라", 2, "이탈리아 세리에A"),
    "pedulla": ("알프레도 페둘라", 2, "이탈리아 세리에A"),
    "gerard romero": ("헤라르드 로메로", 2, "바르셀로나 전문"),
    "santi aouna": ("산티 아우나", 2, "프랑스·중동 / Foot Mercato"),
    "dharmesh sheth": ("다르메쉬 셰스", 2, "EPL 전반 / Sky Sports"),
    "alex crook": ("알렉스 크룩", 2, "EPL / talkSPORT"),
    "melissa reddy": ("멜리사 레디", 2, "리버풀·EPL / Sky Sports"),
    "miguel delaney": ("미겔 델라니", 2, "EPL / Independent"),
    "chris wheeler": ("크리스 휠러", 2, "맨유 / Daily Mail"),
    "ekrem konur": ("에크렘 코누르", 3, "찌라시 비중 높음 주의"),
    "rudy galetti": ("루디 갈레티", 3, "루머 비중 높음 주의"),
    "graeme bailey": ("그레이엄 베일리", 3, "루머 비중 높음 주의"),
}

TIER_META = {
    1: {"badge": "🟢 Tier 1 (최상위)", "short": "Tier 1 (최상위 공신력)"},
    2: {"badge": "🟡 Tier 2 (신뢰도 높음)", "short": "Tier 2 (높은 신뢰도)"},
    3: {"badge": "🔴 Tier 3 (루머 주의)", "short": "Tier 3 (루머·교차검증 필요)"},
}

# 영문 구단명 -> 한글명 (구글 드라이브 파일명 매칭용)
CLUB_NAMES = {
    "arsenal": "아스널", "chelsea": "첼시", "liverpool": "리버풀",
    "man city": "맨시티", "manchester city": "맨시티",
    "man utd": "맨유", "manchester united": "맨유",
    "tottenham": "토트넘", "spurs": "토트넘",
    "newcastle": "뉴캐슬", "aston villa": "아스톤빌라",
    "west ham": "웨스트햄", "brighton": "브라이튼",
    "everton": "에버튼", "fulham": "풀럼",
    "crystal palace": "크리스탈팰리스", "brentford": "브렌트포드",
    "wolves": "울버햄튼", "nottingham forest": "노팅엄", "bournemouth": "본머스",
    "real madrid": "레알마드리드", "barcelona": "바르셀로나",
    "atletico": "아틀레티코", "sevilla": "세비야", "villarreal": "비야레알",
    "bayern": "바이에른뮌헨", "dortmund": "도르트문트",
    "leverkusen": "레버쿠젠", "leipzig": "라이프치히",
    "juventus": "유벤투스", "ac milan": "AC밀란", "inter": "인터밀란",
    "napoli": "나폴리", "roma": "AS로마", "lazio": "라치오", "atalanta": "아탈란타",
    "psg": "PSG", "paris saint-germain": "PSG",
    "marseille": "마르세유", "lyon": "리옹", "monaco": "모나코",
    "sporting": "스포르팅", "benfica": "벤피카", "porto": "포르투",
    "fenerbahce": "페네르바체", "galatasaray": "갈라타사라이",
    "ajax": "아약스", "psv": "PSV",
}

KEYWORDS = [
    "romano", "ornstein", "plettenberg", "di marzio", "moretto", "joyce", "mokbel",
    "here we go", "transfer", "bid", "offer", "signing", "deal", "swap",
    "agreement", "loan", "medical", "release clause", "fee", "target", "gossip", "contract", "exit", "join"
]

EXCLUDE_KEYWORDS = [
    "sign up", "newsletter", "line-ups", "lineups", "podcast", "quiz", "live blog", "watch:", "highlights"
]

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
KST = timezone(timedelta(hours=9))

# =====================================================================
# 3. 구글 드라이브 로고 로드 + 배경 자동 투명화
# =====================================================================
@st.cache_data(ttl=3600, show_spinner=False)
def load_gdrive_logos(folder_url: str) -> dict:
    match = re.search(r"folders/([a-zA-Z0-9_-]+)", folder_url)
    if not match:
        return {}
    folder_id = match.group(1)
    embed_url = f"https://drive.google.com/embeddedfolderview?id={folder_id}#list"
    logos = {}
    try:
        res = requests.get(embed_url, headers=HEADERS, timeout=10)
        if res.status_code == 200:
            entries = re.findall(
                r'id="entry-([a-zA-Z0-9_-]+)".*?<div class="flip-entry-title">([^<]+)</div>',
                res.text,
                re.S
            )
            for file_id, raw_name in entries:
                filename = html.unescape(raw_name).strip()
                base_name, ext = os.path.splitext(filename)
                if ext.lower() in [".png", ".jpg", ".jpeg", ".webp"]:
                    key = base_name.replace(" ", "").lower()
                    # 원본 PNG 투명도를 유지하는 구글 이미지 엔드포인트 사용
                    logos[key] = f"https://lh3.googleusercontent.com/d/{file_id}=w200"
    except Exception:
        pass
    return logos

@st.cache_data(ttl=3600, show_spinner=False)
def get_transparent_logo_bytes(url: str):
    """이미지를 받아 외곽 흰색 배경을 투명하게 변환한 PNG 바이트 반환"""
    try:
        res = requests.get(url, headers=HEADERS, timeout=8)
        res.raise_for_status()
        img = Image.open(io.BytesIO(res.content)).convert("RGBA")
        w, h = img.size
        pixels = img.load()

        # 모서리(테두리)에서 연결된 흰색/연회색 배경만 투명화 (로고 안쪽 흰색은 보호)
        def is_bg(r, g, b, a):
            return a > 0 and r > 235 and g > 235 and b > 235

        visited = set()
        queue = deque()
        for x in range(w):
            for y in (0, h - 1):
                if is_bg(*pixels[x, y]):
                    queue.append((x, y))
                    visited.add((x, y))
        for y in range(h):
            for x in (0, w - 1):
                if (x, y) not in visited and is_bg(*pixels[x, y]):
                    queue.append((x, y))
                    visited.add((x, y))

        while queue:
            cx, cy = queue.popleft()
            pixels[cx, cy] = (255, 255, 255, 0)
            for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in visited:
                    if is_bg(*pixels[nx, ny]):
                        visited.add((nx, ny))
                        queue.append((nx, ny))

        out = io.BytesIO()
        img.save(out, format="PNG")
        return out.getvalue()
    except Exception:
        return None

def find_gdrive_logo_url(kr_name: str, gdrive_logos: dict):
    norm = kr_name.replace(" ", "").lower()
    if norm in gdrive_logos:
        return gdrive_logos[norm]
    for g_key, g_url in gdrive_logos.items():
        if len(g_key) >= 2 and (g_key in norm or norm in g_key):
            return g_url
    return None

def detect_clubs(title_en: str, title_ko: str, gdrive_logos: dict):
    """영문 제목과 한글 번역 제목 모두에서 구단 및 드라이브 로고 자동 매칭"""
    t_en = title_en.lower()
    t_ko_norm = title_ko.replace(" ", "").lower()
    found = {}

    # 1) 영문 사전 매칭
    for eng_key, kr_name in CLUB_NAMES.items():
        if eng_key in t_en and kr_name not in found:
            found[kr_name] = find_gdrive_logo_url(kr_name, gdrive_logos)

    # 2) 드라이브 폴더에 있는 한글 파일명으로 직접 매칭
    for g_key, g_url in gdrive_logos.items():
        if len(g_key) >= 2 and g_key in t_ko_norm:
            if not any(g_key in k.replace(" ", "").lower() for k in found):
                found[g_key] = g_url

    return list(found.items())

# =====================================================================
# 4. 안정적인 한글 번역 (고속 API + deep-translator 백업, 병렬 처리)
# =====================================================================
def translate_one(text: str) -> str:
    # 1차: 구글 번역 고속 엔드포인트
    try:
        res = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "auto", "tl": "ko", "dt": "t", "q": text},
            headers=HEADERS,
            timeout=5
        )
        if res.status_code == 200:
            data = res.json()
            translated = "".join(part[0] for part in data[0] if part[0])
            if translated and translated.strip():
                return translated.strip()
    except Exception:
        pass

    # 2차: deep-translator 백업
    try:
        translated = GoogleTranslator(source="auto", target="ko").translate(text)
        if translated and translated.strip():
            return translated.strip()
    except Exception:
        pass

    return text

def translate_batch_parallel(texts: list) -> dict:
    """여러 기사 제목을 동시에 번역하고 세션에 저장 (실패 시 캐시 안 함)"""
    if "ko_cache" not in st.session_state:
        st.session_state["ko_cache"] = {}

    cache = st.session_state["ko_cache"]
    to_translate = [t for t in texts if t not in cache]

    if to_translate:
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(translate_one, to_translate))
        for orig, ko in zip(to_translate, results):
            if ko != orig:  # 번역 성공한 경우만 캐시 저장
                cache[orig] = ko

    return {t: cache.get(t, t) for t in texts}

# =====================================================================
# 5. RSS 수집
# =====================================================================
def is_transfer_news(title: str) -> bool:
    t = title.lower()
    if any(ex in t for ex in EXCLUDE_KEYWORDS):
        return False
    return any(k in t for k in KEYWORDS)

def detect_journalist(title: str):
    t = title.lower()
    for key, (kr_name, tier, note) in JOURNALISTS.items():
        if key in t:
            return {"name": kr_name, "tier": tier, "note": note}
    return None

def parse_date(date_str: str):
    try:
        dt = parsedate_to_datetime(date_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(KST)
    except Exception:
        return datetime(1970, 1, 1, tzinfo=KST)

def fetch_single_feed(source_name: str, meta: dict):
    items = []
    try:
        res = requests.get(meta["url"], headers=HEADERS, timeout=8)
        res.raise_for_status()
        feed = feedparser.parse(res.content)
        for entry in feed.entries:
            title = entry.get("title", "").strip()
            if is_transfer_news(title):
                pub_str = entry.get("published", entry.get("updated", ""))
                dt = parse_date(pub_str)
                journo = detect_journalist(title)
                final_tier = journo["tier"] if journo else meta["tier"]
                items.append({
                    "source": source_name,
                    "source_tier": meta["tier"],
                    "source_note": meta["note"],
                    "journalist": journo,
                    "tier": final_tier,
                    "title_en": title,
                    "published_kst": dt.strftime("%Y-%m-%d %H:%M (KST)"),
                    "dt": dt,
                    "link": entry.get("link", ""),
                })
    except Exception:
        pass
    return items

@st.cache_data(ttl=300, show_spinner=False)
def fetch_all_rumors(selected_sources):
    all_results = []
    with ThreadPoolExecutor(max_workers=12) as executor:
        futures = [executor.submit(fetch_single_feed, src, FEEDS[src]) for src in selected_sources]
        for f in futures:
            all_results.extend(f.result())
    all_results.sort(key=lambda x: x["dt"], reverse=True)
    return all_results

# =====================================================================
# 6. 사이드바 & 메인 화면
# =====================================================================
with st.sidebar:
    st.header("⚙️ 필터 및 설정")

    gdrive_url = st.text_input("📁 구글 드라이브 로고 폴더 URL", value=DEFAULT_GDRIVE_FOLDER)
    gdrive_logos = load_gdrive_logos(gdrive_url)
    if gdrive_logos:
        st.success(f"드라이브 로고 {len(gdrive_logos)}개 연동 (배경 자동 투명화)")
    else:
        st.warning("드라이브 로고 미감지 (폴더 공유를 '링크 있는 모든 사용자'로 설정해 주세요)")

    selected_tiers = st.multiselect(
        "🏅 신뢰도(Tier) 필터",
        options=[1, 2, 3],
        default=[1, 2, 3],
        format_func=lambda t: TIER_META[t]["badge"]
    )

    selected_sources = st.multiselect(
        "📰 언론사 선택 (18곳)",
        options=list(FEEDS.keys()),
        default=list(FEEDS.keys())
    )

    auto_translate = st.toggle("한글 자동 번역 켜기", value=True)
    search_query = st.text_input("🔍 선수명 / 구단 / 기자 검색", placeholder="예: Ornstein, 아스널, Salah")
    max_items = st.slider("표시할 최대 기사 수", 10, 100, 30, step=10)

    if st.button("🔄 새로고침 (캐시 초기화)", type="primary", use_container_width=True):
        fetch_all_rumors.clear()
        load_gdrive_logos.clear()
        get_transparent_logo_bytes.clear()
        st.session_state["ko_cache"] = {}
        st.rerun()

st.title("⚽ 실시간 축구 이적 루머 대시보드 V3.1")
st.caption("유럽 주요 언론사 18곳 + 기자 30명 공신력(Tier) · 구글 드라이브 투명 로고 · 고속 한글 번역")

with st.spinner("18개 해외 언론사에서 최신 이적 소식을 불러오는 중..."):
    raw_rumors = fetch_all_rumors(selected_sources)

filtered_rumors = [r for r in raw_rumors if r["tier"] in selected_tiers][:max_items]

# 병렬 한글 번역 실행
if auto_translate and filtered_rumors:
    with st.spinner("기사 제목을 한글로 번역하는 중..."):
        ko_map = translate_batch_parallel([r["title_en"] for r in filtered_rumors])
else:
    ko_map = {r["title_en"]: r["title_en"] for r in filtered_rumors}

display_list = []
for item in filtered_rumors:
    title_ko = ko_map.get(item["title_en"], item["title_en"])
    clubs = detect_clubs(item["title_en"], title_ko, gdrive_logos)
    club_names = " ".join([c[0] for c in clubs])
    journo_name = item["journalist"]["name"] if item["journalist"] else ""

    if search_query:
        q = search_query.lower()
        target_text = f"{item['title_en']} {title_ko} {club_names} {journo_name} {item['source']}".lower()
        if q not in target_text:
            continue

    item_copy = item.copy()
    item_copy["title_ko"] = title_ko
    item_copy["clubs"] = clubs
    display_list.append(item_copy)

st.success(f"총 {len(display_list)}건의 이적 소식을 표시 중입니다.")

for item in display_list:
    with st.container(border=True):
        col_logo, col_content = st.columns([1, 11])

        with col_logo:
            logo_shown = False
            if item["clubs"]:
                for _, logo_url in item["clubs"]:
                    if logo_url:
                        img_bytes = get_transparent_logo_bytes(logo_url)
                        if img_bytes:
                            st.image(img_bytes, width=54)
                            logo_shown = True
                            break
            if not logo_shown:
                st.markdown("## ⚽")

        with col_content:
            tier_badge = TIER_META[item["tier"]]["badge"]
            club_badges = " ".join([f"`#{c[0]}`" for c in item["clubs"]])
            journo_tag = f"  |  🎙️ **{item['journalist']['name']}** ({item['journalist']['note']})" if item["journalist"] else ""

            st.markdown(f"{tier_badge}  **[{item['source']}]** {club_badges}{journo_tag}")
            st.markdown(f"#### {item['title_ko']}")
            st.caption(f"🌐 원문: {item['title_en']}  |  🕒 {item['published_kst']}  |  [원문 기사 보기]({item['link']})")

            with st.expander("📋 블로그·카페용 텍스트 복사하기"):
                tier_text = TIER_META[item["tier"]]["short"]
                journo_line = f"- 담당 기자: {item['journalist']['name']} ({item['journalist']['note']})\n" if item["journalist"] else ""
                copy_text = (
                    f"[해외 축구 이적 루머] {item['title_ko']}\n\n"
                    f"- 신뢰도: {tier_text}\n"
                    f"- 출처 언론사: {item['source']} ({item['source_note']})\n"
                    f"{journo_line}"
                    f"- 원문 제목: {item['title_en']}\n"
                    f"- 보도 시각: {item['published_kst']}\n"
                    f"- 원문 링크: {item['link']}"
                )
                st.code(copy_text, language=None)
