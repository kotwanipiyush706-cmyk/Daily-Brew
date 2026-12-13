"""SQLite database layer with B-Tree indexes for Daily Brew's 'Where is my order?' tool."""

import csv
from datetime import datetime, timedelta
import os
import sqlite3
from typing import Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "support.db")
DEFAULT_ORDERS_CSV = os.path.join(BASE_DIR, "data", "orders.csv")
DEFAULT_TICKETS_CSV = os.path.join(BASE_DIR, "data", "tickets.csv")


def get_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(
    db_path: str = DEFAULT_DB_PATH,
    orders_csv: str = DEFAULT_ORDERS_CSV,
    tickets_csv: str = DEFAULT_TICKETS_CSV,
    force_reload: bool = False,
) -> None:
    """Create schema, B-Tree indexes, and load orders/tickets CSVs if DB is empty or forced."""
    need_load = force_reload or not os.path.exists(db_path)
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                customer_phone TEXT NOT NULL,
                customer_name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL,
                courier TEXT NOT NULL,
                awb TEXT NOT NULL,
                pincode TEXT NOT NULL,
                items TEXT NOT NULL,
                total INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tickets (
                ticket_id TEXT PRIMARY KEY,
                customer_phone TEXT NOT NULL,
                created_at TEXT NOT NULL,
                channel TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sent_replies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                reply_text TEXT NOT NULL,
                sent_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_orders_phone_created
                ON orders(customer_phone, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_orders_awb
                ON orders(awb);
            CREATE INDEX IF NOT EXISTS idx_orders_status_created
                ON orders(status, created_at);
            CREATE INDEX IF NOT EXISTS idx_tickets_phone_status
                ON tickets(customer_phone, status);
            CREATE INDEX IF NOT EXISTS idx_tickets_status_created
                ON tickets(status, created_at DESC);
            """
        )

        if not need_load:
            count = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
            if count == 0:
                need_load = True

        if need_load:
            conn.execute("DELETE FROM orders")
            conn.execute("DELETE FROM tickets")
            with open(orders_csv, encoding="utf-8") as f:
                order_rows = [
                    (
                        r["order_id"].strip(),
                        r["customer_phone"].strip(),
                        r["customer_name"].strip(),
                        r["created_at"].strip(),
                        r["status"].strip().lower(),
                        r["courier"].strip(),
                        r["awb"].strip(),
                        r["pincode"].strip(),
                        r["items"].strip(),
                        int(r["total"]),
                    )
                    for r in csv.DictReader(f)
                ]
            conn.executemany(
                """
                INSERT INTO orders (
                    order_id, customer_phone, customer_name, created_at,
                    status, courier, awb, pincode, items, total
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                order_rows,
            )

            with open(tickets_csv, encoding="utf-8") as f:
                ticket_rows = [
                    (
                        r["ticket_id"].strip(),
                        r["customer_phone"].strip(),
                        r["created_at"].strip(),
                        r["channel"].strip().lower(),
                        r["message"].strip(),
                        r["status"].strip().lower(),
                    )
                    for r in csv.DictReader(f)
                ]
            conn.executemany(
                """
                INSERT INTO tickets (
                    ticket_id, customer_phone, created_at, channel, message, status
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                ticket_rows,
            )
        conn.commit()
    finally:
        conn.close()


def is_shipped_over_7_days(order: dict, reference_dt: Optional[datetime] = None) -> bool:
    """True when an order has status='shipped' and was created more than 7 days ago."""
    if order.get("status") != "shipped":
        return False
    ref = reference_dt or datetime.now()
    created = datetime.fromisoformat(order["created_at"])
    return (ref - created) > timedelta(days=7)


def days_since(iso_ts: str, reference_dt: Optional[datetime] = None) -> int:
    ref = reference_dt or datetime.now()
    created = datetime.fromisoformat(iso_ts)
    return max(0, (ref - created).days)


def build_suggested_reply(
    customer_name: str,
    latest_order: Optional[dict],
    reference_dt: Optional[datetime] = None,
) -> str:
    """Generate an editable status-aware reply for packed/shipped/delivered/returned."""
    name = customer_name or "there"
    if not latest_order:
        return (
            f"Hi {name}, thanks for reaching out to Daily Brew! "
            "Could you share your order ID (e.g. DB10231) or registered phone number so we can look this up right away?"
        )

    oid = latest_order["order_id"]
    items = latest_order["items"]
    status = latest_order["status"]
    courier = latest_order.get("courier") or "our courier partner"
    awb = latest_order.get("awb") or "pending"
    age_days = days_since(latest_order["created_at"], reference_dt=reference_dt)

    if status == "packed":
        return (
            f"Hi {name}, your Daily Brew order {oid} ({items}) is packed and ready for pickup at our roastery! "
            "Orders ship within 1–2 business days, and you'll receive your tracking link as soon as the courier scans it."
        )
    if status == "shipped":
        if is_shipped_over_7_days(latest_order, reference_dt=reference_dt):
            return (
                f"Hi {name}, we sincerely apologize for the delay on order {oid} ({items}), shipped {age_days} days ago via {courier} (AWB: {awb}). "
                "Because it has been in transit over 7 days, we are escalating this with {courier} right now and can send a free replacement or full refund if it hasn't moved in 24 hours. Please confirm your preference!"
            ).replace("{courier}", courier)
        return (
            f"Hi {name}, your Daily Brew order {oid} ({items}) has shipped via {courier} (AWB: {awb}) "
            "and is on its way! Standard delivery takes 3–7 business days depending on your pin code."
        )
    if status == "delivered":
        return (
            f"Hi {name}, our records show your order {oid} ({items}) was delivered via {courier} (AWB: {awb}). "
            "If you haven't received it or found any issue with the bottles, please reply with a quick note (and photo if damaged) within 48 hours so we can arrange a replacement or refund."
        )
    if status == "returned":
        return (
            f"Hi {name}, your order {oid} ({items}) via {courier} (AWB: {awb}) was marked as returned to origin. "
            "We're really sorry about the missed delivery! Would you like us to reship it to your address or process a full refund?"
        )
    return (
        f"Hi {name}, we checked your order {oid} ({items}), currently in status '{status}'. "
        "Let us know how you'd like us to assist!"
    )


def search_orders(
    query: str,
    db_path: str = DEFAULT_DB_PATH,
    reference_dt: Optional[datetime] = None,
) -> dict:
    """Look up by phone number, order_id, or AWB, and return ALL of that customer's orders newest first."""
    q = query.strip()
    if not q:
        return {"query": q, "matched_phone": None, "orders": [], "open_ticket_count": 0, "flags": []}

    conn = get_connection(db_path)
    try:
        q_upper = q.upper()
        matched_order_id = None
        matched_phone = None

        # 1. Exact phone match
        row = conn.execute(
            "SELECT customer_phone FROM orders WHERE customer_phone = ? LIMIT 1", (q,)
        ).fetchone()
        if row:
            matched_phone = row["customer_phone"]

        # 2. Order ID match (uses PRIMARY KEY B-Tree index)
        if not matched_phone:
            row = conn.execute(
                "SELECT order_id, customer_phone FROM orders WHERE order_id = ? LIMIT 1",
                (q_upper,),
            ).fetchone()
            if row:
                matched_phone = row["customer_phone"]
                matched_order_id = row["order_id"]

        # 3. AWB match (uses idx_orders_awb B-Tree index)
        if not matched_phone:
            row = conn.execute(
                "SELECT order_id, customer_phone FROM orders WHERE awb = ? LIMIT 1",
                (q_upper,),
            ).fetchone()
            if row:
                matched_phone = row["customer_phone"]
                matched_order_id = row["order_id"]

        if not matched_phone:
            return {
                "query": q,
                "matched_phone": None,
                "matched_order_id": None,
                "customer_name": None,
                "orders": [],
                "open_ticket_count": 0,
                "flags": [],
            }

        order_rows = conn.execute(
            "SELECT * FROM orders WHERE customer_phone = ? ORDER BY created_at DESC",
            (matched_phone,),
        ).fetchall()
        orders = []
        for r in order_rows:
            d = dict(r)
            d["days_since_order"] = days_since(d["created_at"], reference_dt=reference_dt)
            d["is_delayed"] = is_shipped_over_7_days(d, reference_dt=reference_dt)
            d["is_direct_match"] = d["order_id"] == matched_order_id
            orders.append(d)

        open_tickets = conn.execute(
            "SELECT COUNT(*) FROM tickets WHERE customer_phone = ? AND status = 'open'",
            (matched_phone,),
        ).fetchone()[0]

        flags = []
        if any(o["is_delayed"] for o in orders):
            flags.append("delayed_shipment_gt_7d")
        if open_tickets > 1:
            flags.append("multiple_open_tickets")

        return {
            "query": q,
            "matched_phone": matched_phone,
            "matched_order_id": matched_order_id,
            "customer_name": orders[0]["customer_name"] if orders else None,
            "orders": orders,
            "open_ticket_count": open_tickets,
            "flags": flags,
        }
    finally:
        conn.close()


def get_open_tickets(
    db_path: str = DEFAULT_DB_PATH,
    reference_dt: Optional[datetime] = None,
) -> list[dict]:
    """Return open tickets enriched with customer's latest order, flags, and suggested reply."""
    conn = get_connection(db_path)
    try:
        ticket_rows = conn.execute(
            "SELECT * FROM tickets WHERE status = 'open' ORDER BY created_at DESC"
        ).fetchall()

        open_counts_rows = conn.execute(
            "SELECT customer_phone, COUNT(*) AS cnt FROM tickets WHERE status = 'open' GROUP BY customer_phone"
        ).fetchall()
        open_counts = {r["customer_phone"]: r["cnt"] for r in open_counts_rows}

        enriched = []
        for t in ticket_rows:
            td = dict(t)
            phone = td["customer_phone"]
            customer_orders = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM orders WHERE customer_phone = ? ORDER BY created_at DESC",
                    (phone,),
                ).fetchall()
            ]
            latest_order = customer_orders[0] if customer_orders else None
            if latest_order:
                latest_order["days_since_order"] = days_since(
                    latest_order["created_at"], reference_dt=reference_dt
                )
                latest_order["is_delayed"] = is_shipped_over_7_days(
                    latest_order, reference_dt=reference_dt
                )

            delayed_orders = [
                o["order_id"]
                for o in customer_orders
                if is_shipped_over_7_days(o, reference_dt=reference_dt)
            ]
            open_cnt = open_counts.get(phone, 1)
            customer_name = latest_order["customer_name"] if latest_order else "Customer"

            td["customer_name"] = customer_name
            td["latest_order"] = latest_order
            td["total_customer_orders"] = len(customer_orders)
            td["open_ticket_count"] = open_cnt
            td["flag_multiple_open_tickets"] = open_cnt > 1
            td["flag_delayed_shipment"] = len(delayed_orders) > 0
            td["delayed_order_ids"] = delayed_orders
            td["suggested_reply"] = build_suggested_reply(
                customer_name, latest_order, reference_dt=reference_dt
            )
            enriched.append(td)
        return enriched
    finally:
        conn.close()


def get_flags_and_stats(
    db_path: str = DEFAULT_DB_PATH,
    reference_dt: Optional[datetime] = None,
) -> dict:
    """Compute summary stats, delayed shipments (>7 days), and multi-open-ticket customers."""
    conn = get_connection(db_path)
    try:
        total_orders = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        open_tickets = conn.execute(
            "SELECT COUNT(*) FROM tickets WHERE status = 'open'"
        ).fetchone()[0]

        shipped_rows = conn.execute(
            "SELECT * FROM orders WHERE status = 'shipped' ORDER BY created_at ASC"
        ).fetchall()
        delayed_orders = []
        for r in shipped_rows:
            d = dict(r)
            if is_shipped_over_7_days(d, reference_dt=reference_dt):
                d["days_since_order"] = days_since(d["created_at"], reference_dt=reference_dt)
                delayed_orders.append(d)

        multi_ticket_rows = conn.execute(
            """
            SELECT t.customer_phone, COUNT(*) AS open_count,
                   COALESCE((SELECT customer_name FROM orders o WHERE o.customer_phone = t.customer_phone LIMIT 1), 'Unknown') AS customer_name
            FROM tickets t
            WHERE t.status = 'open'
            GROUP BY t.customer_phone
            HAVING COUNT(*) > 1
            ORDER BY open_count DESC, t.customer_phone ASC
            """
        ).fetchall()
        multi_ticket_customers = [dict(r) for r in multi_ticket_rows]

        return {
            "stats": {
                "total_orders": total_orders,
                "open_tickets": open_tickets,
                "delayed_shipments": len(delayed_orders),
                "multi_ticket_customers": len(multi_ticket_customers),
            },
            "delayed_orders": delayed_orders,
            "multi_ticket_customers": multi_ticket_customers,
        }
    finally:
        conn.close()


def resolve_ticket(
    ticket_id: str,
    reply_text: str,
    db_path: str = DEFAULT_DB_PATH,
) -> dict:
    """Save the edited reply and mark the ticket closed."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()
        if not row:
            raise ValueError(f"Ticket {ticket_id} not found")

        now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        conn.execute(
            """
            INSERT INTO sent_replies (ticket_id, customer_phone, reply_text, sent_at)
            VALUES (?, ?, ?, ?)
            """,
            (ticket_id, row["customer_phone"], reply_text.strip(), now_iso),
        )
        conn.execute(
            "UPDATE tickets SET status = 'closed' WHERE ticket_id = ?",
            (ticket_id,),
        )
        conn.commit()
        return {"ok": True, "ticket_id": ticket_id, "sent_at": now_iso}
    finally:
        conn.close()
