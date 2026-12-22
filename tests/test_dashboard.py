import os
import sys
import unittest
from unittest import mock
from zoneinfo import available_timezones
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pc"))
import app_parse  # noqa: E402
import claude_usage  # noqa: E402
import collect  # noqa: E402
import setup  # noqa: E402

NOW = datetime(2026, 12, 22, 4, 0, tzinfo=timezone.utc)


HAS_ZONES = "Asia/Seoul" in available_timezones()  # 윈도우 Python에는 시간대 목록이 없다


class Tests(unittest.TestCase):
    def test_reset_without_zone_list(self):
        """시간대 목록이 없으면 이 컴퓨터의 시간대로 읽는다."""
        now = datetime.now(timezone.utc)
        with mock.patch.object(claude_usage, "ZoneInfo", side_effect=KeyError):
            t = claude_usage.reset_time("Dec 22 at 4:40pm (Asia/Seoul)", now)
        local = t.astimezone(now.astimezone().tzinfo)
        self.assertEqual((local.month, local.day, local.hour, local.minute), (12, 22, 16, 40))

    @unittest.skipUnless(HAS_ZONES, "시간대 목록 없음")
    def test_claude_usage(self):
        got = claude_usage.parse("Current session: 29% used · 1h 13m of 5h · resets Dec 22 at 4:40pm (Asia/Seoul)\n"
                                 "Current week (all models): 16% used · resets Dec 28 at 8pm (Asia/Seoul)\n"
                                 "Current week (Opus): 3% used\n82%  Start fresh", NOW)
        self.assertEqual([(g["label"], g["percent"]) for g in got],
                         [("5시간 한도", 29.0), ("주간 · 전체 모델", 16.0), ("주간 · Opus", 3.0)])
        self.assertEqual(got[0]["resets_at"], "2026-12-22T07:40:00.000Z")
        self.assertIsNone(got[2]["resets_at"])

    @unittest.skipUnless(HAS_ZONES, "시간대 목록 없음")
    def test_reset_crosses_new_year(self):
        t = claude_usage.reset_time("Jan 2 at 12am (America/New_York)", datetime(2026, 12, 30, tzinfo=timezone.utc))
        self.assertEqual(t, datetime(2027, 1, 2, 5, tzinfo=timezone.utc))

    def test_gemini(self):
        t = ["Your plan: Google AI Pro", "Gemini Models", "Weekly Limit Remaining",
             "You have used some of your weekly limit, it will fully refresh in 1 day, 2 hours.", "89%",
             "Five Hour Limit Remaining", "100%", "Claude and GPT models", "Weekly Limit Remaining", "40%"]
        got = app_parse.gemini(t, NOW, collect.iso)
        self.assertEqual([l["percent"] for l in got["limits"]], [11.0, 0.0])
        self.assertEqual(got["limits"][0]["resets_at"], "2026-12-23T06:00:00.000Z")
        self.assertIsNone(app_parse.gemini(["Gemini Models", "Weekly Limit Remaining"], NOW, collect.iso))

    def test_muse(self):
        got = app_parse.muse(["무료 요금제", "12월 24일에 주간 한도가 재설정됩니다", "43% 사용함", "추가 토큰", "만료일 없음",
                              "0% 사용함(토큰 50억개 남음)"], NOW, collect.iso)
        self.assertEqual([l["percent"] for l in got["limits"]], [43.0, 0.0])
        self.assertIsNone(app_parse.muse([], NOW, collect.iso))

    def test_timestamps(self):
        for s in ("2026-12-22T04:00:00Z", "2026-12-22T04:00:00.1234567Z", "2026-12-22T13:00:00.5+09:00"):
            self.assertEqual(collect.parse_ts(s).replace(microsecond=0), NOW)

    def test_devices(self):
        got = setup.parse_devices("List of devices attached\nABC device usb:1 product:x model:Pixel_9 device:y\nDEF unauthorized\n\n")
        self.assertEqual(got, [("ABC", "device", "Pixel_9"), ("DEF", "unauthorized", "?")])


if __name__ == "__main__":
    unittest.main()
