"""Benchmark SQLite indexed search vs unindexed full-scan at 1,00,000 (1 lakh) orders."""

import os
import tempfile
import time

from db import get_connection, init_db
from generate_data import generate_datasets


def main():
    with tempfile.TemporaryDirectory() as tmp:
        orders_csv, tickets_csv = generate_datasets(
            tmp, total_orders=100_000, total_tickets=2_000, seed=99
        )
        db_path = os.path.join(tmp, "bench_100k.db")
        t0 = time.perf_counter()
        init_db(db_path=db_path, orders_csv=orders_csv, tickets_csv=tickets_csv, force_reload=True)
        load_ms = (time.perf_counter() - t0) * 1000

        conn = get_connection(db_path)
        try:
            # Query plans
            plan_phone = [
                dict(r)
                for r in conn.execute(
                    "EXPLAIN QUERY PLAN SELECT * FROM orders WHERE customer_phone = '9876500011' ORDER BY created_at DESC"
                ).fetchall()
            ]
            plan_awb = [
                dict(r)
                for r in conn.execute(
                    "EXPLAIN QUERY PLAN SELECT * FROM orders WHERE awb = 'DL883201'"
                ).fetchall()
            ]

            # Warm indexed lookups (100 iterations average)
            t1 = time.perf_counter()
            for _ in range(100):
                conn.execute(
                    "SELECT * FROM orders WHERE customer_phone = '9876500011' ORDER BY created_at DESC"
                ).fetchall()
            indexed_phone_ms = ((time.perf_counter() - t1) * 1000) / 100

            t2 = time.perf_counter()
            for _ in range(100):
                conn.execute(
                    "SELECT * FROM orders WHERE awb = 'DL883201'"
                ).fetchall()
            indexed_awb_ms = ((time.perf_counter() - t2) * 1000) / 100

            # Compare against unindexed full scan (using +awb trick to disable index)
            t3 = time.perf_counter()
            for _ in range(20):
                conn.execute(
                    "SELECT * FROM orders WHERE +awb = 'DL883201'"
                ).fetchall()
            unindexed_scan_ms = ((time.perf_counter() - t3) * 1000) / 20
        finally:
            conn.close()

        print(f"Loaded 100,000 orders + 2,000 tickets into SQLite in {load_ms:.1f} ms")
        print(f"Indexed phone lookup avg (100 runs): {indexed_phone_ms:.3f} ms | plan: {plan_phone[0]['detail']}")
        print(f"Indexed AWB lookup avg (100 runs):   {indexed_awb_ms:.3f} ms | plan: {plan_awb[0]['detail']}")
        print(f"Unindexed table scan avg (20 runs):  {unindexed_scan_ms:.3f} ms")


if __name__ == "__main__":
    main()
