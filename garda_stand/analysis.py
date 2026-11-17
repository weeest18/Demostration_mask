# -*- coding: utf-8 -*-
"""Диагностика маскирования: сравнение пар «исходное → после маскирования» по колонке."""
import json, re

CATEGORIES = ["ФИО", "Телефон", "E-mail", "Адрес", "ИНН", "СНИЛС", "Паспорт", "Водительское удостоверение",
              "Банковская карта", "Банковский счёт", "Дата рождения", "Госномер ТС", "VIN", "IP-адрес",
              "Логин / пароль", "Здоровье", "Биометрия", "Геолокация", "Документ (файл)",
              "Свободный текст с ПДн", "Другое ПДн"]
TOK = {
    "телефон": re.compile(r"(?:\+7|\b8)[\s\-]?\(?\d{3}\)?[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}\b"),
    "e-mail": re.compile(r"[\w.\-]+@[\w\-]+\.[a-zA-Z]{2,}"),
    "паспорт": re.compile(r"\b\d{2} \d{2} \d{6}\b"),
    "СНИЛС": re.compile(r"\b\d{3}-\d{3}-\d{3} \d{2}\b"),
    "номер карты": re.compile(r"\b\d{16}\b"),
    "ИНН": re.compile(r"\b\d{12}\b"),
    "VIN": re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b"),
    "ФИО": re.compile(r"\b[А-ЯЁ][а-яё]+ [А-ЯЁ][а-яё]+ [А-ЯЁ][а-яё]*(?:ович|евич|овна|евна|ична)\b"),
    "адрес": re.compile(r"г\. [А-ЯЁ][А-Яа-яЁё\- ]+, ул\. [А-ЯЁ][А-Яа-яЁё\- ]+, д\. \d+"),
}
# уточнения категории «Паспорт», у которых проверяется формат и сохранение символов
PASSPORT_FORMAT = {"", "серия", "номер", "код подразделения", "серия и номер"}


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
    if not 13 <= len(d) <= 19:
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


CHECKSUM = {"ИНН": v_inn, "СНИЛС": v_snils, "Банковская карта": v_luhn, "VIN": v_vin}
FORMAT_CATS = {"Телефон", "ИНН", "СНИЛС", "Паспорт", "Водительское удостоверение", "Банковская карта",
               "Банковский счёт", "Госномер ТС", "VIN"}
KEPT_CATS = FORMAT_CATS | {"E-mail", "ФИО", "Адрес", "Логин / пароль"}
ALGO = {
    "ФИО": "замена по словарям имён с сохранением пола; одно исходное значение всегда даёт одно и то же новое (детерминированно)",
    "Телефон": "замена цифр с сохранением формата номера",
    "E-mail": "генерация адреса из замаскированного ФИО на тестовом домене",
    "Адрес": "замена по справочнику (индекс, город, улица, дом, квартира) с сохранением структуры адреса",
    "ИНН": "генерация валидного ИНН (контрольные цифры) с сохранением кода региона",
    "СНИЛС": "генерация валидного СНИЛС с корректным контрольным числом",
    "Паспорт": "серия и номер — случайные значения в том же формате; кем выдан — значение из справочника; дата выдачи — сдвиг с сохранением допустимого возраста",
    "Водительское удостоверение": "случайные значения в том же формате",
    "Банковская карта": "замена с сохранением платёжной системы (BIN) и контрольной цифры по алгоритму Луна",
    "Банковский счёт": "случайные цифры с сохранением длины и балансового счёта",
    "Дата рождения": "случайный сдвиг на несколько месяцев с сохранением допустимого возраста",
    "Госномер ТС": "генерация номера по маске «буква, 3 цифры, 2 буквы, регион»",
    "VIN": "генерация валидного VIN (контрольная цифра); значение обязано совпадать во всех таблицах",
    "IP-адрес": "замена адресом из тестового диапазона",
    "Логин / пароль": "логин — шаблон «фамилия + число»; пароль/хэш — хэш случайного значения",
    "Здоровье": "замена случайным значением из справочника диагнозов",
    "Биометрия": "замена случайным шаблоном либо NULL по политике, если колонка не нужна системе",
    "Геолокация": "случайный сдвиг координат на несколько километров",
    "Документ (файл)": "замена имени файла шаблоном без персональных данных",
    "Свободный текст с ПДн": "поиск ПДн в тексте по шаблонам (телефон, e-mail, паспорт, СНИЛС, карта, VIN) и словарям ФИО и адресов; для JSON — по ключам",
    "Другое ПДн": "подберите алгоритм, сохраняющий формат и смысл значения",
}
ISSUES = {
    "NO_RULE": ("Правило маскирования не применяется", "Значения остались исходными. Добавьте правило маскирования для колонки."),
    "PARTIAL": ("Маскируется только часть строк", "Проверьте условия применения правила: фильтры, пустые и нестандартные значения, охват всех партиций и таблиц-источников."),
    "NULLED": ("Значения заменяются на NULL", "NULL нарушает NOT NULL и логику приложения. Если колонка нужна системе, выберите замену значением, а не обнуление."),
    "KEPT_CHARS": ("Сохраняется часть исходных символов", "Алгоритм оставляет начало или конец значения. Для карт это допустимо (последние 4 цифры), для остальных ПДн уберите сохранение символов."),
    "FORMAT": ("Нарушен формат значения", "Включите режим сохранения формата (format-preserving) или задайте маску по шаблону, чтобы приложения и проверки формата продолжали работать."),
    "CHECKSUM": ("Не сохраняется контрольная сумма", "Используйте алгоритм, который генерирует валидные значения (ИНН, СНИЛС, карта по Луну, VIN). Иначе приложения и ETL будут отклонять данные."),
    "COLLISION": ("Много повторяющихся значений", "Для уникальных полей нужна генерация без коллизий (детерминированный алгоритм). Иначе нарушатся уникальные индексы и связи."),
    "TEXT_LEAK": ("В тексте остались исходные ПДн", "Включите поиск ПДн внутри текста: шаблоны (телефон, e-mail, паспорт, СНИЛС, карта, VIN) и словари ФИО и адресов. Для JSON — маскирование по ключам."),
    "NODATA": ("Нет данных для сравнения", "В выборке нет непустых значений или записей с такими же ключами во второй базе. Повторите проверку с большей выборкой."),
}


