import datetime as dt
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import collect_briefing as cb


class TestCollectBriefing(unittest.TestCase):
    def test_classify_agency_priority(self):
        self.assertEqual(cb.classify_agency("강원영동병무지청 공고", ""), "강원영동병무지청")
        self.assertEqual(cb.classify_agency("강원영동 병무지청 청렴 행사", ""), "강원영동병무지청")
        self.assertEqual(cb.classify_agency("강원지방병무청 춘천 설명회", ""), "강원지방병무청")
        self.assertEqual(cb.classify_agency("경기북부병무지청 채용", ""), "경기북부병무지청")
        self.assertEqual(cb.classify_agency("병무청 2027년 제도 안내", ""), "병무청(본청·소속기관)")

    def test_deduplicate_prefers_major_press(self):
        tz = dt.timezone(dt.timedelta(hours=9))
        now = dt.datetime.now(tz)
        small = cb.NewsArticle("병무청 병역판정검사장 휴무 안내", "https://a.example/1", "지역매체", now, "짧음", "병무청(본청·소속기관)", "구글 뉴스 RSS")
        major = cb.NewsArticle("병무청, 병역판정검사장 휴무 안내", "https://b.example/2", "연합뉴스", now - dt.timedelta(minutes=5), "더 자세한 요약 본문입니다.", "병무청(본청·소속기관)", "구글 뉴스 RSS")
        out = cb.deduplicate_articles([small, major])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].press, "연합뉴스")
        self.assertEqual(out[0].press_display, "연합뉴스 외 1곳")
        self.assertIn("더 자세한", out[0].summary)


if __name__ == "__main__":
    unittest.main()
