import time

def fetch_html(tries=3):
    last = None
    for i in range(tries):
        try:
            r = requests.get(
                URL,
                headers={
                    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                                  "Chrome/124.0 Safari/537.36",
                    "Accept-Language": "zh-HK,zh;q=0.9,en;q=0.8",
                },
                timeout=20,
            )
            r.raise_for_status()
            r.encoding = r.apparent_encoding or "utf-8"
            return r.text
        except requests.RequestException as e:
            last = e
            print(f"attempt {i+1} failed: {e}", file=sys.stderr)
            time.sleep(3 * (i + 1))
    print(f"::warning::fetch failed, keeping existing feed: {last}")
    return None


def main():
    html = fetch_html()
    if html is None:
        sys.exit(0)  # 暫時性失敗:不動舊 feed.xml,run 不算失敗
    items = parse_items(html)
    if not items:
        print("::error::No items parsed; page structure may have changed.")
        sys.exit(1)  # 抓到頁面但解析不到:才視為真正問題
    ...
