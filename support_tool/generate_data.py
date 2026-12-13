"""Generate realistic Daily Brew orders.csv (~1,000 rows) and tickets.csv (~100 rows)
starting from the exact sample records provided in the assignment brief.
"""

import argparse
import csv
from datetime import datetime, timedelta
import os
import random

SEED_ORDERS = [
    {
        "order_id": "DB10231",
        "customer_phone": "9876500011",
        "customer_name": "Asha R",
        "created_at": "2026-11-20T10:12:00",
        "status": "shipped",
        "courier": "Delhivery",
        "awb": "DL883201",
        "pincode": "560034",
        "items": "Cold Brew 6-pack x1",
        "total": "540",
    },
    {
        "order_id": "DB10232",
        "customer_phone": "9876500022",
        "customer_name": "Rohit K",
        "created_at": "2026-11-21T14:40:00",
        "status": "delivered",
        "courier": "BlueDart",
        "awb": "BD772110",
        "pincode": "400050",
        "items": "Beans 250g x2",
        "total": "798",
    },
    {
        "order_id": "DB10233",
        "customer_phone": "9876500011",
        "customer_name": "Asha R",
        "created_at": "2026-11-25T09:05:00",
        "status": "packed",
        "courier": "",
        "awb": "",
        "pincode": "560034",
        "items": "Instant Coffee x3",
        "total": "747",
    },
    {
        "order_id": "DB10234",
        "customer_phone": "9876500033",
        "customer_name": "Meera S",
        "created_at": "2026-11-18T18:22:00",
        "status": "returned",
        "courier": "Delhivery",
        "awb": "DL883355",
        "pincode": "110017",
        "items": "Cold Brew 6-pack x1",
        "total": "540",
    },
]

SEED_TICKETS = [
    {
        "ticket_id": "T501",
        "customer_phone": "9876500011",
        "created_at": "2026-11-26T11:00:00",
        "channel": "whatsapp",
        "message": "where is my order??",
        "status": "open",
    },
    {
        "ticket_id": "T502",
        "customer_phone": "9876500033",
        "created_at": "2026-11-26T12:30:00",
        "channel": "email",
        "message": "I never got my coffee, refund please",
        "status": "open",
    },
]

FIRST_NAMES = [
    "Aarav", "Ananya", "Vivaan", "Diya", "Aditya", "Isha", "Vihaan", "Kavya",
    "Arjun", "Neha", "Kabir", "Priya", "Rohan", "Sneha", "Siddharth", "Pooja",
    "Karthik", "Nisha", "Vikram", "Tanvi", "Rahul", "Shreya", "Nikhil", "Riya",
]
LAST_INITIALS = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
PINCODES = ["560034", "560001", "400050", "400001", "110017", "110001", "500081", "600001", "411001", "700001"]
PRODUCTS = [
    ("Cold Brew 6-pack", 540),
    ("Hazelnut Cold Brew 6-pack", 570),
    ("Beans 250g", 399),
    ("Instant Coffee", 249),
]
COURIERS = [("Delhivery", "DL"), ("BlueDart", "BD"), ("Xpressbees", "XB")]
TICKET_MESSAGES = [
    "where is my order??",
    "My package has been stuck in transit for days, please check!",
    "Hi, any tracking update on my Daily Brew order?",
    "I never got my coffee, refund please",
    "Order shows packed since yesterday, when will it ship?",
    "Delivery guy didn't call and marked returned, help!",
    "Can you share the AWB number for my latest order?",
    "Cold brew bottle hasn't arrived yet, urgent!",
]


