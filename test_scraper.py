import requests
import feedparser

# 1. 수집할 고정 주소 (유럽 주요 축구 언론사 RSS)
FEEDS = {
    "BBC Sport": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "Sky Sports Football": "https://www.skysports.com/rss/11095",
    "The Guardian": "https://www.theguardian.com/football/rss",
    "The Athletic": "https://www.nytimes.com/athletic/rss/football/",
    "ESPN Soccer": "https://www.espn.com/espn/rss/soccer/news",
    "Football Italia": "https://www.football-italia.net/feed/",
}

# 2. 이적 루머 필터링용 키워드 (1~2티어 기자 + 이적 핵심 단어)
KEYWORDS = [
    # 주요 1~2티어 기자
    "romano", "ornstein", "plettenberg", "di marzio", "moretto", "joyce", "mokbel",
    # 이적 관련 핵심 표현
    "here we go", "transfer", "bid", "offer", "sign", "signing", "deal",
    "agreement", "loan", "medical", "release clause", "fee", "official", "target", "gossip"
]

# 차단 방지용 커스텀 헤더
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; MyFootballTransferBot/1.0)"
}

def is_transfer_news(title: str) -> bool:
    """제목에 이적 관련 키워드가 포함되어 있는지 확인"""
    title_lower = title.lower()
    return any(keyword in title_lower for keyword in KEYWORDS)

def fetch_transfer_rumors():
    results = []

    for source_name, url in FEEDS.items():
        try:
            response = requests.get(url, headers=HEADERS, timeout=10)
            response.raise_for_status()
            
            # RSS 데이터 파싱
            feed = feedparser.parse(response.content)
            
            for entry in feed.entries:
                title = entry.get("title", "")
                link = entry.get("link", "")
                published = entry.get("published", entry.get("updated", "시간 정보 없음"))

                if is_transfer_news(title):
                    results.append({
                        "source": source_name,
                        "title": title,
                        "published": published,
                        "link": link
                    })
                    
        except Exception as e:
            print(f"[에러] {source_name} 수집 실패: {e}")

    return results

if __name__ == "__main__":
    print("⚽ 최신 이적 루머를 불러오는 중...\n")
    rumors = fetch_transfer_rumors()

    if not rumors:
        print("현재 조건에 맞는 새 이적 루머가 없습니다.")
    else:
        print(f"총 {len(rumors)}건의 이적 관련 소식을 찾았습니다.\n" + "=" * 60)
        for idx, item in enumerate(rumors, 1):
            print(f"{idx}. [{item['source']}] {item['title']}")
            print(f"   - 시간: {item['published']}")
            print(f"   - 링크: {item['link']}\n")
