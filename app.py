import re
import os
import html
import streamlit as st
import requests
import feedparser
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta
from deep_translator import GoogleTranslator

st.set_page_config(page_title="축구 이적 루머 대시보드 V3", page_icon="⚽", layout="wide")

# 사용자가 공유한 구글 드라이브 구단 로고 폴더 주소
DEFAULT_GDRIVE_FOLDER = "https://drive.google.com/drive/folders/1jhKbgnrWEK3t0rQuP9OYTryYrI56Ujye"

# =====================================================================
# 1. 확장된 유럽 주요 축구 언론사 RSS (18곳) + 언론사별 기본 공신력(Tier)
# =====================================================================
FEEDS = {
    # Tier 1: 최상위 공신력
    "BBC Sport (영국)": {"url": "https://feeds.bbci.co.uk/sport/football/rss.xml", "tier": 1, "note": "영국 공영방송, 최상위 공신력"},
    "The Athletic (글로벌)": {"url": "https://www.nytimes.com/athletic/rss/football/", "tier": 1, "note": "온스테인 등 1티어 기자진 포진"},
    "The Guardian (영국)": {"url": "https://www.theguardian.com/football/rss", "tier": 1, "note": "영국 정론지, 팩트 체크 우수"},

    # Tier 2: 높은 신뢰도 / 리그·구단 전문지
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

    # Tier 3: 속보 빠름 / 루머·찌라시 비중 높음 (교차 검증 필요)
    "Mirror Transfer (영국)": {"url": "https://www.mirror.co.uk/sport/football/transfer-news/?service=rss", "tier": 3, "note": "영국 타블로이드, 루머 비중 높음"},
    "talkSPORT (영국)": {"url": "https://talksport.com/football/feed/", "tier": 3, "note": "라디오 속보 빠름, 기자별 편차 큼"},
    "Metro Football (영국)": {"url": "https://metro.co.uk/sport/football/feed/", "tier": 3, "note": "타 매체 인용 루머 다수"},
    "Daily Mail Football (영국)": {"url": "https://www.dailymail.co.uk/sport/football/index.rss", "tier": 3, "note": "전담 기자(목벨 등) 제외하면 찌라시 주의"},
    "TEAMtalk (영국)": {"url": "https://www.teamtalk.com/feed", "tier": 3, "note": "이적 루머 전문, 교차 검증 필수"},
}

# =====================================================================
# 2. 유럽 주요 축구 기자 DB (30명) + 공신력(Tier) 및 담당 분야
# =====================================================================
JOURNALISTS = {
    # Tier 1 기자 (최상위 공신력)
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

    # Tier 2 기자 (신뢰도 높음)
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

    # Tier 3 기자 (루머·찌라시 주의)
    "ekrem konur": ("에크렘 코누르", 3, "찌라시 비중 높음 주의"),
    "rudy galetti": ("루디 갈레티", 3, "루머 비중 높음 주의"),
    "graeme bailey": ("그레이엄 베일리", 3, "루머 비중 높음 주의"),
}

TIER_META = {
    1: {"badge": "🟢 Tier 1 (최상위)", "short": "Tier 1 (최상위 공신력)"},
    2: {"badge": "🟡 Tier 2 (신뢰도 높음)", "short": "Tier 2 (높은 신뢰도)"},
    3: {"badge": "🔴 Tier 3 (루머 주의)", "short": "Tier 3 (루머·교차검증 필요)"},
}

