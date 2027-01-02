import unittest

from backend.nifty_flows import FlowValidationError, normalize_fii_dii_flow, query_flows_as_of


class TestNiftyFlows(unittest.TestCase):
    def test_revision_safe_as_of_query(self):
        r1 = normalize_fii_dii_flow(
            {
                "trade_date": "2026-12-29",
                "category": "FII",
                "buy_cr": 12000.0,
                "sell_cr": 13500.0,
                "net_cr": -1500.0,
                "status": "provisional",
                "source": "nse_official",
                "published_ts": "2026-12-29T18:30:00+05:30",
            },
            ingested_at="2026-12-29T18:31:00+05:30",
        )
        r2 = normalize_fii_dii_flow(
            {
                "trade_date": "2026-12-29",
                "category": "FII",
                "buy_cr": 12100.0,
                "sell_cr": 13500.0,
                "net_cr": -1400.0,
                "status": "revised",
                "source": "nse_official",
                "published_ts": "2026-12-30T10:00:00+05:30",
            },
            ingested_at="2026-12-30T10:01:00+05:30",
        )

        # At 09:30 AM on Dec 30, only provisional r1 is visible
        at_open = query_flows_as_of([r1, r2], origin_ts="2026-12-30T09:30:00+05:30")
        self.assertEqual(len(at_open), 1)
        self.assertEqual(at_open[0]["net_cr"], -1500.0)
        self.assertEqual(at_open[0]["status"], "provisional")

        # At 10:15 AM on Dec 30, revised r2 is visible
        at_mid = query_flows_as_of([r1, r2], origin_ts="2026-12-30T10:15:00+05:30")
        self.assertEqual(at_mid[0]["net_cr"], -1400.0)
        self.assertEqual(at_mid[0]["status"], "revised")

    def test_late_ingestion_and_same_publication_retry(self):
        raw = {"trade_date": "2026-12-29", "category": "DII", "source": "nse_official",
               "published_ts": "2026-12-29T18:30:00+05:30", "net_cr": 150.0}
        first = normalize_fii_dii_flow(raw, ingested_at="2026-12-30T10:01:00+05:30")
        retry = normalize_fii_dii_flow(raw, ingested_at="2026-12-30T12:01:00+05:30")
        self.assertEqual(first["revision_id"], retry["revision_id"])
        self.assertEqual(query_flows_as_of([first, retry], origin_ts="2026-12-30T09:30:00+05:30"), [])
        self.assertEqual(query_flows_as_of([retry, first], origin_ts="2026-12-30T12:15:00+05:30"), [first])
        self.assertIsNone(first["buy_cr"])
        self.assertIsNone(first["sell_cr"])
        self.assertFalse(first["source_authenticity_verified"])
        self.assertEqual(first["freshness_state"], "eod")
        conflict = normalize_fii_dii_flow(raw | {"net_cr": 200.0}, ingested_at="2026-12-30T12:01:00+05:30")
        for rows in ([first, conflict], [conflict, first]):
            with self.assertRaises(FlowValidationError):
                query_flows_as_of(rows, origin_ts="2026-12-30T12:15:00+05:30")

    def test_invalid_metadata_chronology_and_values(self):
        raw = {"trade_date": "2026-12-29", "category": "FII", "source": "nse_official",
               "published_ts": "2026-12-29T18:30:00+05:30", "buy_cr": 1200, "sell_cr": 1500, "net_cr": -300}
        for updates in (
            {"trade_date": "not-a-date"},
            {"trade_date": "2026-12-30"},
            {"published_ts": "2026-12-29T18:30:00"},
            {"source": "unknown"},
            {"units": "INR_LAKH"},
            {"market_scope": "DERIVATIVES"},
            {"status": "invalid"},
            {"buy_cr": -1},
            {"sell_cr": float("inf")},
            {"net_cr": float("nan")},
            {"net_cr": True},
            {"net_cr": 300},
        ):
            with self.subTest(updates=updates), self.assertRaises(FlowValidationError):
                normalize_fii_dii_flow(raw | updates, ingested_at="2026-12-29T18:31:00+05:30")
        with self.assertRaises(FlowValidationError):
            normalize_fii_dii_flow(raw, ingested_at="2026-12-29T18:29:00+05:30")
        with self.assertRaises(FlowValidationError):
            query_flows_as_of([], origin_ts="2026-12-30T09:30:00")
        self.assertEqual(query_flows_as_of([], origin_ts="2026-12-30T09:30:00+05:30"), [])

    def test_rejects_missing_pub_time_or_nonfinite(self):
        with self.assertRaises(FlowValidationError):
            normalize_fii_dii_flow(
                {"trade_date": "2026-12-29", "category": "DII", "source": "nse"},
                ingested_at="2026-12-29T18:31:00+05:30",
            )


if __name__ == "__main__":
    unittest.main()
