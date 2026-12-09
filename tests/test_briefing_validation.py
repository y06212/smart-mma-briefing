import contextlib
import datetime as dt
import http.client
import io
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import urllib.error
import urllib.parse

import collect_briefing as briefing


class AgencyTests(unittest.TestCase):
    def test_all_fourteen_official_names(self):
        names = [
            "강원영동병무지청", "경기북부병무지청", "인천병무지청", "서울지방병무청",
            "부산·울산지방병무청", "대구·경북지방병무청", "경인지방병무청", "광주·전남지방병무청",
            "대전·충남지방병무청", "강원지방병무청", "충북지방병무청", "전북지방병무청",
            "경남지방병무청", "제주지방병무청",
        ]
        self.assertEqual(14, len(briefing.AGENCIES) - 1)
        for name in names:
            with self.subTest(name=name):
                self.assertEqual(name, briefing.classify_agency(f"{name}은 새 일정을 발표했다", ""))

    def test_confusable_regions_and_news_markup(self):
        variants = {
            "강원·영동 병무지청": "강원영동병무지청",
            "강원<b>지방</b> 병무청": "강원지방병무청",
            "경기-북부 병무지청": "경기북부병무지청",
            "경인 지방병무청": "경인지방병무청",
            "인천 병무청": "인천병무지청",
            "대구ㆍ경북 지방병무청": "대구·경북지방병무청",
        }
        for title, agency in variants.items():
            with self.subTest(title=title):
                self.assertEqual(agency, briefing.classify_agency(title, ""))

    def test_title_wins_over_summary_and_ambiguous_titles_stay_general(self):
        self.assertEqual("강원지방병무청", briefing.classify_agency(
            "강원지방병무청 발표", "강원영동병무지청에서도 공고가 나왔다."))
        self.assertEqual(briefing.HQ, briefing.classify_agency(
            "경기북부지청·경인지방병무청 합동 행사", "경기북부병무지청 발표"))
        self.assertEqual("경기북부병무지청", briefing.classify_agency(
            "병무 상담 시작", "(경기북부병무지청) 상담 개시"))
        self.assertEqual(briefing.HQ, briefing.classify_agency(
            "경기 북부에서 병역 안내, 강원에서는 상담", "남서울병무청연구소"))

    def test_headquarters_and_affiliates(self):
        for name in ["병무청", "중앙병역판정검사소", "사회복무연수센터", "대체역심사위원회"]:
            self.assertEqual(briefing.HQ, briefing.classify_agency(f"{name} 발표", ""))

    def test_place_names_alone_are_not_relevant(self):
        for summary in (
            "하나로마트는 병무청역점에서 매출을 올렸다.",
            "하나로마트(병무청 역점)에서 행사를 연다.",
            "부산울산지방병무청 인근에 견본주택이 들어선다.",
            "서울지방병무청역 2번 출구로 오면 된다.",
        ):
            with self.subTest(summary=summary):
                self.assertFalse(briefing.is_relevant_article("매출 및 신규 점포 안내", summary))

    def test_relevant_topic_or_real_agency_action_is_kept(self):
        samples = [
            ("병무청 역할과 정책", ""),
            ("입영 기피 사건 법원 선고", ""),
            ("이(e)-병무지갑 이용 안내", ""),
            ("기술행정병 연단위 모집", ""),
            ("병무청역 주변에서 병역판정검사를 안내했다", "서울지방병무청은 간이 상담을 운영했다."),
        ]
        for title, summary in samples:
            with self.subTest(title=title):
                self.assertTrue(briefing.is_relevant_article(title, summary))
        self.assertEqual("서울지방병무청", briefing.classify_agency(*samples[-1]))

    def test_later_bank_partnership_and_unrelated_caption_are_not_main_news(self):
        self.assertFalse(briefing.is_relevant_article(
            "은행 지점 줄이고 출장소 늘렸다",
            "은행이 올해 지점 8곳을 합쳤다... 병무청과 나라사랑카드 사업에 참여했다.",
        ))
        self.assertFalse(briefing.is_relevant_article(
            "지역 일반 행사", "병역판정검사 모습. 기사 내용과 직접적인 관련이 없는 사진. 행사를 열었다.",
        ))
        self.assertTrue(briefing.is_relevant_article("나라사랑카드 발급 일정 발표", "은행 서비스 변경을 알렸다."))

    def test_visible_text_removes_source_addresses_and_repeated_title(self):
        title = "병역판정검사 일정 안내"
        self.assertEqual(title, briefing.article_text(f"{title} - https://example.test/path"))
        self.assertEqual("", briefing.article_summary(title, f"{title} http://example.test/path"))
        self.assertEqual("검사 일정을 안내했다.", briefing.article_summary(title, "검사 일정을 안내했다. www.example.test"))


