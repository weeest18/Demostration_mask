#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Универсальный инструмент проверки маскирования для любых БД.
Подключите исходную (A) и проверяемую (B) базы, укажите или найдите ПДн, запустите проверку.

    python3 checker.py                    # http://127.0.0.1:8090
    python3 checker.py --allow-sqlite     # разрешить файлы SQLite (для проверки на локальных файлах)

Только чтение: инструмент выполняет лишь SELECT. Состояние хранится в памяти процесса по сессиям браузера.
"""
import argparse, csv, io, json, os, re, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import analysis, dialects, pii

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = {"allow_sqlite": os.environ.get("ALLOW_SQLITE", "0") == "1",
       "allowed_hosts": {h.strip().lower() for h in os.environ.get("CHECKER_ALLOWED_HOSTS", "").split(",") if h.strip()}}
SESS, LOCK = {}, threading.Lock()
TEXTY = re.compile(r"char|text|string|clob|json|xml", re.I)
SID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


class ApiError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


def session(sid):
    if not sid or not SID.match(sid):
        raise ApiError(400, "Не передан идентификатор сессии")
    with LOCK:
        now = time.time()
        for k in [k for k, v in SESS.items() if now - v["ts"] > 4 * 3600]:
            for r in ("a", "b"):
                if SESS[k][r]:
                    SESS[k][r].close()
            del SESS[k]
        st = SESS.setdefault(sid, {"a": None, "b": None, "pii": {}, "suggest": [], "key_override": {}, "cmp": None, "jobs": {}, "ts": now})
        st["ts"] = now
        return st


def need(st, role):
    if role not in ("a", "b"):
        raise ApiError(400, "Роль должна быть a или b")
    if not st[role]:
        raise ApiError(409, "База %s не подключена" % role.upper())
    return st[role]


# ------------------------------ сравнение таблиц ------------------------------
def tables_cmp(st, refresh=False):
    if st["cmp"] and not refresh:
        return st["cmp"]
    A, B = st["a"], st["b"]
    if A:
        A._cols = A._keys = None
    if B:
        B._cols = B._keys = None
    ca, cb = (A.all_columns() if A else {}), (B.all_columns() if B else {})
    la, lb = {t.lower(): t for t in ca}, {t.lower(): t for t in cb}
    out = []
    for tl in sorted(set(la) | set(lb)):
        ta, tb = la.get(tl), lb.get(tl)
        cola, colb = ca.get(ta, []), cb.get(tb, [])
        ma, mb = {c["name"].lower(): c for c in cola}, {c["name"].lower(): c for c in colb}
        both = bool(ta and tb)
        diff = {"missing_in_b": [c["name"] for c in cola if c["name"].lower() not in mb] if both else [],
                "missing_in_a": [c["name"] for c in colb if c["name"].lower() not in ma] if both else [],
                "type_diff": [[c["name"], c["type"], mb[c["name"].lower()]["type"]] for c in cola
                              if both and A.kind == B.kind and c["name"].lower() in mb and mb[c["name"].lower()]["type"] != c["type"]]}
        out.append({"name": ta or tb, "a": ta, "b": tb, "status": "both" if both else ("only_a" if ta else "only_b"),
                    "cols_a": cola, "cols_b": colb, "diff": diff})
    st["cmp"] = out
    return out


def resolve_key(st, tl, cols, native):
    names = st["key_override"].get(tl) or (native["cols"] if native else None)
    if not names:
        return None
    m = {c["name"].lower(): c["name"] for c in cols}
    r = [m.get(x.lower()) for x in names]
    return r if all(r) else None


def key_info(st, t):
    A, B = st["a"], st["b"]
    tl = t["name"].lower()
    if tl in st["key_override"]:
        return st["key_override"][tl], "manual"
    for db, tn in ((A, t["a"]), (B, t["b"])):
        if db and tn and db.keys().get(tn):
            return db.keys()[tn]["cols"], db.keys()[tn]["src"]
    return [], "none"


def catalog_map(st):
    out = {}
    for (tl, cl), it in st["pii"].items():
        out.setdefault(tl, {})[cl] = it
    return out


# ------------------------------------ задачи ------------------------------------
def start_job(st, fn, *args):
    jid = uuid.uuid4().hex[:12]
    job = {"id": jid, "state": "running", "done": 0, "total": 0, "current": "", "result": None, "error": None, "errors": []}
    st["jobs"][jid] = job

    def run():
        try:
            job["result"] = fn(st, job, *args)
            job["state"] = "done"
        except Exception as ex:
            job["state"], job["error"] = "error", str(ex)
        job["done"] = job["total"]
    threading.Thread(target=run, daemon=True).start()
    return jid


def run_analyze(st, job, sel, n, extra):
    A, B = st["a"], st["b"]
    cat = catalog_map(st)
    tabs = [t for t in tables_cmp(st) if t["status"] == "both" and (not sel or t["name"] in sel)]
    if not sel and not extra:
        tabs = [t for t in tabs if t["name"].lower() in cat]
    job["total"] = len(tabs)
    rows, skipped, errors, extra_checked, lost = [], [], [], 0, []
    for i, t in enumerate(tabs):
        job["done"], job["current"] = i, t["name"]
        tl = t["name"].lower()
        ma, mb = {c["name"].lower(): c for c in t["cols_a"]}, {c["name"].lower(): c for c in t["cols_b"]}
        pc = cat.get(tl, {})
        for cl, it in pc.items():
            if cl not in ma or cl not in mb:
                errors.append({"table": t["name"], "error": "колонка %s есть не в обеих базах" % it["column"]})
        pcols = [cl for cl in pc if cl in ma and cl in mb]
        xcols = [cl for cl in ma if extra and cl in mb and cl not in pc and TEXTY.search(ma[cl]["type"])]
        if not pcols and not xcols:
            continue
        ka = resolve_key(st, tl, t["cols_a"], A.keys().get(t["a"]) or (B.keys().get(t["b"])))
        kb = resolve_key(st, tl, t["cols_b"], A.keys().get(t["a"]) or (B.keys().get(t["b"])))
        if not ka or not kb:
            skipped.append({"table": t["name"], "reason": "нет ключа для сопоставления строк: укажите ключ на вкладке «Таблицы»"})
            continue
        xcols = [c for c in xcols if c not in [k.lower() for k in ka]]
        try:
            keys = A.sample_keys(t["a"], ka, [ma[k.lower()]["type"] for k in ka], n)
            ra = A.fetch(t["a"], ka, [ma[c]["name"] for c in pcols + xcols], keys)
            rb = B.fetch(t["b"], kb, [mb[c]["name"] for c in pcols + xcols], keys)
        except Exception as ex:
            errors.append({"table": t["name"], "error": str(ex).splitlines()[0][:200]})
            continue
        miss = [k for k in ra if k not in rb]
        if miss:
            lost.append({"table": t["name"], "sampled": len(ra), "missing": len(miss), "examples": [", ".join(map(str, k))[:60] if isinstance(k, tuple) else str(k)[:60] for k in miss[:3]]})
        for cl in pcols + xcols:
            isx = cl not in pc
            na, nb = ma[cl]["name"], mb[cl]["name"]
            pairs = [(row.get(na), rb[k].get(nb)) for k, row in ra.items() if k in rb and row.get(na) is not None]
            extra_checked += 1 if isx else 0
            res = analysis.analyze_col(t["a"], na, "вне каталога ПДн" if isx else pc[cl]["category"], pairs, isx)
            if not isx or res["issues"]:
                rows.append(res)
    return {"rows": rows, "skipped": skipped, "errors": errors, "n": n, "extra_checked": extra_checked, "tables": len(tabs), "lost": lost,
            "issue_info": {k: {"title": v[0], "advice": v[1]} for k, v in analysis.ISSUES.items()}}


def run_detect(st, job, role, sel, n):
    D = st[role]
    cols, keys = D.all_columns(), D.keys()
    tabs = [t for t in cols if not sel or t in sel]
    job["total"] = len(tabs)
    confirmed, out = set(st["pii"]), []
    for i, t in enumerate(tabs):
        job["done"], job["current"] = i, t
        use = [c for c in cols[t] if not dialects.BINARY.search(c["type"])][:60]
        if not use:
            continue
        names = [c["name"] for c in use]
        key = resolve_key(st, t.lower(), cols[t], keys.get(t))
        try:
            if key:
                kt = {c["name"]: c["type"] for c in cols[t]}
                data = list(D.fetch(t, key, names, D.sample_keys(t, key, [kt[k] for k in key], n)).values())
            else:
                _, rr = D.q(D.select_first(names, t, n=n))
                data = [dict(zip(names, r)) for r in rr]
        except Exception as ex:
            job["errors"].append({"table": t, "error": str(ex).splitlines()[0][:200]})
            continue
        for c in use:
            if (t.lower(), c["name"].lower()) in confirmed:
                continue
            vals = [str(r.get(c["name"])) for r in data if r.get(c["name"]) is not None and str(r.get(c["name"])).strip()]
            s = pii.suggest(c["name"], c["type"], vals[:n])
            if s:
                out.append({"table": t, "column": c["name"], "type": c["type"], **s, "samples": [analysis.clip(v, 60) for v in vals[:3]]})
    out.sort(key=lambda x: (-x["conf"], x["table"], x["column"]))
    st["suggest"] = out
    return {"count": len(out), "errors": job["errors"]}


# ------------------------------------- API -------------------------------------
ROUTES = {}


def route(method, path):
    def deco(fn):
        ROUTES[(method, path)] = fn
        return fn
    return deco


@route("GET", "dialects")
def r_dialects(st, p):
    return {"dialects": dialects.available(), "allow_sqlite": CFG["allow_sqlite"], "categories": analysis.CATEGORIES}


@route("GET", "status")
def r_status(st, p):
    return {r: ({"label": st[r].label, "kind": st[r].kind, "schema": st[r].schema} if st[r] else None) for r in ("a", "b")}


@route("POST", "connect")
def r_connect(st, p):
    role = p.get("role")
    if role not in ("a", "b"):
        raise ApiError(400, "Роль должна быть a или b")
    try:
        db = dialects.connect(p, CFG["allow_sqlite"], CFG["allowed_hosts"])
        db.q("SELECT 1" if db.kind != "oracle" else "SELECT 1 FROM dual")
        tabs = db.all_columns()
    except ApiError:
        raise
    except Exception as ex:
        raise ApiError(400, "Не удалось подключиться: " + (str(ex).strip().splitlines() or ["ошибка"])[0][:300])
    if st[role]:
        st[role].close()
    st[role], st["cmp"] = db, None
    return {"label": db.label, "schema": db.schema, "tables": len(tabs), "schemas": db.schemas() if db.kind != "sqlite" else ["main"]}


@route("POST", "disconnect")
def r_disconnect(st, p):
    role = p.get("role")
    if role in ("a", "b") and st[role]:
        st[role].close()
        st[role], st["cmp"] = None, None
    return {"ok": True}


@route("GET", "tables")
def r_tables(st, p):
    if not (st["a"] or st["b"]):
        raise ApiError(409, "Сначала подключите базу данных")
    cat = catalog_map(st)
    out = []
    for t in tables_cmp(st, p.get("refresh") == "1"):
        key, src = key_info(st, t)
        out.append({**t, "key": key, "key_src": src, "pii_columns": len(cat.get(t["name"].lower(), {}))})
    return {"tables": out, "a": r_status(st, p)["a"], "b": r_status(st, p)["b"]}


@route("GET", "preview")
def r_preview(st, p):
    role = p.get("role", "a")
    db = need(st, role)
    cols = db.all_columns()
    t = next((x for x in cols if x.lower() == (p.get("table") or "").lower()), None)
    if not t:
        raise ApiError(404, "Таблица не найдена в базе %s" % role.upper())
    names = [c["name"] for c in cols[t] if not dialects.BINARY.search(c["type"])][:40]
    key = resolve_key(st, t.lower(), cols[t], db.keys().get(t))
    _, rows = db.q(db.select_first(names, t, order=key, n=min(int(p.get("n") or 8), 30)))
    return {"columns": names, "rows": [[None if v is None else analysis.clip(v, 120) for v in r] for r in rows]}


@route("POST", "key")
def r_key(st, p):
    tl, cols = (p.get("table") or "").lower(), [c for c in (p.get("columns") or []) if c]
    if cols:
        st["key_override"][tl] = cols
    else:
        st["key_override"].pop(tl, None)
    return {"ok": True}


def pii_list(st):
    return sorted(st["pii"].values(), key=lambda x: (x["table"].lower(), x["column"].lower()))


@route("GET", "pii")
def r_pii(st, p):
    return {"pii": pii_list(st), "suggest": st["suggest"], "categories": analysis.CATEGORIES}


@route("POST", "pii/set")
def r_pii_set(st, p):
    for it in p.get("items") or []:
        k = (it["table"].lower(), it["column"].lower())
        if p.get("action") == "remove":
            st["pii"].pop(k, None)
        else:
            st["pii"][k] = {"table": it["table"], "column": it["column"], "category": pii.canon_category(it.get("category")), "source": it.get("source", "manual")}
            st["suggest"] = [s for s in st["suggest"] if (s["table"].lower(), s["column"].lower()) != k]
    return {"count": len(st["pii"])}


@route("POST", "pii/accept")
def r_pii_accept(st, p):
    thr, only = float(p.get("min_conf", 0)), {(i["table"].lower(), i["column"].lower()): i.get("category") for i in (p.get("items") or [])}
    n = 0
    for s in list(st["suggest"]):
        k = (s["table"].lower(), s["column"].lower())
        if (only and k in only) or (not only and s["conf"] >= thr):
            st["pii"][k] = {"table": s["table"], "column": s["column"], "category": only.get(k) or s["category"], "source": "auto"}
            st["suggest"].remove(s)
            n += 1
    return {"accepted": n, "count": len(st["pii"])}


@route("POST", "pii/reject")
def r_pii_reject(st, p):
    drop = {(i["table"].lower(), i["column"].lower()) for i in (p.get("items") or [])}
    st["suggest"] = [s for s in st["suggest"] if (s["table"].lower(), s["column"].lower()) not in drop] if drop else []
    return {"ok": True}


@route("POST", "pii/import")
def r_pii_import(st, p):
    try:
        items = pii.parse_catalog(p.get("text"))
    except Exception as ex:
        raise ApiError(400, "Не удалось разобрать файл: %s" % ex)
    for it in items:
        st["pii"][(it["table"].lower(), it["column"].lower())] = {**it, "source": "import"}
    known = {t["name"].lower() for t in tables_cmp(st)} if (st["a"] or st["b"]) else set()
    return {"imported": len(items), "unknown_tables": sorted({i["table"] for i in items if known and i["table"].lower() not in known})[:20]}


@route("GET", "pii/export")
def r_pii_export(st, p):
    items = pii_list(st)
    if p.get("format") == "json":
        return (json.dumps([{k: i[k] for k in ("table", "column", "category")} for i in items], ensure_ascii=False, indent=1).encode("utf-8"),
                "application/json", "pii_catalog.json")
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["table", "column", "category"])
    w.writerows([[i["table"], i["column"], i["category"]] for i in items])
    return ("\ufeff" + buf.getvalue()).encode("utf-8"), "text/csv; charset=utf-8", "pii_catalog.csv"


@route("POST", "detect")
def r_detect(st, p):
    role = p.get("role", "a")
    need(st, role)
    return {"job": start_job(st, run_detect, role, set(p.get("tables") or []), max(10, min(int(p.get("n") or 50), 300)))}


@route("POST", "analyze")
def r_analyze(st, p):
    need(st, "a"), need(st, "b")
    if not st["pii"] and not p.get("extra"):
        raise ApiError(400, "Каталог ПДн пуст: отметьте колонки с ПДн или включите поиск остаточных ПДн")
    return {"job": start_job(st, run_analyze, set(p.get("tables") or []), max(10, min(int(p.get("n") or 50), 500)), bool(p.get("extra")))}


@route("GET", "job")
def r_job(st, p):
    j = st["jobs"].get(p.get("id"))
    if not j:
        raise ApiError(404, "Задача не найдена")
    return {k: j[k] for k in ("id", "state", "done", "total", "current", "error", "result")}


# ------------------------------------- HTTP -------------------------------------
def jdefault(o):
    return float(o) if o.__class__.__name__ == "Decimal" else str(o)


class Handler(BaseHTTPRequestHandler):
    server_version = "Checker/1.0"

    def _send(self, status, body, ctype="application/json; charset=utf-8", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _api(self, method):
        u = urlparse(self.path)
        fn = ROUTES.get((method, u.path[5:]))
        if not fn:
            return self._json(404, {"error": "Неизвестный метод API"})
        params = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if method == "POST":
                ln = int(self.headers.get("Content-Length") or 0)
                if ln > 5_000_000:
                    raise ApiError(413, "Слишком большой запрос")
                params.update(json.loads(self.rfile.read(ln) or b"{}"))
            st = session(self.headers.get("X-Session") or params.get("sid"))
            res = fn(st, params)
            if isinstance(res, tuple):
                return self._send(200, res[0], res[1], {"Content-Disposition": 'attachment; filename="%s"' % res[2]})
            return self._json(200, res)
        except ApiError as e:
            return self._json(e.status, {"error": e.msg})
        except json.JSONDecodeError:
            return self._json(400, {"error": "Некорректный JSON"})
        except Exception as e:
            sys.stderr.write("ERR %s: %r\n" % (u.path, e))
            return self._json(500, {"error": (str(e).strip().splitlines() or ["ошибка"])[0][:300]})

    def do_GET(self):
        if self.path.startswith("/api/"):
            return self._api("GET")
        if self.path.split("?")[0] == "/healthz":
            return self._send(200, b"ok", "text/plain")
        if self.path.split("?")[0] == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if self.path.split("?")[0] in ("/", "/index.html"):
            with open(os.path.join(HERE, "static", "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        self._send(404, b"Not found", "text/plain")

    def do_POST(self):
        if self.path.startswith("/api/"):
            return self._api("POST")
        self._send(404, b"Not found", "text/plain")

    def _json(self, status, data):
        self._send(status, json.dumps(data, ensure_ascii=False, default=jdefault).encode("utf-8"))

    def log_message(self, fmt, *args):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--allow-sqlite", action="store_true")
    a = ap.parse_args()
    CFG["allow_sqlite"] = CFG["allow_sqlite"] or a.allow_sqlite
    print(f"Инструмент проверки: http://{a.host}:{a.port}  (SQLite: {'вкл' if CFG['allow_sqlite'] else 'выкл'})")
    try:
        srv = ThreadingHTTPServer((a.host, a.port), Handler)
    except OSError as ex:
        sys.exit(f"Не удалось занять {a.host}:{a.port} ({ex}). Порт занят другой программой: запустите с другим портом, например --port 8095.")
    srv.serve_forever()


if __name__ == "__main__":
    main()
