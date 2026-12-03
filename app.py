import streamlit as st
import requests
import feedparser
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone

st.set_page_config(page_title="축구 이적 루머 수집기", page_icon="⚽", layout="wide")

FEEDS = {
    "BBC Sport": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "Sky Sports Football": "https://www.skysports.com/rss/11095",
    "The Guardian": "https://www.theguardian.com/football/rss",
    "The Athletic": "https://www.nytimes.com/athletic/rss/football/",
    "ESPN Soccer": "https://www.espn.com/espn/rss/soccer/news",
    "Football Italia": "https://www.football-italia.net/feed/",
}

# 이적 관련 포함 키워드
KEYWORDS = [
    "romano", "ornstein", "plettenberg", "di marzio", "moretto", "joyce", "mokbel",
    "here we go", "transfer", "bid", "offer", "signing", "deal",
    "agreement", "loan", "medical", "release clause", "fee", "target", "gossip", "contract"
]

# 뉴스레터·선발 라인업 등 잡글 제외 키워드
EXCLUDE_KEYWORDS = [
    "sign up", "newsletter", "line-ups", "lineups", "podcast", "quiz"
]

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; MyFootballTransferBot/1.0)"}

def is_transfer_news(title: str) -> bool:
    t = title.lower()
    if any(ex in t for ex in EXCLUDE_KEYWORDS):
        return False
    return any(k in t for k in KEYWORDS)

def parse_date(date_str: str):
    try:
        dt = parsedate_to_datetime(date_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)

def fetch_rumors(selected_sources):
    results = []
    for source in selected_sources:
        url = FEEDS[source]
        try:
            res = requests.get(url, headers=HEADERS, timeout=10)
            res.raise_for_status()
            feed = feedparser.parse(res.content)
            for entry in feed.entries:
                title = entry.get("title", "")
                if is_transfer_news(title):
                    pub_str = entry.get("published", entry.get("updated", ""))
                    dt = parse_date(pub_str)
                    results.append({
                        "source": source,
                        "title": title,
                        "published": dt.strftime("%Y-%m-%d %H:%M UTC"),
                        "dt": dt,
                        "link": entry.get("link", "")
                    })
        except Exception as e:
            st.warning(f"{source} 불러오기 실패: {e}")

    # 최신순 정렬
    results.sort(key=lambda x: x["dt"], reverse=True)
    return results

# --- 웹앱 화면 구성 ---
st.title("⚽ 실시간 축구 이적 루머 대시보드")
st.caption("블로그·카페 포스팅용 해외 주요 언론사 최신 이적 소식 (최신순 자동 정렬)")

selected_sources = st.multiselect(
    "수집할 언론사 선택",
    options=list(FEEDS.keys()),
    default=list(FEEDS.keys())
)

if st.button("🔄 최신 이적 루머 불러오기", type="primary"):
    with st.spinner("해외 언론사 피드를 불러오는 중..."):
        st.session_state["rumors"] = fetch_rumors(selected_sources)

rumors = st.session_state.get("rumors", [])

if rumors:
    st.success(f"총 {len(rumors)}건의 이적 관련 소식을 최신순으로 정리했습니다.")
    for item in rumors:
        with st.container(border=True):
            st.markdown(f"**[{item['source']}]** {item['title']}")
            st.caption(f"🕒 {item['published']}  |  [원문 기사 보기]({item['link']})")
else:
    st.info("위 버튼을 눌러 최신 이적 루머를 불러오세요.")
