import re
import os
import io
import html
import base64
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta

import streamlit as st
import streamlit.components.v1 as components
import requests
import feedparser
from PIL import Image
from deep_translator import GoogleTranslator

st.set_page_config(page_title="축구 이적 루머 대시보드 V5", page_icon="⚽", layout="wide")

DEFAULT_GDRIVE_FOLDER = "https://drive.google.com/drive/folders/1jhKbgnrWEK3t0rQuP9OYTryYrI56Ujye"

# =====================================================================
# 0. 대시보드 커스텀 스타일 (CSS)
# =====================================================================
st.markdown("""
<style>
.block-container { padding-top: 1.5rem; padding-bottom: 2rem; }
.kpi-card {
    background: rgba(128, 128, 128, 0.08);
    border: 1px solid rgba(128, 128, 128, 0.18);
    border-radius: 12px;
    padding: 14px 18px;
    text-align: center;
}
.kpi-label { font-size: 0.85rem; opacity: 0.75; margin-bottom: 4px; }
.kpi-value { font-size: 1.65rem; font-weight: 800; }
.rumor-header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-bottom: 6px;
    font-size: 0.85rem;
}
.badge {
    display: inline-block;
    padding: 2px 9px;
    border-radius: 999px;
    font-weight: 700;
    font-size: 0.78rem;
}
.badge-t1 { background: rgba(16, 185, 129, 0.16); color: #10b981; border: 1px solid rgba(16, 185, 129, 0.4); }
.badge-t2 { background: rgba(245, 158, 11, 0.16); color: #f59e0b; border: 1px solid rgba(245, 158, 11, 0.4); }
.badge-t3 { background: rgba(239, 68, 68, 0.16); color: #ef4444; border: 1px solid rgba(239, 68, 68, 0.4); }
.badge-src { background: rgba(128, 128, 128, 0.14); border-radius: 6px; padding: 2px 8px; font-weight: 600; }
.badge-club { background: rgba(59, 130, 246, 0.15); color: #3b82f6; border-radius: 6px; padding: 2px 8px; font-weight: 600; }
.badge-journo { background: rgba(168, 85, 247, 0.15); color: #a855f7; border-radius: 6px; padding: 2px 8px; font-weight: 600; }
.badge-stage { background: rgba(6, 182, 212, 0.15); color: #06b6d4; border-radius: 6px; padding: 2px 8px; font-weight: 700; }
.rumor-title { font-size: 1.12rem; font-weight: 700; margin: 4px 0 6px 0; line-height: 1.45; }
.rumor-meta { font-size: 0.82rem; opacity: 0.75; }
.tier-bar-1 { border-left: 5px solid #10b981; padding-left: 14px; }
.tier-bar-2 { border-left: 5px solid #f59e0b; padding-left: 14px; }
.tier-bar-3 { border-left: 5px solid #ef4444; padding-left: 14px; }
</style>
""", unsafe_allow_html=True)

