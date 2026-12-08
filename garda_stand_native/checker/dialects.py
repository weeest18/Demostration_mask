# -*- coding: utf-8 -*-
"""Тонкий слой над DB-API драйверами: подключение, интроспекция, выборки. Только чтение."""
import importlib, random, re, threading
from urllib.parse import quote

try:
    import sqlite3
except ImportError:        # Python собран без SQLite: остальные СУБД работают, SQLite недоступен
    sqlite3 = None

DIALECTS = {
    "postgresql": {"label": "PostgreSQL", "module": "psycopg2", "port": 5432, "pip": "psycopg2-binary"},
    "mysql": {"label": "MySQL / MariaDB", "module": "pymysql", "port": 3306, "pip": "pymysql"},
    "mssql": {"label": "Microsoft SQL Server", "module": "pymssql", "port": 1433, "pip": "pymssql"},
    "oracle": {"label": "Oracle (service name)", "module": "oracledb", "port": 1521, "pip": "oracledb"},
    "sqlite": {"label": "SQLite (файл)", "module": "sqlite3", "port": None, "pip": ""},
}
NUMERIC = re.compile(r"int|serial|number|numeric|decimal", re.I)
BINARY = re.compile(r"blob|bytea|binary|image|raw|geometry", re.I)


def available():
    out = []
    for k, d in DIALECTS.items():
        try:
            importlib.import_module(d["module"])
            ok = True
        except ImportError:
            ok = False
        out.append({"id": k, "label": d["label"], "port": d["port"], "installed": ok, "pip": d["pip"]})
    return out


def _val(v):
    if hasattr(v, "read"):          # LOB (Oracle)
        v = v.read()
    if isinstance(v, (bytes, bytearray, memoryview)):
        return "<binary %d bytes>" % len(v)
    return v


