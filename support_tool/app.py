"""Flask web application for Daily Brew's internal 'Where is my order?' support tool."""

import os
import sys

from flask import Flask, jsonify, render_template, request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import (
    DEFAULT_DB_PATH,
    DEFAULT_ORDERS_CSV,
    DEFAULT_TICKETS_CSV,
    get_flags_and_stats,
    get_open_tickets,
    init_db,
    resolve_ticket,
    search_orders,
)


def create_app(db_path: str = DEFAULT_DB_PATH) -> Flask:
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path
    init_db(
        db_path=db_path,
        orders_csv=DEFAULT_ORDERS_CSV,
        tickets_csv=DEFAULT_TICKETS_CSV,
        force_reload=False,
    )

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/search")
    def api_search():
        q = request.args.get("q", "").strip()
        result = search_orders(q, db_path=app.config["DB_PATH"])
        return jsonify(result)

    @app.get("/api/tickets")
    def api_tickets():
        tickets = get_open_tickets(db_path=app.config["DB_PATH"])
        return jsonify({"tickets": tickets})

    @app.get("/api/flags")
    def api_flags():
        data = get_flags_and_stats(db_path=app.config["DB_PATH"])
        return jsonify(data)

    @app.post("/api/tickets/<ticket_id>/resolve")
    def api_resolve_ticket(ticket_id: str):
        body = request.get_json(silent=True) or {}
        reply_text = (body.get("reply_text") or "").strip()
        if not reply_text:
            return jsonify({"error": "Reply text cannot be empty."}), 400
        try:
            res = resolve_ticket(ticket_id, reply_text, db_path=app.config["DB_PATH"])
            return jsonify(res)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404

    return app


if __name__ == "__main__":
    app = create_app()
    port = int(os.getenv("PORT", "5000"))
    app.run(host="127.0.0.1", port=port, debug=False)