# =====================================================================
# 1. 유럽 빅리그 + 중소리그 언론사 RSS (25곳)
# =====================================================================
FEEDS = {
    "BBC Sport (영국)": {"url": "https://feeds.bbci.co.uk/sport/football/rss.xml", "tier": 1, "note": "영국 공영방송, 최상위 공신력"},
    "BBC Scotland (스코틀랜드)": {"url": "https://feeds.bbci.co.uk/sport/scotland/football/rss.xml", "tier": 1, "note": "셀틱·레인저스 등 스코틀랜드 최상위"},
    "The Athletic (글로벌)": {"url": "https://www.nytimes.com/athletic/rss/football/", "tier": 1, "note": "온스테인 등 1티어 기자진 포진"},
    "The Guardian (영국)": {"url": "https://www.theguardian.com/football/rss", "tier": 1, "note": "영국 정론지, 팩트 체크 우수"},
    "Sky Sports (영국)": {"url": "https://www.skysports.com/rss/11095", "tier": 2, "note": "영국 대표 스포츠 방송, 속보·신뢰도 균형"},
    "ESPN Soccer (글로벌)": {"url": "https://www.espn.com/espn/rss/soccer/news", "tier": 2, "note": "글로벌 스포츠 매체, 전반적 신뢰도 양호"},
    "Evening Standard (런던)": {"url": "https://www.standard.co.uk/sport/football/rss", "tier": 2, "note": "아스널·첼시·토트넘 등 런던 구단 강점"},
    "Football.london (런던)": {"url": "https://www.football.london/all-about/transfer-news?service=rss", "tier": 2, "note": "런던 구단 전담 기자(알레스데어 골드 등)"},
    "Football Italia (이탈리아)": {"url": "https://www.football-italia.net/feed/", "tier": 2, "note": "세리에A 현지 보도 종합"},
    "Get Football Italy (이탈리아)": {"url": "https://www.getfootballnewsitaly.com/feed/", "tier": 2, "note": "이탈리아 현지(디마르지오·가제타) 요약"},
    "Football Espana (스페인)": {"url": "https://www.football-espana.net/feed", "tier": 2, "note": "라리가 현지 보도 종합"},
    "Get Football Spain (스페인)": {"url": "https://www.getfootballnewsspain.com/feed/", "tier": 2, "note": "스페인 현지(렐레보·마르카) 요약"},
    "Diario AS (스페인)": {"url": "https://en.as.com/rss/soccer/index.xml", "tier": 2, "note": "스페인 주요 스포츠지 (레알·AT 강점)"},
    "GGFN (독일 분데스리가)": {"url": "https://www.getfootballnewsgermany.com/feed/", "tier": 2, "note": "독일 현지(키커·빌트·스카이독일) 종합"},
    "GFFN (프랑스 리그1)": {"url": "https://www.getfootballnewsfrance.com/feed/", "tier": 2, "note": "프랑스 현지(레퀴프·RMC) 종합"},
    "Get Football Benelux (네덜란드/벨기에)": {"url": "https://getfootballnewsbene.com/feed/", "tier": 2, "note": "에레디비시·주필러리그 유망주 이적 강점"},
    "Football Oranje (네덜란드)": {"url": "https://www.football-oranje.com/feed/", "tier": 2, "note": "아약스·PSV·페예노르트 전문"},
    "PortuGOAL (포르투갈)": {"url": "https://portugoal.net/index.php?format=feed&type=rss", "tier": 2, "note": "스포르팅·벤피카·포르투 빅리그 진출 소식"},
    "Turkish Football (튀르키예)": {"url": "https://turkish-football.com/feed/", "tier": 2, "note": "갈라타사라이·페네르바체 등 쉬페르리그 전문"},
    "Mirror Transfer (영국)": {"url": "https://www.mirror.co.uk/sport/football/transfer-news/?service=rss", "tier": 3, "note": "영국 타블로이드, 루머 비중 높음"},
    "talkSPORT (영국)": {"url": "https://talksport.com/football/feed/", "tier": 3, "note": "라디오 속보 빠름, 기자별 편차 큼"},
    "Metro Football (영국)": {"url": "https://metro.co.uk/sport/football/feed/", "tier": 3, "note": "타 매체 인용 루머 다수"},
    "Daily Mail Football (영국)": {"url": "https://www.dailymail.co.uk/sport/football/index.rss", "tier": 3, "note": "전담 기자(목벨 등) 제외하면 찌라시 주의"},
    "TEAMtalk (영국)": {"url": "https://www.teamtalk.com/feed", "tier": 3, "note": "이적 루머 전문, 교차 검증 필수"},
    "CaughtOffside (영국/이적)": {"url": "https://www.caughtoffside.com/feed/", "tier": 3, "note": "로마노 칼럼 외 일반 루머는 교차 검증 필요"},
}