# =====================================================================
# 3. 영문 구단명 -> 한글명(구글 드라이브 파일명 매칭용) + 기본 백업 로고
# =====================================================================
CLUB_MAP = {
    # 프리미어리그
    "arsenal": ("아스널", "https://a.espncdn.com/i/teamlogos/soccer/500/359.png"),
    "chelsea": ("첼시", "https://a.espncdn.com/i/teamlogos/soccer/500/363.png"),
    "liverpool": ("리버풀", "https://a.espncdn.com/i/teamlogos/soccer/500/364.png"),
    "man city": ("맨시티", "https://a.espncdn.com/i/teamlogos/soccer/500/382.png"),
    "manchester city": ("맨시티", "https://a.espncdn.com/i/teamlogos/soccer/500/382.png"),
    "man utd": ("맨유", "https://a.espncdn.com/i/teamlogos/soccer/500/360.png"),
    "manchester united": ("맨유", "https://a.espncdn.com/i/teamlogos/soccer/500/360.png"),
    "tottenham": ("토트넘", "https://a.espncdn.com/i/teamlogos/soccer/500/367.png"),
    "spurs": ("토트넘", "https://a.espncdn.com/i/teamlogos/soccer/500/367.png"),
    "newcastle": ("뉴캐슬", "https://a.espncdn.com/i/teamlogos/soccer/500/361.png"),
    "aston villa": ("아스톤빌라", "https://a.espncdn.com/i/teamlogos/soccer/500/362.png"),
    "west ham": ("웨스트햄", "https://a.espncdn.com/i/teamlogos/soccer/500/371.png"),
    "brighton": ("브라이튼", "https://a.espncdn.com/i/teamlogos/soccer/500/331.png"),
    "everton": ("에버튼", "https://a.espncdn.com/i/teamlogos/soccer/500/368.png"),
    "fulham": ("풀럼", "https://a.espncdn.com/i/teamlogos/soccer/500/370.png"),
    "crystal palace": ("크리스탈팰리스", "https://a.espncdn.com/i/teamlogos/soccer/500/384.png"),
    "brentford": ("브렌트포드", "https://a.espncdn.com/i/teamlogos/soccer/500/337.png"),
    "wolves": ("울버햄튼", "https://a.espncdn.com/i/teamlogos/soccer/500/380.png"),
    "nottingham forest": ("노팅엄", "https://a.espncdn.com/i/teamlogos/soccer/500/393.png"),
    "bournemouth": ("본머스", "https://a.espncdn.com/i/teamlogos/soccer/500/349.png"),
    # 라리가
    "real madrid": ("레알마드리드", "https://a.espncdn.com/i/teamlogos/soccer/500/86.png"),
    "barcelona": ("바르셀로나", "https://a.espncdn.com/i/teamlogos/soccer/500/83.png"),
    "atletico": ("아틀레티코", "https://a.espncdn.com/i/teamlogos/soccer/500/1068.png"),
    "sevilla": ("세비야", "https://a.espncdn.com/i/teamlogos/soccer/500/243.png"),
    "villarreal": ("비야레알", "https://a.espncdn.com/i/teamlogos/soccer/500/102.png"),
    # 분데스리가
    "bayern": ("바이에른뮌헨", "https://a.espncdn.com/i/teamlogos/soccer/500/132.png"),
    "dortmund": ("도르트문트", "https://a.espncdn.com/i/teamlogos/soccer/500/124.png"),
    "leverkusen": ("레버쿠젠", "https://a.espncdn.com/i/teamlogos/soccer/500/131.png"),
    "leipzig": ("라이프치히", "https://a.espncdn.com/i/teamlogos/soccer/500/11420.png"),
    # 세리에A
    "juventus": ("유벤투스", "https://a.espncdn.com/i/teamlogos/soccer/500/111.png"),
    "ac milan": ("AC밀란", "https://a.espncdn.com/i/teamlogos/soccer/500/103.png"),
    "inter": ("인터밀란", "https://a.espncdn.com/i/teamlogos/soccer/500/110.png"),
    "napoli": ("나폴리", "https://a.espncdn.com/i/teamlogos/soccer/500/114.png"),
    "roma": ("AS로마", "https://a.espncdn.com/i/teamlogos/soccer/500/104.png"),
    "lazio": ("라치오", "https://a.espncdn.com/i/teamlogos/soccer/500/112.png"),
    "atalanta": ("아탈란타", "https://a.espncdn.com/i/teamlogos/soccer/500/105.png"),
    # 리그1 및 기타 유럽 구단
    "psg": ("PSG", "https://a.espncdn.com/i/teamlogos/soccer/500/160.png"),
    "paris saint-germain": ("PSG", "https://a.espncdn.com/i/teamlogos/soccer/500/160.png"),
    "marseille": ("마르세유", "https://a.espncdn.com/i/teamlogos/soccer/500/176.png"),
    "lyon": ("리옹", "https://a.espncdn.com/i/teamlogos/soccer/500/167.png"),
    "monaco": ("모나코", "https://a.espncdn.com/i/teamlogos/soccer/500/174.png"),
    "sporting": ("스포르팅", "https://a.espncdn.com/i/teamlogos/soccer/500/2250.png"),
    "benfica": ("벤피카", "https://a.espncdn.com/i/teamlogos/soccer/500/1929.png"),
    "porto": ("포르투", "https://a.espncdn.com/i/teamlogos/soccer/500/437.png"),
    "fenerbahce": ("페네르바체", "https://a.espncdn.com/i/teamlogos/soccer/500/436.png"),
    "galatasaray": ("갈라타사라이", "https://a.espncdn.com/i/teamlogos/soccer/500/432.png"),
    "ajax": ("아약스", "https://a.espncdn.com/i/teamlogos/soccer/500/139.png"),
    "psv": ("PSV", "https://a.espncdn.com/i/teamlogos/soccer/500/148.png"),
}

KEYWORDS = [
    "romano", "ornstein", "plettenberg", "di marzio", "moretto", "joyce", "mokbel",
    "here we go", "transfer", "bid", "offer", "signing", "deal", "swap",
    "agreement", "loan", "medical", "release clause", "fee", "target", "gossip", "contract", "exit", "join"
]

EXCLUDE_KEYWORDS = [
    "sign up", "newsletter", "line-ups", "lineups", "podcast", "quiz", "live blog", "watch:", "highlights"
]

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; MyFootballTransferBot/3.0)"}
KST = timezone(timedelta(hours=9))

