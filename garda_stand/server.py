# -*- coding: utf-8 -*-
"""
Единый веб-сервис стенда маскирования ПДн:
  1) генерация БД с ПДн (PostgreSQL, Greenplum, Oracle, MS SQL, MySQL, ClickHouse);
  2) просмотр и сравнение исходной и замаскированной БД с подсветкой неизменённых значений;
  3) диагностика качества маскирования.

Встроенный HTTP-сервер (без фреймворков), интерфейс — static/index.html.
"""
import json, os, sys, threading, time, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import analysis, dialects, generator, model

HERE = os.path.dirname(os.path.abspath(__file__))
ROUTES = {}
CFG = {"presets": []}
TEXT_TYPE = ("char", "text", "string", "clob", "json")


class ApiError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


def api(name, method="GET"):
    def deco(fn):
        ROUTES[(method, name)] = fn
        return fn
    return deco


def short_error(ex):
    if isinstance(ex, ApiError):
        return ex.msg
    return (str(ex).strip().splitlines() or [type(ex).__name__])[0][:400]


# ------------------------------------------------------------ подключения
class Slot:
    """Подключение просмотра (a — исходная БД, b — замаскированная) с небольшим пулом соединений."""

    def __init__(self, key):
        self.key, self.params, self.idle, self.lock = key, None, [], threading.Lock()
        self.cache, self.version, self.label = {}, None, None

    def set(self, params):
        db = dialects.connect(params, "read")
        try:
            version = db.version()
            tables = db.tables()
        except Exception:
            db.close()
            raise
        with self.lock:
            for d in self.idle:
                d.close()
            self.idle = [db]
            self.params, self.version, self.cache = dict(params), version, {}
            self.label = params.get("label") or f"{dialects.DIALECTS[params['dialect']]['label']} · {params.get('host')}/{db.database}" + \
                (f" · {db.schema}" if db.schema not in (db.database, None) else "")
        return {"version": version, "tables": len(tables), "schema": db.schema}

    def info(self):
        if not self.params:
            return None
        p = {k: v for k, v in self.params.items() if k != "password"}
        return {**p, "label": self.label, "version": self.version}

    def acquire(self):
        if not self.params:
            raise ApiError(400, "Не задано подключение «%s»" % ("Исходная БД" if self.key == "a" else "Замаскированная БД"))
        with self.lock:
            if self.idle:
                return self.idle.pop()
        return dialects.connect(self.params, "read")

    def release(self, db, broken=False):
        if broken:
            db.close()
            return
        db.rollback()
        with self.lock:
            if len(self.idle) < 6:
                self.idle.append(db)
                return
        db.close()

    def run(self, fn):
        db = self.acquire()
        try:
            res = fn(db)
        except Exception:
            self.release(db, broken=True)
            raise
        self.release(db)
        return res

    def cached(self, key, ttl, fn):
        hit = self.cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        val = self.run(fn)
        self.cache[key] = (time.time(), val)
        return val


SLOTS = {"a": Slot("a"), "b": Slot("b")}


def tables_of(slot):
    return SLOTS[slot].cached("tables", 60, lambda db: db.tables())


def columns_of(slot, table):
    return SLOTS[slot].cached(("cols", table), 300, lambda db: db.columns(table))


def catalog():
    """Каталог ПДн: из исходной БД, иначе из замаскированной. Ключи — в нижнем регистре."""
    for k in ("a", "b"):
        if not SLOTS[k].params:
            continue
        try:
            cat = SLOTS[k].cached("pii", 120, lambda db: db.pii_catalog())
        except Exception:
            continue
        if cat:
            return {t.lower(): {c.lower(): v for c, v in cols.items()} for t, cols in cat.items()}
    return {}


def find_table(slot, name):
    for t in tables_of(slot):
        if t["name"].lower() == name.lower():
            return t["name"]
    return None


def table_pair(name):
    ta, tb = find_table("a", name), find_table("b", name)
    if not ta:
        raise ApiError(404, f"Таблицы «{name}» нет в исходной БД")
    return ta, tb


def col_pairs(ta, tb):
    """Общие колонки A и B: [{name, a, b, type, pii, detail, text}]."""
    ca = columns_of("a", ta)
    cb = {c["name"].lower(): c["name"] for c in columns_of("b", tb)} if tb else {}
    pii = catalog().get(ta.lower(), {})
    out = []
    for c in ca:
        low = c["name"].lower()
        p = pii.get(low)
        out.append({"name": c["name"], "a": c["name"], "b": cb.get(low), "type": c["type"], "comment": c["comment"],
                    "pii": p[0] if p else None, "detail": p[1] if p else "",
                    "text": any(x in c["type"] for x in TEXT_TYPE)})
    return out


