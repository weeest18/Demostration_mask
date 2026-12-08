# -*- coding: utf-8 -*-
"""Поиск ПДн: по именам колонок и по содержимому; импорт/экспорт каталога."""
import csv, io, json, re
from analysis import CATEGORIES, TOK, tok_ok, v_inn, v_snils, v_luhn, v_vin

NAME_HINTS = [  # (категория, регулярное выражение по имени колонки, уверенность)
    ("E-mail", r"e[-_]?mail|почт", .6),
    ("Телефон", r"phone|(^|_)tel(ephone)?($|_)|mobile|msisdn|телефон|(^|_)тел($|_)", .6),
    ("СНИЛС", r"snils|снилс", .6),
    ("ИНН", r"(^|_)inn($|_)|(^|_)инн($|_)", .6),
    ("Паспорт", r"passport|паспорт", .6),
    ("Водительское удостоверение", r"driver_?licen|licen[sc]e_?no|driving|водит.*удост", .6),
    ("Банковская карта", r"card(_?no|_?num(ber)?)?$|credit_?card|(^|_)pan($|_)|номер_?карты|expir", .55),
    ("Банковский счёт", r"account_?(no|num)|iban|расч[её]тн.*сч[её]т|bank_?acc", .55),
    ("VIN", r"(^|_)vin($|_)", .6),
    ("Госномер ТС", r"plate|reg_?number|госномер|reg_?plate", .6),
    ("IP-адрес", r"(^|_)ip(_?addr(ess)?)?($|_)", .55),
    ("Дата рождения", r"birth|(^|_)dob($|_)|born|рожд", .6),
    ("ФИО", r"last_?name|first_?name|middle_?name|sur_?name|patronymic|full_?name|(^|_)fio($|_)|фио|фамил|отчеств|holder|contact_?name|person_?name", .6),
    ("Адрес", r"addr|адрес|street|улиц|postal|zip_?code", .55),
    ("Логин / пароль", r"login|user_?name|passw|(^|_)pwd($|_)|hash$", .5),
    ("Здоровье", r"diagnos|health|disease|диагноз|болезн|sick", .5),
    ("Биометрия", r"biometr|fingerprint|face_?id|template_?hash", .6),
    ("Геолокация", r"(^|_)(lat|lon|lng|latitude|longitude)($|_)|geo", .5),
    ("Другое ПДн", r"(^|_)(gender|sex)($|_)|(^|_)пол($|_)|imei|(^|_)(pts|sts)($|_)|serial_?no", .5),
    ("Документ (файл)", r"scan|doc_?path|file_?name", .4),
    ("Свободный текст с ПДн", r"comment|notes?($|_)|remark|description|body|message|transcript|resume|text|коммент|примечан|описан|сообщен", .3),
]
_HINTS = [(c, re.compile(rx, re.I), conf) for c, rx, conf in NAME_HINTS]

_EMAIL = re.compile(r"^[\w.\-+]+@[\w\-]+(\.[\w\-]+)+$")
_PHONE = re.compile(r"^(\+7|8|7)?[\s\-]*\(?\d{3}\)?[\s\-]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}$")
_PHONE_INTL = re.compile(r"^\+\d[\d\s\-()]{9,16}$")
_PASSPORT = re.compile(r"^(\d{2} \d{2} \d{6}|\d{4} \d{6}|\d{2} \d{2})$")
_IP = re.compile(r"^(\d{1,3}\.){3}\d{1,3}$")
_PLATE = re.compile(r"^[АВЕКМНОРСТУХABEKMHOPCTYX]\d{3}[АВЕКМНОРСТУХABEKMHOPCTYX]{2}\d{2,3}$")
_FIO3 = re.compile(r"^[А-ЯЁ][а-яё]+ [А-ЯЁ][а-яё]+ [А-ЯЁ][а-яё]*(ович|евич|овна|евна|ична)$")
_ADDR_MARKS = [re.compile(x, re.I) for x in (r"\bг\.|\bгород\b", r"\bул\.|\bулица\b|пр-т|\bпр\.", r"\bд\.\s?\d|\bдом\b", r"\bкв\.", r"\b\d{6}\b")]
_DIG = lambda s: re.sub(r"\D", "", s)

DETECTORS = [  # (категория, функция по значению, минимальная доля, пояснение)
    ("E-mail", lambda s: bool(_EMAIL.match(s)), .6, "адреса e-mail"),
    ("СНИЛС", lambda s: v_snils(s) and len(_DIG(s)) == 11, .8, "СНИЛС с верной контрольной суммой"),
    ("ИНН", lambda s: v_inn(s) and s.isdigit(), .8, "ИНН с верной контрольной суммой"),
    ("Банковская карта", lambda s: v_luhn(s) and len(_DIG(s)) >= 13, .8, "номера карт (алгоритм Луна)"),
    ("VIN", v_vin, .8, "VIN с верной контрольной цифрой"),
    ("Телефон", lambda s: bool(_PHONE.match(s) or _PHONE_INTL.match(s)), .7, "телефонные номера"),
    ("Паспорт", lambda s: bool(_PASSPORT.match(s)), .7, "формат паспорта (серия/номер; совпадает с форматом ВУ)"),
    ("IP-адрес", lambda s: bool(_IP.match(s)) and all(int(x) < 256 for x in s.split(".")), .8, "IP-адреса"),
    ("Госномер ТС", lambda s: bool(_PLATE.match(s)), .7, "госномера ТС"),
    ("ФИО", lambda s: bool(_FIO3.match(s)), .6, "ФИО полностью (с отчеством)"),
    ("Адрес", lambda s: len(s) > 12 and sum(1 for m in _ADDR_MARKS if m.search(s)) >= 2, .5, "почтовые адреса"),
    ("Паспорт", lambda s: bool(re.fullmatch(r"\d{3}-\d{3}", s)), .8, "код подразделения (формат NNN-NNN)"),
]
NAME_ONLY = {"Паспорт", "Водительское удостоверение"}   # одинаковый формат значений — решает имя колонки