class UrlTests(unittest.TestCase):
    def test_accepts_public_http_https_and_article_ids(self):
        for url, expected in [
            ("https://www.example.com/news?id=317#paragraph", "https://www.example.com/news?id=317"),
            (" http://example.com/news/기사 ", "http://example.com/news/기사"),
            ("HTTPS://언론.example/news", "https://언론.example/news"),
            ("https://www.example.com/news?key=20261203001234567", "https://www.example.com/news?key=20261203001234567"),
        ]:
            with self.subTest(url=url):
                self.assertEqual(expected, briefing.safe_url(url))

    def test_rejects_ineligible_schemes_and_malformed_authorities(self):
        for url in (
            None, 1, "", "//example.com", "ftp://example.com/news", "javascript:example",
            "data:text/plain,example", "file:///example", "https:///example.com",
            "https://name:secret@example.com/", "https://@example.com/", "https://example.com:0/",
            "https://example.com:/", "https://example.com:99999/", "https://example.com\\@other.example/",
            "https://example.com\n/path", "https://example.com/path with space", "https://127.0.0.1/a",
            "https://[::1]/a", "https://localhost/a", "https://%65xample.com/a",
        ):
            with self.subTest(url=url):
                self.assertEqual("", briefing.safe_url(url))

    def test_rejects_authentication_parameters_and_contact_values(self):
        for url in (
            "https://example.com/?client_secret=fictional",
            "https://example.com/?api%5Fkey=fictional",
            "https://example.com/?id=7;access_token=fictional",
            "https://example.com/?X-Amz-Signature=fictional",
            "https://example.com/?key=fictional",
            "https://example.com/?email=writer%40example.com",
        ):
            with self.subTest(url=url):
                self.assertEqual("", briefing.safe_url(url))
        self.assertEqual("https://example.com/?id=123&offset=1", briefing.safe_url("https://example.com/?id=123&offset=1"))

    def test_canonical_url_preserves_article_identifiers(self):
        a = "http://example.com:80/view?id=17&utm_source=test"
        b = "https://example.com/view?id=17#summary"
        self.assertEqual(briefing.canonical_url(a), briefing.canonical_url(b))
        self.assertNotEqual(briefing.canonical_url(a), briefing.canonical_url("https://example.com/view?id=18"))
        self.assertNotEqual(briefing.canonical_url(a), briefing.canonical_url("https://example.com/view?id=17&hl=ja"))
        self.assertEqual("news.google.com/rss/articles/A", briefing.canonical_url(
            "https://news.google.com/rss/articles/A?oc=5&hl=ko"))