class Db:
    def __init__(self, kind, conn, schema, label):
        self.kind, self.conn, self.schema, self.label = kind, conn, schema, label
        self.lock = threading.RLock()
        self._cols = self._keys = None

    # --- базовые операции ---
    def ph(self, i):
        return "?" if self.kind == "sqlite" else (":%d" % (i + 1) if self.kind == "oracle" else "%s")

    def qi(self, name):
        if self.kind == "mysql":
            return "`" + name.replace("`", "``") + "`"
        if self.kind == "mssql":
            return "[" + name.replace("]", "]]") + "]"
        return '"' + name.replace('"', '""') + '"'

    def qt(self, table):
        return self.qi(table) if self.kind == "sqlite" or not self.schema else self.qi(self.schema) + "." + self.qi(table)

    def q(self, sql, params=()):
        with self.lock:
            cur = self.conn.cursor()
            try:
                cur.execute(sql, list(params)) if params else cur.execute(sql)
                if cur.description is None:
                    return [], []
                return [d[0] for d in cur.description], [tuple(_val(v) for v in r) for r in cur.fetchall()]
            except Exception:
                try:
                    self.conn.rollback()
                except Exception:
                    pass
                raise
            finally:
                cur.close()

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass

    def select_first(self, cols, table, order=None, n=20, where=""):
        c = ", ".join(self.qi(x) for x in cols)
        o = (" ORDER BY " + ", ".join(self.qi(x) for x in order)) if order else ""
        n, t = int(n), self.qt(table)
        if self.kind == "mssql":
            return f"SELECT TOP ({n}) {c} FROM {t}{where}{o}"
        if self.kind == "oracle":
            return f"SELECT {c} FROM {t}{where}{o} FETCH FIRST {n} ROWS ONLY"
        return f"SELECT {c} FROM {t}{where}{o} LIMIT {n}"

    # --- интроспекция ---
    def schemas(self):
        sql = {"sqlite": None,
               "postgresql": "SELECT schema_name FROM information_schema.schemata WHERE schema_name NOT IN ('information_schema','pg_catalog','pg_toast') AND schema_name NOT LIKE 'pg_temp%%' ORDER BY 1",
               "mysql": "SELECT schema_name FROM information_schema.schemata WHERE schema_name NOT IN ('information_schema','mysql','performance_schema','sys') ORDER BY 1",
               "mssql": "SELECT name FROM sys.schemas WHERE name NOT IN ('sys','INFORMATION_SCHEMA','guest') AND name NOT LIKE 'db[_]%' ORDER BY 1",
               "oracle": "SELECT username FROM all_users WHERE oracle_maintained = 'N' ORDER BY 1"}[self.kind]
        return ["main"] if sql is None else [r[0] for r in self.q(sql.replace("%%", "%"))[1]]

    def all_columns(self):
        """{таблица: [{name, type, nullable}]} для выбранной схемы (кэшируется)."""
        if self._cols is not None:
            return self._cols
        out = {}
        if self.kind == "sqlite":
            for (t,) in self.q("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")[1]:
                out[t] = [{"name": r[1], "type": (r[2] or "").lower(), "nullable": not r[3]} for r in self.q(f"PRAGMA table_info({self.qi(t)})")[1]]
        elif self.kind == "oracle":
            for t, c, ty, nl in self.q("SELECT table_name, column_name, data_type, nullable FROM all_tab_columns WHERE owner = :1 "
                                       "AND table_name IN (SELECT table_name FROM all_tables WHERE owner = :2) ORDER BY table_name, column_id",
                                       (self.schema, self.schema))[1]:
                out.setdefault(t, []).append({"name": c, "type": ty.lower(), "nullable": nl == "Y"})
        else:
            p = self.ph(0)
            for t, c, ty, nl in self.q("SELECT c.table_name, c.column_name, c.data_type, c.is_nullable FROM information_schema.columns c "
                                       "JOIN information_schema.tables t ON t.table_schema = c.table_schema AND t.table_name = c.table_name "
                                       f"WHERE c.table_schema = {p} AND t.table_type = 'BASE TABLE' ORDER BY c.table_name, c.ordinal_position",
                                       (self.schema,))[1]:
                out.setdefault(t, []).append({"name": c, "type": str(ty).lower(), "nullable": nl == "YES"})
        self._cols = out
        return out

    def keys(self):
        """{таблица: {"cols": [...], "src": "pk"|"unique"}} — первичный ключ, иначе первый уникальный."""
        if self._keys is not None:
            return self._keys
        out = {}
        if self.kind == "sqlite":
            for t in self.all_columns():
                pk = [r for r in self.q(f"PRAGMA table_info({self.qi(t)})")[1] if r[5]]
                if pk:
                    out[t] = {"cols": [r[1] for r in sorted(pk, key=lambda r: r[5])], "src": "pk"}
                    continue
                for idx in self.q(f"PRAGMA index_list({self.qi(t)})")[1]:
                    if idx[2]:
                        out[t] = {"cols": [r[2] for r in self.q(f"PRAGMA index_info({self.qi(idx[1])})")[1]], "src": "unique"}
                        break
        else:
            if self.kind == "oracle":
                sql = ("SELECT c.table_name, c.constraint_type, c.constraint_name, cc.column_name FROM all_constraints c JOIN all_cons_columns cc "
                       "ON c.owner = cc.owner AND c.constraint_name = cc.constraint_name WHERE c.owner = :1 AND c.constraint_type IN ('P','U') "
                       "ORDER BY c.table_name, c.constraint_name, cc.position")
                rows = self.q(sql, (self.schema,))[1]
                rows = [(t, "PRIMARY KEY" if ty == "P" else "UNIQUE", n, col) for t, ty, n, col in rows]
            else:
                p = self.ph(0)
                sql = ("SELECT tc.table_name, tc.constraint_type, tc.constraint_name, kcu.column_name FROM information_schema.table_constraints tc "
                       "JOIN information_schema.key_column_usage kcu ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema "
                       f"AND tc.table_name = kcu.table_name WHERE tc.table_schema = {p} AND tc.constraint_type IN ('PRIMARY KEY','UNIQUE') "
                       "ORDER BY tc.table_name, tc.constraint_name, kcu.ordinal_position")
                rows = self.q(sql, (self.schema,))[1]
            grp = {}
            for t, ty, n, col in rows:
                grp.setdefault((t, ty, n), []).append(col)
            for (t, ty, n), cols in grp.items():
                cur = out.get(t)
                if ty == "PRIMARY KEY":
                    out[t] = {"cols": cols, "src": "pk"}
                elif not cur:
                    out[t] = {"cols": cols, "src": "unique"}
        self._keys = out
        return out

    # --- выборки ---
    def sample_keys(self, table, key, key_types, n):
        """Случайные (если ключ числовой) либо первые n значений ключа. Возвращает список кортежей."""
        n = int(n)
        if len(key) == 1 and NUMERIC.search(key_types[0] or ""):
            k = self.qi(key[0])
            _, r = self.q(f"SELECT MIN({k}), MAX({k}) FROM {self.qt(table)}")
            lo, hi = (r[0] if r else (None, None))
            if lo is not None and hi is not None:
                lo, hi = int(lo), int(hi)
                span = hi - lo + 1
                if span > n:
                    cand = (random.sample(range(lo, hi + 1), min(n * 3, span)) if span < 5_000_000
                            else [random.randint(lo, hi) for _ in range(n * 3)])
                    got = self._in_keys(table, key, [(c,) for c in cand], n)
                    if len(got) >= min(n, span) // 2:
                        return got[:n]
        _, rows = self.q(self.select_first(key, table, order=key, n=n))
        return [tuple(r) for r in rows]

    def _in_keys(self, table, key, cands, n):
        out = []
        for i in range(0, len(cands), 500):
            ch = cands[i:i + 500]
            ph = ", ".join(self.ph(j) for j in range(len(ch)))
            _, rows = self.q(f"SELECT {self.qi(key[0])} FROM {self.qt(table)} WHERE {self.qi(key[0])} IN ({ph})", [c[0] for c in ch])
            out += [tuple(r) for r in rows]
            if len(out) >= n:
                break
        return out

    def fetch(self, table, key, cols, keys):
        """{ключ: {колонка: значение}} для заданных значений ключа."""
        cols = list(dict.fromkeys(list(key) + list(cols)))
        sel = ", ".join(self.qi(c) for c in cols)
        res = {}
        step = 400 if len(key) == 1 else 60
        for i in range(0, len(keys), step):
            ch = keys[i:i + step]
            if len(key) == 1:
                where = f"{self.qi(key[0])} IN (" + ", ".join(self.ph(j) for j in range(len(ch))) + ")"
                params = [k[0] for k in ch]
            else:
                parts, params = [], []
                for k in ch:
                    parts.append("(" + " AND ".join(f"{self.qi(c)} = {self.ph(len(params) + j)}" for j, c in enumerate(key)) + ")")
                    params += list(k)
                where = " OR ".join(parts)
            _, rows = self.q(f"SELECT {sel} FROM {self.qt(table)} WHERE {where}", params)
            for r in rows:
                d = dict(zip(cols, r))
                res[tuple(d[c] for c in key)] = d
        return res