def suggest(col, ctype, vals):
    """vals — непустые строковые значения выборки. Возвращает {category, conf, reasons} или None."""
    low = col.lower()
    if low == "id":
        return None
    name_cat, name_conf = None, 0
    for c, rx, conf in _HINTS:
        if rx.search(low):
            name_cat, name_conf = c, conf
            break
    ratios, reasons = {}, {}
    n = len(vals)
    if n:
        for cat, fn, thr, why in DETECTORS:
            hit = sum(1 for v in vals if fn(v)) / n
            if hit >= thr:
                ratios[cat], reasons[cat] = hit, f"в {round(hit * 100)}% значений: {why}"
        avg_len = sum(len(v) for v in vals) / n
        if avg_len >= 25:
            hit = sum(1 for v in vals if any(rx.search(v) and any(tok_ok(k, t) for t in rx.findall(v))
                                             for k, rx in TOK.items() if k != "ИНН")) / n
            if hit >= 0.15:
                ratios["Свободный текст с ПДн"] = min(.95, .5 + hit)
                reasons["Свободный текст с ПДн"] = f"в {round(hit * 100)}% значений найдены телефоны, e-mail, паспорта и т.п."
    best = max(ratios, key=lambda c: ratios[c]) if ratios else None
    if best in NAME_ONLY and name_cat in NAME_ONLY:
        best = name_cat
        ratios.setdefault(best, ratios.get("Паспорт", 0))
    out = []
    if name_cat:
        if name_cat in ratios:
            out.append((name_cat, min(.99, .6 + .4 * ratios[name_cat]), ["имя колонки похоже", reasons.get(name_cat, "значения подтверждают")]))
        elif best is None or not n:
            out.append((name_cat, name_conf, ["имя колонки похоже; значения не проверены" if not n else "имя колонки похоже"]))
        else:
            out.append((name_cat, min(name_conf, .4), ["имя колонки похоже, но значения не подтверждают"]))
    if best and best != name_cat:
        out.append((best, .45 + .5 * ratios[best], [reasons[best]]))
    if not out:
        return None
    cat, conf, why = max(out, key=lambda x: x[1])
    if cat == "ИНН" and n and sum(1 for v in vals if len(_DIG(v)) == 10) / n >= 0.8:
        conf, why = min(conf, .45), why + ["10-значные ИНН — вероятно, организации, а не физические лица"]
    return {"category": cat, "conf": round(conf, 2), "reasons": why} if conf >= .4 else None


_CANON = [("ФИО", "ФИО"), ("Паспорт", "Паспорт"), ("ИНН", "ИНН"), ("СНИЛС", "СНИЛС"), ("Номер банковской карты", "Банковская карта"),
          ("Срок действия карты", "Банковская карта"), ("Банковская карта", "Банковская карта"), ("Номер банковского счёта", "Банковский счёт"),
          ("Банковский счёт", "Банковский счёт"), ("Водительское", "Водительское удостоверение"), ("Госномер", "Госномер ТС"), ("VIN", "VIN"),
          ("IP", "IP-адрес"), ("Логин", "Логин / пароль"), ("Хэш пароля", "Логин / пароль"), ("Состояние здоровья", "Здоровье"),
          ("Здоровье", "Здоровье"), ("Биометрия", "Биометрия"), ("Геолокация", "Геолокация"), ("Дата рождения", "Дата рождения"),
          ("Свободный текст", "Свободный текст с ПДн"), ("Файл со сканом", "Документ (файл)"), ("Документ", "Документ (файл)"),
          ("Телефон", "Телефон"), ("E-mail", "E-mail"), ("Адрес", "Адрес")]


def canon_category(label):
    label = (label or "").strip()
    if label in CATEGORIES:
        return label
    for prefix, cat in _CANON:
        if label.lower().startswith(prefix.lower()):
            return cat
    return "Другое ПДн"


def parse_catalog(text):
    """JSON ([{table,column,category}] | {table:{column:category}} | {"pii": ...}) или CSV table,column,category."""
    text = (text or "").lstrip("\ufeff").strip()
    items = []
    if text[:1] in "[{":
        data = json.loads(text)
        data = data.get("pii", data) if isinstance(data, dict) else data
        if isinstance(data, dict):
            for t, cols in data.items():
                if isinstance(cols, dict):
                    items += [(t, c, k) for c, k in cols.items()]
        else:
            items = [(d.get("table"), d.get("column"), d.get("category")) for d in data]
    else:
        dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;\t") if text else csv.excel
        for row in csv.reader(io.StringIO(text), dialect):
            if len(row) >= 2 and row[0].strip().lower() not in ("table", "table_name", "таблица"):
                items.append((row[0], row[1], row[2] if len(row) > 2 else ""))
    return [{"table": t.strip(), "column": c.strip(), "category": canon_category(k)} for t, c, k in items if t and c]
