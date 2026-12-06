"""九州経済産業局（公募中）と中小機構（調達・公募情報 > 公募情報）の新着を ntfy で通知する。"""
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from html import unescape
from urllib.parse import urljoin

STATE_PATH = "koubo_state.json"
NTFY_SERVER = "https://ntfy.sh"
NTFY_TOPIC = "kyushu-koubo-n3yu2fk6ct"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


def clean(text):
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", unescape(text)).strip()


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace")


def parse_meti(html, base):
    m = re.search(r'id="start".*?<table>(.*?)</table>', html, re.S)
    if not m:
        return None
    items = []
    for row in re.findall(r"<tr>(.*?)</tr>", m.group(1), re.S):
        a = re.search(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', row, re.S)
        if not a:
            continue
        tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        period = clean(tds[1]) if len(tds) > 1 else ""
        items.append({
            "title": clean(a.group(2)),
            "url": urljoin(base, a.group(1)),
            "note": period,
        })
    return items


def parse_smrj(html, base):
    blocks = re.findall(r'<li class="offering-menu__item">(.*?)</li>', html, re.S)
    if not blocks:
        return None
    items = []
    for b in blocks:
        a = re.search(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', b, re.S)
        if not a:
            continue
        txt = re.search(r'<p class="offering-menu__item--text">(.*?)</p>', b, re.S)
        note = clean(txt.group(1)) if txt else ""
        items.append({
            "title": clean(a.group(2)),
            "url": urljoin(base, a.group(1)),
            "note": note,
        })
    return items


SOURCES = [
    {
        "key": "meti_kyushu",
        "name": "九州経済産業局",
        "url": "https://www.kyushu.meti.go.jp/support/index.html",
        "parse": parse_meti,
    },
    {
        "key": "smrj",
        "name": "中小機構（公募情報）",
        "url": "https://www.smrj.go.jp/procurement/solicitation/index.html",
        "parse": parse_smrj,
    },
]


def notify(title, message, click=None):
    payload = {"topic": NTFY_TOPIC, "title": title, "message": message[:3500]}
    if click:
        payload["click"] = click
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        NTFY_SERVER, data=data, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(f"notified: {title} ({resp.status})")
    except Exception as e:
        print(f"notify failed: {e}", file=sys.stderr)


def load_state():
    if not os.path.exists(STATE_PATH):
        return {}
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError:
        return {}
    return data.get("sources", {})


def main():
    old = load_state()
    new_sources = {}
    started = []

    for src in SOURCES:
        key, name, url = src["key"], src["name"], src["url"]
        prev = old.get(key, {}).get("items")
        try:
            items = src["parse"](fetch(url), url)
        except Exception as e:
            print(f"{name}: fetch failed: {e}", file=sys.stderr)
            items = None

        if items is None:
            notify(f"{name}ウォッチ 要確認",
                   "ページを読み取れませんでした（構造変更や一時的な障害の可能性）。手動で確認してください。",
                   click=url)
            if prev is not None:
                new_sources[key] = old[key]
            continue

        new_sources[key] = {"items": items}

        if prev is None:
            started.append(f"・{name}：現在{len(items)}件")
            continue

        old_urls = {i["url"] for i in prev}
        fresh = [i for i in items if i["url"] not in old_urls]
        if fresh:
            lines = [f"・{i['title']}（{i['note']}）\n{i['url']}" for i in fresh]
            notify(f"【新着】{name} {len(fresh)}件", "\n\n".join(lines),
                   click=fresh[0]["url"] if len(fresh) == 1 else url)
        else:
            print(f"{name}: no new items")

    if started:
        notify("公募ウォッチ 開始",
               "初回チェックが完了しました。\n" + "\n".join(started)
               + "\n次回以降、新着があれば通知します。")

    state = {
        "last_checked": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": new_sources,
    }
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