def key_columns(ta, tb, cols):
    """Общие первичные ключи таблиц; id используется только при отсутствии PK."""
    pka = SLOTS["a"].cached(("pk", ta), 300, lambda db: db.primary_key(ta))
    pkb = SLOTS["b"].cached(("pk", tb), 300, lambda db: db.primary_key(tb)) if tb else []
    by_name = {c["name"].lower(): c for c in cols}
    if pka or pkb:
        if tb and (not pka or not pkb or {c.lower() for c in pka} != {c.lower() for c in pkb}):
            raise ApiError(400, "Первичные ключи исходной и замаскированной таблиц не совпадают")
        if not pka:
            raise ApiError(400, "В исходной таблице не найден первичный ключ")
        out = []
        for name in pka:
            col = by_name.get(name.lower())
            if not col or (tb and not col["b"]):
                raise ApiError(400, f"Колонка первичного ключа «{name}» отсутствует в обеих таблицах")
            out.append({"a": col["a"], "b": col["b"] if tb else None})
        return out

    col = by_name.get("id")
    if col and (not tb or col["b"]):
        return [{"a": col["a"], "b": col["b"] if tb else None}]
    raise ApiError(400, "Не найден общий первичный ключ (и нет общей колонки id)")


def parse_key_values(raw, keys, label="ключ"):
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            raise ApiError(400, f"Параметр {label} должен быть JSON-массивом значений")
    if not isinstance(raw, list) or len(raw) != len(keys):
        raise ApiError(400, f"Параметр {label} должен содержать {len(keys)} значений")
    return raw


def fetch_pair(ta, tb, cols, keys, values):
    """{значения ключа: (значения A, значения B | None)} для набора ключей."""
    ca = [c["a"] for c in cols]
    key_a = [k["a"] for k in keys]
    _, ra = SLOTS["a"].run(lambda db: db.by_keys(ta, ca, key_a, values))
    ia = [ca.index(name) for name in key_a]
    A = {tuple(dialects.to_text(r[i]) for i in ia): [dialects.to_text(v) for v in r] for r in ra}
    B = {}
    if tb and all(k["b"] for k in keys):
        cb = [c["b"] for c in cols if c["b"]]
        key_b = [k["b"] for k in keys]
        _, rb = SLOTS["b"].run(lambda db: db.by_keys(tb, cb, key_b, values))
        ib = [cb.index(name) for name in key_b]
        for r in rb:
            d = dict(zip(cb, r))
            row_key = tuple(dialects.to_text(r[i]) for i in ib)
            B[row_key] = [dialects.to_text(d[c["b"]]) if c["b"] else None for c in cols]
    return A, B


# --------------------------------------------------------------- параметры
def p_int(p, name, default=None, lo=None, hi=None):
    v = p.get(name)
    if v in (None, ""):
        if default is None:
            raise ApiError(400, f"Не указан параметр {name}")
        return default
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ApiError(400, f"Параметр {name} должен быть числом")
    if lo is not None:
        n = max(lo, n)
    if hi is not None:
        n = min(hi, n)
    return n


def conn_params(c):
    if not isinstance(c, dict) or c.get("dialect") not in dialects.DIALECTS:
        raise ApiError(400, "Выберите СУБД")
    keys = ("dialect", "host", "port", "user", "password", "database", "schema", "label")
    out = {k: (str(c[k]).strip() if k != "password" else str(c[k])) for k in keys if c.get(k) not in (None, "")}
    if not out.get("host"):
        raise ApiError(400, "Укажите хост")
    return out