class ArticleTests(unittest.TestCase):
    title = "강원영동병무지청 청년 대상 병역진로설계 상담 일정 안내"
    agency = "강원영동병무지청"

    def article(self, press, link, hours=0, title=None, agency=None, **kwargs):
        published = dt.datetime(2026, 12, 3, 8, tzinfo=briefing.KST) + dt.timedelta(hours=hours)
        return briefing.NewsArticle(
            title or self.title, link, press, published, kwargs.pop("summary", ""),
            agency or self.agency, "테스트 자료", **kwargs,
        )

    def test_major_publisher_resolves_domains_aliases_and_subdomains(self):
        for source in ("연합뉴스", "www.yna.co.kr", "KBS 뉴스", "news.kbs.co.kr", "서울Pn", "www.hankyung.com"):
            with self.subTest(source=source):
                self.assertTrue(briefing.is_major_press(source))
        for source in ("지역연합뉴스", "yna.co.kr.example.com", "KBS 새 소식", "미상", "gukjenews.com"):
            with self.subTest(source=source):
                self.assertFalse(briefing.is_major_press(source))

    def test_major_representative_wins_and_press_names_are_not_double_counted(self):
        local = self.article("지역신문", "https://local.example/10", hours=2, summary="이 기사는 자료 유출로 조사를 받았다")
        google = self.article("연합뉴스", "https://news.google.com/rss/articles/opaque", hours=1)
        naver = self.article("www.yna.co.kr", "https://www.yna.co.kr/view/123", hours=1)
        result = briefing.deduplicate_articles([local, google, naver])
        self.assertEqual(1, len(result))
        representative = result[0]
        self.assertEqual(naver.link, representative.link)
        self.assertEqual("연합뉴스 외 1곳", representative.press_display)
        self.assertEqual(["지역신문"], representative.related_press)
        self.assertEqual(local.summary, representative.summary)
        self.assertEqual(["유출"], representative.urgent_hits)
        self.assertEqual([], naver.related_press)
        self.assertEqual(result, briefing.deduplicate_articles([naver, local, google]))

    def test_union_of_exact_url_variants_and_alternate_portal_links(self):
        direct = "https://news1.kr/123"
        portal = "https://n.news.naver.com/mnews/article/001/1"
        source = self.article("뉴스1", direct, alternate_links=(portal,))
        alias = self.article("언론사 미상", portal, title="표기가 전혀 다른 제목")
        tracker = self.article("지역매체", direct + "?utm_source=rss", title="포털 제목 변경")
        result = briefing.deduplicate_articles([alias, source, tracker])
        self.assertEqual(1, len(result))
        self.assertEqual(direct, result[0].link)
        self.assertEqual(["지역매체"], result[0].related_press)

    def test_similar_rewording_but_distinct_numbers_offices_or_dates_stay_separate(self):
        one = self.article("지역방송", "https://one.example/a", title=self.title + " 예정")
        two = self.article("KBS", "https://kbs.co.kr/b", title=self.title + " 공개")
        self.assertEqual(1, len(briefing.deduplicate_articles([one, two])))
        self.assertFalse(briefing.is_similar_title(self.title + " 재개", self.title + " 중단"))
        for candidate in (
            self.article("KBS", "https://kbs.co.kr/b", hours=48),
            self.article("KBS", "https://kbs.co.kr/b", agency="강원지방병무청"),
            self.article("KBS", "https://kbs.co.kr/b", title=self.title + " 30명"),
        ):
            self.assertEqual(2, len(briefing.deduplicate_articles([one, candidate])))

    def test_urgent_keyword_detection_and_false_positives(self):
        self.assertEqual(["지연", "논란", "유출"], briefing.detect_urgent_keywords(
            "<b>입영지연</b>으로 논란이 커져", "개인정보유출 의심. 지연 재발."))
        self.assertEqual([], briefing.detect_urgent_keywords("사고방식을 높이는 수업", "면탈리아 체험"))
        self.assertEqual(["사고", "사칭"], briefing.detect_urgent_keywords("사칭한 업체", "훈련사고로 조사"))