# =====================================================================
# 2. 유럽 전역 + 중소리그 주요 기자 DB (45명+)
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
    "john percy": ("존 퍼시", 1, "미들랜즈 구단 / Telegraph"),
    "alasdair gold": ("알레스데어 골드", 1, "토트넘 전담 / football.london"),
    "mario cortegana": ("마리오 코르테가나", 1, "레알 마드리드 전담 / The Athletic"),
    "cortegana": ("마리오 코르테가나", 1, "레알 마드리드 전담 / The Athletic"),
    "loic tanzi": ("로익 탄지", 1, "PSG·프랑스 리그1 / L'Equipe"),
    "fabrice hawkins": ("파브리스 호킨스", 1, "프랑스·PSG / RMC Sport"),
    "patrick berger": ("파트리크 베르거", 1, "도르트문트·분데스리가 / Sky DE"),
    "kerry hau": ("케리 하우", 1, "바이에른 뮌헨 / Sky DE"),
    "james ducker": ("제임스 더커", 1, "맨유·맨시티 / Telegraph"),
    "paul hirst": ("폴 허스트", 1, "맨유·맨시티 / The Times"),
    "mike verweij": ("마이크 페르베이", 1, "아약스·네덜란드 최상위"),
    "rik elfrink": ("릭 엘프링크", 1, "PSV·네덜란드 최상위"),
    "yagiz sabuncuoglu": ("야으즈 사분주오을루", 1, "튀르키예 최상위"),
    "sabuncuoglu": ("야으즈 사분주오을루", 1, "튀르키예 최상위"),
    "sacha tavolieri": ("사샤 타볼리에리", 1, "벨기에·프랑스권 유망주 전문"),
    "tavolieri": ("사샤 타볼리에리", 1, "벨기에·프랑스권 유망주 전문"),
    "bruno andrade": ("브루노 안드라데", 1, "포르투갈·브라질 리그 전문"),
    "matt law": ("맷 로", 2, "첼시·런던 구단 / Telegraph"),
    "ben jacobs": ("벤 제이콥스", 2, "EPL·사우디 리그"),
    "nizaar kinsella": ("니자르 킨셀라", 2, "첼시 전담 / BBC"),
    "kinsella": ("니자르 킨셀라", 2, "첼시 전담 / BBC"),
    "alfredo pedulla": ("알프레도 페둘라", 2, "이탈리아 세리에A"),
    "pedulla": ("알프레도 페둘라", 2, "이탈리아 세리에A"),
    "gerard romero": ("헤라르드 로메로", 2, "바르셀로나 전문"),
    "toni juanmarti": ("토니 후안마르티", 2, "바르셀로나 / Sport"),
    "fernando polo": ("페르난도 폴로", 2, "바르셀로나 / Mundo Deportivo"),
    "jose felix diaz": ("호세 펠릭스 디아스", 2, "레알 마드리드 / Marca"),
    "santi aouna": ("산티 아우나", 2, "프랑스·중동 / Foot Mercato"),
    "dharmesh sheth": ("다르메쉬 셰스", 2, "EPL 전반 / Sky Sports"),
    "alex crook": ("알렉스 크룩", 2, "EPL / talkSPORT"),
    "melissa reddy": ("멜리사 레디", 2, "리버풀·EPL / Sky Sports"),
    "miguel delaney": ("미겔 델라니", 2, "EPL / Independent"),
    "chris wheeler": ("크리스 휠러", 2, "맨유 / Daily Mail"),
    "pedro sepulveda": ("페드루 세풀베다", 2, "포르투갈 리그 전문"),
    "tim van duijn": ("팀 판 다윈", 2, "네덜란드 에레디비시"),
    "daniele longo": ("다니엘레 롱고", 2, "AC밀란·세리에A"),
    "ekrem konur": ("에크렘 코누르", 3, "찌라시 비중 높음 주의"),
    "rudy galetti": ("루디 갈레티", 3, "루머 비중 높음 주의"),
    "graeme bailey": ("그레이엄 베일리", 3, "루머 비중 높음 주의"),
    "nicolo schira": ("니콜로 스키라", 3, "속보 빠르나 적중률 편차 큼"),
    "pete o'rourke": ("피트 오루크", 3, "영국 이적 루머"),
}

TIER_META = {
    1: {"badge": "🟢 Tier 1 (최상위)", "short": "Tier 1 (최상위 공신력)", "css": "badge-t1", "score": "9.2", "pct": "92%", "color": "#10b981", "comment": "유럽 최상위 공신력 소스입니다. 실제 협상 및 이적 성사 가능성이 매우 높게 평가됩니다."},
    2: {"badge": "🟡 Tier 2 (신뢰도 높음)", "short": "Tier 2 (높은 신뢰도)", "css": "badge-t2", "score": "7.5", "pct": "75%", "color": "#f59e0b", "comment": "현지 유력지·전담 기자 기반 보도입니다. 구단의 구체적 관심 또는 접촉 단계로 볼 수 있습니다."},
    3: {"badge": "🔴 Tier 3 (루머 주의)", "short": "Tier 3 (루머·교차검증 필요)", "css": "badge-t3", "score": "4.5", "pct": "45%", "color": "#ef4444", "comment": "속보성 타블로이드·루머 매체입니다. 1~2티어 후속 보도를 통한 교차 검증이 필요합니다."},
}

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
    "fenerbahce": "페네르바체", "galatasaray": "갈라타사라이", "besiktas": "베식타스",
    "ajax": "아약스", "psv": "PSV", "feyenoord": "페예노르트",
    "celtic": "셀틱", "rangers": "레인저스", "club brugge": "클뤼프브뤼허",
}

# =====================================================================
# 3. 엄격한 선수 이적 루머 필터링 규칙
# =====================================================================
# 선수 이적에 직접 쓰이는 강한 표현
STRICT_TRANSFER_PHRASES = [
    "here we go", "transfer", "release clause", "buyout clause", "asking price",
    "medical", "loan move", "loan deal", "permanent deal", "swap deal", "free transfer",
    "bid for", "bids for", "offer for", "offers for", "linked with", "targeting", "targeted by",
    "interested in", "eyeing", "in talks to sign", "set to sign", "close to signing",
    "want to sign", "wants to sign", "race to sign", "battle to sign", "move for",
    "agree deal", "personal terms", "transfer fee", "wishlist", "gossip", "dealsheet",
    "new deal", "new contract", "contract extension", "extend contract", "willing to pay"
]

