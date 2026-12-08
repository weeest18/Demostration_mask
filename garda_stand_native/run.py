#!/usr/bin/env python3
"""Запускает оба сервиса: демо-приложение и универсальную проверку. Остановка: Ctrl+C."""
import argparse, os, socket, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("--host", default="127.0.0.1", help="адрес прослушивания (0.0.0.0 — доступ с других машин)")
ap.add_argument("--app-port", type=int, default=8080)
ap.add_argument("--checker-port", type=int, default=8090)
ap.add_argument("--no-sqlite", action="store_true", help="запретить проверку файлов SQLite")
ap.add_argument("--only", choices=["app", "checker"], help="запустить только один сервис")
a = ap.parse_args()

cmds = {
    "app": [sys.executable, os.path.join(HERE, "demo", "server.py"), "--host", a.host, "--port", str(a.app_port)],
    "checker": [sys.executable, os.path.join(HERE, "checker", "checker.py"), "--host", a.host, "--port", str(a.checker_port)]
               + ([] if a.no_sqlite else ["--allow-sqlite"]),
}
names = [a.only] if a.only else list(cmds)


def free(port):
    s = socket.socket()
    try:
        s.bind((a.host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


ports = {"app": a.app_port, "checker": a.checker_port}
busy = [(n, ports[n]) for n in names if not free(ports[n])]
if busy:
    for n, p in busy:
        print("Порт %d (%s) уже занят другой программой. Укажите другой: --%s-port %d" % (p, n, n, p + 5))
    sys.exit(1)
shown = "127.0.0.1" if a.host in ("0.0.0.0", "") else a.host
procs = {n: subprocess.Popen(cmds[n]) for n in names}
print()
if "app" in procs:
    print("  Демо-приложение:        http://%s:%d" % (shown, a.app_port))
if "checker" in procs:
    print("  Универсальная проверка: http://%s:%d" % (shown, a.checker_port))
print("  Остановка: Ctrl+C\n")
try:
    while True:
        for n, p in procs.items():
            if p.poll() is not None:
                print("Сервис %s остановился (код %s)." % (n, p.returncode))
                raise KeyboardInterrupt
        time.sleep(1)
except KeyboardInterrupt:
    pass
finally:
    for p in procs.values():
        if p.poll() is None:
            p.terminate()
    for p in procs.values():
        try:
            p.wait(5)
        except Exception:
            p.kill()
