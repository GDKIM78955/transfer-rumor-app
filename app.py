import re
import os
import io
import json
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
from bs4 import BeautifulSoup
from PIL import Image
from deep_translator import GoogleTranslator

st.set_page_config(page_title="축구 이적 루머 대시보드 V5.3", page_icon="⚽", layout="wide")

DEFAULT_GDRIVE_FOLDER = "https://drive.google.com/drive/folders/1jhKbgnrWEK3t0rQuP9OYTryYrI56Ujye"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
KST = timezone(timedelta(hours=9))

st.markdown("""
<style>
.block-container { padding-top: 1.5rem; padding-bottom: 2rem; }
.kpi-card { background: rgba(128,128,128,0.08); border: 1px solid rgba(128,128,128,0.18); border-radius: 12px; padding: 14px; text-align: center; }
.kpi-label { font-size: 0.85rem; opacity: 0.75; margin-bottom: 4px; }
.kpi-value { font-size: 1.6rem; font-weight: 800; }
.rumor-header { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 6px; font-size: 0.84rem; }
.badge { display: inline-block; padding: 2px 9px; border-radius: 999px; font-weight: 700; font-size: 0.78rem; }
.badge-t1 { background: rgba(16,185,129,0.16); color: #10b981; border: 1px solid rgba(16,185,129,0.4); }
.badge-t2 { background: rgba(245,158,11,0.16); color: #f59e0b; border: 1px solid rgba(245,158,11,0.4); }
.badge-t3 { background: rgba(239,68,68,0.16); color: #ef4444; border: 1px solid rgba(239,68,68,0.4); }
.badge-src { background: rgba(128,128,128,0.14); border-radius: 6px; padding: 2px 8px; font-weight: 600; }
.badge-club { background: rgba(59,130,246,0.15); color: #3b82f6; border-radius: 6px; padding: 2px 8px; font-weight: 600; }
.badge-journo { background: rgba(168,85,247,0.15); color: #a855f7; border-radius: 6px; padding: 2px 8px; font-weight: 600; }
.badge-stage { background: rgba(6,182,212,0.15); color: #06b6d4; border-radius: 6px; padding: 2px 8px; font-weight: 700; }
.rumor-title { font-size: 1.12rem; font-weight: 700; margin: 4px 0 6px 0; line-height: 1.45; }
.rumor-meta { font-size: 0.82rem; opacity: 0.75; }
.tier-bar-1 { border-left: 5px solid #10b981; padding-left: 14px; }
.tier-bar-2 { border-left: 5px solid #f59e0b; padding-left: 14px; }
.tier-bar-3 { border-left: 5px solid #ef4444; padding-left: 14px; }
</style>
""", unsafe_allow_html=True)

# =====================================================================
# 1. 유럽 빅리그 + 중소리그 언론사 RSS (25곳) & 기자 DB
# =====================================================================
FEEDS = {
    "BBC Sport (영국)": {"url": "https://feeds.bbci.co.uk/sport/football/rss.xml", "tier": 1, "note": "영국 공영방송, 최상위 공신력"},
    "BBC Scotland (스코틀랜드)": {"url": "https://feeds.bbci.co.uk/sport/scotland/football/rss.xml", "tier": 1, "note": "스코틀랜드 최상위 공신력"},
    "The Athletic (글로벌)": {"url": "https://www.nytimes.com/athletic/rss/football/", "tier": 1, "note": "온스테인 등 1티어 기자진"},
    "The Guardian (영국)": {"url": "https://www.theguardian.com/football/rss", "tier": 1, "note": "영국 정론지, 팩트 체크 우수"},
    "Sky Sports (영국)": {"url": "https://www.skysports.com/rss/11095", "tier": 2, "note": "영국 대표 스포츠 방송"},
    "ESPN Soccer (글로벌)": {"url": "https://www.espn.com/espn/rss/soccer/news", "tier": 2, "note": "글로벌 스포츠 매체"},
    "Evening Standard (런던)": {"url": "https://www.standard.co.uk/sport/football/rss", "tier": 2, "note": "런던 구단 강점"},
    "Football.london (런던)": {"url": "https://www.football.london/all-about/transfer-news?service=rss", "tier": 2, "note": "런던 구단 전담 기자진"},
    "Football Italia (이탈리아)": {"url": "https://www.football-italia.net/feed/", "tier": 2, "note": "세리에A 현지 보도 종합"},
    "Get Football Italy (이탈리아)": {"url": "https://www.getfootballnewsitaly.com/feed/", "tier": 2, "note": "이탈리아 현지 요약"},
    "Football Espana (스페인)": {"url": "https://www.football-espana.net/feed", "tier": 2, "note": "라리가 현지 보도 종합"},
    "Get Football Spain (스페인)": {"url": "https://www.getfootballnewsspain.com/feed/", "tier": 2, "note": "스페인 현지 요약"},
    "Diario AS (스페인)": {"url": "https://en.as.com/rss/soccer/index.xml", "tier": 2, "note": "스페인 주요 스포츠지"},
    "GGFN (독일 분데스리가)": {"url": "https://www.getfootballnewsgermany.com/feed/", "tier": 2, "note": "독일 현지 종합"},
    "GFFN (프랑스 리그1)": {"url": "https://www.getfootballnewsfrance.com/feed/", "tier": 2, "note": "프랑스 현지 종합"},
    "Get Football Benelux (네덜란드/벨기에)": {"url": "https://getfootballnewsbene.com/feed/", "tier": 2, "note": "에레디비시·벨기에 유망주"},
    "Football Oranje (네덜란드)": {"url": "https://www.football-oranje.com/feed/", "tier": 2, "note": "네덜란드 전문"},
    "PortuGOAL (포르투갈)": {"url": "https://portugoal.net/index.php?format=feed&type=rss", "tier": 2, "note": "포르투갈 리그 전문"},
    "Turkish Football (튀르키예)": {"url": "https://turkish-football.com/feed/", "tier": 2, "note": "튀르키예 리그 전문"},
    "Mirror Transfer (영국)": {"url": "https://www.mirror.co.uk/sport/football/transfer-news/?service=rss", "tier": 3, "note": "영국 타블로이드"},
    "talkSPORT (영국)": {"url": "https://talksport.com/football/feed/", "tier": 3, "note": "속보 빠름, 기자별 편차"},
    "Metro Football (영국)": {"url": "https://metro.co.uk/sport/football/feed/", "tier": 3, "note": "타 매체 인용 루머 다수"},
    "Daily Mail Football (영국)": {"url": "https://www.dailymail.co.uk/sport/football/index.rss", "tier": 3, "note": "전담 기자 외 찌라시 주의"},
    "TEAMtalk (영국)": {"url": "https://www.teamtalk.com/feed", "tier": 3, "note": "이적 루머 전문"},
    "CaughtOffside (영국/이적)": {"url": "https://www.caughtoffside.com/feed/", "tier": 3, "note": "로마노 칼럼 외 교차검증 필요"},
}

