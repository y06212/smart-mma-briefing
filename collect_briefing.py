#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
스마트 병무 언론브리핑 - 모바일 웹(GitHub Pages)용 자동 수집 스크립트
- 외부 패키지 없이 Python 표준 라이브러리만으로 동작
- 구글 뉴스 RSS(기본) + NAVER API HUB(선택, 환경변수 주입) 2중 수집
- 결과를 docs/data.json 으로 저장 (모바일 웹앱에서 24h/48h/72h/7일 실시간 필터링)
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import html
import http.client
import json
import os
import re
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

REQUEST_TIMEOUT = 8
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SmartMMABriefing/1.0"
DEFAULT_HOURS = 168
KST = dt.timezone(dt.timedelta(hours=9))
HQ = "병무청(본청·소속기관)"
DEFENSE = "국방"
DEFENSE_QUERIES = (
    "국방부 국방정책", "전작권", "한미 연합훈련", "북핵 대화", "한반도 안보",
    "군 항공 사고", "군 헬기 부품 낙하", "수리온 헬기 사고", "방위사업청", "군 장병 복지",
)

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
    "대전일보", "중도일보", "충청일보", "전북일보", "전북도민일보", "경남신문", "경남도민일보", "경남도민신문", "제민일보", "한라일보",
)

AGENCIES: List[Dict[str, object]] = [
    {
        "id": "gangwon_yeongdong",
        "name": "강원영동병무지청",
        "queries": ["강원영동병무지청", "강원영동 병무지청", "강원영동지청 병무"],
        "aliases": ["강원영동병무지청", "강원영동지청", "영동병무지청", "강원영동병무청"],
    },
    {
        "id": "gyeonggi_north",
        "name": "경기북부병무지청",
        "queries": ["경기북부병무지청", "경기북부지청 병무"],
        "aliases": ["경기북부병무지청", "경기북부지청", "경기북부병무청"],
    },
    {
        "id": "incheon",
        "name": "인천병무지청",
        "queries": ["인천병무지청"],
        "aliases": ["인천병무지청", "인천병무청"],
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
        "aliases": ["경인지방병무청", "경인병무청", "경기지방병무청"],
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
        "queries": ["경남지방병무청", "경남병무청", "경남청장 병역진로설계", "찾아가는 병역진로설계"],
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
        "name": HQ,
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

# 공백·가운뎃점 표기만 허용하여 다른 단어 사이를 넘어 일치시키지 않는다.
AGENCY_SEPARATOR = r"[\s·ㆍᆞ・.\-]*"
AGENCY_PATTERNS = [
    (agency["name"], [
        re.compile(r"(?<![\w])" + AGENCY_SEPARATOR.join(map(re.escape, alias)))
        for alias in sorted({re.sub(r"[\s·ㆍ・.\-]", "", a) for a in agency["aliases"]})
    ])
    for agency in AGENCIES if agency["id"] != "hq"
]

PRESS_DOMAINS = {
    "yna.co.kr": "연합뉴스", "newsis.com": "뉴시스", "news1.kr": "뉴스1",
    "kbs.co.kr": "KBS", "imbc.com": "MBC", "mbc.co.kr": "MBC", "sbs.co.kr": "SBS",
    "ytn.co.kr": "YTN", "jtbc.co.kr": "JTBC", "jtbcnews.co.kr": "JTBC", "mbn.co.kr": "MBN",
    "ichannela.com": "채널A", "tvchosun.com": "TV조선", "chosun.com": "조선일보",
    "joongang.co.kr": "중앙일보", "donga.com": "동아일보", "hani.co.kr": "한겨레",
    "khan.co.kr": "경향신문", "hankookilbo.com": "한국일보", "seoul.co.kr": "서울신문",
    "kmib.co.kr": "국민일보", "segye.com": "세계일보", "munhwa.com": "문화일보",
    "mk.co.kr": "매일경제", "hankyung.com": "한국경제", "sedaily.com": "서울경제",
    "mt.co.kr": "머니투데이", "asiae.co.kr": "아시아경제", "heraldcorp.com": "헤럴드경제",
    "fnnews.com": "파이낸셜뉴스", "edaily.co.kr": "이데일리", "nocutnews.co.kr": "노컷뉴스",
    "kookbang.dema.mil.kr": "국방일보", "korea.kr": "정책브리핑", "kwnews.co.kr": "강원일보",
    "kado.net": "강원도민일보", "busan.com": "부산일보", "kookje.co.kr": "국제신문",
    "imaeil.com": "매일신문", "yeongnam.com": "영남일보", "kwangju.co.kr": "광주일보",
    "jnilbo.com": "전남일보", "daejonilbo.com": "대전일보", "joongdo.co.kr": "중도일보",
    "ccdailynews.com": "충청일보", "jjan.kr": "전북일보", "domin.co.kr": "전북도민일보",
    "knnews.co.kr": "경남신문", "gndomin.com": "경남도민신문", "idomin.com": "경남도민일보", "jemin.com": "제민일보",
    "ihalla.com": "한라일보",
}
UNKNOWN_PRESS = "언론사 미상"
PORTALS = {"n.news.naver.com", "news.naver.com", "m.news.naver.com", "news.google.com"}
PRESS_ALIASES = {name.casefold(): name for name in MAJOR_PRESS_KEYWORDS}
PRESS_ALIASES.update({
    "뉴스1코리아": "뉴스1", "연합뉴스 한민족센터": "연합뉴스", "서울pn": "서울신문",
    "대한민국 정책브리핑": "정책브리핑",
})
for broadcaster in ("KBS", "MBC", "SBS", "YTN", "JTBC", "MBN", "채널A", "TV조선"):
    for suffix in ("뉴스", " 뉴스"):
        PRESS_ALIASES[(broadcaster + suffix).casefold()] = broadcaster

SENSITIVE_QUERY_KEYS = {
    "apikey", "clientid", "clientsecret", "token", "accesstoken", "refreshtoken",
    "password", "passwd", "authorization", "credential", "signature", "sig", "sessionid",
    "xncpapigwapikey", "xncpapigwapikeyid",
}
PRIVATE_TEXT = re.compile(
    r"(?<!\d)\d{6}\s*[-–]\s*[1-8]\d{6}(?!\d)|"
    r"(?<!\d)01[016789][ -]?\d{3,4}[ -]?\d{4}(?!\d)|"
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
)
ARTICLE_URL = re.compile(r"(?:https?://|www\.)[^\s<>\[\]()\"']+", re.I)
PLACE_REFERENCE = re.compile(
    r"병무\s*(?:지\s*)?청\s*(?:역\s*(?:점|세권|사)?(?=$|[^가-힣]|에서|으로|인근|주변|은|는|이|가|에|의|도)"
    r"|(?:앞|뒤|옆|맞은편|건너편|사거리|정류장|인근|부근|주변|방면|입구)(?=$|[^가-힣]|에서|으로|에|의|은|는))"
)
AGENCY_MENTION = re.compile(r"병무\s*(?:지\s*)?청|병무\s*청장|중앙\s*병역판정검사소|병무\s*민원상담소")
BRIEFING_TOPIC = re.compile(
    r"병역\s*(?:판정|검사|의무|기피|거부|면탈|명문가|이행|준비역|진로|특례|처분|법|자원|제도|지정업체|문화)"
    r"|(?:병역을|병역에|병역은)\s|병무\s*(?:행정|민원|상담|담당|지갑)|사회\s*복무\s*(?:요원|연수센터)"
    r"|대체\s*역\s*(?:심사|복무)|(?:현역병|모집병|입영|입대)\s*(?:모집|연기|통지|신청|대상|일자|자원)"
    r"|입영\s*(?:판정검사|지원|기피|거부|장병)|현역\s*(?:입영|입대)|기술\s*행정병|대체\s*복무|징병\s*검사"
    r"|동원\s*(?:훈련|소집)|동반\s*입대병|전문\s*연구\s*요원|산업\s*기능\s*요원"
    r"|국군\s*체육\s*부대|나라\s*사랑\s*카드|과학\s*기술\s*병"
)
DEFENSE_TOPIC = re.compile(
    r"전작권|전시\s*작전통제권|연합\s*지휘구조|국방\s*(?:정책|개혁|예산|장관|부)|방위\s*사업청"
    r"|합동\s*참모본부|한[·\s-]*미\s*(?:연합|군사|국방)|연합\s*(?:훈련|군사연습)"
    r"|북핵|한반도\s*(?:안보|비핵화)|북한[^.!?]{0,24}(?:비핵화|핵협상|핵 협상|도발|미사일)|북[·\s-]*미\s*(?:대화|정상회담|협상)"
    r"|(?:육군|해군|공군|해병대|군용|군|수리온)\s*[^.!?]{0,10}(?:헬기|항공기|군용기|함정|전투기)"
    r"|(?:군\s*)?장병\s*(?:복지|급식|안전)|군\s*(?:복무환경|인권|사망사고)"
)
DEFENSE_NOISE = re.compile(r"\b(?:테마주|관련주|주가전망|주가 전망|종목 마감|증시 마감)\b")
DEFENSE_PLACE = re.compile(r"국방\s*부\s*(?:청사\s*)?(?:인근|앞|부근|맞은편|주변|입구)")
OFFICE_SHORT_TITLE = (
    ("경남지방병무청", re.compile(r"(?<!\w)경남\s*청(?:장)?")),
    ("대구·경북지방병무청", re.compile(r"(?<!\w)경북\s*청(?:장)?")),
)
EXCERPT_BREAK = re.compile(r"\.{2,}|…+|(?<=[.!?])\s+")
PHOTO_CAPTION = re.compile(r"기사\s*내용과\s*(?:직접적인\s*)?관련(?:이\s*없는|은\s*없음)\s*(?:사진|이미지)[.!?]?")
UNICODE_CONTROLS = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")
HOST_PATTERN = re.compile(r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.?\Z")
HEADLINE_PREFIX = re.compile(r"^\s*(?:\[(?:속보|종합|단독|현장|포토|영상)(?:\s*\d+보)?\]\s*)+")
TOKEN_PATTERN = re.compile(r"[\w]+")
NUMBER_PATTERN = re.compile(r"\d+(?:[.,]\d+)*\s*(?:명|건|일|개월|년|만원|원|%|세)?")
OPPOSITE_HEADLINE_TERMS = (
    ("무죄", "유죄"), ("허용", "금지"), ("재개", "중단"), ("가능", "불가"), ("도입", "폐지"),
)
URGENT_PATTERNS = {
    keyword: re.compile(
        r"(?:개인정보|정보|기밀|자료|병역|입영|검사|업무|전산|접수|훈련|복무|교통|안전)?"
        + keyword + r"(?:은|는|이|가|을|를|도|의|에|로|과|와|으로|에서|까지|부터|되\w*|됐\w*|"
        r"하\w*|해\w*|한|할|함|자|자들|건|율|률|자에|사건|사고|피해|혐의|범죄|업체|주의|여부|우려|사례|문제|행위|일|일정)?"
    )
    for keyword in DEFAULT_URGENT_KEYWORDS
}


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
    alternate_links: Tuple[str, ...] = ()

    @property
    def press_display(self) -> str:
        count = len(self.related_press)
        return f"{self.press} 외 {count}곳" if count else self.press


def clean_html_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    # 출처가 삽입한 <b>는 단어 중간에도 올 수 있다.
    value = re.sub(r"</?b\b[^>]*>", "", value, flags=re.I)
    value = re.sub(r"<[^>]+>", " ", html.unescape(value))
    return " ".join(UNICODE_CONTROLS.sub(" ", value).split())


def public_text(value: object) -> str:
    return PRIVATE_TEXT.sub("[가림]", clean_html_text(value))


def article_text(value: object) -> str:
    cleaned = " ".join(ARTICLE_URL.sub(" ", public_text(value)).split())
    return re.sub(r"\s+[|·–—-]\s*$", "", cleaned).strip()


def article_summary(title: str, value: object) -> str:
    summary = article_text(value)
    if summary.rstrip(" .…") == title.rstrip(" .…"):
        return ""
    return summary


def article_context(value: str) -> str:
    return PLACE_REFERENCE.sub(" ", unicodedata.normalize("NFKC", clean_html_text(value)))


def is_relevant_article(title: str, summary: str) -> bool:
    # 제목에 업무 근거가 없으면 설명의 첫 문장에 실제 관련 내용이 있는지 확인한다.
    # 글 후반의 제휴 사례나 장소·사진 설명만으로 본문 전체를 수집하지 않는다.
    summary = PHOTO_CAPTION.split(article_context(summary), maxsplit=1)[-1].strip(" .…")
    lead = EXCERPT_BREAK.split(summary, maxsplit=1)[0]
    return any(AGENCY_MENTION.search(context) or BRIEFING_TOPIC.search(context)
               for context in (article_context(title), lead))


def is_defense_article(title: str, summary: str) -> bool:
    headline = DEFENSE_PLACE.sub(" ", article_context(title))
    lead = EXCERPT_BREAK.split(PHOTO_CAPTION.split(article_context(summary), maxsplit=1)[-1].strip(" .…"), maxsplit=1)[0]
    return not DEFENSE_NOISE.search(headline) and bool(DEFENSE_TOPIC.search(headline) or
                                                     DEFENSE_TOPIC.search(DEFENSE_PLACE.sub(" ", lead)))


def safe_url(value: object) -> str:
    if not isinstance(value, str) or len(value) > 4096:
        return ""
    # 브라우저가 별도로 해석하는 제어문자, 역슬래시, 사용자정보를 허용하지 않는다.
    if UNICODE_CONTROLS.search(value) or "\\" in value:
        return ""
    value = value.strip(" ")
    if any(char.isspace() for char in value) or not re.match(r"https?://", value, re.I):
        return ""
    try:
        url = urllib.parse.urlsplit(value)
        host = (url.hostname or "").encode("idna").decode("ascii")
        if not HOST_PATTERN.fullmatch(host) or url.username is not None or url.password is not None:
            return ""
        port = url.port
        if port == 0 or url.netloc.endswith(":"):
            return ""
        for segment in re.split("[&;]", url.query):
            raw_key, _, raw_value = segment.partition("=")
            key = urllib.parse.unquote_plus(raw_key)
            key = re.sub(r"[^a-z0-9]", "", key.lower())
            if key in SENSITIVE_QUERY_KEYS or key.startswith(("xamz", "xgoog")):
                return ""
            if key == "key" and not re.fullmatch(r"[0-9]{1,20}", urllib.parse.unquote_plus(raw_value)):
                return ""
        if PRIVATE_TEXT.search(urllib.parse.unquote(value)):
            return ""
        return urllib.parse.urlunsplit((url.scheme, url.netloc, url.path, url.query, ""))
    except (UnicodeError, ValueError):
        return ""


def url_host(link: str) -> str:
    return (urllib.parse.urlsplit(link).hostname or "").lower().rstrip(".")


def resolve_press(name: str, host: str = "") -> str:
    name = " ".join(unicodedata.normalize("NFKC", name).split())
    if name.lower().startswith(("http://", "https://")):
        name = url_host(safe_url(name))
    origin = (host or name).casefold().strip(".")
    if origin in PORTALS:
        origin = name.casefold().strip(".")
    while origin:
        if origin in PRESS_DOMAINS:
            return PRESS_DOMAINS[origin]
        origin = origin.partition(".")[2]
    if name.casefold() in PRESS_ALIASES:
        return PRESS_ALIASES[name.casefold()]
    if name:
        return name.removeprefix("www.")
    if host and host not in PORTALS:
        return host.removeprefix("www.")
    return UNKNOWN_PRESS


def is_major_press(press: str) -> bool:
    return resolve_press(press) in MAJOR_PRESS_KEYWORDS


def related_publishers(values: object, press: str) -> List[str]:
    if not isinstance(values, list):
        return []
    return sorted({name for value in values if (name := resolve_press(public_text(value))) not in (press, UNKNOWN_PRESS)})


def parse_pub_date(date_str: object, tz_kst: dt.timezone) -> Optional[dt.datetime]:
    if not isinstance(date_str, str) or not date_str:
        return None
    try:
        parsed = email.utils.parsedate_to_datetime(date_str)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=tz_kst)
        return parsed.astimezone(tz_kst)
    except (TypeError, ValueError, OverflowError):
        return None


def classify_agency(title: str, summary: str) -> str:
    for text in map(article_context, (title, summary)):
        matches = [name for name, aliases in AGENCY_PATTERNS if any(p.search(text) for p in aliases)]
        if len(matches) == 1:
            return matches[0]
        if matches:
            return HQ
    context = article_context(title)
    if BRIEFING_TOPIC.search(context):
        for agency, pattern in OFFICE_SHORT_TITLE:
            if pattern.search(context):
                return agency
    # 검색어는 수집 범위를 넓히는 용도다. 제목·요약에서 확인되는 명칭만 분류에 사용한다.
    return HQ


def article_group(title: str, summary: str, *, include_defense: bool = False) -> Optional[str]:
    if is_relevant_article(title, summary):
        return classify_agency(title, summary)
    if include_defense and is_defense_article(title, summary):
        return DEFENSE
    return None


def detect_urgent_keywords(title: str, summary: str) -> List[str]:
    text = unicodedata.normalize("NFKC", clean_html_text(f"{title} {summary}"))
    tokens = TOKEN_PATTERN.findall(text)
    # '사고방식', '논란이론'처럼 별개 단어에 들어 있는 일치는 잡지 않는다.
    return [keyword for keyword, pattern in URGENT_PATTERNS.items()
            if any(pattern.fullmatch(token) for token in tokens)]


def canonical_url(link: str) -> str:
    link = safe_url(link)
    if not link:
        return ""
    url = urllib.parse.urlsplit(link)
    host = url_host(link)
    port = "" if url.port in (None, 80 if url.scheme == "http" else 443) else f":{url.port}"
    query = []
    for part in url.query.split("&"):
        key = urllib.parse.unquote_plus(part.partition("=")[0]).lower()
        tracking = key.startswith("utm_") or key in {"fbclid", "gclid", "dclid", "msclkid"}
        google_locale = host == "news.google.com" and key in {"oc", "ceid", "hl", "gl"}
        if part and not (tracking or google_locale):
            query.append(part)
    return f"{host}{port}{url.path or '/'}" + (f"?{'&'.join(query)}" if query else "")


def headline_tokens(title: str) -> Tuple[str, ...]:
    normalized = unicodedata.normalize("NFKC", title).casefold()
    return tuple(TOKEN_PATTERN.findall(HEADLINE_PREFIX.sub("", normalized)))


def is_similar_title(title_a: str, title_b: str) -> bool:
    tokens_a, tokens_b = headline_tokens(title_a), headline_tokens(title_b)
    if not tokens_a or not tokens_b:
        return False
    if "".join(tokens_a) == "".join(tokens_b):
        return max(len(tokens_a), len(tokens_b)) >= 3 and sum(map(len, tokens_a)) >= 10
    numbers_a = NUMBER_PATTERN.findall(unicodedata.normalize("NFKC", title_a))
    numbers_b = NUMBER_PATTERN.findall(unicodedata.normalize("NFKC", title_b))
    if {"".join(n.split()) for n in numbers_a} != {"".join(n.split()) for n in numbers_b}:
        return False
    tail_a, tail_b = " ".join(tokens_a), " ".join(tokens_b)
    if any((a in tail_a and b in tail_b) or (b in tail_a and a in tail_b) for a, b in OPPOSITE_HEADLINE_TERMS):
        return False
    set_a, set_b = set(tokens_a), set(tokens_b)
    common = set_a & set_b
    return len(common) >= 5 and len(common) / len(set_a | set_b) >= 0.75


def representative_key(article: NewsArticle) -> tuple:
    host = url_host(article.link)
    return (
        is_major_press(article.press), article.press != UNKNOWN_PRESS,
        host not in PORTALS, article.published_at, bool(article.summary),
        article.link, article.title, article.press, article.summary, article.source_channel,
    )


def merge_articles(first: NewsArticle, second: NewsArticle) -> NewsArticle:
    presses = {p for p in (first.press, second.press, *first.related_press, *second.related_press)
               if p and p not in (first.press, UNKNOWN_PRESS)}
    hits = set(first.urgent_hits or detect_urgent_keywords(first.title, first.summary))
    hits.update(second.urgent_hits or detect_urgent_keywords(second.title, second.summary))
    agency = first.agency
    if agency == DEFENSE or second.agency == DEFENSE:
        agency = second.agency if agency == DEFENSE else agency
    elif agency == HQ or (second.agency != HQ and second.agency != first.agency):
        agency = classify_agency(first.title, second.title + " " + first.summary + " " + second.summary)
    links = tuple(sorted({second.link, *first.alternate_links, *second.alternate_links} - {first.link, ""}))
    return replace(
        first, agency=agency, related_press=sorted(presses), alternate_links=links,
        summary=max((first.summary, second.summary), key=len),
        urgent_hits=[kw for kw in DEFAULT_URGENT_KEYWORDS if kw in hits],
    )


def article_links(article: NewsArticle) -> set:
    return {key for link in (article.link, *article.alternate_links) if (key := canonical_url(link))}


def deduplicate_articles(articles: Sequence[NewsArticle]) -> List[NewsArticle]:
    ordered = sorted(
        (replace(article, press=resolve_press(article.press),
                 related_press=related_publishers(article.related_press, resolve_press(article.press))) for article in articles),
        key=representative_key, reverse=True,
    )
    # 먼저 동일 URL 및 같은 네이버 기사에 딸린 원문 링크를 묶는다.
    groups: Dict[int, NewsArticle] = {}
    link_groups: Dict[str, int] = {}
    for index, article in enumerate(ordered):
        keys = article_links(article)
        matches = sorted({link_groups[key] for key in keys if key in link_groups})
        if matches:
            group_id = matches[0]
            for other_id in matches[1:]:
                groups[group_id] = merge_articles(groups[group_id], groups.pop(other_id))
            article = merge_articles(groups[group_id], article)
            keys = article_links(article)
        else:
            group_id = index
        groups[group_id] = article
        for key in keys:
            link_groups[key] = group_id

    # 다른 URL의 유사 제목은 같은 기관과 가까운 보도 시각에서만 비교한다.
    result: List[NewsArticle] = []
    for article in sorted(groups.values(), key=representative_key, reverse=True):
        for index, existing in enumerate(result):
            same_agency = existing.agency == article.agency
            one_unclassified = HQ in (existing.agency, article.agency) and DEFENSE not in (existing.agency, article.agency)
            same_headline = headline_tokens(existing.title) == headline_tokens(article.title)
            if (same_agency or (one_unclassified and same_headline)) and (
                abs(existing.published_at - article.published_at) <= dt.timedelta(hours=36)
            ) and is_similar_title(existing.title, article.title):
                result[index] = merge_articles(existing, article)
                break
        else:
            result.append(article)
    return result


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def http_get(url: str, headers: Optional[Dict[str, str]] = None) -> bytes:
    req_headers = {"User-Agent": USER_AGENT, **(headers or {})}
    opener = urllib.request.build_opener(NoRedirect())
    for attempt in range(3):
        try:
            request = urllib.request.Request(url, headers=req_headers)
            with opener.open(request, timeout=REQUEST_TIMEOUT) as response:
                data = response.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise ValueError("응답 크기 제한 초과")
            if not data.strip():
                raise urllib.error.URLError("빈 응답")
            return data
        except urllib.error.HTTPError as exc:
            if attempt == 2 or exc.code not in {408, 429, 500, 502, 503, 504}:
                raise
        except (OSError, http.client.HTTPException):
            if attempt == 2:
                raise
        time.sleep(0.5 * 2 ** attempt)
    raise AssertionError("요청 재시도 종료")


def fetch_google_rss(query: str, cutoff: dt.datetime, now: dt.datetime, *, include_defense: bool = False) -> List[NewsArticle]:
    params = urllib.parse.urlencode({"q": query, "hl": "ko", "gl": "KR", "ceid": "KR:ko"})
    root = ET.fromstring(http_get(f"https://news.google.com/rss/search?{params}"))
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise ValueError("RSS 형식 오류")
    items = []
    for item in channel.findall("item"):
        raw_title = public_text(item.findtext("title", ""))
        link = safe_url(item.findtext("link", ""))
        pub_dt = parse_pub_date(item.findtext("pubDate", ""), KST)
        if not raw_title or not link or not pub_dt or not cutoff <= pub_dt <= now:
            continue
        source = item.find("source")
        source_name = public_text(source.text) if source is not None else ""
        source_url = safe_url(source.get("url")) if source is not None else ""
        title = raw_title
        if source_name and title.endswith(f" - {source_name}"):
            title = title[: -(len(source_name) + 3)].strip()
        elif not source_name and " - " in title:
            title, source_name = title.rsplit(" - ", 1)
        summary = public_text(item.findtext("description", ""))
        if summary.startswith(raw_title) or summary == title:
            summary = summary.removeprefix(raw_title).removeprefix(title).strip(" -")
            if summary == source_name:
                summary = ""
        title = article_text(title)
        summary = article_summary(title, summary)
        group = article_group(title, summary, include_defense=include_defense)
        if not title or group is None:
            continue
        items.append(NewsArticle(
            title, link, resolve_press(source_name, url_host(source_url) or url_host(link)),
            pub_dt, summary, group, "구글 뉴스 RSS",
        ))
    return items


def fetch_naver_api(
    query: str, cutoff: dt.datetime, now: dt.datetime, client_id: str, client_secret: str,
    *, include_defense: bool = False,
) -> List[NewsArticle]:
    params = urllib.parse.urlencode({"query": query, "display": 30, "start": 1, "sort": "date", "format": "json"})
    headers = {"X-NCP-APIGW-API-KEY-ID": client_id, "X-NCP-APIGW-API-KEY": client_secret}
    data = json.loads(http_get(f"https://naverapihub.apigw.ntruss.com/search/v1/news?{params}", headers))
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("뉴스 검색 응답 형식 오류")
    items = []
    for entry in data["items"]:
        if not isinstance(entry, dict):
            continue
        title = article_text(entry.get("title"))
        summary = article_summary(title, entry.get("description"))
        original = safe_url(entry.get("originallink"))
        portal = safe_url(entry.get("link"))
        link = original or portal
        pub_dt = parse_pub_date(entry.get("pubDate"), KST)
        group = article_group(title, summary, include_defense=include_defense)
        if not title or not link or not pub_dt or not cutoff <= pub_dt <= now or group is None:
            continue
        items.append(NewsArticle(
            title, link, resolve_press("", url_host(link)), pub_dt, summary,
            group, "NAVER API HUB",
            alternate_links=(portal,) if portal and portal != link else (),
        ))
    return items


def serialize_article(article: NewsArticle) -> dict:
    return {
        "title": article.title,
        "link": article.link,
        "press": article.press,
        "press_display": article.press_display,
        "related_press": article.related_press,
        "published_at": article.published_at.isoformat(),
        "published_str": article.published_at.strftime("%Y-%m-%d %H:%M"),
        "date_key": article.published_at.strftime("%Y-%m-%d"),
        "summary": article.summary,
        "agency": article.agency,
        "category": "defense" if article.agency == DEFENSE else "mma",
        "source_channel": article.source_channel,
        "urgent_hits": article.urgent_hits or detect_urgent_keywords(article.title, article.summary),
        "is_major": is_major_press(article.press),
    }


def read_previous(path: Path, cutoff: dt.datetime, now: dt.datetime) -> List[NewsArticle]:
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return []
    rows = previous.get("articles") if isinstance(previous, dict) else None
    if not isinstance(rows, list):
        return []
    items = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            published = dt.datetime.fromisoformat(row["published_at"])
            published = (published if published.tzinfo else published.replace(tzinfo=KST)).astimezone(KST)
        except (KeyError, TypeError, ValueError):
            continue
        link = safe_url(row.get("link"))
        title = article_text(row.get("title"))
        if not link or not title or not cutoff <= published <= now:
            continue
        summary = article_summary(title, row.get("summary"))
        group = article_group(title, summary, include_defense=row.get("category") == "defense" or row.get("agency") == DEFENSE)
        if group is None:
            continue
        press = resolve_press(public_text(row.get("press")), url_host(link))
        items.append(NewsArticle(
            title, link, press, published, summary, group, public_text(row.get("source_channel")),
            related_press=related_publishers(row.get("related_press"), press),
        ))
    return items


def contains_credential(text: str, credentials: Sequence[str]) -> bool:
    return any(secret and (secret in text or secret in urllib.parse.unquote(text) or
                           json.dumps(secret, ensure_ascii=False)[1:-1] in text)
               for secret in credentials)


def naver_credentials() -> Tuple[str, str]:
    return os.environ.get("NAVER_CLIENT_ID", "").strip(), os.environ.get("NAVER_CLIENT_SECRET", "").strip()


def check_existing_credentials(output_path: Path, credentials: Sequence[str]) -> None:
    try:
        previous_text = output_path.read_text(encoding="utf-8")
    except (FileNotFoundError, UnicodeError):
        previous_text = ""
    if contains_credential(previous_text, credentials):
        raise SystemExit("기존 공개 파일에서 인증정보 일치 항목을 발견해 갱신을 중단했습니다.")


def write_snapshot(output_path: Path, payload: dict) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", prefix=".data-",
                                         dir=output_path.parent, delete=False) as temp:
            temp_path = Path(temp.name)
            json.dump(payload, temp, ensure_ascii=False, indent=2)
            temp.write("\n")
        temp_path.replace(output_path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def check_public_files(output_path: Path, credentials: Sequence[str], *, redact: bool = False) -> None:
    try:
        snapshot = json.loads(output_path.read_text(encoding="utf-8"))
        agencies = snapshot.get("agencies") if isinstance(snapshot, dict) else None
        articles = snapshot.get("articles") if isinstance(snapshot, dict) else None
        if not isinstance(agencies, list) or not agencies or not isinstance(articles, list) or not articles:
            raise ValueError("빈 브리핑")
        dt.datetime.fromisoformat(snapshot["generated_at"])
        for row in articles:
            if not isinstance(row.get("title"), str) or not row["title"].strip() or not safe_url(row.get("link")):
                raise ValueError("기사 필수 항목 오류")
            dt.datetime.fromisoformat(row["published_at"])
    except (OSError, TypeError, ValueError, KeyError, AttributeError):
        raise SystemExit("배포 가능한 브리핑 파일이 없습니다.") from None

    for file in output_path.parent.rglob("*"):
        if file.is_file() and file.suffix.lower() in {".html", ".js", ".css", ".json", ".webmanifest", ".svg"}:
            check_existing_credentials(file, credentials)

    if redact:
        prepared = []
        for row in articles:
            title = article_text(row["title"])
            summary = article_summary(title, row.get("summary"))
            group = article_group(title, summary, include_defense=row.get("category") == "defense" or row.get("agency") == DEFENSE)
            if not title or group is None:
                continue
            press = resolve_press(public_text(row.get("press")), url_host(row["link"]))
            related = related_publishers(row.get("related_press"), press)
            clean = {
                **row, "title": title, "summary": summary, "agency": group,
                "category": "defense" if group == DEFENSE else "mma", "press": press, "related_press": related,
                "press_display": f"{press} 외 {len(related)}곳" if related else press,
                "is_major": is_major_press(press),
            }
            prepared.append(clean)
        if not prepared:
            raise SystemExit("공개할 수 있는 병무·국방 기사가 없습니다. 기존 자료는 유지합니다.")
        if prepared != articles:
            snapshot["articles"] = prepared
            write_snapshot(output_path, snapshot)


def collect_and_write(output_path: Path, hours_lookback: int = DEFAULT_HOURS) -> Optional[dict]:
    now = dt.datetime.now(KST)
    cutoff = now - dt.timedelta(hours=hours_lookback)
    credentials = naver_credentials()
    check_existing_credentials(output_path, credentials)

    days = max(1, (hours_lookback + 23) // 24)
    queries = list(dict.fromkeys(q for agency in AGENCIES for q in agency["queries"]))
    topics = [(query, False) for query in queries] + [(query, True) for query in DEFENSE_QUERIES]
    jobs = [(fetch_google_rss, f"{query} when:{days}d", (), defense) for query, defense in topics]
    if all(credentials):
        jobs.extend((fetch_naver_api, query, credentials, defense) for query, defense in topics)

    collected = []
    errors = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        requests = [pool.submit(fetch, query, cutoff, now, *args, include_defense=defense)
                    for fetch, query, args, defense in jobs]
        for request in requests:
            try:
                collected.extend(request.result())
            except (OSError, ValueError, ET.ParseError, http.client.HTTPException):
                # 응답 본문, URL·헤더, 예외 문자열을 운영 로그에 남기지 않는다.
                errors += 1

    def safe_to_publish(article: NewsArticle) -> bool:
        return not contains_credential(json.dumps(serialize_article(article), ensure_ascii=False), credentials)

    filtered = [article for article in collected if safe_to_publish(article)]
    if not filtered:
        print(f"새 유효 기사가 없어 기존 자료를 유지했습니다. 수집 실패 요청 {errors}건")
        return None

    deduped = deduplicate_articles([*filtered, *read_previous(output_path, cutoff, now)])
    payload = {
        "generated_at": now.isoformat(),
        "generated_str": now.strftime("%Y-%m-%d %H:%M"),
        "hours_lookback": hours_lookback,
        "agencies": [agency["name"] for agency in AGENCIES],
        "urgent_keywords": DEFAULT_URGENT_KEYWORDS,
        "articles": [serialize_article(article) for article in deduped if safe_to_publish(article)],
        "error_count": errors,
    }
    if not payload["articles"]:
        return None

    write_snapshot(output_path, payload)
    print(f"브리핑 {len(payload['articles'])}건 저장. 수집 실패 요청 {errors}건")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="공개 기사 수집 및 브리핑 자료 갱신")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-publish", action="store_true", help="기존 공개 파일을 점검하고 수집은 생략")
    mode.add_argument("--prepare-publish", action="store_true", help="공개 파일 점검 및 기사 내 연락처 가림")
    args = parser.parse_args()
    out = Path(__file__).resolve().parent / "docs" / "data.json"
    if args.check_publish or args.prepare_publish:
        check_public_files(out, naver_credentials(), redact=args.prepare_publish)
        raise SystemExit(0)
    try:
        hours = int(os.environ.get("HOURS_LOOKBACK", str(DEFAULT_HOURS)))
    except ValueError:
        hours = DEFAULT_HOURS
    collect_and_write(out, max(24, min(168, hours)))