def connect(p, allow_sqlite=False, allowed_hosts=()):
    kind = p.get("dialect")
    if kind not in DIALECTS:
        raise ValueError("Неизвестный тип базы данных")
    host, port, db = (p.get("host") or "").strip(), p.get("port"), (p.get("database") or "").strip()
    user, pwd, schema = p.get("user") or "", p.get("password") or "", (p.get("schema") or "").strip()
    if kind == "sqlite":
        if not allow_sqlite:
            raise ValueError("Подключение к файлам SQLite отключено (запустите с --allow-sqlite)")
        if sqlite3 is None:
            raise ValueError("В этой установке Python нет модуля sqlite3, SQLite недоступен")
        path = (p.get("path") or db).strip()
        conn = sqlite3.connect("file:" + quote(path.replace("\\", "/"), safe="/:") + "?mode=ro", uri=True, check_same_thread=False)
        return Db("sqlite", conn, "main", path)
    if allowed_hosts and host.lower() not in allowed_hosts:
        raise ValueError("Хост не входит в список разрешённых (CHECKER_ALLOWED_HOSTS)")
    port = int(port or DIALECTS[kind]["port"])
    mod = importlib.import_module(DIALECTS[kind]["module"])
    if kind == "postgresql":
        conn = mod.connect(host=host, port=port, dbname=db, user=user, password=pwd, connect_timeout=8,
                           options="-c default_transaction_read_only=on -c statement_timeout=120000")
        conn.autocommit = True
        schema = schema or "public"
    elif kind == "mysql":
        conn = mod.connect(host=host, port=port, user=user, password=pwd, database=db, connect_timeout=8,
                           read_timeout=120, charset="utf8mb4", autocommit=True)
        schema = schema or db
    elif kind == "mssql":
        conn = mod.connect(server=host, port=str(port), user=user, password=pwd, database=db, login_timeout=8, timeout=120, autocommit=True)
        schema = schema or "dbo"
    else:
        conn = mod.connect(user=user, password=pwd, dsn=f"{host}:{port}/{db}")
        schema = (schema or user).upper()
    return Db(kind, conn, schema, f"{host}:{port}/{db}")