JOURNALISTS = {
    "romano": ("파브리지오 로마노", 1, "유럽 전역 / Here We Go"),
    "ornstein": ("데이비드 온스테인", 1, "EPL 최상위 / The Athletic"),
    "plettenberg": ("플로리안 플레텐베르크", 1, "분데스리가 / Sky DE"),
    "di marzio": ("잔루카 디 마르지오", 1, "세리에A / Sky IT"),
    "moretto": ("마테오 모레토", 1, "스페인·이탈리아 / Relevo"),
    "paul joyce": ("폴 조이스", 1, "리버풀 전담 / The Times"),
    "mokbel": ("사미 목벨", 1, "런던 구단 / BBC·Mail"),
    "simon stone": ("사이먼 스톤", 1, "맨유·맨시티 / BBC"),
    "john percy": ("존 퍼시", 1, "미들랜즈 / Telegraph"),
    "alasdair gold": ("알레스데어 골드", 1, "토트넘 전담"),
    "cortegana": ("마리오 코르테가나", 1, "레알 마드리드 / The Athletic"),
    "loic tanzi": ("로익 탄지", 1, "프랑스·PSG / L'Equipe"),
    "fabrice hawkins": ("파브리스 호킨스", 1, "프랑스·PSG / RMC"),
    "patrick berger": ("파트리크 베르거", 1, "분데스리가 / Sky DE"),
    "kerry hau": ("케리 하우", 1, "바이에른 뮌헨 / Sky DE"),
    "james ducker": ("제임스 더커", 1, "맨유·맨시티 / Telegraph"),
    "paul hirst": ("폴 허스트", 1, "맨유·맨시티 / The Times"),
    "mike verweij": ("마이크 페르베이", 1, "네덜란드 최상위"),
    "rik elfrink": ("릭 엘프링크", 1, "PSV·네덜란드 최상위"),
    "sabuncuoglu": ("야으즈 사분주오을루", 1, "튀르키예 최상위"),
    "tavolieri": ("사샤 타볼리에리", 1, "벨기에·프랑스권 유망주"),
    "bruno andrade": ("브루노 안드라데", 1, "포르투갈·브라질 전문"),
    "matt law": ("맷 로", 2, "첼시·런던 / Telegraph"),
    "ben jacobs": ("벤 제이콥스", 2, "EPL·사우디"),
    "kinsella": ("니자르 킨셀라", 2, "첼시 전담 / BBC"),
    "pedulla": ("알프레도 페둘라", 2, "세리에A"),
    "gerard romero": ("헤라르드 로메로", 2, "바르셀로나 전문"),
    "santi aouna": ("산티 아우나", 2, "프랑스·중동"),
    "dharmesh sheth": ("다르메쉬 셰스", 2, "EPL / Sky Sports"),
    "alex crook": ("알렉스 크룩", 2, "EPL / talkSPORT"),
    "melissa reddy": ("멜리사 레디", 2, "리버풀·EPL / Sky Sports"),
    "pedro sepulveda": ("페드루 세풀베다", 2, "포르투갈 리그 전문"),
    "ekrem konur": ("에크렘 코누르", 3, "찌라시 비중 높음 주의"),
    "rudy galetti": ("루디 갈레티", 3, "루머 비중 높음 주의"),
    "nicolo schira": ("니콜로 스키라", 3, "적중률 편차 큼"),
}

TIER_META = {
    1: {"badge": "🟢 Tier 1 (최상위)", "short": "Tier 1 (최상위 공신력)", "css": "badge-t1", "score": "9.2", "pct": "92%", "color": "#10b981", "comment": "유럽 최상위 공신력 소스입니다. 실제 협상 및 이적 성사 가능성이 매우 높습니다."},
    2: {"badge": "🟡 Tier 2 (신뢰도 높음)", "short": "Tier 2 (높은 신뢰도)", "css": "badge-t2", "score": "7.5", "pct": "75%", "color": "#f59e0b", "comment": "현지 유력지·전담 기자 기반 보도입니다. 구단의 구체적 관심 또는 접촉 단계입니다."},
    3: {"badge": "🔴 Tier 3 (루머 주의)", "short": "Tier 3 (루머·교차검증 필요)", "css": "badge-t3", "score": "4.5", "pct": "45%", "color": "#ef4444", "comment": "속보성 타블로이드·루머 매체입니다. 1~2티어 후속 보도로 교차 검증이 필요합니다."},
}

