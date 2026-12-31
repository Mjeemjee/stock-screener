"""Offline contract for official HKEX lists and the daily scan adapter."""
from datetime import datetime, timezone
from io import BytesIO
from unittest import TestCase
from unittest.mock import Mock, patch

import pandas as pd
import requests
from openpyxl import Workbook

from scripts import hk_directory as hk, site_scan as site

NOW = datetime(2026, 12, 31, 18, 54, tzinfo=timezone.utc)
MODIFIED = "Thu, 31 Dec 2026 14:19:21 GMT"


def workbook(zh=False, date="04/01/2027"):
    book = Workbook(write_only=True)
    sheet = book.create_sheet()
    sheet.append(["證券名單" if zh else "List of Securities"])
    sheet.append([("截 至 " if zh else "Updated as at ") + date])
    sheet.append(["股份代號", "股份名稱", "分類", "次分類"] if zh else
                 ["Stock Code", "Name of Securities", "Category", "Sub-Category"])
    category = "股本" if zh else "Equity"
    board = "股本證券(主板)" if zh else "Equity Securities (Main Board)"
    for i in range(1, 2501):
        sheet.append([f"{i:05d}", "HK", category, board])
    sheet.append(["02800", "ETF", "交易所買賣產品" if zh else "Exchange Traded Products", "ETF"])
    sheet.append(["03333", "DR", category, "預託證券" if zh else "Depositary Receipts"])
    sheet.append(["08001", "GEM", category, "股本證券(創業板)" if zh else "Equity Securities (GEM)"])
    sheet.append(["09988", "HK", category, board])
    sheet.append(["89988", "RMB", category, board])
    data = BytesIO()
    book.save(data)
    return data.getvalue()


def reply(status=200, body=b""):
    return Mock(status_code=status, content=body, headers={"Last-Modified": MODIFIED})


class HKEXListTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.en = workbook()
        cls.zh = workbook(zh=True)

    def test_no_fallback_for_valid_english_file(self):
        get = Mock(return_value=reply(body=self.en))
        primary = hk.hk_directory(get=get, now=NOW)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(primary.attrs["directory"], "hkex_en")
        with patch.object(site.engine, "_get", return_value=self.en):
            reference = site.engine.fetch_hk_universe()
        pd.testing.assert_frame_equal(primary, reference)

    def test_403_uses_official_chinese_once_and_preserves_codes(self):
        get = Mock(side_effect=[reply(403), reply(body=self.zh)])
        alt = hk.hk_directory(get=get, now=NOW)
        self.assertEqual([c.args[0] for c in get.call_args_list], [hk.HKEX_LIST_URL, hk.ZH_URL])
        self.assertTrue(all(not c.kwargs["allow_redirects"] for c in get.call_args_list))
        self.assertEqual(alt.attrs, {"directory": "hkex_zh", "directory_time": "2027-01-04"})
        self.assertEqual(alt.code.tolist(), [f"HK.{i:05d}" for i in range(1, 2501)] + ["HK.08001", "HK.09988"])
        self.assertTrue(alt.market.eq("HK").all())

    def test_bad_files_and_redirect_do_not_block_good_fallback(self):
        for bad in (reply(302), reply(200, b"<html>denied</html>"), reply(200, self.en[:80]),
                    reply(200, workbook(date="30/12/2026"))):
            with self.subTest(status=bad.status_code):
                get = Mock(side_effect=[bad, reply(body=self.zh)])
                self.assertEqual(hk.hk_directory(get=get, now=NOW).attrs["directory"], "hkex_zh")

    @patch("scripts.hk_directory.sleep")
    def test_transient_failure_has_bounded_retry(self, wait):
        get = Mock(side_effect=[requests.Timeout("offline"), reply(body=self.en)])
        self.assertEqual(hk.hk_directory(get=get, now=NOW).attrs["directory"], "hkex_en")
        wait.assert_called_once()
        self.assertEqual(get.call_count, 2)

    def test_holiday_next_session_needs_publication_evidence(self):
        self.assertEqual(hk._list_date("Updated as at 31/12/2026", NOW, None), "2026-12-31")
        for label, stamp in (("05/01/2027", MODIFIED), ("04/01/2027", None),
                             ("04/01/2027", "Thu, 31 Dec 2026 02:00:00 GMT"),
                             ("04/01/2027", "Mon, 04 Jan 2027 09:00:00 GMT"),
                             ("01/01/2027", MODIFIED), ("not-a-date", MODIFIED)):
            with self.subTest(label=label, stamp=stamp), self.assertRaises(ValueError):
                hk._list_date("截 至 " + label, NOW, stamp)
        opened = datetime(2027, 1, 4, 2, tzinfo=timezone.utc)
        with self.assertRaises(ValueError):
            hk._list_date("Updated as at 31/12/2026", opened, MODIFIED)

    def test_schema_truncation_missing_sentinel_duplicate_and_bad_codes(self):
        frame = pd.read_excel(BytesIO(self.zh), header=None, dtype=str)
        for index, value in [(2, "identifier"), (3, "00002"), (3, "12.50"), (7, "07000")]:
            changed = frame.copy()
            changed.iloc[index, 0] = value
            with self.subTest(index=index), patch.object(hk.pd, "read_excel", return_value=changed):
                with self.assertRaises(ValueError):
                    hk.parse_hkex(self.zh, "hkex_zh", NOW, MODIFIED)
        for short in [frame.iloc[:-1], frame.drop(index=range(1100, 2100)), frame[frame[0] != "08001"]]:
            with patch.object(hk.pd, "read_excel", return_value=short), self.assertRaises(ValueError):
                hk.parse_hkex(self.zh, "hkex_zh", NOW, MODIFIED)

    def test_both_blocked_no_scan_no_freeze_and_restore_all_adapters(self):
        engine = site.engine
        originals = (engine.fetch_hk_universe, engine.fetch_us_universe, engine.fetch_tx_snapshots)
        with patch.object(hk.requests, "get", side_effect=[reply(403), reply(403)]) as get, \
             patch("screener.tracking.freeze_snapshot") as freeze, patch.object(engine, "save_payload") as save, \
             patch.object(site, "us_directory") as usa:
            with self.assertRaisesRegex(RuntimeError, r"hkex_en.*403.*hkex_zh.*403"):
                site.main()
            self.assertEqual(get.call_count, 2)
            usa.assert_not_called()
            freeze.assert_not_called()
            save.assert_not_called()
        self.assertEqual(originals, (engine.fetch_hk_universe, engine.fetch_us_universe, engine.fetch_tx_snapshots))

    def test_403_then_stale_chinese_list_does_not_reuse_a_previous_success(self):
        good = hk.hk_directory(get=Mock(return_value=reply(body=self.en)), now=NOW)
        self.assertFalse(good.empty)
        get = Mock(side_effect=[reply(403), reply(200, workbook(zh=True, date="30/12/2026"))])
        with self.assertRaisesRegex(RuntimeError, "outside the current session"):
            hk.hk_directory(get=get, now=NOW)
        self.assertEqual(get.call_count, 2)

    def test_adapter_records_provenance_and_preserves_quote_coverage_gate(self):
        directory = hk.parse_hkex(self.zh, "hkex_zh", NOW, MODIFIED)
        engine = site.engine
        before = engine.fetch_hk_universe

        def fake_quotes(codes):
            frame = pd.DataFrame({"code": codes})
            frame.attrs["snapshot_quality"] = {"failed_batches": 0}
            return frame

        def fake_main(*, site_only):
            self.assertTrue(site_only)
            listed = engine.fetch_hk_universe().code.tolist()
            quotes = engine.fetch_tx_snapshots(listed + ["US.AAPL"])
            quality = quotes.attrs["snapshot_quality"]
            self.assertEqual(quality["hk_listing_source"], "hkex_zh")
            self.assertEqual(quality["hk_listing_count"], 2502)
            self.assertEqual(quality["hk_listing_as_of"], "2027-01-04")
            with self.assertRaisesRegex(ValueError, "quote coverage"):
                engine.fetch_tx_snapshots(listed)

        with patch.object(site, "hk_directory", return_value=directory), \
             patch.object(engine, "fetch_tx_snapshots", fake_quotes), patch.object(engine, "main", fake_main):
            site.main()
        self.assertIs(before, engine.fetch_hk_universe)
