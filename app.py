"""物流路徑優化系統 - 後端（Flask + SQLite）

API
  GET  /api/health          健康檢查
  GET  /api/orders          取得訂單列表
  POST /api/optimize        執行單一演算法，並寫入歷史紀錄
  POST /api/compare         同時執行三種演算法，並寫入歷史紀錄
  GET  /api/runs?limit=20   取得最近的執行紀錄
"""
import json
import os
import sqlite3
import time
from itertools import permutations
from math import asin, cos, radians, sin, sqrt

from flask import Flask, jsonify, request, send_from_directory

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE_DIR, "data.db"))
BRUTE_FORCE_LIMIT = 9   # 暴力窮舉最多點數（(n-1)! 會暴增）
MAX_POINTS = 50         # 防止惡意或誤傳超大輸入拖垮伺服器

app = Flask(__name__, static_folder="static", static_url_path="/static")

DEFAULT_ORDERS = [
    ("訂單 #1", 25.0478, 121.5170),
    ("訂單 #2", 25.0330, 121.5654),
    ("訂單 #3", 25.0408, 121.5677),
    ("訂單 #4", 25.0273, 121.5330),
    ("訂單 #5", 25.0561, 121.5436),
]


# ---------------------------------------------------------------- 資料庫
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS orders (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   name TEXT NOT NULL,
                   lat REAL NOT NULL,
                   lng REAL NOT NULL)"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS runs (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   created_at TEXT NOT NULL DEFAULT (datetime('now')),
                   algorithm TEXT NOT NULL,
                   n_points INTEGER NOT NULL,
                   distance_km REAL NOT NULL,
                   time_ms REAL NOT NULL,
                   route_json TEXT NOT NULL)"""
        )
        if conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO orders (name, lat, lng) VALUES (?, ?, ?)", DEFAULT_ORDERS
            )


# ---------------------------------------------------------------- 演算法
def haversine(a, b):
    """兩點間球面直線距離（公里）"""
    lat1, lng1, lat2, lng2 = map(radians, [a["lat"], a["lng"], b["lat"], b["lng"]])
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 6371 * 2 * asin(sqrt(h))


def total_distance(route):
    return sum(haversine(route[i], route[i + 1]) for i in range(len(route) - 1))


def greedy_route(orders):
    """貪婪（最近鄰居）：每次選離目前位置最近的下一站，O(n^2)"""
    remaining = orders[:]
    current = remaining.pop(0)
    route = [current]
    while remaining:
        nearest = min(remaining, key=lambda o: haversine(current, o))
        remaining.remove(nearest)
        route.append(nearest)
        current = nearest
    return route


def two_opt_route(orders):
    """貪婪 + 2-opt：以貪婪結果為起點，反覆反轉路段直到無法改善"""
    route = greedy_route(orders)
    best = total_distance(route)
    improved = True
    while improved:
        improved = False
        for i in range(1, len(route) - 1):
            for j in range(i + 1, len(route)):
                candidate = route[:i] + route[i:j + 1][::-1] + route[j + 1:]
                d = total_distance(candidate)
                if d < best - 1e-9:
                    route, best, improved = candidate, d, True
    return route


def brute_force_route(orders):
    """暴力窮舉：固定第一個點，嘗試其餘所有排列，O((n-1)!)"""
    first, rest = orders[0], orders[1:]
    best_route, best_dist = None, float("inf")
    for perm in permutations(rest):
        candidate = [first] + list(perm)
        d = total_distance(candidate)
        if d < best_dist:
            best_dist, best_route = d, candidate
    return best_route


ALGORITHMS = {
    "greedy": ("貪婪演算法", greedy_route),
    "two_opt": ("貪婪 + 2-opt", two_opt_route),
    "brute_force": ("暴力窮舉", brute_force_route),
}


def run_algorithm(key, orders):
    label, func = ALGORITHMS[key]
    start = time.perf_counter()
    route = func(orders)
    elapsed_ms = (time.perf_counter() - start) * 1000
    return {
        "algorithm": key,
        "label": label,
        "route": route,
        "distance": round(total_distance(route), 4),
        "time_ms": round(max(elapsed_ms, 0.001), 4),
    }


def save_run(result):
    ids = [o.get("id") for o in result["route"]]
    with db() as conn:
        conn.execute(
            "INSERT INTO runs (algorithm, n_points, distance_km, time_ms, route_json)"
            " VALUES (?, ?, ?, ?, ?)",
            (result["algorithm"], len(result["route"]), result["distance"],
             result["time_ms"], json.dumps(ids)),
        )


def parse_orders(body):
    """檢查前端傳來的訂單；格式不對回傳 (None, 錯誤訊息)"""
    orders = (body or {}).get("orders")
    if not isinstance(orders, list) or len(orders) < 2:
        return None, "至少需要 2 個配送點"
    if len(orders) > MAX_POINTS:
        return None, f"最多支援 {MAX_POINTS} 個配送點"
    clean = []
    for o in orders:
        try:
            lat, lng = float(o["lat"]), float(o["lng"])
        except (KeyError, TypeError, ValueError):
            return None, "每個配送點都需要有效的 lat、lng"
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            return None, "座標超出範圍"
        clean.append({"id": o.get("id"), "name": str(o.get("name", "")), "lat": lat, "lng": lng})
    return clean, None


# ---------------------------------------------------------------- 路由
@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/api/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/api/orders", methods=["GET"])
def get_orders():
    with db() as conn:
        rows = conn.execute("SELECT id, name, lat, lng FROM orders ORDER BY id").fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/optimize", methods=["POST"])
def optimize():
    body = request.get_json(silent=True) or {}
    orders, err = parse_orders(body)
    if err:
        return jsonify({"error": err}), 400
    algorithm = body.get("algorithm", "greedy")
    if algorithm not in ALGORITHMS:
        return jsonify({"error": "未知的演算法"}), 400
    if algorithm == "brute_force" and len(orders) > BRUTE_FORCE_LIMIT:
        return jsonify({"error": f"暴力窮舉最多支援 {BRUTE_FORCE_LIMIT} 個點"}), 400
    result = run_algorithm(algorithm, orders)
    result["distance_before"] = round(total_distance(orders), 4)
    save_run(result)
    return jsonify(result)


@app.route("/api/compare", methods=["POST"])
def compare():
    orders, err = parse_orders(request.get_json(silent=True))
    if err:
        return jsonify({"error": err}), 400
    results = []
    for key, (label, _) in ALGORITHMS.items():
        if key == "brute_force" and len(orders) > BRUTE_FORCE_LIMIT:
            results.append({"algorithm": key, "label": label, "skipped": True,
                            "reason": f"點數超過 {BRUTE_FORCE_LIMIT}，已略過"})
            continue
        r = run_algorithm(key, orders)
        save_run(r)
        results.append(r)
    return jsonify({"distance_before": round(total_distance(orders), 4), "results": results})


@app.route("/api/runs", methods=["GET"])
def get_runs():
    try:
        limit = max(1, min(int(request.args.get("limit", 20)), 100))
    except ValueError:
        limit = 20
    with db() as conn:
        rows = conn.execute(
            "SELECT id, created_at, algorithm, n_points, distance_km, time_ms"
            " FROM runs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return jsonify([dict(r) for r in rows])


init_db()

if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))