def gen_opts(o):
    o = o or {}
    themes = model.themes_of(o)
    out = {"themes": themes, "base": bool(themes), "target_mb": float(o.get("target_mb") or 50),
           "wide_count": p_int(o, "wide_count", 0, 0, 500), "wide_cols_min": p_int(o, "wide_cols_min", 30, 15, 200),
           "wide_cols_max": p_int(o, "wide_cols_max", 40, 15, 200), "wide_rows": p_int(o, "wide_rows", 10000, 1, 2_000_000_000),
           "workers": p_int(o, "workers", min(8, os.cpu_count() or 4), 1, 32), "seed": p_int(o, "seed", 42),
           "pii_mode": "all" if o.get("pii_mode") == "all" else "three",
           "recreate": bool(o.get("recreate")), "create_db": bool(o.get("create_db")), "pk": bool(o.get("pk", True)),
           "fk": bool(o.get("fk")), "pg_objects": bool(o.get("pg_objects"))}
    if out["target_mb"] <= 0 or out["target_mb"] > 10_000_000:
        raise ApiError(400, "Объём данных должен быть от 0 до 10 000 000 МБ")
    if out["wide_cols_max"] < out["wide_cols_min"]:
        out["wide_cols_max"] = out["wide_cols_min"]
    if not out["base"] and not out["wide_count"]:
        raise ApiError(400, "Нечего генерировать: выберите тематику или задайте широкие таблицы")
    return out


# ================================ ГЕНЕРАЦИЯ ================================
@api("dialects")
def r_dialects(p):
    return dialects.available()


@api("themes")
def r_themes(p):
    return model.themes_info()


@api("presets")
def r_presets(p):
    return [{k: v for k, v in c.items() if k != "password"} | {"has_password": bool(c.get("password"))} for c in CFG["presets"]]


def preset_params(c):
    """Если пароль не передан, но есть пресет с тем же именем — берём пароль из пресета/переменной окружения."""
    name = c.get("preset")
    if name:
        for pr in CFG["presets"]:
            if pr.get("name") == name:
                merged = {**pr, **{k: v for k, v in c.items() if v not in (None, "")}}
                env = os.environ.get("DBPASSWORD_" + "".join(ch if ch.isalnum() else "_" for ch in name).upper())
                if env and not c.get("password"):
                    merged["password"] = env
                return merged
    return c


@api("test", "POST")
def r_test(p):
    c = conn_params(preset_params(p.get("conn") or {}))
    db = dialects.connect(c, "read", timeout_ms=15000)
    try:
        return {"ok": True, "version": db.version(), "schema": db.schema, "tables": len(db.tables())}
    finally:
        db.close()


@api("plan", "POST")
def r_plan(p):
    m = model.Model(gen_opts(p.get("opts")))
    return m.plan()


@api("generate", "POST")
def r_generate(p):
    c = conn_params(preset_params(p.get("conn") or {}))
    try:
        job = generator.start(c, gen_opts(p.get("opts")))
    except RuntimeError as ex:
        raise ApiError(409, str(ex))
    return job.info()


@api("job")
def r_job(p):
    j = generator.get(p.get("id", "")) if p.get("id") else generator.latest()
    return j.info() if j else None


@api("job/cancel", "POST")
def r_cancel(p):
    j = generator.get(p.get("id", ""))
    if not j:
        raise ApiError(404, "Задание не найдено")
    j.cancel()
    return j.info()


@api("job/use", "POST")
def r_job_use(p):
    """Использовать БД, созданную генератором, как исходную (или замаскированную) в просмотре."""
    j = generator.get(p.get("id", ""))
    if not j:
        raise ApiError(404, "Задание не найдено")
    slot = "b" if p.get("slot") == "b" else "a"
    return {"slot": slot, **SLOTS[slot].set(j.params), "info": SLOTS[slot].info()}


# ============================ ПРОСМОТР И СРАВНЕНИЕ ===========================
@api("viewer")
def r_viewer(p):
    return {k: s.info() for k, s in SLOTS.items()}


@api("viewer/set", "POST")
def r_viewer_set(p):
    slot = p.get("slot")
    if slot not in SLOTS:
        raise ApiError(400, "Неизвестное подключение")
    c = conn_params(preset_params(p.get("conn") or {}))
    return {"slot": slot, **SLOTS[slot].set(c), "info": SLOTS[slot].info()}


@api("tables")
def r_tables(p):
    ta = tables_of("a")
    tb = {t["name"].lower(): t for t in tables_of("b")} if SLOTS["b"].params else {}
    cat = catalog()
    out = []
    for t in ta:
        low = t["name"].lower()
        if low == "pii_catalog":
            continue
        b = tb.get(low)
        out.append({"name": t["name"], "comment": t["comment"], "rows_a": t["rows"], "rows_b": b["rows"] if b else None,
                    "in_b": bool(b), "pii": len(cat.get(low, {})),
                    "pii_cats": sorted({v[0] for v in cat.get(low, {}).values()})})
    return {"tables": out, "b": bool(SLOTS["b"].params)}


