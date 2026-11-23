# -*- coding: utf-8 -*-
"""
Генерация БД с ПДн в выбранной СУБД: фоновое задание с прогрессом для веб-интерфейса.

Порядок: подключение (при необходимости создание БД/схемы) -> удаление старых таблиц ->
создание таблиц с комментариями «ПДн: ФИО | Адрес | Паспорт» -> pii_catalog ->
параллельная загрузка (процессы) -> первичные и внешние ключи -> статистика -> объекты PostgreSQL.
"""
import multiprocessing as mp
import os, random, re, threading, time, traceback, uuid, zlib

from . import dialects, model

HERE = os.path.dirname(os.path.abspath(__file__))
JOBS, JOBS_LOCK = {}, threading.Lock()

# --------------------------------------------------------------- процессы
_W = {}


def _init(params, opts):
    # исключение в initializer заставляет Pool бесконечно перезапускать процесс — откладываем его до _work
    try:
        _W["db"] = dialects.connect(params, "write")
        _W["model"] = model.Model(opts)
        _W["opts"] = opts
    except Exception as ex:
        _W["error"] = ex


def _work(task):
    table, part, start, end, batch = task
    if "error" in _W:
        raise RuntimeError(f"Процесс загрузки не подключился к БД: {_W['error']}")
    m, db = _W["model"], _W["db"]
    spec = m.tables[table]
    names = [n for n, _ in spec["cols"]]
    types = [g.sql for _, g in spec["cols"]]
    r = random.Random(int(_W["opts"].get("seed", 42)) * 1_000_003 + zlib.crc32(f"{table}{part}".encode()))
    buf, done = [], 0
    for i in range(start, end):
        buf.append(m.gen_row(table, i, r))
        if len(buf) >= batch:
            db.insert(table, names, types, buf)
            done += len(buf)
            buf = []
    db.insert(table, names, types, buf)
    return table, end - start


