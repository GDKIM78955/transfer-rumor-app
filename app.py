import re, os, io, csv, json, html, time, base64
from collections import deque, Counter
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse

import streamlit as st
import streamlit.components.v1 as components
import requests, feedparser
from bs4 import BeautifulSoup
from PIL import Image
from deep_translator import GoogleTranslator

st.set_page_config(page_title="축구 이적 루머 대시보드 V9.0", page_icon="⚽", layout="wide")

DEFAULT_GDRIVE_FOLDER = "https://drive.google.com/drive/folders/1jhKbgnrWEK3t0rQuP9OYTryYrI56Ujye"
DEFAULT_GSHEET_WEBHOOK = "https://script.google.com/macros/s/AKfycbygPm4utXrNGpeDv1waZsaOuaNnS-NFznvre-1PO4wgWCvL1jXd9Ze87ZjuMPyW4uPw/exec"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-GB,en;q=0.9,ko;q=0.8",
    "Referer": "https://www.google.com/",
}
KST = timezone(timedelta(hours=9))

TIME_FILTERS = {"전체": None, "1시간 이내": 1, "3시간 이내": 3, "6시간 이내": 6, "12시간 이내": 12, "24시간 이내": 24}
STAGE_FILTERS = ["전체", "🔥 확정 + 임박", "확정 / 오피셜", "협상 임박", "오퍼 / 협상", "재계약 논의", "관심 / 링크", "🚫 루머 일축"]
FEE_FILTERS = ["전체", "💰 금액 공개(빅딜)", "🆓 FA (무료)", "🔄 임대 (Loan)"]
STAGE_RANK = {"루머 일축": 0, "관심 / 링크": 1, "재계약 논의": 2, "오퍼 / 협상": 3, "협상 임박": 4, "확정 / 오피셜": 5}

# 기본 한글 표기 통일 사전 (시트 '표기사전' 탭 항목이 최우선 덮어쓰기)
DEFAULT_GLOSSARY = [
    ("구단", "아스날", "아스널"),
    ("구단", "맨체스터 시티", "맨시티"),
    ("구단", "맨체스터시티", "맨시티"),
    ("구단", "맨체스터 유나이티드", "맨유"),
    ("구단", "맨체스터유나이티드", "맨유"),
    ("구단", "토트넘 홋스퍼", "토트넘"),
    ("구단", "스퍼스", "토트넘"),
    ("구단", "울브스", "울버햄튼"),
    ("구단", "애스턴 빌라", "아스톤빌라"),
    ("구단", "애스턴빌라", "아스톤빌라"),
    ("구단", "에버턴", "에버튼"),
    ("구단", "브라이턴", "브라이튼"),
    ("구단", "크리스털 팰리스", "크리스탈팰리스"),
    ("구단", "크리스탈 팰리스", "크리스탈팰리스"),
    ("구단", "노팅엄 포레스트", "노팅엄"),
    ("구단", "레알 마드리드", "레알마드리드"),
    ("구단", "바르샤", "바르셀로나"),
    ("구단", "아틀레티코 마드리드", "아틀레티코"),
    ("구단", "바이에른 뮌헨", "바이에른뮌헨"),
    ("구단", "바이엘 레버쿠젠", "레버쿠젠"),
    ("구단", "보루시아 도르트문트", "도르트문트"),
    ("구단", "인테르", "인터밀란"),
    ("구단", "인터 밀란", "인터밀란"),
    ("구단", "AC 밀란", "AC밀란"),
    ("구단", "AS 로마", "AS로마"),
    ("구단", "파리 생제르맹", "PSG"),
    ("구단", "파리생제르맹", "PSG"),
    ("선수", "교케레스", "요케레스"),
    ("선수", "빅토르 교케레스", "빅토르 요케레스"),
    ("선수", "비니시우스 주니어", "비니시우스 주니오르"),
    ("선수", "홀란드", "홀란"),
    ("선수", "엘링 홀란드", "엘링 홀란"),
    ("선수", "음바페", "킬리안 음바페"),
]

SPECIAL_CLAUSE_RULES = [
    ("의무영입", ("obligation to buy", "mandatory buy", "mandatory purchase", "obligation to sign", "의무 영입", "의무영입", "의무 완전영입", "의무 이적")),
    ("선택옵션", ("option to buy", "buy option", "purchase option", "선택 영입", "선택옵션", "완전영입 옵션", "매수 옵션")),
    ("바이백", ("buy-back", "buyback", "buy back", "바이백", "재영입 조항")),
    ("셀온", ("sell-on", "sell on", "셀온", "재판매 수익", "재판매 조항")),
    ("스왑딜", ("swap deal", "player-plus-cash", "part-exchange", "part exchange", "스왑딜", "스왑", "트레이드")),
    ("바이아웃", ("release clause", "buyout clause", "buy-out clause", "바이아웃", "방출 조항", "해지 조항")),
]

# 주요 에이전시 ↔ 우호 구단 파이프라인 사전 (에이전트 커넥션 전용)
AGENT_PIPELINE_DB = [
    {
        "name": "Gestifute (조르제 멘데스)",
        "aliases": ("gestifute", "mendes", "멘데스", "게스티푸테", "제스티푸테"),
        "clubs": ("울버햄튼", "PSG", "바르셀로나", "아틀레티코", "AC밀란", "유벤투스", "포르투", "벤피카", "노팅엄"),
        "note": "조르제 멘데스 사단(Gestifute) 소속 선수들의 이적 전례가 많은 대표 우호 파이프라인 구단입니다.",
    },
    {
        "name": "CAA Base",
        "aliases": ("caa base", "base soccer", "caa베이스", "베이스"),
        "clubs": ("토트넘", "첼시", "뉴캐슬", "노팅엄", "에버튼", "풀럼", "아스톤빌라"),
        "note": "CAA Base 소속 선수들의 영입·협상 비중이 매우 높은 핵심 우호 구단입니다.",
    },
    {
        "name": "CAA Stellar",
        "aliases": ("caa stellar", "stellar", "스텔라"),
        "clubs": ("아스널", "맨시티", "리버풀", "첼시", "레알마드리드", "아스톤빌라", "웨스트햄", "에버튼"),
        "note": "유럽 대형 에이전시 CAA Stellar가 다수의 빅딜을 성사시켜 온 주요 거래 구단입니다.",
    },
    {
        "name": "ROOF",
        "aliases": ("roof", "루프"),
        "clubs": ("바이에른뮌헨", "리버풀", "아스널", "첼시", "도르트문트", "레버쿠젠", "웨스트햄"),
        "note": "분데스리가·EPL 빅클럽과 거래가 잦은 ROOF 에이전시의 핵심 연결 구단입니다.",
    },
    {
        "name": "Wasserman",
        "aliases": ("wasserman", "와서먼", "바서만"),
        "clubs": ("맨시티", "아스널", "리버풀", "레알마드리드", "도르트문트", "아스톤빌라", "브라이튼"),
        "note": "EPL·라리가 빅클럽 대형 이적 중개 이력이 풍부한 Wasserman의 우호 거래 구단입니다.",
    },
    {
        "name": "SEG (Sports Entertainment Group)",
        "aliases": ("sports entertainment group", "seg"),
        "clubs": ("맨유", "리버풀", "아약스", "PSV", "페예노르트", "아탈란타"),
        "note": "네덜란드·EPL 라인(특히 맨유·리버풀) 이적 성사 비중이 높은 SEG 에이전시 파이프라인입니다.",
    },
    {
        "name": "Team Raiola / Rafaela Pimenta",
        "aliases": ("pimenta", "피멘타", "raiola", "라이올라"),
        "clubs": ("맨시티", "PSG", "유벤투스", "AC밀란", "인터밀란", "바이에른뮌헨", "도르트문트", "맨유"),
        "note": "하파엘라 피멘타(구 라이올라 사단)의 직통 협상 채널이 구축된 주요 빅클럽입니다.",
    },
    {
        "name": "Unique Sports Group",
        "aliases": ("unique sports", "유니크 스포츠", "usg"),
        "clubs": ("뉴캐슬", "크리스탈팰리스", "첼시", "맨유", "웨스트햄", "본머스", "브렌트포드"),
        "note": "잉글랜드 EPL 구단과 선수 공급 거래가 활발한 Unique Sports Group 파이프라인입니다.",
    },
    {
        "name": "Epic Sports (알리 바라트)",
        "aliases": ("epic sports", "ali barat", "알리 바라트", "에픽 스포츠"),
        "clubs": ("첼시", "아스널", "유벤투스", "바이에른뮌헨"),
        "note": "최근 첼시 등 빅클럽 대형 영입을 잇달아 중개한 알리 바라트(Epic Sports) 라인입니다.",
    },
    {
        "name": "Sports360",
        "aliases": ("sports360", "스포츠360", "volker struth"),
        "clubs": ("바이에른뮌헨", "레알마드리드", "도르트문트", "레버쿠젠", "라이프치히"),
        "note": "분데스리가 주요 구단 및 레알마드리드와 오랜 협력 관계를 유지하는 Sports360 소속입니다.",
    },
    {
        "name": "Gol International (피니 자하비)",
        "aliases": ("zahavi", "자하비", "gol international"),
        "clubs": ("바이에른뮌헨", "바르셀로나", "첼시", "PSG", "토트넘"),
        "note": "슈퍼 에이전트 피니 자하비가 핵심 협상 창구로 다수의 빅딜을 성사시킨 구단입니다.",
    },
    {
        "name": "Sports Invest (키아 주라브치안)",
        "aliases": ("joorabchian", "주라브치안", "sports invest"),
        "clubs": ("아스널", "첼시", "아스톤빌라", "노팅엄", "에버튼"),
        "note": "키아 주라브치안 사단이 여러 차례 선수 영입을 중개해 온 우호 구단입니다.",
    },
    {
        "name": "Niagara Sports",
        "aliases": ("niagara", "니아그라", "나이아가라"),
        "clubs": ("바르셀로나", "아틀레티코", "레알마드리드", "라이프치히", "AC밀란"),
        "note": "스페인 빅클럽과 직결된 협상 이력이 많은 Niagara Sports 라인입니다.",
    },
    {
        "name": "Bertolucci Sports",
        "aliases": ("bertolucci", "베르톨루치"),
        "clubs": ("아스널", "첼시", "PSG", "레알마드리드", "노팅엄"),
        "note": "브라질 특급 자원들의 EPL·PSG 이적을 주로 중개하는 Bertolucci Sports 파이프라인입니다.",
    },
]

# 중소·셀링 리그 구단 사전 (🚀 중소리그 ➔ 빅5 입성 자동 판별용)
SELLING_LEAGUE_MAP = {
    "스포르팅": "포르투갈", "벤피카": "포르투갈", "포르투": "포르투갈", "브라가": "포르투갈",
    "기마랑이스": "포르투갈", "비토리아": "포르투갈", "파말리캉": "포르투갈", "질비센트": "포르투갈",
    "아약스": "네덜란드", "PSV": "네덜란드", "에인트호번": "네덜란드", "페예노르트": "네덜란드",
    "AZ알크마르": "네덜란드", "알크마르": "네덜란드", "트벤테": "네덜란드", "위트레흐트": "네덜란드", "헤이렌베인": "네덜란드",
    "클럽브뤼허": "벨기에", "브뤼허": "벨기에", "안데를레흐트": "벨기에", "헹크": "벨기에",
    "생질루아즈": "벨기에", "위니옹": "벨기에", "헨트": "벨기에", "앤트워프": "벨기에", "스탕다르": "벨기에",
    "셀틱": "스코틀랜드", "레인저스": "스코틀랜드", "애버딘": "스코틀랜드", "하츠": "스코틀랜드", "히버니언": "스코틀랜드",
    "페네르바체": "튀르키예", "갈라타사라이": "튀르키예", "베식타스": "튀르키예", "트라브존스포르": "튀르키예", "바샥셰히르": "튀르키예",
    "미들즈브러": "챔피언십", "코번트리": "챔피언십", "셰필드": "챔피언십", "노리치": "챔피언십",
    "왓포드": "챔피언십", "웨스트브롬": "챔피언십", "사우샘프턴": "챔피언십", "입스위치": "챔피언십",
    "블랙번": "챔피언십", "스토크": "챔피언십", "헐시티": "챔피언십", "브리스톨": "챔피언십",
    "QPR": "챔피언십", "퀸즈파크": "챔피언십", "더비": "챔피언십", "밀월": "챔피언십", "포츠머스": "챔피언십",
    "잘츠부르크": "오스트리아", "슈투름그라츠": "오스트리아", "라피드빈": "오스트리아",
    "영보이즈": "스위스", "바젤": "스위스", "취리히": "스위스", "루가노": "스위스", "세르베트": "스위스",
    "코펜하겐": "덴마크", "미트윌란": "덴마크", "노르셸란": "덴마크", "브뢴비": "덴마크",
    "보되/글림트": "노르웨이", "보되글림트": "노르웨이", "몰데": "노르웨이", "로센보르그": "노르웨이",
    "말뫼": "스웨덴", "유르고르덴": "스웨덴", "AIK": "스웨덴",
    "올림피아코스": "그리스", "PAOK": "그리스", "파나티나이코스": "그리스", "AEK아테네": "그리스",
    "디나모자그레브": "크로아티아", "자그레브": "크로아티아", "하이두크": "크로아티아",
    "샤흐타르": "우크라이나", "디나모키이우": "우크라이나",
    "슬라비아프라하": "체코", "스파르타프라하": "체코", "즈베즈다": "세르비아", "페렌츠바로시": "헝가리",
    "플라멩구": "브라질", "팔메이라스": "브라질", "상파울루": "브라질", "보타포구": "브라질",
    "코린치안스": "브라질", "산투스": "브라질", "플루미넨시": "브라질", "그레미우": "브라질",
    "인테르나시오날": "브라질", "바스쿠다가마": "브라질", "아틀레치쿠미네이루": "브라질", "크루제이루": "브라질",
    "리버플레이트": "아르헨티나", "보카주니어스": "아르헨티나", "라싱": "아르헨티나", "벨레스": "아르헨티나", "인데펜디엔테": "아르헨티나",
    "페냐롤": "우루과이", "나시오날": "우루과이",
    "FC서울": "K리그", "울산": "K리그", "전북": "K리그", "포항": "K리그", "강원": "K리그", "대전": "K리그", "광주": "K리그",
    "가와사키": "J리그", "요코하마": "J리그", "우라와": "J리그", "가시마": "J리그", "비셀고베": "J리그",
    "인터마이애미": "MLS", "LAFC": "MLS", "애틀랜타": "MLS", "콜럼버스": "MLS", "시카고": "MLS",
    "알힐랄": "사우디", "알나스르": "사우디", "알이티하드": "사우디", "알아흘리": "사우디",
}

st.markdown("""
<style>
.block-container { padding-top: 1.3rem; padding-bottom: 2rem; }
.kpi-card { background: rgba(128,128,128,0.08); border: 1px solid rgba(128,128,128,0.18); border-radius: 12px; padding: 12px; text-align: center; }
.kpi-label { font-size: 0.84rem; opacity: 0.75; margin-bottom: 4px; }
.kpi-value { font-size: 1.55rem; font-weight: 800; }
.persist-box { background: rgba(56,189,248,0.08); border: 1px solid rgba(56,189,248,0.35); border-radius: 14px; padding: 16px; margin-bottom: 14px; }
.rumor-header { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 6px; font-size: 0.84rem; }
.badge { display: inline-block; padding: 2px 9px; border-radius: 999px; font-weight: 700; font-size: 0.78rem; }
.badge-t1 { background: rgba(16,185,129,0.16); color: #10b981; border: 1px solid rgba(16,185,129,0.4); }
.badge-t2 { background: rgba(245,158,11,0.16); color: #f59e0b; border: 1px solid rgba(245,158,11,0.4); }
.badge-t3 { background: rgba(239,68,68,0.16); color: #ef4444; border: 1px solid rgba(239,68,68,0.4); }
.badge-src { background: rgba(128,128,128,0.14); border-radius: 6px; padding: 2px 8px; font-weight: 600; }
.badge-club { background: rgba(59,130,246,0.15); color: #3b82f6; border-radius: 6px; padding: 2px 8px; font-weight: 600; }
.badge-journo { background: rgba(168,85,247,0.18); color: #c084fc; border-radius: 6px; padding: 2px 8px; font-weight: 700; }
.badge-stage { background: rgba(6,182,212,0.15); color: #06b6d4; border-radius: 6px; padding: 2px 8px; font-weight: 700; }
.badge-deny { background: rgba(239,68,68,0.2); color: #f87171; border: 1px solid rgba(239,68,68,0.5); border-radius: 6px; padding: 2px 8px; font-weight: 800; }
.badge-clause { background: rgba(168,85,247,0.18); color: #d8b4fe; border: 1px solid rgba(168,85,247,0.45); border-radius: 6px; padding: 2px 7px; font-weight: 700; font-size: 0.75rem; }
.badge-u21 { background: rgba(250,204,21,0.18); color: #facc15; border: 1px solid rgba(250,204,21,0.45); border-radius: 6px; padding: 2px 7px; font-weight: 800; font-size: 0.75rem; }
.badge-stepup { background: rgba(16,185,129,0.2); color: #34d399; border: 1px solid rgba(16,185,129,0.45); border-radius: 6px; padding: 2px 7px; font-weight: 800; font-size: 0.75rem; }
.badge-hot { background: rgba(249,115,22,0.18); color: #fb923c; border: 1px solid rgba(249,115,22,0.45); border-radius: 6px; padding: 2px 8px; font-weight: 800; }
.badge-up { background: rgba(236,72,153,0.18); color: #f472b6; border: 1px solid rgba(236,72,153,0.45); border-radius: 6px; padding: 2px 8px; font-weight: 800; }
.badge-ai { background: rgba(14,165,233,0.18); color: #38bdf8; border: 1px solid rgba(14,165,233,0.45); border-radius: 6px; padding: 2px 8px; font-weight: 800; }
.rumor-title { font-size: 1.1rem; font-weight: 700; margin: 4px 0 6px 0; line-height: 1.45; }
.rumor-meta { font-size: 0.82rem; opacity: 0.75; }
.tier-bar-1 { border-left: 5px solid #10b981; padding-left: 14px; }
.tier-bar-2 { border-left: 5px solid #f59e0b; padding-left: 14px; }
.tier-bar-3 { border-left: 5px solid #ef4444; padding-left: 14px; }
</style>
""", unsafe_allow_html=True)

def s_str(val, default="") -> str:
    if val is None or val == "": return str(default)
    if isinstance(val, list): return ", ".join(str(x) for x in val if x is not None)
    return str(val)

def s_esc(val, default="") -> str:
    return html.escape(s_str(val, default))

def s_list(val) -> list:
    if isinstance(val, list): return [str(x) for x in val if x is not None and str(x).strip()]
    return [str(val)] if val else []

def default_season_label() -> str:
    now = datetime.now(KST)
    y, m = now.year, now.month
    if m >= 11: return f"{y}-{str(y+1)[-2:]} 겨울"
    if m <= 3: return f"{y-1}-{str(y)[-2:]} 겨울"
    return f"{y} 여름"

def make_csv_bytes(rows: list) -> bytes:
    if not rows: return b""
    buf = io.StringIO()
    headers = list(rows[0].keys())
    writer = csv.DictWriter(buf, fieldnames=headers)
    writer.writeheader()
    for r in rows:
        writer.writerow({k: r.get(k, "") for k in headers})
    return buf.getvalue().encode("utf-8-sig")

def build_glossary_map(sheet_rows: list) -> dict:
    """기본 사전 + 구글 시트 '표기사전' 통합 매핑"""
    gmap = {"선수": {}, "구단": {}, "all": {}}
    for cat, raw_t, std_t in DEFAULT_GLOSSARY:
        k = raw_t.strip().lower()
        gmap[cat][k] = std_t.strip()
        gmap["all"][k] = std_t.strip()
    for r in (sheet_rows or []):
        cat = s_str(r.get("구분"), "선수").strip()
        raw_t = s_str(r.get("원본표기")).strip()
        std_t = s_str(r.get("통일표기")).strip()
        if raw_t and std_t:
            k = raw_t.lower()
            if cat in gmap:
                gmap[cat][k] = std_t
            gmap["all"][k] = std_t
    return gmap

def apply_glossary(text: str, gmap: dict, category: str = "") -> str:
    txt = s_str(text).strip()
    if not txt or not gmap:
        return txt
    pool = gmap.get(category, {}) if category in gmap else gmap.get("all", {})
    low = txt.lower()
    if low in pool:
        return pool[low]
    no_sp = re.sub(r"\s+", "", low)
    for k, v in pool.items():
        if re.sub(r"\s+", "", k) == no_sp:
            return v
    return txt

def normalize_ai_with_glossary(ai: dict, gmap: dict) -> dict:
    if not isinstance(ai, dict) or not gmap:
        return ai
    out = dict(ai)
    if out.get("player_name"):
        out["player_name"] = apply_glossary(out["player_name"], gmap, "선수")
    if out.get("from_club"):
        out["from_club"] = apply_glossary(out["from_club"], gmap, "구단")
    if out.get("to_club"):
        out["to_club"] = apply_glossary(out["to_club"], gmap, "구단")
    return out

def extract_special_clauses(text: str, ai_clauses=None) -> list:
    """특수 계약 조항(의무영입·선택옵션·바이백·셀온·스왑딜·바이아웃) 자동 추출"""
    found = []
    valid_labels = {lbl for lbl, _ in SPECIAL_CLAUSE_RULES}
    for c in s_list(ai_clauses):
        cs = c.strip()
        if cs in valid_labels and cs not in found:
            found.append(cs)
        else:
            cl = cs.lower()
            for lbl, kws in SPECIAL_CLAUSE_RULES:
                if any(k in cl for k in kws) and lbl not in found:
                    found.append(lbl)
    tl = (text or "").lower()
    for lbl, kws in SPECIAL_CLAUSE_RULES:
        if any(k in tl for k in kws) and lbl not in found:
            found.append(lbl)
    return found

def extract_u21_info(age_pos_text: str):
    """나이·포지션 텍스트에서 21세 이하(U-21) 유망주 여부 판별"""
    txt = s_str(age_pos_text)
    if not txt:
        return False, None
    m = re.search(r"(?:^|\D)(1[5-9]|2[0-9]|3[0-9]|4[0-5])(?:\s*세|\s*살|\s*yo|\b)", txt, re.I)
    if m:
        age = int(m.group(1))
        return (15 <= age <= 21), age
    return False, None

def detect_minor_to_big5(from_club: str, to_club: str):
    """중소·셀링 리그 ➔ 유럽 5대 빅리그 입성 여부 판별"""
    fc = re.sub(r"\s+", "", s_str(from_club)).lower()
    tc = re.sub(r"\s+", "", s_str(to_club)).lower()
    if not fc or not tc:
        return False, "", ""

    to_big5 = ""
    for club, lg in CLUB_LEAGUE_MAP.items():
        if re.sub(r"\s+", "", club).lower() in tc:
            to_big5 = lg
            break
    if not to_big5:
        return False, "", ""

    for club in CLUB_LEAGUE_MAP:
        if re.sub(r"\s+", "", club).lower() in fc:
            return False, "", ""

    from_minor = ""
    for club, lg in SELLING_LEAGUE_MAP.items():
        if re.sub(r"\s+", "", club).lower() in fc:
            from_minor = lg
            break
    if from_minor:
        return True, from_minor, to_big5
    return False, "", ""

def match_agent_pipeline(agency_text: str, to_club: str):
    """에이전시명 표준화 및 주요 에이전시 ↔ 영입 구단 우호 파이프라인 판별"""
    ag = s_str(agency_text).strip()
    if not ag or any(k in ag for k in ("미상", "불명", "없음", "비공개", "확인 불가", "모름", "해당")):
        return "", ""
    ag_low = ag.lower()
    tc_norm = re.sub(r"\s+", "", s_str(to_club)).lower()
    for entry in AGENT_PIPELINE_DB:
        if any(al in ag_low for al in entry["aliases"]):
            is_pipe = any(re.sub(r"\s+", "", c).lower() in tc_norm for c in entry["clubs"]) if tc_norm else False
            return entry["name"], (entry["note"] if is_pipe else "")
    return ag, ""

def calc_transfer_probability(tier_num: int, stage: str, multi_cnt: int = 1, span_days: int = 1):
    """티어·진행단계·동시보도 매체 수·지속 기간 기반 이적 성사 확률(%) 자동 계산"""
    stg = s_str(stage)
    if any(k in stg for k in ("일축", "오보", "부인")):
        return 5, "루머 일축", "#ef4444"
    if any(k in stg for k in ("확정", "오피셜", "Official")):
        return 99, "확정 완료", "#10b981"

    if any(k in stg for k in ("임박", "합의", "Here we go")):
        base = 76
    elif any(k in stg for k in ("오퍼", "협상", "제안")):
        base = 52
    elif "재계약" in stg:
        base = 38
    else:
        base = 24

    tier_bonus = 12 if tier_num == 1 else (4 if tier_num == 2 else -8)
    multi_bonus = min(12, max(0, int(multi_cnt) - 1) * 4)
    span_bonus = 8 if span_days >= 30 else (5 if span_days >= 14 else (3 if span_days >= 7 else 0))

    pct = max(8, min(95, base + tier_bonus + multi_bonus + span_bonus))
    if pct >= 75:
        return pct, "성사 유력", "#10b981"
    if pct >= 50:
        return pct, "협상 진전", "#38bdf8"
    if pct >= 30:
        return pct, "초기 접촉", "#f59e0b"
    return pct, "단순 관심", "#94a3b8"

def format_fee_with_krw(fee_text: str) -> str:
    """유로/파운드/달러 이적료·주급에 한화(약 OOO억 원) 자동 환산 병기"""
    txt = s_str(fee_text).strip()
    if not txt or "원" in txt or "억" in txt:
        return txt
    rates = {"€": 1500, "eur": 1500, "euro": 1500, "euros": 1500, "유로": 1500,
             "£": 1780, "gbp": 1780, "pound": 1780, "pounds": 1780, "파운드": 1780,
             "$": 1400, "usd": 1400, "dollar": 1400, "dollars": 1400, "달러": 1400}
    krw = 0.0

    m1 = re.search(r"([€£$])\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*(bn|billion|m|million|k)?\b", txt, re.I)
    if m1:
        sym, num_s, unit = m1.group(1), m1.group(2).replace(",", ""), (m1.group(3) or "").lower()
        val = float(num_s)
        mult = 1e9 if unit in ("bn", "billion") else (1e6 if unit in ("m", "million") else (1e3 if unit == "k" else 1.0))
        krw = val * mult * rates[sym]

    if krw <= 0:
        m2 = re.search(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(bn|billion|m|million|k)?\s*(euros?|eur|pounds?|gbp|dollars?|usd)\b", txt, re.I)
        if m2:
            num_s, unit, cur = m2.group(1).replace(",", ""), (m2.group(2) or "").lower(), m2.group(3).lower()
            val = float(num_s)
            mult = 1e9 if unit in ("bn", "billion") else (1e6 if unit in ("m", "million") else (1e3 if unit == "k" else 1.0))
            krw = val * mult * rates.get(cur, 1500)

    if krw <= 0:
        m3 = re.search(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(억|만)?\s*(유로|파운드|달러)", txt)
        if m3:
            num_s, unit, cur = m3.group(1).replace(",", ""), (m3.group(2) or ""), m3.group(3)
            val = float(num_s)
            mult = 1e8 if unit == "억" else (1e4 if unit == "만" else 1.0)
            krw = val * mult * rates[cur]

    if krw >= 1e8:
        eok = krw / 1e8
        krw_str = f"{eok:,.1f}억 원" if eok < 10 else f"{int(round(eok)):,}억 원"
        return f"{txt} (약 {krw_str})"
    if krw >= 1e7:
        return f"{txt} (약 {int(round(krw / 1e4)):,}만 원)"
    return txt

FEEDS = {
    "🎙️ 로마노 속보 (Romano)": {"url": "https://news.google.com/rss/search?q=%22Fabrizio+Romano%22+transfer&hl=en-GB&gl=GB&ceid=GB:en", "tier": 1, "note": "파브리지오 로마노"},
    "🎙️ 온스테인 속보 (Ornstein)": {"url": "https://news.google.com/rss/search?q=%22David+Ornstein%22+transfer&hl=en-GB&gl=GB&ceid=GB:en", "tier": 1, "note": "데이비드 온스테인"},
    "🎙️ 플레텐베르크 속보 (Sky DE)": {"url": "https://news.google.com/rss/search?q=%22Florian+Plettenberg%22+transfer&hl=en-GB&gl=GB&ceid=GB:en", "tier": 1, "note": "분데스리가 1티어"},
    "🎙️ 디 마르지오 속보 (Di Marzio)": {"url": "https://news.google.com/rss/search?q=%22Di+Marzio%22+transfer&hl=en-GB&gl=GB&ceid=GB:en", "tier": 1, "note": "세리에A 1티어"},
    "🎙️ 모레토 속보 (Moretto)": {"url": "https://news.google.com/rss/search?q=%22Matteo+Moretto%22+transfer&hl=en-GB&gl=GB&ceid=GB:en", "tier": 1, "note": "라리가·세리에 1티어"},
    "🎙️ 타볼리에리 속보 (벨기에)": {"url": "https://news.google.com/rss/search?q=%22Sacha+Tavolieri%22+transfer&hl=en-GB&gl=GB&ceid=GB:en", "tier": 1, "note": "벨기에·프랑스 1티어"},
    "🎙️ 사분주오을루 속보 (튀르키예)": {"url": "https://news.google.com/rss/search?q=%22Yagiz+Sabuncuoglu%22+transfer&hl=en-GB&gl=GB&ceid=GB:en", "tier": 1, "note": "튀르키예 1티어"},
    "BBC Sport (영국)": {"url": "https://feeds.bbci.co.uk/sport/football/rss.xml", "tier": 1, "note": "영국 공영방송"},
    "BBC Scotland (스코틀랜드)": {"url": "https://feeds.bbci.co.uk/sport/scotland/football/rss.xml", "tier": 1, "note": "스코틀랜드 최상위"},
    "The Athletic (글로벌)": {"url": "https://www.nytimes.com/athletic/rss/football/", "tier": 1, "note": "1티어 기자진"},
    "The Guardian (영국)": {"url": "https://www.theguardian.com/football/rss", "tier": 1, "note": "영국 정론지"},
    "L'Équipe 속보 (프랑스)": {"url": "https://news.google.com/rss/search?q=%22L'Equipe%22+transfer+football&hl=en-GB&gl=GB&ceid=GB:en", "tier": 1, "note": "프랑스 최고 권위"},
    "Kicker 속보 (독일)": {"url": "https://news.google.com/rss/search?q=%22Kicker%22+transfer+Bundesliga&hl=en-GB&gl=GB&ceid=GB:en", "tier": 1, "note": "독일 정론지"},
    "Sky Sports (영국)": {"url": "https://www.skysports.com/rss/11095", "tier": 2, "note": "영국 스포츠 방송"},
    "ESPN Soccer (글로벌)": {"url": "https://www.espn.com/espn/rss/soccer/news", "tier": 2, "note": "글로벌 스포츠"},
    "Evening Standard (런던)": {"url": "https://www.standard.co.uk/sport/football/rss", "tier": 2, "note": "런던 구단"},
    "Football.london (런던)": {"url": "https://www.football.london/all-about/transfer-news?service=rss", "tier": 2, "note": "런던 전담"},
    "Football Italia (이탈리아)": {"url": "https://www.football-italia.net/feed/", "tier": 2, "note": "세리에A"},
    "Get Football Italy (이탈리아)": {"url": "https://www.getfootballnewsitaly.com/feed/", "tier": 2, "note": "이탈리아 요약"},
    "Football Espana (스페인)": {"url": "https://www.football-espana.net/feed", "tier": 2, "note": "라리가"},
    "Get Football Spain (스페인)": {"url": "https://www.getfootballnewsspain.com/feed/", "tier": 2, "note": "스페인 요약"},
    "Diario AS (스페인)": {"url": "https://en.as.com/rss/soccer/index.xml", "tier": 2, "note": "스페인 스포츠지"},
    "Marca 속보 (스페인)": {"url": "https://news.google.com/rss/search?q=%22Marca%22+transfer+football&hl=en-GB&gl=GB&ceid=GB:en", "tier": 2, "note": "스페인 유력지"},
    "GGFN (독일 분데스리가)": {"url": "https://www.getfootballnewsgermany.com/feed/", "tier": 2, "note": "독일 종합"},
    "Bild 속보 (독일)": {"url": "https://news.google.com/rss/search?q=%22Bild%22+transfer+Bundesliga&hl=en-GB&gl=GB&ceid=GB:en", "tier": 2, "note": "독일 속보"},
    "GFFN (프랑스 리그1)": {"url": "https://www.getfootballnewsfrance.com/feed/", "tier": 2, "note": "프랑스 종합"},
    "Get Football Benelux (네/벨)": {"url": "https://getfootballnewsbene.com/feed/", "tier": 2, "note": "네덜란드·벨기에"},
    "Football Oranje (네덜란드)": {"url": "https://www.football-oranje.com/feed/", "tier": 2, "note": "에레디비시 전문"},
    "PortuGOAL (포르투갈)": {"url": "https://portugoal.net/index.php?format=feed&type=rss", "tier": 2, "note": "프리메이라리가"},
    "포르투갈 속보 (A Bola/Record)": {"url": "https://news.google.com/rss/search?q=(%22A+Bola%22+OR+%22Record%22+OR+%22O+Jogo%22)+transfer+football&hl=en-GB&gl=GB&ceid=GB:en", "tier": 2, "note": "포르투갈 3대지"},
    "Turkish Football (튀르키예)": {"url": "https://turkish-football.com/feed/", "tier": 2, "note": "쉬페르리그 전문"},
    "그리스·오스트리아·스위스 속보": {"url": "https://news.google.com/rss/search?q=(%22Olympiacos%22+OR+%22PAOK%22+OR+%22Salzburg%22+OR+%22Sturm+Graz%22+OR+%22Young+Boys%22+OR+%22Basel%22)+transfer&hl=en-GB&gl=GB&ceid=GB:en", "tier": 2, "note": "중부·남부 유럽"},
    "북유럽 리그 속보 (덴·노·스)": {"url": "https://news.google.com/rss/search?q=(%22Allsvenskan%22+OR+%22Eliteserien%22+OR+%22FC+Copenhagen%22+OR+%22Midtjylland%22+OR+%22Bodo%2FGlimt%22)+transfer&hl=en-GB&gl=GB&ceid=GB:en", "tier": 2, "note": "스칸디나비아"},
    "잉글랜드 챔피언십(EFL) 속보": {"url": "https://news.google.com/rss/search?q=%22Championship%22+transfer+football+(Leeds+OR+Leicester+OR+Sunderland+OR+Sheffield+OR+Burnley)&hl=en-GB&gl=GB&ceid=GB:en", "tier": 2, "note": "잉글랜드 2부"},
    "Daily Record (스코틀랜드)": {"url": "https://www.dailyrecord.co.uk/sport/football/football-transfer-news/?service=rss", "tier": 2, "note": "셀틱·레인저스"},
    "Mirror Transfer (영국)": {"url": "https://www.mirror.co.uk/sport/football/transfer-news/?service=rss", "tier": 3, "note": "타블로이드"},
    "talkSPORT (영국)": {"url": "https://talksport.com/football/feed/", "tier": 3, "note": "라디오 속보"},
    "Metro Football (영국)": {"url": "https://metro.co.uk/sport/football/feed/", "tier": 3, "note": "인용 루머"},
    "Daily Mail Football (영국)": {"url": "https://www.dailymail.co.uk/sport/football/index.rss", "tier": 3, "note": "전담 외 주의"},
    "TEAMtalk (영국)": {"url": "https://www.teamtalk.com/feed", "tier": 3, "note": "이적 루머"},
    "CaughtOffside (영국/이적)": {"url": "https://www.caughtoffside.com/feed/", "tier": 3, "note": "칼럼 외 주의"},
    "FourFourTwo (글로벌)": {"url": "https://www.fourfourtwo.com/feeds/all", "tier": 3, "note": "축구 매거진"},
}

JOURNALISTS = {
    "romano": ("파브리지오 로마노", 1, "유럽 전역"), "ornstein": ("데이비드 온스테인", 1, "EPL 최상위"),
    "plettenberg": ("플로리안 플레텐베르크", 1, "분데스리가"), "di marzio": ("잔루카 디 마르지오", 1, "세리에A"),
    "moretto": ("마테오 모레토", 1, "스페인·이탈리아"), "paul joyce": ("폴 조이스", 1, "리버풀 전담"),
    "mokbel": ("사미 목벨", 1, "런던 구단"), "simon stone": ("사이먼 스톤", 1, "맨유·맨시티"),
    "john percy": ("존 퍼시", 1, "미들랜즈"), "alasdair gold": ("알레스데어 골드", 1, "토트넘 전담"),
    "cortegana": ("마리오 코르테가나", 1, "레알 마드리드"), "loic tanzi": ("로익 탄지", 1, "프랑스·PSG"),
    "fabrice hawkins": ("파브리스 호킨스", 1, "프랑스·PSG"), "patrick berger": ("파트리크 베르거", 1, "분데스리가"),
    "kerry hau": ("케리 하우", 1, "뮌헨"), "james ducker": ("제임스 더커", 1, "맨유·맨시티"),
    "paul hirst": ("폴 허스트", 1, "맨유·맨시티"), "mike verweij": ("마이크 페르베이", 1, "네덜란드·아약스"),
    "rik elfrink": ("릭 엘프링크", 1, "네덜란드·PSV"), "martijn krabbendam": ("마르테인 크라벤담", 1, "페예노르트"),
    "sabuncuoglu": ("야으즈 사분주오을루", 1, "튀르키예"), "tavolieri": ("사샤 타볼리에리", 1, "벨기에"),
    "bruno andrade": ("브루노 안드라데", 1, "포르투갈·브라질"), "pedro almeida": ("페드루 알메이다", 2, "포르투갈"),
    "romeo agresti": ("로메오 아그레스티", 1, "유벤투스"), "daniele longo": ("다니엘레 롱고", 2, "AC밀란"),
    "gianluca": ("디 마르지오 팀", 1, "이탈리아"), "charles watts": ("찰스 왓츠", 1, "아스널 전담"),
    "david lynch": ("데이비드 린치", 1, "리버풀 전담"), "sam lee": ("샘 리", 1, "맨시티 전담"),
    "laurie whitwell": ("로리 휘트웰", 1, "맨유 전담"), "adam crafton": ("아담 크래프턴", 1, "The Athletic"),
    "matt law": ("맷 로", 2, "첼시·런던"), "ben jacobs": ("벤 제이콥스", 2, "EPL·사우디"),
    "kinsella": ("니자르 킨셀라", 2, "첼시"), "pedulla": ("알프레도 페둘라", 2, "세리에A"),
    "gerard romero": ("헤라르드 로메로", 2, "바르셀로나"), "santi aouna": ("산티 아우나", 2, "프랑스·중동"),
    "dharmesh sheth": ("다르메쉬 셰스", 2, "Sky Sports"), "alex crook": ("알렉스 크룩", 2, "talkSPORT"),
    "melissa reddy": ("멜리사 레디", 2, "리버풀·EPL"), "pedro sepulveda": ("페드루 세풀베다", 2, "포르투갈"),
    "farzam abolhosseini": ("파르잠 아볼호세이니", 1, "덴마크·북유럽"), "tomasz wlodarczyk": ("토마시 브워다르치크", 1, "폴란드"),
    "ekrem konur": ("에크렘 코누르", 3, "루머 주의"), "rudy galetti": ("루디 갈레티", 3, "루머 주의"),
    "nicolo schira": ("니콜로 스키라", 3, "편차 큼"),
}

TIER_META = {
    1: {"badge": "🟢 Tier 1 (최상위)", "short": "Tier 1 (최상위 공신력)", "css": "badge-t1", "score": "9.2", "pct": "92%", "color": "#10b981", "comment": "유럽 최상위 공신력 소스입니다. 실제 협상 및 성사 가능성이 매우 높습니다."},
    2: {"badge": "🟡 Tier 2 (신뢰도 높음)", "short": "Tier 2 (높은 신뢰도)", "css": "badge-t2", "score": "7.5", "pct": "75%", "color": "#f59e0b", "comment": "현지 유력지·전담 기자 기반 보도입니다. 구체적 관심 또는 접촉 단계입니다."},
    3: {"badge": "🔴 Tier 3 (루머 주의)", "short": "Tier 3 (루머·교차검증 필요)", "css": "badge-t3", "score": "4.5", "pct": "45%", "color": "#ef4444", "comment": "속보성 타블로이드·루머 매체입니다. 1~2티어 교차 검증이 필요합니다."},
}

CLUB_DB = {
    "arsenal": ("아스널", ["아스널", "아스날", "arsenal"], "https://a.espncdn.com/i/teamlogos/soccer/500/359.png"),
    "chelsea": ("첼시", ["첼시", "chelsea"], "https://a.espncdn.com/i/teamlogos/soccer/500/363.png"),
    "liverpool": ("리버풀", ["리버풀", "liverpool"], "https://a.espncdn.com/i/teamlogos/soccer/500/364.png"),
    "man city": ("맨시티", ["맨시티", "맨체스터시티", "mancity"], "https://a.espncdn.com/i/teamlogos/soccer/500/382.png"),
    "manchester city": ("맨시티", ["맨시티", "맨체스터시티", "mancity"], "https://a.espncdn.com/i/teamlogos/soccer/500/382.png"),
    "man utd": ("맨유", ["맨유", "맨체스터유나이티드", "manutd"], "https://a.espncdn.com/i/teamlogos/soccer/500/360.png"),
    "manchester united": ("맨유", ["맨유", "맨체스터유나이티드", "manutd"], "https://a.espncdn.com/i/teamlogos/soccer/500/360.png"),
    "tottenham": ("토트넘", ["토트넘", "tottenham", "spurs"], "https://a.espncdn.com/i/teamlogos/soccer/500/367.png"),
    "spurs": ("토트넘", ["토트넘", "tottenham", "spurs"], "https://a.espncdn.com/i/teamlogos/soccer/500/367.png"),
    "newcastle": ("뉴캐슬", ["뉴캐슬", "newcastle"], "https://a.espncdn.com/i/teamlogos/soccer/500/361.png"),
    "aston villa": ("아스톤빌라", ["아스톤빌라", "애스턴빌라"], "https://a.espncdn.com/i/teamlogos/soccer/500/362.png"),
    "west ham": ("웨스트햄", ["웨스트햄"], "https://a.espncdn.com/i/teamlogos/soccer/500/371.png"),
    "brighton": ("브라이튼", ["브라이튼", "브라이턴"], "https://a.espncdn.com/i/teamlogos/soccer/500/331.png"),
    "everton": ("에버튼", ["에버튼", "에버턴"], "https://a.espncdn.com/i/teamlogos/soccer/500/368.png"),
    "fulham": ("풀럼", ["풀럼"], "https://a.espncdn.com/i/teamlogos/soccer/500/370.png"),
    "crystal palace": ("크리스탈팰리스", ["크리스탈팰리스"], "https://a.espncdn.com/i/teamlogos/soccer/500/384.png"),
    "brentford": ("브렌트포드", ["브렌트포드"], "https://a.espncdn.com/i/teamlogos/soccer/500/337.png"),
    "wolves": ("울버햄튼", ["울버햄튼", "울브스"], "https://a.espncdn.com/i/teamlogos/soccer/500/380.png"),
    "nottingham forest": ("노팅엄", ["노팅엄"], "https://a.espncdn.com/i/teamlogos/soccer/500/393.png"),
    "bournemouth": ("본머스", ["본머스"], "https://a.espncdn.com/i/teamlogos/soccer/500/349.png"),
    "burnley": ("번리", ["번리", "burnley"], "https://a.espncdn.com/i/teamlogos/soccer/500/379.png"),
    "leeds": ("리즈", ["리즈", "leeds"], "https://a.espncdn.com/i/teamlogos/soccer/500/357.png"),
    "leicester": ("레스터", ["레스터", "leicester"], "https://a.espncdn.com/i/teamlogos/soccer/500/375.png"),
    "sunderland": ("선덜랜드", ["선덜랜드"], "https://a.espncdn.com/i/teamlogos/soccer/500/366.png"),
    "real madrid": ("레알마드리드", ["레알마드리드", "레알"], "https://a.espncdn.com/i/teamlogos/soccer/500/86.png"),
    "barcelona": ("바르셀로나", ["바르셀로나", "바르샤"], "https://a.espncdn.com/i/teamlogos/soccer/500/83.png"),
    "atletico": ("아틀레티코", ["아틀레티코"], "https://a.espncdn.com/i/teamlogos/soccer/500/1068.png"),
    "bayern": ("바이에른뮌헨", ["바이에른뮌헨", "뮌헨"], "https://a.espncdn.com/i/teamlogos/soccer/500/132.png"),
    "dortmund": ("도르트문트", ["도르트문트"], "https://a.espncdn.com/i/teamlogos/soccer/500/124.png"),
    "leverkusen": ("레버쿠젠", ["레버쿠젠"], "https://a.espncdn.com/i/teamlogos/soccer/500/131.png"),
    "leipzig": ("라이프치히", ["라이프치히"], "https://a.espncdn.com/i/teamlogos/soccer/500/11420.png"),
    "juventus": ("유벤투스", ["유벤투스"], "https://a.espncdn.com/i/teamlogos/soccer/500/111.png"),
    "ac milan": ("AC밀란", ["ac밀란", "밀란"], "https://a.espncdn.com/i/teamlogos/soccer/500/103.png"),
    "inter": ("인터밀란", ["인터밀란", "인테르"], "https://a.espncdn.com/i/teamlogos/soccer/500/110.png"),
    "napoli": ("나폴리", ["나폴리"], "https://a.espncdn.com/i/teamlogos/soccer/500/114.png"),
    "roma": ("AS로마", ["as로마", "로마"], "https://a.espncdn.com/i/teamlogos/soccer/500/104.png"),
    "lazio": ("라치오", ["라치오"], "https://a.espncdn.com/i/teamlogos/soccer/500/112.png"),
    "atalanta": ("아탈란타", ["아탈란타"], "https://a.espncdn.com/i/teamlogos/soccer/500/105.png"),
    "parma": ("파르마", ["파르마", "parma"], "https://a.espncdn.com/i/teamlogos/soccer/500/115.png"),
    "udinese": ("우디네세", ["우디네세", "udinese"], "https://a.espncdn.com/i/teamlogos/soccer/500/118.png"),
    "psg": ("PSG", ["psg", "파리생제르맹"], "https://a.espncdn.com/i/teamlogos/soccer/500/160.png"),
    "paris saint-germain": ("PSG", ["psg", "파리생제르맹"], "https://a.espncdn.com/i/teamlogos/soccer/500/160.png"),
    "marseille": ("마르세유", ["마르세유"], "https://a.espncdn.com/i/teamlogos/soccer/500/176.png"),
    "lyon": ("리옹", ["리옹"], "https://a.espncdn.com/i/teamlogos/soccer/500/167.png"),
    "monaco": ("모나코", ["모나코"], "https://a.espncdn.com/i/teamlogos/soccer/500/174.png"),
    "sporting": ("스포르팅", ["스포르팅"], "https://a.espncdn.com/i/teamlogos/soccer/500/2250.png"),
    "benfica": ("벤피카", ["벤피카"], "https://a.espncdn.com/i/teamlogos/soccer/500/1929.png"),
    "porto": ("포르투", ["포르투"], "https://a.espncdn.com/i/teamlogos/soccer/500/437.png"),
    "braga": ("브라가", ["브라가"], "https://a.espncdn.com/i/teamlogos/soccer/500/2994.png"),
    "fenerbahce": ("페네르바체", ["페네르바체"], "https://a.espncdn.com/i/teamlogos/soccer/500/436.png"),
    "galatasaray": ("갈라타사라이", ["갈라타사라이"], "https://a.espncdn.com/i/teamlogos/soccer/500/432.png"),
    "besiktas": ("베식타스", ["베식타스"], "https://a.espncdn.com/i/teamlogos/soccer/500/1895.png"),
    "ajax": ("아약스", ["아약스"], "https://a.espncdn.com/i/teamlogos/soccer/500/139.png"),
    "psv": ("PSV", ["psv"], "https://a.espncdn.com/i/teamlogos/soccer/500/148.png"),
    "feyenoord": ("페예노르트", ["페예노르트"], "https://a.espncdn.com/i/teamlogos/soccer/500/142.png"),
    "az alkmaar": ("AZ알크마르", ["알크마르"], "https://a.espncdn.com/i/teamlogos/soccer/500/140.png"),
    "celtic": ("셀틱", ["셀틱"], "https://a.espncdn.com/i/teamlogos/soccer/500/256.png"),
    "rangers": ("레인저스", ["레인저스"], "https://a.espncdn.com/i/teamlogos/soccer/500/257.png"),
    "club brugge": ("클럽브뤼허", ["브뤼허"], "https://a.espncdn.com/i/teamlogos/soccer/500/570.png"),
    "anderlecht": ("안데를레흐트", ["안데를레흐트"], "https://a.espncdn.com/i/teamlogos/soccer/500/441.png"),
    "olympiacos": ("올림피아코스", ["올림피아코스"], "https://a.espncdn.com/i/teamlogos/soccer/500/435.png"),
    "paok": ("PAOK", ["paok"], "https://a.espncdn.com/i/teamlogos/soccer/500/606.png"),
    "salzburg": ("잘츠부르크", ["잘츠부르크"], "https://a.espncdn.com/i/teamlogos/soccer/500/2790.png"),
    "sturm graz": ("슈투름그라츠", ["슈투름그라츠"], "https://a.espncdn.com/i/teamlogos/soccer/500/444.png"),
    "young boys": ("영보이즈", ["영보이즈"], "https://a.espncdn.com/i/teamlogos/soccer/500/2722.png"),
    "basel": ("바젤", ["바젤"], "https://a.espncdn.com/i/teamlogos/soccer/500/456.png"),
    "copenhagen": ("코펜하겐", ["코펜하겐"], "https://a.espncdn.com/i/teamlogos/soccer/500/909.png"),
    "midtjylland": ("미트윌란", ["미트윌란"], "https://a.espncdn.com/i/teamlogos/soccer/500/10189.png"),
    "bodo/glimt": ("보되/글림트", ["보되글림트", "보되"], "https://a.espncdn.com/i/teamlogos/soccer/500/2988.png"),
}

CLUB_LEAGUE_MAP = {
    "아스널": "EPL", "아스날": "EPL", "첼시": "EPL", "리버풀": "EPL", "맨시티": "EPL", "맨유": "EPL",
    "토트넘": "EPL", "뉴캐슬": "EPL", "아스톤빌라": "EPL", "애스턴빌라": "EPL", "웨스트햄": "EPL",
    "브라이튼": "EPL", "에버튼": "EPL", "풀럼": "EPL", "크리스탈팰리스": "EPL", "브렌트포드": "EPL",
    "울버햄튼": "EPL", "노팅엄": "EPL", "본머스": "EPL", "번리": "EPL", "리즈": "EPL", "레스터": "EPL", "선덜랜드": "EPL",
    "레알마드리드": "라리가", "레알 마드리드": "라리가", "바르셀로나": "라리가", "아틀레티코": "라리가",
    "세비야": "라리가", "빌바오": "라리가", "소시에다드": "라리가", "베티스": "라리가", "비야레알": "라리가", "발렌시아": "라리가", "지로나": "라리가",
    "유벤투스": "세리에A", "AC밀란": "세리에A", "AC 밀란": "세리에A", "인터밀란": "세리에A", "인테르": "세리에A",
    "나폴리": "세리에A", "AS로마": "세리에A", "로마": "세리에A", "라치오": "세리에A", "아탈란타": "세리에A",
    "파르마": "세리에A", "우디네세": "세리에A", "피오렌티나": "세리에A", "볼로냐": "세리에A", "토리노": "세리에A",
    "바이에른뮌헨": "분데스리가", "바이에른": "분데스리가", "뮌헨": "분데스리가", "도르트문트": "분데스리가",
    "레버쿠젠": "분데스리가", "라이프치히": "분데스리가", "프랑크푸르트": "분데스리가", "슈투트가르트": "분데스리가", "볼프스부르크": "분데스리가",
    "PSG": "리그1", "파리생제르맹": "리그1", "마르세유": "리그1", "리옹": "리그1", "모나코": "리그1", "릴": "리그1", "니스": "리그1", "렌": "리그1",
}

STRICT_PHRASES = [
    "here we go", "transfer", "release clause", "buyout clause", "asking price", "medical",
    "loan move", "loan deal", "permanent deal", "swap deal", "free transfer", "bid for",
    "offer for", "linked with", "targeting", "interested in", "eyeing", "in talks to sign",
    "set to sign", "close to signing", "want to sign", "wants to sign", "race to sign",
    "move for", "agree deal", "personal terms", "transfer fee", "wishlist", "gossip",
    "new deal", "new contract", "contract extension", "willing to pay"
]
EXCLUDE_KW = [
    "sign up", "newsletter", "line-ups", "lineups", "podcast", "quiz", "live blog",
    "watch:", "highlights", "match report", "player ratings", "predicted xi", "how to watch",
    "sacked", "sacking", "fired", "appointed", "new manager", "head coach", "caretaker",
    "director of sport", "sporting director", "chairman", "ceo", "takeover", "fifa", "uefa",
    "world cup", "referee", "var ", "red card", "injury", "injured", "ruled out", "women's", "wsl"
]

DENY_PHRASES = (
    "not true", "ruled out", "rule out", "no talks", "no interest", "no bid", "no offer",
    "play down", "plays down", "played down", "dismisses", "dismissed", "rubbishes",
    "wide of the mark", "not happening", "denies links", "denied links", "denies interest",
    "denies transfer", "denies rumours", "denies rumors", "false claim", "fake news",
    "not pursuing", "cooled interest", "ends interest", "pull out of", "pulled out of",
    "not in talks", "no negotiations", "won't sign", "will not sign", "not signing"
)

TOPIC_STOPWORDS = {
    "transfer", "transfers", "news", "rumour", "rumours", "rumor", "rumors", "gossip", "latest",
    "update", "report", "reports", "exclusive", "breaking", "official", "confirmed", "here",
    "deal", "deals", "sign", "signing", "signed", "move", "loan", "free", "contract", "extension",
    "talks", "offer", "offers", "price", "clause", "release", "asking", "personal", "terms",
    "linked", "target", "targeting", "interest", "interested", "eyeing", "want", "wants", "race",
    "close", "agree", "agreed", "willing", "summer", "january", "window", "club", "clubs",
    "premier", "league", "football", "soccer", "serie", "liga", "bundesliga", "champions",
    "star", "player", "striker", "midfielder", "defender", "winger", "keeper", "forward",
    "with", "from", "into", "over", "after", "amid", "back", "could", "would", "will", "make",
    "join", "leave", "exit", "stay", "still", "next", "season", "first", "more", "than", "that",
    "this", "have", "been", "they", "their", "about", "what", "when", "where", "which", "future",
    "romano", "fabrizio", "ornstein", "david", "plettenberg", "florian", "marzio", "moretto",
    "united", "city", "real", "madrid", "arsenal", "chelsea", "liverpool", "tottenham", "spurs",
    "manchester", "bayern", "munich", "barcelona", "milan", "inter", "juventus", "napoli",
    "paris", "saint", "germain", "newcastle", "aston", "villa", "west", "brighton", "everton",
    "fulham", "crystal", "palace", "brentford", "wolves", "nottingham", "forest", "bournemouth",
    "atletico", "dortmund", "leverkusen", "leipzig", "roma", "lazio", "atalanta", "sporting",
    "benfica", "porto", "ajax", "feyenoord", "celtic", "rangers", "fenerbahce", "galatasaray",
    "euros", "million", "pound", "pounds", "ready", "plan", "plans", "open", "push", "eyes"
}

BLOCK_MARKERS = (
    "access denied", "just a moment", "verify you are human", "enable javascript",
    "checking your browser", "subscribe to continue", "403 forbidden", "captcha",
    "cloudflare", "please turn on javascript", "automated access"
)

def clean_headline(title_en: str) -> str:
    t = re.sub(r"\s+[-|–—]\s+[^-|–—]+$", "", title_en or "")
    t = re.sub(r"^[A-Za-z0-9\s.'-]+:\s+", "", t)
    return t.strip()

def extract_topic_tokens(title_en: str) -> set:
    return {w for w in re.findall(r"[a-z]{4,}", clean_headline(title_en).lower()) if w not in TOPIC_STOPWORDS}

def parse_sheet_dt(s: str):
    m = re.search(r"(\d{4}-\d{2}-\d{2})(?:\s+(\d{2}:\d{2}))?", s or "")
    if not m: return None
    try:
        t_part = m.group(2) or "00:00"
        return datetime.strptime(f"{m.group(1)} {t_part}", "%Y-%m-%d %H:%M").replace(tzinfo=KST)
    except Exception:
        return None

def is_valid_webhook(url: str) -> bool:
    return bool(url and "script.google.com/macros/s/" in url and url.strip().endswith("/exec"))

@st.cache_data(ttl=120, show_spinner=False)
def gsheet_load(url: str):
    empty = {"rumors": [], "bookmarks": [], "ai_reports": [], "archives": [], "glossary": []}
    if not is_valid_webhook(url): return empty
    try:
        r = requests.get(url.strip(), timeout=14)
        if r.status_code == 200:
            d = r.json()
            if isinstance(d, dict) and d.get("status") == "ok":
                d.setdefault("glossary", [])
                d.setdefault("archives", [])
                return d
    except Exception: pass
    return empty

def gsheet_post(url: str, payload: dict):
    if not is_valid_webhook(url):
        return {"status": "error", "message": "웹 앱 URL 형식 오류"}
    try:
        r = requests.post(
            url.strip(),
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "text/plain; charset=utf-8"},
            timeout=25,
            allow_redirects=True,
        )
        if r.status_code == 200:
            try:
                return r.json()
            except Exception:
                if "accounts.google.com" in r.url or "<html" in r.text[:200].lower():
                    return {"status": "error", "message": "구글 로그인 화면 반환 (Apps Script 권한 '모든 사용자' 확인)"}
                return {"status": "error", "message": f"JSON 파싱 실패: {r.text[:100]}"}
        return {"status": "error", "message": f"HTTP {r.status_code} 오류"}
    except Exception as e:
        return {"status": "error", "message": f"통신 오류: {e}"}

def gsheet_save_rumors(url: str, items: list):
    """저장 상한 없이 80건씩 분할 전송하여 수집된 전체 루머를 시트에 누적"""
    if not is_valid_webhook(url) or not items: return 0
    saved_set = st.session_state.setdefault("_gs_saved_links", set())
    new_items = []
    for it in items:
        lnk = it.get("link", "")
        if lnk and lnk not in saved_set:
            new_items.append({
                "published_kst": it.get("published_kst", ""), "tier": f"Tier {it.get('tier', '')}",
                "source": it.get("source", ""), "journalist": it["journalist"]["name"] if it.get("journalist") else "",
                "stage": it.get("stage", ""), "fee": it.get("fee", ""),
                "clubs": ", ".join(c[0] for c in it.get("clubs", [])),
                "title_ko": it.get("title_ko", ""), "title_en": it.get("title_en", ""), "link": lnk,
            })
            saved_set.add(lnk)
    if not new_items: return 0
    total_added = 0
    chunk_size = 80
    for i in range(0, len(new_items), chunk_size):
        res = gsheet_post(url, {"action": "save_rumors", "items": new_items[i:i + chunk_size]})
        if res and res.get("status") == "ok":
            total_added += int(res.get("added", 0))
    if total_added > 0:
        gsheet_load.clear()
    return total_added

def gsheet_save_ai_report(url: str, item: dict, ai: dict, gmap: dict = None) -> bool:
    if not is_valid_webhook(url) or not item.get("link") or not isinstance(ai, dict):
        return False
    norm_ai = normalize_ai_with_glossary(ai, gmap) if gmap else ai
    mode_lbl = f"통합분석({len(norm_ai.get('merged_sources', []))}개 매체)" if norm_ai.get("is_multi") else "단일분석"
    sources_str = ", ".join(norm_ai.get("merged_sources", [])) if norm_ai.get("is_multi") else item.get("source", "")
    payload = {
        "action": "save_ai_report",
        "item": {
            "saved_at": datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
            "mode": mode_lbl,
            "tier": f"Tier {item.get('tier', '')}",
            "sources": sources_str,
            "player_name": s_str(norm_ai.get("player_name")),
            "from_club": s_str(norm_ai.get("from_club")),
            "to_club": s_str(norm_ai.get("to_club")),
            "fee": s_str(norm_ai.get("fee"), item.get("fee", "")),
            "stage": s_str(norm_ai.get("stage"), item.get("stage", "")),
            "headline_ko": s_str(norm_ai.get("headline_ko"), item.get("title_ko", "")),
            "extract_meta": s_str(norm_ai.get("_extract_meta")),
            "link": item["link"],
            "report_json": json.dumps(norm_ai, ensure_ascii=False),
        }
    }
    res = gsheet_post(url, payload)
    if res and res.get("status") == "ok":
        gsheet_load.clear()
        ai["_sheet_err"] = ""
        return True
    ai["_sheet_err"] = (res or {}).get("message", "응답 없음")
    return False

def gsheet_update_ai_report(url: str, link: str, fields: dict) -> bool:
    if not is_valid_webhook(url) or not link or not isinstance(fields, dict):
        return False
    res = gsheet_post(url, {"action": "update_ai_report", "link": link, "fields": fields})
    if res and res.get("status") == "ok":
        gsheet_load.clear()
        if link in st.session_state.get("ai_reports", {}):
            for k, v in fields.items():
                st.session_state["ai_reports"][link][k] = v
        return True
    return False

def gsheet_delete_ai_reports(url: str, links: list) -> int:
    if not is_valid_webhook(url) or not links:
        return 0
    res = gsheet_post(url, {"action": "delete_ai_reports", "links": links})
    if res and res.get("status") == "ok":
        gsheet_load.clear()
        for lnk in links:
            st.session_state.get("ai_reports", {}).pop(lnk, None)
        return int(res.get("deleted", 0))
    return -1

def gsheet_update_ai_stage(url: str, link: str, new_stage: str) -> bool:
    if not is_valid_webhook(url) or not link or not new_stage:
        return False
    res = gsheet_post(url, {"action": "update_ai_stage", "link": link, "new_stage": new_stage})
    if res and res.get("status") == "ok":
        gsheet_load.clear()
        if link in st.session_state.get("ai_reports", {}):
            st.session_state["ai_reports"][link]["stage"] = new_stage
        return True
    return False

def gsheet_save_glossary(url: str, category: str, raw_text: str, std_text: str) -> bool:
    if not is_valid_webhook(url) or not raw_text.strip() or not std_text.strip():
        return False
    res = gsheet_post(url, {
        "action": "save_glossary_entry",
        "category": category,
        "raw_text": raw_text.strip(),
        "std_text": std_text.strip(),
    })
    if res and res.get("status") == "ok":
        gsheet_load.clear()
        return True
    return False

def gsheet_delete_glossary(url: str, raw_list: list) -> int:
    if not is_valid_webhook(url) or not raw_list:
        return 0
    res = gsheet_post(url, {"action": "delete_glossary_entry", "raw_list": raw_list})
    if res and res.get("status") == "ok":
        gsheet_load.clear()
        return int(res.get("deleted", 0))
    return -1

def gsheet_cleanup_records(url: str, action: str, cutoff_str: str, season_label: str = "", include_ai: bool = False):
    res = gsheet_post(url, {
        "action": action,
        "cutoff_date": cutoff_str,
        "season": season_label.strip() or default_season_label(),
        "include_ai": bool(include_ai),
    })
    if res and res.get("status") == "ok":
        gsheet_load.clear()
        return res
    return None

@st.cache_data(ttl=1800, show_spinner=False)
def get_available_models(api_key: str) -> list:
    try:
        r = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key.strip()}", timeout=10)
        if r.status_code == 200:
            avail = [m["name"].replace("models/", "") for m in r.json().get("models", []) if "generateContent" in m.get("supportedGenerationMethods", []) and "gemini" in m["name"].lower()]
            lite = sorted([m for m in avail if "lite" in m.lower() and "tts" not in m.lower()], reverse=True)
            flash = sorted([m for m in avail if "flash" in m.lower() and "lite" not in m.lower() and "tts" not in m.lower() and "image" not in m.lower()], reverse=True)
            return lite + flash or avail
    except Exception: pass
    return []

def call_gemini(api_key: str, mode: str, prompt: str, json_mode: bool = True):
    discovered = get_available_models(api_key)
    models = ([m for m in discovered if "lite" not in m.lower()] + [m for m in discovered if "lite" in m.lower()]) if mode == "일반 flash 우선" else discovered
    if not models: return None, None, "사용 가능한 Gemini 모델을 찾지 못했습니다. API 키를 확인해 주세요."
    last_err = ""
    for m in models[:5]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={api_key.strip()}"
        cfg = {"temperature": 0.25}
        if json_mode: cfg["responseMimeType"] = "application/json"
        for attempt in range(2):
            try:
                r = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": cfg}, timeout=30)
                if r.status_code == 200:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    return (json.loads(txt) if json_mode else txt), m, None
                elif r.status_code in (429, 503):
                    last_err = f"{m} 일시 혼잡({r.status_code})"
                    if attempt == 0: time.sleep(1.5); continue
                    break
                else:
                    last_err = f"{m} 오류({r.status_code})"; break
            except Exception as e:
                last_err = str(e); break
    return None, None, last_err

# ================= 원문 URL 해독 & 3단계 본문 추출 엔진 =================
@st.cache_data(ttl=3600, show_spinner=False)
def resolve_real_url(url: str) -> str:
    if not url or "news.google.com" not in url:
        return url
    parsed = urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]
    article_id = ""
    for marker in ("articles", "read"):
        if marker in parts:
            idx = parts.index(marker)
            if idx + 1 < len(parts):
                article_id = parts[idx + 1]
                break
    if not article_id:
        return url

    try:
        padded = article_id + "=" * (-len(article_id) % 4)
        raw_bytes = base64.urlsafe_b64decode(padded)
        m_http = re.search(rb"https?://[^\x00-\x1f\x7f-\xff\"'<>\s]+", raw_bytes)
        if m_http:
            cand = m_http.group(0).decode("utf-8", errors="ignore")
            if "news.google.com" not in cand and not cand.startswith("https://lh"):
                return cand
    except Exception:
        pass

    try:
        sess = requests.Session()
        r = sess.get(f"https://news.google.com/articles/{article_id}", headers=HEADERS, timeout=8)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            cwiz = soup.find("c-wiz")
            sig = cwiz.get("data-n-a-sg") if cwiz else None
            ts = cwiz.get("data-n-a-ts") if cwiz else None
            if not (sig and ts):
                m_sig = re.search(r'data-n-a-sg="([^"]+)"', r.text)
                m_ts = re.search(r'data-n-a-ts="(\d+)"', r.text)
                sig = m_sig.group(1) if m_sig else None
                ts = m_ts.group(1) if m_ts else None
            if sig and ts:
                inner = json.dumps([
                    "garturlreq",
                    [["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None, None, None, None, 0, 1],
                     "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0],
                    article_id, int(ts), sig
                ])
                payload = {"f.req": json.dumps([[["Fbv4je", inner, None, "generic"]]])}
                r2 = sess.post(
                    "https://news.google.com/_/DotsSplashUi/data/batchexecute",
                    data=payload,
                    headers={"Content-Type": "application/x-www-form-urlencoded;charset=utf-8", "User-Agent": HEADERS["User-Agent"]},
                    timeout=8,
                )
                if r2.status_code == 200:
                    for line in r2.text.splitlines():
                        if "garturlres" in line:
                            try:
                                outer = json.loads(line)
                                decoded_inner = json.loads(outer[0][2])
                                if isinstance(decoded_inner, list) and len(decoded_inner) > 1 and str(decoded_inner[1]).startswith("http"):
                                    return str(decoded_inner[1])
                            except Exception:
                                m_u = re.search(r'\\"(https?://[^\\"]+)\\"', line)
                                if m_u and "news.google.com" not in m_u.group(1):
                                    return m_u.group(1)
    except Exception:
        pass

    try:
        r3 = requests.get(url, headers=HEADERS, timeout=6, allow_redirects=True)
        if r3.url and "news.google.com" not in r3.url:
            return r3.url
    except Exception:
        pass
    return url

def _is_blocked_text(txt: str) -> bool:
    low = (txt or "").lower()
    if len(low.strip()) < 180:
        return True
    hit = sum(1 for m in BLOCK_MARKERS if m in low)
    return hit >= 2 or (hit >= 1 and len(low) < 600)

def _extract_json_ld_body(soup: BeautifulSoup) -> str:
    def _walk(obj):
        if isinstance(obj, dict):
            if isinstance(obj.get("articleBody"), str) and len(obj["articleBody"]) > 200:
                return obj["articleBody"]
            for v in obj.values():
                res = _walk(v)
                if res: return res
        elif isinstance(obj, list):
            for it in obj:
                res = _walk(it)
                if res: return res
        return ""
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(sc.string or "")
            body = _walk(data)
            if body:
                return html.unescape(re.sub(r"\s+", " ", body)).strip()
        except Exception:
            continue
    return ""

def _extract_html_text(raw_html: str) -> str:
    soup = BeautifulSoup(raw_html, "html.parser")
    ld_body = _extract_json_ld_body(soup)
    if len(ld_body) >= 300:
        return ld_body[:5000]
    for t in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript", "figure"]):
        t.decompose()
    container = (
        soup.find("article")
        or soup.find(attrs={"itemprop": "articleBody"})
        or soup.find("main")
        or soup
    )
    ps = []
    for p in container.find_all("p"):
        tx = p.get_text(" ", strip=True)
        if len(tx) > 38 and not any(k in tx.lower() for k in ("cookie", "subscribe", "sign up for", "all rights reserved", "privacy policy")):
            ps.append(tx)
    joined = "\n".join(ps)
    if len(joined) < 200 and container is not soup:
        ps2 = [p.get_text(" ", strip=True) for p in soup.find_all("p") if len(p.get_text(" ", strip=True)) > 38]
        joined = "\n".join(ps2)
    return joined[:5000]

@st.cache_data(ttl=1800, show_spinner=False)
def fetch_article_body_enhanced(url: str, fallback: str = "") -> dict:
    real_url = resolve_real_url(url)
    gnews_decoded = (real_url != url)

    try:
        r = requests.get(real_url, headers=HEADERS, timeout=9)
        if r.status_code == 200 and r.text:
            txt = _extract_html_text(r.text)
            if not _is_blocked_text(txt):
                tag = "구글뉴스 해독 → 직접 추출" if gnews_decoded else "직접 추출"
                return {"text": txt[:4500], "method": tag, "real_url": real_url, "ok": True, "chars": len(txt)}
    except Exception:
        pass

    try:
        jr = requests.get(
            f"https://r.jina.ai/{real_url}",
            headers={"User-Agent": HEADERS["User-Agent"], "X-Return-Format": "text"},
            timeout=14,
        )
        if jr.status_code == 200 and jr.text:
            cleaned = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", jr.text)
            cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
            lines = [ln.strip() for ln in cleaned.splitlines() if len(ln.strip()) > 35 and not ln.strip().startswith(("URL Source:", "Markdown Content:", "Published Time:"))]
            j_txt = "\n".join(lines)[:4500]
            if not _is_blocked_text(j_txt):
                tag = "구글뉴스 해독 → 우회 추출(Jina)" if gnews_decoded else "우회 추출(Jina)"
                return {"text": j_txt, "method": tag, "real_url": real_url, "ok": True, "chars": len(j_txt)}
    except Exception:
        pass

    try:
        wb = requests.get(f"https://archive.org/wayback/available?url={real_url}", timeout=4).json()
        snap = wb.get("archived_snapshots", {}).get("closest", {})
        if snap.get("available") and snap.get("url"):
            wr = requests.get(snap["url"], headers=HEADERS, timeout=9)
            if wr.status_code == 200:
                w_txt = _extract_html_text(wr.text)
                if not _is_blocked_text(w_txt):
                    return {"text": w_txt[:4500], "method": "아카이브 우회(Wayback)", "real_url": real_url, "ok": True, "chars": len(w_txt)}
    except Exception:
        pass

    fb_txt = re.sub(r"<[^>]+>", " ", fallback or "").strip()[:2000]
    return {"text": fb_txt, "method": "원문 차단/실패 (RSS 요약 사용)", "real_url": real_url, "ok": False, "chars": len(fb_txt)}

@st.cache_data(ttl=86400, show_spinner=False)
def resolve_player_current_club(player_name: str, api_key: str, mode: str) -> str:
    """원소속팀이 미정일 때 선수명으로 현재 소속 구단을 자동 조회"""
    if not player_name or not api_key:
        return ""
    discovered = get_available_models(api_key)
    flash_first = [m for m in discovered if "lite" not in m.lower()] + [m for m in discovered if "lite" in m.lower()]
    prompt = (
        f"축구 선수 '{player_name}'의 현재 소속팀(프로 구단) 한 곳만 한국어 구단명으로 답하세요. "
        f"설명이나 부가 텍스트 없이 구단명만 출력하세요. (예: 레알마드리드, 아스널, 파르마) "
        f"만약 현재 소속팀이 없는 자유계약 신분이면 'FA'라고만 답하세요."
    )
    for m in flash_first[:3]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={api_key.strip()}"
        try:
            r = requests.post(
                url,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "tools": [{"google_search": {}}],
                    "generationConfig": {"temperature": 0.1},
                },
                timeout=15,
            )
            if r.status_code == 200:
                parts = r.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
                ans = "".join(p.get("text", "") for p in parts).strip()
                ans = re.sub(r"[\"'*.\n].*", "", ans).strip()
                if ans and len(ans) <= 20 and not any(k in ans for k in ("미정", "미상", "불명", "모릅", "확인", "없습니다")):
                    return ans
        except Exception:
            continue

    try:
        q_enc = requests.utils.quote(f'"{player_name}" 축구 OR transfer')
        rss_r = requests.get(f"https://news.google.com/rss/search?q={q_enc}&hl=ko&gl=KR&ceid=KR:ko", headers=HEADERS, timeout=6)
        if rss_r.status_code == 200:
            titles = [e.get("title", "") for e in feedparser.parse(rss_r.content).entries[:5]]
            if titles:
                fb_prompt = (
                    f"아래 최신 뉴스 제목들을 참고해 축구 선수 '{player_name}'의 현재 원소속팀 한국어 구단명만 딱 1개 출력하세요. "
                    f"모르면 빈 문자열만 출력하세요.\n" + "\n".join(titles)
                )
                txt, _, _ = call_gemini(api_key, mode, fb_prompt, json_mode=False)
                if txt:
                    ans = re.sub(r"[\"'*.\n].*", "", txt).strip()
                    if ans and len(ans) <= 20 and not any(k in ans for k in ("미정", "미상", "불명", "모릅", "없음")):
                        return ans
    except Exception:
        pass
    return ""

@st.cache_data(ttl=86400, show_spinner=False)
def resolve_player_agency(player_name: str, api_key: str) -> str:
    """선수의 실제 소속 축구 에이전시(또는 대표 에이전트) 자동 조회 (추측 금지)"""
    if not player_name or not api_key:
        return ""
    discovered = get_available_models(api_key)
    flash_first = [m for m in discovered if "lite" not in m.lower()] + [m for m in discovered if "lite" in m.lower()]
    prompt = (
        f"축구 선수 '{player_name}'의 현재 소속 에이전시(Player Agency, Transfermarkt 기준) 이름 하나만 짧게 답하세요. "
        f"(예: Gestifute, CAA Base, CAA Stellar, ROOF, Wasserman, SEG, Unique Sports Group) "
        f"확실히 확인되지 않거나 가족/개인 에이전트면 반드시 'NONE'이라고만 출력하세요. 절대 추측하지 마세요."
    )
    for m in flash_first[:2]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={api_key.strip()}"
        try:
            r = requests.post(
                url,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "tools": [{"google_search": {}}],
                    "generationConfig": {"temperature": 0.05},
                },
                timeout=14,
            )
            if r.status_code == 200:
                parts = r.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
                ans = "".join(p.get("text", "") for p in parts).strip()
                ans = re.sub(r"[\"'*.\n].*", "", ans).strip()
                if not ans or ans.upper() == "NONE" or len(ans) > 36:
                    return ""
                if any(k in ans.lower() for k in ("미상", "불명", "없음", "모름", "확인", "unknown", "none", "family")):
                    return ""
                return ans
        except Exception:
            continue
    return ""

def _enrich_agent_fields(res: dict, api_key: str):
    """에이전시 확인 및 우호 구단 파이프라인 연결고리 보강 (거짓 정보 차단)"""
    p_name = s_str(res.get("player_name")).strip()
    to_c = s_str(res.get("to_club")).strip()
    raw_ag = s_str(res.get("agency")).strip()
    raw_conn = s_str(res.get("agent_connection")).strip()

    if not raw_ag and p_name and not any(k in p_name for k in ("미상", "불명", "미정", "없음", "선수명")):
        raw_ag = resolve_player_agency(p_name, api_key)

    std_ag, pipe_note = match_agent_pipeline(raw_ag, to_c)
    res["agency"] = std_ag
    if not std_ag:
        res["agent_connection"] = ""
    else:
        if any(k in raw_conn for k in ("없음", "미상", "확인 불가", "불명", "해당 없음", "알 수 없")):
            raw_conn = ""
        res["agent_connection"] = raw_conn or pipe_note

def analyze_article(api_key: str, mode: str, item: dict, body: str, extract_meta: str = ""):
    prompt = f"""유럽 축구 이적시장 전문 애널리스트로서 아래 기사 원문을 읽고 단일 JSON 객체({{...}})로만 응답하세요.
언론사: {item['source']} (Tier {item['tier']}) / 원문 제목: {item['title_en']}
원문 본문: {body if body else '(본문 수집 불가 - 제목 기준 분석)'}
JSON 키(is_single_player_transfer는 true/false 불리언, clauses는 문자열 배열, 나머지는 문자열):
{{"is_single_player_transfer":true,"player_name":"핵심 선수 한글명(단일 선수 1명만)","age_pos":"나이·포지션(예: 20세·공격수)","from_club":"원소속팀 한글명","to_club":"영입(또는 루머 연결) 구단 한글명","fee":"이적료/조건","stage":"확정 / 오피셜, 협상 임박, 오퍼 / 협상, 재계약 논의, 관심 / 링크, 루머 일축 중 택1","clauses":["의무영입","선택옵션","바이백","셀온","스왑딜","바이아웃 중 해당되는 것만, 없으면 빈 배열"],"agency":"선수의 실제 소속 에이전시/에이전트명(원문 언급 또는 확실히 확인된 경우만, 불확실하면 빈 문자열)","agent_connection":"해당 에이전시 소속 선수가 영입 구단으로 이적한 전례가 많거나 우호 파이프라인이 뚜렷한 경우에만 1줄 설명(감독 인연·재정 이야기는 금지, 확실한 에이전트 연결고리가 없으면 빈 문자열)","headline_ko":"블로그·카페 제목용 한 줄 요약","title_alt":"블로그 클릭용 제목 후보 2","summary_points":["핵심 팩트 1줄","핵심 팩트 1줄","핵심 팩트 1줄"],"scout_comment":"공신력 및 관전 포인트 1~2문장","hashtags":"#해외축구 #이적시장 #선수명 #구단명 등 6개"}}
주의:
- 특정 선수의 특정 구단 이적설을 유력 매체·기자가 공식 부인·반박하는 팩트체크 기사는 "is_single_player_transfer": true, "stage": "루머 일축", "to_club": "루머가 났던 상대 구단명"으로 설정하세요.
- age_pos에는 가능하면 선수의 만 나이 숫자(예: 19세·윙어)를 꼭 포함하세요.
- 아래 중 하나라도 해당하면 반드시 "is_single_player_transfer": false 로 설정하세요:
  1) 재계약·계약 연장 논의 기사
  2) 여러 선수의 이적설을 묶어 정리한 종합/가십 기사(Gossip, Roundup 등)
  3) 구체적인 단일 선수 이름이 불명확한 기사
  4) 연결된 구체적인 상대 구단이 전혀 없는 단순 인터뷰·방출 예고 기사"""
    res, used, err = call_gemini(api_key, mode, prompt, True)
    if isinstance(res, list) and res and isinstance(res[0], dict): res = res[0]
    if isinstance(res, dict):
        p_name = s_str(res.get("player_name")).strip()
        f_club = s_str(res.get("from_club")).strip()
        if p_name and not any(k in p_name for k in ("미상", "불명", "미정", "없음", "선수명")):
            if not f_club or any(k in f_club for k in ("미정", "미상", "불명", "원소속", "없음", "비공개")):
                auto_club = resolve_player_current_club(p_name, api_key, mode)
                if auto_club:
                    res["from_club"] = auto_club
        if res.get("is_single_player_transfer") is not False:
            _enrich_agent_fields(res, api_key)
        merged_txt = f"{item.get('title_en', '')} {body or ''} {s_str(res.get('fee'))} {s_str(res.get('headline_ko'))}"
        res["clauses"] = extract_special_clauses(merged_txt, res.get("clauses"))
        res["_used_model"] = used
        res["_extract_meta"] = extract_meta
        res["is_multi"] = False
        return res, err
    return None, err or "AI 응답 형식 오류 (다시 시도해 주세요)"

def analyze_multi_articles(api_key: str, mode: str, main_item: dict, related_items: list, manual_text: str = ""):
    bundle = [main_item] + sorted(related_items, key=lambda x: (x["tier"], x["hours_ago"]))[:4]

    def _fetch_one_info(art):
        if art["link"] == main_item["link"] and manual_text.strip():
            return {"text": manual_text.strip()[:4500], "method": "수동 복붙 원문", "real_url": art["link"], "ok": True, "chars": len(manual_text.strip())}
        return fetch_article_body_enhanced(art["link"], art.get("summary_rss", ""))

    with ThreadPoolExecutor(max_workers=5) as ex:
        infos = list(ex.map(_fetch_one_info, bundle))

    blocks, merged_sources, ok_cnt = [], [], 0
    for idx, (art, inf) in enumerate(zip(bundle, infos), 1):
        merged_sources.append(f"{art['source']}(T{art['tier']})")
        if inf["ok"]: ok_cnt += 1
        blocks.append(
            f"[매체 {idx}] {art['source']} (Tier {art['tier']} / {art['rel_time']})\n"
            f"- 제목: {art['title_en']}\n"
            f"- 본문({inf['method']}): {inf['text'][:2000] if inf['text'] else '(제목만 존재)'}"
        )
    joined_blocks = "\n\n".join(blocks)
    prompt = f"""유럽 축구 이적시장 전문 애널리스트로서 동일 이적 이슈를 동시 보도한 아래 {len(bundle)}개 언론사 기사를 교차 검증하여 단일 JSON 객체({{...}})로만 응답하세요.
티어가 높은(Tier 1 > Tier 2 > Tier 3) 매체의 팩트를 우선하되, 매체 간 이적료·협상 단계·경쟁 구단 차이가 있다면 반드시 비교해 주세요.

{joined_blocks}

JSON 키:
{{"player_name":"핵심 선수 한글명","age_pos":"나이·포지션(예: 20세·공격수)","from_club":"원소속팀 한글명","to_club":"영입 구단 한글명","fee":"교차 검증된 이적료/조건","stage":"확정 / 오피셜, 협상 임박, 오퍼 / 협상, 재계약 논의, 관심 / 링크, 루머 일축 중 택1","clauses":["의무영입","선택옵션","바이백","셀온","스왑딜","바이아웃 중 해당되는 것만, 없으면 빈 배열"],"agency":"선수의 실제 소속 에이전시/에이전트명(확실한 경우만, 모르면 빈 문자열)","agent_connection":"해당 에이전시 소속 선수의 영입 구단 이적 전례·우호 파이프라인이 뚜렷한 경우에만 1줄 설명(감독 인연 금지, 없으면 빈 문자열)","headline_ko":"블로그·카페 제목용 통합 요약 1줄","title_alt":"블로그 클릭용 제목 후보 2","summary_points":["공통 핵심 팩트 1줄","구체적 조건/협상 내용 1줄","추가 보도/변수 1줄","경쟁 구단 또는 향후 일정 1줄"],"source_comparison":"복수 매체 교차 검증 결과 및 매체별 보도 차이 1~2문장","scout_comment":"종합 공신력 평가 및 관전 포인트 1~2문장","hashtags":"#해외축구 #이적시장 #선수명 #구단명 등 6개"}}"""
    res, used, err = call_gemini(api_key, mode, prompt, True)
    if isinstance(res, list) and res and isinstance(res[0], dict): res = res[0]
    if isinstance(res, dict):
        _enrich_agent_fields(res, api_key)
        res["clauses"] = extract_special_clauses(joined_blocks + " " + s_str(res.get("fee")), res.get("clauses"))
        res["_used_model"] = used
        res["_extract_meta"] = f"복수 매체 {len(bundle)}곳 통합 (원문 추출 {ok_cnt}/{len(bundle)}건)"
        res["is_multi"] = True
        res["merged_sources"] = merged_sources
        return res, err
    return None, err or "통합 AI 분석 실패"

def generate_board_blog_copy(api_key: str, mode: str, items: list, date_kr: str, custom_title: str = ""):
    """네이버 유사문서·저품질 방지용 매번 새로운 서론·총평·검색 유입 제목 3개 생성"""
    lines_arr = []
    for it in items[:10]:
        tags_extra = []
        if it.get("is_u21"): tags_extra.append(f"U-21({it.get('u21_age')}세)")
        if it.get("is_stepup"): tags_extra.append(f"빅리그 입성:{it.get('stepup_lbl')}")
        if it.get("agency"): tags_extra.append(f"에이전시:{it.get('agency')}")
        ex_s = f" [{', '.join(tags_extra)}]" if tags_extra else ""
        lines_arr.append(f"- {it['player']} ({it['from_c']} -> {it['to_c']} | {it['stage']} | {it['fee_krw']} | 확률 {it.get('prob_pct', 50)}%){ex_s}: {it['headline']}")
    lines = "\n".join(lines_arr)
    theme_note = f"\n기획 주제: {custom_title}" if custom_title else ""
    prompt = f"""네이버 블로그 상위노출·유사문서 방지에 능숙한 축구 전문 에디터로서 아래 {date_kr} 이적 동향 목록을 바탕으로 매번 신선한 문체의 블로그 서론·마무리·추천 제목 3개를 단일 JSON 객체({{...}})로 작성하세요.{theme_note}
상투적인 인사말을 피하고, 실제 등장하는 선수명·구단명·특징(U-21 유망주, 중소리그 빅5 입성, 에이전시 커넥션 등)을 자연스럽게 녹여 쓰세요.
[이적 동향]
{lines}
JSON 키:
{{"titles":["검색 유입용 제목 1","호기심 유발 제목 2","핵심 요약형 제목 3"],"intro":"2~3문장의 자연스러운 도입부","outro":"2~3문장의 관전 총평 및 댓글 유도 마무리","hashtags":"#해외축구 #이적시장 등 본문 선수/구단 포함 7개"}}"""
    res, used, err = call_gemini(api_key, mode, prompt, True)
    if isinstance(res, list) and res and isinstance(res[0], dict): res = res[0]
    if isinstance(res, dict):
        res["_used_model"] = used
        return res, err
    return None, err or "블로그 문구 생성 실패"

def generate_timeline_blog(api_key: str, mode: str, keyword: str, records: list):
    lines = "\n".join([f"- [{r['date_str']} | {r['tier']} | {r['source']} | {r['stage']}] {r['title_ko']}" for r in records[:25]])
    prompt = f"""유럽 축구 전문 블로거로서 '{keyword}' 관련 누적 이적설 기록을 날짜순 타임라인으로 요약해 단일 JSON 객체({{...}})로만 응답하세요.
[누적 보도 기록]
{lines}
JSON 키:
{{"title_1":"블로그 제목 추천 1","title_2":"블로그 제목 추천 2","summary":"이적설 흐름 2줄 요약","rows":[{{"date":"MM/DD","source":"언론사(Tier)","stage":"단계","detail":"핵심 내용 1줄"}}],"conclusion":"향후 전망 및 관전 포인트 2문장","hashtags":"#해외축구 #이적시장 #{keyword} 등 6개"}}"""
    res, used, err = call_gemini(api_key, mode, prompt, True)
    if isinstance(res, list) and res and isinstance(res[0], dict): res = res[0]
    if isinstance(res, dict):
        res["_used_model"] = used
        return res, err
    return None, err or "타임라인 생성 실패"

def generate_briefing(api_key: str, mode: str, items: list):
    top = [x for x in items if x["tier"] in (1, 2)][:10]
    lines = "\n".join([f"- [Tier {x['tier']}/{x['source']}] {x['title_ko']}" for x in top])
    prompt = f"아래 오늘의 유럽 축구 이적시장 핵심 소식으로 카페·블로그용 '오늘의 이적시장 1분 브리핑' 글을 작성해 주세요. 제목 1줄 + 핵심 5~6건 번호 정리(각 2줄) + 한 줄 총평과 해시태그.\n{lines}"
    return call_gemini(api_key, mode, prompt, False)

def generate_club_roundup(api_key: str, mode: str, club_name: str, items: list):
    club_items = [x for x in items if any(c[0] == club_name for c in x["clubs"])][:12]
    if not club_items: return None, None, f"현재 불러온 기사 중 '{club_name}' 관련 루머가 없습니다."
    lines = "\n".join([f"- [Tier {x['tier']}/{x['source']} / {x['stage']}] {x['title_ko']} ({x['title_en']})" for x in club_items])
    prompt = f"'{club_name}' 팬 카페·블로그에 바로 올릴 수 있는 '오늘의 {club_name} 이적시장 동향 총정리' 게시글을 한국어로 작성해 주세요.\n- 상단 임팩트 있는 제목 1줄\n- 영입(IN) / 방출·재계약(OUT) 또는 중요도 순으로 핵심 소식 정리\n- 공신력(Tier) 언급 및 마지막에 구단 이적시장 한 줄 총평과 해시태그 포함\n\n[{club_name} 관련 최신 루머]\n{lines}"
    return call_gemini(api_key, mode, prompt, False)

@st.cache_data(ttl=3600, show_spinner=False)
def load_gdrive_logos(folder_url: str) -> dict:
    m = re.search(r"folders/([a-zA-Z0-9_-]+)", folder_url)
    if not m: return {}
    logos = {}
    try:
        r = requests.get(f"https://drive.google.com/embeddedfolderview?id={m.group(1)}#list", headers=HEADERS, timeout=10)
        if r.status_code == 200:
            for fid, name in re.findall(r'id="entry-([a-zA-Z0-9_-]+)".*?<div class="flip-entry-title">([^<]+)</div>', r.text, re.S):
                base, ext = os.path.splitext(html.unescape(name).strip())
                if ext.lower() in [".png", ".jpg", ".jpeg", ".webp"]: logos[base.replace(" ", "").lower()] = fid
    except Exception: pass
    return logos

@st.cache_data(ttl=3600, show_spinner=False)
def get_logo_bytes(file_id: str = None, fallback_url: str = None):
    urls = ([f"https://lh3.googleusercontent.com/d/{file_id}=s256", f"https://drive.google.com/thumbnail?id={file_id}&sz=w200", f"https://drive.google.com/uc?export=download&id={file_id}"] if file_id else []) + ([fallback_url] if fallback_url else [])
    img = None
    for u in urls:
        try:
            r = requests.get(u, headers=HEADERS, timeout=6)
            if r.status_code == 200: img = Image.open(io.BytesIO(r.content)).convert("RGBA"); break
        except Exception: continue
    if img is None: return None
    img.thumbnail((160, 160), Image.Resampling.LANCZOS)
    w, h = img.size; px = img.load()
    if sum(1 for c in [px[0,0], px[w-1,0], px[0,h-1], px[w-1,h-1]] if c[3] < 20) >= 3:
        if img.getbbox(): img = img.crop(img.getbbox())
        out = io.BytesIO(); img.save(out, format="PNG"); return out.getvalue()
    def is_bg(r,g,b,a): return a < 20 or ((max(r,g,b)-min(r,g,b)) <= 22 and min(r,g,b) >= 175)
    vis, q = set(), deque()
    for x in range(w):
        for y in (0, h-1):
            if is_bg(*px[x,y]): q.append((x,y)); vis.add((x,y))
    for y in range(h):
        for x in (0, w-1):
            if (x,y) not in vis and is_bg(*px[x,y]): q.append((x,y)); vis.add((x,y))
    while q:
        cx, cy = q.popleft(); px[cx,cy] = (0,0,0,0)
        for dx, dy in [(-1,-1),(0,-1),(1,-1),(-1,0),(1,0),(-1,1),(0,1),(1,1)]:
            nx, ny = cx+dx, cy+dy
            if 0<=nx<w and 0<=ny<h and (nx,ny) not in vis and is_bg(*px[nx,ny]): vis.add((nx,ny)); q.append((nx,ny))
    if img.getbbox(): img = img.crop(img.getbbox())
    out = io.BytesIO(); img.save(out, format="PNG"); return out.getvalue()

def find_fid(aliases: list, glogos: dict):
    for a in aliases:
        n = a.replace(" ", "").lower()
        if n in glogos: return glogos[n]
        for gk, fid in glogos.items():
            if len(gk) >= 2 and (gk in n or n in gk): return fid
    return None

def get_logo_by_name(club_name: str, glogos: dict):
    if not club_name: return None
    n = s_str(club_name).replace(" ", "").lower()
    for _, (_, aliases, fb) in CLUB_DB.items():
        if any(a.replace(" ", "").lower() in n or n in a.replace(" ", "").lower() for a in aliases):
            return get_logo_bytes(find_fid(aliases, glogos), fb)
    fid = find_fid([s_str(club_name)], glogos)
    return get_logo_bytes(fid, None) if fid else None

def detect_clubs(title_en: str, title_ko: str, glogos: dict):
    cleaned_en = clean_headline(title_en).lower()
    t_ko = (title_ko or "").replace(" ", "").lower()
    found = {}
    for k, (kr, aliases, fb) in CLUB_DB.items():
        m = re.search(rf"\b{re.escape(k)}\b", cleaned_en)
        if m:
            pos = m.start()
            if kr not in found or pos < found[kr][0]:
                found[kr] = (pos, find_fid(aliases, glogos), fb)
    if not found:
        for gk, fid in glogos.items():
            if len(gk) >= 2 and gk in t_ko and not any(gk in x.replace(" ", "").lower() for x in found):
                found[gk] = (999, fid, None)
    ordered = sorted(found.items(), key=lambda kv: kv[1][0])
    return [(k, v[1], v[2]) for k, v in ordered]

def detect_clubs_simple(title_en: str, club_col: str = "") -> set:
    res = {c.strip() for c in (club_col or "").split(",") if c.strip()}
    cleaned = clean_headline(title_en).lower()
    for k, (kr, _, _) in CLUB_DB.items():
        if re.search(rf"\b{re.escape(k)}\b", cleaned): res.add(kr)
    return res

def _translate_chunk_google(chunk: list) -> list:
    joined = "\n".join(t.replace("\n", " ").strip() for t in chunk)
    try:
        r = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "auto", "tl": "ko", "dt": "t", "q": joined},
            headers=HEADERS,
            timeout=8,
        )
        if r.status_code == 200:
            full = "".join(p[0] for p in r.json()[0] if p and p[0])
            lines = [ln.strip() for ln in full.splitlines() if ln.strip()]
            if len(lines) == len(chunk):
                return lines
    except Exception:
        pass
    return []

def translate_one(text: str) -> str:
    try:
        r = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "auto", "tl": "ko", "dt": "t", "q": text},
            headers=HEADERS,
            timeout=5,
        )
        if r.status_code == 200:
            tr = "".join(p[0] for p in r.json()[0] if p and p[0]).strip()
            if tr:
                return tr
    except Exception:
        pass
    try:
        return GoogleTranslator(source="auto", target="ko").translate(text) or text
    except Exception:
        return text

def translate_batch(texts: list, api_key: str = "", ai_mode: str = "") -> dict:
    cache = st.session_state.setdefault("ko_cache", {})
    todo = [t for t in dict.fromkeys(texts) if t and t not in cache]
    if todo:
        still_todo = []
        for i in range(0, len(todo), 12):
            chunk = todo[i:i + 12]
            res_lines = _translate_chunk_google(chunk)
            if res_lines:
                for orig, ko in zip(chunk, res_lines):
                    if ko and ko != orig:
                        cache[orig] = ko
                    else:
                        still_todo.append(orig)
            else:
                still_todo.extend(chunk)

        if still_todo and api_key:
            numbered = "\n".join(f"{idx+1}. {t}" for idx, t in enumerate(still_todo))
            prompt = (
                f"아래 영어 축구 이적 기사 제목 {len(still_todo)}개를 자연스러운 한국어 헤드라인으로 번역해 "
                f"JSON 문자열 배열([\"번역1\", \"번역2\", ...])로만 응답하세요. 개수와 순서를 정확히 맞추세요.\n{numbered}"
            )
            ai_tr, _, _ = call_gemini(api_key, ai_mode, prompt, json_mode=True)
            if isinstance(ai_tr, list) and len(ai_tr) == len(still_todo):
                for orig, ko in zip(still_todo, ai_tr):
                    if isinstance(ko, str) and ko.strip():
                        cache[orig] = ko.strip()
                still_todo = []

        if still_todo:
            with ThreadPoolExecutor(max_workers=3) as ex:
                for orig, ko in zip(still_todo, ex.map(translate_one, still_todo)):
                    if ko and ko != orig:
                        cache[orig] = ko
    return {t: cache.get(t, t) for t in texts}

def detect_journalist(text: str):
    t = text.lower()
    for k, (kr, tier, note) in JOURNALISTS.items():
        if k in t: return {"name": kr, "tier": tier, "note": note}
    return None

def parse_dt(s: str):
    try:
        dt = parsedate_to_datetime(s)
        return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).astimezone(KST)
    except Exception: return datetime(1970, 1, 1, tzinfo=KST)

def hours_ago(dt: datetime) -> float:
    return 999999.0 if dt.year <= 1970 else max(0.0, (datetime.now(KST) - dt).total_seconds() / 3600.0)

def rel_time(dt: datetime) -> str:
    s = int((datetime.now(KST) - dt).total_seconds())
    if dt.year <= 1970: return "시간 미상"
    if s < 0: return "방금 전"
    if s < 3600: return f"{max(1, s//60)}분 전"
    if s < 86400: return f"{s//3600}시간 전"
    return f"{s//86400}일 전"

def extract_fee(t: str) -> str:
    m = re.search(r"([€£$]\s?\d+(?:\.\d+)?\s?(?:m|million|k|bn)?)", t, re.I)
    if m: return m.group(1).strip()
    tl = t.lower()
    if "free transfer" in tl or "free agent" in tl: return "FA (무료)"
    return "임대 (Loan)" if "loan" in tl else "금액 미공개"

def detect_stage(t: str) -> str:
    tl = t.lower()
    if any(k in tl for k in DENY_PHRASES): return "루머 일축"
    if any(k in tl for k in ("here we go", "official", "confirmed", "done deal")): return "확정 / 오피셜"
    if any(k in tl for k in ("medical", "agree deal", "personal terms", "close to signing")): return "협상 임박"
    if any(k in tl for k in ("new deal", "new contract", "contract extension")): return "재계약 논의"
    if any(k in tl for k in ("bid", "offer", "in talks", "asking price", "release clause")): return "오퍼 / 협상"
    return "관심 / 링크"

def fetch_one(src: str, meta: dict, strict: bool):
    items = []
    try:
        r = requests.get(meta["url"], headers=HEADERS, timeout=8)
        r.raise_for_status()
        for e in feedparser.parse(r.content).entries:
            title = e.get("title", "").strip(); tl = title.lower()
            if any(x in tl for x in EXCLUDE_KW): continue
            has_p = any(p in tl for p in STRICT_PHRASES)
            if not (has_p if strict else (has_p or any(k in tl for k in ("sign","deal","bid","loan","target")))): continue
            dt = parse_dt(e.get("published", e.get("updated", "")))
            author, summary = e.get("author", ""), e.get("summary", "")
            journo = detect_journalist(f"{src} {title} {author} {summary}")
            items.append({
                "source": src, "source_note": meta["note"], "journalist": journo,
                "tier": journo["tier"] if journo else meta["tier"],
                "fee": extract_fee(title), "stage": detect_stage(title),
                "clauses": extract_special_clauses(f"{title} {summary}"),
                "title_en": title, "summary_rss": summary,
                "published_kst": dt.strftime("%Y-%m-%d %H:%M KST"),
                "rel_time": rel_time(dt), "hours_ago": hours_ago(dt),
                "dt": dt, "link": e.get("link", ""),
            })
    except Exception: pass
    return items

# ==================== PART 1 끝 (아래 줄에 PART 2 붙여넣기) ====================
# ==================== PART 2 시작 (맨 앞 공백 없이 붙여넣기) ====================
def _logo_b64_uri(club_name: str, glogos: dict) -> str:
    """구글 드라이브(또는 백업) 구단 로고를 PNG Data URI로 변환 (CORS 차단 방지)"""
    if not club_name or club_name in ("없음", "미정", "미상", "FA"):
        return ""
    b = get_logo_by_name(club_name, glogos or {})
    if not b:
        return ""
    return "data:image/png;base64," + base64.b64encode(b).decode()

def _get_thumb_club_options(extra_clubs=None) -> list:
    base = []
    for _, (kr, _, _) in CLUB_DB.items():
        if kr not in base:
            base.append(kr)
    for c in (extra_clubs or []):
        cs = s_str(c).strip()
        if cs and cs not in ("미정", "미상", "없음") and cs not in base:
            base.insert(0, cs)
    return ["없음"] + base

_THUMB_STUDIO_HTML = r"""<!DOCTYPE html><html><head><meta charset="utf-8">
<script src="https://cdn.jsdelivr.net/npm/html2canvas@1.4.1/dist/html2canvas.min.js"></script>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; padding: 6px; background: transparent; font-family: -apple-system, BlinkMacSystemFont, "Pretendard", "Malgun Gothic", sans-serif; color: #f8fafc; }
  .st-shell { display: grid; grid-template-columns: 340px 1fr; gap: 16px; align-items: start; }
  @media (max-width: 960px) { .st-shell { grid-template-columns: 1fr; } }
  .ctrl { background: #0f172a; border: 1px solid #1e293b; border-radius: 14px; padding: 14px; display: flex; flex-direction: column; gap: 10px; }
  .ctrl-row { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  .lbl { font-size: 11px; font-weight: 800; color: #94a3b8; margin-bottom: 3px; display: block; }
  .inp, .sel, .txta { width: 100%; background: #020617; color: #f8fafc; border: 1px solid #334155; border-radius: 8px; padding: 7px 9px; font-size: 12.5px; font-family: inherit; outline: none; }
  .inp:focus, .sel:focus, .txta:focus { border-color: #38bdf8; }
  .txta { resize: vertical; min-height: 54px; line-height: 1.4; }
  .btn-shuf { border: none; border-radius: 9px; padding: 9px 10px; font-size: 12px; font-weight: 900; cursor: pointer; color: #fff; transition: transform 0.12s, filter 0.12s; }
  .btn-shuf:hover { filter: brightness(1.12); transform: translateY(-1px); }
  .sh-single { background: linear-gradient(135deg, #2563eb, #7c3aed); }
  .sh-daily { background: linear-gradient(135deg, #059669, #0284c7); }
  .btn-save { background: linear-gradient(135deg, #10b981, #059669); color: #022c22; border: none; border-radius: 10px; padding: 11px 16px; font-size: 13.5px; font-weight: 900; cursor: pointer; width: 100%; }
  .btn-save:hover { filter: brightness(1.08); }
  .btn-mini { background: #1e293b; color: #cbd5e1; border: 1px solid #334155; border-radius: 7px; padding: 5px 9px; font-size: 11px; font-weight: 700; cursor: pointer; }
  .btn-mini.active { background: #2563eb; color: #fff; border-color: #3b82f6; }
  .stage-box { background: #020617; border: 1px solid #1e293b; border-radius: 16px; padding: 16px; display: flex; flex-direction: column; align-items: center; gap: 12px; }
  .meta-bar { width: 100%; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 6px; font-size: 11.5px; color: #94a3b8; }
  .pill-tag { background: #1e293b; color: #38bdf8; padding: 3px 9px; border-radius: 999px; font-weight: 800; font-size: 11px; }
  .canvas-frame { position: relative; overflow: hidden; border-radius: 14px; box-shadow: 0 20px 50px rgba(0,0,0,0.65); user-select: none; }
  .bg-cv { position: absolute; inset: 0; width: 100%; height: 100%; display: block; z-index: 1; }
  .bg-photo { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; z-index: 2; }
  .bg-scrim { position: absolute; inset: 0; z-index: 3; }
  .fg-layer { position: relative; z-index: 5; width: 100%; height: 100%; display: flex; flex-direction: column; }
  .hl-word { padding: 0 6px; border-radius: 6px; display: inline-block; }
  .logo-glow { object-fit: contain; filter: drop-shadow(0 6px 16px rgba(0,0,0,0.55)); }
  .range-row { display: flex; align-items: center; gap: 8px; font-size: 11.5px; color: #cbd5e1; }
  .range-row input { flex: 1; accent-color: #38bdf8; }
  .status-msg { font-size: 12px; color: #34d399; font-weight: 800; min-height: 18px; }
</style></head><body>
<div class="st-shell">
  <div class="ctrl">
    <div style="display:flex;justify-content:space-between;align-items:center;">
      <span style="font-size:13.5px;font-weight:900;color:#fff;">🎨 V9.0 ULTRA 썸네일 스튜디오</span>
      <div style="display:flex;gap:4px;">
        <button id="r-11" class="btn-mini active" onclick="setRatio('1:1')">블로그 1:1</button>
        <button id="r-169" class="btn-mini" onclick="setRatio('16:9')">카페 16:9</button>
      </div>
    </div>

    <div class="ctrl-row">
      <button class="btn-shuf sh-single" onclick="shuffleMode('single')">🎲 단일 루머·속보 셔플</button>
      <button class="btn-shuf sh-daily" onclick="shuffleMode('daily')">📅 당일 총정리 전용 셔플</button>
    </div>

    <div>
      <label class="lbl">🌈 컬러 테마 (30종)</label>
      <select id="sel-theme" class="sel" onchange="renderAll()"></select>
    </div>
    <div>
      <label class="lbl">🔥 시네마틱 Canvas 배경 (20종)</label>
      <select id="sel-bg" class="sel" onchange="renderAll()"></select>
    </div>
    <div>
      <label class="lbl">📐 레이아웃 구도 (단일 12종 · 당일 총정리 8종)</label>
      <select id="sel-layout" class="sel" onchange="renderAll()"></select>
    </div>

    <div class="ctrl-row">
      <div>
        <label class="lbl">🏷️ 상단 배지</label>
        <input id="inp-badge" class="inp" oninput="renderAll()" />
      </div>
      <div>
        <label class="lbl">📅 날짜 / 서브 태그</label>
        <input id="inp-date" class="inp" oninput="renderAll()" />
      </div>
    </div>

    <div>
      <label class="lbl">✏️ 메인 제목 (단어를 **별표**로 감싸면 형광 강조)</label>
      <textarea id="inp-title" class="txta" oninput="renderAll()"></textarea>
    </div>

    <div class="ctrl-row">
      <div>
        <label class="lbl">💬 하단 요약 / 이적료</label>
        <input id="inp-sub" class="inp" oninput="renderAll()" />
      </div>
      <div>
        <label class="lbl">🔖 워터마크 / 채널명</label>
        <input id="inp-wm" class="inp" oninput="renderAll()" />
      </div>
    </div>

    <div class="range-row">
      <span>배경 강도</span>
      <input id="rng-int" type="range" min="35" max="100" value="88" oninput="renderAll()" />
      <span id="val-int">88%</span>
    </div>
    <div class="range-row">
      <span>필름 그레인</span>
      <input id="rng-grn" type="range" min="0" max="45" value="18" oninput="renderAll()" />
      <span id="val-grn">18%</span>
    </div>

    <div style="display:flex;gap:6px;align-items:center;">
      <label class="btn-mini" style="cursor:pointer;flex:1;text-align:center;">
        📷 배경 사진 업로드(선택)
        <input id="inp-photo" type="file" accept="image/*" style="display:none;" onchange="loadBgPhoto(event)" />
      </label>
      <button class="btn-mini" onclick="clearBgPhoto()">사진 제거</button>
      <button class="btn-mini" onclick="rerollSeed()">✨ 조명·시드 변형</button>
    </div>

    <button class="btn-save" onclick="downloadPng()">📸 2배 고화질 PNG 저장 (저품질 회피 완료)</button>
    <div id="st-msg" class="status-msg"></div>
  </div>

  <div class="stage-box">
    <div class="meta-bar">
      <div><span id="meta-info" class="pill-tag"></span></div>
      <span id="meta-dim">800 × 800 px (2x 출력 1600×1600)</span>
    </div>
    <div id="thumb-stage" class="canvas-frame">
      <canvas id="bg-cv" class="bg-cv"></canvas>
      <img id="bg-photo" class="bg-photo" style="display:none;" />
      <div id="bg-scrim" class="bg-scrim"></div>
      <div id="fg-layer" class="fg-layer"></div>
    </div>
  </div>
</div>

<script>
const INIT = __DATA_JSON__;

const THEMES = [
  { id:'t01', name:'01. 브레이킹 레드 (속보)', bg1:'#1a0308', bg2:'#450a0a', a1:'#ef4444', a2:'#fbbf24', tx:'#ffffff', sub:'#fecaca', light:false },
  { id:'t02', name:'02. 오피셜 골드 (확정)', bg1:'#09090b', bg2:'#271c05', a1:'#f59e0b', a2:'#fde68a', tx:'#ffffff', sub:'#fde68a', light:false },
  { id:'t03', name:'03. UCL 미드나잇 블루', bg1:'#03071e', bg2:'#0c2461', a1:'#38bdf8', a2:'#818cf8', tx:'#ffffff', sub:'#bae6fd', light:false },
  { id:'t04', name:'04. 스타디움 에메랄드', bg1:'#021a12', bg2:'#064e3b', a1:'#10b981', a2:'#a7f3d0', tx:'#ffffff', sub:'#d1fae5', light:false },
  { id:'t05', name:'05. 매거진 클린 화이트', bg1:'#f8fafc', bg2:'#e2e8f0', a1:'#0f172a', a2:'#2563eb', tx:'#0f172a', sub:'#475569', light:true },
  { id:'t06', name:'06. EPL 로열 퍼플', bg1:'#140529', bg2:'#3b0764', a1:'#d946ef', a2:'#38bdf8', tx:'#ffffff', sub:'#f0abfc', light:false },
  { id:'t07', name:'07. 아스널 캐논 크림슨', bg1:'#1f0407', bg2:'#6b0f1a', a1:'#ff3b30', a2:'#facc15', tx:'#ffffff', sub:'#fecdd3', light:false },
  { id:'t08', name:'08. 맨시티 스카이 블루', bg1:'#041526', bg2:'#0c4a6e', a1:'#6cabdd', a2:'#ffffff', tx:'#ffffff', sub:'#e0f2fe', light:false },
  { id:'t09', name:'09. 레알마드리드 화이트골드', bg1:'#fcfbf7', bg2:'#ebe6d9', a1:'#b48a2c', a2:'#1e3a8a', tx:'#111827', sub:'#4b5563', light:true },
  { id:'t10', name:'10. 바르셀로나 블라우그라나', bg1:'#0b1033', bg2:'#520923', a1:'#edbb00', a2:'#db0030', tx:'#ffffff', sub:'#fde68a', light:false },
  { id:'t11', name:'11. 도르트문트 옐로우블랙', bg1:'#09090b', bg2:'#1c1917', a1:'#facc15', a2:'#ffffff', tx:'#ffffff', sub:'#fef08a', light:false },
  { id:'t12', name:'12. 리버풀 안필드 레드', bg1:'#1c0306', bg2:'#7f1d1d', a1:'#f87171', a2:'#34d399', tx:'#ffffff', sub:'#fee2e2', light:false },
  { id:'t13', name:'13. 토트넘 릴리화이트 네이비', bg1:'#f8fafc', bg2:'#dbeafe', a1:'#132257', a2:'#0ea5e9', tx:'#0f172a', sub:'#334155', light:true },
  { id:'t14', name:'14. 첼시 로열 블루', bg1:'#020b26', bg2:'#0a2c7a', a1:'#3b82f6', a2:'#fbbf24', tx:'#ffffff', sub:'#bfdbfe', light:false },
  { id:'t15', name:'15. 세리에A 아주리 네온', bg1:'#031026', bg2:'#0e3c78', a1:'#00d2ff', a2:'#34d399', tx:'#ffffff', sub:'#cffafe', light:false },
  { id:'t16', name:'16. 분데스리가 퓨어 레드', bg1:'#140507', bg2:'#4c0519', a1:'#e11d48', a2:'#f8fafc', tx:'#ffffff', sub:'#ffe4e6', light:false },
  { id:'t17', name:'17. 네온 사이버 시안', bg1:'#020617', bg2:'#083344', a1:'#06b6d4', a2:'#f43f5e', tx:'#ffffff', sub:'#a5f3fc', light:false },
  { id:'t18', name:'18. 옵시디언 모노크롬', bg1:'#09090b', bg2:'#27272a', a1:'#ffffff', a2:'#a1a1aa', tx:'#ffffff', sub:'#d4d4d8', light:false },
  { id:'t19', name:'19. 선셋 오렌지 버닝', bg1:'#1f0a02', bg2:'#7c2d12', a1:'#fb923c', a2:'#fde047', tx:'#ffffff', sub:'#ffedd5', light:false },
  { id:'t20', name:'20. 라리가 코랄 펄스', bg1:'#1a0612', bg2:'#5b0d2c', a1:'#ff4b44', a2:'#fb923c', tx:'#ffffff', sub:'#fecdd3', light:false },
  { id:'t21', name:'21. 리그1 일렉트릭 라임', bg1:'#051412', bg2:'#0e382e', a1:'#a3e635', a2:'#38bdf8', tx:'#ffffff', sub:'#ecfccb', light:false },
  { id:'t22', name:'22. 인테르 네라주리', bg1:'#020617', bg2:'#0f2366', a1:'#2563eb', a2:'#f59e0b', tx:'#ffffff', sub:'#bfdbfe', light:false },
  { id:'t23', name:'23. AC밀란 로소네리', bg1:'#0c0406', bg2:'#570914', a1:'#dc2626', a2:'#f8fafc', tx:'#ffffff', sub:'#fecaca', light:false },
  { id:'t24', name:'24. PSG 파리지앵 시크', bg1:'#060c21', bg2:'#1e1b4b', a1:'#ef4444', a2:'#38bdf8', tx:'#ffffff', sub:'#e0e7ff', light:false },
  { id:'t25', name:'25. 크림 에디토리얼 매거진', bg1:'#faf6ef', bg2:'#ebe1d1', a1:'#dc2626', a2:'#1e293b', tx:'#1c1917', sub:'#57534e', light:true },
  { id:'t26', name:'26. 민트 프레시 데일리', bg1:'#ecfdf5', bg2:'#d1fae5', a1:'#059669', a2:'#0f172a', tx:'#064e3b', sub:'#047857', light:true },
  { id:'t27', name:'27. 딥 포레스트 골드', bg1:'#03140e', bg2:'#0f3d2e', a1:'#eab308', a2:'#34d399', tx:'#ffffff', sub:'#fef08a', light:false },
  { id:'t28', name:'28. 아틀레틱 그라파이트', bg1:'#111827', bg2:'#1f2937', a1:'#38bdf8', a2:'#f472b6', tx:'#ffffff', sub:'#cbd5e1', light:false },
  { id:'t29', name:'29. 빅매치 마젠타 임팩트', bg1:'#17041c', bg2:'#4a044e', a1:'#f43f5e', a2:'#fbbf24', tx:'#ffffff', sub:'#fbcfe8', light:false },
  { id:'t30', name:'30. 스틸 아이스 화이트', bg1:'#f1f5f9', bg2:'#cbd5e1', a1:'#e11d48', a2:'#0f172a', tx:'#0f172a', sub:'#334155', light:true },
];

const BGS = [
  { id:'c01', name:'01. 야간 스타디움 볼류메트릭 투광기' },
  { id:'c02', name:'02. 리디드 글래스(Fluted Glass) 굴절' },
  { id:'c03', name:'03. 울트라스 홍염 스모크 & 불티' },
  { id:'c04', name:'04. 아나모픽 시네마 렌즈 플레어' },
  { id:'c05', name:'05. UCL 크리스탈 프리즘 파편' },
  { id:'c06', name:'06. 3D 스타디움 선수 입장 터널' },
  { id:'c07', name:'07. 나이트 매치 폭우 & 네온 보케' },
  { id:'c08', name:'08. 리퀴드 메탈릭 실크 웨이브' },
  { id:'c09', name:'09. 3D 곡면 골망 매크로 조명' },
  { id:'c10', name:'10. 프로 유니폼 니트 메쉬 매크로' },
  { id:'c11', name:'11. Opta 전술 히트맵 등고선' },
  { id:'c12', name:'12. 고속 에어로 스피드 라이트' },
  { id:'c13', name:'13. 매거진 하프톤 & 포스터 텍스처' },
  { id:'c14', name:'14. 옵시디언 로우폴리 크리스탈' },
  { id:'c15', name:'15. 챔스 딥 스페이스 성운 & 보케' },
  { id:'c16', name:'16. 브로드캐스트 HUD 스캔 글리치' },
  { id:'c17', name:'17. 탑뷰 야간 피치 잔디 & 서클' },
  { id:'c18', name:'18. 스포츠 임팩트 방사형 광선' },
  { id:'c19', name:'19. 미드나잇 듀오톤 오로라 안개' },
  { id:'c20', name:'20. 럭셔리 브러시드 메탈 & 골드 파티클' },
];

const LAYOUTS = [
  { id:'s01', mode:'single', name:'[단일 01] 시네마틱 센터 매치업' },
  { id:'s02', mode:'single', name:'[단일 02] 433 매거진 표지' },
  { id:'s03', mode:'single', name:'[단일 03] 방송국 브레이킹 속보 바' },
  { id:'s04', mode:'single', name:'[단일 04] 빅딜 이적 경로 VS 카드' },
  { id:'s05', mode:'single', name:'[단일 05] 오피셜 럭셔리 이중 프레임' },
  { id:'s06', mode:'single', name:'[단일 06] 스카우팅 HUD 스탯 사이드' },
  { id:'s07', mode:'single', name:'[단일 07] 좌측 굵은 네온 액센트 바' },
  { id:'s08', mode:'single', name:'[단일 08] 글래스모피즘 플로팅 카드' },
  { id:'s09', mode:'single', name:'[단일 09] 스카우팅 타깃 레이더 HUD' },
  { id:'s10', mode:'single', name:'[단일 10] 매치데이 티켓 스텁' },
  { id:'s11', mode:'single', name:'[단일 11] 스카이 스포츠 상단 배너' },
  { id:'s12', mode:'single', name:'[단일 12] 미니멀 누아르 대형 워터마크' },
  { id:'d01', mode:'daily',  name:'[당일총정리 01] 데일리 핵심 리스트 카드' },
  { id:'d02', mode:'daily',  name:'[당일총정리 02] 대형 캘린더 데이트 포스터' },
  { id:'d03', mode:'daily',  name:'[당일총정리 03] 이적시장 조간 매거진' },
  { id:'d04', mode:'daily',  name:'[당일총정리 04] 투데이 브리핑 방송 보드' },
  { id:'d05', mode:'daily',  name:'[당일총정리 05] 오늘의 빅딜 TOP 3 랭킹' },
  { id:'d06', mode:'daily',  name:'[당일총정리 06] 글래스 데일리 다이제스트' },
  { id:'d07', mode:'daily',  name:'[당일총정리 07] 트랜스퍼 레이더 분할판' },
  { id:'d08', mode:'daily',  name:'[당일총정리 08] 시네마틱 데일리 커버 티커' },
];

let ratio = INIT.ratio || '1:1';
let seed = Math.floor(Math.random() * 99999) + 1;
let uploadedPhotoUrl = '';

function rng() {
  seed = (seed * 1664525 + 1013904223) % 4294967296;
  return seed / 4294967296;
}
function hexRgb(hex) {
  const h = (hex || '#38bdf8').replace('#','');
  const n = parseInt(h.length===3 ? h.split('').map(c=>c+c).join('') : h, 16);
  return [(n>>16)&255, (n>>8)&255, n&255];
}
function rgba(hex, a) {
  const [r,g,b] = hexRgb(hex);
  return `rgba(${r},${g},${b},${a})`;
}
function esc(s) {
  return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
function fmtTitle(raw, t) {
  const safe = esc(raw).replace(/\n/g, '<br>');
  const hlBg = t.light ? rgba(t.a1, 0.14) : rgba(t.a1, 0.28);
  const hlCol = t.light ? t.a1 : (t.a2 || t.a1);
  return safe.replace(/\*\*([^*]+)\*\*/g, `<span class="hl-word" style="color:${hlCol};background:${hlBg};border-bottom:3px solid ${t.a1};">$1</span>`);
}

function populateSelects() {
  const st = document.getElementById('sel-theme');
  THEMES.forEach(x => { const o = document.createElement('option'); o.value = x.id; o.textContent = x.name; st.appendChild(o); });
  const sb = document.getElementById('sel-bg');
  BGS.forEach(x => { const o = document.createElement('option'); o.value = x.id; o.textContent = x.name; sb.appendChild(o); });
  const sl = document.getElementById('sel-layout');
  LAYOUTS.forEach(x => { const o = document.createElement('option'); o.value = x.id; o.textContent = x.name; sl.appendChild(o); });

  st.value = INIT.theme || 't03';
  sb.value = INIT.bg || 'c01';
  sl.value = INIT.layout || (INIT.mode === 'daily' ? 'd01' : 's01');
  document.getElementById('inp-badge').value = INIT.badge || '';
  document.getElementById('inp-date').value = INIT.date_label || '';
  document.getElementById('inp-title').value = INIT.title || '';
  document.getElementById('inp-sub').value = INIT.subtitle || '';
  document.getElementById('inp-wm').value = INIT.watermark || 'TRANSFER INSIGHT';
  setRatio(ratio, false);
}

function setRatio(r, doRender = true) {
  ratio = r;
  document.getElementById('r-11').classList.toggle('active', r === '1:1');
  document.getElementById('r-169').classList.toggle('active', r === '16:9');
  document.getElementById('meta-dim').textContent = r === '1:1' ? '640 × 640 미리보기 (2x 저장 1280×1280)' : '720 × 405 미리보기 (2x 저장 1440×810)';
  if (doRender) renderAll();
}

function shuffleMode(mode) {
  seed = Math.floor(Math.random() * 999999) + 1;
  const t = THEMES[Math.floor(Math.random() * THEMES.length)];
  const b = BGS[Math.floor(Math.random() * BGS.length)];
  const pool = LAYOUTS.filter(l => l.mode === mode);
  const l = pool[Math.floor(Math.random() * pool.length)];
  document.getElementById('sel-theme').value = t.id;
  document.getElementById('sel-bg').value = b.id;
  document.getElementById('sel-layout').value = l.id;
  if (mode === 'daily' && INIT.daily_title) {
    document.getElementById('inp-badge').value = INIT.daily_badge || 'DAILY TRANSFER DIGEST';
    document.getElementById('inp-title').value = INIT.daily_title;
    document.getElementById('inp-sub').value = INIT.daily_subtitle || '';
  } else if (mode === 'single' && INIT.single_title) {
    document.getElementById('inp-badge').value = INIT.single_badge || 'BREAKING NEWS';
    document.getElementById('inp-title').value = INIT.single_title;
    document.getElementById('inp-sub').value = INIT.single_subtitle || '';
  }
  renderAll();
}

function rerollSeed() {
  seed = Math.floor(Math.random() * 999999) + 1;
  renderAll();
}

function loadBgPhoto(ev) {
  const f = ev.target.files && ev.target.files[0];
  if (!f) return;
  const rd = new FileReader();
  rd.onload = () => {
    uploadedPhotoUrl = rd.result;
    renderAll();
  };
  rd.readAsDataURL(f);
}

function clearBgPhoto() {
  uploadedPhotoUrl = '';
  const inp = document.getElementById('inp-photo');
  if (inp) inp.value = '';
  renderAll();
}

function drawCinematicCanvas(cv, W, H, bgId, t, inten, grn) {
  const dpr = 2;
  cv.width = W * dpr; cv.height = H * dpr;
  const ctx = cv.getContext('2d');
  ctx.scale(dpr, dpr);
  const savedSeed = seed;
  const r1 = rng(), r2 = rng(), r3 = rng();

  // Base angled gradient
  const ang = (r1 * 0.8 + 0.1) * Math.PI;
  const gBase = ctx.createLinearGradient(0, 0, Math.cos(ang)*W + W*0.5, Math.sin(ang)*H + H*0.5);
  gBase.addColorStop(0, t.bg1);
  gBase.addColorStop(1, t.bg2);
  ctx.fillStyle = gBase;
  ctx.fillRect(0, 0, W, H);

  const alphaBoost = inten * (t.light ? 0.65 : 1.0);
  const compOp = t.light ? 'multiply' : 'screen';

  ctx.save();
  if (bgId === 'c01') {
    // Volumetric Stadium Floodlights
    ctx.globalCompositeOperation = compOp;
    const origins = [[W*(0.12+r1*0.12), -20], [W*(0.88-r2*0.12), -20], [W*0.5, -30]];
    origins.forEach(([ox, oy], idx) => {
      for (let i = 0; i < 4; i++) {
        const spread = (i - 1.5) * 0.24 + (idx - 1) * 0.2;
        const tx = ox + Math.sin(spread) * H * 1.4;
        const bw = W * (0.14 + i * 0.05);
        const gr = ctx.createLinearGradient(ox, oy, tx, H);
        gr.addColorStop(0, rgba(idx%2===0 ? t.a1 : t.a2, 0.34 * alphaBoost));
        gr.addColorStop(0.55, rgba(t.a1, 0.09 * alphaBoost));
        gr.addColorStop(1, rgba(t.a1, 0));
        ctx.fillStyle = gr;
        ctx.beginPath(); ctx.moveTo(ox, oy); ctx.lineTo(tx - bw, H); ctx.lineTo(tx + bw, H); ctx.closePath(); ctx.fill();
      }
      const orb = ctx.createRadialGradient(ox, 10, 2, ox, 10, W*0.26);
      orb.addColorStop(0, rgba('#ffffff', 0.55 * alphaBoost));
      orb.addColorStop(0.3, rgba(t.a1, 0.28 * alphaBoost));
      orb.addColorStop(1, rgba(t.a1, 0));
      ctx.fillStyle = orb; ctx.fillRect(0,0,W,H);
    });
  } else if (bgId === 'c02') {
    // Fluted / Reeded Glass Refraction
    const strips = 26;
    const sw = W / strips;
    for (let k = 0; k < 3; k++) {
      const gx = W*(0.2 + k*0.3 + (r1-0.5)*0.15), gy = H*(0.3 + (k%2)*0.35);
      const rg = ctx.createRadialGradient(gx, gy, 10, gx, gy, W*0.48);
      rg.addColorStop(0, rgba(k%2===0?t.a1:t.a2, 0.55*alphaBoost));
      rg.addColorStop(1, rgba(t.a1, 0));
      ctx.fillStyle = rg; ctx.fillRect(0,0,W,H);
    }
    for (let i = 0; i < strips; i++) {
      const x = i * sw;
      const g = ctx.createLinearGradient(x, 0, x + sw, 0);
      g.addColorStop(0, rgba('#ffffff', 0.14 * alphaBoost));
      g.addColorStop(0.35, rgba('#000000', 0.18 * alphaBoost));
      g.addColorStop(0.75, rgba(t.a2, 0.10 * alphaBoost));
      g.addColorStop(1, rgba('#ffffff', 0.04));
      ctx.fillStyle = g; ctx.fillRect(x, 0, sw, H);
    }
  } else if (bgId === 'c03') {
    // Ultras Flare Smoke & Embers
    ctx.globalCompositeOperation = compOp;
    for (let i = 0; i < 16; i++) {
      const cx = rng()*W, cy = H*0.45 + rng()*H*0.65, rad = W*(0.18 + rng()*0.25);
      const sg = ctx.createRadialGradient(cx, cy, 5, cx, cy, rad);
      sg.addColorStop(0, rgba(i%3===0?t.a2:t.a1, 0.22*alphaBoost));
      sg.addColorStop(1, rgba(t.a1, 0));
      ctx.fillStyle = sg; ctx.beginPath(); ctx.arc(cx, cy, rad, 0, Math.PI*2); ctx.fill();
    }
    for (let i = 0; i < 65; i++) {
      const ex = rng()*W, ey = rng()*H, er = 1 + rng()*3.2;
      ctx.fillStyle = rgba(i%2===0?t.a2:'#ffffff', (0.35 + rng()*0.6)*alphaBoost);
      ctx.beginPath(); ctx.arc(ex, ey, er, 0, Math.PI*2); ctx.fill();
    }
  } else if (bgId === 'c04') {
    // Anamorphic Cinema Lens Flare
    ctx.globalCompositeOperation = compOp;
    const fx = W*(0.2 + r1*0.6), fy = H*(0.25 + r2*0.45);
    const bar = ctx.createLinearGradient(0, fy, W, fy);
    bar.addColorStop(0, rgba(t.a1, 0));
    bar.addColorStop(0.5, rgba(t.a1, 0.85*alphaBoost));
    bar.addColorStop(1, rgba(t.a1, 0));
    ctx.fillStyle = bar; ctx.fillRect(0, fy-3, W, 6);
    const glow = ctx.createRadialGradient(fx, fy, 2, fx, fy, W*0.42);
    glow.addColorStop(0, rgba('#ffffff', 0.8*alphaBoost));
    glow.addColorStop(0.2, rgba(t.a1, 0.45*alphaBoost));
    glow.addColorStop(0.6, rgba(t.a2, 0.14*alphaBoost));
    glow.addColorStop(1, rgba(t.a1, 0));
    ctx.fillStyle = glow; ctx.fillRect(0,0,W,H);
    for (let i = 0; i < 6; i++) {
      const lx = fx + (W/2 - fx) * (i * 0.42 - 0.6), ly = fy + (H/2 - fy) * (i * 0.42 - 0.6);
      const lr = 14 + i * 16;
      ctx.strokeStyle = rgba(i%2===0?t.a2:t.a1, 0.24*alphaBoost); ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(lx, ly, lr, 0, Math.PI*2); ctx.stroke();
    }
  } else if (bgId === 'c05') {
    // UCL Crystal Prism Shards
    ctx.globalCompositeOperation = compOp;
    for (let i = 0; i < 24; i++) {
      const px = rng()*W, py = rng()*H, sz = 40 + rng()*150;
      const g = ctx.createLinearGradient(px-sz, py-sz, px+sz, py+sz);
      g.addColorStop(0, rgba(i%2===0?t.a1:t.a2, 0.28*alphaBoost));
      g.addColorStop(1, rgba(t.bg2, 0.02));
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.moveTo(px, py - sz*0.7);
      ctx.lineTo(px + sz*0.8, py + sz*0.1);
      ctx.lineTo(px - sz*0.2, py + sz*0.7);
      ctx.closePath(); ctx.fill();
      ctx.strokeStyle = rgba('#ffffff', 0.16*alphaBoost); ctx.lineWidth = 1; ctx.stroke();
    }
  } else if (bgId === 'c06') {
    // 3D Player Tunnel Perspective
    const vx = W*(0.45 + r1*0.1), vy = H*(0.42 + r2*0.1);
    const cg = ctx.createRadialGradient(vx, vy, 8, vx, vy, W*0.55);
    cg.addColorStop(0, rgba(t.a1, 0.55*alphaBoost));
    cg.addColorStop(1, rgba(t.a1, 0));
    ctx.fillStyle = cg; ctx.fillRect(0,0,W,H);
    for (let i = 1; i <= 10; i++) {
      const k = Math.pow(i/10, 1.55);
      const rw = W * k * 1.15, rh = H * k * 1.15;
      ctx.strokeStyle = rgba(i%2===0?t.a1:t.a2, (0.12 + k*0.35)*alphaBoost);
      ctx.lineWidth = 1.5 + k*2.5;
      ctx.strokeRect(vx - rw/2, vy - rh/2, rw, rh);
    }
    ctx.strokeStyle = rgba(t.a2, 0.2*alphaBoost); ctx.lineWidth = 1.5;
    [[0,0],[W,0],[0,H],[W,H]].forEach(([cx,cy])=>{ ctx.beginPath(); ctx.moveTo(vx,vy); ctx.lineTo(cx,cy); ctx.stroke(); });
  } else if (bgId === 'c07') {
    // Night Rain & Neon Bokeh
    ctx.globalCompositeOperation = compOp;
    for (let i = 0; i < 22; i++) {
      const bx = rng()*W, by = rng()*H, br = 12 + rng()*42;
      const bg = ctx.createRadialGradient(bx, by, 2, bx, by, br);
      bg.addColorStop(0, rgba(i%2===0?t.a1:t.a2, 0.25*alphaBoost));
      bg.addColorStop(0.75, rgba(t.a1, 0.08*alphaBoost));
      bg.addColorStop(1, rgba(t.a1, 0));
      ctx.fillStyle = bg; ctx.beginPath(); ctx.arc(bx, by, br, 0, Math.PI*2); ctx.fill();
    }
    ctx.strokeStyle = rgba('#e2e8f0', 0.26*alphaBoost); ctx.lineWidth = 1.1;
    for (let i = 0; i < 110; i++) {
      const rx = rng()*W, ry = rng()*H, rl = 18 + rng()*44;
      ctx.beginPath(); ctx.moveTo(rx, ry); ctx.lineTo(rx - rl*0.28, ry + rl); ctx.stroke();
    }
  } else if (bgId === 'c08') {
    // Liquid Metallic Silk Waves
    ctx.globalCompositeOperation = compOp;
    for (let w = 0; w < 9; w++) {
      const y0 = H*(0.15 + w*0.09);
      const gr = ctx.createLinearGradient(0, y0-60, W, y0+60);
      gr.addColorStop(0, rgba(t.a1, 0.04));
      gr.addColorStop(0.5, rgba(w%2===0?t.a1:t.a2, 0.34*alphaBoost));
      gr.addColorStop(1, rgba(t.a2, 0.04));
      ctx.fillStyle = gr;
      ctx.beginPath();
      ctx.moveTo(0, y0);
      ctx.bezierCurveTo(W*0.3, y0 - 90*Math.sin(w+r1*4), W*0.7, y0 + 90*Math.cos(w+r2*4), W, y0 - 20);
      ctx.lineTo(W, y0 + 48);
      ctx.bezierCurveTo(W*0.7, y0 + 130*Math.cos(w+r2*4), W*0.3, y0 - 40*Math.sin(w+r1*4), 0, y0 + 48);
      ctx.closePath(); ctx.fill();
    }
  } else if (bgId === 'c09') {
    // 3D Curved Goal Net Macro
    const rg = ctx.createRadialGradient(W*0.75, H*0.25, 10, W*0.75, H*0.25, W*0.65);
    rg.addColorStop(0, rgba(t.a1, 0.42*alphaBoost)); rg.addColorStop(1, rgba(t.a1, 0));
    ctx.fillStyle = rg; ctx.fillRect(0,0,W,H);
    ctx.strokeStyle = rgba(t.light ? '#0f172a' : '#ffffff', 0.2*alphaBoost); ctx.lineWidth = 1.4;
    for (let x = -H; x < W + H; x += 34) {
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.quadraticCurveTo(x + 90, H*0.5, x + 220, H); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(x + 220, 0); ctx.quadraticCurveTo(x + 110, H*0.5, x - 40, H); ctx.stroke();
    }
  } else if (bgId === 'c10') {
    // Pro Jersey Knit Mesh Macro
    const rg = ctx.createRadialGradient(W*0.3, H*0.3, 10, W*0.5, H*0.5, W*0.75);
    rg.addColorStop(0, rgba(t.a1, 0.35*alphaBoost)); rg.addColorStop(1, rgba(t.a2, 0.05));
    ctx.fillStyle = rg; ctx.fillRect(0,0,W,H);
    for (let y = 0; y < H; y += 10) {
      for (let x = (y%20===0?0:6); x < W; x += 12) {
        ctx.fillStyle = rgba(t.light ? '#0f172a' : '#ffffff', 0.11*alphaBoost);
        ctx.beginPath(); ctx.ellipse(x, y, 2.2, 3.6, 0, 0, Math.PI*2); ctx.fill();
      }
    }
  } else if (bgId === 'c11') {
    // Opta Tactical Heatmap Contours
    const hx = W*(0.28 + r1*0.44), hy = H*(0.3 + r2*0.4);
    const hg = ctx.createRadialGradient(hx, hy, 5, hx, hy, W*0.5);
    hg.addColorStop(0, rgba(t.a1, 0.55*alphaBoost));
    hg.addColorStop(0.5, rgba(t.a2, 0.22*alphaBoost));
    hg.addColorStop(1, rgba(t.a1, 0));
    ctx.fillStyle = hg; ctx.fillRect(0,0,W,H);
    for (let r = 28; r < W*0.75; r += 30) {
      ctx.strokeStyle = rgba(r%60===28 ? t.a1 : t.a2, 0.26*alphaBoost); ctx.lineWidth = 1.6;
      ctx.beginPath();
      for (let a = 0; a <= Math.PI*2 + 0.1; a += 0.15) {
        const wob = 1 + 0.14*Math.sin(a*3 + r*0.03) + 0.08*Math.cos(a*5 - r1*6);
        const px = hx + Math.cos(a)*r*wob*1.15, py = hy + Math.sin(a)*r*wob*0.85;
        if (a === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.closePath(); ctx.stroke();
    }
  } else if (bgId === 'c12') {
    // High-Speed Aero Light Trails
    ctx.globalCompositeOperation = compOp;
    for (let i = 0; i < 36; i++) {
      const y = rng()*H, len = 120 + rng()*380, x = rng()*W - 80, h = 1.5 + rng()*5;
      const lg = ctx.createLinearGradient(x, y, x+len, y-len*0.25);
      lg.addColorStop(0, rgba(t.a1, 0));
      lg.addColorStop(0.5, rgba(i%2===0?t.a1:t.a2, 0.45*alphaBoost));
      lg.addColorStop(1, rgba('#ffffff', 0));
      ctx.strokeStyle = lg; ctx.lineWidth = h;
      ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + len, y - len*0.25); ctx.stroke();
    }
  } else if (bgId === 'c13') {
    // Magazine Halftone & Torn Poster
    for (let y = 0; y < H; y += 16) {
      for (let x = 0; x < W; x += 16) {
        const dist = Math.hypot(x - W*0.8, y - H*0.2) / (W*0.95);
        const rad = Math.max(0.5, (1 - dist) * 5.8);
        ctx.fillStyle = rgba(t.a1, 0.32 * alphaBoost);
        ctx.beginPath(); ctx.arc(x, y, rad, 0, Math.PI*2); ctx.fill();
      }
    }
    ctx.fillStyle = rgba(t.a2, 0.16*alphaBoost);
    ctx.beginPath(); ctx.moveTo(0, H*0.72);
    for (let x = 0; x <= W; x += 28) ctx.lineTo(x, H*0.72 + (rng()-0.5)*22);
    ctx.lineTo(W, H); ctx.lineTo(0, H); ctx.closePath(); ctx.fill();
  } else if (bgId === 'c14') {
    // Obsidian Low-Poly Crystal Facets
    const cols = 6, rows = 5;
    const pts = [];
    for (let j = 0; j <= rows; j++) {
      const row = [];
      for (let i = 0; i <= cols; i++) {
        const jx = (i===0||i===cols)?0:(rng()-0.5)*(W/cols)*0.65;
        const jy = (j===0||j===rows)?0:(rng()-0.5)*(H/rows)*0.65;
        row.push([i*(W/cols)+jx, j*(H/rows)+jy]);
      }
      pts.push(row);
    }
    for (let j = 0; j < rows; j++) {
      for (let i = 0; i < cols; i++) {
        const p1=pts[j][i], p2=pts[j][i+1], p3=pts[j+1][i+1], p4=pts[j+1][i];
        [[p1,p2,p3],[p1,p3,p4]].forEach((tri, k) => {
          const sh = (rng()*0.22 + (k*0.05)) * alphaBoost;
          ctx.fillStyle = rng()>0.5 ? rgba(t.a1, sh) : rgba(t.a2, sh*0.7);
          ctx.beginPath(); ctx.moveTo(tri[0][0],tri[0][1]); ctx.lineTo(tri[1][0],tri[1][1]); ctx.lineTo(tri[2][0],tri[2][1]); ctx.closePath();
          ctx.fill();
          ctx.strokeStyle = rgba('#ffffff', 0.08*alphaBoost); ctx.lineWidth = 0.8; ctx.stroke();
        });
      }
    }
  } else if (bgId === 'c15') {
    // UCL Deep Space Nebula & Bokeh
    ctx.globalCompositeOperation = compOp;
    for (let i = 0; i < 6; i++) {
      const nx = rng()*W, ny = rng()*H, nr = W*(0.28 + rng()*0.3);
      const ng = ctx.createRadialGradient(nx, ny, 4, nx, ny, nr);
      ng.addColorStop(0, rgba(i%2===0?t.a1:t.a2, 0.36*alphaBoost)); ng.addColorStop(1, rgba(t.a1, 0));
      ctx.fillStyle = ng; ctx.fillRect(0,0,W,H);
    }
    for (let i = 0; i < 95; i++) {
      const sx = rng()*W, sy = rng()*H, sr = 0.7 + rng()*2.2;
      ctx.fillStyle = rgba('#ffffff', (0.25 + rng()*0.7)*alphaBoost);
      ctx.beginPath(); ctx.arc(sx, sy, sr, 0, Math.PI*2); ctx.fill();
    }
  } else if (bgId === 'c16') {
    // Broadcast HUD Scanlines & Glitch Blocks
    for (let y = 0; y < H; y += 5) {
      ctx.fillStyle = rgba(t.light ? '#000000' : '#ffffff', 0.045*alphaBoost);
      ctx.fillRect(0, y, W, 1.5);
    }
    for (let i = 0; i < 18; i++) {
      const gx = rng()*W, gy = rng()*H, gw = 40 + rng()*210, gh = 3 + rng()*14;
      ctx.fillStyle = rgba(i%2===0?t.a1:t.a2, 0.24*alphaBoost);
      ctx.fillRect(gx, gy, gw, gh);
    }
  } else if (bgId === 'c17') {
    // Top-View Night Pitch Stripes & Center Circle
    const bands = 10;
    for (let i = 0; i < bands; i++) {
      if (i%2===0) { ctx.fillStyle = rgba(t.a1, 0.07*alphaBoost); ctx.fillRect(i*(W/bands), 0, W/bands, H); }
    }
    const mg = ctx.createRadialGradient(W*0.5, H*0.5, 20, W*0.5, H*0.5, W*0.58);
    mg.addColorStop(0, rgba(t.a1, 0.28*alphaBoost)); mg.addColorStop(1, rgba(t.bg1, 0));
    ctx.fillStyle = mg; ctx.fillRect(0,0,W,H);
    ctx.strokeStyle = rgba(t.light ? '#0f172a' : '#ffffff', 0.2*alphaBoost); ctx.lineWidth = 2.2;
    ctx.strokeRect(26, 26, W-52, H-52);
    ctx.beginPath(); ctx.moveTo(W/2, 26); ctx.lineTo(W/2, H-26); ctx.stroke();
    ctx.beginPath(); ctx.arc(W/2, H/2, Math.min(W,H)*0.2, 0, Math.PI*2); ctx.stroke();
    ctx.strokeRect(26, H*0.26, W*0.16, H*0.48);
    ctx.strokeRect(W-26-W*0.16, H*0.26, W*0.16, H*0.48);
  } else if (bgId === 'c18') {
    // Sports Impact Radial Speedburst
    ctx.globalCompositeOperation = compOp;
    const cx = W*(0.5 + (r1-0.5)*0.2), cy = H*(0.5 + (r2-0.5)*0.2);
    for (let i = 0; i < 42; i++) {
      const a = (i / 42) * Math.PI * 2 + r3;
      const da = 0.015 + rng()*0.035;
      const rg = ctx.createRadialGradient(cx, cy, 40, cx, cy, Math.max(W,H));
      rg.addColorStop(0, rgba(t.a1, 0));
      rg.addColorStop(0.55, rgba(i%2===0?t.a1:t.a2, 0.25*alphaBoost));
      rg.addColorStop(1, rgba(t.a1, 0.04));
      ctx.fillStyle = rg;
      ctx.beginPath(); ctx.moveTo(cx, cy);
      ctx.arc(cx, cy, Math.max(W,H)*1.2, a, a + da);
      ctx.closePath(); ctx.fill();
    }
  } else if (bgId === 'c19') {
    // Midnight Duotone Aurora Mist
    ctx.globalCompositeOperation = compOp;
    for (let i = 0; i < 5; i++) {
      const ax = W*(0.15 + i*0.18), ay = H*(0.2 + (i%2)*0.45);
      const ag = ctx.createRadialGradient(ax, ay, 10, ax, ay, W*0.52);
      ag.addColorStop(0, rgba(i%2===0?t.a1:t.a2, 0.42*alphaBoost));
      ag.addColorStop(0.6, rgba(t.a2, 0.1*alphaBoost));
      ag.addColorStop(1, rgba(t.a1, 0));
      ctx.fillStyle = ag; ctx.fillRect(0,0,W,H);
    }
  } else {
    // c20: Luxury Brushed Metal & Gold Leaf Particles
    for (let y = 0; y < H; y += 2) {
      ctx.fillStyle = rgba(y%4===0 ? t.a1 : '#ffffff', (0.02 + rng()*0.045)*alphaBoost);
      ctx.fillRect(0, y, W, 1.2);
    }
    const sheen = ctx.createLinearGradient(0, 0, W, H);
    sheen.addColorStop(0, rgba(t.a1, 0));
    sheen.addColorStop(0.45, rgba(t.a2, 0.28*alphaBoost));
    sheen.addColorStop(0.55, rgba('#ffffff', 0.18*alphaBoost));
    sheen.addColorStop(1, rgba(t.a1, 0));
    ctx.fillStyle = sheen; ctx.fillRect(0,0,W,H);
    for (let i = 0; i < 48; i++) {
      ctx.fillStyle = rgba(i%2===0?t.a1:t.a2, (0.3+rng()*0.55)*alphaBoost);
      ctx.save(); ctx.translate(rng()*W, rng()*H); ctx.rotate(rng()*Math.PI);
      ctx.fillRect(-3, -2, 6 + rng()*6, 3 + rng()*4); ctx.restore();
    }
  }
  ctx.restore();

  // Subtle Film Grain (unique pixel hash per render for anti-duplicate)
  if (grn > 0.01) {
    const count = Math.floor(W * H * 0.04 * grn);
    for (let i = 0; i < count; i++) {
      ctx.fillStyle = rng() > 0.5 ? `rgba(255,255,255,${grn*0.42})` : `rgba(0,0,0,${grn*0.42})`;
      ctx.fillRect(rng()*W, rng()*H, 1.4, 1.4);
    }
  }
  seed = savedSeed;
}

function logoImg(uri, sz) {
  if (!uri) return '';
  return `<img class="logo-glow" src="${uri}" style="width:${sz}px;height:${sz}px;" />`;
}

function buildDailyRowsHtml(t, isWide, maxN) {
  const items = (INIT.daily_items || []).slice(0, maxN);
  if (!items.length) {
    return `<div style="padding:14px;border-radius:10px;background:${t.light?'rgba(15,23,42,0.06)':'rgba(15,23,42,0.55)'};font-size:14px;">오늘의 이적시장 주요 루머 요약</div>`;
  }
  const rowBg = t.light ? 'rgba(255,255,255,0.78)' : 'rgba(10,16,32,0.68)';
  const bdr = t.light ? 'rgba(15,23,42,0.12)' : rgba(t.a1, 0.35);
  return items.map((it, idx) => {
    const lg = it.logo ? `<img src="${it.logo}" style="width:${isWide?26:30}px;height:${isWide?26:30}px;object-fit:contain;flex-shrink:0;" />` : `<span style="font-size:${isWide?18:20}px;">⚽</span>`;
    return `<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding:${isWide?'7px 11px':'9px 13px'};background:${rowBg};border:1px solid ${bdr};border-radius:10px;">
      <div style="display:flex;align-items:center;gap:9px;min-width:0;flex:1;">
        <span style="font-size:12px;font-weight:900;color:${t.a1};min-width:18px;">0${idx+1}</span>
        ${lg}
        <div style="min-width:0;">
          <div style="font-size:${isWide?13.5:15}px;font-weight:900;color:${t.tx};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(it.player)} <span style="font-weight:700;opacity:0.82;font-size:${isWide?11.5:12.5}px;">(${esc(it.route)})</span></div>
        </div>
      </div>
      <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
        <span style="font-size:11px;font-weight:800;color:${t.light?t.a2:t.a2};">${esc(it.fee)}</span>
        <span style="font-size:10.5px;font-weight:900;padding:3px 7px;border-radius:6px;background:${t.a1};color:${t.light?'#ffffff':'#020617'};">${esc(it.stage)}</span>
      </div>
    </div>`;
  }).join('');
}

function buildForegroundHtml(layoutId, t, isWide, badge, dateTxt, titleRaw, subTxt, wmTxt) {
  const titleHtml = fmtTitle(titleRaw, t);
  const fLogo = INIT.from_logo || '';
  const tLogo = INIT.to_logo || '';
  const fName = INIT.from_name || '';
  const tName = INIT.to_name || '';
  const pad = isWide ? '26px 34px' : '34px 36px';
  const titleSz = isWide ? '34px' : '40px';
  const badgePill = `<span style="display:inline-block;background:${t.a1};color:${t.light?'#ffffff':'#020617'};font-weight:900;font-size:${isWide?12:13}px;padding:5px 13px;border-radius:999px;letter-spacing:0.6px;">${esc(badge)}</span>`;
  const datePill = `<span style="font-size:${isWide?12:13}px;font-weight:800;color:${t.sub};letter-spacing:0.6px;">${esc(dateTxt)}</span>`;
  const wmLine = `<span style="font-size:11px;font-weight:900;letter-spacing:1.5px;color:${t.sub};opacity:0.85;">${esc(wmTxt)}</span>`;

  const matchupHtml = (sz) => {
    if (fLogo && tLogo) {
      return `<div style="display:flex;align-items:center;gap:14px;">${logoImg(fLogo, sz)}<span style="font-size:${Math.round(sz*0.42)}px;font-weight:900;color:${t.a1};">➔</span>${logoImg(tLogo, sz)}</div>`;
    }
    if (tLogo || fLogo) return logoImg(tLogo || fLogo, sz + 8);
    return `<div style="font-size:${sz}px;">⚽</div>`;
  };

  // --- SINGLE 12 LAYOUTS ---
  if (layoutId === 's01') {
    return `<div style="padding:${pad};height:100%;display:flex;flex-direction:column;justify-content:space-between;align-items:center;text-align:center;">
      <div style="width:100%;display:flex;justify-content:space-between;align-items:center;">${badgePill}${datePill}</div>
      <div style="display:flex;flex-direction:column;align-items:center;gap:${isWide?12:18}px;">
        ${matchupHtml(isWide?66:88)}
        <div style="font-size:${titleSz};font-weight:900;line-height:1.25;color:${t.tx};text-shadow:0 4px 18px rgba(0,0,0,0.45);">${titleHtml}</div>
        <div style="font-size:${isWide?15:17}px;font-weight:700;color:${t.sub};background:${t.light?'rgba(255,255,255,0.7)':'rgba(2,6,23,0.55)'};padding:7px 16px;border-radius:999px;border:1px solid ${rgba(t.a1,0.45)};">${esc(subTxt)}</div>
      </div>
      <div style="width:100%;display:flex;justify-content:space-between;align-items:center;border-top:1px solid ${rgba(t.tx,0.16)};padding-top:10px;">
        <span style="font-size:12px;font-weight:800;color:${t.a1};">${esc(fName && tName ? `${fName} ➔ ${tName}` : 'TRANSFER SCOUTING')}</span>${wmLine}
      </div>
    </div>`;
  }
  if (layoutId === 's02') {
    return `<div style="padding:${pad};height:100%;display:flex;flex-direction:column;justify-content:space-between;">
      <div style="border-bottom:3px solid ${t.a1};padding-bottom:10px;display:flex;justify-content:space-between;align-items:flex-end;">
        <div><div style="font-size:11px;font-weight:900;letter-spacing:2.5px;color:${t.a1};">SPECIAL EDITION · ${esc(dateTxt)}</div><div style="font-size:${isWide?22:26}px;font-weight:900;color:${t.tx};letter-spacing:-0.5px;">${esc(badge)}</div></div>
        ${matchupHtml(isWide?46:54)}
      </div>
      <div style="margin:auto 0;">
        <div style="font-size:${isWide?'36px':'44px'};font-weight:900;line-height:1.2;color:${t.tx};letter-spacing:-0.8px;">${titleHtml}</div>
        <div style="margin-top:12px;font-size:${isWide?15:18}px;font-weight:700;color:${t.sub};">${esc(subTxt)}</div>
      </div>
      <div style="display:flex;justify-content:space-between;align-items:center;border-top:1px solid ${rgba(t.tx,0.2)};padding-top:10px;">
        <span style="font-size:12px;font-weight:800;color:${t.tx};">EUROPE TRANSFER MAGAZINE</span>${wmLine}
      </div>
    </div>`;
  }
  if (layoutId === 's03') {
    return `<div style="height:100%;display:flex;flex-direction:column;justify-content:space-between;">
      <div style="padding:${pad};flex:1;display:flex;flex-direction:column;justify-content:space-between;">
        <div style="display:flex;justify-content:space-between;align-items:center;">${badgePill}${matchupHtml(isWide?52:64)}</div>
        <div style="margin:auto 0;">
          <div style="font-size:${isWide?'35px':'42px'};font-weight:900;line-height:1.22;color:${t.tx};">${titleHtml}</div>
        </div>
      </div>
      <div style="background:${t.a1};color:${t.light?'#ffffff':'#020617'};padding:14px 28px;display:flex;justify-content:space-between;align-items:center;gap:12px;">
        <div style="font-size:${isWide?15:17}px;font-weight:900;">⚡ ${esc(subTxt)}</div>
        <div style="font-size:11.5px;font-weight:900;opacity:0.9;white-space:nowrap;">${esc(dateTxt)} · ${esc(wmTxt)}</div>
      </div>
    </div>`;
  }
  if (layoutId === 's04') {
    const boxBg = t.light ? 'rgba(255,255,255,0.78)' : 'rgba(2,6,23,0.62)';
    return `<div style="padding:${pad};height:100%;display:flex;flex-direction:column;justify-content:space-between;">
      <div style="display:flex;justify-content:space-between;align-items:center;">${badgePill}${datePill}</div>
      <div style="display:grid;grid-template-columns:1fr auto 1fr;gap:14px;align-items:center;margin:${isWide?'8px':'16px'} 0;">
        <div style="background:${boxBg};border:1px solid ${rgba(t.tx,0.16)};border-radius:14px;padding:${isWide?12:18}px;text-align:center;">
          ${logoImg(fLogo, isWide?58:78) || '<div style="font-size:44px;">🏟️</div>'}
          <div style="margin-top:6px;font-size:13px;font-weight:900;color:${t.sub};">${esc(fName || '원소속팀')}</div>
        </div>
        <div style="font-size:28px;font-weight:900;color:${t.a1};">➔</div>
        <div style="background:${boxBg};border:2px solid ${t.a1};border-radius:14px;padding:${isWide?12:18}px;text-align:center;">
          ${logoImg(tLogo, isWide?58:78) || '<div style="font-size:44px;">⚽</div>'}
          <div style="margin-top:6px;font-size:13px;font-weight:900;color:${t.tx};">${esc(tName || '영입구단')}</div>
        </div>
      </div>
      <div style="text-align:center;">
        <div style="font-size:${isWide?'28px':'34px'};font-weight:900;line-height:1.26;color:${t.tx};">${titleHtml}</div>
        <div style="margin-top:6px;font-size:14px;font-weight:700;color:${t.sub};">${esc(subTxt)} &nbsp;·&nbsp; ${esc(wmTxt)}</div>
      </div>
    </div>`;
  }
  if (layoutId === 's05') {
    return `<div style="padding:18px;height:100%;">
      <div style="height:100%;border:2px solid ${t.a1};border-radius:12px;padding:6px;">
        <div style="height:100%;border:1px solid ${rgba(t.a2,0.5)};border-radius:8px;padding:${isWide?'20px 28px':'28px'};display:flex;flex-direction:column;justify-content:space-between;align-items:center;text-align:center;">
          <div style="font-size:12px;font-weight:900;letter-spacing:3px;color:${t.a1};">★ ${esc(badge)} ★</div>
          ${matchupHtml(isWide?62:82)}
          <div style="font-size:${isWide?'32px':'38px'};font-weight:900;line-height:1.25;color:${t.tx};">${titleHtml}</div>
          <div style="font-size:15px;font-weight:700;color:${t.sub};">${esc(subTxt)}</div>
          <div style="font-size:11px;font-weight:800;color:${t.a1};letter-spacing:1.4px;">${esc(dateTxt)} · ${esc(wmTxt)}</div>
        </div>
      </div>
    </div>`;
  }
  if (layoutId === 's06') {
    const panelBg = t.light ? 'rgba(255,255,255,0.84)' : 'rgba(2,6,23,0.72)';
    return `<div style="padding:${pad};height:100%;display:grid;grid-template-columns:1.45fr 0.85fr;gap:18px;align-items:center;">
      <div style="display:flex;flex-direction:column;gap:12px;">
        <div>${badgePill}</div>
        <div style="font-size:${isWide?'32px':'36px'};font-weight:900;line-height:1.24;color:${t.tx};">${titleHtml}</div>
        <div style="font-size:14px;font-weight:700;color:${t.sub};">${esc(subTxt)}</div>
        <div style="margin-top:6px;">${wmLine}</div>
      </div>
      <div style="background:${panelBg};border:1px solid ${rgba(t.a1,0.5)};border-radius:14px;padding:16px;display:flex;flex-direction:column;align-items:center;gap:12px;text-align:center;">
        ${matchupHtml(isWide?50:58)}
        <div style="width:100%;border-top:1px solid ${rgba(t.tx,0.14)};padding-top:10px;">
          <div style="font-size:11px;color:${t.sub};font-weight:700;">TRANSFER FEE / STATUS</div>
          <div style="font-size:14px;font-weight:900;color:${t.a1};margin-top:3px;">${esc(INIT.fee_short || subTxt.slice(0,20))}</div>
        </div>
        <div style="width:100%;border-top:1px solid ${rgba(t.tx,0.14)};padding-top:10px;">
          <div style="font-size:11px;color:${t.sub};font-weight:700;">DATE / REPORT</div>
          <div style="font-size:13px;font-weight:800;color:${t.tx};margin-top:2px;">${esc(dateTxt)}</div>
        </div>
      </div>
    </div>`;
  }
  if (layoutId === 's07') {
    return `<div style="height:100%;display:flex;">
      <div style="width:16px;background:linear-gradient(180deg,${t.a1},${t.a2});flex-shrink:0;"></div>
      <div style="flex:1;padding:${pad};display:flex;flex-direction:column;justify-content:space-between;">
        <div style="display:flex;justify-content:space-between;align-items:center;">${badgePill}${datePill}</div>
        <div style="display:flex;flex-direction:column;gap:14px;">
          ${matchupHtml(isWide?56:72)}
          <div style="font-size:${isWide?'34px':'42px'};font-weight:900;line-height:1.22;color:${t.tx};">${titleHtml}</div>
          <div style="font-size:16px;font-weight:700;color:${t.sub};">${esc(subTxt)}</div>
        </div>
        <div style="display:flex;justify-content:space-between;align-items:center;">${wmLine}<span style="font-size:12px;font-weight:900;color:${t.a1};">EXCLUSIVE BRIEF</span></div>
      </div>
    </div>`;
  }
  if (layoutId === 's08') {
    const glass = t.light ? 'rgba(255,255,255,0.72)' : 'rgba(15,23,42,0.58)';
    return `<div style="padding:${isWide?'24px 36px':'38px'};height:100%;display:flex;align-items:center;justify-content:center;">
      <div style="width:100%;background:${glass};border:1px solid ${rgba(t.tx,0.22)};border-radius:18px;padding:${isWide?'22px 28px':'30px'};box-shadow:0 16px 40px rgba(0,0,0,0.35);display:flex;flex-direction:column;gap:${isWide?12:18}px;">
        <div style="display:flex;justify-content:space-between;align-items:center;">${badgePill}${matchupHtml(isWide?48:58)}</div>
        <div style="font-size:${isWide?'31px':'37px'};font-weight:900;line-height:1.25;color:${t.tx};">${titleHtml}</div>
        <div style="font-size:15px;font-weight:700;color:${t.sub};">${esc(subTxt)}</div>
        <div style="display:flex;justify-content:space-between;border-top:1px solid ${rgba(t.tx,0.14)};padding-top:10px;">${datePill}${wmLine}</div>
      </div>
    </div>`;
  }
  if (layoutId === 's09') {
    return `<div style="padding:${pad};height:100%;display:flex;flex-direction:column;justify-content:space-between;position:relative;">
      <div style="display:flex;justify-content:space-between;align-items:center;border-left:3px solid ${t.a1};border-right:3px solid ${t.a1};padding:4px 12px;">
        <span style="font-size:12px;font-weight:900;color:${t.a1};">🎯 TARGET LOCKED · ${esc(badge)}</span>${datePill}
      </div>
      <div style="display:flex;align-items:center;justify-content:space-between;gap:16px;margin:auto 0;">
        <div style="flex:1;">
          <div style="font-size:${isWide?'33px':'39px'};font-weight:900;line-height:1.23;color:${t.tx};">${titleHtml}</div>
          <div style="margin-top:10px;font-size:15px;font-weight:700;color:${t.sub};">${esc(subTxt)}</div>
        </div>
        <div style="width:${isWide?120:144}px;height:${isWide?120:144}px;border-radius:50%;border:2px dashed ${t.a1};display:flex;align-items:center;justify-content:center;flex-shrink:0;background:${rgba(t.a1,0.08)};">
          ${logoImg(tLogo || fLogo, isWide?72:88) || '<span style="font-size:52px;">⚽</span>'}
        </div>
      </div>
      <div style="display:flex;justify-content:space-between;font-size:11px;font-weight:800;color:${t.sub};"><span>SCOUTING RADAR V9.0</span>${wmLine}</div>
    </div>`;
  }
  if (layoutId === 's10') {
    const tkBg = t.light ? 'rgba(255,255,255,0.88)' : 'rgba(10,16,32,0.78)';
    return `<div style="padding:${isWide?'24px 32px':'36px'};height:100%;display:flex;align-items:center;">
      <div style="width:100%;background:${tkBg};border:2px solid ${t.a1};border-radius:16px;overflow:hidden;display:flex;flex-direction:column;">
        <div style="background:${t.a1};color:${t.light?'#ffffff':'#020617'};padding:10px 20px;display:flex;justify-content:space-between;font-weight:900;font-size:13px;">
          <span>🎟️ TRANSFER PASS · ${esc(badge)}</span><span>${esc(dateTxt)}</span>
        </div>
        <div style="padding:${isWide?'18px 22px':'26px 24px'};display:flex;flex-direction:column;gap:14px;">
          <div style="display:flex;align-items:center;justify-content:space-between;">${matchupHtml(isWide?54:68)}<span style="font-size:12px;font-weight:900;color:${t.a1};">${esc(fName && tName ? `${fName} ➔ ${tName}` : '')}</span></div>
          <div style="font-size:${isWide?'30px':'36px'};font-weight:900;line-height:1.25;color:${t.tx};">${titleHtml}</div>
        </div>
        <div style="border-top:2px dashed ${rgba(t.a1,0.55)};padding:12px 22px;display:flex;justify-content:space-between;align-items:center;">
          <span style="font-size:14px;font-weight:800;color:${t.sub};">${esc(subTxt)}</span>${wmLine}
        </div>
      </div>
    </div>`;
  }
  if (layoutId === 's11') {
    return `<div style="height:100%;display:flex;flex-direction:column;justify-content:space-between;">
      <div style="background:linear-gradient(90deg,${t.a1},${t.a2});padding:13px 28px;display:flex;justify-content:space-between;align-items:center;color:${t.light?'#ffffff':'#020617'};">
        <span style="font-size:15px;font-weight:900;letter-spacing:0.8px;">📺 ${esc(badge)}</span>
        <span style="font-size:12px;font-weight:900;">${esc(dateTxt)}</span>
      </div>
      <div style="padding:${pad};flex:1;display:flex;flex-direction:column;justify-content:space-between;">
        <div style="margin:auto 0;display:flex;flex-direction:column;gap:14px;">
          ${matchupHtml(isWide?60:76)}
          <div style="font-size:${isWide?'34px':'41px'};font-weight:900;line-height:1.22;color:${t.tx};">${titleHtml}</div>
          <div style="font-size:16px;font-weight:700;color:${t.sub};">${esc(subTxt)}</div>
        </div>
        <div style="display:flex;justify-content:space-between;border-top:1px solid ${rgba(t.tx,0.16)};padding-top:10px;">
          <span style="font-size:12px;font-weight:800;color:${t.a1};">LIVE TRANSFER CENTER</span>${wmLine}
        </div>
      </div>
    </div>`;
  }
  if (layoutId === 's12') {
    const bigWm = tLogo || fLogo;
    return `<div style="padding:${pad};height:100%;display:flex;flex-direction:column;justify-content:space-between;position:relative;overflow:hidden;">
      ${bigWm ? `<img src="${bigWm}" style="position:absolute;right:-24px;bottom:-24px;width:${isWide?220:290}px;height:${isWide?220:290}px;object-fit:contain;opacity:0.16;pointer-events:none;" />` : ''}
      <div style="display:flex;justify-content:space-between;align-items:center;position:relative;z-index:2;">${badgePill}${datePill}</div>
      <div style="position:relative;z-index:2;max-width:88%;">
        <div style="font-size:${isWide?'38px':'46px'};font-weight:900;line-height:1.18;color:${t.tx};letter-spacing:-1px;">${titleHtml}</div>
        <div style="margin-top:14px;font-size:16px;font-weight:700;color:${t.sub};">${esc(subTxt)}</div>
      </div>
      <div style="display:flex;justify-content:space-between;align-items:center;position:relative;z-index:2;">
        ${matchupHtml(36)}${wmLine}
      </div>
    </div>`;
  }

  // --- DAILY DIGEST 8 LAYOUTS (d01 ~ d08) ---
  if (layoutId === 'd01') {
    return `<div style="padding:${pad};height:100%;display:flex;flex-direction:column;justify-content:space-between;gap:10px;">
      <div style="display:flex;justify-content:space-between;align-items:center;">${badgePill}${datePill}</div>
      <div style="font-size:${isWide?'26px':'32px'};font-weight:900;line-height:1.22;color:${t.tx};">${titleHtml}</div>
      <div style="display:flex;flex-direction:column;gap:${isWide?6:9}px;flex:1;justify-content:center;">${buildDailyRowsHtml(t, isWide, isWide?3:4)}</div>
      <div style="display:flex;justify-content:space-between;align-items:center;border-top:1px solid ${rgba(t.tx,0.16)};padding-top:8px;">
        <span style="font-size:12px;font-weight:700;color:${t.sub};">${esc(subTxt)}</span>${wmLine}
      </div>
    </div>`;
  }
  if (layoutId === 'd02') {
    const parts = (dateTxt || '').match(/\d+/g) || ['12','10'];
    const mStr = parts.length >= 2 ? parts[parts.length-2] : '12';
    const dStr = parts.length >= 1 ? parts[parts.length-1] : '10';
    return `<div style="padding:${pad};height:100%;display:flex;flex-direction:column;justify-content:space-between;gap:12px;">
      <div style="display:flex;align-items:center;gap:16px;">
        <div style="background:${t.a1};color:${t.light?'#ffffff':'#020617'};border-radius:14px;padding:${isWide?'8px 14px':'12px 18px'};text-align:center;flex-shrink:0;">
          <div style="font-size:11px;font-weight:900;">${mStr}월</div>
          <div style="font-size:${isWide?28:34}px;font-weight:900;line-height:1;">${dStr}</div>
        </div>
        <div>
          <div style="font-size:11px;font-weight:900;color:${t.a1};letter-spacing:1.2px;">${esc(badge)}</div>
          <div style="font-size:${isWide?'24px':'30px'};font-weight:900;line-height:1.22;color:${t.tx};margin-top:3px;">${titleHtml}</div>
        </div>
      </div>
      <div style="display:flex;flex-direction:column;gap:${isWide?6:9}px;flex:1;justify-content:center;">${buildDailyRowsHtml(t, isWide, 3)}</div>
      <div style="display:flex;justify-content:space-between;">
        <span style="font-size:12px;font-weight:700;color:${t.sub};">${esc(subTxt)}</span>${wmLine}
      </div>
    </div>`;
  }
  if (layoutId === 'd03') {
    return `<div style="padding:${pad};height:100%;display:flex;flex-direction:column;justify-content:space-between;gap:10px;">
      <div style="border-top:4px solid ${t.a1};border-bottom:2px solid ${t.tx};padding:8px 0;display:flex;justify-content:space-between;align-items:center;">
        <span style="font-size:${isWide?17:20}px;font-weight:900;color:${t.tx};letter-spacing:1px;">THE TRANSFER DAILY</span>
        <span style="font-size:12px;font-weight:800;color:${t.a1};">${esc(dateTxt)}</span>
      </div>
      <div style="font-size:${isWide?'26px':'33px'};font-weight:900;line-height:1.2;color:${t.tx};">${titleHtml}</div>
      <div style="display:flex;flex-direction:column;gap:${isWide?6:8}px;flex:1;justify-content:center;">${buildDailyRowsHtml(t, isWide, isWide?3:4)}</div>
      <div style="display:flex;justify-content:space-between;font-size:11.5px;color:${t.sub};"><span>${esc(subTxt)}</span>${wmLine}</div>
    </div>`;
  }
  if (layoutId === 'd04') {
    return `<div style="height:100%;display:flex;flex-direction:column;justify-content:space-between;">
      <div style="background:${t.a1};color:${t.light?'#ffffff':'#020617'};padding:11px 26px;display:flex;justify-content:space-between;align-items:center;">
        <span style="font-size:14px;font-weight:900;">📡 ${esc(badge)}</span><span style="font-size:12px;font-weight:900;">${esc(dateTxt)}</span>
      </div>
      <div style="padding:${isWide?'16px 28px':'24px 30px'};flex:1;display:flex;flex-direction:column;justify-content:space-between;gap:10px;">
        <div style="font-size:${isWide?'24px':'30px'};font-weight:900;line-height:1.22;color:${t.tx};">${titleHtml}</div>
        <div style="display:flex;flex-direction:column;gap:${isWide?6:9}px;">${buildDailyRowsHtml(t, isWide, 3)}</div>
        <div style="display:flex;justify-content:space-between;font-size:12px;color:${t.sub};"><span>${esc(subTxt)}</span>${wmLine}</div>
      </div>
    </div>`;
  }
  if (layoutId === 'd05') {
    const items = (INIT.daily_items || []).slice(0, 3);
    const medals = ['🥇','🥈','🥉'];
    const rowBg = t.light ? 'rgba(255,255,255,0.84)' : 'rgba(10,16,32,0.74)';
    const cards = items.map((it, i) => `<div style="display:flex;align-items:center;gap:12px;padding:${isWide?'8px 12px':'11px 14px'};background:${rowBg};border-left:4px solid ${i===0?t.a1:t.a2};border-radius:10px;">
      <span style="font-size:${isWide?20:24}px;">${medals[i]}</span>
      ${it.logo ? `<img src="${it.logo}" style="width:${isWide?28:34}px;height:${isWide?28:34}px;object-fit:contain;" />` : ''}
      <div style="flex:1;min-width:0;">
        <div style="font-size:${isWide?14:16}px;font-weight:900;color:${t.tx};">${esc(it.player)} <span style="font-size:12px;color:${t.sub};">${esc(it.route)}</span></div>
        <div style="font-size:11.5px;font-weight:800;color:${t.a1};">${esc(it.fee)} · ${esc(it.stage)}</div>
      </div>
    </div>`).join('');
    return `<div style="padding:${pad};height:100%;display:flex;flex-direction:column;justify-content:space-between;gap:10px;">
      <div style="display:flex;justify-content:space-between;align-items:center;">${badgePill}${datePill}</div>
      <div style="font-size:${isWide?'25px':'31px'};font-weight:900;line-height:1.22;color:${t.tx};">${titleHtml}</div>
      <div style="display:flex;flex-direction:column;gap:${isWide?7:10}px;flex:1;justify-content:center;">${cards}</div>
      <div style="display:flex;justify-content:space-between;">${wmLine}<span style="font-size:12px;font-weight:800;color:${t.a1};">${esc(subTxt)}</span></div>
    </div>`;
  }
  if (layoutId === 'd06') {
    const glass = t.light ? 'rgba(255,255,255,0.74)' : 'rgba(10,16,32,0.58)';
    return `<div style="padding:${isWide?'18px 26px':'28px'};height:100%;display:flex;align-items:center;">
      <div style="width:100%;height:100%;background:${glass};border:1px solid ${rgba(t.tx,0.2)};border-radius:16px;padding:${isWide?'16px 22px':'24px'};display:flex;flex-direction:column;justify-content:space-between;gap:10px;">
        <div style="display:flex;justify-content:space-between;align-items:center;">${badgePill}${datePill}</div>
        <div style="font-size:${isWide?'24px':'30px'};font-weight:900;line-height:1.22;color:${t.tx};">${titleHtml}</div>
        <div style="display:flex;flex-direction:column;gap:${isWide?6:8}px;">${buildDailyRowsHtml(t, isWide, 3)}</div>
        <div style="display:flex;justify-content:space-between;border-top:1px solid ${rgba(t.tx,0.14)};padding-top:8px;">
          <span style="font-size:11.5px;color:${t.sub};">${esc(subTxt)}</span>${wmLine}
        </div>
      </div>
    </div>`;
  }
  if (layoutId === 'd07') {
    const cnt = (INIT.daily_items || []).length || 5;
    return `<div style="padding:${pad};height:100%;display:grid;grid-template-columns:${isWide?'0.95fr 1.25fr':'1fr'};gap:14px;align-items:center;">
      <div style="display:flex;flex-direction:column;gap:10px;">
        <div>${badgePill}</div>
        <div style="font-size:${isWide?'28px':'32px'};font-weight:900;line-height:1.2;color:${t.tx};">${titleHtml}</div>
        <div style="font-size:13px;font-weight:800;color:${t.a1};">${esc(dateTxt)} · 핵심 ${cnt}건 요약</div>
        <div style="font-size:12px;color:${t.sub};">${esc(subTxt)}</div>
        ${wmLine}
      </div>
      <div style="display:flex;flex-direction:column;gap:${isWide?7:9}px;">${buildDailyRowsHtml(t, isWide, 3)}</div>
    </div>`;
  }
  // d08: Cinematic Daily Cover Ticker
  const items = (INIT.daily_items || []).slice(0, 3);
  const ticker = items.map(it => `⚽ ${esc(it.player)} (${esc(it.route)})`).join('   ·   ');
  return `<div style="height:100%;display:flex;flex-direction:column;justify-content:space-between;">
    <div style="padding:${pad};flex:1;display:flex;flex-direction:column;justify-content:space-between;align-items:center;text-align:center;">
      <div style="width:100%;display:flex;justify-content:space-between;align-items:center;">${badgePill}${datePill}</div>
      <div style="margin:auto 0;display:flex;flex-direction:column;align-items:center;gap:14px;">
        <div style="font-size:${isWide?'36px':'44px'};font-weight:900;line-height:1.2;color:${t.tx};">${titleHtml}</div>
        <div style="font-size:16px;font-weight:700;color:${t.sub};">${esc(subTxt)}</div>
      </div>
      <div>${wmLine}</div>
    </div>
    <div style="background:${t.a1};color:${t.light?'#ffffff':'#020617'};padding:12px 22px;font-size:13px;font-weight:900;text-align:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
      ${ticker || esc(subTxt)}
    </div>
  </div>`;
}

function renderAll() {
  const t = THEMES.find(x => x.id === document.getElementById('sel-theme').value) || THEMES[0];
  const bgId = document.getElementById('sel-bg').value || 'c01';
  const layoutId = document.getElementById('sel-layout').value || 's01';
  const inten = parseInt(document.getElementById('rng-int').value, 10) / 100;
  const grn = parseInt(document.getElementById('rng-grn').value, 10) / 100;
  document.getElementById('val-int').textContent = Math.round(inten*100) + '%';
  document.getElementById('val-grn').textContent = Math.round(grn*100) + '%';

  const isWide = ratio === '16:9';
  const W = isWide ? 720 : 640;
  const H = isWide ? 405 : 640;
  const stage = document.getElementById('thumb-stage');
  stage.style.width = W + 'px';
  stage.style.height = H + 'px';

  drawCinematicCanvas(document.getElementById('bg-cv'), W, H, bgId, t, inten, grn);

  const photoEl = document.getElementById('bg-photo');
  const scrimEl = document.getElementById('bg-scrim');
  if (uploadedPhotoUrl) {
    photoEl.src = uploadedPhotoUrl;
    photoEl.style.display = 'block';
    scrimEl.style.background = t.light
      ? `linear-gradient(160deg, ${rgba(t.bg1, 0.72)}, ${rgba(t.bg2, 0.85)})`
      : `linear-gradient(160deg, rgba(2,6,23,0.58), rgba(2,6,23,0.84))`;
  } else {
    photoEl.style.display = 'none';
    scrimEl.style.background = t.light
      ? 'radial-gradient(circle at center, transparent 45%, rgba(15,23,42,0.08) 100%)'
      : 'radial-gradient(circle at center, transparent 38%, rgba(0,0,0,0.48) 100%)';
  }

  const badge = document.getElementById('inp-badge').value;
  const dateTxt = document.getElementById('inp-date').value;
  const titleRaw = document.getElementById('inp-title').value;
  const subTxt = document.getElementById('inp-sub').value;
  const wmTxt = document.getElementById('inp-wm').value;

  document.getElementById('fg-layer').innerHTML = buildForegroundHtml(layoutId, t, isWide, badge, dateTxt, titleRaw, subTxt, wmTxt);
  const layObj = LAYOUTS.find(x => x.id === layoutId);
  const bgObj = BGS.find(x => x.id === bgId);
  document.getElementById('meta-info').textContent = `${t.name.split(' ')[1]} · ${bgObj ? bgObj.name.slice(4, 15) : ''} · ${layObj ? layObj.mode === 'daily' ? '당일 총정리' : '단일 속보' : ''}`;
}

async function downloadPng() {
  const msg = document.getElementById('st-msg');
  msg.textContent = '⏳ 2배 고화질 PNG 렌더링 중...';
  try {
    const el = document.getElementById('thumb-stage');
    const canvas = await html2canvas(el, { scale: 2, useCORS: true, backgroundColor: null });
    const a = document.createElement('a');
    const tag = ratio === '1:1' ? 'blog_1x1' : 'cafe_16x9';
    a.download = `transfer_thumb_${tag}_${Date.now().toString().slice(-5)}.png`;
    a.href = canvas.toDataURL('image/png');
    a.click();
    msg.textContent = '✅ 고화질 PNG 저장 완료!';
  } catch (e) {
    msg.textContent = '⚠️ 저장 중 오류: ' + e.message;
  }
}

populateSelects();
renderAll();
</script></body></html>"""

def render_thumbnail_studio_v9(
    glogos: dict,
    widget_key: str = "ts_board",
    mode: str = "daily",
    board_items: list = None,
    single_item: dict = None,
    single_ai: dict = None,
    selected_date: str = "",
    custom_title: str = "",
):
    """V9.0 ULTRA 자체 썸네일 스튜디오 (테마 30 × Canvas 시네마틱 배경 20 × 레이아웃 20 · 구글 드라이브 실제 로고 연동)"""
    date_lbl = selected_date.replace("-", ".") if selected_date else datetime.now(KST).strftime("%Y.%m.%d")
    wm_default = st.session_state.get("thumb_watermark", "TRANSFER INSIGHT")

    # 1) 데이터 소스 준비 (보드 총정리/보드 내 개별 선택 OR 개별 기사 직접 호출)
    daily_items_payload = []
    extra_clubs = []
    default_from, default_to = "없음", "없음"
    single_badge, single_title, single_sub, fee_short = "BREAKING NEWS", "이적시장 **핵심 속보**", "유럽 현지 1티어 속보 요약", ""
    daily_badge = "DAILY TRANSFER DIGEST"
    daily_title = f"{date_lbl[5:].replace('.', '월 ')}일 유럽 이적시장 **핵심 총정리**" if not custom_title else f"**{custom_title}**"
    daily_sub = f"공신력 1~2티어 엄선 {min(len(board_items or []), 10)}건 브리핑"

    if board_items:
        for it in board_items[:5]:
            extra_clubs.extend([it.get("from_c", ""), it.get("to_c", "")])
            daily_items_payload.append({
                "player": s_str(it.get("player")),
                "route": f"{s_str(it.get('from_c'))}➔{s_str(it.get('to_c'))}",
                "fee": s_str(it.get("fee")),
                "stage": s_str(it.get("stage")),
                "logo": _logo_b64_uri(it.get("to_c") or it.get("from_c"), glogos),
            })

    if single_item is not None:
        # 개별 기사 카드에서 호출된 경우
        if single_ai:
            p_n = s_str(single_ai.get("player_name"), "선수")
            default_from = s_str(single_ai.get("from_club"), "없음")
            default_to = s_str(single_ai.get("to_club"), "없음")
            stg_s = s_str(single_ai.get("stage"), single_item.get("stage", "속보"))
            fee_s = format_fee_with_krw(s_str(single_ai.get("fee"), single_item.get("fee", "")))
            single_badge = f"TIER {single_item.get('tier', 1)} · {stg_s}"
            single_title = f"**{p_n}**, {default_to} 행?\n{s_str(single_ai.get('headline_ko'), single_item.get('title_ko', ''))[:28]}"
            single_sub = f"{default_from} ➔ {default_to} · {fee_s}"
            fee_short = s_str(single_ai.get("fee"), single_item.get("fee", ""))
        else:
            clubs_found = [c[0] for c in single_item.get("clubs", [])]
            if len(clubs_found) >= 2:
                default_from, default_to = clubs_found[0], clubs_found[1]
            elif len(clubs_found) == 1:
                default_to = clubs_found[0]
            single_badge = f"TIER {single_item.get('tier', 1)} · {single_item.get('stage', '이적설')}"
            single_title = s_str(single_item.get("title_ko", ""))[:44]
            single_sub = f"{single_item.get('source', '')} · {format_fee_with_krw(single_item.get('fee', ''))}"
            fee_short = s_str(single_item.get("fee", ""))
        extra_clubs.extend([default_from, default_to])
        active_mode = "single"
    else:
        # 이적 보드 탭에서 호출된 경우: 당일 총정리 vs 특정 선수 선택 가능
        pick_opts = ["📅 당일 총정리 (보드 전체 요약)"]
        pick_map = {}
        for idx_p, it in enumerate((board_items or [])[:25], 1):
            lbl = f"⚡ [{idx_p}] {it['player']} ({it['from_c']} ➔ {it['to_c']} | {it['stage']})"
            pick_opts.append(lbl)
            pick_map[lbl] = it

        sc1, sc2, sc3, sc4 = st.columns([2.0, 1.1, 1.1, 1.1])
        with sc1:
            chosen_src = st.selectbox("🎯 썸네일 제작 대상", pick_opts, key=f"ts_src_{widget_key}")
        if chosen_src in pick_map:
            sel_it = pick_map[chosen_src]
            active_mode = "single"
            default_from = sel_it.get("from_c") or "없음"
            default_to = sel_it.get("to_c") or "없음"
            single_badge = f"TIER {sel_it.get('tier_num', 1)} · {sel_it.get('stage', '')}"
            single_title = f"**{sel_it['player']}**, {sel_it['to_c']} 이적설\n{sel_it['headline'][:26]}"
            single_sub = f"{sel_it['from_c']} ➔ {sel_it['to_c']} · {sel_it['fee_krw']}"
            fee_short = sel_it.get("fee") or ""
        else:
            active_mode = "daily"
            if board_items:
                top_it = board_items[0]
                default_from = top_it.get("from_c") or "없음"
                default_to = top_it.get("to_c") or "없음"
                single_badge = f"TIER {top_it.get('tier_num', 1)} · {top_it.get('stage', '')}"
                single_title = f"**{top_it['player']}**, {top_it['to_c']} 이적설"
                single_sub = f"{top_it['from_c']} ➔ {top_it['to_c']} · {top_it['fee_krw']}"
                fee_short = top_it.get("fee") or ""

        club_opts = _get_thumb_club_options(extra_clubs)
        with sc2:
            f_idx = club_opts.index(default_from) if default_from in club_opts else 0
            default_from = st.selectbox("🛡️ 원소속 로고", club_opts, index=f_idx, key=f"ts_fr_{widget_key}_{chosen_src[:12]}")
        with sc3:
            t_idx = club_opts.index(default_to) if default_to in club_opts else 0
            default_to = st.selectbox("🛡️ 영입구단 로고", club_opts, index=t_idx, key=f"ts_to_{widget_key}_{chosen_src[:12]}")
        with sc4:
            wm_in = st.text_input("🔖 기본 워터마크", value=wm_default, key=f"ts_wm_{widget_key}")
            st.session_state["thumb_watermark"] = wm_in
            wm_default = wm_in

    payload = {
        "mode": active_mode,
        "ratio": "1:1",
        "theme": "t03" if active_mode == "daily" else "t01",
        "bg": "c01" if active_mode == "daily" else "c04",
        "layout": "d01" if active_mode == "daily" else "s01",
        "badge": daily_badge if active_mode == "daily" else single_badge,
        "date_label": date_lbl,
        "title": daily_title if active_mode == "daily" else single_title,
        "subtitle": daily_sub if active_mode == "daily" else single_sub,
        "watermark": wm_default,
        "from_name": "" if default_from == "없음" else default_from,
        "to_name": "" if default_to == "없음" else default_to,
        "from_logo": _logo_b64_uri(default_from, glogos),
        "to_logo": _logo_b64_uri(default_to, glogos),
        "fee_short": fee_short,
        "single_badge": single_badge,
        "single_title": single_title,
        "single_subtitle": single_sub,
        "daily_badge": daily_badge,
        "daily_title": daily_title,
        "daily_subtitle": daily_sub,
        "daily_items": daily_items_payload,
    }
    safe_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    html_out = _THUMB_STUDIO_HTML.replace("__DATA_JSON__", safe_json)
    components.html(html_out, height=760, scrolling=True)

def render_blog_thumb(item: dict, logo_bytes, card_idx: str, glogos: dict, ai: dict = None):
    """개별 기사 펼치기에서도 V9.0 ULTRA 썸네일 스튜디오를 바로 호출"""
    render_thumbnail_studio_v9(
        glogos=glogos,
        widget_key=f"card_{card_idx}",
        mode="single",
        single_item=item,
        single_ai=ai,
    )

# ==================== PART 2 끝 (아래 줄에 PART 3 붙여넣기) ====================
# ==================== PART 3 시작 (맨 앞 공백 없이 붙여넣기) ====================
@st.cache_data(ttl=300, show_spinner=False)
def fetch_all(sources, strict: bool):
    res = []
    with ThreadPoolExecutor(max_workers=20) as ex:
        for f in [ex.submit(fetch_one, s, FEEDS[s], strict) for s in sources]: res.extend(f.result())
    res.sort(key=lambda x: x["dt"], reverse=True)
    return res

def build_cafe_post(item: dict, ai: dict = None) -> str:
    tm = TIER_META[item["tier"]]
    if ai:
        p_name = s_str(ai.get("player_name"), "선수")
        age_pos = s_str(ai.get("age_pos"))
        f_club, t_club = s_str(ai.get("from_club"), "원소속팀"), s_str(ai.get("to_club"), "영입구단")
        stg_v = s_str(ai.get("stage"), item["stage"])
        fee_v = format_fee_with_krw(s_str(ai.get("fee"), item["fee"]))
        clauses = extract_special_clauses(f"{item.get('title_en','')} {fee_v}", ai.get("clauses"))
        is_u21, u21_age = extract_u21_info(age_pos)
        is_stepup, f_minor, t_big5 = detect_minor_to_big5(f_club, t_club)
        std_ag, pipe_note = match_agent_pipeline(ai.get("agency", ""), t_club)
        ag_conn = s_str(ai.get("agent_connection")) or pipe_note

        extra_tags = []
        if is_u21: extra_tags.append(f"🌟 U-21 유망주({u21_age}세)")
        if is_stepup: extra_tags.append(f"🚀 빅리그 입성({f_minor}➔{t_big5})")
        tag_line = f"\n- 특이사항: {' · '.join(extra_tags)}" if extra_tags else ""
        clause_line = f"\n- 특수 계약 조항: {', '.join(clauses)}" if clauses else ""
        if std_ag:
            ag_line = f"\n- 🤝 에이전트 커넥션: {std_ag}" + (f" ({ag_conn})" if ag_conn else "")
        else:
            ag_line = ""

        multi_n = len(ai.get("merged_sources", [])) if ai.get("is_multi") else max(1, item.get("hot_cnt", 1))
        prob_pct, prob_lbl, _ = calc_transfer_probability(item["tier"], stg_v, multi_n, 1)
        head = s_str(ai.get("headline_ko"), item["title_ko"])
        cmt = s_str(ai.get("scout_comment"), tm["comment"])
        pts = "\n".join([f"• {p}" for p in s_list(ai.get("summary_points"))])
        tags = s_str(ai.get("hashtags"), f"#해외축구 #이적시장 #{p_name.replace(' ','')} #{t_club.replace(' ','')}")
        src_line = f"{', '.join(ai.get('merged_sources', []))} 통합 교차검증" if ai.get("is_multi") else f"{tm['short']} ({item['source']})"
        cmp_line = f"\n🔍 매체별 교차검증: {s_str(ai.get('source_comparison'))}" if ai.get("source_comparison") else ""
        return (
            f"[{stg_v}] {p_name} ({f_club} ➔ {t_club})\n📌 {head}\n\n"
            f"- 신뢰도/출처: {src_line}\n- 이적료/조건: {fee_v}{clause_line}{tag_line}{ag_line}\n"
            f"- 추정 성사 확률: {prob_pct}% ({prob_lbl})\n- 핵심 요약:\n{pts}{cmp_line}\n\n"
            f"💡 관전 포인트: {cmt}\n🔗 원문: {item['link']}\n\n{tags}"
        )
    return f"[{item['stage']}] {item['title_ko']}\n- 신뢰도: {tm['short']} ({item['source']})\n- 원문: {item['link']}"

def render_timeline_blog_table(keyword: str, data: dict):
    rows = data.get("rows", []) if isinstance(data.get("rows"), list) else []
    trs = "".join([
        f"<tr><td style='padding:7px 9px;border:1px solid #cbd5e1;white-space:nowrap;'>{s_esc(r.get('date'))}</td>"
        f"<td style='padding:7px 9px;border:1px solid #cbd5e1;'>{s_esc(r.get('source'))}</td>"
        f"<td style='padding:7px 9px;border:1px solid #cbd5e1;font-weight:700;'>{s_esc(r.get('stage'))}</td>"
        f"<td style='padding:7px 9px;border:1px solid #cbd5e1;'>{s_esc(r.get('detail'))}</td></tr>"
        for r in rows if isinstance(r, dict)
    ])
    components.html(f"""<!DOCTYPE html><html><head><meta charset="utf-8">
    <style>
      body{{margin:0;padding:4px;background:transparent;font-family:-apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;}}
      .wrap{{background:#ffffff;color:#1e293b;border-radius:12px;padding:18px;border:1px solid #cbd5e1;}}
      .btn{{margin-top:10px;background:#2563eb;color:#fff;border:none;border-radius:8px;padding:9px 16px;font-size:13px;font-weight:800;cursor:pointer;}}
      .msg{{margin-left:10px;font-size:12px;color:#10b981;font-weight:700;}}
    </style></head><body>
      <div id="tl-blog" class="wrap">
        <p style="font-size:13px;color:#64748b;margin:0 0 8px 0;">📌 <b>제목 1:</b> {s_esc(data.get('title_1'))}<br>📌 <b>제목 2:</b> {s_esc(data.get('title_2'))}</p>
        <p style="font-size:13.5px;margin:0 0 12px 0;line-height:1.5;">{s_esc(data.get('summary'))}</p>
        <table style="width:100%;border-collapse:collapse;font-size:13px;margin:8px 0 14px 0;border:1px solid #cbd5e1;">
          <thead><tr style="background:#f1f5f9;"><th style="padding:8px;border:1px solid #cbd5e1;">보도일</th><th style="padding:8px;border:1px solid #cbd5e1;">언론사(Tier)</th><th style="padding:8px;border:1px solid #cbd5e1;">단계</th><th style="padding:8px;border:1px solid #cbd5e1;">핵심 보도 내용</th></tr></thead>
          <tbody>{trs}</tbody>
        </table>
        <p style="font-size:13.5px;background:#f8fafc;padding:10px 12px;border-left:4px solid #2563eb;margin:0 0 10px 0;">💡 <b>전망 & 포인트:</b> {s_esc(data.get('conclusion'))}</p>
        <p style="font-size:12px;color:#64748b;margin:0;">{s_esc(data.get('hashtags'))}</p>
      </div>
      <div><button class="btn" onclick="copyTl()">📋 블로그에 타임라인 표 그대로 복사</button><span id="tl-msg" class="msg"></span></div>
      <script>
        async function copyTl() {{
          const el = document.getElementById('tl-blog');
          try {{
            await navigator.clipboard.write([new ClipboardItem({{'text/html': new Blob([el.innerHTML],{{type:'text/html'}}),'text/plain': new Blob([el.innerText],{{type:'text/plain'}})}})]);
            document.getElementById('tl-msg').innerText = '✅ 복사 완료! 블로그 에디터에 Ctrl+V 하세요.';
          }} catch(e) {{
            const r = document.createRange(); r.selectNode(el); const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
            document.execCommand('copy'); s.removeAllRanges();
            document.getElementById('tl-msg').innerText = '✅ 복사 완료! 블로그 에디터에 Ctrl+V 하세요.';
          }}
        }}
      </script>
    </body></html>""", height=460, scrolling=True)

def render_blog_table(item: dict, ai: dict, card_idx: str):
    tm = TIER_META[item["tier"]]
    p_name, age_pos = s_str(ai.get("player_name"), "선수명"), s_str(ai.get("age_pos"), "포지션 미상")
    f_club, t_club = s_str(ai.get("from_club"), "원소속팀"), s_str(ai.get("to_club"), "영입구단")
    fee_v = format_fee_with_krw(s_str(ai.get("fee"), item["fee"]))
    stg_v = s_str(ai.get("stage"), item["stage"])
    clauses = extract_special_clauses(f"{item.get('title_en','')} {fee_v}", ai.get("clauses"))
    is_u21, _ = extract_u21_info(age_pos)
    is_stepup, f_minor, t_big5 = detect_minor_to_big5(f_club, t_club)
    std_ag, pipe_note = match_agent_pipeline(ai.get("agency", ""), t_club)
    ag_conn = s_str(ai.get("agent_connection")) or pipe_note

    u21_tag = " <span style='background:#fef9c3;color:#854d0e;padding:2px 6px;border-radius:4px;font-size:11.5px;font-weight:800;'>🌟 U-21 유망주</span>" if is_u21 else ""
    step_tag = f" <span style='background:#d1fae5;color:#065f46;padding:2px 6px;border-radius:4px;font-size:11.5px;font-weight:800;'>🚀 빅리그 입성 ({s_esc(f_minor)}➔{s_esc(t_big5)})</span>" if is_stepup else ""
    clause_row = f"<tr><th style='background:#f1f5f9;padding:8px 10px;border:1px solid #cbd5e1;text-align:left;'>📑 특수 계약 조항</th><td style='padding:8px 10px;border:1px solid #cbd5e1;'><b>{s_esc(', '.join(clauses))}</b></td></tr>" if clauses else ""
    if std_ag:
        ag_txt = f"<b>{s_esc(std_ag)}</b>" + (f" — {s_esc(ag_conn)}" if ag_conn else "")
        ag_row = f"<tr><th style='background:#f1f5f9;padding:8px 10px;border:1px solid #cbd5e1;text-align:left;'>🤝 에이전트 커넥션</th><td style='padding:8px 10px;border:1px solid #cbd5e1;'>{ag_txt}</td></tr>"
    else:
        ag_row = ""

    multi_n = len(ai.get("merged_sources", [])) if ai.get("is_multi") else max(1, item.get("hot_cnt", 1))
    prob_pct, prob_lbl, prob_clr = calc_transfer_probability(item["tier"], stg_v, multi_n, 1)
    head1, head2 = s_str(ai.get("headline_ko"), item["title_ko"]), s_str(ai.get("title_alt"), f"[{stg_v}] {p_name}, {t_club} 이적설 핵심 정리")
    pts_li = "".join([f"<li style='margin-bottom:4px;'>{s_esc(p)}</li>" for p in s_list(ai.get("summary_points"))])
    cmt = s_str(ai.get("scout_comment"), tm["comment"])
    tags = s_str(ai.get("hashtags"), f"#해외축구 #이적시장 #{p_name.replace(' ','')} #{t_club.replace(' ','')}")
    j_str = item["journalist"]["name"] if item.get("journalist") else "현지 취재진"
    if ai.get("is_multi"):
        src_cell = f"🔥 복수 매체 통합 교차검증 ({s_esc(', '.join(ai.get('merged_sources', [])))})"
    else:
        src_cell = f"{s_esc(tm['short'])} ({s_esc(item['source'])} / {s_esc(j_str)})"
    cmp_box = f"<p style='font-size:13px;background:#fff7ed;padding:9px 12px;border-left:4px solid #f97316;margin:0 0 10px 0;'>🔍 <b>복수 매체 교차검증:</b> {s_esc(ai.get('source_comparison'))}</p>" if ai.get("source_comparison") else ""
    bid = f"bt-{card_idx}"
    extra_h = (35 if clauses else 0) + (40 if std_ag else 0) + (45 if ai.get("source_comparison") else 0)
    components.html(f"""<!DOCTYPE html><html><head><meta charset="utf-8">
    <style>
      body{{margin:0;padding:4px;background:transparent;font-family:-apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;}}
      .wrap{{background:#ffffff;color:#1e293b;border-radius:12px;padding:18px;border:1px solid #cbd5e1;}}
      .btn{{margin-top:10px;background:#10b981;color:#fff;border:none;border-radius:8px;padding:9px 16px;font-size:13px;font-weight:800;cursor:pointer;}}
      .msg{{margin-left:10px;font-size:12px;color:#10b981;font-weight:700;}}
    </style></head><body>
      <div id="{bid}" class="wrap">
        <p style="font-size:13px;color:#64748b;margin:0 0 8px 0;">📌 <b>추천 제목 1:</b> {s_esc(head1)}<br>📌 <b>추천 제목 2:</b> {s_esc(head2)}</p>
        <table style="width:100%;border-collapse:collapse;font-size:13.5px;margin:10px 0 14px 0;border:1px solid #cbd5e1;">
          <tbody>
            <tr><th style="width:24%;background:#f1f5f9;padding:8px 10px;border:1px solid #cbd5e1;text-align:left;">⚽ 선수</th><td style="padding:8px 10px;border:1px solid #cbd5e1;"><b>{s_esc(p_name)}</b> ({s_esc(age_pos)}){u21_tag}</td></tr>
            <tr><th style="background:#f1f5f9;padding:8px 10px;border:1px solid #cbd5e1;text-align:left;">🔄 이적 경로</th><td style="padding:8px 10px;border:1px solid #cbd5e1;">{s_esc(f_club)} ➔ <b>{s_esc(t_club)}</b>{step_tag}</td></tr>
            <tr><th style="background:#f1f5f9;padding:8px 10px;border:1px solid #cbd5e1;text-align:left;">💰 이적료/조건</th><td style="padding:8px 10px;border:1px solid #cbd5e1;">{s_esc(fee_v)}</td></tr>
            {clause_row}
            {ag_row}
            <tr><th style="background:#f1f5f9;padding:8px 10px;border:1px solid #cbd5e1;text-align:left;">📌 진행 단계</th><td style="padding:8px 10px;border:1px solid #cbd5e1;"><b>{s_esc(stg_v)}</b> · <span style="color:{prob_clr};font-weight:800;">성사 확률 {prob_pct}% ({prob_lbl})</span></td></tr>
            <tr><th style="background:#f1f5f9;padding:8px 10px;border:1px solid #cbd5e1;text-align:left;">🛡️ 공신력/출처</th><td style="padding:8px 10px;border:1px solid #cbd5e1;">{src_cell}</td></tr>
          </tbody>
        </table>
        <p style="font-size:14px;font-weight:800;margin:0 0 6px 0;">📋 핵심 요약</p>
        <ul style="margin:0 0 12px 0;padding-left:18px;font-size:13.5px;line-height:1.55;">{pts_li}</ul>
        {cmp_box}
        <p style="font-size:13.5px;background:#f8fafc;padding:10px 12px;border-left:4px solid {tm['color']};margin:0 0 10px 0;">💡 <b>관전 포인트:</b> {s_esc(cmt)}</p>
        <p style="font-size:12px;color:#64748b;margin:0;">{s_esc(tags)}</p>
      </div>
      <div><button class="btn" onclick="copyBlogTable()">📋 네이버 블로그·티스토리에 표 그대로 복사</button><span id="msg-{bid}" class="msg"></span></div>
      <script>
        async function copyBlogTable() {{
          const el = document.getElementById('{bid}');
          try {{
            await navigator.clipboard.write([new ClipboardItem({{'text/html': new Blob([el.innerHTML],{{type:'text/html'}}),'text/plain': new Blob([el.innerText],{{type:'text/plain'}})}})]);
            document.getElementById('msg-{bid}').innerText = '✅ 복사 완료! 블로그 에디터에 Ctrl+V 하세요.';
          }} catch (e) {{
            const r = document.createRange(); r.selectNode(el); const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
            document.execCommand('copy'); s.removeAllRanges();
            document.getElementById('msg-{bid}').innerText = '✅ 복사 완료! 블로그 에디터에 Ctrl+V 하세요.';
          }}
        }}
      </script>
    </body></html>""", height=460 + extra_h, scrolling=True)

def render_visual_card(item: dict, logo_bytes, card_idx: str, glogos: dict, ai: dict = None):
    tm = TIER_META[item["tier"]]; accent = tm["color"]
    j_str = item["journalist"]["name"] if item.get("journalist") else "현지 취재진"
    is_u21, is_stepup, stepup_lbl, std_ag, ag_conn = False, False, "", "", ""
    if ai:
        p_name, age_pos = s_str(ai.get("player_name"), "선수명"), s_str(ai.get("age_pos"), "포지션 미상")
        f_club, t_club = s_str(ai.get("from_club"), "원소속팀"), s_str(ai.get("to_club"), "영입구단")
        fee_v = format_fee_with_krw(s_str(ai.get("fee"), item["fee"]))
        stg_v = s_str(ai.get("stage"), item["stage"])
        clauses = extract_special_clauses(f"{item.get('title_en','')} {fee_v}", ai.get("clauses"))
        is_u21, _ = extract_u21_info(age_pos)
        is_stepup, f_minor, t_big5 = detect_minor_to_big5(f_club, t_club)
        stepup_lbl = f"{f_minor}➔{t_big5}" if is_stepup else ""
        std_ag, pipe_note = match_agent_pipeline(ai.get("agency", ""), t_club)
        ag_conn = s_str(ai.get("agent_connection")) or pipe_note
        multi_n = len(ai.get("merged_sources", [])) if ai.get("is_multi") else max(1, item.get("hot_cnt", 1))
        prob_pct, prob_lbl, prob_clr = calc_transfer_probability(item["tier"], stg_v, multi_n, 1)
        head = s_str(ai.get("headline_ko"), item["title_ko"])
        cmt = s_str(ai.get("scout_comment"), tm["comment"])
        if ai.get("source_comparison"):
            cmt = f"[교차검증] {s_str(ai.get('source_comparison'))} {cmt}"
        pts_html = "".join([f"<li>{s_esc(p)}</li>" for p in s_list(ai.get("summary_points"))[:4]])
        f_logo, t_logo = get_logo_by_name(f_club, glogos), (get_logo_by_name(t_club, glogos) or logo_bytes)
        f_img = f'<img src="data:image/png;base64,{base64.b64encode(f_logo).decode()}" style="width:20px;height:20px;object-fit:contain;vertical-align:middle;" /> ' if f_logo else ""
        t_img = f'<img src="data:image/png;base64,{base64.b64encode(t_logo).decode()}" style="width:20px;height:20px;object-fit:contain;vertical-align:middle;" /> ' if t_logo else ""
        route_html = f'{f_img}{s_esc(f_club)} ➔ {t_img}{s_esc(t_club)}'
        main_logo = (t_logo or f_logo or logo_bytes)
        ai_tag = f"🔥 통합 교차검증 ({len(ai.get('merged_sources', []))}개 매체)" if ai.get("is_multi") else f"✨ AI 원문 분석 ({s_str(ai.get('_used_model'), 'Gemini')})"
    else:
        p_name, age_pos = item["title_ko"], f"{item['source']} 보도"
        fee_v, stg_v, head, cmt = format_fee_with_krw(item["fee"]), item["stage"], item["title_en"], tm["comment"]
        clauses = item.get("clauses", [])
        prob_pct, prob_lbl, prob_clr = calc_transfer_probability(item["tier"], stg_v, max(1, item.get("hot_cnt", 1)), 1)
        pts_html = "<li>[✨ 단일 원문 AI 요약] 버튼을 누르면 원문 본문을 해독·추출해 핵심 팩트를 자동으로 채웁니다.</li>"
        route_html = f"🏟️ {s_esc(' · '.join(c[0] for c in item.get('clubs', [])) or '유럽 이적시장')}"
        main_logo, ai_tag = logo_bytes, "기본 리포트 모드"

    special_sp = ""
    if is_u21:
        special_sp += '<span class="sp-u21">🌟 U-21 유망주</span>'
    if is_stepup:
        special_sp += f'<span class="sp-step">🚀 빅리그 입성 ({s_esc(stepup_lbl)})</span>'
    clause_sp = "".join([f'<span class="sp-cl">📑 {s_esc(c)}</span>' for c in clauses])
    ag_block = ""
    if std_ag:
        ag_detail = f" — {s_esc(ag_conn)}" if ag_conn else ""
        ag_block = f'<div class="ag-box">🤝 <b>에이전트 커넥션:</b> {s_esc(std_ag)}{ag_detail}</div>'

    l_html = f'<img src="data:image/png;base64,{base64.b64encode(main_logo).decode()}" style="width:58px;height:58px;object-fit:contain;" />' if main_logo else '<div style="font-size:36px;">⚽</div>'
    cid = f"rc-{card_idx}"
    components.html(f"""<!DOCTYPE html><html><head><meta charset="utf-8">
    <script src="https://cdn.jsdelivr.net/npm/html2canvas@1.4.1/dist/html2canvas.min.js"></script>
    <style>
      body{{margin:0;padding:6px;background:transparent;font-family:-apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;color:#f8fafc;}}
      .card{{background:linear-gradient(145deg,#0b1120 0%,#111c33 100%);border:1px solid #1e293b;border-radius:18px;padding:22px;max-width:780px;box-shadow:0 12px 28px rgba(0,0,0,0.45);}}
      .top{{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:14px;}}
      .pb{{background:linear-gradient(90deg,#2563eb,#3b82f6);color:#fff;font-weight:800;font-size:11px;padding:5px 12px;border-radius:999px;}}
      .pd{{background:#1e293b;color:#cbd5e1;font-weight:600;font-size:11px;padding:5px 12px;border-radius:999px;border:1px solid #334155;display:inline-flex;align-items:center;gap:5px;}}
      .hero{{display:flex;justify-content:space-between;align-items:center;gap:16px;background:rgba(15,23,42,0.8);border:1px solid #1e293b;border-radius:14px;padding:18px;margin-bottom:14px;}}
      .hl{{display:flex;align-items:center;gap:16px;flex:1;}}
      .lb{{width:72px;height:72px;border-radius:14px;background:#0f172a;border:1px solid #334155;display:flex;align-items:center;justify-content:center;flex-shrink:0;}}
      .eye{{color:#38bdf8;font-size:11px;font-weight:800;margin-bottom:4px;}}
      .pl{{font-size:21px;font-weight:900;color:#fff;margin-bottom:6px;}}
      .hd{{font-size:13px;color:#cbd5e1;margin-bottom:8px;line-height:1.4;}}
      .sp{{background:#1e293b;color:#94a3b8;font-size:11px;padding:3px 8px;border-radius:6px;margin-right:5px;margin-bottom:4px;display:inline-block;}}
      .sp-cl{{background:rgba(168,85,247,0.22);color:#d8b4fe;border:1px solid rgba(168,85,247,0.45);font-size:10.5px;font-weight:700;padding:2px 8px;border-radius:6px;margin-right:5px;display:inline-block;}}
      .sp-u21{{background:rgba(250,204,21,0.2);color:#facc15;border:1px solid rgba(250,204,21,0.45);font-size:10.5px;font-weight:800;padding:2px 8px;border-radius:6px;margin-right:5px;display:inline-block;}}
      .sp-step{{background:rgba(16,185,129,0.22);color:#34d399;border:1px solid rgba(16,185,129,0.45);font-size:10.5px;font-weight:800;padding:2px 8px;border-radius:6px;margin-right:5px;display:inline-block;}}
      .g{{width:84px;height:84px;border-radius:50%;flex-shrink:0;border:4px solid {prob_clr};background:rgba(15,23,42,0.9);display:flex;flex-direction:column;align-items:center;justify-content:center;}}
      .g4{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:14px;}}
      .st{{background:rgba(15,23,42,0.8);border:1px solid #1e293b;border-radius:12px;padding:11px;text-align:center;}}
      .in{{display:grid;grid-template-columns:1.35fr 1fr;gap:12px;}}
      .pn{{background:rgba(15,23,42,0.8);border:1px solid #1e293b;border-radius:12px;padding:14px;}}
      .ag-box{{margin-top:10px;padding:9px 11px;background:rgba(245,158,11,0.12);border:1px solid rgba(245,158,11,0.35);border-radius:8px;font-size:12px;color:#fde68a;line-height:1.5;}}
      ul{{margin:0;padding-left:18px;font-size:12.5px;color:#e2e8f0;line-height:1.6;}}
      .btn{{margin-top:10px;background:#2563eb;color:#fff;border:none;border-radius:8px;padding:8px 16px;font-size:13px;font-weight:700;cursor:pointer;}}
    </style></head><body>
      <div id="{cid}" class="card">
        <div class="top">
          <div style="display:flex;gap:8px;"><span class="pb">TRANSFER REPORT · {s_esc(stg_v)}</span><span class="pd">{s_esc(ai_tag)}</span></div>
          <span class="pd">{route_html}</span>
        </div>
        <div class="hero">
          <div class="hl"><div class="lb">{l_html}</div><div>
            <div class="eye">OFFICIAL TRANSFER SCOUTING REPORT</div>
            <div class="pl">{s_esc(p_name)}</div><div class="hd">{s_esc(head)}</div>
            <div><span class="sp">👤 {s_esc(age_pos)}</span><span class="sp">📰 {s_esc(item['source'])}</span><span class="sp">🎙️ {s_esc(j_str)}</span>{special_sp}{clause_sp}</div>
          </div></div>
          <div class="g"><div style="font-size:21px;font-weight:900;color:{prob_clr};">{prob_pct}%</div><div style="font-size:10px;color:#94a3b8;">{s_esc(prob_lbl)}</div></div>
        </div>
        <div class="g4">
          <div class="st"><div style="font-size:11px;color:#94a3b8;">공신력</div><div style="font-size:14px;font-weight:800;color:{accent};">TIER {item['tier']}</div></div>
          <div class="st"><div style="font-size:11px;color:#94a3b8;">이적료/조건</div><div style="font-size:12.5px;font-weight:800;color:#38bdf8;">{s_esc(fee_v)}</div></div>
          <div class="st"><div style="font-size:11px;color:#94a3b8;">진행 단계</div><div style="font-size:14px;font-weight:800;color:#34d399;">{s_esc(stg_v)}</div></div>
          <div class="st"><div style="font-size:11px;color:#94a3b8;">보도 시각</div><div style="font-size:14px;font-weight:800;">{s_esc(item['rel_time'])}</div></div>
        </div>
        <div class="in">
          <div class="pn"><div style="font-size:12px;font-weight:800;color:#38bdf8;margin-bottom:6px;">📌 원문 기반 핵심 요약</div><ul>{pts_html}</ul></div>
          <div class="pn"><div style="font-size:12px;font-weight:800;color:{accent};margin-bottom:6px;">🛡️ 스카우팅 체크포인트</div><div style="font-size:12.5px;color:#cbd5e1;line-height:1.55;">{s_esc(cmt)}</div>{ag_block}</div>
        </div>
      </div>
      <button class="btn" onclick="html2canvas(document.getElementById('{cid}'),{{backgroundColor:'#0b1120',scale:2}}).then(c=>{{const a=document.createElement('a');a.download='report_{card_idx}.png';a.href=c.toDataURL();a.click();}})">📸 스카우팅 리포트 PNG 저장</button>
    </body></html>""", height=610 if std_ag else 555, scrolling=False)

# ================= ⚡ 이적 보드 탭 V9.0 (썸네일 스튜디오 · 에이전트 · 빅리그입성 · U-21) =================
TRANSFER_BOARD_CSS = """<style>
.tb-wrap { display: flex; flex-direction: column; gap: 7px; margin-top: 8px; }
.tb-row { background: #0f172a; border: 1px solid #1e293b; border-radius: 11px; padding: 11px 14px; color: #e2e8f0; transition: border-color 0.15s; }
.tb-row:hover { border-color: #334155; }
.tb-summary { display: grid; grid-template-columns: 1.5fr 2.05fr 0.9fr 0.95fr 1.25fr 0.6fr 2.0fr; align-items: center; gap: 9px; cursor: pointer; list-style: none; }
.tb-summary::-webkit-details-marker { display: none; }
.tb-player { display: flex; align-items: center; gap: 5px; font-weight: 800; font-size: 13.5px; color: #f8fafc; flex-wrap: wrap; }
.tb-pos { font-size: 10px; font-weight: 800; padding: 2px 6px; border-radius: 4px; min-width: 26px; text-align: center; letter-spacing: 0.3px; }
.pos-fw { background: #7f1d1d; color: #fecaca; }
.pos-mf { background: #14532d; color: #bbf7d0; }
.pos-df { background: #1e3a8a; color: #bfdbfe; }
.pos-gk { background: #78350f; color: #fde68a; }
.pos-etc { background: #334155; color: #e2e8f0; }
.tb-dup { font-size: 10px; font-weight: 800; padding: 1px 6px; border-radius: 999px; background: rgba(56,189,248,0.18); color: #38bdf8; border: 1px solid rgba(56,189,248,0.4); }
.tb-u21 { font-size: 9.5px; font-weight: 800; padding: 1px 6px; border-radius: 4px; background: rgba(250,204,21,0.18); color: #facc15; border: 1px solid rgba(250,204,21,0.45); }
.tb-stepup { font-size: 9.5px; font-weight: 800; padding: 1px 6px; border-radius: 4px; background: rgba(16,185,129,0.2); color: #34d399; border: 1px solid rgba(16,185,129,0.45); display: inline-block; margin-top: 3px; }
.tb-agent-pill { font-size: 9.5px; font-weight: 800; padding: 1px 6px; border-radius: 4px; background: rgba(245,158,11,0.18); color: #fbbf24; border: 1px solid rgba(245,158,11,0.45); }
.tb-clause { font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 4px; background: rgba(168,85,247,0.2); color: #d8b4fe; border: 1px solid rgba(168,85,247,0.45); display: inline-block; margin-top: 3px; margin-right: 3px; }
.tb-route { display: flex; flex-direction: column; gap: 2px; font-size: 12.5px; color: #cbd5e1; }
.tb-route-main { display: flex; align-items: center; gap: 5px; flex-wrap: wrap; }
.tb-logo { width: 21px; height: 21px; object-fit: contain; vertical-align: middle; }
.tb-arrow { color: #10b981; font-weight: 900; }
.tb-badge { display: inline-block; font-size: 11px; font-weight: 800; padding: 3px 8px; border-radius: 6px; text-align: center; width: fit-content; }
.st-official { background: #065f46; color: #6ee7b7; border: 1px solid #059669; }
.st-imminent { background: #7c2d12; color: #fdba74; border: 1px solid #ea580c; }
.st-nego { background: #1e3a8a; color: #93c5fd; border: 1px solid #2563eb; }
.st-deny { background: #7f1d1d; color: #fca5a5; border: 1px solid #dc2626; }
.st-rumor { background: #334155; color: #cbd5e1; border: 1px solid #475569; }
.tb-prob-wrap { display: flex; flex-direction: column; gap: 3px; }
.tb-prob-top { display: flex; justify-content: space-between; font-size: 11px; font-weight: 800; }
.tb-prob-track { width: 100%; height: 6px; background: #1e293b; border-radius: 999px; overflow: hidden; }
.tb-prob-fill { height: 100%; border-radius: 999px; }
.tb-fee { font-size: 12px; color: #38bdf8; font-weight: 600; line-height: 1.3; }
.tb-date { font-size: 11.5px; color: #94a3b8; white-space: nowrap; }
.tb-head { font-size: 12.5px; color: #cbd5e1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tb-body { margin-top: 10px; padding-top: 10px; border-top: 1px solid #1e293b; font-size: 13px; line-height: 1.65; color: #cbd5e1; }
.tb-agent-box { margin-top: 9px; padding: 8px 11px; background: rgba(245,158,11,0.12); border-left: 3px solid #f59e0b; border-radius: 6px; font-size: 12.5px; color: #fde68a; }
.tb-extra { margin-top: 9px; padding: 8px 11px; background: rgba(30,41,59,0.55); border-left: 3px solid #38bdf8; border-radius: 6px; font-size: 12px; color: #cbd5e1; }
.tb-extra a { color: #38bdf8; text-decoration: none; }
.tb-meta { margin-top: 8px; font-size: 12px; color: #94a3b8; display: flex; gap: 14px; align-items: center; flex-wrap: wrap; }
.tb-meta a { color: #38bdf8; text-decoration: none; font-weight: 700; }
.tb-meta a:hover { text-decoration: underline; }
</style>"""

def _extract_pos_badge(pos_text: str) -> str:
    t = (pos_text or "").upper()
    if any(k in t for k in ["FW", "ST", "CF", "LW", "RW", "공격", "스트라이커", "윙"]):
        return '<span class="tb-pos pos-fw">FW</span>'
    if any(k in t for k in ["MF", "CM", "CDM", "CAM", "미드필더"]):
        return '<span class="tb-pos pos-mf">MF</span>'
    if any(k in t for k in ["DF", "CB", "LB", "RB", "수비", "풀백"]):
        return '<span class="tb-pos pos-df">DF</span>'
    if any(k in t for k in ["GK", "골키퍼"]):
        return '<span class="tb-pos pos-gk">GK</span>'
    return '<span class="tb-pos pos-etc">PL</span>'

def _stage_badge_html(stage: str) -> str:
    s = stage or "관심"
    if any(k in s for k in ["일축", "오보", "부인"]):
        return '<span class="tb-badge st-deny">🚫 루머 일축</span>'
    if any(k in s for k in ["확정", "오피셜", "Official"]):
        return '<span class="tb-badge st-official">오피셜</span>'
    if any(k in s for k in ["임박", "Here we go", "합의"]):
        return '<span class="tb-badge st-imminent">이적 임박</span>'
    if any(k in s for k in ["오퍼", "협상", "제안"]):
        return '<span class="tb-badge st-nego">협상 중</span>'
    return f'<span class="tb-badge st-rumor">{s_esc(s)}</span>'

def _clause_badges_html(clauses: list) -> str:
    if not clauses:
        return ""
    return "".join([f'<span class="tb-clause">📑 {s_esc(c)}</span>' for c in clauses[:3]])

def _prob_gauge_html(pct: int, lbl: str, clr: str) -> str:
    return (
        f'<div class="tb-prob-wrap">'
        f'<div class="tb-prob-top"><span style="color:{clr};">{pct}%</span><span style="color:#94a3b8;font-size:10px;">{s_esc(lbl)}</span></div>'
        f'<div class="tb-prob-track"><div class="tb-prob-fill" style="width:{pct}%;background:{clr};"></div></div>'
        f'</div>'
    )

def _detect_league(from_club: str, to_club: str) -> str:
    combined = f"{from_club} {to_club}"
    for club, league in CLUB_LEAGUE_MAP.items():
        if club in combined:
            return league
    return "기타"

def _club_with_logo_b64(club_name: str, glogos: dict, size: int = 21) -> str:
    name = (club_name or "미정").strip()
    l_bytes = get_logo_by_name(name, glogos)
    img = f'<img class="tb-logo" style="width:{size}px;height:{size}px;" src="data:image/png;base64,{base64.b64encode(l_bytes).decode()}" alt="">' if l_bytes else ""
    return f"<span>{s_esc(name)}</span>{img}"

def _norm_club(name: str) -> str:
    return re.sub(r"\s+", "", (name or "").strip()).lower()

def _tier_num_from_str(t_str: str) -> int:
    s = str(t_str or "")
    if "1" in s: return 1
    if "2" in s: return 2
    return 3

def _is_clean_transfer_fields(player_name: str, from_club: str, to_club: str, stage: str) -> bool:
    """단일 선수 + 구체적 영입 구단 + 비재계약 여부 판별 (루머 일축은 허용)"""
    p = (player_name or "").strip()
    f_c = (from_club or "").strip()
    t_c = (to_club or "").strip()
    stg = (stage or "").strip()

    if any(k in stg for k in ("재계약", "연장", "잔류")):
        return False
    if not p or len(p) < 2 or any(k in p for k in (",", "/", "·", " 외", "다수", "여러", "미상", "불명", "미정", "없음", "해당", "선수명", "비공개")):
        return False
    if not t_c or len(t_c) < 2 or any(k in t_c for k in (
        "미정", "미상", "불명", "잔류", "이적 불가", "없음", "해당", "비공개",
        "영입구단", "영입 구단", "유럽", "사우디", "복수", "다수", "여러", "타 구단", "빅클럽"
    )):
        return False
    if f_c and _norm_club(f_c) == _norm_club(t_c):
        return False
    return True

def _estimate_span_days(player_name: str, hist_index: list) -> int:
    """누적 기록(루머+1년 아카이브)에서 해당 선수의 보도 지속 일수 추정"""
    if not player_name or not hist_index:
        return 1
    parts = [w for w in player_name.strip().split() if len(w) >= 2]
    key_ko = parts[-1] if parts else player_name.strip()
    dts = []
    for hi in hist_index:
        raw = hi.get("raw") or {}
        if key_ko in str(raw.get("한글제목", "")) and hi.get("dt"):
            dts.append(hi["dt"])
    if len(dts) >= 2:
        return max(1, (max(dts) - min(dts)).days + 1)
    return 1

def _deduplicate_board_items(items: list, hist_index: list = None) -> list:
    """동일 선수 중복 자동 묶기 + 성사 확률·특수조항·에이전트·U-21 병합"""
    groups = {}
    order = []
    for it in items:
        key = re.sub(r"\s+", "", (it.get("player") or "").strip()).lower()
        if not key:
            key = it.get("link") or str(len(order))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(it)

    merged = []
    for key in order:
        grp = groups[key]
        def _rank_item(x):
            stg = x.get("stage", "")
            sr = 6 if (any(k in stg for k in ("일축", "오보")) and x.get("tier_num", 3) == 1) else (
                5 if any(k in stg for k in ("확정", "오피셜")) else (
                4 if "임박" in stg else (3 if any(k in stg for k in ("오퍼", "협상")) else 1))
            )
            return (x.get("tier_num", 3), -sr, -(int(re.sub(r"\D", "", x.get("saved_full", "0")) or "0")))

        sorted_grp = sorted(grp, key=_rank_item)
        rep = dict(sorted_grp[0])
        rep["extra_reports"] = sorted_grp[1:]
        all_srcs = list(dict.fromkeys([x["source"] for x in sorted_grp if x.get("source")]))
        rep["merged_source_lbl"] = ", ".join(all_srcs[:3]) + (f" 외 {len(all_srcs)-3}곳" if len(all_srcs) > 3 else "")
        merged_clauses = list(rep.get("clauses") or [])
        for ex in sorted_grp[1:]:
            for cl in (ex.get("clauses") or []):
                if cl not in merged_clauses:
                    merged_clauses.append(cl)
            if not rep.get("agency") and ex.get("agency"):
                rep["agency"] = ex["agency"]
            if not rep.get("agent_connection") and ex.get("agent_connection"):
                rep["agent_connection"] = ex["agent_connection"]
            if not rep.get("is_u21") and ex.get("is_u21"):
                rep["is_u21"], rep["u21_age"] = ex["is_u21"], ex["u21_age"]
        rep["clauses"] = merged_clauses[:4]
        span_d = _estimate_span_days(rep["player"], hist_index or [])
        pct, lbl, clr = calc_transfer_probability(rep["tier_num"], rep["stage"], len(all_srcs), span_d)
        rep["prob_pct"], rep["prob_lbl"], rep["prob_clr"], rep["span_days"] = pct, lbl, clr, span_d
        merged.append(rep)
    return merged

def render_board_png_export(filtered_items: list, glogos: dict, selected_date: str = "", custom_title: str = ""):
    """카페 PC 가로형 / 모바일 4:5 세로형 / 인스타 1:1 카드뉴스 PNG 생성기"""
    date_lbl = selected_date.replace("-", ".") if selected_date else datetime.now(KST).strftime("%Y.%m.%d")
    board_title = custom_title or "⚽ 유럽 축구 이적시장 핵심 현황판"
    mobile_title = custom_title or "⚽ 오늘의 이적시장 요약"

    fmt_mode = st.radio(
        "📐 이미지 비율 선택",
        ["🖥️ PC 카페 가로형 (최대 12건)", "📱 모바일 세로형 4:5 (카드당 5건)", "🟦 인스타 정사각형 1:1 (카드당 4건)"],
        horizontal=True,
        key="tb_png_fmt",
    )

    if fmt_mode.startswith("🖥️"):
        rows_png = []
        for it in filtered_items[:12]:
            dup_b = f'<span class="p-dup">+{len(it.get("extra_reports", []))}매체</span>' if it.get("extra_reports") else ""
            u21_b = '<span class="p-u21">🌟 U-21</span>' if it.get("is_u21") else ""
            ag_b = '<span class="p-ag">🤝 커넥션</span>' if it.get("agent_connection") else ""
            step_b = f'<div><span class="p-step">🚀 {s_esc(it["stepup_lbl"])}</span></div>' if it.get("is_stepup") else ""
            cl_html = "".join([f'<span class="p-cl">📑 {s_esc(c)}</span>' for c in (it.get("clauses") or [])[:2]])
            rows_png.append(
                f'<div class="p-row">'
                f'<div class="p-player">{_extract_pos_badge(it["pos_text"])}<span>{s_esc(it["player"])}</span>{u21_b}{ag_b}{dup_b}</div>'
                f'<div class="p-route"><div>{_club_with_logo_b64(it["from_c"], glogos, 19)} <span class="p-arrow">➔</span> {_club_with_logo_b64(it["to_c"], glogos, 19)}</div>{step_b}</div>'
                f'<div>{_stage_badge_html(it["stage"])}</div>'
                f'<div>{_prob_gauge_html(it["prob_pct"], it["prob_lbl"], it["prob_clr"])}</div>'
                f'<div class="p-fee">{s_esc(it["fee_krw"])}{("<div>" + cl_html + "</div>") if cl_html else ""}</div>'
                f'<div class="p-head">{s_esc(it["headline"])}</div>'
                f'</div>'
            )
        h_est = min(960, 195 + len(rows_png) * 70)
        components.html(f"""<!DOCTYPE html><html><head><meta charset="utf-8">
        <script src="https://cdn.jsdelivr.net/npm/html2canvas@1.4.1/dist/html2canvas.min.js"></script>
        <style>
          body{{margin:0;padding:6px;background:transparent;font-family:-apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;color:#f8fafc;}}
          .board{{background:linear-gradient(160deg,#0b1120 0%,#111c33 100%);border:1px solid #1e293b;border-radius:16px;padding:20px;max-width:980px;}}
          .b-hdr{{display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;padding-bottom:10px;border-bottom:1px solid #1e293b;}}
          .b-ttl{{font-size:18px;font-weight:900;color:#fff;}}
          .b-sub{{font-size:12px;color:#38bdf8;font-weight:700;}}
          .p-row{{display:grid;grid-template-columns:1.5fr 2.05fr 0.88fr 0.95fr 1.35fr 2.1fr;align-items:center;gap:9px;padding:10px 12px;background:rgba(15,23,42,0.85);border:1px solid #1e293b;border-radius:10px;margin-bottom:7px;}}
          .p-player{{display:flex;align-items:center;gap:5px;font-weight:800;font-size:13px;color:#fff;flex-wrap:wrap;}}
          .p-dup{{font-size:9.5px;padding:1px 5px;border-radius:999px;background:rgba(56,189,248,0.2);color:#38bdf8;}}
          .p-u21{{font-size:9px;font-weight:800;padding:1px 5px;border-radius:4px;background:rgba(250,204,21,0.2);color:#facc15;}}
          .p-ag{{font-size:9px;font-weight:800;padding:1px 5px;border-radius:4px;background:rgba(245,158,11,0.2);color:#fbbf24;}}
          .p-step{{font-size:9px;font-weight:800;padding:1px 5px;border-radius:4px;background:rgba(16,185,129,0.22);color:#34d399;display:inline-block;margin-top:3px;}}
          .p-cl{{font-size:9.5px;font-weight:700;padding:1px 5px;border-radius:4px;background:rgba(168,85,247,0.22);color:#d8b4fe;margin-right:3px;display:inline-block;margin-top:3px;}}
          .tb-pos{{font-size:10px;font-weight:800;padding:2px 5px;border-radius:4px;min-width:25px;text-align:center;}}
          .pos-fw{{background:#7f1d1d;color:#fecaca;}}.pos-mf{{background:#14532d;color:#bbf7d0;}}.pos-df{{background:#1e3a8a;color:#bfdbfe;}}.pos-gk{{background:#78350f;color:#fde68a;}}.pos-etc{{background:#334155;color:#e2e8f0;}}
          .p-route{{display:flex;flex-direction:column;font-size:12px;color:#e2e8f0;}}
          .tb-logo{{object-fit:contain;vertical-align:middle;}}
          .p-arrow{{color:#10b981;font-weight:900;}}
          .tb-badge{{display:inline-block;font-size:10px;font-weight:800;padding:3px 7px;border-radius:6px;}}
          .st-official{{background:#065f46;color:#6ee7b7;}}.st-imminent{{background:#7c2d12;color:#fdba74;}}.st-nego{{background:#1e3a8a;color:#93c5fd;}}.st-deny{{background:#7f1d1d;color:#fca5a5;}}.st-rumor{{background:#334155;color:#cbd5e1;}}
          .tb-prob-wrap{{display:flex;flex-direction:column;gap:3px;}}
          .tb-prob-top{{display:flex;justify-content:space-between;font-size:10.5px;font-weight:800;}}
          .tb-prob-track{{width:100%;height:5px;background:#1e293b;border-radius:999px;overflow:hidden;}}
          .tb-prob-fill{{height:100%;border-radius:999px;}}
          .p-fee{{font-size:11px;color:#38bdf8;font-weight:600;line-height:1.3;}}
          .p-head{{font-size:11.5px;color:#cbd5e1;line-height:1.35;}}
          .btn{{margin-top:10px;background:#2563eb;color:#fff;border:none;border-radius:8px;padding:9px 18px;font-size:13px;font-weight:800;cursor:pointer;}}
        </style></head><body>
          <div id="cafe-board" class="board">
            <div class="b-hdr">
              <div class="b-ttl">{s_esc(board_title)}</div>
              <div class="b-sub">{date_lbl} 기준 · {len(rows_png)}건</div>
            </div>
            {"".join(rows_png)}
          </div>
          <button class="btn" onclick="html2canvas(document.getElementById('cafe-board'),{{backgroundColor:'#0b1120',scale:2}}).then(c=>{{const a=document.createElement('a');a.download='transfer_board_pc_{date_lbl}.png';a.href=c.toDataURL();a.click();}})">📸 PC 카페용 가로 보드 PNG 저장</button>
        </body></html>""", height=h_est, scrolling=True)
    else:
        is_portrait = fmt_mode.startswith("📱")
        per_page = 5 if is_portrait else 4
        total_pages = max(1, (len(filtered_items) + per_page - 1) // per_page)
        page_idx = 1
        if total_pages > 1:
            page_idx = st.selectbox(
                "📄 카드뉴스 페이지 선택",
                list(range(1, total_pages + 1)),
                format_func=lambda p: f"{p} / {total_pages} 페이지 ({(p-1)*per_page+1}~{min(p*per_page, len(filtered_items))}번)",
                key=f"tb_card_page_{per_page}",
            )
        chunk = filtered_items[(page_idx - 1) * per_page : page_idx * per_page]
        card_w = 540
        card_min_h = 710 if is_portrait else 570
        cards_html = []
        for it in chunk:
            src_txt = it.get("merged_source_lbl") or it.get("source", "")
            u21_b = '<span class="m-u21">🌟 U-21</span>' if it.get("is_u21") else ""
            step_b = f'<span class="m-step">🚀 {s_esc(it["stepup_lbl"])}</span>' if it.get("is_stepup") else ""
            ag_b = f'<span class="m-ag">🤝 {s_esc(it["agency"].split("(")[0].strip())}</span>' if it.get("agent_connection") and it.get("agency") else ""
            cl_html = "".join([f'<span class="m-cl">📑 {s_esc(c)}</span>' for c in (it.get("clauses") or [])[:2]])
            cards_html.append(
                f'<div class="m-item">'
                f'<div class="m-top">'
                f'<div class="m-pl">{_extract_pos_badge(it["pos_text"])}<span>{s_esc(it["player"])}</span>{u21_b}{step_b}{ag_b}{cl_html}</div>'
                f'<div style="display:flex;align-items:center;gap:6px;">'
                f'<span class="m-prob" style="color:{it["prob_clr"]};border-color:{it["prob_clr"]};">{it["prob_pct"]}%</span>'
                f'{_stage_badge_html(it["stage"])}</div>'
                f'</div>'
                f'<div class="m-mid">'
                f'<div class="m-route">{_club_with_logo_b64(it["from_c"], glogos, 20)} <span class="p-arrow">➔</span> {_club_with_logo_b64(it["to_c"], glogos, 20)}</div>'
                f'<div class="m-fee">💰 {s_esc(it["fee_krw"])}</div>'
                f'</div>'
                f'<div class="m-hd">{s_esc(it["headline"])} <span class="m-src">({s_esc(src_txt)})</span></div>'
                f'</div>'
            )
        tag_lbl = "4x5" if is_portrait else "1x1"
        components.html(f"""<!DOCTYPE html><html><head><meta charset="utf-8">
        <script src="https://cdn.jsdelivr.net/npm/html2canvas@1.4.1/dist/html2canvas.min.js"></script>
        <style>
          body{{margin:0;padding:6px;background:transparent;font-family:-apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;color:#f8fafc;}}
          .m-card{{width:{card_w}px;min-height:{card_min_h}px;box-sizing:border-box;background:linear-gradient(165deg,#091022 0%,#12203e 55%,#0b1329 100%);border:2px solid #1e3a8a;border-radius:18px;padding:22px;display:flex;flex-direction:column;justify-content:space-between;}}
          .m-hdr{{display:flex;justify-content:space-between;align-items:flex-end;padding-bottom:12px;margin-bottom:12px;border-bottom:1px solid rgba(56,189,248,0.28);}}
          .m-eye{{font-size:11px;font-weight:800;color:#38bdf8;letter-spacing:1px;margin-bottom:3px;}}
          .m-ttl{{font-size:19px;font-weight:900;color:#fff;}}
          .m-pg{{font-size:12px;font-weight:800;color:#94a3b8;background:#1e293b;padding:4px 10px;border-radius:999px;}}
          .m-list{{display:flex;flex-direction:column;gap:9px;flex:1;}}
          .m-item{{background:rgba(15,23,42,0.88);border:1px solid #1e293b;border-radius:12px;padding:10px 13px;}}
          .m-top{{display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;gap:6px;}}
          .m-pl{{display:flex;align-items:center;gap:5px;font-size:14.5px;font-weight:900;color:#fff;flex-wrap:wrap;}}
          .m-u21{{font-size:9px;font-weight:800;padding:1px 5px;border-radius:4px;background:rgba(250,204,21,0.2);color:#facc15;}}
          .m-step{{font-size:9px;font-weight:800;padding:1px 5px;border-radius:4px;background:rgba(16,185,129,0.22);color:#34d399;}}
          .m-ag{{font-size:9px;font-weight:800;padding:1px 5px;border-radius:4px;background:rgba(245,158,11,0.2);color:#fbbf24;}}
          .m-cl{{font-size:9.5px;font-weight:700;padding:1px 5px;border-radius:4px;background:rgba(168,85,247,0.22);color:#d8b4fe;}}
          .m-prob{{font-size:10.5px;font-weight:900;padding:2px 6px;border-radius:999px;border:1px solid;}}
          .m-mid{{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:5px;}}
          .m-route{{display:flex;align-items:center;gap:5px;font-size:12.5px;font-weight:700;color:#e2e8f0;}}
          .m-fee{{font-size:11.5px;font-weight:700;color:#38bdf8;}}
          .m-hd{{font-size:12px;color:#cbd5e1;line-height:1.4;}}
          .m-src{{color:#64748b;font-size:11px;}}
          .m-ftr{{margin-top:12px;padding-top:8px;border-top:1px solid #1e293b;display:flex;justify-content:space-between;font-size:11px;color:#64748b;font-weight:700;}}
          .tb-pos{{font-size:10px;font-weight:800;padding:2px 6px;border-radius:4px;min-width:25px;text-align:center;}}
          .pos-fw{{background:#7f1d1d;color:#fecaca;}}.pos-mf{{background:#14532d;color:#bbf7d0;}}.pos-df{{background:#1e3a8a;color:#bfdbfe;}}.pos-gk{{background:#78350f;color:#fde68a;}}.pos-etc{{background:#334155;color:#e2e8f0;}}
          .tb-logo{{object-fit:contain;vertical-align:middle;}}
          .p-arrow{{color:#10b981;font-weight:900;}}
          .tb-badge{{display:inline-block;font-size:10px;font-weight:800;padding:3px 7px;border-radius:6px;}}
          .st-official{{background:#065f46;color:#6ee7b7;}}.st-imminent{{background:#7c2d12;color:#fdba74;}}.st-nego{{background:#1e3a8a;color:#93c5fd;}}.st-deny{{background:#7f1d1d;color:#fca5a5;}}.st-rumor{{background:#334155;color:#cbd5e1;}}
          .btn{{margin-top:10px;background:#10b981;color:#0b1120;border:none;border-radius:8px;padding:9px 18px;font-size:13px;font-weight:900;cursor:pointer;}}
        </style></head><body>
          <div id="mobile-card" class="m-card">
            <div>
              <div class="m-hdr">
                <div><div class="m-eye">EUROPE TRANSFER DIGEST · {date_lbl}</div><div class="m-ttl">{s_esc(mobile_title)}</div></div>
                <div class="m-pg">{page_idx} / {total_pages}</div>
              </div>
              <div class="m-list">{"".join(cards_html)}</div>
            </div>
            <div class="m-ftr"><span>Tier 1 · 핵심 이적 브리핑</span><span>환산 기준: 1€≈1,500원 / 1£≈1,780원</span></div>
          </div>
          <button class="btn" onclick="html2canvas(document.getElementById('mobile-card'),{{backgroundColor:'#091022',scale:2}}).then(c=>{{const a=document.createElement('a');a.download='transfer_card_{tag_lbl}_p{page_idx}_{date_lbl}.png';a.href=c.toDataURL();a.click();}})">📱 모바일 카드뉴스 PNG 저장 ({page_idx}/{total_pages})</button>
        </body></html>""", height=card_min_h + 95, scrolling=True)

def render_board_blog_table(filtered_items: list, selected_date: str = "", gemini_key: str = "", ai_mode: str = "", custom_title: str = ""):
    """네이버 블로그·티스토리 저품질 방지용 표 (U-21·빅리그입성·에이전트 커넥션 포함)"""
    if selected_date and len(selected_date) == 10:
        date_kr = f"{selected_date[:4]}년 {int(selected_date[5:7])}월 {int(selected_date[8:10])}일"
    else:
        date_kr = datetime.now(KST).strftime("%Y년 %m월 %d일")

    copy_key = f"blog_copy_{selected_date or 'all'}_{len(filtered_items)}_{len(custom_title)}"
    bc1, bc2 = st.columns([1.8, 2.2])
    with bc1:
        if st.button("✨ AI 서론·결론·추천 제목 3개 새로 쓰기 (저품질 방지)", type="primary", use_container_width=True, key=f"btn_{copy_key}"):
            if not gemini_key:
                st.warning("사이드바에 Gemini API 키를 입력해 주세요.")
            else:
                with st.spinner("유사문서 방지용 자연어 서론·결론·제목 3개 생성 중..."):
                    gen, err = generate_board_blog_copy(gemini_key, ai_mode, filtered_items, date_kr, custom_title)
                    if gen:
                        st.session_state["board_blog_copy"] = gen
                        st.rerun()
                    else:
                        st.error(f"생성 실패: {err}")
    with bc2:
        st.caption("누를 때마다 현재 선수 목록에 맞춰 매번 다른 말투의 서론·마무리·검색 유입 제목 3개를 갈아 끼워줍니다.")

    ai_copy = st.session_state.get("board_blog_copy") or {}
    titles_list = s_list(ai_copy.get("titles"))
    default_intro = (
        f"오늘은 '{custom_title}' 주제로 주요 이적 동향 {min(len(filtered_items), 15)}건을 한눈에 정리해 보았습니다."
        if custom_title else
        f"{date_kr} 기준 유럽 축구 이적시장에서 공신력 있는 현지 매체들이 주목하고 있는 주요 이적 동향 {min(len(filtered_items), 15)}건을 한눈에 보기 쉽게 정리해 보았습니다."
    )
    intro_txt = s_str(ai_copy.get("intro"), default_intro + " 각 선수의 진행 단계와 성사 확률, 한화 환산 조건을 아래 표로 먼저 확인해 보세요.")
    outro_txt = s_str(ai_copy.get("outro"), "이적시장은 협상 조건과 구단 사정에 따라 빠르게 변수가 생기는 만큼, 추후 공식 발표나 추가 진전이 나오면 바로 업데이트해 드리겠습니다. 가장 기대되는 이적 소식이 있다면 댓글로 의견 남겨주세요!")
    tags_txt = s_str(ai_copy.get("hashtags"), "#해외축구 #유럽축구 #이적시장 #이적루머 #축구소식")

    if titles_list:
        title_box = "<p style='font-size:13px;color:#475569;background:#f8fafc;padding:9px 12px;border-radius:8px;margin:0 0 12px 0;'>" + "<br>".join([f"📌 <b>추천 제목 {i}:</b> {s_esc(t)}" for i, t in enumerate(titles_list[:3], 1)]) + "</p>"
    else:
        title_box = f"<p style='font-size:14.5px;font-weight:800;margin:0 0 8px 0;'>📌 {s_esc(custom_title)}</p>" if custom_title else ""

    trs = []
    for it in filtered_items[:15]:
        src_lbl = it.get("merged_source_lbl") or it["source"]
        u21_s = f"<br><span style='font-size:11px;color:#b45309;font-weight:800;'>[🌟 U-21 · {it['u21_age']}세]</span>" if it.get("is_u21") else ""
        step_s = f"<br><span style='font-size:11px;color:#059669;font-weight:800;'>[🚀 빅리그 입성: {s_esc(it['stepup_lbl'])}]</span>" if it.get("is_stepup") else ""
        cl_txt = f"<br><span style='font-size:11.5px;color:#7c3aed;font-weight:700;'>[특수조항: {s_esc(', '.join(it['clauses']))}]</span>" if it.get("clauses") else ""
        trs.append(
            f"<tr>"
            f"<td style='padding:8px 10px;border:1px solid #cbd5e1;font-weight:700;white-space:nowrap;'>{s_esc(it['player'])}{u21_s}</td>"
            f"<td style='padding:8px 10px;border:1px solid #cbd5e1;'>{s_esc(it['from_c'])} ➔ <b>{s_esc(it['to_c'])}</b>{step_s}</td>"
            f"<td style='padding:8px 10px;border:1px solid #cbd5e1;text-align:center;font-weight:700;'>{s_esc(it['stage'])}<br><span style='font-size:11.5px;color:{it['prob_clr']};'>({it['prob_pct']}%)</span></td>"
            f"<td style='padding:8px 10px;border:1px solid #cbd5e1;'>{s_esc(it['fee_krw'])}{cl_txt}</td>"
            f"<td style='padding:8px 10px;border:1px solid #cbd5e1;'>{s_esc(it['headline'])} <span style='color:#64748b;font-size:12px;'>({s_esc(src_lbl)})</span></td>"
            f"</tr>"
        )
    detail_blocks = []
    for idx, it in enumerate(filtered_items[:8], 1):
        ag_line = ""
        if it.get("agency"):
            ag_desc = f" — {s_esc(it['agent_connection'])}" if it.get("agent_connection") else ""
            ag_line = f"<p style='margin:0 0 8px 0;font-size:12.5px;color:#92400e;background:#fffbeb;padding:6px 10px;border-left:3px solid #f59e0b;'>🤝 <b>에이전트 커넥션:</b> {s_esc(it['agency'])}{ag_desc}</p>"
        detail_blocks.append(
            f"<p style='margin:10px 0 4px 0;font-weight:800;font-size:14px;'>{idx}. {s_esc(it['player'])} ({s_esc(it['from_c'])} ➔ {s_esc(it['to_c'])}) · {s_esc(it['fee_krw'])} · 성사 확률 {it['prob_pct']}%</p>"
            f"<p style='margin:0 0 6px 0;font-size:13.5px;line-height:1.65;color:#334155;'>{it['plain_summary']}</p>"
            f"{ag_line}"
        )
    components.html(f"""<!DOCTYPE html><html><head><meta charset="utf-8">
    <style>
      body{{margin:0;padding:4px;background:transparent;font-family:-apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;}}
      .wrap{{background:#ffffff;color:#1e293b;border-radius:12px;padding:20px;border:1px solid #cbd5e1;}}
      .btn{{margin-top:10px;background:#10b981;color:#fff;border:none;border-radius:8px;padding:9px 18px;font-size:13px;font-weight:800;cursor:pointer;}}
      .msg{{margin-left:10px;font-size:12px;color:#10b981;font-weight:700;}}
    </style></head><body>
      <div id="board-blog-wrap" class="wrap">
        {title_box}
        <p style="font-size:14px;line-height:1.7;margin:0 0 12px 0;">{s_esc(intro_txt)}</p>
        <table style="width:100%;border-collapse:collapse;font-size:13px;margin:10px 0 16px 0;border:1px solid #cbd5e1;">
          <thead>
            <tr style="background:#f1f5f9;">
              <th style="padding:9px;border:1px solid #cbd5e1;">선수명</th>
              <th style="padding:9px;border:1px solid #cbd5e1;">이적 경로</th>
              <th style="padding:9px;border:1px solid #cbd5e1;">단계 (확률)</th>
              <th style="padding:9px;border:1px solid #cbd5e1;">이적료 / 조항</th>
              <th style="padding:9px;border:1px solid #cbd5e1;">핵심 내용 (출처)</th>
            </tr>
          </thead>
          <tbody>{"".join(trs)}</tbody>
        </table>
        <p style="font-size:15px;font-weight:800;margin:14px 0 6px 0;">📌 주요 이슈 상세 체크포인트</p>
        {"".join(detail_blocks)}
        <p style="font-size:13.5px;background:#f8fafc;padding:11px 13px;border-left:4px solid #10b981;margin:14px 0 8px 0;line-height:1.6;">{s_esc(outro_txt)}</p>
        <p style="font-size:12px;color:#64748b;margin:0;">{s_esc(tags_txt)}</p>
      </div>
      <div><button class="btn" onclick="copyBoardBlog()">📋 블로그에 표 + 요약 그대로 복사 (외부링크 제거됨)</button><span id="bb-msg" class="msg"></span></div>
      <script>
        async function copyBoardBlog() {{
          const el = document.getElementById('board-blog-wrap');
          try {{
            await navigator.clipboard.write([new ClipboardItem({{'text/html': new Blob([el.innerHTML],{{type:'text/html'}}),'text/plain': new Blob([el.innerText],{{type:'text/plain'}})}})]);
            document.getElementById('bb-msg').innerText = '✅ 복사 완료! 네이버 블로그·티스토리에 Ctrl+V 하세요.';
          }} catch (e) {{
            const r = document.createRange(); r.selectNode(el); const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
            document.execCommand('copy'); s.removeAllRanges();
            document.getElementById('bb-msg').innerText = '✅ 복사 완료! 네이버 블로그·티스토리에 Ctrl+V 하세요.';
          }}
        }}
      </script>
    </body></html>""", height=590, scrolling=True)

def render_club_inout_board(parsed_items: list, glogos: dict):
    """구단별 IN / OUT / LINK 이적시장 현황판 (루머 일축 제외)"""
    active_items = [x for x in parsed_items if not any(k in x["stage"] for k in ("일축", "오보", "부인"))]
    club_cnt = Counter()
    club_display = {}
    for it in active_items:
        for c_name in (it["from_c"], it["to_c"]):
            nc = _norm_club(c_name)
            if nc and nc not in ("미정", "미상", "fa"):
                club_cnt[nc] += 1
                if nc not in club_display:
                    club_display[nc] = c_name.strip()
    if not club_cnt:
        st.info("구단별 현황판을 구성할 이적 데이터가 아직 부족합니다.")
        return

    ranked_clubs = [club_display[nc] for nc, _ in club_cnt.most_common()]
    c_sel1, c_sel2 = st.columns([1.4, 2.6])
    with c_sel1:
        sel_club = st.selectbox("🏟️ 현황판을 만들 구단 선택", ranked_clubs, key="tb_club_inout_sel")
    sel_norm = _norm_club(sel_club)

    in_list, out_list, link_list = [], [], []
    seen_in, seen_out, seen_link = set(), set(), set()
    for it in active_items:
        pk = re.sub(r"\s+", "", it["player"].lower())
        if _norm_club(it["to_c"]) == sel_norm:
            if any(k in it["stage"] for k in ("확정", "오피셜", "임박", "합의", "오퍼", "협상")):
                if pk not in seen_in: in_list.append(it); seen_in.add(pk)
            else:
                if pk not in seen_link: link_list.append(it); seen_link.add(pk)
        elif _norm_club(it["from_c"]) == sel_norm:
            if pk not in seen_out: out_list.append(it); seen_out.add(pk)

    with c_sel2:
        st.markdown(
            f"<div style='padding-top:28px;font-size:14px;font-weight:700;'>"
            f"🟢 영입 진행(IN): <span style='color:#10b981;'>{len(in_list)}명</span> &nbsp;|&nbsp; "
            f"🔴 이탈설(OUT): <span style='color:#f87171;'>{len(out_list)}명</span> &nbsp;|&nbsp; "
            f"🔵 영입 관심(LINK): <span style='color:#38bdf8;'>{len(link_list)}명</span></div>",
            unsafe_allow_html=True,
        )

    today_str = datetime.now(KST).strftime("%Y.%m.%d")
    club_logo = get_logo_by_name(sel_club, glogos)
    c_logo_html = f'<img src="data:image/png;base64,{base64.b64encode(club_logo).decode()}" style="width:44px;height:44px;object-fit:contain;" />' if club_logo else '<span style="font-size:32px;">🏟️</span>'

    def _sec_rows_png(lst, mode_tag):
        if not lst:
            return '<div class="io-empty">해당 항목 없음</div>'
        out = []
        for x in lst[:8]:
            opp = x["from_c"] if mode_tag in ("IN", "LINK") else x["to_c"]
            arrow = "◀" if mode_tag in ("IN", "LINK") else "➔"
            u21_m = '<span class="io-u21">U21</span>' if x.get("is_u21") else ""
            out.append(
                f'<div class="io-card">'
                f'<div class="io-top">{_extract_pos_badge(x["pos_text"])}<b>{s_esc(x["player"])}</b>{u21_m} {_stage_badge_html(x["stage"])}</div>'
                f'<div class="io-sub">{arrow} {s_esc(opp)} · <span style="color:#38bdf8;">{s_esc(x["fee_krw"])}</span></div>'
                f'</div>'
            )
        return "".join(out)

    max_len = max(len(in_list), len(out_list), len(link_list), 1)
    h_png = min(820, 210 + min(max_len, 8) * 66)
    components.html(f"""<!DOCTYPE html><html><head><meta charset="utf-8">
    <script src="https://cdn.jsdelivr.net/npm/html2canvas@1.4.1/dist/html2canvas.min.js"></script>
    <style>
      body{{margin:0;padding:6px;background:transparent;font-family:-apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;color:#f8fafc;}}
      .io-board{{background:linear-gradient(155deg,#0b1120 0%,#111d36 100%);border:1px solid #1e293b;border-radius:16px;padding:20px;max-width:940px;}}
      .io-hdr{{display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;padding-bottom:12px;border-bottom:1px solid #1e293b;}}
      .io-hl{{display:flex;align-items:center;gap:12px;}}
      .io-ttl{{font-size:20px;font-weight:900;color:#fff;}}
      .io-sub-h{{font-size:12px;color:#94a3b8;}}
      .io-grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;}}
      .io-col{{background:rgba(15,23,42,0.75);border:1px solid #1e293b;border-radius:12px;padding:12px;}}
      .io-ct{{font-size:13px;font-weight:900;margin-bottom:9px;padding-bottom:6px;border-bottom:1px solid #1e293b;}}
      .io-card{{background:#0f172a;border:1px solid #263449;border-radius:8px;padding:8px 10px;margin-bottom:7px;}}
      .io-top{{display:flex;align-items:center;gap:5px;font-size:13px;margin-bottom:4px;flex-wrap:wrap;}}
      .io-u21{{font-size:9px;font-weight:800;padding:1px 4px;border-radius:4px;background:rgba(250,204,21,0.2);color:#facc15;}}
      .io-sub{{font-size:11.5px;color:#cbd5e1;}}
      .io-empty{{font-size:12px;color:#64748b;text-align:center;padding:16px 0;}}
      .tb-pos{{font-size:9.5px;font-weight:800;padding:2px 5px;border-radius:4px;}}
      .pos-fw{{background:#7f1d1d;color:#fecaca;}}.pos-mf{{background:#14532d;color:#bbf7d0;}}.pos-df{{background:#1e3a8a;color:#bfdbfe;}}.pos-gk{{background:#78350f;color:#fde68a;}}.pos-etc{{background:#334155;color:#e2e8f0;}}
      .tb-badge{{display:inline-block;font-size:10px;font-weight:800;padding:2px 6px;border-radius:5px;}}
      .st-official{{background:#065f46;color:#6ee7b7;}}.st-imminent{{background:#7c2d12;color:#fdba74;}}.st-nego{{background:#1e3a8a;color:#93c5fd;}}.st-rumor{{background:#334155;color:#cbd5e1;}}
      .btn{{margin-top:10px;background:#2563eb;color:#fff;border:none;border-radius:8px;padding:9px 18px;font-size:13px;font-weight:800;cursor:pointer;}}
    </style></head><body>
      <div id="club-io-board" class="io-board">
        <div class="io-hdr">
          <div class="io-hl">{c_logo_html}<div><div class="io-ttl">{s_esc(sel_club)} 이적시장 IN / OUT / LINK</div><div class="io-sub-h">{today_str} 기준 · AI 분석 기반 현황판</div></div></div>
          <div style="font-size:12px;color:#38bdf8;font-weight:800;">IN {len(in_list)} · OUT {len(out_list)} · LINK {len(link_list)}</div>
        </div>
        <div class="io-grid">
          <div class="io-col"><div class="io-ct" style="color:#10b981;">🟢 IN (영입 확정 · 협상)</div>{_sec_rows_png(in_list, "IN")}</div>
          <div class="io-col"><div class="io-ct" style="color:#f87171;">🔴 OUT (방출 · 이탈설)</div>{_sec_rows_png(out_list, "OUT")}</div>
          <div class="io-col"><div class="io-ct" style="color:#38bdf8;">🔵 LINK (영입 관심 · 링크)</div>{_sec_rows_png(link_list, "LINK")}</div>
        </div>
      </div>
      <button class="btn" onclick="html2canvas(document.getElementById('club-io-board'),{{backgroundColor:'#0b1120',scale:2}}).then(c=>{{const a=document.createElement('a');a.download='club_inout_{s_esc(sel_club)}_{today_str}.png';a.href=c.toDataURL();a.click();}})">📸 {s_esc(sel_club)} IN/OUT/LINK PNG 저장</button>
    </body></html>""", height=h_png, scrolling=True)

    io_trs = []
    for cat_lbl, bg, lst in [("🟢 IN (영입)", "#ecfdf5", in_list), ("🔴 OUT (이탈)", "#fef2f2", out_list), ("🔵 LINK (관심)", "#eff6ff", link_list)]:
        for x in lst:
            io_trs.append(
                f"<tr>"
                f"<td style='padding:7px 9px;border:1px solid #cbd5e1;background:{bg};font-weight:800;white-space:nowrap;'>{cat_lbl}</td>"
                f"<td style='padding:7px 9px;border:1px solid #cbd5e1;font-weight:700;'>{s_esc(x['player'])}</td>"
                f"<td style='padding:7px 9px;border:1px solid #cbd5e1;'>{s_esc(x['from_c'])} ➔ <b>{s_esc(x['to_c'])}</b></td>"
                f"<td style='padding:7px 9px;border:1px solid #cbd5e1;text-align:center;'>{s_esc(x['stage'])}</td>"
                f"<td style='padding:7px 9px;border:1px solid #cbd5e1;'>{s_esc(x['fee_krw'])}</td>"
                f"<td style='padding:7px 9px;border:1px solid #cbd5e1;'>{s_esc(x['headline'])}</td>"
                f"</tr>"
            )
    components.html(f"""<!DOCTYPE html><html><head><meta charset="utf-8">
    <style>
      body{{margin:0;padding:4px;background:transparent;font-family:-apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;}}
      .wrap{{background:#ffffff;color:#1e293b;border-radius:12px;padding:18px;border:1px solid #cbd5e1;}}
      .btn{{margin-top:10px;background:#10b981;color:#fff;border:none;border-radius:8px;padding:9px 18px;font-size:13px;font-weight:800;cursor:pointer;}}
      .msg{{margin-left:10px;font-size:12px;color:#10b981;font-weight:700;}}
    </style></head><body>
      <div id="club-blog-io" class="wrap">
        <p style="font-size:14.5px;font-weight:800;margin:0 0 8px 0;">🏟️ {s_esc(sel_club)} 이적시장 IN / OUT / LINK 총정리 ({today_str} 기준)</p>
        <table style="width:100%;border-collapse:collapse;font-size:13px;margin:8px 0;border:1px solid #cbd5e1;">
          <thead><tr style="background:#f1f5f9;"><th style="padding:8px;border:1px solid #cbd5e1;">구분</th><th style="padding:8px;border:1px solid #cbd5e1;">선수명</th><th style="padding:8px;border:1px solid #cbd5e1;">이적 경로</th><th style="padding:8px;border:1px solid #cbd5e1;">단계</th><th style="padding:8px;border:1px solid #cbd5e1;">이적료/조건</th><th style="padding:8px;border:1px solid #cbd5e1;">핵심 요약</th></tr></thead>
          <tbody>{"".join(io_trs) if io_trs else "<tr><td colspan='6' style='padding:12px;text-align:center;'>데이터 없음</td></tr>"}</tbody>
        </table>
      </div>
      <div><button class="btn" onclick="copyClubIO()">📋 블로그용 구단 IN/OUT/LINK 표 그대로 복사</button><span id="cio-msg" class="msg"></span></div>
      <script>
        async function copyClubIO() {{
          const el = document.getElementById('club-blog-io');
          try {{
            await navigator.clipboard.write([new ClipboardItem({{'text/html': new Blob([el.innerHTML],{{type:'text/html'}}),'text/plain': new Blob([el.innerText],{{type:'text/plain'}})}})]);
            document.getElementById('cio-msg').innerText = '✅ 복사 완료! 블로그 에디터에 Ctrl+V 하세요.';
          }} catch (e) {{
            const r = document.createRange(); r.selectNode(el); const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
            document.execCommand('copy'); s.removeAllRanges();
            document.getElementById('cio-msg').innerText = '✅ 복사 완료! 블로그 에디터에 Ctrl+V 하세요.';
          }}
        }}
      </script>
    </body></html>""", height=340, scrolling=True)

def render_media_accuracy_report(ai_rows: list, hist_index: list):
    """기자·언론사별 이적설 적중률 성적표 (누적 루머·1년 아카이브·AI분석 교차 집계 + PNG + 블로그표)"""
    if not hist_index and not ai_rows:
        st.info("구글 시트에 누적된 루머 및 AI 분석 기록이 쌓이면 언론사·기자별 적중률 성적표가 자동 집계됩니다.")
        return

    mode_opt = st.radio("📊 집계 기준", ["📰 언론사별 성적표", "🎙️ 1~3티어 기자별 성적표"], horizontal=True, key="acc_mode")
    by_journo = mode_opt.startswith("🎙️")

    confirmed_issues, denied_issues = [], []
    for hi in (hist_index or []):
        stg = hi.get("stage", "")
        if any(k in stg for k in ("확정", "오피셜", "임박")):
            confirmed_issues.append((hi.get("tokens", set()), hi.get("clubs", set())))
        elif any(k in stg for k in ("일축", "오보", "부인")):
            denied_issues.append((hi.get("tokens", set()), hi.get("clubs", set())))

    def _matches_any(toks: set, clubs: set, pool: list) -> bool:
        if not toks:
            return False
        for pt, pc in pool:
            sh = toks & pt
            if len(sh) >= 2 or (bool(clubs & pc) and len(sh) >= 1):
                return True
        return False

    stats = {}
    def _ensure(name: str, tier_lbl: str):
        if name not in stats:
            stats[name] = {
                "name": name, "tier": tier_lbl or "Tier 2",
                "total": 0, "hit": 0, "denied_miss": 0, "factcheck": 0, "official": 0
            }
        return stats[name]

    for hi in (hist_index or []):
        raw = hi.get("raw") or {}
        key_name = (raw.get("기자") or "").strip() if by_journo else (raw.get("언론사") or "").strip()
        if not key_name:
            continue
        st_row = _ensure(key_name, raw.get("티어", "Tier 2"))
        st_row["total"] += 1
        stg = hi.get("stage", "")
        if any(k in stg for k in ("일축", "오보", "부인")):
            st_row["factcheck"] += 1
        elif any(k in stg for k in ("확정", "오피셜", "임박")):
            st_row["official"] += 1
            st_row["hit"] += 1
        else:
            if _matches_any(hi.get("tokens", set()), hi.get("clubs", set()), confirmed_issues):
                st_row["hit"] += 1
            elif _matches_any(hi.get("tokens", set()), hi.get("clubs", set()), denied_issues):
                st_row["denied_miss"] += 1

    for ar in (ai_rows or []):
        if by_journo:
            continue
        src = (ar.get("출처") or "").split(",")[0].strip()
        if not src:
            continue
        if src in stats:
            stg = ar.get("진행단계", "")
            if any(k in stg for k in ("일축", "오보", "부인")):
                stats[src]["factcheck"] += 1

    ranked = []
    for v in stats.values():
        if v["total"] < 2:
            continue
        decided = v["hit"] + v["denied_miss"]
        if decided > 0:
            acc_pct = int(round((v["hit"] / decided) * 100))
        else:
            t_base = 82 if "1" in v["tier"] else (62 if "2" in v["tier"] else 38)
            acc_pct = min(92, t_base + min(10, v["factcheck"] * 3))
        grade = "S" if acc_pct >= 85 else ("A" if acc_pct >= 70 else ("B" if acc_pct >= 50 else "C"))
        g_clr = "#10b981" if grade == "S" else ("#38bdf8" if grade == "A" else ("#f59e0b" if grade == "B" else "#ef4444"))
        v["acc_pct"], v["grade"], v["g_clr"] = acc_pct, grade, g_clr
        ranked.append(v)

    ranked.sort(key=lambda x: (x["acc_pct"], x["hit"], x["total"]), reverse=True)
    if not ranked:
        st.info("집계 가능한 최소 보도 건수(2건 이상)를 충족한 데이터가 아직 없습니다. 시트에 기록이 조금 더 쌓이면 자동으로 성적표가 완성됩니다.")
        return

    today_str = datetime.now(KST).strftime("%Y.%m.%d")
    ttl_lbl = "🎙️ 기자별 이적설 적중률 성적표" if by_journo else "📰 언론사별 이적설 적중률 성적표"
    png_rows = []
    blog_trs = []
    for idx_r, r in enumerate(ranked[:12], 1):
        png_rows.append(
            f'<div class="ac-row">'
            f'<div class="ac-rank">#{idx_r}</div>'
            f'<div class="ac-name"><b>{s_esc(r["name"])}</b> <span class="ac-t">{s_esc(r["tier"])}</span></div>'
            f'<div class="ac-num">{r["total"]}건</div>'
            f'<div class="ac-num" style="color:#10b981;">{r["hit"]}건</div>'
            f'<div class="ac-num" style="color:#f87171;">{r["denied_miss"]}건</div>'
            f'<div class="ac-num" style="color:#c084fc;">{r["factcheck"]}건</div>'
            f'<div class="ac-score"><span style="color:{r["g_clr"]};font-weight:900;">{r["acc_pct"]}%</span> '
            f'<span class="ac-gr" style="background:{r["g_clr"]};">{r["grade"]}</span></div>'
            f'</div>'
        )
        blog_trs.append(
            f"<tr>"
            f"<td style='padding:7px 9px;border:1px solid #cbd5e1;text-align:center;font-weight:800;'>{idx_r}</td>"
            f"<td style='padding:7px 9px;border:1px solid #cbd5e1;font-weight:700;'>{s_esc(r['name'])} ({s_esc(r['tier'])})</td>"
            f"<td style='padding:7px 9px;border:1px solid #cbd5e1;text-align:center;'>{r['total']}건</td>"
            f"<td style='padding:7px 9px;border:1px solid #cbd5e1;text-align:center;color:#059669;font-weight:700;'>{r['hit']}건</td>"
            f"<td style='padding:7px 9px;border:1px solid #cbd5e1;text-align:center;color:#dc2626;'>{r['denied_miss']}건</td>"
            f"<td style='padding:7px 9px;border:1px solid #cbd5e1;text-align:center;'>{r['factcheck']}건</td>"
            f"<td style='padding:7px 9px;border:1px solid #cbd5e1;text-align:center;font-weight:800;'>{r['acc_pct']}% ({r['grade']}등급)</td>"
            f"</tr>"
        )

    h_ac = min(820, 210 + len(png_rows) * 48)
    components.html(f"""<!DOCTYPE html><html><head><meta charset="utf-8">
    <script src="https://cdn.jsdelivr.net/npm/html2canvas@1.4.1/dist/html2canvas.min.js"></script>
    <style>
      body{{margin:0;padding:6px;background:transparent;font-family:-apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;color:#f8fafc;}}
      .ac-box{{background:linear-gradient(155deg,#0b1120 0%,#121e38 100%);border:1px solid #1e293b;border-radius:16px;padding:20px;max-width:920px;}}
      .ac-hdr{{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;padding-bottom:10px;border-bottom:1px solid #1e293b;}}
      .ac-cols{{display:grid;grid-template-columns:0.5fr 2.4fr 0.8fr 0.9fr 0.9fr 0.9fr 1.1fr;gap:8px;padding:6px 10px;font-size:11px;color:#94a3b8;font-weight:800;}}
      .ac-row{{display:grid;grid-template-columns:0.5fr 2.4fr 0.8fr 0.9fr 0.9fr 0.9fr 1.1fr;align-items:center;gap:8px;padding:9px 10px;background:rgba(15,23,42,0.85);border:1px solid #1e293b;border-radius:9px;margin-bottom:6px;font-size:12.5px;}}
      .ac-rank{{font-weight:900;color:#38bdf8;}}
      .ac-t{{font-size:10px;color:#94a3b8;background:#1e293b;padding:2px 6px;border-radius:5px;margin-left:4px;}}
      .ac-num{{text-align:center;font-weight:700;}}
      .ac-score{{display:flex;align-items:center;justify-content:flex-end;gap:6px;}}
      .ac-gr{{color:#0b1120;font-weight:900;font-size:11px;padding:2px 7px;border-radius:5px;}}
      .btn{{margin-top:10px;background:#2563eb;color:#fff;border:none;border-radius:8px;padding:9px 18px;font-size:13px;font-weight:800;cursor:pointer;}}
    </style></head><body>
      <div id="acc-board" class="ac-box">
        <div class="ac-hdr">
          <div style="font-size:18px;font-weight:900;">{ttl_lbl}</div>
          <div style="font-size:12px;color:#38bdf8;font-weight:700;">{today_str} 기준 · 1년 누적 추적 집계</div>
        </div>
        <div class="ac-cols"><div>순위</div><div>매체 / 기자</div><div style="text-align:center;">총 보도</div><div style="text-align:center;">성사·임박</div><div style="text-align:center;">오보(일축됨)</div><div style="text-align:center;">팩트체크</div><div style="text-align:right;">적중률/등급</div></div>
        {"".join(png_rows)}
      </div>
      <button class="btn" onclick="html2canvas(document.getElementById('acc-board'),{{backgroundColor:'#0b1120',scale:2}}).then(c=>{{const a=document.createElement('a');a.download='accuracy_report_{today_str}.png';a.href=c.toDataURL();a.click();}})">📸 적중률 성적표 PNG 저장</button>
    </body></html>""", height=h_ac, scrolling=True)

    components.html(f"""<!DOCTYPE html><html><head><meta charset="utf-8">
    <style>
      body{{margin:0;padding:4px;background:transparent;font-family:-apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;}}
      .wrap{{background:#ffffff;color:#1e293b;border-radius:12px;padding:18px;border:1px solid #cbd5e1;}}
      .btn{{margin-top:10px;background:#10b981;color:#fff;border:none;border-radius:8px;padding:9px 18px;font-size:13px;font-weight:800;cursor:pointer;}}
      .msg{{margin-left:10px;font-size:12px;color:#10b981;font-weight:700;}}
    </style></head><body>
      <div id="acc-blog" class="wrap">
        <p style="font-size:14.5px;font-weight:800;margin:0 0 8px 0;">{ttl_lbl} ({today_str} 누적 결산)</p>
        <p style="font-size:13px;color:#475569;margin:0 0 10px 0;">실제 오피셜·협상 임박 도달 여부와 1티어 루머 일축 기록을 교차 검증해 산출한 공신력 결산표입니다.</p>
        <table style="width:100%;border-collapse:collapse;font-size:13px;border:1px solid #cbd5e1;">
          <thead><tr style="background:#f1f5f9;"><th style="padding:8px;border:1px solid #cbd5e1;">순위</th><th style="padding:8px;border:1px solid #cbd5e1;">매체 / 기자</th><th style="padding:8px;border:1px solid #cbd5e1;">총 보도</th><th style="padding:8px;border:1px solid #cbd5e1;">성사·임박</th><th style="padding:8px;border:1px solid #cbd5e1;">오보(일축됨)</th><th style="padding:8px;border:1px solid #cbd5e1;">팩트체크</th><th style="padding:8px;border:1px solid #cbd5e1;">적중률/등급</th></tr></thead>
          <tbody>{"".join(blog_trs)}</tbody>
        </table>
      </div>
      <div><button class="btn" onclick="copyAcc()">📋 블로그용 적중률 성적표 그대로 복사</button><span id="acc-msg" class="msg"></span></div>
      <script>
        async function copyAcc() {{
          const el = document.getElementById('acc-blog');
          try {{
            await navigator.clipboard.write([new ClipboardItem({{'text/html': new Blob([el.innerHTML],{{type:'text/html'}}),'text/plain': new Blob([el.innerText],{{type:'text/plain'}})}})]);
            document.getElementById('acc-msg').innerText = '✅ 복사 완료! 블로그 에디터에 Ctrl+V 하세요.';
          }} catch (e) {{
            const r = document.createRange(); r.selectNode(el); const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
            document.execCommand('copy'); s.removeAllRanges();
            document.getElementById('acc-msg').innerText = '✅ 복사 완료! 블로그 에디터에 Ctrl+V 하세요.';
          }}
        }}
      </script>
    </body></html>""", height=390, scrolling=True)

def render_glossary_manager(gsheet_url: str, glossary_rows: list):
    """선수명·구단명 한글 표기 통일 사전 관리 UI (구글 시트 '표기사전' 탭 연동)"""
    st.subheader("📖 선수명 · 구단명 한글 표기 통일 사전")
    st.caption("AI가 기사마다 다르게 번역하는 선수명·구단명(예: `교케레스 → 요케레스`, `레알 마드리드 → 레알마드리드`)을 등록하면 보드 표시·중복 묶기·신규 저장 시 자동 통일됩니다.")

    gc1, gc2, gc3, gc4 = st.columns([0.9, 1.5, 1.5, 1.0])
    with gc1:
        g_cat = st.selectbox("구분", ["선수", "구단"], key="gl_cat")
    with gc2:
        g_raw = st.text_input("원본 표기 (바꿀 이름)", placeholder="예: 교케레스", key="gl_raw")
    with gc3:
        g_std = st.text_input("통일 표기 (표준 이름)", placeholder="예: 요케레스", key="gl_std")
    with gc4:
        st.write("")
        if st.button("➕ 사전에 저장", type="primary", use_container_width=True, key="gl_add_btn"):
            if not is_valid_webhook(gsheet_url):
                st.warning("구글 시트 웹 앱 URL이 필요합니다.")
            elif not g_raw.strip() or not g_std.strip():
                st.warning("원본 표기와 통일 표기를 모두 입력해 주세요.")
            else:
                if gsheet_save_glossary(gsheet_url, g_cat, g_raw, g_std):
                    st.success(f"✅ `{g_raw}` ➔ `{g_std}` 저장 완료!")
                    time.sleep(0.6)
                    st.rerun()
                else:
                    st.error("저장 실패: 최신 Code.gs(V8.8+) 새 버전 배포 여부를 확인해 주세요.")

    if glossary_rows:
        st.markdown(f"**💾 구글 시트 `표기사전` 등록 항목 ({len(glossary_rows)}건)**")
        del_opts = []
        del_map = {}
        for r in glossary_rows:
            lbl = f"[{r.get('구분','선수')}] {r.get('원본표기','')} ➔ {r.get('통일표기','')}"
            del_opts.append(lbl)
            del_map[lbl] = r.get("원본표기", "")
            st.markdown(f"- `{r.get('구분','선수')}` | {r.get('원본표기','')} ➔ **{r.get('통일표기','')}**")
        dc1, dc2 = st.columns([2.8, 1.2])
        with dc1:
            sel_dels = st.multiselect("삭제할 사전 항목 선택", del_opts, key="gl_del_sel")
        with dc2:
            st.write("")
            if st.button("🗑️ 선택 항목 삭제", disabled=(len(sel_dels) == 0), use_container_width=True, key="gl_del_btn"):
                cnt = gsheet_delete_glossary(gsheet_url, [del_map[x] for x in sel_dels])
                if cnt >= 0:
                    st.success(f"🗑️ {cnt}건 삭제 완료!")
                    time.sleep(0.6)
                    st.rerun()
    else:
        st.info("아직 시트에 직접 추가한 사전이 없습니다. 위 입력창에서 자주 흔들리는 선수명을 추가해 보세요. (기본 내장 구단·선수 사전 33종은 자동 적용 중)")

    with st.expander(f"📚 기본 내장 통일 사전 보기 ({len(DEFAULT_GLOSSARY)}종)"):
        st.markdown(" · ".join([f"`{r}➔{s}`" for _, r, s in DEFAULT_GLOSSARY]))

def render_transfer_board_tab(ai_rows: list, glogos: dict, all_enriched: list, gemini_key: str, ai_mode: str, gsheet_url: str, gmap: dict = None, hist_index: list = None):
    import calendar
    st.markdown(TRANSFER_BOARD_CSS, unsafe_allow_html=True)

    SKIP_TITLE_KW = (
        "gossip", "paper talk", "round-up", "roundup", "transfer news live",
        "latest transfer", "transfer rumours", "transfer rumors", "transfer tracker",
        "transfer window", "wishlist", "summer plans", "january plans", "and more",
        "who could", "five players", "four players", "three players", "top targets",
        "new deal", "new contract", "contract extension", "extend contract",
        "contract talks", "staying at", "not for sale",
    )

    def _should_skip_title(item: dict) -> bool:
        if item.get("stage") == "루머 일축":
            return False
        if item.get("stage") == "재계약 논의":
            return True
        tl = (item.get("title_en") or "").lower()
        if any(k in tl for k in SKIP_TITLE_KW):
            return True
        if tl.count(",") >= 2 or ";" in tl:
            return True
        return False

    def _is_valid_single_transfer(ai_res: dict) -> bool:
        if not isinstance(ai_res, dict):
            return False
        if ai_res.get("is_single_player_transfer") is False:
            return False
        return _is_clean_transfer_fields(
            s_str(ai_res.get("player_name")),
            s_str(ai_res.get("from_club")),
            s_str(ai_res.get("to_club")),
            s_str(ai_res.get("stage")),
        )

    skipped_links = st.session_state.setdefault("_batch_skipped_links", set())
    analyzed_links = {str(r.get("링크") or "").strip() for r in ai_rows} | set(st.session_state.get("ai_reports", {}).keys()) | skipped_links
    candidates = [
        it for it in all_enriched
        if it.get("link") and it["link"].strip() not in analyzed_links
        and not _should_skip_title(it)
        and (
            it.get("tier") == 1
            or any(k in str(it.get("stage", "")) for k in ["확정", "오피셜", "임박"])
            or (it.get("stage") == "루머 일축" and it.get("tier") in (1, 2))
        )
    ]

    b1, b2 = st.columns([1.6, 2.4])
    with b1:
        run_batch = st.button(
            f"🚀 주요 루머 5건 일괄 AI 분석 ({len(candidates)}건 대기)",
            disabled=(len(candidates) == 0),
            type="primary",
            use_container_width=True,
            key="btn_batch_ai_board",
        )
    with b2:
        if candidates:
            st.caption("단일 선수 이적설·1~2티어 루머 일축만 최대 5건 자동 분석합니다. (에이전트 커넥션·U-21·빅리그 입성·특수 조항 자동 추출)")
        else:
            st.caption("현재 대기 중인 미분석 주요 이적설이 없습니다.")

    if run_batch and candidates:
        if not gemini_key:
            st.warning("사이드바 또는 Secrets에 Gemini API 키를 입력해 주세요.")
        else:
            targets = candidates[:5]
            prog = st.progress(0, text="일괄 AI 분석 준비 중...")
            ok_cnt, skip_cnt = 0, 0
            for idx, item in enumerate(targets, start=1):
                title_short = (item.get("title_ko") or item.get("title_en") or "")[:36]
                prog.progress(idx / len(targets), text=f"[{idx}/{len(targets)}] 원문 분석·에이전시 조회 중: {title_short}...")
                try:
                    inf = fetch_article_body_enhanced(item["link"], item.get("summary_rss", ""))
                    ex_meta = f"{inf['method']} ({inf['chars']}자)"
                    ai_res, _ = analyze_article(gemini_key, ai_mode, item, inf["text"], ex_meta)
                    if ai_res:
                        ai_res = normalize_ai_with_glossary(ai_res, gmap) if gmap else ai_res
                        if _is_valid_single_transfer(ai_res):
                            if is_valid_webhook(gsheet_url):
                                ai_res["_sheet_saved"] = gsheet_save_ai_report(gsheet_url, item, ai_res, gmap)
                            st.session_state["ai_reports"][item["link"]] = ai_res
                            ok_cnt += 1
                        else:
                            skipped_links.add(item["link"].strip())
                            skip_cnt += 1
                except Exception:
                    pass
            prog.empty()
            msg = f"✅ {ok_cnt}건 보드 등록 완료!"
            if skip_cnt:
                msg += f" (재계약·미상·구단 미정·가십 {skip_cnt}건 자동 제외)"
            st.success(msg)
            time.sleep(1.0)
            st.rerun()

    st.divider()

    if not ai_rows:
        st.info("아직 `AI분석` 시트에 저장된 데이터가 없습니다. 위의 **[🚀 주요 루머 5건 일괄 AI 분석]** 버튼을 누르거나 메인 탭에서 개별 기사를 AI 분석하면 여기에 보드가 자동으로 채워집니다.")
        with st.expander("🖼️ 빈 보드 상태에서도 V9.0 썸네일 스튜디오 바로 열어보기"):
            render_thumbnail_studio_v9(glogos=glogos, widget_key="board_empty", mode="daily", board_items=[])
        return

    opt1, opt2 = st.columns(2)
    with opt1:
        hide_invalid = st.checkbox("🧹 선수 미상 · 영입 구단 미정 · 재계약 숨김", value=True, key="tb_hide_invalid")
    with opt2:
        dedup_players = st.checkbox("🔗 동일 선수 중복 자동 묶기 (표기 통일 사전 적용)", value=True, key="tb_dedup_players")

    rf1, rf2, rf3 = st.columns(3)
    with rf1:
        only_stepup = st.checkbox("🚀 중소리그 ➔ 빅5 입성만 보기", value=False, key="tb_only_stepup")
    with rf2:
        only_u21 = st.checkbox("🌟 U-21 유망주만 보기", value=False, key="tb_only_u21")
    with rf3:
        only_agent = st.checkbox("🤝 에이전트 커넥션만 보기", value=False, key="tb_only_agent")

    visible_rows = []
    for rep in ai_rows:
        p_norm = apply_glossary(rep.get("선수명", ""), gmap, "선수") if gmap else (rep.get("선수명") or "")
        f_norm = apply_glossary(rep.get("원소속", ""), gmap, "구단") if gmap else (rep.get("원소속") or "")
        t_norm = apply_glossary(rep.get("영입구단", ""), gmap, "구단") if gmap else (rep.get("영입구단") or "")
        if (not hide_invalid) or _is_clean_transfer_fields(p_norm, f_norm, t_norm, rep.get("진행단계", "")):
            c_rep = dict(rep)
            c_rep["_p_norm"], c_rep["_f_norm"], c_rep["_t_norm"] = p_norm or "선수 미상", f_norm or "미정", t_norm or "미정"
            visible_rows.append(c_rep)

    date_counts = Counter()
    for rep in visible_rows:
        d10 = (rep.get("저장시각") or "")[:10]
        if len(d10) == 10 and d10[4] == "-" and d10[7] == "-":
            date_counts[d10] += 1

    now_kst = datetime.now(KST)
    st.session_state.setdefault("tb_cal_year", now_kst.year)
    st.session_state.setdefault("tb_cal_month", now_kst.month)
    st.session_state.setdefault("tb_selected_date", "")
    sel_date = st.session_state["tb_selected_date"]

    cal_title = f"📅 날짜별 이적 달력 — 현재 선택: {sel_date} ({date_counts.get(sel_date, 0)}건)" if sel_date else f"📅 날짜별 이적 달력 — 전체 날짜 보기 ({len(visible_rows)}건 · 초록색 날짜 클릭)"
    with st.expander(cal_title, expanded=False):
        cy, cm = st.session_state["tb_cal_year"], st.session_state["tb_cal_month"]
        nav1, nav2, nav3, nav4 = st.columns([0.8, 1.6, 0.8, 1.4])
        with nav1:
            if st.button("◀ 이전 달", key="tb_prev_m", use_container_width=True):
                if cm == 1:
                    st.session_state["tb_cal_year"], st.session_state["tb_cal_month"] = cy - 1, 12
                else:
                    st.session_state["tb_cal_month"] = cm - 1
                st.rerun()
        with nav2:
            st.markdown(f"<div style='text-align:center;font-size:1.1rem;font-weight:800;padding-top:6px;'>{cy}년 {cm}월</div>", unsafe_allow_html=True)
        with nav3:
            if st.button("다음 달 ▶", key="tb_next_m", use_container_width=True):
                if cm == 12:
                    st.session_state["tb_cal_year"], st.session_state["tb_cal_month"] = cy + 1, 1
                else:
                    st.session_state["tb_cal_month"] = cm + 1
                st.rerun()
        with nav4:
            if st.button("🔄 전체 날짜 보기", key="tb_all_dates", type="primary" if not sel_date else "secondary", use_container_width=True):
                st.session_state["tb_selected_date"] = ""
                st.rerun()

        day_cols = st.columns(7)
        for idx_w, wd in enumerate(["일", "월", "화", "수", "목", "금", "토"]):
            clr = "#f87171" if idx_w == 0 else ("#60a5fa" if idx_w == 6 else "#94a3b8")
            day_cols[idx_w].markdown(f"<div style='text-align:center;font-size:12px;font-weight:800;color:{clr};'>{wd}</div>", unsafe_allow_html=True)

        cal_obj = calendar.Calendar(firstweekday=6)
        for week in cal_obj.monthdayscalendar(cy, cm):
            w_cols = st.columns(7)
            for i_d, d_num in enumerate(week):
                if d_num == 0:
                    w_cols[i_d].write("")
                else:
                    d_str = f"{cy:04d}-{cm:02d}-{d_num:02d}"
                    cnt = date_counts.get(d_str, 0)
                    is_sel = (sel_date == d_str)
                    if cnt > 0:
                        lbl = f"📌 {d_num} ({cnt})" if is_sel else f"🟢 {d_num} ({cnt})"
                        if w_cols[i_d].button(lbl, key=f"tb_d_{d_str}", type="primary" if is_sel else "secondary", use_container_width=True):
                            st.session_state["tb_selected_date"] = "" if is_sel else d_str
                            st.rerun()
                    else:
                        w_cols[i_d].button(f"{d_num}", key=f"tb_d_{d_str}", disabled=True, use_container_width=True)

    c1, c2, c3, c4, c5 = st.columns([1.1, 1.0, 1.0, 1.5, 0.75])
    with c1:
        stage_opt = st.selectbox("진행 단계", ["전체", "오피셜", "이적 임박", "협상 중", "관심 / 링크", "🚫 루머 일축"], key="tb_stage")
    with c2:
        league_opt = st.selectbox("리그 필터", ["전체", "EPL", "라리가", "세리에A", "분데스리가", "리그1", "기타"], key="tb_league")
    with c3:
        clause_opt = st.selectbox("특수 조항", ["전체"] + [lbl for lbl, _ in SPECIAL_CLAUSE_RULES], key="tb_clause")
    with c4:
        q = st.text_input("선수 / 구단 / 에이전시 검색", placeholder="예: 알라바, 멘데스, 스포르팅...", key="tb_query").strip().lower()

    all_parsed = []
    filtered_raw = []
    for rep in visible_rows:
        player = rep["_p_norm"]
        from_c = rep["_f_norm"]
        to_c = rep["_t_norm"]
        stage = rep.get("진행단계") or "관심"
        fee = rep.get("이적료") or "—"
        fee_krw = format_fee_with_krw(fee)
        saved_full = rep.get("저장시각") or ""
        saved_at = saved_full[:10]
        headline = rep.get("헤드라인") or ""
        source = rep.get("출처") or ""
        link = rep.get("링크") or ""
        tier_num = _tier_num_from_str(rep.get("티어", ""))
        league = _detect_league(from_c, to_c)

        pos_text, detail_lines, plain_pts, ai_clauses = "", [], [], []
        raw_ag, raw_ag_conn = "", ""
        raw_json = rep.get("분석JSON") or ""
        if raw_json:
            try:
                parsed = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
                pos_text = parsed.get("age_pos") or ""
                ai_clauses = parsed.get("clauses") or []
                raw_ag = s_str(parsed.get("agency"))
                raw_ag_conn = s_str(parsed.get("agent_connection"))
                for pt in s_list(parsed.get("summary_points")):
                    detail_lines.append(f"• {s_esc(pt)}")
                    plain_pts.append(s_esc(pt))
                if parsed.get("scout_comment"):
                    detail_lines.append(f"<br>💡 <b>관전 포인트:</b> {s_esc(parsed['scout_comment'])}")
                    plain_pts.append(s_esc(parsed["scout_comment"]))
            except Exception:
                pass

        is_u21, u21_age = extract_u21_info(pos_text)
        is_stepup, f_minor, t_big5 = detect_minor_to_big5(from_c, to_c)
        stepup_lbl = f"{f_minor}➔{t_big5}" if is_stepup else ""
        std_ag, pipe_note = match_agent_pipeline(raw_ag, to_c)
        ag_conn = raw_ag_conn or pipe_note

        clauses = extract_special_clauses(f"{fee} {headline} {' '.join(plain_pts)}", ai_clauses)
        span_d = _estimate_span_days(player, hist_index or [])
        prob_pct, prob_lbl, prob_clr = calc_transfer_probability(tier_num, stage, 1, span_d)
        detail_html = "<br>".join(detail_lines) if detail_lines else s_esc(headline)
        plain_summary = " ".join(plain_pts) if plain_pts else s_esc(headline)
        short_date = f"{int(saved_at[5:7])}월 {int(saved_at[8:10])}일" if len(saved_at) >= 10 and saved_at[5:7].isdigit() and saved_at[8:10].isdigit() else saved_at

        obj = {
            "player": player, "pos_text": pos_text, "from_c": from_c, "to_c": to_c,
            "stage": stage, "fee": fee, "fee_krw": fee_krw, "clauses": clauses,
            "is_u21": is_u21, "u21_age": u21_age,
            "is_stepup": is_stepup, "stepup_lbl": stepup_lbl,
            "agency": std_ag, "agent_connection": ag_conn,
            "prob_pct": prob_pct, "prob_lbl": prob_lbl, "prob_clr": prob_clr, "span_days": span_d,
            "saved_full": saved_full, "short_date": short_date, "headline": headline,
            "source": source, "link": link, "tier_num": tier_num, "league": league,
            "detail_html": detail_html, "plain_summary": plain_summary, "extra_reports": [],
        }
        all_parsed.append(obj)

        if sel_date and saved_at != sel_date:
            continue
        if only_stepup and not is_stepup:
            continue
        if only_u21 and not is_u21:
            continue
        if only_agent and not (ag_conn or std_ag):
            continue
        if stage_opt != "전체":
            if stage_opt == "🚫 루머 일축" and not any(k in stage for k in ["일축", "오보", "부인"]): continue
            elif stage_opt == "오피셜" and not any(k in stage for k in ["확정", "오피셜"]): continue
            elif stage_opt == "이적 임박" and not any(k in stage for k in ["임박", "합의"]): continue
            elif stage_opt == "협상 중" and not any(k in stage for k in ["오퍼", "협상"]): continue
            elif stage_opt == "관심 / 링크" and any(k in stage for k in ["확정", "오피셜", "임박", "합의", "오퍼", "협상", "일축", "오보", "부인"]): continue
        if league_opt != "전체" and league != league_opt:
            continue
        if clause_opt != "전체" and clause_opt not in clauses:
            continue
        if q and q not in f"{player} {from_c} {to_c} {headline} {source} {std_ag} {ag_conn} {stepup_lbl}".lower():
            continue
        filtered_raw.append(obj)

    filtered_items = _deduplicate_board_items(filtered_raw, hist_index) if dedup_players else filtered_raw
    with c5:
        st.metric("표시 건수", f"{len(filtered_items)}건")

    rows_html = []
    for it in filtered_items:
        extras = it.get("extra_reports", [])
        dup_badge = f'<span class="tb-dup">+{len(extras)}매체</span>' if extras else ""
        u21_badge = f'<span class="tb-u21" title="만 {it["u21_age"]}세 유망주">🌟 U-21</span>' if it.get("is_u21") else ""
        ag_pill = f'<span class="tb-agent-pill" title="{s_esc(it["agency"])}">🤝 커넥션</span>' if it.get("agent_connection") else ""
        step_badge = f'<div><span class="tb-stepup">🚀 빅리그 입성 ({s_esc(it["stepup_lbl"])})</span></div>' if it.get("is_stepup") else ""
        cl_html = _clause_badges_html(it.get("clauses"))
        agent_html = ""
        if it.get("agency"):
            ag_desc = f" — {s_esc(it['agent_connection'])}" if it.get("agent_connection") else ""
            agent_html = f'<div class="tb-agent-box">🤝 <b>에이전트 커넥션:</b> {s_esc(it["agency"])}{ag_desc}</div>'
        extra_html = ""
        if extras:
            ex_lines = "".join([
                f"<div>• <b>{s_esc(ex['source'])}</b> ({s_esc(ex['stage'])}) — "
                f"<a href='{s_esc(ex['link'])}' target='_blank'>{s_esc(ex['headline'])} ↗</a></div>"
                for ex in extras
            ])
            extra_html = f'<div class="tb-extra"><b>🔍 동일 선수 추가 보도 ({len(extras)}건):</b>{ex_lines}</div>'
        link_html = f'<a href="{s_esc(it["link"])}" target="_blank">원문 보기 ↗</a>' if it["link"] else ""
        src_disp = it.get("merged_source_lbl") or it["source"]

        row = (
            f'<details class="tb-row">'
            f'<summary class="tb-summary">'
            f'<div class="tb-player">{_extract_pos_badge(it["pos_text"])}<span>{s_esc(it["player"])}</span>{u21_badge}{ag_pill}{dup_badge}</div>'
            f'<div class="tb-route"><div class="tb-route-main">{_club_with_logo_b64(it["from_c"], glogos)} <span class="tb-arrow">➔</span> {_club_with_logo_b64(it["to_c"], glogos)}</div>{step_badge}</div>'
            f'<div>{_stage_badge_html(it["stage"])}</div>'
            f'<div>{_prob_gauge_html(it["prob_pct"], it["prob_lbl"], it["prob_clr"])}</div>'
            f'<div class="tb-fee">{s_esc(it["fee_krw"])}{("<div>" + cl_html + "</div>") if cl_html else ""}</div>'
            f'<div class="tb-date">{s_esc(it["short_date"])}</div>'
            f'<div class="tb-head" title="{s_esc(it["headline"])}">{s_esc(it["headline"])}</div>'
            f'</summary>'
            f'<div class="tb-body">'
            f'<div>{it["detail_html"]}</div>'
            f'{agent_html}'
            f'{extra_html}'
            f'<div class="tb-meta"><span>리그: <b>{s_esc(it["league"])}</b></span><span>성사 확률: <b style="color:{it["prob_clr"]};">{it["prob_pct"]}% ({s_esc(it["prob_lbl"])})</b></span><span>추적 기간: <b>{it["span_days"]}일</b></span><span>출처: <b>{s_esc(src_disp)}</b></span>{link_html}</div>'
            f'</div>'
            f'</details>'
        )
        rows_html.append(row)

    if not rows_html:
        st.warning("선택한 조건에 맞는 이적 기록이 없습니다.")
    else:
        st.markdown(f'<div class="tb-wrap">{"".join(rows_html)}</div>', unsafe_allow_html=True)

    # 🛒 보드 포스팅 장바구니
    export_items = filtered_items
    export_title = ""
    if only_stepup and only_u21:
        export_title = "🚀 중소리그 ➔ 빅5 리그 입성 U-21 유망주 이적설"
    elif only_stepup:
        export_title = "🚀 중소리그 ➔ 유럽 5대 빅리그 입성 레이더"
    elif only_u21:
        export_title = "🌟 유럽 이적시장 U-21 원더키드 유망주 특집"
    elif only_agent:
        export_title = "🤝 에이전트 커넥션 주목 이적설 모음"

    if filtered_items:
        st.write("")
        cart_opts = []
        cart_map = {}
        for idx_c, it in enumerate(filtered_items, 1):
            c_lbl = f"{idx_c}. {it['player']} ({it['from_c']} ➔ {it['to_c']} | {it['stage']} | {it['prob_pct']}%)"
            cart_opts.append(c_lbl)
            cart_map[c_lbl] = it
        saved_cart = [x for x in st.session_state.get("tb_cart_sel", []) if x in cart_map]
        cart_hdr = f"🛒 포스팅 장바구니 — {len(saved_cart)}명 선택됨 (원하는 선수만 골라 기획 썸네일·PNG·블로그 표 뽑기)" if saved_cart else "🛒 포스팅 장바구니 — 원하는 선수만 골라 기획 포스팅 묶음 만들기"
        with st.expander(cart_hdr, expanded=bool(saved_cart)):
            chosen_cart = st.multiselect(
                "장바구니에 담을 선수 선택 (선택한 순서대로 썸네일·PNG·블로그 표가 만들어집니다)",
                options=cart_opts,
                default=saved_cart,
                key="tb_cart_sel",
            )
            cc1, cc2 = st.columns([2.2, 1.8])
            with cc1:
                cart_title = st.text_input(
                    "🏷️ 기획 포스팅 맞춤 제목 (썸네일·PNG 헤더·블로그 AI 문구에 자동 반영)",
                    placeholder="예: 포르투갈·네덜란드 리그에서 빅5로 향하는 U-21 유망주 4인방",
                    key="tb_cart_title",
                )
            with cc2:
                st.write("")
                use_cart_only = st.toggle(
                    "🛒 아래 썸네일 · PNG · 블로그 표에 장바구니 선택 선수만 출력",
                    value=(len(chosen_cart) > 0),
                    disabled=(len(chosen_cart) == 0),
                    key="tb_use_cart",
                )
            if use_cart_only and chosen_cart:
                export_items = [cart_map[x] for x in chosen_cart]
                if cart_title.strip():
                    export_title = cart_title.strip()
                st.success(f"🛒 장바구니 모드 활성 중 — 선택한 **{len(export_items)}명**만 아래 썸네일·PNG·블로그 표에 출력됩니다.")

    # ⚙️ 보드 항목 전체 편집 · 삭제
    st.write("")
    with st.expander("⚙️ 보드 항목 전체 편집 · 선택 삭제 (선수명·구단·이적료·단계·특수조항·헤드라인 즉시 수정)"):
        if not is_valid_webhook(gsheet_url):
            st.warning("구글 시트 웹 앱 URL이 연결되어 있어야 수정·삭제가 가능합니다.")
        else:
            manage_pool = ai_rows[:80]
            labels, row_by_lbl = [], {}
            for idx_m, r in enumerate(manage_pool):
                lnk = str(r.get("링크") or "").strip()
                if not lnk: continue
                lbl = f"[{idx_m+1}] {(r.get('저장시각') or '')[:10]} | {r.get('선수명') or '미상'} ({r.get('원소속') or '미정'}➔{r.get('영입구단') or '미정'}) | {r.get('진행단계') or ''} | {r.get('출처') or ''}"
                labels.append(lbl)
                row_by_lbl[lbl] = (idx_m, r)

            tab_ed, tab_del = st.tabs(["✏️ 항목 전체 편집", "🗑️ 선택 영구 삭제"])
            with tab_ed:
                if labels:
                    edit_target = st.selectbox("편집할 보드 항목 선택", labels, key="tb_edit_sel")
                    sel_idx, sel_r = row_by_lbl[edit_target]
                    sel_link = str(sel_r.get("링크") or "").strip()

                    cur_clauses = []
                    try:
                        rj = sel_r.get("분석JSON") or ""
                        pj = json.loads(rj) if isinstance(rj, str) and rj.strip() else {}
                        if isinstance(pj, dict):
                            cur_clauses = extract_special_clauses(f"{sel_r.get('이적료','')} {sel_r.get('헤드라인','')}", pj.get("clauses"))
                    except Exception:
                        pass

                    stage_choices = ["확정 / 오피셜", "협상 임박", "오퍼 / 협상", "관심 / 링크", "루머 일축", "재계약 논의"]
                    cur_stg = (sel_r.get("진행단계") or "관심 / 링크").strip()
                    stg_idx = stage_choices.index(cur_stg) if cur_stg in stage_choices else (
                        0 if any(k in cur_stg for k in ("확정", "오피셜")) else (
                        1 if "임박" in cur_stg else (
                        2 if any(k in cur_stg for k in ("오퍼", "협상")) else (
                        4 if any(k in cur_stg for k in ("일축", "오보")) else 3)))
                    )

                    ec1, ec2, ec3 = st.columns(3)
                    with ec1:
                        ed_player = st.text_input("선수명", value=sel_r.get("선수명", ""), key=f"ed_pl_{sel_idx}")
                    with ec2:
                        ed_from = st.text_input("원소속팀", value=sel_r.get("원소속", ""), key=f"ed_fr_{sel_idx}")
                    with ec3:
                        ed_to = st.text_input("영입 구단", value=sel_r.get("영입구단", ""), key=f"ed_to_{sel_idx}")

                    ec4, ec5, ec6 = st.columns([1.2, 1.1, 1.5])
                    with ec4:
                        ed_fee = st.text_input("이적료 / 조건", value=sel_r.get("이적료", ""), key=f"ed_fe_{sel_idx}")
                    with ec5:
                        ed_stage = st.selectbox("진행 단계", stage_choices, index=stg_idx, key=f"ed_st_{sel_idx}")
                    with ec6:
                        all_cl_opts = [lbl for lbl, _ in SPECIAL_CLAUSE_RULES]
                        ed_clauses = st.multiselect("특수 계약 조항", all_cl_opts, default=[c for c in cur_clauses if c in all_cl_opts], key=f"ed_cl_{sel_idx}")

                    ed_head = st.text_input("한 줄 헤드라인", value=sel_r.get("헤드라인", ""), key=f"ed_hd_{sel_idx}")
                    if st.button("💾 수정 내용 구글 시트에 저장", type="primary", use_container_width=True, key=f"ed_save_{sel_idx}"):
                        ok = gsheet_update_ai_report(gsheet_url, sel_link, {
                            "player_name": ed_player.strip(),
                            "from_club": ed_from.strip(),
                            "to_club": ed_to.strip(),
                            "fee": ed_fee.strip(),
                            "stage": ed_stage,
                            "headline_ko": ed_head.strip(),
                            "clauses": ed_clauses,
                        })
                        if ok:
                            st.success("✅ 시트 수정 완료!")
                            time.sleep(0.7)
                            st.rerun()
                        else:
                            st.error("수정 실패: 최신 Apps Script(Code.gs V8.8+) 새 버전 배포 여부를 확인해 주세요.")
            with tab_del:
                del_targets = st.multiselect("삭제할 항목 선택 (숨겨진 미상·재계약 행 포함)", labels, key="tb_del_sel")
                if st.button(f"🗑️ 선택한 {len(del_targets)}건 시트에서 영구 삭제", disabled=(len(del_targets) == 0), use_container_width=True, key="tb_btn_del_run"):
                    del_links = [str(row_by_lbl[x][1].get("링크") or "").strip() for x in del_targets]
                    cnt_d = gsheet_delete_ai_reports(gsheet_url, del_links)
                    if cnt_d >= 0:
                        st.success(f"🗑️ {cnt_d}건 시트에서 삭제 완료!")
                        time.sleep(0.7)
                        st.rerun()
                    else:
                        st.error("삭제 실패: 최신 Apps Script(Code.gs V8.8+) 새 버전 배포 여부를 확인해 주세요.")

    if export_items or all_parsed or hist_index:
        st.write("")
        ex_thumb, ex_cafe, ex_blog, ex_club, ex_acc = st.tabs([
            "🖼️ 썸네일 스튜디오 V9.0 (블로그·카페)",
            "🎨 카페용 보드 / 모바일 카드뉴스 (PNG)",
            "📝 블로그용 저품질 방지 표 (AI 문구 + 복붙)",
            "🏟️ 구단별 IN / OUT / LINK 현황판 (PNG + 표)",
            "📊 기자·언론사 적중률 성적표 (PNG + 표)",
        ])
        with ex_thumb:
            render_thumbnail_studio_v9(
                glogos=glogos,
                widget_key="board_main",
                mode="daily",
                board_items=export_items or all_parsed,
                selected_date=sel_date,
                custom_title=export_title,
            )
        with ex_cafe:
            if export_items:
                render_board_png_export(export_items, glogos, sel_date, export_title)
            else:
                st.info("현재 필터 조건에 표시할 항목이 없습니다.")
        with ex_blog:
            if export_items:
                render_board_blog_table(export_items, sel_date, gemini_key, ai_mode, export_title)
            else:
                st.info("현재 필터 조건에 표시할 항목이 없습니다.")
        with ex_club:
            render_club_inout_board(all_parsed, glogos)
        with ex_acc:
            render_media_accuracy_report(ai_rows, hist_index or [])

# ==================== PART 3 끝 (아래 줄에 PART 4 붙여넣기) ====================
# ==================== PART 4 시작 (맨 앞 공백 없이 붙여넣기) ====================
st.session_state.setdefault("ai_reports", {})
st.session_state.setdefault("timeline_blogs", {})
st.session_state.setdefault("bookmarks", {})
st.session_state.setdefault("quick_club", "")
st.session_state.setdefault("time_filter", "전체")
st.session_state.setdefault("open_exp", "")
st.session_state.setdefault("thumb_watermark", "TRANSFER INSIGHT")
st.session_state.setdefault("cleanup_cutoff_date", (datetime.now(KST) - timedelta(days=14)).date())

try: default_key = st.secrets.get("GEMINI_API_KEY", "")
except Exception: default_key = ""
try: default_gsheet = st.secrets.get("GSHEET_WEBHOOK_URL", DEFAULT_GSHEET_WEBHOOK)
except Exception: default_gsheet = DEFAULT_GSHEET_WEBHOOK

with st.sidebar:
    st.header("🤖 AI & 구글 시트 설정")
    gemini_key = st.text_input("🔑 Gemini API 키", value=default_key, type="password")
    ai_mode = st.selectbox("⚡ AI 모델 우선순위", ["기본 lite 우선 (한도 넉넉)", "일반 flash 우선"], index=0)
    gsheet_url = st.text_input("📊 구글 시트 웹 앱 URL (/exec)", value=default_gsheet, type="password")
    if is_valid_webhook(gsheet_url): st.success("📊 구글 시트 연동됨 (1년 장기 추적 · 표기사전)")
    elif gsheet_url: st.warning("⚠️ /exec 로 끝나는 웹 앱 URL을 넣어주세요.")
    st.divider()
    strict_mode = st.toggle("🎯 엄격한 선수 이적 필터", value=True)
    include_archive_1y = st.toggle("📅 1년 장기 이적설 추적 (아카이브 포함)", value=True, help="아카이브 탭의 최근 1년 기록까지 합쳐서 지속성·단계 급진전·적중률 성적표를 분석합니다.")
    gdrive_url = st.text_input("📁 구글 드라이브 로고 폴더 URL", value=DEFAULT_GDRIVE_FOLDER)
    gdrive_logos = load_gdrive_logos(gdrive_url)
    selected_sources = st.multiselect("📰 언론사 & 1티어 기자 피드 (42곳)", list(FEEDS.keys()), default=list(FEEDS.keys()))
    auto_translate = st.toggle("한글 자동 번역 (무료 + AI 백업)", value=True)
    auto_refresh = st.toggle("⏱️ 10분 자동 새로고침", value=False, help="켜두면 10분마다 최신 기사를 자동 갱신합니다.")
    if auto_refresh:
        if "next_refresh_ts" not in st.session_state: st.session_state["next_refresh_ts"] = time.time() + 600
        target_ms = int(st.session_state["next_refresh_ts"] * 1000)
        components.html(f"""<div id="cd" style="font-family:sans-serif;font-size:13px;font-weight:700;color:#10b981;background:rgba(16,185,129,0.12);border:1px solid rgba(16,185,129,0.35);border-radius:8px;padding:6px 10px;text-align:center;">다음 새로고침까지 계산 중...</div>
        <script>
          const t = {target_ms};
          function tick(){{
            const d = Math.max(0, Math.floor((t - Date.now()) / 1000));
            const m = String(Math.floor(d / 60)).padStart(2, '0');
            const s = String(d % 60).padStart(2, '0');
            document.getElementById('cd').innerText = d > 0 ? '⏳ 다음 새로고침까지 ' + m + ':' + s : '🔄 새로고침 중...';
          }}
          tick(); setInterval(tick, 1000);
        </script>""", height=38)
        @st.fragment(run_every="10m")
        def _ar():
            if time.time() >= st.session_state.get("next_refresh_ts", 0) - 5:
                st.session_state["next_refresh_ts"] = time.time() + 600
                fetch_all.clear(); gsheet_load.clear(); st.rerun(scope="app")
        _ar()
    else:
        st.session_state.pop("next_refresh_ts", None)
    time_filter = st.selectbox("🕒 보도 시간 필터", list(TIME_FILTERS.keys()), index=list(TIME_FILTERS.keys()).index(st.session_state["time_filter"]))
    st.session_state["time_filter"] = time_filter
    stage_filter = st.selectbox("📌 진행 단계 필터", STAGE_FILTERS, index=0)
    fee_filter = st.selectbox("💰 이적 조건 필터", FEE_FILTERS, index=0)
    search_query = st.text_input("🔍 선수 / 구단 / 기자 통합 검색 (1년 아카이브 포함)", value=st.session_state["quick_club"])
    max_items = st.slider("화면에 표시할 최대 기사 수 (시트 저장은 14일 무제한)", 10, 100, 40, step=5)
    if st.button("🔄 새로고침 (캐시 초기화)", type="primary", use_container_width=True):
        fetch_all.clear(); load_gdrive_logos.clear(); get_logo_bytes.clear()
        get_available_models.clear(); gsheet_load.clear()
        resolve_real_url.clear(); fetch_article_body_enhanced.clear()
        resolve_player_current_club.clear(); resolve_player_agency.clear()
        st.session_state["_ai_synced"] = False
        st.session_state.pop("_gs_saved_links", None)
        if auto_refresh: st.session_state["next_refresh_ts"] = time.time() + 600
        st.rerun()

gs_data = gsheet_load(gsheet_url) if is_valid_webhook(gsheet_url) else {"rumors": [], "bookmarks": [], "ai_reports": [], "archives": [], "glossary": []}
gs_rumors = gs_data.get("rumors", [])
gs_ai_rows = gs_data.get("ai_reports", [])
gs_archives = gs_data.get("archives", [])
gs_glossary = gs_data.get("glossary", [])
gmap = build_glossary_map(gs_glossary)

# 이미 시트에 저장된 링크는 중복 번역·전송 생략
saved_links_set = st.session_state.setdefault("_gs_saved_links", set())
for hr in gs_rumors:
    lnk = str(hr.get("링크") or "").strip()
    if lnk:
        saved_links_set.add(lnk)

if is_valid_webhook(gsheet_url) and not st.session_state.get("_bm_synced"):
    for b in gs_data.get("bookmarks", []):
        if b.get("링크") and b["링크"] not in st.session_state["bookmarks"]:
            t_num = 1 if "1" in b.get("티어", "") else (2 if "2" in b.get("티어", "") else 3)
            st.session_state["bookmarks"][b["링크"]] = {
                "source": b.get("언론사", ""), "journalist": None, "tier": t_num,
                "fee": b.get("이적료", "금액 미공개"), "stage": b.get("진행단계", "관심 / 링크"),
                "clauses": extract_special_clauses(f"{b.get('영문제목','')} {b.get('한글제목','')}"),
                "title_ko": b.get("한글제목", ""), "title_en": b.get("영문제목", ""),
                "rel_time": b.get("저장시각", ""), "link": b["링크"], "clubs": [], "summary_rss": ""
            }
    st.session_state["_bm_synced"] = True

if is_valid_webhook(gsheet_url) and not st.session_state.get("_ai_synced"):
    for ar in gs_ai_rows:
        lnk = ar.get("링크") or ar.get("link")
        raw_j = ar.get("분석JSON") or ar.get("report_json")
        if lnk and raw_j and lnk not in st.session_state["ai_reports"]:
            try:
                parsed = json.loads(raw_j) if isinstance(raw_j, str) else raw_j
                if isinstance(parsed, dict):
                    parsed = normalize_ai_with_glossary(parsed, gmap)
                    parsed["_sheet_saved"] = True
                    st.session_state["ai_reports"][lnk] = parsed
            except Exception:
                pass
    st.session_state["_ai_synced"] = True

# 루머기록 + 최근 1년 아카이브 통합 인덱스 구축
hist_index = []
_hist_seen = set()
one_year_ago = datetime.now(KST) - timedelta(days=365)

for hr in gs_rumors:
    lnk = str(hr.get("링크") or "").strip()
    if lnk in _hist_seen: continue
    if lnk: _hist_seen.add(lnk)
    h_stg = hr.get("진행단계", "관심 / 링크")
    hist_index.append({
        "link": lnk, "stage": h_stg, "rank": STAGE_RANK.get(h_stg, 1),
        "clubs": detect_clubs_simple(hr.get("영문제목", ""), hr.get("구단", "")),
        "tokens": extract_topic_tokens(hr.get("영문제목", "")),
        "dt": parse_sheet_dt(hr.get("보도시각", "") or hr.get("저장시각", "")),
        "is_archive": False, "season": "", "raw": hr,
    })

arch_1y_cnt = 0
if include_archive_1y and gs_archives:
    for ar in gs_archives:
        if not (ar.get("영문제목") or ar.get("한글제목")): continue
        dt_a = parse_sheet_dt(ar.get("보도시각", "") or ar.get("저장시각", ""))
        if dt_a and dt_a < one_year_ago: continue
        lnk = str(ar.get("링크") or "").strip()
        if lnk and lnk in _hist_seen: continue
        if lnk: _hist_seen.add(lnk)
        h_stg = ar.get("진행단계", "관심 / 링크")
        hist_index.append({
            "link": lnk, "stage": h_stg, "rank": STAGE_RANK.get(h_stg, 1),
            "clubs": detect_clubs_simple(ar.get("영문제목", ""), ar.get("구단", "")),
            "tokens": extract_topic_tokens(ar.get("영문제목", "")),
            "dt": dt_a, "is_archive": True, "season": ar.get("시즌", "아카이브"), "raw": ar,
        })
        arch_1y_cnt += 1

st.title("⚽ 실시간 축구 이적 루머 대시보드 V9.0")
st.caption("🖼️ V9.0 ULTRA 썸네일 스튜디오 (30테마×20 Canvas배경×20구도) · 🤝 에이전트 커넥션 · 🚀 빅리그 입성 · 🌟 U-21 유망주")

q_clubs = ["전체", "아스널", "맨시티", "맨유", "리버풀", "첼시", "토트넘", "레알마드리드", "바르셀로나", "바이에른뮌헨"]
q_cols = st.columns(len(q_clubs))
for i, qc in enumerate(q_clubs):
    if q_cols[i].button(qc, use_container_width=True):
        st.session_state["quick_club"] = "" if qc == "전체" else qc; st.rerun()

with st.spinner("1티어 기자 속보 및 유럽 빅리그·중소리그 42곳에서 최근 14일 이적 루머를 불러오는 중..."):
    fetched_raw = fetch_all(selected_sources, strict_mode)
    all_raw = [x for x in fetched_raw if x.get("hours_ago", 999999) <= 24 * 14]

if is_valid_webhook(gsheet_url) and all_raw:
    unsaved_raw = [x for x in all_raw if x.get("link") and x["link"].strip() not in saved_links_set]
    if unsaved_raw:
        unsaved_ko = translate_batch([r["title_en"] for r in unsaved_raw], gemini_key, ai_mode) if auto_translate else {r["title_en"]: r["title_en"] for r in unsaved_raw}
        unsaved_enriched = []
        for it in unsaved_raw:
            t_ko = unsaved_ko.get(it["title_en"], it["title_en"])
            c_it = it.copy()
            c_it["title_ko"] = t_ko
            c_it["clubs"] = detect_clubs(it["title_en"], t_ko, gdrive_logos)
            unsaved_enriched.append(c_it)
        gsheet_save_rumors(gsheet_url, unsaved_enriched)

t_labels = ["전체", "1시간 이내", "3시간 이내", "6시간 이내", "12시간 이내", "24시간 이내"]
t_cols = st.columns(len(t_labels))
for i, lbl in enumerate(t_labels):
    lim = TIME_FILTERS[lbl]
    cnt = len(all_raw) if lim is None else sum(1 for x in all_raw if x["hours_ago"] <= lim)
    btn_type = "primary" if st.session_state["time_filter"] == lbl else "secondary"
    if t_cols[i].button(f"{lbl} ({cnt})", key=f"tf_{lbl}", type=btn_type, use_container_width=True):
        st.session_state["time_filter"] = lbl; st.rerun()

active_hours = TIME_FILTERS[st.session_state["time_filter"]]
time_filtered_raw = all_raw if active_hours is None else [x for x in all_raw if x["hours_ago"] <= active_hours]

cond_filtered = []
for x in time_filtered_raw:
    if stage_filter == "🔥 확정 + 임박" and x["stage"] not in ("확정 / 오피셜", "협상 임박"): continue
    elif stage_filter == "🚫 루머 일축" and x["stage"] != "루머 일축": continue
    elif stage_filter not in ("전체", "🔥 확정 + 임박", "🚫 루머 일축") and x["stage"] != stage_filter: continue
    if fee_filter == "💰 금액 공개(빅딜)" and x["fee"] in ("금액 미공개", "FA (무료)", "임대 (Loan)"): continue
    elif fee_filter == "🆓 FA (무료)" and x["fee"] != "FA (무료)": continue
    elif fee_filter == "🔄 임대 (Loan)" and x["fee"] != "임대 (Loan)": continue
    cond_filtered.append(x)

raw = cond_filtered[:max_items]
ko_map = translate_batch([r["title_en"] for r in raw], gemini_key, ai_mode) if (auto_translate and raw) else {r["title_en"]: r["title_en"] for r in raw}

club_counter = Counter()
all_enriched = []
for item in raw:
    t_ko = ko_map.get(item["title_en"], item["title_en"])
    clubs = detect_clubs(item["title_en"], t_ko, gdrive_logos)
    c_item = item.copy()
    c_item["title_ko"], c_item["clubs"] = t_ko, clubs
    c_item["club_set"] = {c[0] for c in clubs}
    c_item["topic_tokens"] = extract_topic_tokens(item["title_en"])
    for c in clubs: club_counter[c[0]] += 1
    all_enriched.append(c_item)

processed = []
for item in all_enriched:
    if search_query:
        q = search_query.lower()
        txt = f"{item['title_en']} {item['title_ko']} {' '.join(c[0] for c in item['clubs'])} {item['journalist']['name'] if item['journalist'] else ''} {item['source']}".lower()
        if q not in txt: continue
    my_clubs, my_tokens = item["club_set"], item["topic_tokens"]
    related = []
    for other in all_enriched:
        if other["link"] == item["link"]: continue
        shared = my_tokens & other["topic_tokens"]
        if len(shared) >= 2 or (bool(my_clubs & other["club_set"]) and len(shared) >= 1):
            related.append(other)
    item["related_articles"] = related
    item["hot_cnt"] = (len(related) + 1) if related else 0
    item["hot_club"] = item["clubs"][0][0] if item["clubs"] else "동일 이슈"

    cur_rank = STAGE_RANK.get(item["stage"], 1)
    stage_up = ""
    if cur_rank >= 3 and hist_index:
        prev_matches = []
        for hi in hist_index:
            if hi["link"] == item["link"]: continue
            if hi["dt"] and item["dt"].year > 1970 and hi["dt"] > item["dt"]: continue
            shared = my_tokens & hi["tokens"]
            if len(shared) >= 2 or (bool(my_clubs & hi["clubs"]) and len(shared) >= 1):
                if 1 <= hi["rank"] < cur_rank: prev_matches.append(hi)
        if prev_matches:
            lowest = min(prev_matches, key=lambda x: x["rank"])
            stage_up = f"{lowest['stage']} ➔ {item['stage']}"
    item["stage_up"] = stage_up
    processed.append(item)

if search_query.strip():
    sq = search_query.strip()
    sq_low = sq.lower()
    combined = {}
    for p in processed:
        combined[p["link"]] = {
            "dt": p["dt"] if p["dt"].year > 1970 else None, "date_str": p["published_kst"],
            "tier": f"Tier {p['tier']}", "source": p["source"], "stage": p["stage"],
            "title_ko": p["title_ko"], "title_en": p["title_en"], "link": p["link"],
            "from_sheet": False, "season_tag": ""
        }
    for hi in hist_index:
        hr = hi["raw"]
        hay = f"{hr.get('한글제목','')} {hr.get('영문제목','')} {hr.get('구단','')} {hr.get('언론사','')} {hr.get('기자','')}".lower()
        if sq_low in hay and hr.get("링크") and hr["링크"] not in combined:
            combined[hr["링크"]] = {
                "dt": hi["dt"], "date_str": hr.get("보도시각", "") or hr.get("저장시각", ""),
                "tier": hr.get("티어", "Tier 2"), "source": hr.get("언론사", ""), "stage": hr.get("진행단계", "관심 / 링크"),
                "title_ko": hr.get("한글제목", ""), "title_en": hr.get("영문제목", ""), "link": hr["링크"],
                "from_sheet": True, "season_tag": f"📦 {hi['season']}" if hi["is_archive"] else ""
            }
    all_matched = list(combined.values())
    all_matched.sort(key=lambda x: x["dt"] or datetime(1970, 1, 1, tzinfo=KST), reverse=True)
    valid_dts = [x["dt"] for x in all_matched if x["dt"] is not None]
    if valid_dts:
        first_dt, last_dt = min(valid_dts), max(valid_dts)
        span_days = max(1, (last_dt - first_dt).days + 1)
        fmt = "%y/%m/%d" if first_dt.year != last_dt.year or span_days > 90 else "%m/%d"
        span_txt = f"{first_dt.strftime(fmt)} ~ {last_dt.strftime(fmt)} ({span_days}일간 지속)"
    else:
        span_txt = "날짜 정보 없음"
    tc = Counter(x["tier"] for x in all_matched)
    sc = Counter(x["stage"] for x in all_matched)
    stage_order = ["관심 / 링크", "재계약 논의", "오퍼 / 협상", "협상 임박", "확정 / 오피셜", "루머 일축"]
    flow_txt = " ➔ ".join([f"{s}({sc[s]}건)" for s in stage_order if sc[s] > 0]) or "기록 없음"
    scope_lbl = "실시간 + 루머기록 + 최근 1년 아카이브" if include_archive_1y else "실시간 + 루머기록"

    st.markdown(
        f'<div class="persist-box">'
        f'<div style="font-size:1.05rem;font-weight:800;margin-bottom:6px;">📈 \'{s_esc(sq)}\' 장기 루머 지속성 분석 ({scope_lbl})</div>'
        f'<div style="font-size:0.9rem;line-height:1.65;">'
        f'• <b>총 누적 보도:</b> {len(all_matched)}건 &nbsp;|&nbsp; <b>지속 기간:</b> {span_txt}<br>'
        f'• <b>공신력 분포:</b> 🟢 Tier 1 ({tc["Tier 1"]}건) · 🟡 Tier 2 ({tc["Tier 2"]}건) · 🔴 Tier 3 ({tc["Tier 3"]}건)<br>'
        f'• <b>진행 단계 흐름:</b> {s_esc(flow_txt)}</div></div>', unsafe_allow_html=True
    )
    pc1, pc2 = st.columns([1.4, 2.6])
    with pc1:
        if st.button(f"📅 '{sq}' 타임라인 블로그 표 생성 (AI)", type="primary", use_container_width=True):
            if not gemini_key: st.warning("사이드바에 Gemini API 키를 입력해 주세요.")
            elif not all_matched: st.warning("분석할 누적 기사가 없습니다.")
            else:
                with st.spinner(f"'{sq}' 장기 보도 타임라인 정리 중..."):
                    tl_res, tl_err = generate_timeline_blog(gemini_key, ai_mode, sq, all_matched)
                    if tl_res: st.session_state["timeline_blogs"][sq] = tl_res
                    else: st.error(f"생성 실패: {tl_err}")
    with pc2:
        past_only = [x for x in all_matched if x["from_sheet"]]
        with st.expander(f"📚 구글 시트·아카이브에 저장된 '{sq}' 과거 기사 보기 ({len(past_only)}건)"):
            if not past_only:
                st.caption("현재 화면에 표시된 기사 외에 추가 과거 기록이 없습니다.")
            for pr in past_only[:80]:
                s_tag = f" `{pr['season_tag']}` |" if pr["season_tag"] else ""
                st.markdown(f"- **`{pr['date_str']}`** |{s_tag} **{pr['tier']}** | `{pr['stage']}` | `{pr['source']}` — [{pr['title_ko']}]({pr['link']})")
    if sq in st.session_state["timeline_blogs"]:
        render_timeline_blog_table(sq, st.session_state["timeline_blogs"][sq])

c_b1, c_b2, c_b3 = st.columns(3)
with c_b1:
    with st.expander("🗞️ 오늘의 이적시장 1분 브리핑"):
        if st.button("✨ Tier 1~2 핵심 1분 브리핑 생성", type="primary", use_container_width=True):
            if not gemini_key: st.warning("사이드바에 Gemini API 키를 입력해 주세요.")
            else:
                with st.spinner("1분 브리핑 작성 중..."):
                    b_txt, _, b_err = generate_briefing(gemini_key, ai_mode, all_enriched)
                    if b_txt: st.code(b_txt, language=None)
                    else: st.error(f"생성 실패: {b_err}")
with c_b2:
    with st.expander("🏟️ 구단 전용 이적 동향 총정리"):
        avail_clubs = [c for c, _ in club_counter.most_common()] or q_clubs[1:]
        target_club = st.selectbox("총정리할 구단 선택", avail_clubs, label_visibility="collapsed")
        if st.button(f"✨ '{target_club}' 총정리 생성", type="primary", use_container_width=True):
            if not gemini_key: st.warning("사이드바에 Gemini API 키를 입력해 주세요.")
            else:
                with st.spinner(f"{target_club} 최신 루머 종합 중..."):
                    c_txt, _, c_err = generate_club_roundup(gemini_key, ai_mode, target_club, all_enriched)
                    if c_txt: st.code(c_txt, language=None)
                    else: st.error(f"생성 실패: {c_err}")
with c_b3:
    with st.expander("🔥 최근 7일·30일·1년 핫 타깃 랭킹"):
        if not hist_index:
            st.caption("구글 시트에 기록이 쌓이면 핫 타깃 TOP 10이 자동 집계됩니다.")
        else:
            period = st.radio("집계 기간", ["최근 7일", "최근 30일", "최근 1년"], horizontal=True, label_visibility="collapsed")
            cutoff = datetime.now(KST) - timedelta(days=7 if period == "최근 7일" else (30 if period == "최근 30일" else 365))
            hc_club, hc_tok = Counter(), Counter()
            for hi in hist_index:
                if hi["dt"] and hi["dt"] < cutoff: continue
                for c in hi["clubs"]: hc_club[c] += 1
                for tk in hi["tokens"]: hc_tok[tk] += 1
            st.caption("🏟️ 최다 언급 구단 TOP 5 (클릭 시 검색)")
            top_c = hc_club.most_common(5)
            if top_c:
                cols_hc = st.columns(len(top_c))
                for idx_c, (cn, cnt_c) in enumerate(top_c):
                    if cols_hc[idx_c].button(f"{cn}({cnt_c})", key=f"hc_{period}_{cn}", use_container_width=True):
                        st.session_state["quick_club"] = cn; st.rerun()
            st.caption("🎯 반복 언급 선수/이슈 키워드 TOP 8")
            top_t = hc_tok.most_common(8)
            if top_t:
                st.markdown(" · ".join([f"`{w.capitalize()} ({n}건)`" for w, n in top_t]))

t1 = sum(x["tier"] == 1 for x in processed)
t2 = sum(x["tier"] == 2 for x in processed)
t3 = sum(x["tier"] == 3 for x in processed)
deny_cnt = sum(x["stage"] == "루머 일축" for x in processed)
bm_cnt, hist_cnt = len(st.session_state["bookmarks"]), len(gs_rumors)
ai_saved_cnt = len(gs_ai_rows)

k1, k2, k3, k4 = st.columns(4)
k1.markdown(f'<div class="kpi-card"><div class="kpi-label">선별된 루머 ({st.session_state["time_filter"]})</div><div class="kpi-value">{len(processed)}건</div></div>', unsafe_allow_html=True)
k2.markdown(f'<div class="kpi-card"><div class="kpi-label">🟢 Tier 1 / 🚫 일축</div><div class="kpi-value" style="color:#10b981;">{t1} / <span style="color:#f87171;">{deny_cnt}</span></div></div>', unsafe_allow_html=True)
k3.markdown(f'<div class="kpi-card"><div class="kpi-label">⚡ 이적 보드 / 1년 누적</div><div class="kpi-value" style="color:#38bdf8;">{ai_saved_cnt} / {hist_cnt + arch_1y_cnt}</div></div>', unsafe_allow_html=True)
k4.markdown(f'<div class="kpi-card"><div class="kpi-label">⭐ 포스팅 대기함</div><div class="kpi-value" style="color:#eab308;">{bm_cnt}건</div></div>', unsafe_allow_html=True)
st.write("")

tab_all, tab_board, tab_t1, tab_t2, tab_t3, tab_deny, tab_bm, tab_hist = st.tabs([
    f"📋 전체 ({len(processed)})",
    f"⚡ 이적 보드 & 썸네일 ({ai_saved_cnt})",
    f"🟢 Tier 1 ({t1})",
    f"🟡 Tier 2 ({t2})",
    f"🔴 Tier 3 ({t3})",
    f"🚫 루머 일축 ({deny_cnt})",
    f"⭐ 포스팅 대기함 ({bm_cnt})",
    f"📚 누적 기록 & 시트 관리 ({hist_cnt})",
])

def render_list(items: list, prefix: str):
    if not items:
        st.info("표시할 기사가 없습니다."); return
    for idx, item in enumerate(items):
        rk = item["link"]
        ai_data = st.session_state["ai_reports"].get(rk)
        with st.container(border=True):
            c_logo, c_body, c_act = st.columns([1, 10, 1.4], vertical_alignment="center")
            l_bytes = None
            with c_logo:
                for _, fid, fb in item.get("clubs", []):
                    l_bytes = get_logo_bytes(fid, fb)
                    if l_bytes: st.image(l_bytes, width=54); break
                if not l_bytes:
                    st.markdown("<div style='font-size:2.1rem;text-align:center;'>⚽</div>", unsafe_allow_html=True)
            with c_act:
                is_bm = rk in st.session_state["bookmarks"]
                if st.button("⭐ 해제" if is_bm else "☆ 대기함", key=f"bm_{prefix}_{idx}", use_container_width=True):
                    if is_bm:
                        st.session_state["bookmarks"].pop(rk, None)
                        if is_valid_webhook(gsheet_url): gsheet_post(gsheet_url, {"action": "remove_bookmark", "link": rk}); gsheet_load.clear()
                    else:
                        st.session_state["bookmarks"][rk] = item
                        if is_valid_webhook(gsheet_url):
                            gsheet_post(gsheet_url, {"action": "add_bookmark", "item": {
                                "tier": f"Tier {item['tier']}", "source": item["source"], "stage": item["stage"],
                                "fee": item["fee"], "clubs": ", ".join(c[0] for c in item.get("clubs", [])),
                                "title_ko": item["title_ko"], "title_en": item["title_en"], "link": rk
                            }})
                            gsheet_load.clear()
                    st.rerun()
            with c_body:
                tm = TIER_META[item["tier"]]
                c_html = "".join([f'<span class="badge-club">#{s_esc(c[0])}</span>' for c in item.get("clubs", [])])
                j_html = f'<span class="badge-journo">🎙️ {s_esc(item["journalist"]["name"])}</span>' if item.get("journalist") else ""
                h_html = f'<span class="badge-hot">🔥 {s_esc(item.get("hot_club",""))} 관련 {item.get("hot_cnt",0)}건 동시 보도</span>' if item.get("hot_cnt", 0) >= 2 else ""
                up_html = f'<span class="badge-up">⬆️ 단계 급진전 ({s_esc(item["stage_up"])})</span>' if item.get("stage_up") else ""
                ai_badge = f'<span class="badge-ai">🤖 {"통합 AI분석" if ai_data.get("is_multi") else "AI분석됨"}</span>' if ai_data else ""
                stg_html = '<span class="badge-deny">🚫 루머 일축</span>' if item["stage"] == "루머 일축" else f'<span class="badge-stage">{s_esc(item["stage"])}</span>'
                cl_html = "".join([f'<span class="badge-clause">📑 {s_esc(cl)}</span>' for cl in item.get("clauses", [])[:3]])

                u21_html, step_html, ag_html = "", "", ""
                if ai_data:
                    is_u21, u21_age = extract_u21_info(ai_data.get("age_pos", ""))
                    if is_u21:
                        u21_html = f'<span class="badge-u21">🌟 U-21 ({u21_age}세)</span>'
                    is_stepup, f_m, t_b5 = detect_minor_to_big5(ai_data.get("from_club", ""), ai_data.get("to_club", ""))
                    if is_stepup:
                        step_html = f'<span class="badge-stepup">🚀 빅리그 입성 ({s_esc(f_m)}➔{s_esc(t_b5)})</span>'
                    std_ag, pipe_note = match_agent_pipeline(ai_data.get("agency", ""), ai_data.get("to_club", ""))
                    if std_ag and (s_str(ai_data.get("agent_connection")) or pipe_note):
                        ag_html = f'<span class="badge-journo" style="background:rgba(245,158,11,0.18);color:#fbbf24;">🤝 {s_esc(std_ag.split("(")[0].strip())}</span>'

                fee_disp = format_fee_with_krw(item["fee"])
                st.markdown(
                    f'<div class="tier-bar-{item["tier"]}"><div class="rumor-header">'
                    f'<span class="badge {tm["css"]}">{tm["badge"]}</span>{stg_html}{u21_html}{step_html}{ag_html}{cl_html}'
                    f'{ai_badge}{up_html}{h_html}<span class="badge-src">{s_esc(item["source"])}</span>{c_html}{j_html}</div>'
                    f'<div class="rumor-title">{s_esc(item["title_ko"])}</div>'
                    f'<div class="rumor-meta">🌐 {s_esc(item["title_en"])} &nbsp;|&nbsp; 💰 {s_esc(fee_disp)} &nbsp;|&nbsp; 🕒 {s_esc(item["rel_time"])} &nbsp;|&nbsp; '
                    f'<a href="{s_esc(item["link"])}" target="_blank">원문 보기 ↗</a></div></div>', unsafe_allow_html=True
                )
            related_list = item.get("related_articles", [])
            if related_list:
                with st.expander(f"🔍 동일 이슈 동시 보도 언론사 ({len(related_list)}건)"):
                    for rel in related_list:
                        rtm = TIER_META[rel["tier"]]
                        st.markdown(f"- **{rtm['badge']}** `{rel['source']}` ({rel['rel_time']}) — [{rel['title_ko']}]({rel['link']})")

            exp_key = f"{prefix}_{idx}"
            with st.expander("✍️ 블로그 표 요약 & 카페 리포트 · V9.0 썸네일 생성", expanded=(st.session_state.get("open_exp") == exp_key)):
                manual_txt = st.text_area(
                    "📋 원문 수동 복붙 (유료 기사·추출 차단 시 원문을 붙여넣으면 이 내용을 최우선으로 분석)",
                    key=f"manual_{prefix}_{idx}",
                    height=82,
                    placeholder="자동 해독·우회 추출로 대부분의 기사를 읽지만, The Athletic 등 유료 페이월 기사는 원문을 복사해 여기에 붙여넣고 분석 버튼을 누르세요."
                )
                if related_list:
                    bc1, bc2 = st.columns(2)
                else:
                    bc1, bc2 = st.columns([1, 0.01])

                with bc1:
                    if st.button(
                        "✨ 단일 원문 AI 요약 (해독·우회·수동복붙)",
                        key=f"ai_{prefix}_{idx}",
                        type="primary",
                        on_click=lambda k=exp_key: st.session_state.__setitem__("open_exp", k),
                        use_container_width=True,
                    ):
                        if not gemini_key: st.warning("사이드바에 Gemini API 키를 입력해 주세요.")
                        else:
                            with st.spinner("원문 해독·우회 추출 및 AI·에이전시 분석 중..."):
                                if manual_txt.strip():
                                    body_txt = manual_txt.strip()[:5000]
                                    ex_meta = f"수동 복붙 원문 ({len(body_txt)}자)"
                                else:
                                    inf = fetch_article_body_enhanced(item["link"], item.get("summary_rss", ""))
                                    body_txt = inf["text"]
                                    ex_meta = f"{inf['method']} ({inf['chars']}자)"
                                ai_res, err = analyze_article(gemini_key, ai_mode, item, body_txt, ex_meta)
                                if ai_res:
                                    ai_res = normalize_ai_with_glossary(ai_res, gmap)
                                    if is_valid_webhook(gsheet_url):
                                        ai_res["_sheet_saved"] = gsheet_save_ai_report(gsheet_url, item, ai_res, gmap)
                                    st.session_state["ai_reports"][rk] = ai_res
                                    ai_data = ai_res
                                else:
                                    st.error(f"AI 분석 실패 ({err})")
                if related_list:
                    with bc2:
                        if st.button(
                            f"🔥 동시 보도 {len(related_list)+1}개 매체 통합 AI 교차검증",
                            key=f"ai_multi_{prefix}_{idx}",
                            on_click=lambda k=exp_key: st.session_state.__setitem__("open_exp", k),
                            use_container_width=True,
                        ):
                            if not gemini_key: st.warning("사이드바에 Gemini API 키를 입력해 주세요.")
                            else:
                                with st.spinner("동시 보도 매체 최대 5곳 원문 병렬 수집 및 교차검증 분석 중..."):
                                    ai_res, err = analyze_multi_articles(gemini_key, ai_mode, item, related_list, manual_txt)
                                    if ai_res:
                                        ai_res = normalize_ai_with_glossary(ai_res, gmap)
                                        if is_valid_webhook(gsheet_url):
                                            ai_res["_sheet_saved"] = gsheet_save_ai_report(gsheet_url, item, ai_res, gmap)
                                        st.session_state["ai_reports"][rk] = ai_res
                                        ai_data = ai_res
                                    else:
                                        st.error(f"통합 AI 분석 실패 ({err})")

                if ai_data:
                    meta_col1, meta_col2 = st.columns([3.2, 1])
                    with meta_col1:
                        save_tag = "💾 구글 시트 저장됨" if ai_data.get("_sheet_saved") else f"⚠️ 시트 미저장 ({s_str(ai_data.get('_sheet_err'), '원인 미상')})"
                        st.caption(f"🔎 추출 경로: `{s_str(ai_data.get('_extract_meta'), '완료')}` &nbsp;|&nbsp; 🤖 모델: `{s_str(ai_data.get('_used_model'), 'Gemini')}` &nbsp;|&nbsp; {save_tag}")
                    with meta_col2:
                        if is_valid_webhook(gsheet_url) and not ai_data.get("_sheet_saved"):
                            if st.button(
                                "💾 시트에 수동 저장",
                                key=f"sv_ai_{prefix}_{idx}",
                                on_click=lambda k=exp_key: st.session_state.__setitem__("open_exp", k),
                                use_container_width=True,
                            ):
                                ok = gsheet_save_ai_report(gsheet_url, item, ai_data, gmap)
                                if ok:
                                    ai_data["_sheet_saved"] = True
                                    st.success("저장 완료!")
                                else:
                                    st.error(f"저장 실패: {s_str(ai_data.get('_sheet_err'), '응답 없음')}")

                sub_blog, sub_cafe = st.tabs(["📝 블로그용 표 요약 (복붙용)", "🎨 카페용 스카우팅 리포트 (PNG + 요약)"])
                with sub_blog:
                    if ai_data:
                        render_blog_table(item, ai_data, f"{prefix}_{idx}")
                        st.caption("📋 일반 텍스트 버전 (모바일·메모장용)")
                        st.code(build_cafe_post(item, ai_data), language=None)
                    else:
                        st.info("위의 [✨ 단일 원문 AI 요약] 또는 [🔥 동시 보도 통합 AI 교차검증] 버튼을 누르면 블로그에 바로 붙여넣을 수 있는 깔끔한 표가 만들어집니다.")
                    if st.checkbox("🖼️ V9.0 ULTRA 썸네일 스튜디오 열기 (블로그 1:1 · 카페 16:9)", key=f"th_chk_{prefix}_{idx}"):
                        render_blog_thumb(item, l_bytes, f"{prefix}_{idx}", gdrive_logos, ai_data)
                with sub_cafe:
                    render_visual_card(item, l_bytes, f"{prefix}_{idx}", gdrive_logos, ai_data)
                    st.caption("📋 이미지 아래에 바로 붙여넣을 카페 게시글 텍스트")
                    st.code(build_cafe_post(item, ai_data), language=None)

with tab_all: render_list(processed, "all")
with tab_board: render_transfer_board_tab(gs_ai_rows, gdrive_logos, all_enriched, gemini_key, ai_mode, gsheet_url, gmap, hist_index)
with tab_t1: render_list([x for x in processed if x["tier"] == 1], "t1")
with tab_t2: render_list([x for x in processed if x["tier"] == 2], "t2")
with tab_t3: render_list([x for x in processed if x["tier"] == 3], "t3")
with tab_deny: render_list([x for x in processed if x["stage"] == "루머 일축"], "deny")
with tab_bm:
    if st.session_state["bookmarks"] and st.button("🗑️ 대기함 전체 비우기"):
        st.session_state["bookmarks"] = {}
        if is_valid_webhook(gsheet_url): gsheet_post(gsheet_url, {"action": "clear_bookmarks"}); gsheet_load.clear()
        st.rerun()
    render_list(list(st.session_state["bookmarks"].values()), "bm")
with tab_hist:
    if not is_valid_webhook(gsheet_url):
        st.info("사이드바 또는 Streamlit Secrets에 구글 시트 웹 앱 URL(`/exec`)을 등록하면 과거 루머, 표기 통일 사전, 아카이브 정리를 이용할 수 있습니다.")
    else:
        sub_h_rumor, sub_h_ai, sub_h_gloss, sub_h_clean = st.tabs([
            f"📰 시트 누적 루머 ({len(gs_rumors)})",
            f"🤖 시트 저장 AI 분석 ({len(gs_ai_rows)})",
            f"📖 표기 통일 사전 ({len(gs_glossary)})",
            "🧹 시트 기록 정리 (달력·단일 아카이브)"
        ])
        with sub_h_rumor:
            hist_q = st.text_input("🔎 누적 기록에서 선수명 / 구단명 / 언론사 검색 (예: 아스널, 살라, 로마노)", key="hist_search")
            h_rows = gs_rumors
            if hist_q:
                hq = hist_q.lower()
                h_rows = [r for r in h_rows if hq in f"{r.get('한글제목','')} {r.get('영문제목','')} {r.get('구단','')} {r.get('언론사','')} {r.get('기자','')}".lower()]
            st.caption(f"총 {len(h_rows)}건의 활성 루머 기록 (아카이브 1년 연동: {arch_1y_cnt}건)")
            for r in h_rows[:100]:
                st.markdown(f"- **`{r.get('보도시각','')}`** | **{r.get('티어','')}** | `{r.get('진행단계','')}` | `{r.get('언론사','')}` — [{r.get('한글제목','')}]({r.get('링크','')})")
        with sub_h_ai:
            if not gs_ai_rows:
                st.info("아직 시트에 저장된 AI 분석 기록이 없습니다. 기사를 AI 분석하면 자동으로 누적됩니다.")
            else:
                ai_q = st.text_input("🔎 저장된 AI 분석에서 선수명 / 구단명 검색", key="ai_hist_search")
                a_rows = gs_ai_rows
                if ai_q:
                    aq = ai_q.lower()
                    a_rows = [r for r in a_rows if aq in f"{r.get('선수명','')} {r.get('원소속','')} {r.get('영입구단','')} {r.get('헤드라인','')} {r.get('출처','')}".lower()]
                st.caption(f"총 {len(a_rows)}건의 AI 분석 아카이브 (최신순)")
                for r in a_rows[:60]:
                    st.markdown(
                        f"- **`{r.get('저장시각','')}`** | `{r.get('모드','')}` | **{r.get('선수명','')}** ({r.get('원소속','')} ➔ **{r.get('영입구단','')}**) | `{r.get('이적료','')}` | `{r.get('진행단계','')}` — [{r.get('헤드라인','')}]({r.get('링크','')})"
                    )
        with sub_h_gloss:
            render_glossary_manager(gsheet_url, gs_glossary)
        with sub_h_clean:
            st.subheader("📅 달력 기준일 선택 & 시트 기록 정리")
            st.caption("선택한 기준 날짜보다 **이전**에 보도된 오래된 `루머기록`을 단일 `아카이브` 탭으로 옮기거나 삭제합니다. `아카이브`로 옮긴 기록도 최근 1년 치는 장기 이적설 추적과 적중률 성적표에 자동 포함됩니다.")
            qp1, qp2, qp3, qp4 = st.columns(4)
            if qp1.button("14일 전으로 설정", use_container_width=True):
                st.session_state["cleanup_cutoff_date"] = (datetime.now(KST) - timedelta(days=14)).date(); st.rerun()
            if qp2.button("30일 전으로 설정", use_container_width=True):
                st.session_state["cleanup_cutoff_date"] = (datetime.now(KST) - timedelta(days=30)).date(); st.rerun()
            if qp3.button("60일 전으로 설정", use_container_width=True):
                st.session_state["cleanup_cutoff_date"] = (datetime.now(KST) - timedelta(days=60)).date(); st.rerun()
            if qp4.button("90일 전으로 설정", use_container_width=True):
                st.session_state["cleanup_cutoff_date"] = (datetime.now(KST) - timedelta(days=90)).date(); st.rerun()

            cc1, cc2 = st.columns(2)
            with cc1:
                cutoff_date = st.date_input("📅 정리 기준 날짜 (이 날짜 이전 기록이 대상)", key="cleanup_cutoff_date")
            with cc2:
                season_lbl = st.text_input("🏷️ 아카이브 기록용 시즌 라벨", value=default_season_label(), help="단일 '아카이브' 탭의 시즌 열에 함께 저장됩니다.")

            cutoff_dt = datetime(cutoff_date.year, cutoff_date.month, cutoff_date.day, tzinfo=KST)
            old_rumors = []
            for r in gs_rumors:
                dt_r = parse_sheet_dt(r.get("보도시각", "") or r.get("저장시각", ""))
                if dt_r and dt_r < cutoff_dt:
                    old_rumors.append(r)
            old_ai = []
            for r in gs_ai_rows:
                dt_a = parse_sheet_dt(r.get("저장시각", ""))
                if dt_a and dt_a < cutoff_dt:
                    old_ai.append(r)

            st.info(
                f"🔍 **정리 대상 미리보기 (`{cutoff_date.strftime('%Y-%m-%d')}` 이전 기록)**\n\n"
                f"• **`루머기록` 탭 대상:** **{len(old_rumors)}건** (전체 {len(gs_rumors)}건 중)\n\n"
                f"• **`AI분석` 탭 대상:** **{len(old_ai)}건** (전체 {len(gs_ai_rows)}건 중 · 아래 체크박스를 켜지 않으면 보호됨)"
            )
            include_ai = st.checkbox("🤖 `AI분석` 탭의 기준일 이전 기록도 함께 이동/삭제 (기본 해제 = 영구 보호)", value=False)

            act1, act2, act3 = st.columns(3)
            with act1:
                st.download_button(
                    "📥 대상 루머 CSV 백업 저장",
                    data=make_csv_bytes(old_rumors),
                    file_name=f"rumors_backup_before_{cutoff_date.strftime('%Y%m%d')}.csv",
                    mime="text/csv",
                    disabled=(len(old_rumors) == 0),
                    use_container_width=True,
                )
            with act2:
                if st.button("📦 단일 '아카이브' 탭으로 이동 (추천)", type="primary", disabled=(len(old_rumors) == 0 and (not include_ai or len(old_ai) == 0)), use_container_width=True):
                    with st.spinner("구글 시트 '아카이브' 탭으로 이동 및 기존 행 정리 중..."):
                        res = gsheet_cleanup_records(gsheet_url, "archive_records", cutoff_date.strftime("%Y-%m-%d"), season_lbl, include_ai)
                        if res:
                            st.success(f"✅ 아카이브 이동 완료! (루머 {res.get('moved_rumors', 0)}건, AI분석 {res.get('moved_ai', 0)}건 이동)")
                            time.sleep(1.0)
                            st.rerun()
                        else:
                            st.error("아카이브 이동에 실패했습니다. 최신 Apps Script(Code.gs)가 배포되었는지 확인해 주세요.")
            with act3:
                confirm_del = st.checkbox("⚠️ 영구 삭제 확인", key="confirm_perm_del")
                if st.button("🗑️ 시트에서 완전 삭제", disabled=(not confirm_del or (len(old_rumors) == 0 and (not include_ai or len(old_ai) == 0))), use_container_width=True):
                    with st.spinner("구글 시트에서 오래된 기록 삭제 중..."):
                        res = gsheet_cleanup_records(gsheet_url, "delete_records", cutoff_date.strftime("%Y-%m-%d"), "", include_ai)
                        if res:
                            st.success(f"🗑️ 완전 삭제 완료! (루머 {res.get('deleted_rumors', 0)}건, AI분석 {res.get('deleted_ai', 0)}건 삭제)")
                            time.sleep(1.0)
                            st.rerun()
                        else:
                            st.error("삭제 처리에 실패했습니다. 최신 Apps Script(Code.gs)가 배포되었는지 확인해 주세요.")
# ==================== PART 4 끝 (app.py V9.0 완성) ====================