# =====================================================================
# 4. 구글 드라이브 공유 폴더에서 구단 로고(.png/.jpg) 자동 로드
# =====================================================================
@st.cache_data(ttl=3600, show_spinner=False)
def load_gdrive_logos(folder_url: str) -> dict:
    """공개된 구글 드라이브 폴더에서 {정규화된_구단명: 썸네일_URL} 딕셔너리 생성"""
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
                    logos[key] = f"https://drive.google.com/thumbnail?id={file_id}&sz=w200"
    except Exception:
        pass
    return logos

def get_club_logo(kr_name: str, fallback_url: str, gdrive_logos: dict) -> str:
    """구글 드라이브 로고를 최우선으로 찾고, 없으면 기본 로고 사용"""
    norm = kr_name.replace(" ", "").lower()
    if norm in gdrive_logos:
        return gdrive_logos[norm]
    # 부분 일치 시도 (예: '바이에른뮌헨' <-> '뮌헨')
    for g_key, g_url in gdrive_logos.items():
        if g_key in norm or norm in g_key:
            return g_url
    return fallback_url

def is_transfer_news(title: str) -> bool:
    t = title.lower()
    if any(ex in t for ex in EXCLUDE_KEYWORDS):
        return False
    return any(k in t for k in KEYWORDS)

def detect_journalist(title: str):
    """기사 제목에서 기자 이름과 공신력 감지"""
    t = title.lower()
    for key, (kr_name, tier, note) in JOURNALISTS.items():
        if key in t:
            return {"name": kr_name, "tier": tier, "note": note}
    return None

def detect_clubs(title: str, gdrive_logos: dict):
    """기사 제목에서 구단 감지 및 로고 매칭"""
    t = title.lower()
    found = {}
    for eng_key, (kr_name, fallback_url) in CLUB_MAP.items():
        if eng_key in t and kr_name not in found:
            logo_url = get_club_logo(kr_name, fallback_url, gdrive_logos)
            found[kr_name] = logo_url
    return list(found.items())

def parse_date(date_str: str):
    try:
        dt = parsedate_to_datetime(date_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(KST)
    except Exception:
        return datetime(1970, 1, 1, tzinfo=KST)

@st.cache_data(ttl=3600, show_spinner=False)
def translate_to_korean(text: str) -> str:
    try:
        return GoogleTranslator(source="en", target="ko").translate(text)
    except Exception:
        return text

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
                # 기자가 감지되면 기자 티어 우선, 아니면 언론사 기본 티어 적용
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
# 5. 사이드바 (필터 · 구글 드라이브 로고 상태 · 신뢰도 설정)
# =====================================================================
with st.sidebar:
    st.header("⚙️ 필터 및 설정")

    gdrive_url = st.text_input("📁 구글 드라이브 로고 폴더 URL", value=DEFAULT_GDRIVE_FOLDER)
    gdrive_logos = load_gdrive_logos(gdrive_url)
    if gdrive_logos:
        st.success(f"드라이브 로고 {len(gdrive_logos)}개 연동 완료!")
    else:
        st.warning("드라이브 로고 미감지 (폴더 공유를 '링크 있는 모든 사용자'로 설정하면 자동 연동됩니다. 현재 기본 로고 사용 중)")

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
        st.rerun()

# =====================================================================
# 6. 메인 화면
# =====================================================================
st.title("⚽ 실시간 축구 이적 루머 대시보드 V3")
st.caption("유럽 주요 언론사 18곳 + 기자 30명 공신력(Tier) 판별 · 구글 드라이브 로고 자동 연동")

with st.expander("📖 언론사·기자 신뢰도(Tier) 기준표 보기"):
    col_t1, col_t2 = st.columns(2)
    with col_t1:
        st.markdown("**📰 언론사별 기본 공신력**")
        for s_name, s_meta in FEEDS.items():
            st.markdown(f"- {TIER_META[s_meta['tier']]['badge']} **{s_name}** : {s_meta['note']}")
    with col_t2:
        st.markdown("**🎙️ 주요 기자 공신력 (제목 감지 시 우선 적용)**")
        seen_j = set()
        for _, (j_name, j_tier, j_note) in JOURNALISTS.items():
            if j_name not in seen_j:
                seen_j.add(j_name)
                st.markdown(f"- {TIER_META[j_tier]['badge']} **{j_name}** ({j_note})")

with st.spinner("18개 해외 언론사에서 최신 이적 소식을 동시에 불러오는 중..."):
    raw_rumors = fetch_all_rumors(selected_sources)

# 티어 필터 적용
filtered_rumors = [r for r in raw_rumors if r["tier"] in selected_tiers]

display_list = []
for item in filtered_rumors[:max_items]:
    title_ko = translate_to_korean(item["title_en"]) if auto_translate else item["title_en"]
    clubs = detect_clubs(item["title_en"], gdrive_logos)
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
            if item["clubs"]:
                st.image(item["clubs"][0][1], width=52)
            else:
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