@api("grid")
def r_grid(p):
    ta, tb = table_pair(p.get("table", ""))
    cols = col_pairs(ta, tb)
    keys = key_columns(ta, tb, cols)
    cursor = None
    if p.get("cursor"):
        cursor = parse_key_values(p["cursor"], keys, "курсор")
    elif p.get("after") not in (None, ""):
        if len(keys) != 1:
            raise ApiError(400, "Для составного ключа передавайте параметр cursor")
        cursor = [p["after"]]
    limit = p_int(p, "limit", 50, 1, 500)
    key_a = [k["a"] for k in keys]
    _, key_rows = SLOTS["a"].run(lambda db: db.page(ta, key_a, key_a, cursor, limit))
    values = [tuple(row) for row in key_rows]
    A, B = fetch_pair(ta, tb, cols, keys, values) if values else ({}, {})
    rows = [{"key": [dialects.to_text(v) for v in value], "a": A[tuple(dialects.to_text(v) for v in value)],
             "b": B.get(tuple(dialects.to_text(v) for v in value))}
            for value in values if tuple(dialects.to_text(v) for v in value) in A]
    next_cursor = [dialects.to_text(v) for v in values[-1]] if len(values) == limit else None
    return {"table": ta, "in_b": bool(tb), "columns": cols, "key_columns": key_a, "rows": rows,
            "next": next_cursor, "cursor": cursor}


@api("record")
def r_record(p):
    ta, tb = table_pair(p.get("table", ""))
    cols = col_pairs(ta, tb)
    keys = key_columns(ta, tb, cols)
    raw_key = p.get("key")
    if raw_key is None and len(keys) == 1 and p.get("id") not in (None, ""):
        raw_key = [p["id"]]
    value = tuple(parse_key_values(raw_key, keys))
    A, B = fetch_pair(ta, tb, cols, keys, [value])
    row_key = tuple(dialects.to_text(v) for v in value)
    if row_key not in A:
        raise ApiError(404, "Запись не найдена в исходной БД")
    return {"table": ta, "key_columns": [k["a"] for k in keys], "key": list(row_key),
            "columns": cols, "a": A[row_key], "b": B.get(row_key), "in_b": bool(tb)}


@api("random")
def r_random(p):
    ta, tb = table_pair(p.get("table", ""))
    cols = col_pairs(ta, tb)
    keys = key_columns(ta, tb, cols)
    key_a = [k["a"] for k in keys]
    key_rows = SLOTS["a"].run(lambda db: db.sample_keys(ta, key_a, 1))
    if not key_rows:
        raise ApiError(404, "Таблица пуста")
    return {"key": [dialects.to_text(v) for v in key_rows[0]], "key_columns": key_a}


# ------------------------------------------------------- диагностика
REPORT = {"running": False, "progress": None, "result": None, "error": None}
REPORT_LOCK = threading.Lock()


def build_report(n, only_pii, tables):
    cat = catalog()
    if not SLOTS["b"].params:
        raise ApiError(400, "Подключите замаскированную БД")
    tb_all = {t["name"].lower(): t["name"] for t in tables_of("b")}
    names = [t["name"] for t in tables_of("a") if t["name"].lower() in tb_all and t["name"].lower() != "pii_catalog"]
    if tables:
        want = {x.lower() for x in tables}
        names = [t for t in names if t.lower() in want]
    if only_pii:
        names = [t for t in names if t.lower() in cat]
    rows, errors, summary, extra_checked = [], [], [], 0
    missing_tables = [t["name"] for t in tables_of("a") if t["name"].lower() not in tb_all and t["name"].lower() != "pii_catalog"]
    for k, ta in enumerate(names):
        REPORT["progress"] = {"done": k, "total": len(names), "table": ta}
        tb = tb_all[ta.lower()]
        try:
            cols = col_pairs(ta, tb)
            keys = key_columns(ta, tb, cols)
            key_names = {k["a"].lower() for k in keys}
            use = [c for c in cols if c["b"] and c["name"].lower() not in key_names and (c["pii"] or c["text"])]
            if not use:
                continue
            key_a = [k["a"] for k in keys]
            values = SLOTS["a"].run(lambda db: db.sample_keys(ta, key_a, n))
            if not values:
                continue
            key_cols = [next(c for c in cols if c["a"].lower() == name.lower()) for name in key_a]
            A, B = fetch_pair(ta, tb, key_cols + use, keys, values)
        except Exception as ex:
            errors.append({"table": ta, "error": short_error(ex)})
            continue
        lost = sum(1 for i in A if i not in B)
        tsum = {"table": ta, "sampled": len(A), "missing_rows": lost, "columns": []}
        for j, c in enumerate(use, start=len(keys)):
            pairs = [(A[i][j], B[i][j]) for i in A if i in B and A[i][j] is not None]
            extra = not c["pii"]
            res = analysis.analyze_col(ta, c["name"], c["pii"] or "вне каталога ПДн", pairs, extra, c["detail"])
            if extra:
                extra_checked += 1
                if not res["issues"]:
                    continue
            rows.append(res)
            if not extra:
                tsum["columns"].append({"column": c["name"], "category": c["pii"], "compared": res["compared"],
                                        "unchanged": res["compared"] - res["changed"]})
        if tsum["columns"] or lost:
            summary.append(tsum)
    return {"rows": rows, "summary": summary, "errors": errors, "n": n, "extra_checked": extra_checked,
            "missing_tables": missing_tables, "tables_checked": len(names), "finished": time.time(),
            "issue_info": {k: {"title": v[0], "advice": v[1]} for k, v in analysis.ISSUES.items()}}