class FetchTests(unittest.TestCase):
    now = dt.datetime(2026, 12, 3, 18, tzinfo=briefing.KST)
    cutoff = now - dt.timedelta(hours=24)
    datestring = "Thu, 03 Dec 2026 04:00:00 GMT"

    def test_naver_and_google_reject_only_place_mentions(self):
        naver = {"items": [{"title": "농협 매출 증가", "description": "병무청역점 매출이 증가했다.",
                            "originallink": "https://example.test/a", "pubDate": self.datestring}]}
        rss = f"""<rss><channel><item><title>농협 매출 증가</title><description>병무청 역점 매출</description>
        <link>https://example.test/a</link><pubDate>{self.datestring}</pubDate></item></channel></rss>"""
        with patch.object(briefing, "http_get", return_value=json.dumps(naver).encode()):
            self.assertEqual([], briefing.fetch_naver_api("병무청", self.cutoff, self.now, "dummy-id", "dummy-secret"))
        with patch.object(briefing, "http_get", return_value=rss.encode()):
            self.assertEqual([], briefing.fetch_google_rss("병무청", self.cutoff, self.now))

    def test_naver_uses_hub_headers_and_falls_back_to_safe_portal_url(self):
        items = [
            {"title": "<b>강원 영동 병무지청</b> 발표", "description": "공지",
             "originallink": "https://www.yna.co.kr/article/1", "link": "https://n.news.naver.com/article/001/7", "pubDate": self.datestring},
            {"title": "병무청 자료", "originallink": "file:///discard", "link": "https://n.news.naver.com/article/001/8",
             "pubDate": self.datestring},
            {"title": "불완전한 자료", "link": None, "pubDate": self.datestring},
        ]
        with patch.object(briefing, "http_get", return_value=json.dumps({"items": items}).encode()) as get:
            articles = briefing.fetch_naver_api("병무청", self.cutoff, self.now, "dummy-id", "dummy-secret")
        self.assertIn("https://naverapihub.apigw.ntruss.com/search/v1/news?", get.call_args.args[0])
        self.assertNotIn("dummy", get.call_args.args[0])
        self.assertEqual("dummy-secret", get.call_args.args[1]["X-NCP-APIGW-API-KEY"])
        self.assertEqual(2, len(articles))
        self.assertEqual("연합뉴스", articles[0].press)
        self.assertEqual("강원영동병무지청", articles[0].agency)
        self.assertEqual(("https://n.news.naver.com/article/001/7",), articles[0].alternate_links)
        self.assertEqual("https://n.news.naver.com/article/001/8", articles[1].link)

    def test_google_uses_source_metadata_and_keeps_distinct_summary(self):
        raw = f"""<rss><channel><item><title>경기북부병무지청 발표 - KBS 뉴스</title>
        <source url="https://news.kbs.co.kr">KBS 뉴스</source>
        <link>https://news.google.com/rss/articles/test</link><pubDate>{self.datestring}</pubDate>
        <description>경기북부병무지청 발표 - KBS 뉴스 별도 해설 문장.</description>
        </item></channel></rss>"""
        with patch.object(briefing, "http_get", return_value=raw.encode()):
            article, = briefing.fetch_google_rss("병무청", self.cutoff, self.now)
        self.assertEqual("경기북부병무지청 발표", article.title)
        self.assertEqual("KBS", article.press)
        self.assertEqual("별도 해설 문장.", article.summary)

    def test_temporary_http_error_and_empty_response_are_retried(self):
        error = urllib.error.HTTPError("https://example.com", 503, "temporary", {}, None)
        empty, success = MagicMock(), MagicMock()
        empty.__enter__.return_value.read.return_value = b"  "
        success.__enter__.return_value.read.return_value = b"ok"
        with patch.object(briefing.urllib.request, "build_opener") as build, patch.object(briefing.time, "sleep"):
            build.return_value.open.side_effect = [error, empty, success]
            self.assertEqual(b"ok", briefing.http_get("https://example.com"))
            self.assertEqual(3, build.return_value.open.call_count)

    def test_redirect_is_refused_and_not_retried(self):
        with patch.object(briefing.urllib.request, "build_opener") as build:
            build.return_value.open.side_effect = urllib.error.HTTPError("https://example.com", 302, "temporary", {}, None)
            with self.assertRaises(urllib.error.HTTPError):
                briefing.http_get("https://example.com")
            self.assertEqual(1, build.return_value.open.call_count)
            self.assertIsInstance(build.call_args.args[0], briefing.NoRedirect)
        self.assertIsNone(briefing.NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.example"))


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "data.json"
        self.output = io.StringIO()
        self.article = briefing.NewsArticle(
            "강원지방병무청 상담 안내", "https://www.example.com/1", "지역신문",
            dt.datetime.now(briefing.KST) - dt.timedelta(minutes=30),
            "기존 정상 자료", "강원지방병무청", "구글 뉴스 RSS",
        )
        self.original = json.dumps({"articles": [briefing.serialize_article(self.article)]}, ensure_ascii=False)
        self.path.write_text(self.original, encoding="utf-8")
        self.enterContext(patch.dict(os.environ, {"NAVER_CLIENT_ID": "", "NAVER_CLIENT_SECRET": ""}))
        self.enterContext(patch.object(briefing, "AGENCIES", [
            {"name": briefing.HQ, "queries": ["정상", "오류"]},
        ]))
        self.enterContext(patch.object(briefing, "DEFENSE_QUERIES", ()))
        self.enterContext(patch.object(briefing, "read_original_publication", side_effect=lambda link, _: (link, None)))
        self.enterContext(contextlib.redirect_stdout(self.output))

    def test_total_failure_or_empty_result_preserves_previous_bytes(self):
        for effect in (TimeoutError("should not be logged"), http.client.IncompleteRead(b""), ValueError(), [[], []]):
            with self.subTest(effect=type(effect).__name__), patch.object(briefing, "fetch_google_rss", side_effect=effect):
                self.assertIsNone(briefing.collect_and_write(self.path))
                self.assertEqual(self.original, self.path.read_text(encoding="utf-8"))
        self.assertNotIn("should not be logged", self.output.getvalue())

    def test_partial_failure_keeps_recent_articles_and_reports_only_count(self):
        fresh = briefing.replace(
            self.article, title="경기북부병무지청 검사업무 개시", link="https://www.example.com/2",
            agency="경기북부병무지청", summary="보도 문의 writer@example.com",
        )
        fresh = briefing.replace(fresh, summary=briefing.public_text(fresh.summary))
        with patch.object(briefing, "fetch_google_rss", side_effect=[[fresh], OSError("hidden diagnostics")]):
            result = briefing.collect_and_write(self.path)
        self.assertEqual(1, result["error_count"])
        self.assertEqual(2, len(result["articles"]))
        self.assertNotIn("writer@example.com", self.path.read_text(encoding="utf-8"))
        self.assertNotIn("hidden diagnostics", self.output.getvalue())
        self.assertEqual([self.path], list(self.path.parent.iterdir()))

    def test_echoed_credentials_never_reach_file_or_log(self):
        secret = "fictional-secret-778899"
        echoed = briefing.replace(self.article, summary=f"Echo: {secret}")
        with patch.dict(os.environ, {"NAVER_CLIENT_ID": "dummy-id", "NAVER_CLIENT_SECRET": secret}), \
                patch.object(briefing, "fetch_google_rss", return_value=[echoed]), \
                patch.object(briefing, "fetch_naver_api", side_effect=OSError(secret)):
            self.assertIsNone(briefing.collect_and_write(self.path))
        self.assertNotIn(secret, self.output.getvalue() + self.path.read_text(encoding="utf-8"))

    def test_failed_atomic_replace_keeps_previous_file_and_cleans_temporary_file(self):
        with patch.object(briefing, "fetch_google_rss", return_value=[self.article]), \
                patch.object(Path, "replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                briefing.collect_and_write(self.path)
        self.assertEqual(self.original, self.path.read_text(encoding="utf-8"))
        self.assertEqual([self.path], list(self.path.parent.iterdir()))

    def test_collection_validates_previous_rss_alongside_new_articles(self):
        fresh = briefing.replace(self.article, title="병무청 정책 발표", link="https://example.test/new",
                                  source_channel=briefing.NAVER_API)
        with patch.object(briefing, "naver_credentials", return_value=("mock-id", "mock-key")), \
                patch.object(briefing, "fetch_naver_api", return_value=[fresh]), \
                patch.object(briefing, "fetch_google_rss", return_value=[]), \
                patch.object(briefing, "read_original_publication", return_value=(self.article.link, dt.date(2014, 10, 8))) as read:
            result = briefing.collect_and_write(self.path)
        read.assert_called_once()
        self.assertEqual([fresh.link], [article["link"] for article in result["articles"]])

    def test_publish_check_blocks_invalid_snapshot_and_known_credentials_in_script(self):
        with self.assertRaises(SystemExit):
            briefing.check_public_files(self.path, ())
        snapshot = json.loads(self.original)
        snapshot.update(agencies=[briefing.HQ], generated_at=dt.datetime.now(briefing.KST).isoformat())
        snapshot["articles"][0]["summary"] = "문의 writer@example.com"
        self.path.write_text(json.dumps(snapshot), encoding="utf-8")
        briefing.check_public_files(self.path, (), redact=True)
        self.assertEqual("문의 [가림]", json.loads(self.path.read_text(encoding="utf-8"))["articles"][0]["summary"])
        secret = "mock-secret-for-publishing-check"
        self.path.with_name("app.js").write_text(f"const example = '{secret}';", encoding="utf-8")
        with self.assertRaises(SystemExit) as error:
            briefing.check_public_files(self.path, (secret,))
        self.assertNotIn(secret, str(error.exception))

    def test_prepare_existing_public_data_removes_location_only_article_and_cleans_output(self):
        snapshot = json.loads(self.original)
        snapshot.update(agencies=[briefing.HQ], generated_at=dt.datetime.now(briefing.KST).isoformat())
        good = snapshot["articles"][0]
        good["summary"] = "상담 일정 발표. https://example.test/guide"
        snapshot["articles"].append({**good, "title": "농협 매출 증가", "summary": "병무청역점 매출 증가"})
        self.path.write_text(json.dumps(snapshot), encoding="utf-8")
        now = dt.datetime.now(briefing.KST)
        self.assertEqual(1, len(briefing.read_previous(self.path, now - dt.timedelta(days=1), now)))
        briefing.check_public_files(self.path, (), redact=True)
        prepared = json.loads(self.path.read_text(encoding="utf-8"))
        article, = prepared["articles"]
        self.assertEqual("상담 일정 발표.", article["summary"])
        self.assertEqual(good["link"], article["link"])
        self.assertEqual(snapshot["generated_at"], prepared["generated_at"])


class PublicationDateTests(unittest.TestCase):
    now = dt.datetime(2026, 12, 7, 18, tzinfo=briefing.KST)
    cutoff = now - dt.timedelta(days=7)
    google = "https://news.google.com/rss/articles/exampleToken"
    original = "https://news.jtbc.co.kr/article/NB10600174"
    old_meta = '<meta content="2014-10-08T09:18:00+09:00" property="article:published_time">'

    def article(self, link=None, channel=briefing.GOOGLE_RSS):
        return briefing.NewsArticle("병무청, 군 지원자 개인정보 관리 허술", link or self.google, "JTBC",
                                    self.now, "병무청 발표", briefing.HQ, channel)

    def test_url_detects_archives_and_validates_calendar_dates(self):
        for path in ("/2014/article", "/news/20141008.html", "/2014-10-08/story", "/2026/11/29/story",
                     "/article?aid=20141008", "/%32%30%31%34/story"):
            with self.subTest(path=path):
                self.assertTrue(briefing.has_archive_date("https://example.test" + path, self.cutoff))
        for path in ("/2026/story", "/2026/11/30/story", "/article/2014", "/20149999", "/1201410081",
                     "/news?utm_source=20141008"):
            with self.subTest(path=path):
                self.assertFalse(briefing.has_archive_date("https://example.test" + path, self.cutoff))
        new_year_cutoff = dt.datetime(2026, 12, 30, tzinfo=briefing.KST)
        self.assertFalse(briefing.has_archive_date("https://example.test/2026/", new_year_cutoff))

    def test_google_search_adds_or_replaces_period_and_filters_dated_url(self):
        rss = ('<rss><channel><item><title>병무청 발표</title><link>https://example.test/20141008.html</link>'
               '<pubDate>Mon, 07 Dec 2026 08:00:00 GMT</pubDate></item></channel></rss>').encode()
        for query in ("병무청", "병무청 when:30d"):
            with self.subTest(query=query), patch.object(briefing, "http_get", return_value=rss) as get:
                self.assertEqual([], briefing.fetch_google_rss(query, self.cutoff, self.now))
                url = urllib.parse.urlsplit(get.call_args.args[0])
                self.assertEqual(["병무청 when:7d"], urllib.parse.parse_qs(url.query)["q"])

    def test_naver_drops_archive_url_before_using_recent_api_date(self):
        naver = {"items": [{"title": "병무청 공지", "originallink": "https://example.test/2014/story",
                            "link": "https://n.news.naver.com/article/001/7", "pubDate": "Mon, 07 Dec 2026 08:00:00 GMT"}]}
        with patch.object(briefing, "http_get", return_value=json.dumps(naver).encode()):
            self.assertEqual([], briefing.fetch_naver_api("병무청", self.cutoff, self.now, "mock-id", "mock-key"))

    def test_original_page_metadata_and_korean_input_date(self):
        cases = [
            (self.old_meta, dt.datetime(2014, 10, 8, 9, 18, tzinfo=briefing.KST)),
            ('<script type="application/ld+json">{"@graph":[{"@type":"Organization"},'
             '{"@type":"NewsArticle","dateModified":"2026-12-07","datePublished":"2014-10-08T00:18:00Z"}]}</script>',
             dt.datetime(2014, 10, 8, 9, 18, tzinfo=briefing.KST)),
            ('<script>"입력 2001.01.01"</script><span>수정 2026.12.07</span><span>입력</span><time>2014. 10. 8.</time>',
             dt.date(2014, 10, 8)),
            ('<script type="application/ld+json">{"dateModified":"2014-10-08"}</script>', None),
        ]
        for body, expected in cases:
            with self.subTest(body=body), patch.object(briefing, "article_http", return_value=(200, "", body)):
                self.assertEqual((self.original, expected), briefing.read_original_publication(self.original, self.cutoff))

    def test_redirected_jtbc_archive_with_recent_rss_date_is_rejected(self):
        def redirect(link, deadline):
            return {self.google: (302, self.original, ""), self.original: (200, "", self.old_meta)}[link]
        with patch.object(briefing, "article_http", side_effect=redirect) as get:
            self.assertEqual([None], briefing.validate_publication_dates([self.article()], self.cutoff, self.now))
        self.assertEqual([self.google, self.original], [call.args[0] for call in get.call_args_list])
        self.assertEqual(get.call_args_list[0].args[1], get.call_args_list[1].args[1])

    def test_google_intermediate_page_resolves_to_original_and_uses_its_date(self):
        shell = '<div data-n-a-id="exampleToken" data-n-a-ts="1000" data-n-a-sg="signature"></div>'
        result = json.dumps([["wrb.fr", "Fbv4je", json.dumps(["garturlres", self.original])]])
        with patch.object(briefing, "article_http", side_effect=[(200, "", shell), (200, "", result), (200, "", self.old_meta)]) as get:
            self.assertEqual([None], briefing.validate_publication_dates([self.article()], self.cutoff, self.now))
        self.assertIn("https://news.google.com/", get.call_args_list[1].args[0])
        self.assertIsInstance(get.call_args_list[1].args[2], bytes)

    def test_redirect_checks_archive_url_even_when_publisher_cannot_be_read(self):
        with patch.object(briefing, "article_http", return_value=(302, "/2014/article", "")) as get:
            self.assertEqual([None], briefing.validate_publication_dates([self.article()], self.cutoff, self.now))
        get.assert_called_once()

    def test_match_to_naver_original_skips_lookup_and_uses_naver_timestamp(self):
        naver = briefing.replace(self.article(self.original, briefing.NAVER_API), published_at=self.cutoff)
        rss = self.article(self.original + "?utm_source=rss")
        with patch.object(briefing, "article_http") as get:
            updated, same = briefing.validate_publication_dates([rss, naver], self.cutoff, self.now)
        get.assert_not_called()
        self.assertEqual(self.cutoff, updated.published_at)
        self.assertEqual(naver, same)

    def test_original_cutoff_includes_exact_time_and_preserves_unverified_items(self):
        first = self.article()
        for value, expected in ((self.cutoff, self.cutoff), (self.cutoff - dt.timedelta(seconds=1), None),
                                (self.cutoff.date(), first.published_at), (None, first.published_at)):
            with self.subTest(published=value), patch.object(briefing, "read_original_publication", return_value=(self.original, value)):
                checked, = briefing.validate_publication_dates([first], self.cutoff, self.now)
                self.assertEqual(expected, checked.published_at if checked else None)
        with patch.object(briefing, "article_http", side_effect=TimeoutError):
            self.assertEqual([first], briefing.validate_publication_dates([first], self.cutoff, self.now))

    def test_private_dns_targets_and_non_http_redirects_are_refused(self):
        with patch.object(briefing.socket, "getaddrinfo", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]), \
                patch.object(briefing.socket, "create_connection") as connect:
            self.assertEqual((self.original, None), briefing.read_original_publication(self.original, self.cutoff))
        connect.assert_not_called()
        with patch.object(briefing, "article_http", return_value=(302, "file:///fixture", "")) as get:
            self.assertEqual((self.original, None), briefing.read_original_publication(self.original, self.cutoff))
        get.assert_called_once()

    def test_prepare_publish_scrubs_existing_snapshot_and_keeps_recent_news(self):
        naver = self.article("https://example.test/recent", briefing.NAVER_API)
        url_archive = self.article("https://example.test/2014/article", briefing.NAVER_API)
        snapshot = {"generated_at": self.now.isoformat(), "hours_lookback": 168, "agencies": [briefing.HQ],
                    "articles": [briefing.serialize_article(article) for article in (self.article(), naver, url_archive)]}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "data.json"
            path.write_text(json.dumps(snapshot), encoding="utf-8")
            with patch.object(briefing, "read_original_publication", return_value=(self.original, dt.date(2014, 10, 8))) as read:
                briefing.check_public_files(path, (), redact=True)
            read.assert_called_once_with(self.google, self.cutoff)
            prepared = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(snapshot["generated_at"], prepared["generated_at"])
        self.assertEqual([briefing.serialize_article(naver)], prepared["articles"])


class DefenseNewsTests(unittest.TestCase):
    def test_press_domains_and_short_office_name_in_context(self):
        self.assertEqual("경남도민신문", briefing.resolve_press("경남도민일보", "www.gndomin.com"))
        self.assertEqual("경남도민신문", briefing.resolve_press("gndomin.com", "news.google.com"))
        self.assertEqual("경남도민일보", briefing.resolve_press("", "www.idomin.com"))
        title = "경남청장, 효암고 찾아가는 병역진로설계 현장 방문"
        self.assertEqual("경남지방병무청", briefing.article_group(title, "", include_defense=True))
        self.assertIsNone(briefing.article_group("경남청장, 횡단보도 질서 캠페인", "", include_defense=True))
        self.assertEqual("대구·경북지방병무청", briefing.article_group("경북청, 병역판정검사 휴무 안내", ""))

    def test_defense_topics_exclude_place_names_and_stock_news(self):
        for title in (
            "김정은 국빈 방중에 북핵 해결과 대화 재개 협력",
            "한미 전작권 전환 방안 검토",
            "육군 수리온 헬기 부품 떨어져 사고 조사",
        ):
            self.assertEqual(briefing.DEFENSE, briefing.article_group(title, "", include_defense=True))
            self.assertIsNone(briefing.article_group(title, ""))
        self.assertIsNone(briefing.article_group("국방부 인근 신축 아파트 분양", "", include_defense=True))
        self.assertIsNone(briefing.article_group("방위사업청 관련주 급등", "", include_defense=True))
        self.assertIsNone(briefing.article_group("일반 교통사고 2명 부상", "", include_defense=True))
        self.assertEqual("강원지방병무청", briefing.article_group(
            "강원지방병무청 병역판정검사 공지", "국방부 협의 내용", include_defense=True))

    def test_google_and_naver_classify_defense_and_preserve_agency_categories(self):
        date = dt.datetime(2026, 12, 2, 20, tzinfo=briefing.KST)
        cutoff = date - dt.timedelta(days=1)
        row = {"title": "정부, 전작권 전환 검토", "pubDate": "Wed, 02 Dec 2026 10:00:00 GMT",
               "originallink": "https://www.hani.co.kr/articles/17"}
        rss = f'<rss><channel><item><title>{row["title"]}</title><link>{row["originallink"]}</link><pubDate>{row["pubDate"]}</pubDate></item></channel></rss>'
        with patch.object(briefing, "http_get", return_value=rss.encode()):
            article, = briefing.fetch_google_rss("전작권", cutoff, date, include_defense=True)
        self.assertEqual("defense", briefing.serialize_article(article)["category"])
        with patch.object(briefing, "http_get", return_value=json.dumps({"items": [row]}).encode()):
            article, = briefing.fetch_naver_api("전작권", cutoff, date, "dummy-id", "dummy-secret", include_defense=True)
        self.assertEqual("한겨레", article.press)
        self.assertEqual(briefing.DEFENSE, article.agency)

    def test_duplicate_keeps_mma_group_when_one_version_has_agency_context(self):
        date = dt.datetime(2026, 12, 2, 16, tzinfo=briefing.KST)
        defense = briefing.NewsArticle("장병 복지 지원", "https://news.example/1", "한겨레", date,
                                       "국방부 장병 복지 정책", briefing.DEFENSE, "구글 뉴스 RSS")
        mma = briefing.replace(defense, press="지역신문", agency="경남지방병무청", title="경남지방병무청 장병 복지 지원")
        merged, = briefing.deduplicate_articles([defense, mma])
        self.assertEqual("경남지방병무청", merged.agency)
        self.assertEqual("한겨레", merged.press)

    def test_local_article_from_two_providers_keeps_the_original_link(self):
        date = dt.datetime(2026, 12, 2, 18, 12, tzinfo=briefing.KST)
        original = briefing.NewsArticle("경남 병무청 장, 효암고 ‘찾아가는 병역진로설계’ 현장 방문",
                                       "https://www.gndomin.com/news/17", "경남도민신문", date, "",
                                       "경남지방병무청", "NAVER API HUB")
        rss = briefing.replace(original, title="경남병무청장, 효암고 '찾아가는 병역진로설계' 현장 방문",
                               link="https://news.google.com/rss/articles/sample", source_channel="구글 뉴스 RSS")
        merged, = briefing.deduplicate_articles([rss, original])
        self.assertEqual(original.link, merged.link)
        self.assertEqual("경남도민신문", merged.press_display)


if __name__ == "__main__":
    unittest.main()
