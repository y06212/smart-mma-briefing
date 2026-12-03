#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
스마트 병무 언론브리핑 - 모바일 웹(GitHub Pages)용 자동 수집 스크립트
- 외부 패키지 없이 Python 표준 라이브러리만으로 동작
- 구글 뉴스 RSS(기본) + NAVER API HUB(선택, 환경변수 주입) 2중 수집
- 결과를 docs/data.json 으로 저장 (모바일 웹앱에서 24h/48h/72h/7일 실시간 필터링)
"""

from __future__ import annotations

import datetime as dt
import email.utils
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

REQUEST_TIMEOUT = 15
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SmartMMABriefing/1.0"
DEFAULT_HOURS = int(os.environ.get("HOURS_LOOKBACK", "168") or "168")

DEFAULT_URGENT_KEYWORDS = [
    "면탈", "오류", "지연", "불만", "사고", "논란", "항의",
    "비리", "사칭", "중단", "누락", "유출", "기피", "적발", "처벌", "휴무",
]

MAJOR_PRESS_KEYWORDS = (
    "연합뉴스", "뉴시스", "뉴스1", "KBS", "MBC", "SBS", "YTN", "JTBC", "MBN", "채널A", "TV조선",
    "조선일보", "중앙일보", "동아일보", "한겨레", "경향신문", "한국일보", "서울신문", "국민일보",
    "세계일보", "문화일보", "매일경제", "한국경제", "서울경제", "머니투데이", "아시아경제",
    "헤럴드경제", "파이낸셜뉴스", "이데일리", "노컷뉴스", "국방일보", "정책브리핑", "대한민국 정책브리핑",
    "강원일보", "강원도민일보", "부산일보", "국제신문", "매일신문", "영남일보", "광주일보", "전남일보",
    "대전일보", "중도일보", "충청일보", "전북일보", "전북도민일보", "경남신문", "경남도민일보", "제민일보", "한라일보",
)

AGENCIES: List[Dict[str, object]] = [
    {
        "id": "gangwon_yeongdong",
        "name": "강원영동병무지청",
        "queries": ["강원영동병무지청", "강원영동 병무지청", "강원영동지청 병무"],
        "aliases": ["강원영동병무지청", "강원영동 병무지청", "강원영동지청", "영동병무지청", "강원영동 지청"],
    },
    {
        "id": "gyeonggi_north",
        "name": "경기북부병무지청",
        "queries": ["경기북부병무지청", "경기북부지청 병무"],
        "aliases": ["경기북부병무지청", "경기북부지청"],
    },
    {
        "id": "incheon",
        "name": "인천병무지청",
        "queries": ["인천병무지청"],
        "aliases": ["인천병무지청", "인천지청 병무"],
    },
    {
        "id": "seoul",
        "name": "서울지방병무청",
        "queries": ["서울지방병무청", "서울병무청"],
        "aliases": ["서울지방병무청", "서울병무청"],
    },
    {
        "id": "busan_ulsan",
        "name": "부산·울산지방병무청",
        "queries": ["부산울산지방병무청", "부산지방병무청"],
        "aliases": ["부산·울산지방병무청", "부산울산지방병무청", "부산지방병무청", "부산울산병무청"],
    },
    {
        "id": "daegu_gyeongbuk",
        "name": "대구·경북지방병무청",
        "queries": ["대구경북지방병무청", "대구지방병무청"],
        "aliases": ["대구·경북지방병무청", "대구경북지방병무청", "대구지방병무청", "대구경북병무청"],
    },
    {
        "id": "gyeongin",
        "name": "경인지방병무청",
        "queries": ["경인지방병무청", "경인병무청"],
        "aliases": ["경인지방병무청", "경인병무청"],
    },
    {
        "id": "gwangju_jeonnam",
        "name": "광주·전남지방병무청",
        "queries": ["광주전남지방병무청", "광주지방병무청"],
        "aliases": ["광주·전남지방병무청", "광주전남지방병무청", "광주지방병무청", "광주전남병무청"],
    },
    {
        "id": "daejeon_chungnam",
        "name": "대전·충남지방병무청",
        "queries": ["대전충남지방병무청", "대전지방병무청"],
        "aliases": ["대전·충남지방병무청", "대전충남지방병무청", "대전지방병무청", "대전충남병무청"],
    },
    {
        "id": "gangwon",
        "name": "강원지방병무청",
        "queries": ["강원지방병무청", "강원병무청"],
        "aliases": ["강원지방병무청", "강원병무청"],
    },
    {
        "id": "chungbuk",
        "name": "충북지방병무청",
        "queries": ["충북지방병무청", "충북병무청"],
        "aliases": ["충북지방병무청", "충북병무청"],
    },
    {
        "id": "jeonbuk",
        "name": "전북지방병무청",
        "queries": ["전북지방병무청", "전북병무청"],
        "aliases": ["전북지방병무청", "전북병무청"],
    },
    {
        "id": "gyeongnam",
        "name": "경남지방병무청",
        "queries": ["경남지방병무청", "경남병무청"],
        "aliases": ["경남지방병무청", "경남병무청"],
    },
    {
        "id": "jeju",
        "name": "제주지방병무청",
        "queries": ["제주지방병무청", "제주병무청"],
        "aliases": ["제주지방병무청", "제주병무청"],
    },
    {
        "id": "hq",
        "name": "병무청(본청·소속기관)",
        "queries": [
            "병무청",
            "병무청 (연합뉴스 OR 뉴시스 OR 뉴스1 OR KBS OR MBC OR SBS OR YTN)",
            "병무청 (조선일보 OR 중앙일보 OR 동아일보 OR 한겨레 OR 경향신문 OR 서울신문 OR 매일경제 OR 한국경제)",
            "중앙병역판정검사소",
            "사회복무연수센터",
            "병무민원상담소",
            "대체역심사위원회",
        ],
        "aliases": [
            "병무청",
            "중앙병역판정검사소",
            "사회복무연수센터",
            "병무민원상담소",
            "대체역심사위원회",
        ],
    },
]

TAG_REGEX = re.compile(r"<[^>]+>")
WHITESPACE_REGEX = re.compile(r"\s+")
NON_ALNUM_KO_REGEX = re.compile(r"[^0-9A-Za-z가-힣\s]")


@dataclass
class NewsArticle:
    title: str
    link: str
    press: str
    published_at: dt.datetime
    summary: str
    agency: str
    source_channel: str
    related_press: List[str] = field(default_factory=list)
    urgent_hits: List[str] = field(default_factory=list)

    @property
    def press_display(self) -> str:
        others = [p for p in self.related_press if p and p != self.press]
        if not others:
            return self.press or "언론사 미상"
        return f"{self.press or '언론사 미상'} 외 {len(others)}곳"


def is_major_press(press: str) -> bool:
    p = (press or "").strip()
    return any(k in p for k in MAJOR_PRESS_KEYWORDS)


def clean_html_text(text: str) -> str:
    if not text:
        return ""
    unescaped = html.unescape(text)
    stripped = TAG_REGEX.sub(" ", unescaped)
    return WHITESPACE_REGEX.sub(" ", stripped).strip()


def parse_pub_date(date_str: str, tz_kst: dt.timezone) -> Optional[dt.datetime]:
    if not date_str:
        return None
    try:
        parsed = email.utils.parsedate_to_datetime(date_str)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=tz_kst)
        return parsed.astimezone(tz_kst)
    except (TypeError, ValueError):
        return None


def classify_agency(title: str, summary: str, hint_agency: str = "병무청(본청·소속기관)") -> str:
    haystack = f"{title} {summary}"
    for agency in AGENCIES:
        if agency["id"] == "hq":
            continue
        for alias in agency["aliases"]:
            if str(alias) in haystack:
                return str(agency["name"])
    if hint_agency and hint_agency != "병무청(본청·소속기관)":
        return hint_agency
    return "병무청(본청·소속기관)"


def title_tokens(title: str) -> set:
    normalized = NON_ALNUM_KO_REGEX.sub(" ", title.lower())
    return {w for w in normalized.split() if len(w) >= 2}


def is_similar_title(title_a: str, title_b: str, threshold: float = 0.58) -> bool:
    ta = title_tokens(title_a)
    tb = title_tokens(title_b)
    if not ta or not tb:
        return title_a.strip() == title_b.strip()
    inter = len(ta & tb)
    union = len(ta | tb)
    return (inter / union) >= threshold


def deduplicate_articles(articles: Sequence[NewsArticle]) -> List[NewsArticle]:
    sorted_items = sorted(
        articles,
        key=lambda a: (1 if is_major_press(a.press) else 0, a.published_at),
        reverse=True,
    )
    result: List[NewsArticle] = []
    seen_links = set()
    for art in sorted_items:
        if art.link and art.link in seen_links:
            continue
        merged = False
        for existing in result:
            if existing.agency == art.agency and is_similar_title(existing.title, art.title):
                if art.press and art.press != existing.press and art.press not in existing.related_press:
                    existing.related_press.append(art.press)
                if len(art.summary) > len(existing.summary):
                    existing.summary = art.summary
                merged = True
                break
        if not merged:
            if art.link:
                seen_links.add(art.link)
            result.append(art)
    return result


def http_get(url: str, headers: Optional[Dict[str, str]] = None) -> bytes:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    last_exc: Optional[Exception] = None
    for attempt in range(2):
        time.sleep(0.8 if attempt > 0 else 0.15)
        try:
            req = urllib.request.Request(url, headers=req_headers)
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code not in (429, 500, 502, 503, 504):
                raise
        except (urllib.error.URLError, TimeoutError) as exc:
            last_exc = exc
    if last_exc:
        raise last_exc
    raise RuntimeError("네트워크 요청 실패")


def fetch_google_rss(query: str, agency_name: str, cutoff: dt.datetime, tz_kst: dt.timezone) -> List[NewsArticle]:
    encoded = urllib.parse.quote_plus(query)
    url = f"https://news.google.com/rss/search?q={encoded}&hl=ko&gl=KR&ceid=KR:ko"
    raw = http_get(url)
    root = ET.fromstring(raw)
    items: List[NewsArticle] = []
    for item in root.findall("./channel/item"):
        raw_title = clean_html_text(item.findtext("title", ""))
        link = (item.findtext("link", "") or "").strip()
        pub_dt = parse_pub_date(item.findtext("pubDate", ""), tz_kst)
        if not raw_title or not pub_dt or pub_dt < cutoff:
            continue
        press = clean_html_text(item.findtext("source", ""))
        if press.startswith(("http://", "https://")):
            press = urllib.parse.urlparse(press).netloc.replace("www.", "") or press
        title = raw_title
        if not press and " - " in raw_title:
            parts = raw_title.rsplit(" - ", 1)
            title, press = parts[0].strip(), parts[1].strip()
        elif press and raw_title.endswith(f" - {press}"):
            title = raw_title[: -(len(press) + 3)].strip()
        summary = clean_html_text(item.findtext("description", ""))
        if summary == raw_title or summary.startswith(title):
            summary = ""
        detected_agency = classify_agency(title, summary, agency_name)
        items.append(
            NewsArticle(
                title=title,
                link=link,
                press=press or "언론사 미상",
                published_at=pub_dt,
                summary=summary,
                agency=detected_agency,
                source_channel="구글 뉴스 RSS",
            )
        )
    return items


def fetch_naver_api(
    query: str,
    agency_name: str,
    cutoff: dt.datetime,
    tz_kst: dt.timezone,
    client_id: str,
    client_secret: str,
) -> List[NewsArticle]:
    encoded = urllib.parse.quote(query)
    url = (
        f"https://naverapihub.apigw.ntruss.com/search/v1/news"
        f"?query={encoded}&display=30&start=1&sort=date&format=json"
    )
    headers = {
        "X-NCP-APIGW-API-KEY-ID": client_id,
        "X-NCP-APIGW-API-KEY": client_secret,
    }
    raw = http_get(url, headers=headers)
    data = json.loads(raw.decode("utf-8"))
    items: List[NewsArticle] = []
    for entry in data.get("items", []):
        title = clean_html_text(entry.get("title", ""))
        summary = clean_html_text(entry.get("description", ""))
        link = (entry.get("originallink") or entry.get("link") or "").strip()
        pub_dt = parse_pub_date(entry.get("pubDate", ""), tz_kst)
        if not title or not pub_dt or pub_dt < cutoff:
            continue
        domain = urllib.parse.urlparse(link).netloc.replace("www.", "")
        detected_agency = classify_agency(title, summary, agency_name)
        items.append(
            NewsArticle(
                title=title,
                link=link,
                press=domain or "네이버 뉴스",
                published_at=pub_dt,
                summary=summary,
                agency=detected_agency,
                source_channel="NAVER API HUB",
            )
        )
    return items


def collect_and_write(output_path: Path, hours_lookback: int = DEFAULT_HOURS) -> Dict[str, object]:
    tz_kst = dt.timezone(dt.timedelta(hours=9))
    now_kst = dt.datetime.now(tz_kst)
    cutoff = now_kst - dt.timedelta(hours=hours_lookback)

    naver_id = os.environ.get("NAVER_CLIENT_ID", "").strip()
    naver_secret = os.environ.get("NAVER_CLIENT_SECRET", "").strip()
    use_naver = bool(naver_id and naver_secret)

    collected: List[NewsArticle] = []
    errors: List[str] = []
    days = max(1, (hours_lookback + 23) // 24)

    for agency in AGENCIES:
        agency_name = str(agency["name"])
        for q in agency["queries"]:
            query = str(q)
            try:
                collected.extend(fetch_google_rss(query, agency_name, cutoff, tz_kst))
                if agency_name == "병무청(본청·소속기관)" and query == "병무청":
                    collected.extend(fetch_google_rss(f"{query} when:{days}d", agency_name, cutoff, tz_kst))
            except Exception as exc:
                errors.append(f"[구글 RSS] {agency_name}({query}): {exc}")
            if use_naver:
                try:
                    collected.extend(fetch_naver_api(query, agency_name, cutoff, tz_kst, naver_id, naver_secret))
                except Exception as exc:
                    errors.append(f"[네이버 API] {agency_name}({query}): {exc}")

    deduped = deduplicate_articles(collected)
    for art in deduped:
        haystack = f"{art.title} {art.summary}"
        art.urgent_hits = [kw for kw in DEFAULT_URGENT_KEYWORDS if kw in haystack]

    payload = {
        "generated_at": now_kst.isoformat(),
        "generated_str": now_kst.strftime("%Y-%m-%d %H:%M"),
        "hours_lookback": hours_lookback,
        "agencies": [str(a["name"]) for a in AGENCIES],
        "urgent_keywords": DEFAULT_URGENT_KEYWORDS,
        "articles": [
            {
                "title": art.title,
                "link": art.link,
                "press": art.press,
                "press_display": art.press_display,
                "related_press": art.related_press,
                "published_at": art.published_at.isoformat(),
                "published_str": art.published_str if hasattr(art, "published_str") else art.published_at.strftime("%Y-%m-%d %H:%M"),
                "date_key": art.published_at.strftime("%Y-%m-%d"),
                "summary": art.summary,
                "agency": art.agency,
                "source_channel": art.source_channel,
                "urgent_hits": art.urgent_hits,
                "is_major": is_major_press(art.press),
            }
            for art in deduped
        ],
        "error_count": len(errors),
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not deduped and errors and output_path.exists():
        return payload
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "docs" / "data.json"
    res = collect_and_write(out)
    print(f"완료: 총 {len(res['articles'])}건 저장 ({out})")
