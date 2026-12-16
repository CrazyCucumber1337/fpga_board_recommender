# -*- coding: utf-8 -*-
"""Веб-версия рекомендательной системы (стандартная библиотека, без зависимостей).

Запуск:  python webapp.py [--port 8000] [--host 127.0.0.1] [--no-browser]
Затем откройте http://127.0.0.1:8000
"""
import argparse
import json
import math
import os
import sqlite3
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import boards_db
from noc_model import TOPOLOGIES, ROUTING_SUPPORT, ROUTING_NAMES, NocError
from recommender import recommend, format_report, FEATURES, LIMITS

HERE = os.path.dirname(os.path.abspath(__file__))
INDEX = os.path.join(HERE, "static", "index.html")
CHOICES = {"vendor": ["Intel", "Xilinx"], "ethernet": ["none", "10/100", "1G"], "video": ["none", "VGA", "HDMI"]}


def clean(o):
    """Делает структуру пригодной для JSON (inf/nan -> большое число)."""
    if isinstance(o, float) and (math.isinf(o) or math.isnan(o)):
        return 9999.0
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    return o


def meta():
    return dict(
        topologies=[dict(key=k, name=v, routing=[dict(key=r, name=ROUTING_NAMES[r]) for r in ROUTING_SUPPORT[k]])
                    for k, v in TOPOLOGIES.items()],
        features=[dict(key=k, label=v[0]) for k, v in FEATURES.items()],
        columns=[dict(name=n, type=t, desc=d, choices=CHOICES.get(n)) for n, t, d in boards_db.COLUMNS],
        limits=LIMITS, boards=boards_db.get_boards())


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if not isinstance(body, bytes):
            body = json.dumps(clean(body), ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            with open(INDEX, "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif path == "/api/meta":
            self._send(200, meta())
        elif path == "/api/boards":
            self._send(200, boards_db.get_boards())
        else:
            self._send(404, {"error": "Не найдено"})

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            data = self._json()
            if path == "/api/recommend":
                res = recommend(data)
                res["report"] = format_report(res)
                self._send(200, res)
            elif path == "/api/boards":
                boards_db.add_board(data)
                self._send(200, {"ok": True, "boards": boards_db.get_boards()})
            else:
                self._send(404, {"error": "Не найдено"})
        except sqlite3.IntegrityError:
            self._send(400, {"error": "Плата с таким названием уже есть в базе"})
        except (NocError, ValueError, TypeError, KeyError, json.JSONDecodeError) as e:
            self._send(400, {"error": str(e)})
        except Exception as e:  # непредвиденная ошибка
            self._send(500, {"error": f"Внутренняя ошибка: {e}"})

    def log_message(self, fmt, *args):
        pass


def main():
    ap = argparse.ArgumentParser(description="Веб-интерфейс подбора платы ПЛИС")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    boards_db.get_boards()  # создаёт БД при первом запуске
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    url = f"http://{a.host}:{a.port}"
    print(f"Сервер запущен: {url}  (остановка: Ctrl+C)")
    if not a.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановлено")


if __name__ == "__main__":
    main()
