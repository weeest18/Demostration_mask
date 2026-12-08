# -*- coding: utf-8 -*-
"""
Слой работы с СУБД: PostgreSQL, Greenplum, Oracle, MS SQL Server, MySQL, ClickHouse.

Запись (генерация): создание БД/схемы, таблиц с комментариями ПДн, массовая загрузка,
первичные и внешние ключи. Чтение (просмотр и сравнение): список таблиц, колонки,
первичные ключи, страницы строк и выборка по ключам, каталог ПДн.

Таблицы сравниваются по первичным ключам. Для таблиц без объявленного ключа
используется колонка id, если она есть в обеих базах.
"""
import csv, datetime, decimal, importlib, io, json, re

DIALECTS = {
    "postgresql": {"label": "PostgreSQL", "module": "psycopg2", "pip": "psycopg2-binary", "port": 5432,
                   "db_label": "База данных", "db_default": "autodb", "schema": True, "schema_default": "auto"},
    "greenplum": {"label": "Greenplum", "module": "psycopg2", "pip": "psycopg2-binary", "port": 5432,
                  "db_label": "База данных", "db_default": "autodb", "schema": True, "schema_default": "auto"},
    "oracle": {"label": "Oracle", "module": "oracledb", "pip": "oracledb", "port": 1521,
               "db_label": "Service name", "db_default": "FREEPDB1", "schema": True, "schema_default": "",
               "schema_hint": "пусто — схема пользователя"},
    "mssql": {"label": "MS SQL Server", "module": "pymssql", "pip": "pymssql", "port": 1433,
              "db_label": "База данных", "db_default": "autodb", "schema": True, "schema_default": "auto"},
    "mysql": {"label": "MySQL / MariaDB", "module": "pymysql", "pip": "pymysql", "port": 3306,
              "db_label": "База данных", "db_default": "autodb", "schema": False},
    "clickhouse": {"label": "ClickHouse", "module": "clickhouse_connect", "pip": "clickhouse-connect", "port": 8123,
                   "db_label": "База данных", "db_default": "autodb", "schema": False},
}
PG_LIKE = ("postgresql", "greenplum")
_TYPE = re.compile(r"^(\w+)(?:\((.*)\))?$")


def available():
    out = []
    for k, d in DIALECTS.items():
        try:
            importlib.import_module(d["module"])
            ok = True
        except Exception:
            ok = False
        out.append({"id": k, "label": d["label"], "port": d["port"], "installed": ok, "pip": d["pip"],
                    "db_label": d["db_label"], "db_default": d["db_default"], "schema": d["schema"],
                    "schema_default": d.get("schema_default", ""), "schema_hint": d.get("schema_hint", "")})
    return out


def lit(s, kind=None):
    """Строковый литерал SQL (только для комментариев и служебных значений, которые формируем сами)."""
    s = str(s).replace("'", "''")
    if kind in ("mysql", "clickhouse"):
        s = s.replace("\\", "\\\\")
    return ("N'%s'" if kind == "mssql" else "'%s'") % s


def sql_type(kind, abstract, nullable=True):
    m = _TYPE.match(abstract.strip())
    base, arg = m.group(1).lower(), m.group(2)
    if kind in PG_LIKE:
        t = abstract
    elif kind == "mysql":
        t = {"bigint": "BIGINT", "int": "INT", "text": "TEXT", "varchar": f"VARCHAR({arg})", "char": f"CHAR({arg})",
             "numeric": f"DECIMAL({arg})", "date": "DATE", "timestamp": "DATETIME", "boolean": "TINYINT(1)",
             "float8": "DOUBLE", "inet": "VARCHAR(45)", "jsonb": "JSON"}[base]
    elif kind == "mssql":
        t = {"bigint": "BIGINT", "int": "INT", "text": "NVARCHAR(MAX)", "varchar": f"NVARCHAR({arg})", "char": f"NCHAR({arg})",
             "numeric": f"DECIMAL({arg})", "date": "DATE", "timestamp": "DATETIME2(0)", "boolean": "BIT",
             "float8": "FLOAT", "inet": "VARCHAR(45)", "jsonb": "NVARCHAR(MAX)"}[base]
    elif kind == "oracle":
        t = {"bigint": "NUMBER(19)", "int": "NUMBER(10)", "text": "VARCHAR2(4000)", "varchar": f"VARCHAR2({arg} CHAR)",
             "char": f"CHAR({arg} CHAR)", "numeric": f"NUMBER({arg})", "date": "DATE", "timestamp": "TIMESTAMP(0)",
             "boolean": "NUMBER(1)", "float8": "BINARY_DOUBLE", "inet": "VARCHAR2(45)", "jsonb": "VARCHAR2(4000)"}[base]
    elif kind == "clickhouse":
        t = {"bigint": "Int64", "int": "Int32", "text": "String", "varchar": "String", "char": "String",
             "numeric": f"Decimal({arg})", "date": "Date32", "timestamp": "DateTime", "boolean": "Bool",
             "float8": "Float64", "inet": "String", "jsonb": "String"}[base]
        return f"Nullable({t})" if nullable else t
    else:
        raise ValueError(kind)
    return t if nullable else t + " NOT NULL"