# ----------------------------------------------------------------- задание
class Job:
    def __init__(self, params, opts):
        self.id = uuid.uuid4().hex[:12]
        self.params, self.opts = params, opts
        self.status, self.phase, self.error = "running", "Подготовка", None
        self.started, self.finished = time.time(), None
        self.rows_total = self.rows_done = 0
        self.tables_total = self.tables_done = 0
        self.log_lines, self.cancel_flag, self.pool = [], False, None
        self.result = None

    def log(self, msg):
        self.log_lines.append(time.strftime("%H:%M:%S ") + msg)
        del self.log_lines[:-400]

    def info(self):
        el = (self.finished or time.time()) - self.started
        return {"id": self.id, "status": self.status, "phase": self.phase, "error": self.error, "elapsed": round(el, 1),
                "rows_total": self.rows_total, "rows_done": self.rows_done, "tables_total": self.tables_total,
                "tables_done": self.tables_done, "speed": int(self.rows_done / el) if el > 0 else 0,
                "log": self.log_lines[-120:], "result": self.result,
                "target": {k: v for k, v in self.params.items() if k != "password"}}

    def cancel(self):
        self.cancel_flag = True  # пул останавливает поток задания (см. цикл загрузки)

    def check(self):
        if self.cancel_flag:
            raise InterruptedError("Остановлено пользователем")

    # ------------------------------------------------------------------
    def run(self):
        db = None
        try:
            db = self._run()
            self.status, self.phase = "done", "Готово"
            self.log(f"Готово: {self.rows_done:,} строк за {time.time() - self.started:.0f} с".replace(",", " "))
        except InterruptedError as ex:
            self.status, self.phase, self.error = "cancelled", "Остановлено", str(ex)
            self.log(str(ex))
        except Exception as ex:
            self.status, self.error = "error", (str(ex).strip().splitlines() or [type(ex).__name__])[0]
            self.log("ОШИБКА: " + self.error)
            traceback.print_exc()
        finally:
            self.finished = time.time()
            if db:
                db.close()

    def _run(self):
        o, p = self.opts, self.params
        kind = p["dialect"]
        self.phase = "Подключение"
        self.log(f"Подключение: {dialects.DIALECTS[kind]['label']} {p.get('host')}:{p.get('port')}")
        db = dialects.connect(p, "write", create_db=bool(o.get("create_db")))
        self.log(f"Сервер: {db.version()}; схема/БД: {db.schema}")
        db.ensure_schema()
        m = model.Model(o)
        names = list(m.tables)
        self.tables_total = len(names)
        self.rows_total = sum(s["rows"] for s in m.tables.values())
        if m.themes:
            self.log("Тематики: " + ", ".join(model.THEMES[t][0] for t in m.themes))
        self.log(f"Таблиц: {len(names)} (широких: {sum(1 for s in m.tables.values() if not s['base'])}); строк: {self.rows_total:,}".replace(",", " "))

        existing = {t["name"].lower() for t in db.tables()}
        clash = [t for t in names + ["pii_catalog"] if t in existing]
        if clash and not o.get("recreate"):
            raise RuntimeError(f"В схеме уже есть таблицы ({len(clash)} шт., например {clash[0]}). Включите «Пересоздать таблицы».")
        if clash:
            self.phase = "Удаление старых таблиц"
            for t in clash:
                self.check()
                db.drop_table(t)
            self.log(f"Удалено таблиц: {len(clash)}")

        self.phase = "Создание таблиц"
        catalog = m.catalog()
        cat_idx = {(t, c): cat for t, c, cat, _ in catalog}
        for t in names:
            self.check()
            s = m.tables[t]
            cols = [(n, g.sql, ("ПДн: " + cat_idx[(t, n)]) if (t, n) in cat_idx else None) for n, g in s["cols"]]
            db.create_table(t, s["comment"], cols)
        db.create_table("pii_catalog", "Каталог ПДн (эталон для проверки маскирования)",
                        [("table_name", "varchar(64)", None), ("column_name", "varchar(64)", None),
                         ("pii_category", "varchar(32)", None), ("pii_detail", "varchar(64)", None)], pk_inline=False)
        db.insert("pii_catalog", ["table_name", "column_name", "pii_category", "pii_detail"], ["varchar"] * 4,
                  [(db.norm(t), db.norm(c), cat, det) for t, c, cat, det in catalog])
        cnt = {}
        for _, _, cat, _ in catalog:
            cnt[cat] = cnt.get(cat, 0) + 1
        self.log("Создано таблиц: %d; колонок ПДн: %d (%s)" % (len(names), len(catalog), ", ".join(f"{k} — {v}" for k, v in cnt.items())))

        # ------------------------------------------------------- загрузка
        self.phase = "Загрузка данных"
        workers = max(1, min(int(o.get("workers") or 4), 32))
        chunk = max(5000, min(200_000, self.rows_total // (workers * 16) or 5000))
        batch = chunk if kind == "clickhouse" else (2000 if kind in ("oracle", "mysql") else 10000)
        tasks = []
        for t in names:
            n = m.tables[t]["rows"]
            for part, s in enumerate(range(1, n + 1, chunk)):
                tasks.append((t, part, s, min(s + chunk, n + 1), batch))
        tasks.sort(key=lambda x: -(x[3] - x[2]))
        left = {t: m.tables[t]["rows"] for t in names}
        self.log(f"Загрузка: заданий {len(tasks)}, процессов {workers}, порция {chunk:,} строк".replace(",", " "))
        ctx = mp.get_context("spawn")
        self.pool = ctx.Pool(workers, initializer=_init, initargs=(p, o))
        try:
            it, got = self.pool.imap_unordered(_work, tasks), 0
            while got < len(tasks):
                self.check()
                try:
                    t, n = it.next(timeout=0.5)
                except mp.TimeoutError:
                    continue
                got += 1
                self.rows_done += n
                left[t] -= n
                if left[t] <= 0:
                    self.tables_done += 1
                    self.log(f"{t}: {m.tables[t]['rows']:,} строк".replace(",", " "))
            self.pool.close()
        finally:
            self.pool.terminate()
            self.pool = None

        # --------------------------------------------- ключи и статистика
        if o.get("pk", True) and kind != "clickhouse":
            self.phase = "Первичные ключи"
            for t in names:
                self.check()
                db.add_pk(t)
            self.log("Первичные ключи созданы")
        if o.get("fk") and kind not in ("clickhouse", "greenplum"):
            self.phase = "Внешние ключи"
            fks = m.fks()
            for t, c, par in fks:
                self.check()
                db.add_fk(t, c, par)
            self.log(f"Внешние ключи: {len(fks)} (без проверки существующих строк)")
        self.phase = "Сбор статистики"
        for t in names + ["pii_catalog"]:
            self.check()
            try:
                db.analyze(t)
            except Exception as ex:
                self.log(f"Статистика {t}: {ex}")
        if o.get("pg_objects") and kind == "postgresql" and "manufacturing" in m.themes:
            self.phase = "Объекты БД (функции, представления, триггеры)"
            sql = open(os.path.join(HERE, "sql", "pg_objects.sql"), encoding="utf-8").read()
            sch = db.schema
            sql = re.sub(r"\bauto\.", sch + ".", sql)
            sql = sql.replace("schemaname = 'auto'", f"schemaname = '{sch}'").replace("'auto'::regnamespace", f"'{sch}'::regnamespace")
            sql = sql.replace("SCHEMA auto ", f'SCHEMA "{sch}" ').replace("search_path = auto,", f'search_path = "{sch}",')
            try:
                db.execute(sql)
                self.log("Функции, процедуры, представления и триггеры созданы")
            except Exception as ex:
                self.log("Объекты БД не созданы: " + (str(ex).splitlines() or [""])[0])
        self.result = {"schema": db.schema, "tables": len(names), "rows": self.rows_done, "pii_columns": len(catalog)}
        return db


def start(params, opts):
    with JOBS_LOCK:
        if any(j.status == "running" for j in JOBS.values()):
            raise RuntimeError("Генерация уже выполняется — дождитесь окончания или остановите её")
        job = Job(params, opts)
        JOBS[job.id] = job
    threading.Thread(target=job.run, daemon=True, name="gen-" + job.id).start()
    return job


def get(job_id):
    return JOBS.get(job_id)


def latest():
    return max(JOBS.values(), key=lambda j: j.started) if JOBS else None
