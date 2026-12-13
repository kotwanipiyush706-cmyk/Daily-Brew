import csv
from datetime import datetime
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from support_tool import app as flask_app_module
from support_tool import db


class TestPartC(unittest.TestCase):
    def setUp(self):
        self.ref_dt = datetime(2026, 12, 12, 12, 0, 0)
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_support.db")
        db.init_db(
            db_path=self.db_path,
            orders_csv=db.DEFAULT_ORDERS_CSV,
            tickets_csv=db.DEFAULT_TICKETS_CSV,
            force_reload=True,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_csv_row_counts_and_seed_data(self):
        with open(db.DEFAULT_ORDERS_CSV, encoding="utf-8") as f:
            orders = list(csv.DictReader(f))
        with open(db.DEFAULT_TICKETS_CSV, encoding="utf-8") as f:
            tickets = list(csv.DictReader(f))

        self.assertEqual(len(orders), 1000)
        self.assertEqual(len(tickets), 100)
        self.assertEqual(orders[0]["order_id"], "DB10231")
        self.assertEqual(orders[3]["order_id"], "DB10234")
        self.assertEqual(tickets[0]["ticket_id"], "T501")
        self.assertEqual(tickets[1]["ticket_id"], "T502")

    def test_search_returns_all_customer_orders_newest_first(self):
        for q in ("9876500011", "DB10231", "dl883201"):
            res = db.search_orders(q, db_path=self.db_path, reference_dt=self.ref_dt)
            self.assertEqual(res["matched_phone"], "9876500011")
            order_ids = [o["order_id"] for o in res["orders"]]
            self.assertIn("DB10231", order_ids)
            self.assertIn("DB10233", order_ids)
            # Verify newest-first ordering
            timestamps = [o["created_at"] for o in res["orders"]]
            self.assertEqual(timestamps, sorted(timestamps, reverse=True))

    def test_flags_delayed_and_multi_ticket(self):
        flags = db.get_flags_and_stats(db_path=self.db_path, reference_dt=self.ref_dt)
        delayed_ids = {o["order_id"] for o in flags["delayed_orders"]}
        self.assertIn("DB10231", delayed_ids)
        self.assertNotIn("DB10232", delayed_ids)  # delivered
        self.assertNotIn("DB10233", delayed_ids)  # packed
        self.assertNotIn("DB10234", delayed_ids)  # returned

        multi_phones = {c["customer_phone"] for c in flags["multi_ticket_customers"]}
        self.assertIn("9876500011", multi_phones)

    def test_suggested_replies_cover_all_statuses(self):
        for status, expected_phrase in [
            ("packed", "packed and ready"),
            ("shipped", "has shipped via"),
            ("delivered", "was delivered"),
            ("returned", "returned to origin"),
        ]:
            reply = db.build_suggested_reply(
                "Asha R",
                {
                    "order_id": "DB99999",
                    "items": "Cold Brew 6-pack x1",
                    "status": status,
                    "courier": "Delhivery",
                    "awb": "DL123456",
                    "created_at": "2026-12-10T10:00:00",
                },
                reference_dt=self.ref_dt,
            )
            self.assertIn(expected_phrase, reply)

    def test_flask_api_and_resolve_ticket(self):
        app = flask_app_module.create_app(db_path=self.db_path)
        client = app.test_client()

        self.assertEqual(client.get("/").status_code, 200)
        s_resp = client.get("/api/search?q=DB10231").get_json()
        self.assertEqual(s_resp["matched_phone"], "9876500011")

        t_resp = client.get("/api/tickets").get_json()
        open_ids_before = {t["ticket_id"] for t in t_resp["tickets"]}
        self.assertIn("T501", open_ids_before)

        r_resp = client.post(
            "/api/tickets/T501/resolve",
            json={"reply_text": "Hi Asha, escalating DB10231 and checking DB10233!"},
        )
        self.assertEqual(r_resp.status_code, 200)

        t_resp_after = client.get("/api/tickets").get_json()
        open_ids_after = {t["ticket_id"] for t in t_resp_after["tickets"]}
        self.assertNotIn("T501", open_ids_after)


if __name__ == "__main__":
    unittest.main()