@api("report", "POST")
def r_report(p):
    n = p_int(p, "n", 50, 5, 2000)
    only_pii = bool(p.get("only_pii"))
    tables = p.get("tables") or []
    with REPORT_LOCK:
        if REPORT["running"]:
            raise ApiError(409, "Проверка уже выполняется")
        REPORT.update(running=True, progress={"done": 0, "total": 0, "table": ""}, error=None)

    def work():
        try:
            REPORT["result"] = build_report(n, only_pii, tables)
        except Exception as ex:
            REPORT["error"] = short_error(ex)
            traceback.print_exc()
        finally:
            REPORT["running"] = False
    threading.Thread(target=work, daemon=True).start()
    return {"started": True}


@api("report/status")
def r_report_status(p):
    return {"running": REPORT["running"], "progress": REPORT["progress"], "error": REPORT["error"],
            "result": None if REPORT["running"] else REPORT["result"]}


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "GardaStand/2.0"

    def _send(self, status, body, ctype="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, data):
        self._send(status, json.dumps(data, ensure_ascii=False, default=str).encode("utf-8"))

    def _api(self, method, path, params):
        fn = ROUTES.get((method, path))
        if not fn:
            return self._json(404, {"error": "Неизвестный метод API"})
        try:
            return self._json(200, fn(params))
        except ApiError as e:
            return self._json(e.status, {"error": e.msg})
        except Exception as e:
            sys.stderr.write("ERR %s: %r\n" % (path, e))
            return self._json(502, {"error": short_error(e)})

    def do_GET(self):
        u = urlparse(self.path)
        if u.path.startswith("/api/"):
            return self._api("GET", u.path[5:], {k: v[0] for k, v in parse_qs(u.query).items()})
        if u.path == "/healthz":
            return self._send(200, b"ok", "text/plain; charset=utf-8")
        if u.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "static", "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        self._send(404, "Не найдено".encode("utf-8"), "text/plain; charset=utf-8")

    def do_POST(self):
        u = urlparse(self.path)
        if not u.path.startswith("/api/"):
            return self._send(404, b"", "text/plain")
        if self.headers.get("Origin") and urlparse(self.headers["Origin"]).netloc != self.headers.get("Host"):
            return self._json(403, {"error": "Запрос с чужого сайта отклонён"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            params = json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}
        except Exception:
            return self._json(400, {"error": "Некорректный JSON"})
        return self._api("POST", u.path[5:], params)

    def log_message(self, fmt, *args):
        if "/api/" not in (args[0] if args else ""):
            sys.stderr.write("%s\n" % (fmt % args))


def load_config(path):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            CFG.update(json.load(f))
        for slot, name in (CFG.get("viewer") or {}).items():
            pr = next((c for c in CFG["presets"] if c.get("name") == name), None)
            if pr and slot in SLOTS:
                try:
                    SLOTS[slot].set(conn_params(preset_params({"preset": name})))
                    print(f"Просмотр: {slot} = {name}")
                except Exception as ex:
                    print(f"Просмотр: не удалось подключить «{name}»: {short_error(ex)}", file=sys.stderr)


def serve(host="127.0.0.1", port=8080, config=None):
    load_config(config)
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    shown = "127.0.0.1" if host in ("0.0.0.0", "") else host
    print(f"Стенд маскирования ПДн: http://{shown}:{port}   (остановка: Ctrl+C)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for j in list(generator.JOBS.values()):
            j.cancel()