# 선수 이적이 아닌 잡기사(감독·단장·경기·부상·행정 등) 강력 차단
EXCLUDE_KEYWORDS = [
    "sign up", "newsletter", "line-ups", "lineups", "podcast", "quiz", "live blog",
    "watch:", "highlights", "match report", "player ratings", "predicted xi",
    "how to watch", "tv channel", "kick-off", "fixture", "schedule",
    "sacked", "sacking", "fired", "appointed", "new manager", "head coach", "caretaker",
    "director of sport", "sporting director", "chairman", "ceo", "owner", "takeover",
    "fifa", "uefa", "world cup", "ballon d'or", "referee", "var ", "red card", "suspension",
    "injury", "injured", "ruled out", "fitness", "hamstring", "acl",
    "women's", "wsl", "life as a wag", "hamas", "israel", "politics", "ticket"
]

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
KST = timezone(timedelta(hours=9))

def is_strict_player_transfer(title: str, strict_mode: bool = True) -> bool:
    t = title.lower()
    if any(ex in t for ex in EXCLUDE_KEYWORDS):
        return False
    has_phrase = any(p in t for p in STRICT_TRANSFER_PHRASES)
    if not strict_mode:
        return has_phrase or any(k in t for k in ("sign", "deal", "bid", "loan", "target"))
    return has_phrase

def extract_fee(title: str) -> str:
    """기사 제목에서 이적료(€40m, £50m 등) 자동 추출"""
    m = re.search(r"([€£$]\s?\d+(?:\.\d+)?\s?(?:m|million|k|bn)?)", title, re.I)
    if m:
        return m.group(1).strip()
    t = title.lower()
    if "free transfer" in t or "free agent" in t:
        return "FA (이적료 무료)"
    if "loan" in t:
        return "임대 (Loan)"
    return "금액 미공개"

def detect_stage(title: str) -> str:
    """이적 진행 단계 자동 판별"""
    t = title.lower()
    if any(k in t for k in ("here we go", "official", "confirmed", "done deal", "completed")):
        return "확정 / 오피셜"
    if any(k in t for k in ("medical", "agree deal", "personal terms", "close to signing", "set to sign")):
        return "협상 임박"
    if any(k in t for k in ("new deal", "new contract", "contract extension", "extend")):
        return "재계약 논의"
    if any(k in t for k in ("bid", "offer", "in talks", "asking price", "release clause")):
        return "오퍼 / 협상"
    return "관심 / 링크"

# =====================================================================
# 4. 구글 드라이브 로고 로드 + 투명화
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
                    logos[key] = file_id
    except Exception:
        pass
    return logos