# (한글 대표명, 드라이브 파일명 매칭용 별칭 리스트, 공식 투명 PNG 백업 URL)
CLUB_DB = {
    "arsenal": ("아스널", ["아스널", "아스날", "arsenal"], "https://a.espncdn.com/i/teamlogos/soccer/500/359.png"),
    "chelsea": ("첼시", ["첼시", "chelsea"], "https://a.espncdn.com/i/teamlogos/soccer/500/363.png"),
    "liverpool": ("리버풀", ["리버풀", "liverpool"], "https://a.espncdn.com/i/teamlogos/soccer/500/364.png"),
    "man city": ("맨시티", ["맨시티", "맨체스터시티", "mancity", "manchestercity"], "https://a.espncdn.com/i/teamlogos/soccer/500/382.png"),
    "manchester city": ("맨시티", ["맨시티", "맨체스터시티", "mancity", "manchestercity"], "https://a.espncdn.com/i/teamlogos/soccer/500/382.png"),
    "man utd": ("맨유", ["맨유", "맨체스터유나이티드", "manutd", "manchesterunited"], "https://a.espncdn.com/i/teamlogos/soccer/500/360.png"),
    "manchester united": ("맨유", ["맨유", "맨체스터유나이티드", "manutd", "manchesterunited"], "https://a.espncdn.com/i/teamlogos/soccer/500/360.png"),
    "tottenham": ("토트넘", ["토트넘", "토트넘홋스퍼", "tottenham", "spurs"], "https://a.espncdn.com/i/teamlogos/soccer/500/367.png"),
    "spurs": ("토트넘", ["토트넘", "토트넘홋스퍼", "tottenham", "spurs"], "https://a.espncdn.com/i/teamlogos/soccer/500/367.png"),
    "newcastle": ("뉴캐슬", ["뉴캐슬", "뉴캐슬유나이티드", "newcastle"], "https://a.espncdn.com/i/teamlogos/soccer/500/361.png"),
    "aston villa": ("아스톤빌라", ["아스톤빌라", "애스턴빌라", "astonvilla"], "https://a.espncdn.com/i/teamlogos/soccer/500/362.png"),
    "west ham": ("웨스트햄", ["웨스트햄", "westham"], "https://a.espncdn.com/i/teamlogos/soccer/500/371.png"),
    "brighton": ("브라이튼", ["브라이튼", "브라이턴", "brighton"], "https://a.espncdn.com/i/teamlogos/soccer/500/331.png"),
    "everton": ("에버튼", ["에버튼", "에버턴", "everton"], "https://a.espncdn.com/i/teamlogos/soccer/500/368.png"),
    "fulham": ("풀럼", ["풀럼", "풀햄", "fulham"], "https://a.espncdn.com/i/teamlogos/soccer/500/370.png"),
    "crystal palace": ("크리스탈팰리스", ["크리스탈팰리스", "크리스털팰리스", "crystalpalace"], "https://a.espncdn.com/i/teamlogos/soccer/500/384.png"),
    "brentford": ("브렌트포드", ["브렌트포드", "brentford"], "https://a.espncdn.com/i/teamlogos/soccer/500/337.png"),
    "wolves": ("울버햄튼", ["울버햄튼", "울브스", "wolves"], "https://a.espncdn.com/i/teamlogos/soccer/500/380.png"),
    "nottingham forest": ("노팅엄", ["노팅엄", "노팅엄포레스트", "nottingham"], "https://a.espncdn.com/i/teamlogos/soccer/500/393.png"),
    "bournemouth": ("본머스", ["본머스", "bournemouth"], "https://a.espncdn.com/i/teamlogos/soccer/500/349.png"),
    "real madrid": ("레알마드리드", ["레알마드리드", "레알", "realmadrid"], "https://a.espncdn.com/i/teamlogos/soccer/500/86.png"),
    "barcelona": ("바르셀로나", ["바르셀로나", "바르샤", "barcelona"], "https://a.espncdn.com/i/teamlogos/soccer/500/83.png"),
    "atletico": ("아틀레티코", ["아틀레티코", "아틀레티코마드리드", "atletico"], "https://a.espncdn.com/i/teamlogos/soccer/500/1068.png"),
    "bayern": ("바이에른뮌헨", ["바이에른뮌헨", "뮌헨", "bayern"], "https://a.espncdn.com/i/teamlogos/soccer/500/132.png"),
    "dortmund": ("도르트문트", ["도르트문트", "dortmund"], "https://a.espncdn.com/i/teamlogos/soccer/500/124.png"),
    "leverkusen": ("레버쿠젠", ["레버쿠젠", "leverkusen"], "https://a.espncdn.com/i/teamlogos/soccer/500/131.png"),
    "leipzig": ("라이프치히", ["라이프치히", "leipzig"], "https://a.espncdn.com/i/teamlogos/soccer/500/11420.png"),
    "juventus": ("유벤투스", ["유벤투스", "juventus"], "https://a.espncdn.com/i/teamlogos/soccer/500/111.png"),
    "ac milan": ("AC밀란", ["ac밀란", "밀란", "acmilan"], "https://a.espncdn.com/i/teamlogos/soccer/500/103.png"),
    "inter": ("인터밀란", ["인터밀란", "인테르", "inter"], "https://a.espncdn.com/i/teamlogos/soccer/500/110.png"),
    "napoli": ("나폴리", ["나폴리", "napoli"], "https://a.espncdn.com/i/teamlogos/soccer/500/114.png"),
    "roma": ("AS로마", ["as로마", "로마", "roma"], "https://a.espncdn.com/i/teamlogos/soccer/500/104.png"),
    "lazio": ("라치오", ["라치오", "lazio"], "https://a.espncdn.com/i/teamlogos/soccer/500/112.png"),
    "atalanta": ("아탈란타", ["아탈란타", "atalanta"], "https://a.espncdn.com/i/teamlogos/soccer/500/105.png"),
    "psg": ("PSG", ["psg", "파리생제르맹", "파리"], "https://a.espncdn.com/i/teamlogos/soccer/500/160.png"),
    "paris saint-germain": ("PSG", ["psg", "파리생제르맹", "파리"], "https://a.espncdn.com/i/teamlogos/soccer/500/160.png"),
    "marseille": ("마르세유", ["마르세유", "marseille"], "https://a.espncdn.com/i/teamlogos/soccer/500/176.png"),
    "lyon": ("리옹", ["리옹", "lyon"], "https://a.espncdn.com/i/teamlogos/soccer/500/167.png"),
    "monaco": ("모나코", ["모나코", "monaco"], "https://a.espncdn.com/i/teamlogos/soccer/500/174.png"),
    "sporting": ("스포르팅", ["스포르팅", "sporting"], "https://a.espncdn.com/i/teamlogos/soccer/500/2250.png"),
    "benfica": ("벤피카", ["벤피카", "benfica"], "https://a.espncdn.com/i/teamlogos/soccer/500/1929.png"),
    "porto": ("포르투", ["포르투", "porto"], "https://a.espncdn.com/i/teamlogos/soccer/500/437.png"),
    "fenerbahce": ("페네르바체", ["페네르바체", "fenerbahce"], "https://a.espncdn.com/i/teamlogos/soccer/500/436.png"),
    "galatasaray": ("갈라타사라이", ["갈라타사라이", "galatasaray"], "https://a.espncdn.com/i/teamlogos/soccer/500/432.png"),
    "ajax": ("아약스", ["아약스", "ajax"], "https://a.espncdn.com/i/teamlogos/soccer/500/139.png"),
    "psv": ("PSV", ["psv", "에인트호번"], "https://a.espncdn.com/i/teamlogos/soccer/500/148.png"),
    "feyenoord": ("페예노르트", ["페예노르트", "feyenoord"], "https://a.espncdn.com/i/teamlogos/soccer/500/142.png"),
    "celtic": ("셀틱", ["셀틱", "celtic"], "https://a.espncdn.com/i/teamlogos/soccer/500/256.png"),
    "rangers": ("레인저스", ["레인저스", "rangers"], "https://a.espncdn.com/i/teamlogos/soccer/500/257.png"),
}

