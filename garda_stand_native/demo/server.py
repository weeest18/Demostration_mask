#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Демо-стенд «АвтоПром ERP»: веб-интерфейс к базе auto (PostgreSQL) с переключением
между исходной и замаскированной БД.

    pip install -r requirements.txt
    python3 server.py --config connections.json        # http://127.0.0.1:8080

Все подключения только на чтение (default_transaction_read_only=on),
каждый запрос ограничен по времени (statement_timeout).
"""
import argparse, datetime, decimal, json, os, random, re, sys, threading, time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

try:
    import psycopg2, psycopg2.extras, psycopg2.errors
    from psycopg2 import sql
except ImportError:  # сообщение покажем в интерфейсе
    psycopg2 = None
    sql = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from garda_stand_native.demo import db_access, repository, theme_registry

CFG = {"connections": [], "app": {}}


def configure_theme_config(payload):
    pairs = db_access.load_theme_connections(payload)
    db_access.configure_theme_connections(pairs)
    return pairs
POOL, POOL_LOCK = {}, threading.Lock()
CACHE, CACHE_LOCK = {}, threading.Lock()
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ROUTES = {}


class ApiError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


def api(name):
    def deco(fn):
        ROUTES[name] = fn
        return fn
    return deco


# ------------------------------- подключения --------------------------------
def conn_cfg(key):
    for c in CFG["connections"]:
        if c["key"] == key:
            return c
    raise ApiError(404, f"Неизвестное подключение: {key}")


def schema_of(key):
    s = conn_cfg(key).get("schema", "auto")
    if not IDENT.match(s):
        raise ApiError(500, "Некорректное имя схемы в connections.json")
    return s


def connect(key):
    if psycopg2 is None:
        raise ApiError(500, "Не установлен драйвер: pip install psycopg2-binary")
    c = conn_cfg(key)
    pwd = os.environ.get("PGPASSWORD_" + key.upper(), c.get("password", ""))
    opts = ("-c default_transaction_read_only=on -c statement_timeout=%d -c search_path=%s,public"
            % (int(c.get("timeout_ms", 20000)), schema_of(key)))
    con = psycopg2.connect(host=c.get("host", "localhost"), port=c.get("port", 5432), dbname=c["dbname"],
                           user=c.get("user", "postgres"), password=pwd, connect_timeout=5, options=opts,
                           application_name="autoprom-demo")
    con.autocommit = True
    return con


@contextmanager
def connection(key):
    con = None
    with POOL_LOCK:
        idle = POOL.setdefault(key, [])
        while idle:
            cand = idle.pop()
            if not cand.closed:
                con = cand
                break
    if con is None:
        con = connect(key)
    try:
        yield con
    finally:
        if not con.closed:
            with POOL_LOCK:
                if len(POOL[key]) < 8:
                    POOL[key].append(con)
                    con = None
            if con is not None:
                con.close()


def q(key, text, params=None):
    with connection(key) as con:
        with con.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(text, params)
            return [dict(r) for r in cur.fetchall()] if cur.description else []


def cached(key, ttl, fn):
    now = time.time()
    with CACHE_LOCK:
        hit = CACHE.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    val = fn()
    with CACHE_LOCK:
        CACHE[key] = (now, val)
    return val


def short_error(ex):
    name = type(ex).__name__
    if name == "QueryCanceled":
        return "Запрос выполнялся слишком долго. Создайте индексы: app_indexes.sql"
    if name == "UndefinedTable":
        return "Таблица отсутствует в этой базе"
    if name == "UndefinedColumn":
        return "В этой базе нет ожидаемой колонки"
    if isinstance(ex, ApiError):
        return ex.msg
    if "timeout" in name.lower() or "QueryCanceled" in name:
        return "Превышено время ожидания ответа базы данных"
    if "OperationalError" in name or "InterfaceError" in name:
        return "Не удалось подключиться к базе данных"
    return "Ошибка чтения данных из базы"


# ------------------------------- метаданные ---------------------------------
def ident(name):
    if not IDENT.match(name):
        raise ApiError(400, "Некорректное имя объекта")
    return sql.Identifier(name)


def cols_sql(cols):
    return sql.SQL(", ").join(ident(c) for c in cols)


def tables(key):
    def load():
        return q(key, """SELECT c.relname AS name, c.reltuples::bigint AS rows,
                                obj_description(c.oid, 'pg_class') AS comment
                           FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                          WHERE n.nspname = %s AND c.relkind IN ('r', 'p') ORDER BY c.relname""", (schema_of(key),))
    return cached(("tables", key), 60, load)


def check_table(key, name):
    if name not in {t["name"] for t in tables(key)}:
        raise ApiError(404, f"Таблицы «{name}» нет в базе «{conn_cfg(key)['label']}»")
    return name


def columns(key, table):
    def load():
        rows = q(key, """SELECT column_name, data_type FROM information_schema.columns
                          WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position""",
                 (schema_of(key), table))
        return [{"name": r["column_name"], "type": r["data_type"]} for r in rows]
    return cached(("cols", key, table), 300, load)


def pii_catalog():
    with CACHE_LOCK:
        hit = CACHE.get(("pii",))
    if hit:
        return hit
    order = [c["key"] for c in CFG["connections"] if c.get("kind") == "original"] + [c["key"] for c in CFG["connections"]]
    for k in dict.fromkeys(order):
        try:
            rows = q(k, "SELECT table_name, column_name, pii_category FROM pii_catalog")
        except Exception:
            continue
        if rows:
            out = {}
            for r in rows:
                out.setdefault(r["table_name"], {})[r["column_name"]] = r["pii_category"]
            with CACHE_LOCK:
                CACHE[("pii",)] = out
            return out
    return {}


def col_meta(key, table, only=None):
    pii = pii_catalog().get(table, {})
    return [{**c, "pii": pii.get(c["name"])} for c in columns(key, table) if not only or c["name"] in only]


# ------------------------------- параметры ----------------------------------
def p_db(p, name="db"):
    k = p.get(name)
    if not k:
        raise ApiError(400, f"Не указан параметр {name}")
    conn_cfg(k)
    return k


def p_int(p, name, default=None, lo=None, hi=None):
    v = p.get(name)
    if v in (None, ""):
        if default is None:
            raise ApiError(400, f"Не указан параметр {name}")
        return default
    try:
        n = int(v)
    except ValueError:
        raise ApiError(400, f"Параметр {name} должен быть числом")
    if lo is not None:
        n = max(lo, n)
    if hi is not None:
        n = min(hi, n)
    return n


# ---------------------------- описание разделов -----------------------------
# related: (заголовок, таблица, колонка связи, колонка главной записи, лимит, (сортировка, направление))
ENT = {
    "customer": dict(table="customers", prefix="last_name",
                     list=["id", "last_name", "first_name", "middle_name", "birth_date", "phone", "email", "city"],
                     related=[("Паспорта", "customer_passports", "customer_id", "id", 3, ("id", "DESC")),
                              ("Водительские удостоверения", "customer_driver_licenses", "customer_id", "id", 3, ("id", "DESC")),
                              ("Адреса", "customer_addresses", "customer_id", "id", 5, ("id", "DESC")),
                              ("Контакты", "customer_contacts", "customer_id", "id", 5, ("id", "DESC")),
                              ("Банковские карты", "customer_bank_cards", "customer_id", "id", 3, ("id", "DESC")),
                              ("Согласия на обработку ПДн", "customer_consents", "customer_id", "id", 5, ("id", "DESC")),
                              ("Сканы документов", "customer_document_scans", "customer_id", "id", 3, ("id", "DESC")),
                              ("Договоры купли-продажи", "sales_contracts", "customer_id", "id", 5, ("id", "DESC")),
                              ("Заказ-наряды", "service_orders", "customer_id", "id", 5, ("id", "DESC")),
                              ("Обращения в поддержку", "support_tickets", "customer_id", "id", 5, ("id", "DESC")),
                              ("Звонки в колл-центр", "call_center_calls", "customer_id", "id", 3, ("id", "DESC")),
                              ("Регистрации автомобилей", "vehicle_registrations", "customer_id", "id", 5, ("id", "DESC")),
                              ("Мобильное приложение", "mobile_app_users", "customer_id", "id", 2, ("id", "DESC"))]),
    "employee": dict(table="employees", prefix="last_name",
                     list=["id", "last_name", "first_name", "middle_name", "birth_date", "phone", "email", "department_id", "status"],
                     related=[("Паспорт", "employee_passports", "employee_id", "id", 2, ("id", "DESC")),
                              ("Банковские реквизиты", "employee_bank_accounts", "employee_id", "id", 3, ("id", "DESC")),
                              ("Медосмотры", "employee_medical_checks", "employee_id", "id", 4, ("id", "DESC")),
                              ("Больничные листы", "employee_sick_leaves", "employee_id", "id", 4, ("id", "DESC")),
                              ("Расчётные листки", "employee_payroll", "employee_id", "id", 6, ("id", "DESC")),
                              ("Семья", "employee_family", "employee_id", "id", 4, ("id", "DESC")),
                              ("Отпуска", "employee_vacations", "employee_id", "id", 4, ("id", "DESC")),
                              ("Биометрия", "employee_biometrics", "employee_id", "id", 2, ("id", "DESC")),
                              ("Учётная запись ИТ", "it_users", "employee_id", "id", 2, ("id", "DESC"))]),
    "vehicle": dict(table="vehicles", prefix=None, vin=True,
                    list=["id", "vin", "model_id", "trim_id", "color_id", "production_year", "status"],
                    related=[("Регистрация в ГИБДД", "vehicle_registrations", "vehicle_id", "id", 3, ("id", "DESC")),
                             ("Страховые полисы", "insurance_policies", "vehicle_id", "id", 3, ("id", "DESC")),
                             ("Гарантийные обращения", "warranty_claims", "vehicle_id", "id", 3, ("id", "DESC")),
                             ("Заказ-наряды", "service_orders", "vehicle_id", "id", 5, ("id", "DESC")),
                             ("Телематика (последние события)", "telematics_events", "vin", "vin", 8, ("ts", "DESC"))]),
    "ticket": dict(table="support_tickets", prefix=None,
                   list=["id", "customer_id", "created_at", "channel", "contact_email", "contact_phone", "subject", "status"],
                   related=[("Переписка", "ticket_messages", "ticket_id", "id", 30, ("id", "ASC"))]),
}
DICT_TABLES = ["countries", "regions", "currencies", "payment_methods", "order_statuses", "service_types",
               "ticket_categories", "defect_types", "part_categories", "engine_types", "colors", "departments",
               "positions", "vehicle_models", "shift_types", "document_types", "consent_types",
               "insurance_companies", "leave_types", "training_courses", "dtc_codes", "plants", "vehicle_trims"]
CALLABLE = {  # имя -> (тип аргумента, SQL)
    "fn_customer_profile": ("bigint", "SELECT * FROM fn_customer_profile(%s)"),
    "fn_search_customers": ("text", "SELECT * FROM fn_search_customers(%s)"),
    "fn_customer_total_spent": ("bigint", "SELECT fn_customer_total_spent(%s) AS result"),
    "fn_vehicle_service_cost": ("bigint", "SELECT fn_vehicle_service_cost(%s) AS result"),
    "fn_next_service_date": ("bigint", "SELECT fn_next_service_date(%s) AS result"),
    "fn_vin_to_model": ("text", "SELECT fn_vin_to_model(%s) AS result"),
    "fn_validate_inn12": ("text", "SELECT fn_validate_inn12(%s) AS result"),
    "fn_validate_snils": ("text", "SELECT fn_validate_snils(%s) AS result"),
    "fn_validate_card_luhn": ("text", "SELECT fn_validate_card_luhn(%s) AS result"),
    "fn_validate_vin": ("text", "SELECT fn_validate_vin(%s) AS result"),
}


def entity(name):
    if name not in ENT:
        raise ApiError(400, "Неизвестный раздел")
    return ENT[name]


def _theme_key(p):
    key = p.get("theme")
    if not key:
        raise ApiError(400, "Не указана тема")
    try:
        theme_registry.get_theme(key)
    except KeyError:
        raise ApiError(400, "Неизвестная тема") from None
    return key


def _theme_side(p):
    side = p.get("side")
    if side not in ("original", "masked"):
        raise ApiError(400, "Сторона должна быть original или masked")
    return side


def _api_key(p, name="key", optional=False):
    raw = p.get(name)
    if raw in (None, "") and optional:
        return None
    if raw in (None, ""):
        raise ApiError(400, f"Не указан параметр {name}")
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        value = raw
    if isinstance(value, dict) or value is None:
        raise ApiError(400, f"Некорректный параметр {name}")
    return tuple(value) if isinstance(value, list) else value


def _api_cursor(p):
    if p.get("after") in (None, ""):
        return None
    value = _api_key(p, "after")
    return value if isinstance(value, tuple) else (value,)


def _api_limit(p, default, maximum):
    raw = p.get("limit")
    if raw in (None, ""):
        return default
    try:
        limit = int(raw)
    except (TypeError, ValueError):
        raise ApiError(400, "Параметр limit должен быть числом") from None
    if not 1 <= limit <= maximum:
        raise ApiError(400, f"Параметр limit должен быть от 1 до {maximum}")
    return limit


def _safe_database_error(error):
    name = type(error).__name__.lower()
    if "missing secret environment variable" in str(error).lower():
        return 503, "Не настроен секрет подключения к базе данных"
    if "timeout" in name or name == "querycanceled":
        return 504, "Превышено время ожидания ответа базы данных"
    if "operationalerror" in name or "interfaceerror" in name or "connection" in name:
        return 502, "Не удалось подключиться к базе данных"
    return 500, "Ошибка чтения данных из базы"


def _repository_call(fn):
    try:
        return fn()
    except repository.MissingTable:
        raise ApiError(404, "Таблица не найдена в выбранной базе") from None
    except (KeyError, ValueError) as error:
        raise ApiError(400, str(error)) from None
    except Exception as error:
        status, message = _safe_database_error(error)
        raise ApiError(status, message) from None


# ---------------------------------- API -------------------------------------
@api("themes")
def r_themes(p):
    return [{"key": theme.key, "label": theme.label, "description": theme.description}
            for theme in theme_registry.list_themes()]


@api("overview")
def r_overview(p):
    theme, side = _theme_key(p), _theme_side(p)
    section = p.get("section") or None
    return _repository_call(lambda: repository.get_theme_overview(theme, side, section))


@api("relationships")
def r_relationships(p):
    theme = theme_registry.get_theme(_theme_key(p))
    table = p.get("table")
    relations = theme.relationships
    if table:
        if table not in theme.table_names:
            raise ApiError(400, "Неизвестная таблица")
        relations = tuple(item for item in relations if item.source_table == table or item.target_table == table)
    return [{"key": item.key, "label": item.label, "source_table": item.source_table,
             "source_columns": list(item.source_columns), "target_table": item.target_table,
             "target_columns": list(item.target_columns), "cardinality": item.cardinality,
             "optional": item.optional, "directions": list(item.directions)} for item in relations]


@api("connections")
def r_connections(p):
    if not p.get("theme"):
        return [{k: c.get(k) for k in ("key", "label", "kind", "description", "dbname", "host")} for c in CFG["connections"]]

    theme_key = _theme_key(p)
    pair = db_access.get_theme_connections(theme_key)
    results = []
    for side in ("original", "masked"):
        config = getattr(pair, side)
        db = None
        try:
            db = db_access.open_connection(theme_key, side)
            db.q("SELECT 1")
            results.append({"side": side, "dialect": config.dialect, "ok": True, "error": None})
        except Exception as error:
            status, message = _safe_database_error(error)
            results.append({"side": side, "dialect": config.dialect, "ok": False, "error": message, "status": status})
        finally:
            if db is not None:
                db.close()
    return {"theme": theme_key, "label": pair.label, "connections": results}


@api("ping")
def r_ping(p):
    db = p_db(p)
    try:
        r = q(db, "SELECT version() AS version, current_database() AS db, pg_database_size(current_database()) AS size")[0]
    except Exception as ex:
        return {"ok": False, "error": short_error(ex)}
    return {"ok": True, "db": r["db"], "size": r["size"], "version": " ".join(str(r["version"]).split()[:2])}


@api("pii")
def r_pii(p):
    return pii_catalog()


@api("dicts")
def r_dicts(p):
    db = p_db(p)

    def load():
        out = {}
        for t in DICT_TABLES:
            try:
                out[t] = {str(r["id"]): r["name"] for r in q(db, sql.SQL("SELECT id, name FROM {t}").format(t=ident(t)))}
            except Exception:
                out[t] = {}
        return out
    return cached(("dicts", db), 120, load)


@api("dashboard")
def r_dashboard(p):
    db = p_db(p)
    rows = {t["name"]: t["rows"] for t in tables(db)}
    cards = [(t, rows.get(t)) for t in ("customers", "employees", "vehicles", "sales_contracts", "service_orders",
                                         "support_tickets", "telematics_events")]
    out = {"cards": [{"table": t, "rows": n} for t, n in cards], "tables": len(rows)}
    for key, stmt in (("tickets", "SELECT id, created_at, channel, contact_email, contact_phone, subject, status "
                                  "FROM support_tickets ORDER BY id DESC LIMIT 6"),
                      ("orders", "SELECT id, opened_at, vehicle_id, customer_id, contact_phone, total_cost, comment "
                                 "FROM service_orders ORDER BY id DESC LIMIT 6")):
        try:
            out[key] = q(db, stmt)
        except Exception as ex:
            out[key], out[key + "_error"] = [], short_error(ex)
    return out


@api("tables")
def r_tables(p):
    if p.get("theme"):
        theme, side = _theme_key(p), _theme_side(p)
        return _repository_call(lambda: repository.list_tables(theme, side))
    db = p_db(p)
    pii = pii_catalog()
    return [{"name": t["name"], "rows": t["rows"] if (t["rows"] or 0) >= 0 else None, "comment": t["comment"],
             "pii_columns": len(pii.get(t["name"], {}))} for t in tables(db)]


@api("table")
def r_table(p):
    db = p_db(p)
    t = check_table(db, p.get("name", ""))
    limit = p_int(p, "limit", 25, 1, 200)
    after = p_int(p, "id", 0) - 1 if p.get("id") else p_int(p, "after", 0)
    rows = q(db, sql.SQL("SELECT * FROM {t} WHERE id > %s ORDER BY id LIMIT %s").format(t=ident(t)), (after, limit))
    return {"columns": col_meta(db, t), "rows": rows, "next": rows[-1]["id"] if len(rows) == limit else None}


@api("row")
def r_row(p):
    db = p_db(p)
    t = check_table(db, p.get("name", ""))
    rows = q(db, sql.SQL("SELECT * FROM {t} WHERE id = %s").format(t=ident(t)), (p_int(p, "id"),))
    return {"columns": col_meta(db, t), "row": rows[0] if rows else None}


@api("random-id")
def r_random_id(p):
    db = p_db(p)
    t = check_table(db, p.get("name", ""))
    mx = q(db, sql.SQL("SELECT max(id) AS m FROM {t}").format(t=ident(t)))[0]["m"]
    if not mx:
        raise ApiError(404, "Таблица пуста")
    rows = q(db, sql.SQL("SELECT id FROM {t} WHERE id >= %s ORDER BY id LIMIT 1").format(t=ident(t)),
             (random.randint(1, mx),))
    return {"id": rows[0]["id"]}


@api("entities")
def r_entities(p):
    if p.get("theme"):
        theme = _theme_key(p)
        definitions = _repository_call(lambda: theme_registry.list_entities(theme))
        return [{"key": item.key, "label": item.label, "table_name": item.table_name,
                 "group_key": item.group_key, "group_label": item.group_label,
                 "list_columns": list(item.list_columns), "search_fields": list(item.search_fields)}
                for item in definitions]
    db = p_db(p)
    e = entity(p.get("type"))
    after, limit, text = p_int(p, "after", 0), p_int(p, "limit", 25, 1, 100), (p.get("q") or "").strip()
    where, params = [], []
    if text:
        if text.isdigit():
            where.append("id = %s")
            params.append(int(text))
        elif e.get("vin") and re.fullmatch(r"[A-Za-z0-9]{17}", text):
            where.append("vin = %s")
            params.append(text.upper())
        elif e.get("prefix"):
            c = e["prefix"]
            where.append("(%s LIKE %%s OR %s LIKE %%s)" % (c, c))
            params += [text[:1].upper() + text[1:].lower() + "%", text.upper() + "%"]
        else:
            raise ApiError(400, "В этом разделе поиск работает по номеру записи")
    where.append("id > %s")
    params.append(after)
    stmt = sql.SQL("SELECT {c} FROM {t} WHERE " + " AND ".join(where).replace("%%s", "%s") + " ORDER BY id LIMIT %s").format(
        c=cols_sql(e["list"]), t=ident(e["table"]))
    rows = q(db, stmt, params + [limit])
    return {"table": e["table"], "columns": col_meta(db, e["table"], set(e["list"])), "rows": rows,
            "next": rows[-1]["id"] if len(rows) == limit else None}


@api("entity")
def r_entity(p):
    db = p_db(p)
    e = entity(p.get("type"))
    rows = q(db, sql.SQL("SELECT * FROM {t} WHERE id = %s").format(t=ident(e["table"])), (p_int(p, "id"),))
    if not rows:
        raise ApiError(404, "Запись не найдена в этой базе")
    main, sections = rows[0], []
    for title, tbl, fk, src, limit, (ocol, odir) in e["related"]:
        sec = {"title": title, "table": tbl, "rows": [], "error": None}
        try:
            stmt = sql.SQL("SELECT * FROM {t} WHERE {f} = %s ORDER BY {o} " + ("DESC" if odir == "DESC" else "ASC")
                           + " LIMIT %s").format(t=ident(tbl), f=ident(fk), o=ident(ocol))
            sec["rows"] = q(db, stmt, (main.get(src), limit))
        except Exception as ex:
            sec["error"] = short_error(ex)
        sections.append(sec)
    return {"table": e["table"], "columns": col_meta(db, e["table"]), "row": main, "sections": sections}


@api("entity-rows")
def r_entity_rows(p):
    theme, side = _theme_key(p), _theme_side(p)
    entity_key = p.get("entity")
    if not entity_key:
        raise ApiError(400, "Не указана сущность")
    limit = _api_limit(p, 25, 100)
    after = _api_cursor(p)
    query = (p.get("q") or "").strip()
    return _repository_call(lambda: repository.list_entity_rows(theme, side, entity_key, query, after, limit))


@api("entity-record")
def r_entity_record(p):
    theme, side = _theme_key(p), _theme_side(p)
    entity_key = p.get("entity")
    if not entity_key:
        raise ApiError(400, "Не указана сущность")
    key = _api_key(p)
    record = _repository_call(lambda: repository.get_entity_record(theme, side, entity_key, key))
    if record is None:
        raise ApiError(404, "Запись не найдена в выбранной базе")
    return record


@api("related")
def r_related(p):
    theme, side = _theme_key(p), _theme_side(p)
    relationship_key = p.get("relationship")
    direction = p.get("direction", "source-to-target")
    if not relationship_key:
        raise ApiError(400, "Не указано отношение")
    key = _api_key(p)
    limit = _api_limit(p, 25, 200)
    after = _api_cursor(p)
    return _repository_call(lambda: repository.list_related(theme, side, relationship_key, direction, key, after, limit))


@api("table-page")
def r_table_page(p):
    theme, side = _theme_key(p), _theme_side(p)
    table = p.get("table")
    if not table:
        raise ApiError(400, "Не указана таблица")
    limit = _api_limit(p, 25, 200)
    after = _api_cursor(p)
    return _repository_call(lambda: repository.get_table_page(theme, side, table, after, limit))


@api("table-record")
def r_table_record(p):
    theme, side = _theme_key(p), _theme_side(p)
    table = p.get("table")
    if not table:
        raise ApiError(400, "Не указана таблица")
    key = _api_key(p)
    record = _repository_call(lambda: repository.get_table_record(theme, side, table, key))
    if record is None:
        raise ApiError(404, "Запись не найдена в выбранной базе")
    return record


@api("pii-samples")
def r_pii_samples(p):
    db = p_db(p)
    limit = p_int(p, "limit", 3, 1, 10)
    out = {}
    for t, cols in sorted(pii_catalog().items()):
        try:
            have = {c["name"] for c in columns(db, t)}
            use = [c for c in cols if c in have]
            if use:
                out[t] = q(db, sql.SQL("SELECT id, {c} FROM {t} ORDER BY id LIMIT %s").format(c=cols_sql(use), t=ident(t)), (limit,))
        except Exception as ex:
            out[t] = {"error": short_error(ex)}
    return out


@api("compare")
def r_compare(p):
    if p.get("theme"):
        theme = _theme_key(p)
        entity_or_table = p.get("entity") or p.get("table")
        if not entity_or_table:
            raise ApiError(400, "Не указана сущность или таблица")
        key = _api_key(p)
        return _repository_call(lambda: repository.compare_record(theme, entity_or_table, key))

    a, b = p_db(p, "a"), p_db(p, "b")
    t, i = p.get("table", ""), p_int(p, "id")
    check_table(a, t)
    out = {"table": t, "id": i, "columns": col_meta(a, t)}
    for side, k in (("a", a), ("b", b)):
        try:
            rows = q(k, sql.SQL("SELECT * FROM {t} WHERE id = %s").format(t=ident(t)), (i,))
            out[side], out[side + "_error"] = (rows[0] if rows else None), (None if rows else "Запись не найдена")
        except Exception as ex:
            out[side], out[side + "_error"] = None, short_error(ex)
    return out


def _norm(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str) if isinstance(v, (dict, list)) else str(v)


def _clip(v, n=160):
    s = _norm(v) if v is not None else None
    return s if s is None or len(s) <= n else s[:n] + "…"


# ------------------------- диагностика маскирования -------------------------
TEXT_TYPES = {"text", "character varying", "character", "varchar", "char"}
TOK = {  # шаблоны ПДн для поиска внутри текста
    "телефон": re.compile(r"\+7 \(\d{3}\) \d{3}-\d{2}-\d{2}"),
    "e-mail": re.compile(r"[\w.\-]+@[\w\-]+\.[a-z]{2,}"),
    "паспорт": re.compile(r"\b\d{2} \d{2} \d{6}\b"),
    "СНИЛС": re.compile(r"\b\d{3}-\d{3}-\d{3} \d{2}\b"),
    "номер карты": re.compile(r"\b\d{16}\b"),
    "ИНН": re.compile(r"\b\d{12}\b"),
    "VIN": re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b"),
    "ФИО": re.compile(r"\b[А-ЯЁ][а-яё]+ [А-ЯЁ][а-яё]+ [А-ЯЁ][а-яё]*(?:ович|евич|овна|евна|ична)\b"),
}


def v_inn(s):
    d = [int(c) for c in re.sub(r"\D", "", s)]
    if len(d) == 12:
        c = lambda w: sum(x * y for x, y in zip(w, d)) % 11 % 10
        return c((7, 2, 4, 10, 3, 5, 9, 4, 6, 8)) == d[10] and c((3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8)) == d[11]
    if len(d) == 10:
        return sum(x * y for x, y in zip((2, 4, 10, 3, 5, 9, 4, 6, 8), d)) % 11 % 10 == d[9]
    return False


def v_snils(s):
    d = re.sub(r"\D", "", s)
    if len(d) != 11:
        return False
    t = sum((9 - i) * int(d[i]) for i in range(9))
    c = t if t < 100 else (0 if t in (100, 101) else t % 101)
    return (0 if c == 100 else c) == int(d[9:])


def v_luhn(s):
    d = re.sub(r"\D", "", s)
    if len(d) < 13:
        return False
    t = 0
    for i, ch in enumerate(reversed(d)):
        n = int(ch) * (2 if i % 2 else 1)
        t += n - 9 if n > 9 else n
    return t % 10 == 0


_VT = dict(zip("ABCDEFGHJKLMNPRSTUVWXYZ", [1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5, 7, 9, 2, 3, 4, 5, 6, 7, 8, 9]))


def v_vin(s):
    s = s.upper()
    if not re.fullmatch(r"[A-HJ-NPR-Z0-9]{17}", s):
        return False
    w = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)
    c = sum((int(ch) if ch.isdigit() else _VT[ch]) * x for ch, x in zip(s, w)) % 11
    return s[8] == ("X" if c == 10 else str(c))


def validator_for(col):
    if re.search(r"(^|_)inn$", col):
        return v_inn
    if col == "snils":
        return v_snils
    if re.search(r"(card_no|payment_card)$", col):
        return v_luhn
    return v_vin if col == "vin" else None


FORMAT_CATS = {"Телефон", "ИНН физлица", "СНИЛС", "Паспорт (серия)", "Паспорт (номер)", "Паспорт (код подразделения)",
               "Водительское удостоверение", "Номер банковской карты", "Номер банковского счёта", "Срок действия карты",
               "Госномер ТС", "VIN", "IMEI устройства", "Номер СТС", "Номер ПТС", "Номер больничного листа",
               "Номер пропуска", "Хэш пароля", "Биометрия (шаблон)"}
ALGO = {
    "ФИО": "замена по словарям имён с сохранением пола; одно исходное значение всегда даёт одно и то же новое (детерминированно)",
    "Телефон": "замена цифр с сохранением формата +7 (9XX) XXX-XX-XX",
    "E-mail": "генерация адреса из замаскированного ФИО на тестовом домене",
    "Адрес": "замена по справочнику города и улицы с сохранением структуры «индекс, город, улица, дом, квартира»",
    "ИНН физлица": "генерация валидного ИНН (12 цифр, обе контрольные цифры) с сохранением кода региона",
    "СНИЛС": "генерация валидного СНИЛС с корректным контрольным числом",
    "Паспорт": "случайные значения в том же формате (серия — 4 цифры, номер — 6 цифр)",
    "Водительское удостоверение": "случайные значения в формате «NN NN NNNNNN»",
    "Номер банковской карты": "замена с сохранением платёжной системы (BIN) и контрольной цифры по алгоритму Луна",
    "Номер банковского счёта": "случайные 20 цифр с сохранением балансового счёта",
    "Срок действия карты": "случайная будущая дата в формате MM/YY",
    "Госномер ТС": "генерация номера по маске «буква, 3 цифры, 2 буквы, регион»",
    "VIN": "генерация валидного VIN (контрольная цифра); значение обязано совпадать во всех таблицах",
    "IP-адрес": "замена адресом из тестового диапазона",
    "Логин": "замена по шаблону «фамилия + число», согласованная с ФИО и e-mail",
    "Хэш пароля": "замена хэшем случайного значения",
    "IMEI устройства": "случайные 15 цифр с корректной контрольной цифрой",
    "Геолокация": "случайный сдвиг координат на несколько километров",
    "Состояние здоровья": "замена случайным значением из справочника диагнозов МКБ-10",
    "Биометрия (шаблон)": "замена случайным хэшем либо NULL по политике, если колонка не нужна системе",
    "Дата рождения": "случайный сдвиг на ± несколько месяцев с сохранением допустимого возраста",
    "Пол": "оставить как есть, если политика допускает, либо случайная замена с сохранением распределения",
    "Свободный текст с ПДн": "поиск ПДн внутри текста по шаблонам (телефон, e-mail, паспорт, СНИЛС, карта, VIN) и словарям ФИО и адресов; для JSON — маскирование по ключам",
    "Файл со сканом документа": "замена имени файла шаблоном без фамилии",
}
ISSUES = {
    "NO_RULE": ("Правило маскирования не применяется",
                "Значения остались исходными. Добавьте правило маскирования для колонки."),
    "PARTIAL": ("Маскируется только часть строк",
                "Проверьте условия применения правила: фильтры, пустые и нестандартные значения, охват всех партиций и таблиц-источников."),
    "NULLED": ("Значения заменяются на NULL",
               "NULL нарушает NOT NULL и логику приложения. Если колонка нужна системе, выберите замену значением, а не обнуление."),
    "KEPT_CHARS": ("Сохраняется часть исходных символов",
                   "Алгоритм оставляет начало или конец значения. Для карт это допустимо (последние 4 цифры), для остальных ПДн уберите сохранение символов."),
    "FORMAT": ("Нарушен формат значения",
               "Включите режим сохранения формата (format-preserving) или задайте маску по шаблону, чтобы приложение и проверки формата продолжали работать."),
    "CHECKSUM": ("Не сохраняется контрольная сумма",
                 "Используйте алгоритм, который генерирует валидные значения (ИНН, СНИЛС, карта по Луну, VIN). Иначе приложения и ETL будут отклонять данные."),
    "COLLISION": ("Много повторяющихся значений",
                  "Для уникальных полей нужна генерация без коллизий (детерминированный алгоритм). Иначе нарушатся уникальные индексы и связи."),
    "TEXT_LEAK": ("В тексте остались исходные ПДн",
                  "Включите поиск ПДн внутри текста: шаблоны (телефон, e-mail, паспорт, СНИЛС, карта, VIN) и словари ФИО и адресов. Для JSON — маскирование по ключам."),
    "NODATA": ("Нет данных для сравнения",
               "В выборке нет непустых значений или записей с такими же номерами во второй базе. Повторите проверку с большей выборкой."),
}
CONSISTENCY = [  # (описание, таблица, колонка, ключ связи, родитель, колонка родителя)
    ("VIN в телематике совпадает с VIN автомобиля", "telematics_events", "vin", "vehicle_id", "vehicles", "vin"),
]


def algo_for(cat):
    if cat.startswith("ФИО"):
        return ALGO["ФИО"]
    if cat.startswith("Паспорт"):
        return ALGO["Паспорт"] if "кем выдан" not in cat and "дата" not in cat else "заменить значением из справочника или случайной допустимой датой"
    return ALGO.get(cat, "подберите алгоритм, сохраняющий формат и смысл значения")


def _shape(s):
    return re.sub(r"[A-ZА-ЯЁ]", "A", re.sub(r"[a-zа-яё]", "a", re.sub(r"\d", "9", s)))


def _alnum(s):
    return re.sub(r"[\W_]", "", s)


def _kept(a, b):
    x, y = _alnum(a), _alnum(b)
    m, pre, suf = min(len(x), len(y)), 0, 0
    while pre < m and x[pre] == y[pre]:
        pre += 1
    while suf < m - pre and x[-1 - suf] == y[-1 - suf]:
        suf += 1
    return pre + suf, len(x)


def _tok_ok(name, tok):  # токены с контрольной суммой считаем ПДн, только если сумма сходится
    f = {"ИНН": v_inn, "СНИЛС": v_snils, "номер карты": v_luhn, "VIN": v_vin}.get(name)
    return f(tok) if f else True


def analyze_col(table, col, cat, pairs, extra=False):
    n = len(pairs)
    out = {"table": table, "column": col, "category": cat, "extra": extra, "compared": n, "changed": 0, "nulled": 0,
           "issues": [], "metrics": {}, "examples": [], "algo": algo_for(cat)}

    def add(code, sev, detail=None):
        out["issues"].append({"code": code, "sev": sev, "detail": detail})
    if n == 0:
        add("NODATA", "info")
        return out
    sa = [_norm(x) for x, _ in pairs]
    sb = [None if y is None else _norm(y) for _, y in pairs]
    changed = [(x, y) for x, y in zip(sa, sb) if x != y]
    nulled = sum(1 for y in sb if y is None)
    out["changed"], out["nulled"] = len(changed), nulled
    m, free = out["metrics"], (cat == "Свободный текст с ПДн" or extra)
    if free:
        found, total, leaked = {}, 0, 0
        for x, y in zip(sa, sb):
            for name, rx in TOK.items():
                if extra and name == "ИНН":  # 12 цифр слишком неоднозначны вне каталога
                    continue
                for tok in {t for t in rx.findall(x) if _tok_ok(name, t)}:
                    f = found.setdefault(name, [0, 0])
                    f[0] += 1
                    total += 1
                    if y and tok in y:
                        f[1] += 1
                        leaked += 1
        m["tokens"] = found
        if leaked:
            add("TEXT_LEAK", "crit", f"{leaked} из {total} найденных значений")
    if not extra:
        rate = len(changed) / n
        if not changed:
            add("NO_RULE", "crit")
        elif rate < 0.99:
            add("PARTIAL", "crit" if rate < 0.5 else "warn", f"{round(rate * 100)}% строк")
        if nulled and nulled / n >= 0.5:
            add("NULLED", "warn", f"{nulled} из {n}")
        real = [(x, y) for x, y in changed if y is not None]
        if real and not free:
            if cat in FORMAT_CATS:
                same = sum(1 for x, y in real if _shape(x) == _shape(y)) / len(real)
                m["shape_pct"] = round(same * 100)
                if same < 0.8:
                    add("FORMAT", "warn", f"формат сохранён у {round(same * 100)}%")
            vd = validator_for(col)
            if vd:
                ok_a = sum(1 for x in sa if vd(x)) / n
                nn = [y for y in sb if y is not None]
                ok_b = (sum(1 for y in nn if vd(y)) / len(nn)) if nn else 0
                m["valid_a"], m["valid_b"] = round(ok_a * 100), round(ok_b * 100)
                if ok_a >= 0.9 and ok_b < 0.5:
                    add("CHECKSUM", "warn", f"корректных значений: {round(ok_a * 100)}% → {round(ok_b * 100)}%")
            if not (cat.startswith("Дата") or cat in ("Пол", "Геолокация", "Состояние здоровья", "IP-адрес", "Паспорт (кем выдан)", "Файл со сканом документа")):
                ks = [_kept(x, y) for x, y in real]
                kept, length = sum(k for k, _ in ks), sum(l for _, l in ks) or 1
                m["kept_avg"], m["len_avg"] = round(kept / len(ks), 1), round(length / len(ks), 1)
                if kept / length >= 0.5 or (kept / length >= 0.25 and kept / len(ks) >= 3):
                    add("KEPT_CHARS", "warn" if kept / length >= 0.5 else "info",
                        f"в среднем {m['kept_avg']} из {m['len_avg']} символов совпадают с исходным")
            if n >= 10:
                da, db = len(set(sa)) / n, len({y for y in sb if y is not None}) / max(1, n - nulled)
                m["distinct_a"], m["distinct_b"] = round(da * 100), round(db * 100)
                if da >= 0.8 and db < 0.7 * da:
                    add("COLLISION", "warn", f"уникальных значений: {round(da * 100)}% → {round(db * 100)}%")
    show = changed[:3] or list(zip(sa, sb))[:1]
    out["examples"] = [[_clip(x), _clip(y)] for x, y in show]
    return out


@api("masking-report")
def r_report(p):
    a, b = p_db(p, "a"), p_db(p, "b")
    n = p_int(p, "n", 40, 5, 500)
    cat = pii_catalog()
    if not cat:
        raise ApiError(404, "Каталог ПДн (таблица pii_catalog) недоступен")
    names = {t["name"] for t in tables(a)} & {t["name"] for t in tables(b)}
    out, errors, extra_checked = [], [], 0
    for t in sorted(names):
        if t in DICT_TABLES or t == "pii_catalog":
            continue
        try:
            ca = columns(a, t)
            have = {c["name"] for c in ca} & {c["name"] for c in columns(b, t)}
            pcols = [c for c in cat.get(t, {}) if c in have]
            xcols = [c["name"] for c in ca if c["name"] in have and c["name"] not in cat.get(t, {}) and c["type"].lower() in TEXT_TYPES]
            if not pcols and not xcols:
                continue
            mx = q(a, sql.SQL("SELECT max(id) AS m FROM {t}").format(t=ident(t)))[0]["m"] or 0
            if not mx:
                continue
            ids = random.sample(range(1, mx + 1), min(n, mx))
            stmt = sql.SQL("SELECT id, {c} FROM {t} WHERE id = ANY(%s)").format(c=cols_sql(pcols + xcols), t=ident(t))
            ra = {r["id"]: r for r in q(a, stmt, (ids,))}
            rb = {r["id"]: r for r in q(b, stmt, (ids,))}
        except Exception as ex:
            errors.append({"table": t, "error": short_error(ex)})
            continue
        for c in pcols + xcols:
            pairs = [(row[c], rb[i].get(c)) for i, row in ra.items() if i in rb and row.get(c) is not None]
            extra = c not in pcols
            extra_checked += 1 if extra else 0
            res = analyze_col(t, c, "вне каталога ПДн" if extra else cat[t][c], pairs, extra)
            if not extra or res["issues"]:
                out.append(res)
    consistency = []
    for title, ct, cc, key, pt, pc in CONSISTENCY:
        try:
            mx = q(a, sql.SQL("SELECT max(id) AS m FROM {t}").format(t=ident(ct)))[0]["m"] or 0
            ids = random.sample(range(1, mx + 1), min(n * 4, mx))
            res = {"title": title, "child": f"{ct}.{cc}", "parent": f"{pt}.{pc}", "examples": []}
            for side, k in (("base", a), ("masked", b)):
                kids = q(k, sql.SQL("SELECT id, {key} AS k, {cc} AS v FROM {t} WHERE id = ANY(%s)").format(
                    key=ident(key), cc=ident(cc), t=ident(ct)), (ids,))
                par = {r["id"]: r["v"] for r in q(k, sql.SQL("SELECT id, {pc} AS v FROM {t} WHERE id = ANY(%s)").format(
                    pc=ident(pc), t=ident(pt)), (list({r["k"] for r in kids}),))}
                bad = [r for r in kids if par.get(r["k"]) != r["v"]]
                res[side + "_checked"], res[side + "_bad"] = len(kids), len(bad)
                if side == "masked":
                    res["examples"] = [[_clip(par.get(r["k"])), _clip(r["v"])] for r in bad[:3]]
            consistency.append(res)
        except Exception as ex:
            errors.append({"table": title, "error": short_error(ex)})
    return {"rows": out, "consistency": consistency, "errors": errors, "n": n, "extra_checked": extra_checked,
            "issue_info": {k: {"title": v[0], "advice": v[1]} for k, v in ISSUES.items()}}


@api("objects")
def r_objects(p):
    db = p_db(p)
    sch = schema_of(db)
    res = {}
    for key, stmt in (
        ("functions", """SELECT p.proname AS name, pg_get_function_identity_arguments(p.oid) AS args,
                                CASE p.prokind WHEN 'p' THEN 'procedure' ELSE 'function' END AS kind
                           FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                          WHERE n.nspname = %s AND p.prokind IN ('f', 'p') AND p.proname NOT LIKE 'tf%%' ORDER BY p.proname"""),
        ("views", """SELECT viewname AS name, 'view' AS kind FROM pg_views WHERE schemaname = %s
                      UNION ALL SELECT matviewname, 'materialized' FROM pg_matviews WHERE schemaname = %s ORDER BY 1"""),
        ("triggers", """SELECT t.tgname AS name, c.relname AS table_name, pg_get_triggerdef(t.oid) AS definition
                          FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n ON n.oid = c.relnamespace
                         WHERE NOT t.tgisinternal AND n.nspname = %s ORDER BY c.relname, t.tgname""")):
        try:
            res[key] = q(db, stmt, (sch, sch) if key == "views" else (sch,))
        except Exception as ex:
            res[key], res[key + "_error"] = [], short_error(ex)
    for f in res.get("functions", []):
        f["callable"] = f["name"] in CALLABLE
        f["arg_type"] = CALLABLE.get(f["name"], (None,))[0]
    return res


@api("view")
def r_view(p):
    db = p_db(p)
    name = p.get("name", "")
    names = {r["name"] for r in q(db, "SELECT viewname AS name FROM pg_views WHERE schemaname = %s UNION ALL "
                                      "SELECT matviewname FROM pg_matviews WHERE schemaname = %s",
                                  (schema_of(db), schema_of(db)))}
    if name not in names:
        raise ApiError(404, "Представление не найдено")
    rows = q(db, sql.SQL("SELECT * FROM {v} LIMIT %s").format(v=ident(name)), (p_int(p, "limit", 20, 1, 100),))
    return {"columns": [{"name": k, "type": "", "pii": None} for k in (rows[0].keys() if rows else [])], "rows": rows}


@api("call")
def r_call(p):
    db = p_db(p)
    spec = CALLABLE.get(p.get("name", ""))
    if not spec:
        raise ApiError(400, "Эта функция недоступна для вызова из интерфейса")
    arg = p.get("arg", "")
    try:
        val = int(arg) if spec[0] == "bigint" else arg
    except ValueError:
        raise ApiError(400, "Аргумент должен быть числом")
    rows = q(db, spec[1], (val,))
    return {"columns": [{"name": k, "type": "", "pii": None} for k in (rows[0].keys() if rows else [])], "rows": rows}


# ---------------------------------- HTTP ------------------------------------
def jdefault(o):
    if isinstance(o, decimal.Decimal):
        return float(o)
    if isinstance(o, (bytes, bytearray, memoryview)):
        return "<binary>"
    return str(o)


def log_api_exception(path, error):
    sys.stderr.write("ERR %s: %s\n" % (path, type(error).__name__))


class Handler(BaseHTTPRequestHandler):
    server_version = "AutoDemo/1.0"

    def _send(self, status, body, ctype="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path.startswith("/api/"):
            fn = ROUTES.get(u.path[5:])
            if not fn:
                return self._json(404, {"error": "Неизвестный метод API"})
            params = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                return self._json(200, fn(params))
            except ApiError as e:
                return self._json(e.status, {"error": e.msg})
            except Exception as e:
                status, _ = _safe_database_error(e)
                if status >= 500:
                    log_api_exception(u.path, e)
                return self._json(status, {"error": short_error(e)})
        if u.path == "/healthz":  # для Docker: без обращения к БД
            return self._send(200, b"ok", "text/plain; charset=utf-8")
        if u.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "static", "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        self._send(404, "Не найдено".encode("utf-8"), "text/plain; charset=utf-8")

    def _json(self, status, data):
        self._send(status, json.dumps(data, ensure_ascii=False, default=jdefault).encode("utf-8"))

    def log_message(self, fmt, *args):
        if "/api/" not in (args[0] if args else ""):
            sys.stderr.write("%s\n" % (fmt % args))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(HERE, "connections.json"))
    ap.add_argument("--host")
    ap.add_argument("--port", type=int)
    a = ap.parse_args()
    with open(a.config, encoding="utf-8") as f:
        payload = json.load(f)
    CFG.update(payload)
    configure_theme_config(payload)
    host = a.host or CFG["app"].get("host", "127.0.0.1")
    port = a.port or CFG["app"].get("port", 8080)
    if psycopg2 is None:
        print("ВНИМАНИЕ: не установлен psycopg2-binary (pip install -r requirements.txt)", file=sys.stderr)
    print(f"Демо-стенд: http://{host}:{port}   подключений: {len(CFG['connections'])}")
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