def norm(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str) if isinstance(v, (dict, list)) else str(v)


def clip(v, n=160):
    s = norm(v) if v is not None else None
    return s if s is None or len(s) <= n else s[:n] + "…"


def _shape(s):
    return re.sub(r"[A-ZА-ЯЁ]", "A", re.sub(r"[a-zа-яё]", "a", re.sub(r"\d", "9", s)))


def _kept(a, b):
    x, y = re.sub(r"[\W_]", "", a), re.sub(r"[\W_]", "", b)
    m, pre, suf = min(len(x), len(y)), 0, 0
    while pre < m and x[pre] == y[pre]:
        pre += 1
    while suf < m - pre and x[-1 - suf] == y[-1 - suf]:
        suf += 1
    return pre + suf, len(x)


def tok_ok(name, tok):
    f = {"ИНН": v_inn, "СНИЛС": v_snils, "номер карты": v_luhn, "VIN": v_vin}.get(name)
    return f(tok) if f else True


def analyze_col(table, col, cat, pairs, extra=False, detail=""):
    n = len(pairs)
    out = {"table": table, "column": col, "category": cat, "detail": detail, "extra": extra, "compared": n, "changed": 0, "nulled": 0,
           "issues": [], "metrics": {}, "examples": [], "algo": ALGO.get(cat, ALGO["Другое ПДн"])}

    def add(code, sev, detail=None):
        out["issues"].append({"code": code, "sev": sev, "detail": detail})
    if n == 0:
        add("NODATA", "info")
        return out
    sa = [norm(x) for x, _ in pairs]
    sb = [None if y is None else norm(y) for _, y in pairs]
    changed = [(x, y) for x, y in zip(sa, sb) if x != y]
    nulled = sum(1 for y in sb if y is None)
    out["changed"], out["nulled"] = len(changed), nulled
    m, free = out["metrics"], (cat == "Свободный текст с ПДн" or extra)
    if free:
        found, total, leaked = {}, 0, 0
        for x, y in zip(sa, sb):
            for name, rx in TOK.items():
                if extra and name == "ИНН":
                    continue
                for tok in {t for t in rx.findall(x) if tok_ok(name, t)}:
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
            shaped = cat in FORMAT_CATS and not (cat == "Паспорт" and detail not in PASSPORT_FORMAT)
            if shaped:
                same = sum(1 for x, y in real if _shape(x) == _shape(y)) / len(real)
                m["shape_pct"] = round(same * 100)
                if same < 0.8:
                    add("FORMAT", "warn", f"формат сохранён у {round(same * 100)}%")
            vd = CHECKSUM.get(cat)
            if vd:
                ok_a = sum(1 for x in sa if vd(x)) / n
                nn = [y for y in sb if y is not None]
                ok_b = (sum(1 for y in nn if vd(y)) / len(nn)) if nn else 0
                m["valid_a"], m["valid_b"] = round(ok_a * 100), round(ok_b * 100)
                if ok_a >= 0.9 and ok_b < 0.5:
                    add("CHECKSUM", "warn", f"корректных значений: {round(ok_a * 100)}% → {round(ok_b * 100)}%")
            if cat in KEPT_CATS and (cat != "Паспорт" or detail in PASSPORT_FORMAT):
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
    out["examples"] = [[clip(x), clip(y)] for x, y in show]
    return out
