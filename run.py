#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Запуск единого сервиса: генерация БД с ПДн + просмотр и сравнение исходной/замаскированной БД.

    python3 run.py                         # http://127.0.0.1:8080
    python3 run.py --host 0.0.0.0 --port 8080 --config connections.json
"""
import argparse, os, socket, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def main():
    from garda_stand import server
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1", help="адрес прослушивания (0.0.0.0 — доступ с других машин, без пароля и шифрования)")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--config", default=os.path.join(HERE, "connections.json"),
                    help="файл с готовыми подключениями (presets) — необязательно")
    a = ap.parse_args()
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind((a.host, a.port))
    except OSError:
        print(f"Порт {a.port} занят другой программой. Укажите другой: --port {a.port + 1}")
        sys.exit(1)
    finally:
        s.close()
    server.serve(a.host, a.port, a.config)


if __name__ == "__main__":
    main()