STRICT_TRANSFER_PHRASES = [
    "here we go", "transfer", "release clause", "buyout clause", "asking price",
    "medical", "loan move", "loan deal", "permanent deal", "swap deal", "free transfer",
    "bid for", "bids for", "offer for", "offers for", "linked with", "targeting", "targeted by",
    "interested in", "eyeing", "in talks to sign", "set to sign", "close to signing",
    "want to sign", "wants to sign", "race to sign", "battle to sign", "move for",
    "agree deal", "personal terms", "transfer fee", "wishlist", "gossip", "dealsheet",
    "new deal", "new contract", "contract extension", "extend contract", "willing to pay"
]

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

# =====================================================================
# 2. 원문 기사 본문 스크래핑 + Gemini 최신 모델 심층 분석
# =====================================================================
def fetch_article_body(url: str, fallback_summary: str = "") -> str:
    try:
        res = requests.get(url, headers=HEADERS, timeout=8)
        if res.status_code == 200:
            soup = BeautifulSoup(res.text, "html.parser")
            for tag in soup(["script", "style", "nav", "header", "footer", "aside"]):
                tag.decompose()
            paragraphs = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
            valid_p = [p for p in paragraphs if len(p) > 40]
            body = "\n".join(valid_p)
            if len(body) > 150:
                return body[:4000]
    except Exception:
        pass
    clean_fallback = re.sub(r"<[^>]+>", " ", fallback_summary or "").strip()
    return clean_fallback[:2000]

def analyze_article_with_gemini(api_key: str, primary_model: str, item: dict, article_body: str):
    models_to_try = [primary_model]
    fallback_model = "gemini-3.8-flash" if primary_model == "gemini-3.5-flash-lite" else "gemini-3.5-flash-lite"
    models_to_try.append(fallback_model)

    prompt = f"""
당신은 유럽 축구 이적시장 전문 애널리스트입니다. 아래 해외 축구 기사 제목과 원문 본문을 읽고, 한국 축구 팬 카페용 스카우팅 리포트 데이터를 JSON으로만 출력하세요.

[기사 정보]
- 언론사: {item['source']} (Tier {item['tier']})
- 원문 제목: {item['title_en']}
- 원문 본문:
{article_body if article_body else "(본문 수집 불가 - 제목 기준으로만 분석)"}

[출력 JSON 형식 - 반드시 아래 키만 정확히 사용]
{{
  "player_name": "기사에서 언급된 핵심 선수 한글명 (여러 명이면 대표 1명, 없으면 '복수 선수 / 구단 동향')",
  "age_pos": "나이 및 포지션 (예: '만 24세 · 센터백', 기사에 없으면 '포지션 미상')",
  "from_club": "현재 원소속팀 한글명 (기사에 없으면 '소속팀 미상')",
  "to_club": "영입 추진 구단 한글명 (기사에 없으면 '복수 구단 관심')",
  "fee": "기사 본문에 언급된 이적료/계약 조건 (예: '€45m (약 675억 원)', 없으면 '금액 미공개')",
  "stage": "이적 진행 단계 (확정/오피셜, 협상 임박, 오퍼/협상, 재계약 논의, 관심/링크 중 택1)",
  "headline_ko": "카페 게시글 제목으로 쓸 임팩트 있는 한국어 한 줄 요약",
  "summary_points": ["원문 본문 기반 핵심 팩트 1", "핵심 팩트 2", "핵심 팩트 3"],
  "scout_comment": "전술적 배경, 이적 성사 가능성 및 관전 포인트 2문장"
}}
"""

    last_err = ""
    for model_name in models_to_try:
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key.strip()}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}
        }
        try:
            res = requests.post(endpoint, json=payload, timeout=20)
            if res.status_code == 200:
                data = res.json()
                raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(raw_text)
                parsed["_used_model"] = model_name
                return parsed, None
            elif res.status_code == 429:
                last_err = f"{model_name} 무료 한도 초과 (429)"
                continue
            else:
                last_err = f"{model_name} 오류 ({res.status_code})"
        except Exception as e:
            last_err = str(e)

    return None, last_err