def to_text(v):
    """Значение из драйвера -> строка для показа и сравнения (None остаётся None)."""
    if v is None:
        return None
    if hasattr(v, "read"):  # LOB Oracle
        v = v.read()
    if isinstance(v, (bytes, bytearray, memoryview)):
        return "<binary %d bytes>" % len(v)
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, decimal.Decimal):
        return format(v.normalize(), "f") if v == v.to_integral_value() else format(v, "f").rstrip("0").rstrip(".")
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, datetime.datetime):
        return v.isoformat(" ")
    if isinstance(v, datetime.date):
        return v.isoformat()
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    return str(v)


class Db:
    def __init__(self, kind, conn, schema, database, label):
        self.kind, self.conn, self.schema, self.database, self.label = kind, conn, schema, database, label

    # ------------------------------------------------------------- базовое
    def norm(self, name):
        """Имя объекта так, как оно хранится в СУБД (в Oracle — верхний регистр)."""
        return name.upper() if self.kind == "oracle" else name

    def qi(self, name):
        if self.kind == "oracle":
            name = self.norm(name)
        if self.kind in ("mysql", "clickhouse"):
            return "`" + name.replace("`", "``") + "`"
        if self.kind == "mssql":
            return "[" + name.replace("]", "]]") + "]"
        return '"' + name.replace('"', '""') + '"'

    def qt(self, table):
        return self.qi(self.schema) + "." + self.qi(table) if self.schema else self.qi(table)

    def execute(self, sql):
        if self.kind == "clickhouse":
            self.conn.command(sql)
            return
        cur = self.conn.cursor()
        try:
            cur.execute(sql)
        finally:
            cur.close()

    def q(self, sql, params=None):
        """Выполнить SELECT: (колонки, строки)."""
        if self.kind == "clickhouse":
            res = self.conn.query(sql, parameters=params)
            return list(res.column_names), [tuple(r) for r in res.result_rows]
        cur = self.conn.cursor()
        try:
            cur.execute(sql, params) if params else cur.execute(sql)
            if cur.description is None:
                return [], []
            return [d[0] for d in cur.description], [tuple(r) for r in cur.fetchall()]
        finally:
            cur.close()

    def ph(self, i):
        return ":%d" % (i + 1) if self.kind == "oracle" else "%s"

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass

    def version(self):
        sql = {"oracle": "SELECT banner FROM v$version WHERE ROWNUM = 1", "mssql": "SELECT @@VERSION",
               "clickhouse": "SELECT version()"}.get(self.kind, "SELECT version()")
        try:
            v = str(self.q(sql)[1][0][0])
        except Exception:
            return self.kind
        v = v.splitlines()[0]
        return ("ClickHouse " + v) if self.kind == "clickhouse" else v[:90]

    # --------------------------------------------------- создание объектов
    def ensure_schema(self):
        if self.kind in PG_LIKE:
            self.execute(f"CREATE SCHEMA IF NOT EXISTS {self.qi(self.schema)}")
        elif self.kind == "mssql":
            self.execute(f"IF SCHEMA_ID({lit(self.schema, 'mssql')}) IS NULL EXEC('CREATE SCHEMA {self.qi(self.schema)}')")

    def drop_table(self, t):
        t = self.norm(t)
        if self.kind in PG_LIKE:
            self.execute(f"DROP TABLE IF EXISTS {self.qt(t)} CASCADE")
        elif self.kind == "mysql":
            self.execute("SET FOREIGN_KEY_CHECKS = 0")
            self.execute(f"DROP TABLE IF EXISTS {self.qt(t)}")
        elif self.kind == "mssql":
            _, fks = self.q("SELECT fk.name, OBJECT_SCHEMA_NAME(fk.parent_object_id), OBJECT_NAME(fk.parent_object_id) "
                            "FROM sys.foreign_keys fk WHERE fk.referenced_object_id = OBJECT_ID(%s) OR fk.parent_object_id = OBJECT_ID(%s)",
                            (f"{self.schema}.{t}", f"{self.schema}.{t}"))
            for name, sch, tab in fks:
                self.execute(f"ALTER TABLE {self.qi(sch)}.{self.qi(tab)} DROP CONSTRAINT {self.qi(name)}")
            self.execute(f"IF OBJECT_ID({lit(self.schema + '.' + t, 'mssql')}, 'U') IS NOT NULL DROP TABLE {self.qt(t)}")
        elif self.kind == "oracle":
            self.execute("BEGIN EXECUTE IMMEDIATE 'DROP TABLE %s CASCADE CONSTRAINTS PURGE'; "
                         "EXCEPTION WHEN OTHERS THEN IF SQLCODE != -942 THEN RAISE; END IF; END;" % self.qt(t).replace("'", "''"))
        else:
            self.execute(f"DROP TABLE IF EXISTS {self.qt(t)}")

    def create_table(self, t, comment, cols, pk_inline=None):
        """cols: [(имя, абстрактный тип, комментарий|None)]; первая колонка — id."""
        k, T = self.kind, self.norm(t)
        pk_inline = (k in ("mysql", "mssql")) if pk_inline is None else pk_inline
        parts = []
        for n, ty, cm in cols:
            d = f"{self.qi(self.norm(n))} {sql_type(k, ty, nullable=(n != 'id'))}"
            if cm and k in ("mysql", "clickhouse"):
                d += " COMMENT " + lit(cm, k)
            parts.append(d)
        has_id = cols and cols[0][0] == "id"
        if pk_inline and has_id:
            parts.append(f"CONSTRAINT {self.qi(self.cname('pk', t))} PRIMARY KEY ({self.qi(self.norm('id'))})" if k == "mssql"
                         else f"PRIMARY KEY ({self.qi('id')})")
        sql = f"CREATE TABLE {self.qt(T)} (\n  " + ",\n  ".join(parts) + "\n)"
        if k == "greenplum":
            sql += " DISTRIBUTED BY (id)" if has_id else " DISTRIBUTED RANDOMLY"
        elif k == "mysql":
            sql += " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4" + (" COMMENT=" + lit(comment, k) if comment else "")
        elif k == "clickhouse":
            sql += " ENGINE = MergeTree ORDER BY " + ("id" if has_id else "tuple()") + (" COMMENT " + lit(comment, k) if comment else "")
        self.execute(sql)
        if k in PG_LIKE or k == "oracle":
            if comment:
                self.execute(f"COMMENT ON TABLE {self.qt(T)} IS {lit(comment)}")
            for n, _, cm in cols:
                if cm:
                    self.execute(f"COMMENT ON COLUMN {self.qt(T)}.{self.qi(self.norm(n))} IS {lit(cm)}")
        elif k == "mssql":
            prop = ("EXEC sys.sp_addextendedproperty @name=N'MS_Description', @value={v}, @level0type=N'SCHEMA', "
                    "@level0name={s}, @level1type=N'TABLE', @level1name={t}")
            base = dict(s=lit(self.schema, k), t=lit(T, k))
            if comment:
                self.execute(prop.format(v=lit(comment, k), **base))
            for n, _, cm in cols:
                if cm:
                    self.execute(prop.format(v=lit(cm, k), **base) + f", @level2type=N'COLUMN', @level2name={lit(n, k)}")

    def cname(self, prefix, *parts):
        """Короткое имя ограничения (лимиты длины имён в Oracle/PG)."""
        import zlib
        raw = "_".join(parts)
        name = f"{prefix}_{raw}"
        if len(name) > 28:
            name = f"{prefix}_{raw[:15]}_{zlib.crc32(raw.encode()):08x}"
        return self.norm(name)

    def add_pk(self, t):
        T = self.norm(t)
        if self.kind in ("clickhouse", "mysql", "mssql"):
            return  # ClickHouse: ORDER BY id; MySQL/MSSQL: ключ создан вместе с таблицей
        self.execute(f"ALTER TABLE {self.qt(T)} ADD CONSTRAINT {self.qi(self.cname('pk', t))} PRIMARY KEY ({self.qi(self.norm('id'))})")

    def add_fk(self, t, col, parent):
        k = self.kind
        if k in ("clickhouse", "greenplum"):
            return False
        T, P, C = self.norm(t), self.norm(parent), self.norm(col)
        base = (f"FOREIGN KEY ({self.qi(C)}) REFERENCES {self.qt(P)} ({self.qi(self.norm('id'))})")
        name = self.qi(self.cname("fk", t, col))
        if k == "postgresql":
            self.execute(f"ALTER TABLE {self.qt(T)} ADD CONSTRAINT {name} {base} NOT VALID")
        elif k == "mysql":
            self.execute("SET FOREIGN_KEY_CHECKS = 0")
            self.execute(f"ALTER TABLE {self.qt(T)} ADD CONSTRAINT {name} {base}")
        elif k == "mssql":
            self.execute(f"ALTER TABLE {self.qt(T)} WITH NOCHECK ADD CONSTRAINT {name} {base}")
        elif k == "oracle":
            self.execute(f"ALTER TABLE {self.qt(T)} ADD CONSTRAINT {name} {base} ENABLE NOVALIDATE")
        return True

    def analyze(self, t):
        T = self.norm(t)
        if self.kind in PG_LIKE:
            self.execute(f"ANALYZE {self.qt(T)}")
        elif self.kind == "mysql":
            self.q(f"ANALYZE TABLE {self.qt(T)}")
        elif self.kind == "oracle":
            cur = self.conn.cursor()
            try:
                cur.callproc("DBMS_STATS.GATHER_TABLE_STATS", [self.schema, T])
            finally:
                cur.close()

    # ------------------------------------------------------------ загрузка
    def insert(self, t, cols, types, rows):
        """Массовая вставка строк (значения — Python-типы из model.py)."""
        if not rows:
            return
        k, T = self.kind, self.norm(t)
        names = [self.norm(c) for c in cols]
        if k in PG_LIKE:
            buf = io.StringIO()
            csv.writer(buf, lineterminator="\n").writerows(rows)
            buf.seek(0)
            cur = self.conn.cursor()
            try:
                cur.copy_expert(f"COPY {self.qt(T)} ({', '.join(self.qi(c) for c in names)}) FROM STDIN WITH CSV", buf)
            finally:
                cur.close()
            return
        if k == "clickhouse":
            dec = [i for i, ty in enumerate(types) if ty.startswith("numeric")]
            if dec:
                rows = [list(r) for r in rows]
                for r in rows:
                    for i in dec:
                        if r[i] is not None:
                            r[i] = decimal.Decimal(str(r[i]))
            self.conn.insert(T, rows, column_names=names, database=self.schema)
            return
        rows = [tuple(int(v) if isinstance(v, bool) else v for v in r) for r in rows]
        if k == "mssql":
            head = f"INSERT INTO {self.qt(T)} ({', '.join(self.qi(c) for c in names)}) VALUES "
            for i in range(0, len(rows), 1000):
                self.execute(head + ",\n".join("(" + ", ".join(_mssql_lit(v) for v in r) + ")" for r in rows[i:i + 1000]))
            return
        cur = self.conn.cursor()
        try:
            if k == "oracle":  # явные типы: иначе NULL в первой строке ломает executemany
                ora = importlib.import_module("oracledb")
                m = {"date": ora.DB_TYPE_DATE, "timestamp": ora.DB_TYPE_TIMESTAMP, "float8": ora.DB_TYPE_BINARY_DOUBLE,
                     "numeric": ora.DB_TYPE_NUMBER, "int": ora.DB_TYPE_NUMBER, "bigint": ora.DB_TYPE_NUMBER, "boolean": ora.DB_TYPE_NUMBER}
                cur.setinputsizes(*[m.get(_TYPE.match(ty).group(1).lower(), 4000) for ty in types])
            ph = ", ".join(self.ph(i) for i in range(len(cols)))
            cur.executemany(f"INSERT INTO {self.qt(T)} ({', '.join(self.qi(c) for c in names)}) VALUES ({ph})", rows)
            if k == "oracle":
                self.conn.commit()
        finally:
            cur.close()

    # ------------------------------------------------------------- чтение
    def tables(self):
        """[{name, rows, comment}] — таблицы схемы (rows — оценка по статистике СУБД)."""
        k = self.kind
        if k in PG_LIKE:
            sql = ("SELECT c.relname, c.reltuples::bigint, obj_description(c.oid, 'pg_class') FROM pg_class c "
                   "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = %s AND c.relkind IN ('r', 'p') "
                   "AND NOT c.relispartition ORDER BY 1")
            if k == "greenplum":
                sql = sql.replace(" AND NOT c.relispartition", "")
            rows = self.q(sql, (self.schema,))[1]
        elif k == "mysql":
            rows = self.q("SELECT table_name, table_rows, table_comment FROM information_schema.tables "
                          "WHERE table_schema = %s AND table_type = 'BASE TABLE' ORDER BY 1", (self.schema,))[1]
        elif k == "mssql":
            rows = self.q("SELECT t.name, (SELECT SUM(p.rows) FROM sys.partitions p WHERE p.object_id = t.object_id AND p.index_id IN (0, 1)), "
                          "CAST(ep.value AS NVARCHAR(4000)) FROM sys.tables t "
                          "LEFT JOIN sys.extended_properties ep ON ep.major_id = t.object_id AND ep.minor_id = 0 AND ep.name = 'MS_Description' "
                          "WHERE SCHEMA_NAME(t.schema_id) = %s ORDER BY t.name", (self.schema,))[1]
        elif k == "oracle":
            rows = self.q("SELECT t.table_name, t.num_rows, c.comments FROM all_tables t LEFT JOIN all_tab_comments c "
                          "ON c.owner = t.owner AND c.table_name = t.table_name WHERE t.owner = :1 ORDER BY 1", (self.schema,))[1]
        else:
            rows = self.q("SELECT name, total_rows, comment FROM system.tables WHERE database = %(d)s AND NOT is_temporary "
                          "AND engine NOT LIKE '%%View' ORDER BY name", {"d": self.schema})[1]
        return [{"name": n.lower() if k == "oracle" else n,
                 "rows": (int(r) if r is not None and int(r) >= 0 else None), "comment": c or ""} for n, r, c in rows]

    def primary_key(self, t):
        """Имена колонок первичного ключа в порядке его определения."""
        k = self.kind
        if k == "oracle":
            t = self.norm(t)
        if k in PG_LIKE:
            rows = self.q("SELECT a.attname FROM pg_index i "
                          "JOIN pg_class t ON t.oid = i.indrelid "
                          "JOIN pg_namespace n ON n.oid = t.relnamespace "
                          "CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY AS key_col(attnum, ord) "
                          "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = key_col.attnum "
                          "WHERE i.indisprimary AND n.nspname = %s AND t.relname = %s ORDER BY key_col.ord",
                          (self.schema, t))[1]
        elif k == "mysql":
            rows = self.q("SELECT column_name FROM information_schema.key_column_usage "
                          "WHERE table_schema = %s AND table_name = %s AND constraint_name = 'PRIMARY' "
                          "ORDER BY ordinal_position", (self.schema, t))[1]
        elif k == "mssql":
            rows = self.q("SELECT c.name FROM sys.indexes i "
                          "JOIN sys.index_columns ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id "
                          "JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id "
                          "JOIN sys.tables t ON t.object_id = i.object_id "
                          "JOIN sys.schemas s ON s.schema_id = t.schema_id "
                          "WHERE i.is_primary_key = 1 AND s.name = %s AND t.name = %s "
                          "ORDER BY ic.key_ordinal", (self.schema, t))[1]
        elif k == "oracle":
            rows = self.q("SELECT cc.column_name FROM all_constraints c "
                          "JOIN all_cons_columns cc ON cc.owner = c.owner AND cc.constraint_name = c.constraint_name "
                          "AND cc.table_name = c.table_name WHERE c.constraint_type = 'P' AND c.owner = :1 "
                          "AND c.table_name = :2 ORDER BY cc.position", (self.schema, t))[1]
        else:
            rows = self.q("SELECT name FROM system.columns WHERE database = %(d)s AND table = %(t)s "
                          "AND is_in_primary_key = 1 ORDER BY position", {"d": self.schema, "t": t})[1]
        return [r[0].lower() if k == "oracle" else r[0] for r in rows]

    def columns(self, t):
        """[{name, type, comment}] в порядке колонок таблицы."""
        k = self.kind
        if k == "oracle":
            t = self.norm(t)
        if k in PG_LIKE:
            rows = self.q("SELECT a.attname, format_type(a.atttypid, a.atttypmod), col_description(a.attrelid, a.attnum) "
                          "FROM pg_attribute a WHERE a.attrelid = (quote_ident(%s) || '.' || quote_ident(%s))::regclass "
                          "AND a.attnum > 0 AND NOT a.attisdropped ORDER BY a.attnum", (self.schema, t))[1]
        elif k == "mysql":
            rows = self.q("SELECT column_name, column_type, column_comment FROM information_schema.columns "
                          "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position", (self.schema, t))[1]
        elif k == "mssql":
            rows = self.q("SELECT c.name, TYPE_NAME(c.user_type_id), CAST(ep.value AS NVARCHAR(4000)) FROM sys.columns c "
                          "LEFT JOIN sys.extended_properties ep ON ep.major_id = c.object_id AND ep.minor_id = c.column_id "
                          "AND ep.name = 'MS_Description' WHERE c.object_id = OBJECT_ID(%s) ORDER BY c.column_id",
                          (f"{self.schema}.{t}",))[1]
        elif k == "oracle":
            rows = self.q("SELECT c.column_name, c.data_type, m.comments FROM all_tab_columns c LEFT JOIN all_col_comments m "
                          "ON m.owner = c.owner AND m.table_name = c.table_name AND m.column_name = c.column_name "
                          "WHERE c.owner = :1 AND c.table_name = :2 ORDER BY c.column_id", (self.schema, t))[1]
        else:
            rows = self.q("SELECT name, type, comment FROM system.columns WHERE database = %(d)s AND table = %(t)s ORDER BY position",
                          {"d": self.schema, "t": t})[1]
        return [{"name": n.lower() if k == "oracle" else n,
                 "type": str(ty or "").lower(), "comment": c or ""} for n, ty, c in rows]

    def _limit(self, sql_head, n):
        if self.kind == "mssql":
            return sql_head.replace("SELECT ", f"SELECT TOP ({int(n)}) ", 1)
        if self.kind == "oracle":
            return sql_head + f" FETCH FIRST {int(n)} ROWS ONLY"
        return sql_head + f" LIMIT {int(n)}"

    def _key_params(self):
        if self.kind == "clickhouse":
            params = {}

            def bind(value):
                name = "key%d" % len(params)
                params[name] = value
                return "%%(%s)s" % name
        else:
            params = []

            def bind(value):
                params.append(value)
                return self.ph(len(params) - 1)
        return params, bind

    def page(self, t, cols, key_cols, after, n):
        """Строки после составного курсора по возрастанию первичного ключа."""
        sel = ", ".join(self.qi(c) for c in cols)
        order = ", ".join(self.qi(c) for c in key_cols)
        sql = f"SELECT {sel} FROM {self.qt(t)}"
        params = None
        if after is not None:
            params, bind = self._key_params()
            conditions = []
            for i, col in enumerate(key_cols):
                parts = [self.qi(key_cols[j]) + " = " + bind(after[j]) for j in range(i)]
                parts.append(self.qi(col) + " > " + bind(after[i]))
                conditions.append("(" + " AND ".join(parts) + ")")
            sql += " WHERE " + " OR ".join(conditions)
        return self.q(self._limit(sql + " ORDER BY " + order, n), params)

    def _search_text(self, identifier):
        if self.kind in PG_LIKE:
            return f"CAST({identifier} AS TEXT)"
        if self.kind == "mysql":
            return f"CAST({identifier} AS CHAR)"
        if self.kind == "mssql":
            return f"CAST({identifier} AS NVARCHAR(MAX))"
        if self.kind == "oracle":
            return f"TO_CHAR({identifier})"
        return f"toString({identifier})"

    def filtered_page(self, t, cols, key_cols, filters=(), search_fields=(), query=None, after=None, n=25, order_by=None):
        """Постраничный SELECT с параметризованными фильтрами, поиском и стабильной сортировкой."""
        if not key_cols:
            raise ValueError("Для постраничного запроса требуется стабильный ключ")
        n = int(n)
        if n < 1:
            raise ValueError("Размер страницы должен быть положительным")

        sort = tuple(order_by) if order_by is not None else tuple((column, "ASC") for column in key_cols)
        if not sort:
            raise ValueError("Для сортировки требуется хотя бы одна колонка")
        normalized_sort = []
        for column, direction in sort:
            direction = str(direction).upper()
            if direction not in ("ASC", "DESC"):
                raise ValueError("Недопустимое направление сортировки")
            normalized_sort.append((column, direction))
        sort = tuple(normalized_sort)
        cursor_columns = tuple(column for column, _ in sort)
        if after is not None and len(after) != len(cursor_columns):
            raise ValueError("Курсор не соответствует сортировке")

        params, bind = self._key_params()
        conditions = []
        for column, value in filters:
            identifier = self.qi(column)
            conditions.append(identifier + " IS NULL" if value is None else identifier + " = " + bind(value))

        if query:
            terms = [f"LOWER({self._search_text(self.qi(column))}) LIKE LOWER({bind('%' + str(query) + '%')})"
                     for column in search_fields]
            if not terms:
                return [], []
            conditions.append("(" + " OR ".join(terms) + ")")

        if after is not None:
            cursor_conditions = []
            for i, (column, direction) in enumerate(sort):
                parts = [self.qi(sort[j][0]) + " = " + bind(after[j]) for j in range(i)]
                operator = "<" if direction == "DESC" else ">"
                parts.append(self.qi(column) + " " + operator + " " + bind(after[i]))
                cursor_conditions.append("(" + " AND ".join(parts) + ")")
            conditions.append("(" + " OR ".join(cursor_conditions) + ")")

        selected = ", ".join(self.qi(column) for column in cols)
        order = ", ".join(self.qi(column) + " " + direction for column, direction in sort)
        sql = f"SELECT {selected} FROM {self.qt(t)}"
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY " + order
        return self.q(self._limit(sql, n), params or None)

    def by_keys(self, t, cols, key_cols, keys):
        """Строки с заданными значениями первичного ключа."""
        out_cols, out = None, []
        sel = ", ".join(self.qi(c) for c in cols)
        batch_size = max(1, min(500, 1800 // len(key_cols)))
        for i in range(0, len(keys), batch_size):
            chunk = keys[i:i + batch_size]
            if not chunk:
                continue
            params, bind = self._key_params()
            clauses = []
            for key in chunk:
                clauses.append("(" + " AND ".join(self.qi(col) + " = " + bind(value)
                                                   for col, value in zip(key_cols, key)) + ")")
            out_cols, rows = self.q(f"SELECT {sel} FROM {self.qt(t)} WHERE {' OR '.join(clauses)}", params)
            out += rows
        return out_cols or list(cols), out

    def sample_keys(self, t, key_cols, n):
        """Случайная выборка значений ключа без предположений о его типе или плотности."""
        random_order = {"postgresql": "RANDOM()", "greenplum": "RANDOM()", "mysql": "RAND()",
                        "mssql": "NEWID()", "oracle": "DBMS_RANDOM.VALUE", "clickhouse": "rand()"}[self.kind]
        cols = ", ".join(self.qi(c) for c in key_cols)
        sql = self._limit(f"SELECT {cols} FROM {self.qt(t)} ORDER BY {random_order}", n)
        return self.q(sql)[1]

    def count(self, t):
        return int(self.q(f"SELECT COUNT(*) FROM {self.qt(t)}")[1][0][0])

    def pii_catalog(self):
        """{таблица: {колонка: (категория, уточнение)}} из таблицы pii_catalog, иначе из комментариев «ПДн: …»."""
        n = self.norm
        out = {}
        try:
            cols = [n("table_name"), n("column_name"), n("pii_category"), n("pii_detail")]
            try:
                _, rows = self.q("SELECT " + ", ".join(self.qi(c) for c in cols) + f" FROM {self.qt(n('pii_catalog'))}")
            except Exception:
                self.rollback()
                _, rows = self.q("SELECT " + ", ".join(self.qi(c) for c in cols[:3]) + f" FROM {self.qt(n('pii_catalog'))}")
                rows = [tuple(r) + ("",) for r in rows]
            for t, c, cat, det in rows:
                out.setdefault(t, {})[c] = (cat, det or "")
            if out:
                return out
        except Exception:
            self.rollback()
        return self.comment_catalog()

    def comment_catalog(self):
        k, out = self.kind, {}
        try:
            if k in PG_LIKE:
                rows = self.q("SELECT c.relname, a.attname, col_description(a.attrelid, a.attnum) FROM pg_attribute a "
                              "JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace s ON s.oid = c.relnamespace "
                              "WHERE s.nspname = %s AND a.attnum > 0 AND col_description(a.attrelid, a.attnum) LIKE 'ПДн:%%'", (self.schema,))[1]
            elif k == "mysql":
                rows = self.q("SELECT table_name, column_name, column_comment FROM information_schema.columns "
                              "WHERE table_schema = %s AND column_comment LIKE 'ПДн:%%'", (self.schema,))[1]
            elif k == "mssql":
                rows = self.q("SELECT OBJECT_NAME(ep.major_id), c.name, CAST(ep.value AS NVARCHAR(4000)) FROM sys.extended_properties ep "
                              "JOIN sys.columns c ON c.object_id = ep.major_id AND c.column_id = ep.minor_id "
                              "WHERE ep.name = 'MS_Description' AND OBJECT_SCHEMA_NAME(ep.major_id) = %s "
                              "AND CAST(ep.value AS NVARCHAR(4000)) LIKE N'ПДн:%%'", (self.schema,))[1]
            elif k == "oracle":
                rows = self.q("SELECT table_name, column_name, comments FROM all_col_comments WHERE owner = :1 AND comments LIKE 'ПДн:%'",
                              (self.schema,))[1]
            else:
                rows = self.q("SELECT table, name, comment FROM system.columns WHERE database = %(d)s AND startsWith(comment, 'ПДн:')",
                              {"d": self.schema})[1]
        except Exception:
            self.rollback()
            return {}
        for t, c, cm in rows:
            m = re.match(r"ПДн:\s*([^(]+?)\s*(?:\((.*)\))?$", cm or "")
            if m:
                out.setdefault(t, {})[c] = (m.group(1), m.group(2) or "")
        return out

    def rollback(self):
        if self.kind != "clickhouse":
            try:
                self.conn.rollback()
            except Exception:
                pass


def _mssql_lit(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, (int, float, decimal.Decimal)):
        return repr(v) if isinstance(v, float) else str(v)
    if isinstance(v, datetime.datetime):
        return "'" + v.strftime("%Y-%m-%dT%H:%M:%S") + "'"
    if isinstance(v, datetime.date):
        return "'" + v.strftime("%Y%m%d") + "'"
    return "N'" + str(v).replace("'", "''") + "'"


def connect(p, purpose="read", create_db=False, timeout_ms=60000, connect_timeout=8):
    """p: {dialect, host, port, user, password, database, schema}. purpose: read | write."""
    kind = p.get("dialect")
    if kind not in DIALECTS:
        raise ValueError("Неизвестный тип СУБД")
    d = DIALECTS[kind]
    host = (p.get("host") or "localhost").strip()
    port = int(p.get("port") or d["port"])
    user, pwd = (p.get("user") or "").strip(), p.get("password") or ""
    db = (p.get("database") or d["db_default"]).strip()
    schema = (p.get("schema") or "").strip()
    try:
        mod = importlib.import_module(d["module"])
    except ImportError:
        raise ValueError(f"Не установлен драйвер {d['label']}: pip install {d['pip']}")
    label = f"{d['label']} {host}:{port}/{db}"

    if kind in PG_LIKE:
        if create_db:
            c0 = mod.connect(host=host, port=port, dbname="postgres", user=user, password=pwd, connect_timeout=connect_timeout)
            c0.autocommit = True
            cur = c0.cursor()
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db,))
            if not cur.fetchone():
                cur.execute('CREATE DATABASE "%s"' % db.replace('"', '""'))
            c0.close()
        opts = "-c statement_timeout=%d" % timeout_ms if purpose == "read" else "-c statement_timeout=0"
        if purpose == "read":
            opts += " -c default_transaction_read_only=on"
        conn = mod.connect(host=host, port=port, dbname=db, user=user, password=pwd, connect_timeout=connect_timeout, options=opts,
                           application_name="garda-stand")
        conn.autocommit = True
        schema = schema or "public"
    elif kind == "mysql":
        conn = mod.connect(host=host, port=port, user=user, password=pwd, connect_timeout=connect_timeout, charset="utf8mb4", autocommit=True,
                           read_timeout=max(1, timeout_ms // 1000) if purpose == "read" else None)
        if create_db or purpose == "write":
            conn.cursor().execute("CREATE DATABASE IF NOT EXISTS `%s` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci" % db.replace("`", "``"))
        conn.select_db(db)
        if purpose == "read":
            cursor = conn.cursor()
            try:
                cursor.execute("SET SESSION TRANSACTION READ ONLY")
                try:
                    cursor.execute("SET SESSION max_execution_time = %d" % timeout_ms)
                except Exception:
                    # MariaDB uses seconds and does not support max_execution_time.
                    cursor.execute("SET SESSION max_statement_time = %d" % max(1, timeout_ms // 1000))
            finally:
                close = getattr(cursor, "close", None)
                if close:
                    close()
        schema = db
    elif kind == "mssql":
        if create_db:
            c0 = mod.connect(server=host, port=str(port), user=user, password=pwd, database="master", login_timeout=connect_timeout, autocommit=True)
            c0.cursor().execute("IF DB_ID(%s) IS NULL EXEC('CREATE DATABASE [' + %s + ']')", (db, db.replace("]", "]]")))
            c0.close()
        conn = mod.connect(server=host, port=str(port), user=user, password=pwd, database=db, login_timeout=connect_timeout, autocommit=True,
                           timeout=(timeout_ms // 1000) if purpose == "read" else 0, charset="UTF-8")
        schema = schema or "dbo"
    elif kind == "oracle":
        conn = mod.connect(user=user, password=pwd, dsn=f"{host}:{port}/{db}", tcp_connect_timeout=connect_timeout)
        conn.autocommit = True
        if purpose == "read":
            conn.call_timeout = timeout_ms
        schema = (schema or user).upper()
    else:  # clickhouse
        settings = {"max_execution_time": timeout_ms // 1000, "readonly": 1} if purpose == "read" else {}
        conn = mod.get_client(host=host, port=port, username=user or "default", password=pwd, secure=port in (443, 8443, 9440),
                              connect_timeout=connect_timeout, send_receive_timeout=max(60, timeout_ms // 1000 + 5) if purpose == "read" else 3600,
                              settings=settings)
        if create_db or purpose == "write":
            conn.command("CREATE DATABASE IF NOT EXISTS `%s`" % db.replace("`", "``"))
        schema = db
    return Db(kind, conn, schema, db, label)