@st.cache_data(ttl=3600, show_spinner=False)
def get_transparent_logo_bytes(file_id: str):
    urls = [
        f"https://drive.google.com/uc?export=download&id={file_id}",
        f"https://lh3.googleusercontent.com/d/{file_id}=s256"
    ]
    img = None
    for url in urls:
        try:
            res = requests.get(url, headers=HEADERS, timeout=8)
            if res.status_code == 200 and "image" in res.headers.get("Content-Type", ""):
                img = Image.open(io.BytesIO(res.content)).convert("RGBA")
                break
        except Exception:
            continue

    if img is None:
        return None

    img.thumbnail((160, 160), Image.Resampling.LANCZOS)
    w, h = img.size
    pixels = img.load()

    corners = [pixels[0, 0], pixels[w - 1, 0], pixels[0, h - 1], pixels[w - 1, h - 1]]
    if sum(1 for c in corners if c[3] < 20) >= 3:
        bbox = img.getbbox()
        if bbox:
            img = img.crop(bbox)
        out = io.BytesIO()
        img.save(out, format="PNG")
        return out.getvalue()

    def is_light_neutral_bg(r, g, b, a):
        if a < 20:
            return True
        return (max(r, g, b) - min(r, g, b)) <= 22 and min(r, g, b) >= 175

    visited = set()
    queue = deque()
    for x in range(w):
        for y in (0, h - 1):
            if is_light_neutral_bg(*pixels[x, y]):
                queue.append((x, y))
                visited.add((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if (x, y) not in visited and is_light_neutral_bg(*pixels[x, y]):
                queue.append((x, y))
                visited.add((x, y))

    dirs_8 = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]
    while queue:
        cx, cy = queue.popleft()
        pixels[cx, cy] = (0, 0, 0, 0)
        for dx, dy in dirs_8:
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in visited:
                if is_light_neutral_bg(*pixels[nx, ny]):
                    visited.add((nx, ny))
                    queue.append((nx, ny))

    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()

def find_gdrive_file_id(kr_name: str, gdrive_logos: dict):
    norm = kr_name.replace(" ", "").lower()
    if norm in gdrive_logos:
        return gdrive_logos[norm]
    for g_key, f_id in gdrive_logos.items():
        if len(g_key) >= 2 and (g_key in norm or norm in g_key):
            return f_id
    return None

def detect_clubs(title_en: str, title_ko: str, gdrive_logos: dict):
    t_en = title_en.lower()
    t_ko_norm = title_ko.replace(" ", "").lower()
    found = {}
    for eng_key, kr_name in CLUB_NAMES.items():
        if eng_key in t_en and kr_name not in found:
            found[kr_name] = find_gdrive_file_id(kr_name, gdrive_logos)
    for g_key, f_id in gdrive_logos.items():
        if len(g_key) >= 2 and g_key in t_ko_norm:
            if not any(g_key in k.replace(" ", "").lower() for k in found):
                found[g_key] = f_id
    return list(found.items())

# =====================================================================
# 5. 한글 번역 & RSS 수집
# =====================================================================
def translate_one(text: str) -> str:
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
    try:
        translated = GoogleTranslator(source="auto", target="ko").translate(text)
        if translated and translated.strip():
            return translated.strip()
    except Exception:
        pass
    return text

def translate_batch_parallel(texts: list) -> dict:
    if "ko_cache" not in st.session_state:
        st.session_state["ko_cache"] = {}
    cache = st.session_state["ko_cache"]
    to_translate = [t for t in texts if t not in cache]
    if to_translate:
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(translate_one, to_translate))
        for orig, ko in zip(to_translate, results):
            if ko != orig:
                cache[orig] = ko
    return {t: cache.get(t, t) for t in texts}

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

def format_relative_time(dt: datetime) -> str:
    now = datetime.now(KST)
    secs = int((now - dt).total_seconds())
    if secs < 0:
        return "방금 전"
    if secs < 3600:
        return f"{max(1, secs // 60)}분 전"
    if secs < 86400:
        return f"{secs // 3600}시간 전"
    return f"{secs // 86400}일 전"

def fetch_single_feed(source_name: str, meta: dict, strict_mode: bool):
    items = []
    try:
        res = requests.get(meta["url"], headers=HEADERS, timeout=8)
        res.raise_for_status()
        feed = feedparser.parse(res.content)
        for entry in feed.entries:
            title = entry.get("title", "").strip()
            if is_strict_player_transfer(title, strict_mode):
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
                    "fee": extract_fee(title),
                    "stage": detect_stage(title),
                    "title_en": title,
                    "published_kst": dt.strftime("%Y-%m-%d %H:%M KST"),
                    "rel_time": format_relative_time(dt),
                    "dt": dt,
                    "link": entry.get("link", ""),
                })
    except Exception:
        pass
    return items

@st.cache_data(ttl=300, show_spinner=False)
def fetch_all_rumors(selected_sources, strict_mode: bool):
    all_results = []
    with ThreadPoolExecutor(max_workers=15) as executor:
        futures = [executor.submit(fetch_single_feed, src, FEEDS[src], strict_mode) for src in selected_sources]
        for f in futures:
            all_results.extend(f.result())
    all_results.sort(key=lambda x: x["dt"], reverse=True)
    return all_results

