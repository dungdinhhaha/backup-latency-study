"""Shop nho: PostgreSQL that (pgserver) + API HTTP.

Chay:
  python shop.py seed     # tao bang, nap du lieu mau (chay 1 lan)
  python shop.py serve    # chay API tren port 8080
"""
import json
import os
import sys
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

import psycopg

DATA_DIR = Path(__file__).parent / "pgdata"
PORT = 8080
N_PRODUCTS = 10_000
N_ORDERS = 3_000_000


def get_uri():
    # Linux (WSL): dung PostgreSQL cai qua apt, khai bao bang PG_DSN.
    # Windows: dung pgserver.
    dsn = os.environ.get("PG_DSN")
    if dsn:
        return dsn
    import pgserver
    return pgserver.get_server(str(DATA_DIR), cleanup_mode=None).get_uri()


def connect():
    # Dung cho seed: mo ket noi moi.
    return psycopg.connect(get_uri(), autocommit=True)


POOL = None  # khoi tao trong serve(); API dung pool, khong mo ket noi moi


def pooled():
    return POOL.connection()


def seed():
    with connect() as conn:
        conn.execute("DROP TABLE IF EXISTS orders")
        conn.execute("DROP TABLE IF EXISTS products")
        conn.execute("""
            CREATE TABLE products (
                id    integer PRIMARY KEY,
                name  text NOT NULL,
                price integer NOT NULL
            )""")
        conn.execute("""
            CREATE TABLE orders (
                id         bigserial PRIMARY KEY,
                product_id integer NOT NULL REFERENCES products(id),
                qty        integer NOT NULL,
                created_at timestamptz NOT NULL DEFAULT now()
            )""")
        conn.execute("""
            INSERT INTO products (id, name, price)
            SELECT g, 'San pham ' || g, 10000 + (g * 37) %% 990000
            FROM generate_series(1, %s) AS g""", (N_PRODUCTS,))
        conn.execute("""
            INSERT INTO orders (product_id, qty, created_at)
            SELECT 1 + (g::bigint * 7919) %% %s, 1 + g %% 3,
                   now() - (g || ' seconds')::interval
            FROM generate_series(1, %s) AS g""", (N_PRODUCTS, N_ORDERS))
        conn.execute("ANALYZE")
        n_p = conn.execute("SELECT count(*) FROM products").fetchone()[0]
        n_o = conn.execute("SELECT count(*) FROM orders").fetchone()[0]
    print(f"Da nap {n_p} san pham, {n_o} don hang vao {DATA_DIR}")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True  # TCP_NODELAY: tranh tre 40 ms khi gui header va body roi rac

    def log_message(self, *args):  # tat log tung request de khong lam day dia
        return

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parts = self.path.strip("/").split("/")
        if parts == ["healthz"]:
            return self._send(200, {"ok": True})
        if len(parts) == 2 and parts[0] == "products" and parts[1].isdigit():
            if CACHE is not None:
                row = CACHE.get(int(parts[1]))
            else:
                with pooled() as conn:
                    row = conn.execute(
                        "SELECT id, name, price FROM products WHERE id = %s",
                        (int(parts[1]),)).fetchone()
            if row is None:
                return self._send(404, {"error": "not found"})
            return self._send(200, {"id": row[0], "name": row[1], "price": row[2]})
        if len(parts) == 2 and parts[0] == "orders" and parts[1].isdigit():
            with pooled() as conn:
                row = conn.execute(
                    "SELECT id, product_id, qty FROM orders WHERE id = %s",
                    (int(parts[1]),)).fetchone()
            if row is None:
                return self._send(404, {"error": "not found"})
            return self._send(200, {"id": row[0], "product_id": row[1], "qty": row[2]})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path.strip("/") != "orders":
            return self._send(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length", 0))
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
            pid, qty = int(data["product_id"]), int(data.get("qty", 1))
        except (ValueError, KeyError, TypeError):
            return self._send(400, {"error": "bad json"})
        with pooled() as conn:
            row = conn.execute(
                "INSERT INTO orders (product_id, qty) VALUES (%s, %s) RETURNING id",
                (pid, qty)).fetchone()
        self._send(201, {"order_id": row[0]})


CACHE = None  # SHOP_CACHE=1: nap san toan bo san pham (truong hop tot nhat cua cache)


def serve():
    global POOL, CACHE
    from psycopg_pool import ConnectionPool
    POOL = ConnectionPool(get_uri(), min_size=10, max_size=20,
                          kwargs={"autocommit": True}, open=True)
    if os.environ.get("SHOP_CACHE") == "1":
        with pooled() as conn:
            CACHE = {r[0]: r for r in conn.execute("SELECT id, name, price FROM products")}
        print(f"cache: {len(CACHE)} san pham", flush=True)
    print(f"Shop chay tai http://0.0.0.0:{PORT} (pool 10-20 ket noi)")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "seed":
        seed()
    elif cmd == "serve":
        serve()
    else:
        print(__doc__)