# =====================================================================
# 3. 구글 드라이브 로고 + 투명 백업 로고 2중 안전장치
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
            entries = re.findall(r'id="entry-([a-zA-Z0-9_-]+)".*?<div class="flip-entry-title">([^<]+)</div>', res.text, re.S)
            for file_id, raw_name in entries:
                filename = html.unescape(raw_name).strip()
                base_name, ext = os.path.splitext(filename)
                if ext.lower() in [".png", ".jpg", ".jpeg", ".webp"]:
                    logos[base_name.replace(" ", "").lower()] = file_id
    except Exception:
        pass
    return logos

@st.cache_data(ttl=3600, show_spinner=False)
def get_logo_bytes(file_id: str = None, fallback_url: str = None):
    """구글 드라이브 로고(자동 투명화) 우선 시도 -> 실패 시 투명 백업 PNG 반환"""
    urls = []
    if file_id:
        urls.extend([
            f"https://lh3.googleusercontent.com/d/{file_id}=s256",
            f"https://drive.google.com/thumbnail?id={file_id}&sz=w200",
            f"https://drive.google.com/uc?export=download&id={file_id}",
        ])
    if fallback_url:
        urls.append(fallback_url)

    img = None
    for url in urls:
        try:
            res = requests.get(url, headers=HEADERS, timeout=6)
            if res.status_code == 200:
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

    # 이미 투명 배경이면 그대로 여백만 정리해 반환
    if sum(1 for c in corners if c[3] < 20) >= 3:
        bbox = img.getbbox()
        if bbox:
            img = img.crop(bbox)
        out = io.BytesIO()
        img.save(out, format="PNG")
        return out.getvalue()

    def is_bg(r, g, b, a):
        return a < 20 or ((max(r, g, b) - min(r, g, b)) <= 22 and min(r, g, b) >= 175)

    visited, queue = set(), deque()
    for x in range(w):
        for y in (0, h - 1):
            if is_bg(*pixels[x, y]):
                queue.append((x, y)); visited.add((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if (x, y) not in visited and is_bg(*pixels[x, y]):
                queue.append((x, y)); visited.add((x, y))
    while queue:
        cx, cy = queue.popleft()
        pixels[cx, cy] = (0, 0, 0, 0)
        for dx, dy in [(-1,-1),(0,-1),(1,-1),(-1,0),(1,0),(-1,1),(0,1),(1,1)]:
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in visited and is_bg(*pixels[nx, ny]):
                visited.add((nx, ny)); queue.append((nx, ny))
    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()

def find_gdrive_file_id(aliases: list, gdrive_logos: dict):
    for alias in aliases:
        norm = alias.replace(" ", "").lower()
        if norm in gdrive_logos:
            return gdrive_logos[norm]
        for g_key, f_id in gdrive_logos.items():
            if len(g_key) >= 2 and (g_key in norm or norm in g_key):
                return f_id
    return None

def detect_clubs(title_en: str, title_ko: str, gdrive_logos: dict):
    """구단 감지 -> (구단명, 드라이브_ID, 백업_투명PNG_URL) 리스트 반환"""
    t_en, t_ko_norm = title_en.lower(), title_ko.replace(" ", "").lower()
    found = {}
    for eng_key, (kr_name, aliases, fallback_url) in CLUB_DB.items():
        if eng_key in t_en and kr_name not in found:
            f_id = find_gdrive_file_id(aliases, gdrive_logos)
            found[kr_name] = (f_id, fallback_url)
    for g_key, f_id in gdrive_logos.items():
        if len(g_key) >= 2 and g_key in t_ko_norm and not any(g_key in k.replace(" ", "").lower() for k in found):
            found[g_key] = (f_id, None)
    return [(k, v[0], v[1]) for k, v in found.items()]

def translate_one(text: str) -> str:
    try:
        res = requests.get("https://translate.googleapis.com/translate_a/single", params={"client": "gtx", "sl": "auto", "tl": "ko", "dt": "t", "q": text}, headers=HEADERS, timeout=5)
        if res.status_code == 200:
            translated = "".join(part[0] for part in res.json()[0] if part[0]).strip()
            if translated:
                return translated
    except Exception:
        pass
    try:
        return GoogleTranslator(source="auto", target="ko").translate(text) or text
    except Exception:
        return text

def translate_batch_parallel(texts: list) -> dict:
    if "ko_cache" not in st.session_state:
        st.session_state["ko_cache"] = {}
    cache = st.session_state["ko_cache"]
    to_tr = [t for t in texts if t not in cache]
    if to_tr:
        with ThreadPoolExecutor(max_workers=8) as ex:
            for orig, ko in zip(to_tr, ex.map(translate_one, to_tr)):
                if ko != orig:
                    cache[orig] = ko
    return {t: cache.get(t, t) for t in texts}

def is_strict_player_transfer(title: str, strict_mode: bool = True) -> bool:
    t = title.lower()
    if any(ex in t for ex in EXCLUDE_KEYWORDS):
        return False
    has_phrase = any(p in t for p in STRICT_TRANSFER_PHRASES)
    return has_phrase if strict_mode else (has_phrase or any(k in t for k in ("sign", "deal", "bid", "loan", "target")))

def extract_fee(title: str) -> str:
    m = re.search(r"([€£$]\s?\d+(?:\.\d+)?\s?(?:m|million|k|bn)?)", title, re.I)
    if m:
        return m.group(1).strip()
    t = title.lower()
    if "free transfer" in t or "free agent" in t:
        return "FA (무료)"
    return "임대 (Loan)" if "loan" in t else "금액 미공개"

def detect_stage(title: str) -> str:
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

def detect_journalist(title: str):
    t = title.lower()
    for key, (kr_name, tier, note) in JOURNALISTS.items():
        if key in t:
            return {"name": kr_name, "tier": tier, "note": note}
    return None

def parse_date(date_str: str):
    try:
        dt = parsedate_to_datetime(date_str)
        return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).astimezone(KST)
    except Exception:
        return datetime(1970, 1, 1, tzinfo=KST)

def format_relative_time(dt: datetime) -> str:
    secs = int((datetime.now(KST) - dt).total_seconds())
    if secs < 0: return "방금 전"
    if secs < 3600: return f"{max(1, secs // 60)}분 전"
    if secs < 86400: return f"{secs // 3600}시간 전"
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
                dt = parse_date(entry.get("published", entry.get("updated", "")))
                journo = detect_journalist(title)
                items.append({
                    "source": source_name, "source_note": meta["note"], "journalist": journo,
                    "tier": journo["tier"] if journo else meta["tier"],
                    "fee": extract_fee(title), "stage": detect_stage(title),
                    "title_en": title, "summary_rss": entry.get("summary", ""),
                    "published_kst": dt.strftime("%Y-%m-%d %H:%M KST"),
                    "rel_time": format_relative_time(dt), "dt": dt, "link": entry.get("link", ""),
                })
    except Exception:
        pass
    return items

@st.cache_data(ttl=300, show_spinner=False)
def fetch_all_rumors(selected_sources, strict_mode: bool):
    all_results = []
    with ThreadPoolExecutor(max_workers=15) as ex:
        for f in [ex.submit(fetch_single_feed, s, FEEDS[s], strict_mode) for s in selected_sources]:
            all_results.extend(f.result())
    all_results.sort(key=lambda x: x["dt"], reverse=True)
    return all_results

# =====================================================================
# 4. 카페용 다크모드 리포트 카드 (AI 원문 분석 결과 반영 + PNG 저장)
# =====================================================================
def render_visual_cafe_report(item: dict, logo_bytes, card_idx: str, ai_data: dict = None):
    t_meta = TIER_META[item["tier"]]
    accent = t_meta["color"]
    journo_str = f"{item['journalist']['name']}" if item["journalist"] else "현지 취재진"

    if ai_data:
        player_name = ai_data.get("player_name", "선수명 확인 필요")
        age_pos = ai_data.get("age_pos", "포지션 정보")
        from_club = ai_data.get("from_club", "원소속팀")
        to_club = ai_data.get("to_club", "영입 추진 구단")
        fee_val = ai_data.get("fee", item["fee"])
        stage_val = ai_data.get("stage", item["stage"])
        headline = ai_data.get("headline_ko", item["title_ko"])
        points_html = "".join([f"<li>{html.escape(p)}</li>" for p in ai_data.get("summary_points", [])])
        comment = ai_data.get("scout_comment", t_meta["comment"])
        route_badge = f"🏟️ {html.escape(from_club)} ➔ {html.escape(to_club)}"
        ai_tag = f"✨ AI 원문 분석 ({ai_data.get('_used_model', 'Gemini')})"
    else:
        player_name = item["title_ko"]
        age_pos = f"{item['source']} 보도"
        fee_val = item["fee"]
        stage_val = item["stage"]
        headline = item["title_en"]
        points_html = "<li>상단 [✨ AI 원문 분석] 버튼을 누르면 기사 본문을 읽어 선수명·이적료·핵심 팩트를 자동으로 채워줍니다.</li>"
        comment = t_meta["comment"]
        clubs_str = " · ".join([c[0] for c in item["clubs"]]) if item["clubs"] else "유럽 이적시장"
        route_badge = f"🏟️ {html.escape(clubs_str)}"
        ai_tag = "기본 리포트 모드"

    logo_html = (
        f'<img src="data:image/png;base64,{base64.b64encode(logo_bytes).decode()}" style="width:58px;height:58px;object-fit:contain;" />'
        if logo_bytes else '<div style="font-size:36px;">⚽</div>'
    )

    card_id = f"report-card-{card_idx}"
    report_html = f"""
    <!DOCTYPE html><html><head><meta charset="utf-8">
    <script src="https://cdn.jsdelivr.net/npm/html2canvas@1.4.1/dist/html2canvas.min.js"></script>
    <style>
      body {{ margin:0; padding:6px; background:transparent; font-family:-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Malgun Gothic",sans-serif; color:#f8fafc; }}
      .card {{ background:linear-gradient(145deg,#0b1120 0%,#111c33 100%); border:1px solid #1e293b; border-radius:18px; padding:22px; max-width:780px; box-shadow:0 12px 28px rgba(0,0,0,0.45); }}
      .top {{ display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:16px; }}
      .pill-blue {{ background:linear-gradient(90deg,#2563eb,#3b82f6); color:#fff; font-weight:800; font-size:11px; padding:5px 12px; border-radius:999px; }}
      .pill-dark {{ background:#1e293b; color:#cbd5e1; font-weight:600; font-size:11px; padding:5px 12px; border-radius:999px; border:1px solid #334155; }}
      .hero {{ display:flex; justify-content:space-between; align-items:center; gap:16px; background:rgba(15,23,42,0.8); border:1px solid #1e293b; border-radius:14px; padding:18px; margin-bottom:14px; }}
      .hero-l {{ display:flex; align-items:center; gap:16px; flex:1; }}
      .logo-box {{ width:72px; height:72px; border-radius:14px; background:#0f172a; border:1px solid #334155; display:flex; align-items:center; justify-content:center; flex-shrink:0; }}
      .eyebrow {{ color:#38bdf8; font-size:11px; font-weight:800; letter-spacing:0.8px; margin-bottom:4px; }}
      .player {{ font-size:22px; font-weight:900; color:#fff; margin-bottom:6px; line-height:1.25; }}
      .headline {{ font-size:13px; color:#cbd5e1; margin-bottom:8px; line-height:1.4; }}
      .sub-pills {{ display:flex; flex-wrap:wrap; gap:6px; }}
      .sub-pill {{ background:#1e293b; color:#94a3b8; font-size:11px; padding:3px 9px; border-radius:6px; }}
      .gauge {{ width:82px; height:82px; border-radius:50%; flex-shrink:0; border:4px solid {accent}; background:rgba(15,23,42,0.9); display:flex; flex-direction:column; align-items:center; justify-content:center; box-shadow:0 0 18px {accent}44; }}
      .g-score {{ font-size:20px; font-weight:900; color:{accent}; }}
      .g-lbl {{ font-size:10px; color:#94a3b8; }}
      .grid-4 {{ display:grid; grid-template-columns:repeat(4,1fr); gap:10px; margin-bottom:14px; }}
      .stat {{ background:rgba(15,23,42,0.8); border:1px solid #1e293b; border-radius:12px; padding:12px 10px; text-align:center; }}
      .s-lbl {{ font-size:11px; color:#94a3b8; margin-bottom:5px; }}
      .s-val {{ font-size:14.5px; font-weight:800; color:#f8fafc; }}
      .intel {{ display:grid; grid-template-columns:1.35fr 1fr; gap:12px; }}
      .panel {{ background:rgba(15,23,42,0.8); border:1px solid #1e293b; border-radius:12px; padding:14px; }}
      .p-title {{ font-size:12px; font-weight:800; color:#38bdf8; margin-bottom:8px; }}
      ul {{ margin:0; padding-left:18px; font-size:12.5px; color:#e2e8f0; line-height:1.6; }}
      .p-txt {{ font-size:12.5px; color:#cbd5e1; line-height:1.55; }}
      .dl-btn {{ margin-top:10px; background:#2563eb; color:#fff; border:none; border-radius:8px; padding:8px 16px; font-size:13px; font-weight:700; cursor:pointer; }}
    </style></head><body>
      <div id="{card_id}" class="card">
        <div class="top">
          <div style="display:flex;gap:8px;align-items:center;">
            <span class="pill-blue">TRANSFER REPORT · {html.escape(stage_val)}</span>
            <span class="pill-dark">{html.escape(ai_tag)}</span>
          </div>
          <span class="pill-dark">{route_badge}</span>
        </div>
        <div class="hero">
          <div class="hero-l">
            <div class="logo-box">{logo_html}</div>
            <div>
              <div class="eyebrow">OFFICIAL TRANSFER SCOUTING REPORT</div>
              <div class="player">{html.escape(player_name)}</div>
              <div class="headline">{html.escape(headline)}</div>
              <div class="sub-pills">
                <span class="sub-pill">👤 {html.escape(age_pos)}</span>
                <span class="sub-pill">📰 {html.escape(item['source'])}</span>
                <span class="sub-pill">🎙️ {html.escape(journo_str)}</span>
              </div>
            </div>
          </div>
          <div class="gauge">
            <div class="g-score">★{t_meta['score']}</div>
            <div class="g-lbl">신뢰도 {t_meta['pct']}</div>
          </div>
        </div>
        <div class="grid-4">
          <div class="stat"><div class="s-lbl">공신력 등급</div><div class="s-val" style="color:{accent};">TIER {item['tier']}</div></div>
          <div class="stat"><div class="s-lbl">이적료 / 조건</div><div class="s-val" style="color:#38bdf8;">{html.escape(fee_val)}</div></div>
          <div class="stat"><div class="s-lbl">진행 단계</div><div class="s-val" style="color:#34d399;">{html.escape(stage_val)}</div></div>
          <div class="stat"><div class="s-lbl">보도 시각</div><div class="s-val">{html.escape(item['rel_time'])}</div></div>
        </div>
        <div class="intel">
          <div class="panel"><div class="p-title">📌 원문 기반 핵심 요약</div><ul>{points_html}</ul></div>
          <div class="panel"><div class="p-title" style="color:{accent};">🛡️ 스카우팅 체크포인트</div><div class="p-txt">{html.escape(comment)}</div></div>
        </div>
      </div>
      <button class="dl-btn" onclick="downloadCard()">📸 카페용 리포트 이미지(PNG) 저장</button>
      <script>
        function downloadCard() {{
          html2canvas(document.getElementById('{card_id}'), {{ backgroundColor:'#0b1120', scale:2 }}).then(canvas => {{
            const a = document.createElement('a'); a.download = 'transfer_report_{card_idx}.png'; a.href = canvas.toDataURL('image/png'); a.click();
          }});
        }}
      </script>
    </body></html>
    """
    components.html(report_html, height=520, scrolling=False)

# =====================================================================
# 5. 사이드바 & 메인 화면
# =====================================================================
if "ai_reports" not in st.session_state:
    st.session_state["ai_reports"] = {}

with st.sidebar:
    st.header("🤖 AI 원문 분석 설정")
    gemini_key = st.text_input("🔑 Gemini API 키 (무료)", type="password", help="Google AI Studio에서 무료 발급. 버튼을 누른 기사 1건만 분석합니다.")
    ai_model = st.selectbox("⚡ 기본 AI 모델 (한도 초과 시 자동 전환)", ["gemini-3.5-flash-lite", "gemini-3.8-flash"], index=0)

    st.divider()
    st.header("⚙️ 대시보드 필터")
    strict_mode = st.toggle("🎯 엄격한 선수 이적 필터 (잡기사 차단)", value=True)
    gdrive_url = st.text_input("📁 구글 드라이브 로고 폴더 URL", value=DEFAULT_GDRIVE_FOLDER)
    gdrive_logos = load_gdrive_logos(gdrive_url)
    st.caption(f"드라이브 로고 {len(gdrive_logos)}개 연동 + 공식 투명 로고 백업" if gdrive_logos else "공식 투명 로고 사용 중")

    selected_sources = st.multiselect("📰 언론사 선택 (25곳)", options=list(FEEDS.keys()), default=list(FEEDS.keys()))
    auto_translate = st.toggle("한글 자동 번역 켜기 (무료)", value=True)
    search_query = st.text_input("🔍 선수 / 구단 / 기자 검색", placeholder="예: Ornstein, 아스널, 스포르팅")
    max_items = st.slider("표시할 최대 기사 수", 10, 100, 30, step=10)

    if st.button("🔄 새로고침 (캐시 초기화)", type="primary", use_container_width=True):
        fetch_all_rumors.clear(); load_gdrive_logos.clear(); get_logo_bytes.clear()
        st.session_state["ko_cache"] = {}
        st.rerun()

st.title("⚽ 실시간 축구 이적 루머 대시보드 V5.3")
st.caption("무료 수집·번역(한도 0 소모) · 선택한 기사만 원문 본문 AI 심층 분석 · 투명 구단 로고 · 카페용 PNG 리포트")

with st.spinner("25개 해외 언론사에서 선수 이적 루머만 선별하는 중..."):
    raw_rumors = fetch_all_rumors(selected_sources, strict_mode)

target_rumors = raw_rumors[:max_items]
ko_map = translate_batch_parallel([r["title_en"] for r in target_rumors]) if (auto_translate and target_rumors) else {r["title_en"]: r["title_en"] for r in target_rumors}

processed = []
for item in target_rumors:
    title_ko = ko_map.get(item["title_en"], item["title_en"])
    clubs = detect_clubs(item["title_en"], title_ko, gdrive_logos)
    if search_query:
        q = search_query.lower()
        txt = f"{item['title_en']} {title_ko} {' '.join(c[0] for c in clubs)} {item['journalist']['name'] if item['journalist'] else ''} {item['source']}".lower()
        if q not in txt:
            continue
    c = item.copy(); c["title_ko"] = title_ko; c["clubs"] = clubs
    processed.append(c)

t1, t2, t3 = sum(x["tier"]==1 for x in processed), sum(x["tier"]==2 for x in processed), sum(x["tier"]==3 for x in processed)
k1, k2, k3, k4 = st.columns(4)
k1.markdown(f'<div class="kpi-card"><div class="kpi-label">선별된 선수 이적 루머</div><div class="kpi-value">{len(processed)}건</div></div>', unsafe_allow_html=True)
k2.markdown(f'<div class="kpi-card"><div class="kpi-label">🟢 Tier 1 (최상위)</div><div class="kpi-value" style="color:#10b981;">{t1}건</div></div>', unsafe_allow_html=True)
k3.markdown(f'<div class="kpi-card"><div class="kpi-label">🟡 Tier 2 (신뢰도 높음)</div><div class="kpi-value" style="color:#f59e0b;">{t2}건</div></div>', unsafe_allow_html=True)
k4.markdown(f'<div class="kpi-card"><div class="kpi-label">🔴 Tier 3 (루머 주의)</div><div class="kpi-value" style="color:#ef4444;">{t3}건</div></div>', unsafe_allow_html=True)
st.write("")

tab_all, tab_t1, tab_t2, tab_t3 = st.tabs([f"📋 전체 ({len(processed)})", f"🟢 Tier 1 ({t1})", f"🟡 Tier 2 ({t2})", f"🔴 Tier 3 ({t3})"])

def render_rumor_cards(items: list, prefix: str):
    if not items:
        st.info("해당 조건에 맞는 선수 이적 루머가 없습니다.")
        return
    for idx, item in enumerate(items):
        with st.container(border=True):
            col_logo, col_content = st.columns([1, 11], vertical_alignment="center")
            logo_bytes = None
            with col_logo:
                for _, f_id, fallback_url in item["clubs"]:
                    logo_bytes = get_logo_bytes(f_id, fallback_url)
                    if logo_bytes:
                        st.image(logo_bytes, width=56); break
                if not logo_bytes:
                    st.markdown("<div style='font-size:2.2rem; text-align:center;'>⚽</div>", unsafe_allow_html=True)

            with col_content:
                t_meta = TIER_META[item["tier"]]
                club_html = "".join([f'<span class="badge-club">#{html.escape(c[0])}</span>' for c in item["clubs"]])
                journo_html = f'<span class="badge-journo">🎙️ {html.escape(item["journalist"]["name"])}</span>' if item["journalist"] else ""
                card_html = (
                    f'<div class="tier-bar-{item["tier"]}">'
                    f'<div class="rumor-header"><span class="badge {t_meta["css"]}">{t_meta["badge"]}</span>'
                    f'<span class="badge-stage">{html.escape(item["stage"])}</span>'
                    f'<span class="badge-src">{html.escape(item["source"])}</span>{club_html}{journo_html}</div>'
                    f'<div class="rumor-title">{html.escape(item["title_ko"])}</div>'
                    f'<div class="rumor-meta">🌐 {html.escape(item["title_en"])} &nbsp;|&nbsp; 💰 {html.escape(item["fee"])} &nbsp;|&nbsp; 🕒 {item["rel_time"]} &nbsp;|&nbsp; '
                    f'<a href="{item["link"]}" target="_blank">원문 보기 ↗</a></div></div>'
                )
                st.markdown(card_html, unsafe_allow_html=True)

                with st.expander("🎨 카페용 리포트 카드 (원문 AI 분석 & PNG 저장)"):
                    report_key = item["link"]
                    if st.button("✨ 기사 원문 읽고 AI 리포트 생성", key=f"ai_btn_{prefix}_{idx}", type="primary"):
                        if not gemini_key:
                            st.warning("왼쪽 사이드바 맨 위에 Gemini API 키를 입력해 주세요.")
                        else:
                            with st.spinner("실제 기사 본문을 읽어 선수명·이적료·핵심 내용을 분석 중..."):
                                body = fetch_article_body(item["link"], item["summary_rss"])
                                ai_res, err = analyze_article_with_gemini(gemini_key, ai_model, item, body)
                                if ai_res:
                                    st.session_state["ai_reports"][report_key] = ai_res
                                else:
                                    st.error(f"AI 분석 실패 ({err}) — 기본 리포트로 표시합니다.")

                    render_visual_cafe_report(item, logo_bytes, f"{prefix}_{idx}", st.session_state["ai_reports"].get(report_key))

with tab_all: render_rumor_cards(processed, "all")
with tab_t1: render_rumor_cards([x for x in processed if x["tier"] == 1], "t1")
with tab_t2: render_rumor_cards([x for x in processed if x["tier"] == 2], "t2")
with tab_t3: render_rumor_cards([x for x in processed if x["tier"] == 3], "t3")