# =====================================================================
# 6. 카페용 다크모드 스카우팅 리포트 카드 (HTML + PNG 원클릭 다운로드)
# =====================================================================
def render_visual_cafe_report(item: dict, logo_bytes, card_idx: int):
    t_meta = TIER_META[item["tier"]]
    clubs_str = " · ".join([c[0] for c in item["clubs"]]) if item["clubs"] else "유럽 이적시장"
    journo_str = f"{item['journalist']['name']} ({item['journalist']['note']})" if item["journalist"] else "현지 언론사 취재진"
    accent = t_meta["color"]

    if logo_bytes:
        b64 = base64.b64encode(logo_bytes).decode()
        logo_html = f'<img src="data:image/png;base64,{b64}" style="width:58px;height:58px;object-fit:contain;" />'
    else:
        logo_html = '<div style="font-size:36px;">⚽</div>'

    card_id = f"report-card-{card_idx}"
    report_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
    <meta charset="utf-8">
    <script src="https://cdn.jsdelivr.net/npm/html2canvas@1.4.1/dist/html2canvas.min.js"></script>
    <style>
      body {{ margin: 0; padding: 8px; background: transparent; font-family: -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Malgun Gothic", sans-serif; color: #f8fafc; }}
      .card-wrap {{
        background: linear-gradient(145deg, #0b1120 0%, #111c33 100%);
        border: 1px solid #1e293b;
        border-radius: 18px;
        padding: 22px;
        max-width: 780px;
        box-shadow: 0 12px 30px rgba(0,0,0,0.45);
      }}
      .top-bar {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 18px; }}
      .pill-blue {{ background: linear-gradient(90deg, #2563eb, #3b82f6); color: #fff; font-weight: 800; font-size: 11px; padding: 5px 12px; border-radius: 999px; letter-spacing: 0.4px; }}
      .pill-dark {{ background: #1e293b; color: #cbd5e1; font-weight: 600; font-size: 11px; padding: 5px 12px; border-radius: 999px; border: 1px solid #334155; }}
      .hero {{
        display: flex; justify-content: space-between; align-items: center; gap: 16px;
        background: rgba(15, 23, 42, 0.75); border: 1px solid #1e293b; border-radius: 14px; padding: 18px; margin-bottom: 16px;
      }}
      .hero-left {{ display: flex; align-items: center; gap: 16px; flex: 1; }}
      .logo-box {{
        width: 74px; height: 74px; border-radius: 14px; background: #0f172a;
        border: 1px solid #334155; display: flex; align-items: center; justify-content: center; flex-shrink: 0;
      }}
      .eyebrow {{ color: #38bdf8; font-size: 11px; font-weight: 800; letter-spacing: 1px; margin-bottom: 6px; }}
      .main-title {{ font-size: 19px; font-weight: 800; line-height: 1.38; color: #ffffff; margin: 0 0 8px 0; }}
      .sub-pills {{ display: flex; flex-wrap: wrap; gap: 6px; }}
      .sub-pill {{ background: #1e293b; color: #94a3b8; font-size: 11px; padding: 3px 9px; border-radius: 6px; }}
      .gauge {{
        width: 84px; height: 84px; border-radius: 50%; flex-shrink: 0;
        border: 4px solid {accent}; background: rgba(15, 23, 42, 0.9);
        display: flex; flex-direction: column; align-items: center; justify-content: center;
        box-shadow: 0 0 18px {accent}44;
      }}
      .gauge-score {{ font-size: 20px; font-weight: 900; color: {accent}; }}
      .gauge-label {{ font-size: 10px; color: #94a3b8; margin-top: 2px; }}
      .grid-4 {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 16px; }}
      .stat-box {{
        background: rgba(15, 23, 42, 0.75); border: 1px solid #1e293b; border-radius: 12px;
        padding: 12px 10px; text-align: center;
      }}
      .stat-label {{ font-size: 11px; color: #94a3b8; margin-bottom: 6px; }}
      .stat-val {{ font-size: 15px; font-weight: 800; color: #f8fafc; }}
      .stat-sub {{ font-size: 10px; color: #64748b; margin-top: 4px; }}
      .intel-grid {{ display: grid; grid-template-columns: 1.3fr 1fr; gap: 12px; }}
      .panel {{
        background: rgba(15, 23, 42, 0.75); border: 1px solid #1e293b; border-radius: 12px; padding: 14px;
      }}
      .panel-title {{ font-size: 12px; font-weight: 800; color: #38bdf8; margin-bottom: 8px; }}
      .panel-text {{ font-size: 12.5px; color: #cbd5e1; line-height: 1.55; }}
      .quote {{ font-size: 11.5px; color: #94a3b8; background: #0b1120; padding: 8px 10px; border-radius: 8px; border-left: 3px solid #38bdf8; margin-top: 8px; }}
      .dl-btn {{
        margin-top: 10px; background: #2563eb; color: #fff; border: none; border-radius: 8px;
        padding: 8px 16px; font-size: 13px; font-weight: 700; cursor: pointer;
      }}
      .dl-btn:hover {{ background: #1d4ed8; }}
    </style>
    </head>
    <body>
      <div id="{card_id}" class="card-wrap">
        <div class="top-bar">
          <div style="display:flex;gap:8px;align-items:center;">
            <span class="pill-blue">TRANSFER RUMOR · {html.escape(item['stage'])}</span>
            <span class="pill-dark">26/27 이적시장 리포트</span>
          </div>
          <span class="pill-dark">🏟️ {html.escape(clubs_str)}</span>
        </div>

        <div class="hero">
          <div class="hero-left">
            <div class="logo-box">{logo_html}</div>
            <div>
              <div class="eyebrow">OFFICIAL TRANSFER RUMOR INTELLIGENCE</div>
              <div class="main-title">{html.escape(item['title_ko'])}</div>
              <div class="sub-pills">
                <span class="sub-pill">📰 {html.escape(item['source'])}</span>
                <span class="sub-pill">🎙️ {html.escape(journo_str)}</span>
                <span class="sub-pill">🕒 {html.escape(item['published_kst'])}</span>
              </div>
            </div>
          </div>
          <div class="gauge">
            <div class="gauge-score">★{t_meta['score']}</div>
            <div class="gauge-label">신뢰도 {t_meta['pct']}</div>
          </div>
        </div>

        <div class="grid-4">
          <div class="stat-box">
            <div class="stat-label">공신력 등급</div>
            <div class="stat-val" style="color:{accent};">TIER {item['tier']}</div>
            <div class="stat-sub">{html.escape(t_meta['short'])}</div>
          </div>
          <div class="stat-box">
            <div class="stat-label">언급 이적료 / 조건</div>
            <div class="stat-val" style="color:#38bdf8;">{html.escape(item['fee'])}</div>
            <div class="stat-sub">기사 제목 기준 추출</div>
          </div>
          <div class="stat-box">
            <div class="stat-label">이적 진행 단계</div>
            <div class="stat-val" style="color:#34d399;">{html.escape(item['stage'])}</div>
            <div class="stat-sub">실시간 키워드 판별</div>
          </div>
          <div class="stat-box">
            <div class="stat-label">보도 경과</div>
            <div class="stat-val">{html.escape(item['rel_time'])}</div>
            <div class="stat-sub">한국 시간(KST) 기준</div>
          </div>
        </div>

        <div class="intel-grid">
          <div class="panel">
            <div class="panel-title">📰 현지 원문 헤드라인</div>
            <div class="quote">"{html.escape(item['title_en'])}"</div>
          </div>
          <div class="panel">
            <div class="panel-title" style="color:{accent};">🛡️ 공신력 및 체크포인트</div>
            <div class="panel-text">{html.escape(t_meta['comment'])}</div>
          </div>
        </div>
      </div>

      <button class="dl-btn" onclick="downloadCard()">📸 카페용 리포트 이미지(PNG) 저장</button>
      <script>
        function downloadCard() {{
          const el = document.getElementById('{card_id}');
          html2canvas(el, {{ backgroundColor: '#0b1120', scale: 2 }}).then(canvas => {{
            const link = document.createElement('a');
            link.download = 'transfer_report_{card_idx}.png';
            link.href = canvas.toDataURL('image/png');
            link.click();
          }});
        }}
      </script>
    </body>
    </html>
    """
    components.html(report_html, height=470, scrolling=False)

# =====================================================================
# 7. 사이드바 & 메인 화면
# =====================================================================
with st.sidebar:
    st.header("⚙️ 대시보드 설정")

    strict_mode = st.toggle("🎯 엄격한 선수 이적 필터 (잡기사 차단)", value=True)
    gdrive_url = st.text_input("📁 구글 드라이브 로고 폴더 URL", value=DEFAULT_GDRIVE_FOLDER)
    gdrive_logos = load_gdrive_logos(gdrive_url)
    if gdrive_logos:
        st.success(f"드라이브 로고 {len(gdrive_logos)}개 연동")
    else:
        st.warning("드라이브 로고 미감지 (폴더 공유 설정 확인)")

    selected_sources = st.multiselect(
        "📰 언론사 선택 (25곳 · 중소리그 포함)",
        options=list(FEEDS.keys()),
        default=list(FEEDS.keys())
    )

    auto_translate = st.toggle("한글 자동 번역 켜기", value=True)
    search_query = st.text_input("🔍 선수 / 구단 / 기자 검색", placeholder="예: Ornstein, 아스널, 스포르팅")
    max_items = st.slider("표시할 최대 기사 수", 10, 100, 30, step=10)

    if st.button("🔄 새로고침 (캐시 초기화)", type="primary", use_container_width=True):
        fetch_all_rumors.clear()
        load_gdrive_logos.clear()
        get_transparent_logo_bytes.clear()
        st.session_state["ko_cache"] = {}
        st.rerun()

st.title("⚽ 실시간 축구 이적 루머 대시보드 V5")
st.caption("엄격한 선수 이적 필터 · 유럽 25개 언론사 & 45명+ 기자 · 카페용 다크모드 리포트 카드(PNG 저장)")

with st.spinner("25개 해외 언론사에서 선수 이적 루머만 선별하는 중..."):
    raw_rumors = fetch_all_rumors(selected_sources, strict_mode)

target_rumors = raw_rumors[:max_items]

if auto_translate and target_rumors:
    with st.spinner("기사 제목을 한글로 번역하는 중..."):
        ko_map = translate_batch_parallel([r["title_en"] for r in target_rumors])
else:
    ko_map = {r["title_en"]: r["title_en"] for r in target_rumors}

processed = []
for item in target_rumors:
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
    processed.append(item_copy)

t1_cnt = sum(1 for x in processed if x["tier"] == 1)
t2_cnt = sum(1 for x in processed if x["tier"] == 2)
t3_cnt = sum(1 for x in processed if x["tier"] == 3)

k1, k2, k3, k4 = st.columns(4)
k1.markdown(f'<div class="kpi-card"><div class="kpi-label">선별된 선수 이적 루머</div><div class="kpi-value">{len(processed)}건</div></div>', unsafe_allow_html=True)
k2.markdown(f'<div class="kpi-card"><div class="kpi-label">🟢 Tier 1 (최상위)</div><div class="kpi-value" style="color:#10b981;">{t1_cnt}건</div></div>', unsafe_allow_html=True)
k3.markdown(f'<div class="kpi-card"><div class="kpi-label">🟡 Tier 2 (신뢰도 높음)</div><div class="kpi-value" style="color:#f59e0b;">{t2_cnt}건</div></div>', unsafe_allow_html=True)
k4.markdown(f'<div class="kpi-card"><div class="kpi-label">🔴 Tier 3 (루머 주의)</div><div class="kpi-value" style="color:#ef4444;">{t3_cnt}건</div></div>', unsafe_allow_html=True)

st.write("")

tab_all, tab_t1, tab_t2, tab_t3 = st.tabs([
    f"📋 전체 ({len(processed)})",
    f"🟢 Tier 1 핵심 ({t1_cnt})",
    f"🟡 Tier 2 유력 ({t2_cnt})",
    f"🔴 Tier 3 루머 ({t3_cnt})"
])

def render_rumor_cards(items: list, prefix: str):
    if not items:
        st.info("해당 조건에 맞는 선수 이적 루머가 없습니다.")
        return

    for idx, item in enumerate(items):
        with st.container(border=True):
            col_logo, col_content = st.columns([1, 11], vertical_alignment="center")

            logo_bytes = None
            with col_logo:
                for _, f_id in item["clubs"]:
                    if f_id:
                        logo_bytes = get_transparent_logo_bytes(f_id)
                        if logo_bytes:
                            st.image(logo_bytes, width=56)
                            break
                if not logo_bytes:
                    st.markdown("<div style='font-size:2.2rem; text-align:center;'>⚽</div>", unsafe_allow_html=True)

            with col_content:
                t_meta = TIER_META[item["tier"]]
                club_html = "".join([f'<span class="badge-club">#{html.escape(c[0])}</span>' for c in item["clubs"]])
                journo_html = (
                    f'<span class="badge-journo">🎙️ {html.escape(item["journalist"]["name"])}</span>'
                    if item["journalist"] else ""
                )
                stage_html = f'<span class="badge-stage">{html.escape(item["stage"])}</span>'

                card_html = (
                    f'<div class="tier-bar-{item["tier"]}">'
                    f'<div class="rumor-header">'
                    f'<span class="badge {t_meta["css"]}">{t_meta["badge"]}</span>'
                    f'{stage_html}'
                    f'<span class="badge-src">{html.escape(item["source"])}</span>'
                    f'{club_html}{journo_html}'
                    f'</div>'
                    f'<div class="rumor-title">{html.escape(item["title_ko"])}</div>'
                    f'<div class="rumor-meta">🌐 {html.escape(item["title_en"])} &nbsp;|&nbsp; 💰 {html.escape(item["fee"])} &nbsp;|&nbsp; 🕒 {item["rel_time"]} &nbsp;|&nbsp; '
                    f'<a href="{item["link"]}" target="_blank">원문 보기 ↗</a></div>'
                    f'</div>'
                )
                st.markdown(card_html, unsafe_allow_html=True)

                with st.expander("🎨 카페용 리포트 카드 보기 (이미지 PNG 저장)"):
                    render_visual_cafe_report(item, logo_bytes, f"{prefix}_{idx}")

with tab_all:
    render_rumor_cards(processed, "all")
with tab_t1:
    render_rumor_cards([x for x in processed if x["tier"] == 1], "t1")
with tab_t2:
    render_rumor_cards([x for x in processed if x["tier"] == 2], "t2")
with tab_t3:
    render_rumor_cards([x for x in processed if x["tier"] == 3], "t3")
