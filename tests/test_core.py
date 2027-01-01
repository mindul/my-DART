"""숫자 계산과 받아오기 검사. 인터넷과 data 폴더를 쓰지 않는다.

실행: python3 -m unittest discover tests"""
import os, sys, tempfile, time, unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import briefing
import dart_core as core

CODE = "000001"
REAL_LISTING = core.listing       # 아래 검사들은 대부분 가짜 목록을 쓴다
FIELDS = ("thstrm_amount", "thstrm_add_amount", "frmtrm_amount", "frmtrm_q_amount", "frmtrm_add_amount")
NAMES = {"매출": ("IS", "ifrs-full_Revenue", "매출액"), "매출원가": ("IS", "ifrs-full_CostOfSales", "매출원가"),
         "판관비": ("IS", "dart_TotalSellingGeneralAdministrativeExpenses", "판매비와관리비"),
         "영업이익": ("IS", "dart_OperatingIncomeLoss", "영업이익"),
         "영업현금": ("CF", "ifrs-full_CashFlowsFromUsedInOperatingActivities", "영업활동현금흐름")}
BN = 10 ** 9


def row(metric, **amounts):
    div, id_, name = NAMES[metric]
    return {"sj_div": div, "account_id": id_, "account_nm": name, **{f: str(amounts[f] * BN) if f in amounts else "" for f in FIELDS}}


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.raw = Path(folder.name)
        self.patch(RAW=self.raw, listing=lambda: {CODE: {"corp": "1", "name": "시험"}})

    def patch(self, **names):
        for name, value in names.items():
            p = mock.patch.object(core, name, value)
            p.start()
            self.addCleanup(p.stop)

    def store(self, reports):
        """{(연도, 분기): 줄들}을 받아 둔 보고서처럼 저장한다."""
        core.save_json(self.raw / f"{CODE}_공시.json", {"reports": {f"{y}-{q}": {"no": "1"} for y, q in reports}, "announce": {}, "checked": 0})
        for (y, q), rows in reports.items():
            core.save_json(self.raw / f"{CODE}_{y}Q{q}.json", rows)

    def quarter(self, y, q):
        return next(x for x in core.build(CODE)["quarters"] if (x["y"], x["q"]) == (y, q))


class FourthQuarter(Base):
    def reports(self):
        return {(2025, 3): [row("매출", thstrm_amount=100, thstrm_add_amount=300)],
                (2025, 4): [row("매출", thstrm_amount=400)],
                (2026, 3): [row("매출", thstrm_amount=95, thstrm_add_amount=280, frmtrm_q_amount=90, frmtrm_add_amount=270)]}

    def test_only_nine_months_restated_uses_original_for_both(self):
        self.store(self.reports())
        self.assertEqual(self.quarter(2025, 4)["v"]["매출"], 100 * BN)

    def test_both_restated_uses_restated_for_both(self):
        self.store({**self.reports(), (2026, 4): [row("매출", thstrm_amount=380, frmtrm_amount=365)]})
        self.assertEqual(self.quarter(2025, 4)["v"]["매출"], 95 * BN)


class NegativeCosts(Base):
    def check(self, cogs, sga):
        self.store({(2026, 1): [row("매출", thstrm_amount=100), row("매출원가", thstrm_amount=cogs),
                                row("판관비", thstrm_amount=sga), row("영업이익", thstrm_amount=10)]})
        x = self.quarter(2026, 1)
        self.assertTrue(x["ok"])
        self.assertEqual((x["v"]["매출원가"], x["v"]["판관비"], x["v"]["영업비용"]), (70 * BN, 20 * BN, 90 * BN))

    def test_both_negative_are_flipped(self):
        self.check(-70, -20)

    def test_positive_costs_stay(self):
        self.check(70, 20)