def generate_datasets(
    out_dir: str,
    total_orders: int = 1000,
    total_tickets: int = 100,
    seed: int = 42,
    reference_now: datetime = datetime(2026, 12, 12, 12, 0, 0),
) -> tuple[str, str]:
    rng = random.Random(seed)
    os.makedirs(out_dir, exist_ok=True)

    # Build ~45% as many distinct customers as orders so repeat orders are realistic.
    n_customers = max(3, int(total_orders * 0.45))
    customers = [
        ("9876500011", "Asha R", "560034"),
        ("9876500022", "Rohit K", "400050"),
        ("9876500033", "Meera S", "110017"),
    ]
    used_phones = {c[0] for c in customers}
    while len(customers) < n_customers:
        phone = f"98{rng.randint(10000000, 99999999)}"
        if phone in used_phones:
            continue
        used_phones.add(phone)
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_INITIALS)}"
        customers.append((phone, name, rng.choice(PINCODES)))

    orders = list(SEED_ORDERS)
    for idx in range(len(SEED_ORDERS), total_orders):
        order_id = f"DB{10231 + idx}"
        phone, name, pincode = rng.choice(customers)

        # Weighted statuses: delivered (~58%), shipped (~22%), packed (~13%), returned (~7%)
        r = rng.random()
        if r < 0.58:
            status = "delivered"
            days_ago = rng.randint(4, 35)
        elif r < 0.80:
            status = "shipped"
            # Mix of recent shipped (1-5 days ago) and delayed shipped (8-18 days ago)
            days_ago = rng.randint(8, 18) if rng.random() < 0.30 else rng.randint(1, 5)
        elif r < 0.93:
            status = "packed"
            days_ago = rng.randint(0, 3)
        else:
            status = "returned"
            days_ago = rng.randint(6, 25)

        dt = reference_now - timedelta(
            days=days_ago, hours=rng.randint(0, 23), minutes=rng.randint(0, 59)
        )
        if status == "packed":
            courier, awb = "", ""
        else:
            courier_name, prefix = rng.choice(COURIERS)
            courier = courier_name
            awb = f"{prefix}{100000 + idx * 7 + rng.randint(1, 6)}"

        prod_name, unit_price = rng.choice(PRODUCTS)
        qty = rng.choices([1, 2, 3], weights=[0.65, 0.25, 0.10])[0]
        orders.append(
            {
                "order_id": order_id,
                "customer_phone": phone,
                "customer_name": name,
                "created_at": dt.strftime("%Y-%m-%dT%H:%M:%S"),
                "status": status,
                "courier": courier,
                "awb": awb,
                "pincode": pincode,
                "items": f"{prod_name} x{qty}",
                "total": str(unit_price * qty),
            }
        )

    tickets = list(SEED_TICKETS)
    # Guarantee a few multi-open-ticket customers for clear flagging, including Asha R (9876500011).
    multi_ticket_phones = ["9876500011"] + [c[0] for c in customers[3:10]]
    orders_phones = list({o["customer_phone"] for o in orders})

    for idx in range(len(SEED_TICKETS), total_tickets):
        ticket_id = f"T{501 + idx}"
        if idx < len(SEED_TICKETS) + 8:
            phone = multi_ticket_phones[(idx - len(SEED_TICKETS)) % len(multi_ticket_phones)]
            status = "open"
        else:
            phone = rng.choice(orders_phones)
            status = "open" if rng.random() < 0.35 else "closed"

        dt = reference_now - timedelta(
            days=rng.randint(0, 10), hours=rng.randint(0, 23), minutes=rng.randint(0, 59)
        )
        tickets.append(
            {
                "ticket_id": ticket_id,
                "customer_phone": phone,
                "created_at": dt.strftime("%Y-%m-%dT%H:%M:%S"),
                "channel": rng.choice(["whatsapp", "email"]),
                "message": rng.choice(TICKET_MESSAGES),
                "status": status,
            }
        )

    orders_path = os.path.join(out_dir, "orders.csv")
    tickets_path = os.path.join(out_dir, "tickets.csv")

    with open(orders_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "order_id", "customer_phone", "customer_name", "created_at",
                "status", "courier", "awb", "pincode", "items", "total",
            ],
        )
        writer.writeheader()
        writer.writerows(orders)

    with open(tickets_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "ticket_id", "customer_phone", "created_at",
                "channel", "message", "status",
            ],
        )
        writer.writeheader()
        writer.writerows(tickets)

    return orders_path, tickets_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=os.path.join(os.path.dirname(__file__), "data"))
    parser.add_argument("--orders", type=int, default=1000)
    parser.add_argument("--tickets", type=int, default=100)
    args = parser.parse_args()
    op, tp = generate_datasets(args.out_dir, total_orders=args.orders, total_tickets=args.tickets)
    print(f"Generated {args.orders} orders -> {op}")
    print(f"Generated {args.tickets} tickets -> {tp}")