class Fetching(Base):
    OLD, NEW = "20260515000001", "20260801000009"

    def correct(self, prev):
        """예전 보고서를 받아 둔 상태에서 정정본이 목록에 올라왔지만 자료는 아직 예전 것일 때."""
        core.save_json(self.raw / f"{CODE}_공시.json", {"reports": {"2026-1": prev}, "announce": {}, "checked": 0})
        core.save_json(self.raw / f"{CODE}_2026Q1.json", [])
        self.patch(disclosures=lambda corp, kind, since: [{"report_nm": "[기재정정]분기보고서 (2026.03)", "rcept_no": self.NEW}] if kind == "A" else [],
                   dart_json=lambda *a, **k: {"list": [{**row("매출", thstrm_amount=1), "rcept_no": self.OLD}]})
        core.fetch_company(CODE)
        return core.read_json(self.raw / f"{CODE}_공시.json")["reports"]["2026-1"]

    def test_late_correction_is_asked_again(self):
        long_ago = time.time() - 60 * 86400
        rec = self.correct({"no": self.OLD, "got": self.OLD, "done": True, "first": long_ago, "tried": long_ago})
        self.assertFalse(rec["done"])
        self.assertGreater(rec["first"], long_ago)

    def test_correction_wait_ends_after_three_days(self):
        rec = self.correct({"no": self.NEW, "got": self.OLD, "done": False, "first": time.time() - 4 * 86400, "tried": time.time() - 7200})
        self.assertTrue(rec["done"])

    def test_oldest_quarter_has_cash_flow(self):
        word = {1: "분기", 2: "반기", 3: "분기", 4: "사업"}
        quarter_of = {v: k for k, v in core.REPORTS.items()}
        for last in ((2026, 1), (2026, 2), (2026, 3), (2026, 4)):
            with self.subTest(last=last):
                for f in self.raw.iterdir():
                    f.unlink()
                made = [{"report_nm": f"{word[q]}보고서 ({y}.{q * 3:02d})", "rcept_no": f"{y}{q}"}
                        for y in range(2022, 2027) for q in (1, 2, 3, 4) if (y, q) <= last]
                self.patch(disclosures=lambda corp, kind, since: made if kind == "A" else [],
                           dart_json=lambda api, **k: {"list": [{**row("영업현금", thstrm_amount=quarter_of[k["reprt_code"]]),
                                                                 "rcept_no": f"{k['bsns_year']}{quarter_of[k['reprt_code']]}"}]})
                core.fetch_company(CODE)
                self.assertEqual([x["v"]["영업현금"] for x in core.build(CODE)["quarters"]], [BN] * 12)


class AddCompany(Base):
    def test_broken_side_data_does_not_stop_adding(self):
        """실적은 받았는데 주가나 배당의 응답이 깨졌으면, 회사는 더하고 그 자료만 비워 둔다."""
        def fetch(code):
            self.store({(2026, 1): [row("매출", thstrm_amount=100), row("매출원가", thstrm_amount=70),
                                    row("판관비", thstrm_amount=20), row("영업이익", thstrm_amount=10)]})
        for error in (core.DartError("x"), ValueError("x"), KeyError("x"), OSError("x")):
            with self.subTest(error=type(error).__name__):
                for f in self.raw.iterdir():
                    f.unlink()
                broken = mock.Mock(side_effect=error)
                self.patch(DATA=self.raw, fetch_company=fetch, fetch_prices=broken, fetch_dividends=broken,
                           dart_json=lambda *a, **k: {"corp_cls": "Y", "acc_mt": "12"})
                self.assertIsNone(core.add_company(CODE))
                self.assertEqual(core.companies(), [{"name": "시험", "code": CODE}])
                self.assertEqual(broken.call_count, 2)


class FirstRunErrors(Base):
    """처음 켰을 때 회사 목록을 못 받으면, 뭉뚱그리지 않고 진짜 원인을 알려 준다."""
    def setUp(self):
        super().setUp()
        self.patch(ROOT=self.raw, listing=REAL_LISTING)

    def key(self):
        (self.raw / ".env").write_text("DART_API_KEY=" + "0" * 40, "utf-8")

    def message(self):
        with self.assertRaises(core.DartError) as caught:
            core.listing()
        return str(caught.exception)

    def test_no_env_file(self):
        self.assertIn(".env 파일이 없어요", self.message())

    def test_wrong_key(self):
        self.key()
        body = "<result><status>010</status><message>등록되지 않은 인증키입니다.</message></result>".encode()
        self.patch(http_get=lambda *a, **k: body)
        self.assertEqual(self.message(), "DART가 거절했어요: 등록되지 않은 인증키입니다.")

    def test_unknown_answer(self):
        self.key()
        self.patch(http_get=lambda *a, **k: b"<html>error</html>")
        self.assertIn("회사 목록을 받지 못했어요", self.message())

    def test_no_connection(self):
        self.key()
        with mock.patch.object(core.urllib.request, "urlopen", side_effect=core.urllib.error.URLError("x")), mock.patch.object(core.time, "sleep"):
            message = self.message()
        self.assertEqual(message, "인터넷 연결에 문제가 있어요 (URLError)")

    def test_old_list_is_used_when_refresh_fails(self):
        have = {CODE: {"name": "시험", "corp": "1"}}
        core.save_json(self.raw / "상장회사.json", have)
        old = time.time() - 8 * 86400
        os.utime(self.raw / "상장회사.json", (old, old))
        self.assertEqual(core.listing(), have)


class BannedWords(unittest.TestCase):
    def test_business_words_pass(self):
        for s in ("비싼 제품을 더 많이 팔아 이익이 늘었어요", "TV를 많이 팔아서 이익이 커졌어요", "많이 팔아 두 배로 늘었어요",
                  "선박 수주가 늘고 배값이 상승했어요"):
            self.assertIsNone(briefing.BANNED.search(s), s)

    def test_advice_is_blocked(self):
        for s in ("지금 팔아라", "주식을 팔아야 해요", "주식을 팔아 보세요", "주식을 파세요", "지금 사야 해요", "주가가 오를 것 같아요",
                  "수주가 늘어 주가가 상승해요", "주가 상승을 지켜보세요"):
            self.assertIsNotNone(briefing.BANNED.search(s), s)


if __name__ == "__main__":
    unittest.main()
