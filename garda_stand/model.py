# -*- coding: utf-8 -*-
"""
Модель синтетической БД промышленного предприятия (автопроизводитель) с ПДн:
~100 связанных таблиц (перенесено из gen_auto_pdn.py) + «широкие» таблицы на 30–40 колонок.
Все данные вымышленные.

Колонки описываются абстрактными типами (bigint, int, text, varchar(n), char(n), numeric(p,s),
date, timestamp, boolean, float8, inet, jsonb); dialects.py переводит их в типы конкретной СУБД.
Метки ПДн сведены к трём категориям: ФИО, Адрес, Паспорт (см. PII_MAP).
"""
import bisect, calendar, csv, functools, hashlib, io, json, random, zlib
from decimal import ROUND_HALF_UP, Decimal
from datetime import date, datetime, timedelta

# =============================== справочники ================================
M_NAMES = [("Александр", "Александрович", "Александровна"), ("Сергей", "Сергеевич", "Сергеевна"),
           ("Андрей", "Андреевич", "Андреевна"), ("Дмитрий", "Дмитриевич", "Дмитриевна"),
           ("Алексей", "Алексеевич", "Алексеевна"), ("Иван", "Иванович", "Ивановна"),
           ("Михаил", "Михайлович", "Михайловна"), ("Николай", "Николаевич", "Николаевна"),
           ("Владимир", "Владимирович", "Владимировна"), ("Павел", "Павлович", "Павловна"),
           ("Виктор", "Викторович", "Викторовна"), ("Игорь", "Игоревич", "Игоревна"),
           ("Олег", "Олегович", "Олеговна"), ("Юрий", "Юрьевич", "Юрьевна"),
           ("Евгений", "Евгеньевич", "Евгеньевна"), ("Василий", "Васильевич", "Васильевна"),
           ("Анатолий", "Анатольевич", "Анатольевна"), ("Максим", "Максимович", "Максимовна"),
           ("Роман", "Романович", "Романовна"), ("Денис", "Денисович", "Денисовна"),
           ("Артём", "Артёмович", "Артёмовна"), ("Константин", "Константинович", "Константиновна"),
           ("Геннадий", "Геннадьевич", "Геннадьевна"), ("Виталий", "Витальевич", "Витальевна"),
           ("Станислав", "Станиславович", "Станиславовна"), ("Борис", "Борисович", "Борисовна")]
F_NAMES = ["Анна", "Елена", "Ольга", "Наталья", "Татьяна", "Ирина", "Светлана", "Мария", "Екатерина",
           "Юлия", "Анастасия", "Марина", "Людмила", "Галина", "Надежда", "Валентина", "Оксана",
           "Виктория", "Дарья", "Алина", "Вера", "Любовь", "Полина"]
SUR_M = ["Иванов", "Смирнов", "Кузнецов", "Попов", "Васильев", "Петров", "Соколов", "Михайлов",
         "Новиков", "Фёдоров", "Морозов", "Волков", "Алексеев", "Лебедев", "Семёнов", "Егоров",
         "Павлов", "Козлов", "Степанов", "Николаев", "Орлов", "Андреев", "Макаров", "Никитин",
         "Захаров", "Зайцев", "Соловьёв", "Борисов", "Яковлев", "Григорьев", "Романов", "Воробьёв",
         "Сергеев", "Кузьмин", "Фролов", "Александров", "Дмитриев", "Королёв", "Гусев", "Киселёв",
         "Ильин", "Максимов", "Поляков", "Сорокин", "Виноградов", "Ковалёв", "Белов", "Медведев",
         "Антонов", "Тарасов", "Жуков", "Баранов", "Филиппов", "Комаров", "Давыдов", "Беляев",
         "Герасимов", "Богданов", "Осипов", "Сидоров", "Ковальчук", "Шевченко", "Мельник",
         "Чернышевский", "Белоусов", "Левицкий", "Подольский", "Заречный", "Мартынов", "Гончаров",
         "Крылов", "Рябов", "Бондаренко"]
CITIES = [("Москва", "77", 101000), ("Санкт-Петербург", "78", 190000), ("Казань", "16", 420000),
          ("Нижний Новгород", "52", 603000), ("Екатеринбург", "66", 620000), ("Новосибирск", "54", 630000),
          ("Самара", "63", 443000), ("Тольятти", "63", 445000), ("Ростов-на-Дону", "61", 344000),
          ("Краснодар", "23", 350000), ("Уфа", "02", 450000), ("Челябинск", "74", 454000),
          ("Омск", "55", 644000), ("Воронеж", "36", 394000), ("Пермь", "59", 614000),
          ("Волгоград", "34", 400000), ("Набережные Челны", "16", 423800), ("Ижевск", "18", 426000),
          ("Ульяновск", "73", 432000), ("Калининград", "39", 236000)]
STREETS = ["Ленина", "Советская", "Мира", "Центральная", "Молодёжная", "Школьная", "Садовая", "Лесная",
           "Новая", "Заводская", "Гагарина", "Пушкина", "Кирова", "Победы", "Комсомольская",
           "Октябрьская", "Набережная", "Южная", "Строителей", "Парковая"]
ISSUERS = ["ГУ МВД России по г. Москве", "ОУФМС России по Республике Татарстан",
           "ГУ МВД России по Самарской обл.", "ОВД Центрального р-на г. Санкт-Петербурга",
           "УМВД России по Свердловской обл.", "ТП УФМС России по Краснодарскому краю"]
DEPTS = ["Сборочный цех", "Сварочный цех", "Окрасочный цех", "Штамповочный цех", "ОТК", "Логистика",
         "Закупки", "Конструкторский отдел", "ИТ", "Бухгалтерия", "HR", "Продажи"]
POSITIONS = ["Сборщик", "Сварщик", "Маляр", "Оператор станка с ЧПУ", "Контролёр ОТК", "Инженер-конструктор",
             "Менеджер по закупкам", "Бухгалтер", "Начальник смены", "Специалист по кадрам",
             "Системный администратор", "Менеджер по продажам"]
MODELS = ["Седан С1", "Кроссовер К2", "Хэтчбек Х3", "Пикап П4", "Минивэн М5", "Электрокар Э6"]
COLORS = ["Белый", "Чёрный", "Серый", "Серебристый", "Синий", "Красный", "Зелёный"]
PLANTS = [("Завод «Север»", "Санкт-Петербург"), ("Завод «Волга»", "Тольятти"),
          ("Завод «Кама»", "Набережные Челны"), ("Завод «Урал»", "Екатеринбург"),
          ("Завод «Юг»", "Краснодар"), ("Завод «Сибирь»", "Новосибирск")]
WORKS = ["Плановое ТО", "Замена масла и фильтров", "Замена тормозных колодок", "Диагностика подвески",
         "Замена ремня ГРМ", "Развал-схождение", "Замена АКБ", "Ремонт кондиционера",
         "Замена свечей зажигания", "Шиномонтаж", "Кузовной ремонт"]
COMPLAINTS = ["стук в передней подвеске", "не заводится в мороз", "горит Check Engine",
              "вибрация руля на скорости", "течь масла", "скрип тормозов", "шум в коробке передач",
              "не работает мультимедиа", "посторонний запах в салоне"]
SUBJECTS = ["Вопрос по гарантии", "Жалоба на сервис", "Запрос на отзыв автомобиля", "Не пришёл ПТС",
            "Изменение контактных данных", "Проблема с рассрочкой", "Запись на ТО",
            "Возврат денег за допоборудование"]
CHANNELS = ["email", "phone", "web", "dealer", "chat"]
DOMAINS = ["mail.ru", "yandex.ru", "gmail.com", "rambler.ru", "bk.ru", "inbox.ru"]
DEFECTS = ["Царапина кузова", "Дефект сварного шва", "Неплотная посадка панели", "Неисправность проводки",
           "Течь жидкости", "Дефект лакокрасочного покрытия", "Люфт рулевого управления",
           "Ошибка ПО блока управления", "Дефект обивки салона"]
DIAGNOSES = ["J06.9 ОРВИ", "M54.5 Боль в нижней части спины", "I10 Гипертензия", "S61.0 Травма пальца",
             "H52.1 Миопия", "K29.7 Гастрит", "G56.0 Синдром запястного канала", "E11 Диабет 2 типа",
             "H90.3 Тугоухость", "Здоров"]
ORGW = ["Авто", "Метал", "Транс", "Пром", "Тех", "Сталь", "Волга", "Урал", "Сибирь", "Нева"]
ORGW2 = ["Деталь", "Снаб", "Комплект", "Сервис", "Групп", "Маш", "Логистик", "Инвест"]
BANKS = ["Банк «Столичный»", "Банк «Волжский»", "Промкредит", "Уралбанк", "Сибирский Торговый Банк"]
TR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщыэюя",
              ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r",
               "s", "t", "u", "f", "h", "ts", "ch", "sh", "sch", "y", "e", "yu", "ya"]))


def translit(s):
    return "".join(TR.get(c, "") for c in s.lower())


# ============================ ПДн-генераторы ================================
def fem(s):
    for suf, rep in (("ский", "ская"), ("цкий", "цкая"), ("ой", "ая")):
        if s.endswith(suf):
            return s[:-len(suf)] + rep
    return s + "а" if s.endswith(("ов", "ев", "ёв", "ин", "ын")) else s


def person(r):
    if r.random() < 0.5:
        return r.choice(SUR_M), r.choice(M_NAMES)[0], r.choice(M_NAMES)[1], "M"
    return fem(r.choice(SUR_M)), r.choice(F_NAMES), r.choice(M_NAMES)[2], "F"


def digits(r, n):
    return "".join(r.choice("0123456789") for _ in range(n))


def inn12(r, region):
    d = [int(c) for c in region + digits(r, 8)]
    d.append(sum(a * b for a, b in zip(d, (7, 2, 4, 10, 3, 5, 9, 4, 6, 8))) % 11 % 10)
    d.append(sum(a * b for a, b in zip(d, (3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8))) % 11 % 10)
    return "".join(map(str, d))


def inn10(r):
    d = [int(c) for c in r.choice(["77", "78", "16", "52", "66", "63"]) + digits(r, 7)]
    d.append(sum(a * b for a, b in zip(d, (2, 4, 10, 3, 5, 9, 4, 6, 8))) % 11 % 10)
    return "".join(map(str, d))


def snils(r):
    d = [int(c) for c in digits(r, 9)]
    s = sum(x * (9 - i) for i, x in enumerate(d))
    s = s if s < 100 else (0 if s in (100, 101) else s % 101)
    s = 0 if s == 100 else s
    n = "".join(map(str, d))
    return f"{n[:3]}-{n[3:6]}-{n[6:]} {s:02d}"


def luhn_card(r):
    d = [int(c) for c in r.choice(["220024", "427601", "546901", "220220"]) + digits(r, 9)]
    s = sum((x * 2 - 9 if x * 2 > 9 else x * 2) if i % 2 == 0 else x for i, x in enumerate(d))
    return "".join(map(str, d)) + str((10 - s % 10) % 10)


def phone(r):
    n = digits(r, 7)
    return f"+7 (9{digits(r, 2)}) {n[:3]}-{n[3:5]}-{n[5:]}"


def rdate(r, d1, d2):
    return d1 + timedelta(days=r.randrange((d2 - d1).days))


def email(r, ln, fn):
    return f"{translit(fn)[:1]}.{translit(ln)}{r.randrange(1, 9999)}@{r.choice(DOMAINS)}"


def address(r):
    c = r.choice(CITIES)
    return (f"{c[2] + r.randrange(0, 99)}, г. {c[0]}, ул. {r.choice(STREETS)}, "
            f"д. {r.randrange(1, 150)}, кв. {r.randrange(1, 300)}"), c


def reg_plate(r):
    L = "АВЕКМНОРСТУХ"
    return f"{r.choice(L)}{digits(r, 3)}{r.choice(L)}{r.choice(L)}{r.choice(['77', '78', '16', '63', '66', '50', '97', '123'])}"


# ---- VIN (детерминированно по id автомобиля, валидная контрольная цифра) ----
_TV = {**{str(i): i for i in range(10)}, **dict(zip("ABCDEFGH", range(1, 9))),
       **dict(zip("JKLMN", range(1, 6))), "P": 7, "R": 9, **dict(zip("STUVWXYZ", [2, 3, 4, 5, 6, 7, 8, 9]))}
_W = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)
_YC, _PC = "CDEFGHJKLMNPRS", "ABCDEFGHJKLMNPRSTUVWXYZ"


def vehicle_attrs(vid):
    serial, rest = vid % 1_000_000, vid // 1_000_000
    model, yi, pi = vid % len(MODELS), rest % 14, (rest // 14) % len(PLANTS)
    v = list(f"XDMZ{model}AAB0{_YC[yi]}{_PC[pi]}{serial:06d}")
    c = sum(_TV[ch] * w for ch, w in zip(v, _W)) % 11
    v[8] = "X" if c == 10 else str(c)
    return "".join(v), model, 2012 + yi, pi


# ===================== DSL: колонки и описание таблиц =======================
class G:
    """Генератор значения колонки + SQL-тип + метка ПДн + родитель (для FK)."""
    def __init__(s, f, sql="text", pii=None, parent=None, null=0.0):
        s.f, s.sql, s.pii, s.parent, s.null = f, sql, pii, parent, null

    def __call__(s, r, i, C, x):
        return None if (s.null and r.random() < s.null) else s.f(r, i, C, x)


def P(r, x):
    if "_p" not in x:
        x["_p"] = person(r)
    return x["_p"]


def A(r, x):
    if "_a" not in x:
        x["_a"] = address(r)
    return x["_a"]


def pp(r):
    ln, fn, mn, _ = person(r)
    a, _c = address(r)
    return dict(fio=f"{ln} {fn} {mn}", short=f"{ln} {fn[0]}.{mn[0]}.", phone=phone(r), email=email(r, ln, fn),
                pas=f"{digits(r, 2)} {digits(r, 2)} {digits(r, 6)}", snils=snils(r), addr=a,
                card=luhn_card(r), inn=inn12(r, "77"),
                bd=rdate(r, date(1950, 1, 1), date(2004, 1, 1)).strftime("%d.%m.%Y"))


def PT(fmt, **lists):
    """Текст-шаблон со вшитыми ПДн (неструктурированные данные)."""
    def f(r, i, C, x):
        d = pp(r)
        d["vin"] = vehicle_attrs(r.randrange(1, C["vehicles"] + 1))[0]
        for k, v in lists.items():
            d[k] = r.choice(v)
        return r.choice(fmt).format(**d) if isinstance(fmt, list) else fmt.format(**d)
    return G(f, "text", "Свободный текст с ПДн")


def FK(t, null=0.0):
    return G(lambda r, i, C, x: r.randrange(1, C[t] + 1), "bigint", parent=t, null=null)


def CH(vals, sql="text", null=0.0, pii=None):
    return G(lambda r, i, C, x: r.choice(vals), sql, pii, null=null)


def SEQ(vals):
    return G(lambda r, i, C, x: vals[(i - 1) % len(vals)], "text")


def INT(a, b, null=0.0):
    return G(lambda r, i, C, x: r.randrange(a, b + 1), "int", null=null)


def NUM(a, b, null=0.0):
    return G(lambda r, i, C, x: round(r.uniform(a, b), 2), "numeric(14,2)", null=null)


def DT(y1, y2, null=0.0, pii=None):
    d1, span = date(y1, 1, 1), (date(y2, 10, 1) - date(y1, 1, 1)).days
    return G(lambda r, i, C, x: d1 + timedelta(days=r.randrange(span)), "date", pii, null=null)


def TS(y1, y2, null=0.0):
    d1, span = datetime(y1, 1, 1), int((datetime(y2, 10, 1) - datetime(y1, 1, 1)).total_seconds())
    return G(lambda r, i, C, x: d1 + timedelta(seconds=r.randrange(span)), "timestamp", null=null)


def AFTER(col, lo, hi, unit="days", null=0.0):
    sql = "date" if unit == "days" else "timestamp"
    return G(lambda r, i, C, x: x[col] + timedelta(**{unit: r.randrange(lo, hi)}), sql, null=null)


def BOOL(p=0.5):
    return G(lambda r, i, C, x: r.random() < p, "boolean")


def F(fn, sql="text", pii=None):
    return G(fn, sql, pii)


@functools.lru_cache(maxsize=100_000)
def _cuts(blk, B, M, salt):
    r = random.Random(blk * 1_000_003 + salt)
    return (0, *sorted(r.sample(range(1, B), M - 1)), B)


def children(pid, B, M, salt):
    """id дочерних строк родителя pid (непрерывный диапазон)."""
    blk, j = divmod(pid - 1, M)
    c = _cuts(blk, B, M, salt)
    return range(blk * B + c[j] + 1, blk * B + c[j + 1] + 1)


def parent_of(cid, B, M, salt):
    blk, off = divmod(cid - 1, B)
    c = _cuts(blk, B, M, salt)
    return blk * M + bisect.bisect_right(c, off) - 1 + 1


# ---------------------------- связи между таблицами ----------------------------
# Каждая строка — функция только (таблица, id): Model.gen_row сеет генератор от них.
# Поэтому дочерняя таблица может вычислить строку родителя (Model.row) и взять из неё ФИО,
# даты, суммы — и всё остаётся согласованным при параллельной загрузке по частям.
END = date(2026, 10, 1)


def ROW(C, table, i):
    return C["__m"].row(table, i)


def REF(fk, table, field, fn=None, sql="text", pii=None, parent=None):
    """Значение поля field из строки родителя table с id = x[fk] (fn — преобразование)."""
    def f(r, i, C, x):
        pid = x[fk]
        if pid is None:
            return None
        v = ROW(C, table, pid)[field]
        return fn(v, r) if fn else v
    return G(f, sql, pii, parent)


def SELF(parent):
    """Связь 1:1: id строки = id родителя (используется вместе с derive=(parent, 1, 1))."""
    return G(lambda r, i, C, x: i, "bigint", parent=parent)


def CHILD(parent, B, M, salt):
    """Внешний ключ дочерней таблицы с derive=(parent, B, M): строки родителя — непрерывные блоки детей."""
    return G(lambda r, i, C, x: parent_of(i, B, M, salt), "bigint", parent=parent)


def as_date(v):
    return v.date() if isinstance(v, datetime) else v


def years_after(d, n):
    return as_date(d) + timedelta(days=round(365.25 * n))


def rdate_between(r, lo, hi=END):
    lo, hi = as_date(lo), as_date(hi)
    return lo if lo >= hi else lo + timedelta(days=r.randrange((hi - lo).days + 1))


def rts_between(r, lo, hi=END):
    lo = lo if isinstance(lo, datetime) else datetime.combine(lo, datetime.min.time())
    hi = hi if isinstance(hi, datetime) else datetime.combine(hi, datetime.min.time())
    return lo if lo >= hi else lo + timedelta(seconds=r.randrange(int((hi - lo).total_seconds()) + 1))


def add_months(d, k):
    d = as_date(d)
    y, m = divmod(d.month - 1 + k, 12)
    y, m = d.year + y, m + 1
    return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))


def pct(v, rate):
    """Денежная доля без ошибок float: округление до копейки «половина вверх», как ROUND в СУБД."""
    return float((Decimal(str(v)) * Decimal(str(rate))).quantize(Decimal("0.01"), ROUND_HALF_UP))


def money_sum(vals):
    return float(sum((Decimal(str(v)) for v in vals), Decimal(0)))


def pick(r, C, table, pred, tries=300):
    """Случайная строка table, удовлетворяющая pred(row): сначала случайные попытки, затем просмотр подряд."""
    n = C[table]
    for _ in range(tries):
        j = r.randrange(1, n + 1)
        if pred(ROW(C, table, j)):
            return j
    start = r.randrange(1, n + 1)
    for k in range(n):
        j = (start + k - 1) % n + 1
        if pred(ROW(C, table, j)):
            return j
    return None


def DATE_AFTER(fk, table, col, years=0, lo=None, hi=END, sql="date", pii=None, null=0.0):
    """Дата не раньше даты/времени col родителя (+years лет) и не раньше lo, не позже hi."""
    def f(r, i, C, x):
        if null and r.random() < null:
            return None
        base = ROW(C, table, x[fk])[col]
        if base is None:
            return None
        start = years_after(base, years) if years else as_date(base)
        if lo and as_date(lo) > start:
            start = as_date(lo)
        return rdate_between(r, start, hi) if sql == "date" else rts_between(r, start, hi)
    return G(f, sql, pii)


def latin(ln, fn):
    return f"{translit(fn).upper()} {translit(ln).upper()}"


def short(ln, fn, mn):
    return f"{ln} {fn[0]}.{mn[0]}."


def split_sum(total, n, k, r_seed):
    """k-я из n частей суммы total (последняя — остаток, чтобы сумма сошлась до копейки)."""
    base = round(total / n, 2)
    return round(total - base * (n - 1), 2) if k == n - 1 else base


def DEPCODE(r, i, C, x):
    return f"{digits(r, 3)}-{digits(r, 3)}"


def ORGNAME(r, i, C, x):
    return f"{r.choice(['ООО', 'АО', 'ЗАО', 'ПАО'])} «{r.choice(ORGW)}{r.choice(ORGW2)}»"


# --- ПДн-колонки (метки попадают в pii_catalog и COMMENT ON COLUMN) ---
LN = G(lambda r, i, C, x: P(r, x)[0], "text", "ФИО (фамилия)")
FN = G(lambda r, i, C, x: P(r, x)[1], "text", "ФИО (имя)")
MN = G(lambda r, i, C, x: P(r, x)[2], "text", "ФИО (отчество)")
SEX = G(lambda r, i, C, x: P(r, x)[3], "char(1)", "Пол")
FIO = G(lambda r, i, C, x: " ".join(P(r, x)[:3]), "text", "ФИО (полное)")
FIOLAT = G(lambda r, i, C, x: f"{translit(P(r, x)[1]).upper()} {translit(P(r, x)[0]).upper()}", "text", "ФИО (латиница)")
INN = G(lambda r, i, C, x: inn12(r, A(r, x)[1][1]), "varchar(12)", "ИНН физлица")
SNILS = G(lambda r, i, C, x: snils(r), "varchar(14)", "СНИЛС")
PSER = G(lambda r, i, C, x: f"{digits(r, 2)} {digits(r, 2)}", "varchar(5)", "Паспорт (серия)")
PNUM = G(lambda r, i, C, x: digits(r, 6), "varchar(6)", "Паспорт (номер)")
PISS = G(lambda r, i, C, x: r.choice(ISSUERS), "text", "Паспорт (кем выдан)")
DLIC = G(lambda r, i, C, x: f"{digits(r, 2)} {digits(r, 2)} {digits(r, 6)}", "varchar(14)", "Водительское удостоверение")
PHONE = G(lambda r, i, C, x: phone(r), "varchar(20)", "Телефон")
EMAIL = G(lambda r, i, C, x: email(r, P(r, x)[0], P(r, x)[1]), "text", "E-mail")
ADDR = G(lambda r, i, C, x: A(r, x)[0], "text", "Адрес")
CITY = G(lambda r, i, C, x: A(r, x)[1][0], "text")
CARD = G(lambda r, i, C, x: luhn_card(r), "varchar(16)", "Номер банковской карты")
ACCT = G(lambda r, i, C, x: digits(r, 20), "varchar(20)", "Номер банковского счёта")
PLATE = G(lambda r, i, C, x: reg_plate(r), "varchar(12)", "Госномер ТС")
IP = G(lambda r, i, C, x: f"{r.choice([10, 37, 62, 85, 94, 176, 188])}.{r.randrange(256)}.{r.randrange(256)}.{r.randrange(1, 255)}",
       "inet", "IP-адрес")
LOGIN = G(lambda r, i, C, x: translit(P(r, x)[0]) + str(r.randrange(1000)), "text", "Логин")
PWDH = G(lambda r, i, C, x: hashlib.md5(str(r.random()).encode()).hexdigest(), "char(32)", "Хэш пароля")
IMEI = G(lambda r, i, C, x: digits(r, 15), "varchar(15)", "IMEI устройства")
LAT = G(lambda r, i, C, x: round(r.uniform(43, 60), 6), "float8", "Геолокация")
LON = G(lambda r, i, C, x: round(r.uniform(20, 80), 6), "float8", "Геолокация")
HEALTH = G(lambda r, i, C, x: r.choice(DIAGNOSES), "text", "Состояние здоровья")
BIOHASH = G(lambda r, i, C, x: hashlib.sha1(str(r.random()).encode()).hexdigest(), "char(40)", "Биометрия (шаблон)")
SEQNO = lambda p: G(lambda r, i, C, x: f"{p}-{i:09d}", "text")
INN_ORG = G(lambda r, i, C, x: inn10(r), "varchar(10)")
ORG = G(ORGNAME, "text")


def BIRTH(y1=1945, y2=2007):
    return DT(y1, y2, pii="Дата рождения")


def PDATE(y1=2000, y2=2025):
    return DT(y1, y2, pii="Паспорт (дата выдачи)")


def VINOF(col):
    return G(lambda r, i, C, x: vehicle_attrs(x[col])[0], "char(17)", "VIN")


def PASS_ISSUE(fk, table):
    """Дата выдачи паспорта: не раньше 14 лет владельца."""
    return DATE_AFTER(fk, table, "birth_date", years=14, lo=date(1997, 1, 1), pii="Паспорт (дата выдачи)")


def HOLDER(fk, table):
    """Держатель карты латиницей — тот же человек, что в родительской строке."""
    return G(lambda r, i, C, x: latin(ROW(C, table, x[fk])["last_name"], ROW(C, table, x[fk])["first_name"]), "text", "ФИО (латиница)")


def FIO_OF(fk, table, pii="ФИО (полное)"):
    return G(lambda r, i, C, x: " ".join(ROW(C, table, x[fk])[k] for k in ("last_name", "first_name", "middle_name")), "text", pii)


def SHORT_OF(fk, table):
    return G(lambda r, i, C, x: short(*(ROW(C, table, x[fk])[k] for k in ("last_name", "first_name", "middle_name"))), "text", "ФИО (сокращённое)")


TABLES = {}
# тематики БД: ключ -> (название, описание); таблицы регистрируются в текущей тематике
THEMES = {
    "manufacturing": ("Производство", "Автопроизводитель: HR, клиенты, дилеры, продажи, сервис, производство, снабжение, телематика"),
    "finance": ("Финансы", "Финансовая группа: брокерское обслуживание, страхование, лизинг, микрозаймы, НПФ, бухгалтерия"),
    "bank": ("Банк", "Розничный и корпоративный банк: клиенты, KYC/AML, счета, карты, операции, кредиты, ипотека, вклады, ДБО"),
    "ecommerce": ("Интернет-магазин", "Маркетплейс: покупатели, адреса доставки, сохранённые карты, корзины, заказы, оплаты, "
                                      "доставка и курьеры, возвраты, отзывы, продавцы, клик-стрим"),
}
_THEME = ["manufacturing"]


def theme(key):
    _THEME[0] = key


def T(name, comment, w=0.0, fixed=0, cols=(), derive=None):
    """derive=(родитель, num, den): строк = строк_родителя * num / den (родитель округляется до кратного den).
    Используется для дочерних таблиц, чьи строки однозначно вычисляются из id родителя (позиции заказа и т.п.)."""
    if name in TABLES:
        raise ValueError(f"Таблица {name} уже описана в тематике {TABLES[name]['theme']}")
    TABLES[name] = dict(comment=comment, w=w, fixed=fixed, theme=_THEME[0], derive=derive,
                        cols=[("id", G(lambda r, i, C, x: i, "bigint"))] + list(cols))


def D(name, comment, vals, extra=()):
    T(name, comment, fixed=len(vals), cols=[("name", SEQ(vals))] + list(extra))


# ============================== СПРАВОЧНИКИ ================================
theme("manufacturing")
D("countries", "Страны", ["Россия", "Беларусь", "Казахстан", "Китай", "Германия", "Япония", "Южная Корея", "Турция", "Италия", "Чехия"])
D("regions", "Регионы РФ", ["Москва", "Санкт-Петербург", "Республика Татарстан", "Нижегородская обл.", "Свердловская обл.", "Новосибирская обл.", "Самарская обл.", "Ростовская обл.", "Краснодарский край", "Республика Башкортостан", "Челябинская обл.", "Омская обл.", "Воронежская обл.", "Пермский край", "Волгоградская обл."])
D("currencies", "Валюты", ["RUB", "USD", "EUR", "CNY", "KZT", "BYN"])
D("payment_methods", "Способы оплаты", ["Наличные", "Банковская карта", "Безналичный расчёт", "Кредит", "Рассрочка", "Trade-in", "СБП"])
D("order_statuses", "Статусы заказов", ["Новый", "В работе", "Ожидает запчасти", "Готов к выдаче", "Закрыт", "Отменён"])
D("service_types", "Виды сервисных работ", WORKS)
D("ticket_categories", "Категории обращений", SUBJECTS)
D("defect_types", "Типы дефектов", DEFECTS)
D("part_categories", "Категории запчастей", ["Двигатель", "Трансмиссия", "Подвеска", "Тормозная система", "Кузов", "Электрика", "Салон", "Расходники", "Шины и диски"])
D("engine_types", "Типы двигателей", ["Бензин 1.6", "Бензин 2.0", "Дизель 2.2", "Гибрид", "Электро", "Бензин 1.4 Turbo"])
D("colors", "Цвета кузова", COLORS)
D("departments", "Подразделения", DEPTS)
D("positions", "Должности", POSITIONS)
D("vehicle_models", "Модели автомобилей", MODELS)
D("shift_types", "Типы смен", ["Дневная", "Вечерняя", "Ночная"])
D("document_types", "Типы документов", ["Паспорт РФ", "Водительское удостоверение", "СНИЛС", "ИНН", "ПТС", "СТС", "Договор купли-продажи", "Согласие на обработку ПДн"])
D("consent_types", "Типы согласий на обработку ПДн", ["Обработка ПДн", "Маркетинговые рассылки", "Передача данных партнёрам", "Телематика и геолокация", "Запись звонков"])
D("insurance_companies", "Страховые компании", ["СтрахоГарант", "АльфаПолис", "РосЩит", "Вега Страхование", "ГородСтрах"])
D("leave_types", "Виды отпусков", ["Ежегодный отпуск", "Отпуск без сохранения з/п", "Учебный отпуск", "Декретный отпуск", "Донорский день"])
D("training_courses", "Курсы обучения", ["Охрана труда", "Пожарная безопасность", "Работа на станках с ЧПУ", "Сварочные работы", "Информационная безопасность", "Первая помощь", "Системы менеджмента качества"])
D("dtc_codes", "Коды неисправностей (DTC)", ["P0300", "P0420", "P0171", "P0301", "P0442", "U0100", "B1000", "C0035", "P0128", "P0500"])
T("plants", "Заводы", fixed=len(PLANTS), cols=[("name", G(lambda r, i, C, x: PLANTS[i - 1][0])), ("city", G(lambda r, i, C, x: PLANTS[i - 1][1]))])
T("vehicle_trims", "Комплектации", fixed=24, cols=[
    ("model_id", G(lambda r, i, C, x: (i - 1) % 6 + 1, "bigint", parent="vehicle_models")),
    ("name", G(lambda r, i, C, x: ["Base", "Comfort", "Style", "Premium"][((i - 1) // 6) % 4])),
    ("base_price", G(lambda r, i, C, x: 900000 + ((i - 1) % 6) * 250000 + ((i - 1) // 6) * 180000, "int"))])

# ================================== HR =====================================
T("employees", "Сотрудники", 0.3, cols=[
    ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("gender", SEX), ("birth_date", BIRTH(1960, 2005)),
    ("inn", INN), ("snils", SNILS), ("phone", PHONE), ("email", EMAIL), ("address", ADDR),
    ("plant_id", FK("plants")), ("department_id", FK("departments")), ("position_id", FK("positions")),
    ("hire_date", G(lambda r, i, C, x: rdate_between(r, max(years_after(x["birth_date"], 18), date(2000, 1, 1))), "date")),
    ("salary", INT(45000, 350000)),
    ("status", CH(["active", "active", "active", "dismissed", "on_leave"])), ("updated_at", TS(2023, 2026))])
T("employee_passports", "Паспортные данные сотрудников", derive=("employees", 1, 1), cols=[
    ("employee_id", SELF("employees")), ("series", PSER), ("number_", PNUM), ("issued_by", PISS),
    ("issue_date", PASS_ISSUE("employee_id", "employees")), ("dept_code", G(DEPCODE, "varchar(7)", "Паспорт (код подразделения)"))])
T("employee_bank_accounts", "Банковские реквизиты сотрудников", 0.3, cols=[
    ("employee_id", FK("employees")), ("bank_name", CH(BANKS)), ("account_no", ACCT), ("card_no", CARD)])
T("employee_medical_checks", "Медосмотры (специальная категория ПДн)", 0.6, cols=[
    ("employee_id", FK("employees")), ("check_date", DATE_AFTER("employee_id", "employees", "hire_date")),
    ("clinic", CH(["Поликлиника №1", "МедЦентр «Здоровье»", "Медсанчасть завода"])),
    ("diagnosis", HEALTH), ("fit_for_work", BOOL(0.93)), ("doctor_name", FIO)])
T("employee_payroll", "Расчётные листки", 2.0, cols=[
    ("employee_id", FK("employees")),
    ("period_start", G(lambda r, i, C, x: rdate_between(r, max(ROW(C, "employees", x["employee_id"])["hire_date"], date(2018, 1, 1))).replace(day=1), "date")),
    ("gross", G(lambda r, i, C, x: round(ROW(C, "employees", x["employee_id"])["salary"] * r.uniform(0.85, 1.35), 2), "numeric(14,2)")),
    ("tax", G(lambda r, i, C, x: pct(x["gross"], "0.13"), "numeric(14,2)")),
    ("net", G(lambda r, i, C, x: round(x["gross"] - x["tax"], 2), "numeric(14,2)")),
    ("card_no", CARD)])
T("employee_timesheets", "Табель учёта рабочего времени", 3.0, cols=[
    ("employee_id", FK("employees")), ("work_date", DATE_AFTER("employee_id", "employees", "hire_date", lo=date(2022, 1, 1))),
    ("hours", INT(4, 12)), ("shift_type_id", FK("shift_types"))])
T("employee_vacations", "Отпуска", 0.5, cols=[
    ("employee_id", FK("employees")), ("leave_type_id", FK("leave_types")),
    ("date_from", DATE_AFTER("employee_id", "employees", "hire_date", years=0.5, lo=date(2018, 1, 1))),
    ("date_to", AFTER("date_from", 5, 28)), ("order_no", SEQNO("ПР"))])
T("employee_sick_leaves", "Больничные листы", 0.4, cols=[
    ("employee_id", FK("employees")), ("sick_leave_no", G(lambda r, i, C, x: digits(r, 12), "varchar(12)", "Номер больничного листа")),
    ("diagnosis", HEALTH), ("date_from", DATE_AFTER("employee_id", "employees", "hire_date", lo=date(2018, 1, 1))),
    ("date_to", AFTER("date_from", 3, 21))])
T("employee_trainings", "Обучение сотрудников", 0.6, cols=[
    ("employee_id", FK("employees")), ("course_id", FK("training_courses")),
    ("completed_at", DATE_AFTER("employee_id", "employees", "hire_date", lo=date(2018, 1, 1))), ("certificate_no", SEQNO("СР"))])
T("employee_family", "Члены семьи сотрудников", 0.5, cols=[
    ("employee_id", FK("employees")), ("relative_fio", FIO), ("relation", CH(["супруг(а)", "ребёнок", "мать", "отец"])),
    ("birth_date", BIRTH(1930, 2022)), ("phone", PHONE)])
T("employee_biometrics", "Биометрические шаблоны (СКУД)", 0.3, cols=[
    ("employee_id", FK("employees")), ("kind", CH(["face", "fingerprint"])), ("template_hash", BIOHASH), ("enrolled_at", TS(2019, 2026))])
T("employee_tax_certs", "Справки 2-НДФЛ", 0.4, cols=[
    ("employee_id", FK("employees")),
    ("tax_year", G(lambda r, i, C, x: r.randint(min(2025, max(2015, ROW(C, "employees", x["employee_id"])["hire_date"].year)), 2025), "int")),
    ("income", G(lambda r, i, C, x: round(ROW(C, "employees", x["employee_id"])["salary"] * 12 * r.uniform(0.9, 1.3), 2), "numeric(14,2)")),
    ("tax_withheld", G(lambda r, i, C, x: pct(x["income"], "0.13"), "numeric(14,2)")),
    ("inn", REF("employee_id", "employees", "inn", sql="varchar(12)", pii="ИНН физлица")),
    ("snils", REF("employee_id", "employees", "snils", sql="varchar(14)", pii="СНИЛС"))])
T("employee_loans", "Займы сотрудникам", 0.1, cols=[
    ("employee_id", FK("employees")), ("amount", NUM(20000, 500000)),
    ("issued_at", DATE_AFTER("employee_id", "employees", "hire_date", years=0.5, lo=date(2018, 1, 1))), ("account_no", ACCT)])
T("candidates", "Кандидаты (рекрутинг)", 0.8, cols=[
    ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("birth_date", BIRTH(1960, 2004)), ("phone", PHONE), ("email", EMAIL),
    ("city", CITY), ("desired_salary", INT(40000, 300000)), ("source", CH(["hh.ru", "сайт", "рекомендация", "ярмарка вакансий"])),
    ("resume", PT("{fio}, {bd} г.р. Проживаю: {addr}. Тел.: {phone}, e-mail: {email}. Опыт работы: {exp}.",
                  exp=["5 лет на сборке", "сварщик 6 разряда", "инженер-технолог 8 лет", "логист 3 года", "бухгалтер 10 лет"]))])
T("interviews", "Собеседования", 0.5, cols=[
    ("candidate_id", FK("candidates")), ("interviewer_id", FK("employees")), ("held_at", TS(2020, 2026)),
    ("result", CH(["принят", "отказ", "резерв"])),
    ("comment", PT("Собеседование с {fio}: {res}. Контакт: {phone}.", res=["сильный кандидат", "не хватает опыта", "рекомендую к найму"]))])
T("badge_access_events", "События СКУД (проходная)", 6.0, cols=[
    ("employee_id", FK("employees")), ("badge_no", G(lambda r, i, C, x: digits(r, 10), "varchar(10)", "Номер пропуска")),
    ("door", CH(["КПП-1", "КПП-2", "Цех-1", "Цех-2", "Склад", "Офис"])), ("direction", CH(["in", "out"])), ("ts", TS(2023, 2026))])
T("visitors", "Посетители предприятия", 0.6, cols=[
    ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("passport_series", PSER), ("passport_no", PNUM),
    ("phone", PHONE), ("car_plate", PLATE), ("host_employee_id", FK("employees")), ("visit_date", DT(2022, 2026)),
    ("purpose", CH(["Переговоры", "Аудит", "Доставка", "Собеседование", "Экскурсия"]))])
T("work_accidents", "Несчастные случаи на производстве", 0.1, cols=[
    ("employee_id", FK("employees")), ("event_date", DT(2015, 2026)), ("severity", CH(["лёгкая", "средняя", "тяжёлая"])),
    ("description", PT("Сотрудник {fio}, {bd} г.р., СНИЛС {snils}, получил травму: {inj}.", inj=["ушиб руки", "порез", "ожог", "падение с высоты"]))])

# =============================== КЛИЕНТЫ ===================================
T("customers", "Клиенты (физлица)", 3.0, cols=[
    ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("gender", SEX), ("birth_date", BIRTH()),
    ("inn", INN), ("snils", SNILS), ("phone", PHONE), ("email", EMAIL), ("address", ADDR), ("city", CITY),
    ("registered_at", TS(2012, 2026)), ("notes", PT(["", "Предпочитаемый способ связи: телефон. Доп. контакт: {phone}.", "Связь через {fio}, тел. {phone}"])),
    ("updated_at", TS(2023, 2026))])
T("customer_passports", "Паспорта клиентов", derive=("customers", 1, 1), cols=[
    ("customer_id", SELF("customers")), ("series", PSER), ("number_", PNUM), ("issued_by", PISS),
    ("issue_date", PASS_ISSUE("customer_id", "customers")), ("dept_code", G(DEPCODE, "varchar(7)", "Паспорт (код подразделения)"))])
T("customer_driver_licenses", "Водительские удостоверения клиентов", 2.0, cols=[
    ("customer_id", FK("customers")), ("license_no", DLIC), ("category", CH(["B", "B,C", "A,B", "B,BE"])),
    ("issue_date", DATE_AFTER("customer_id", "customers", "birth_date", years=18, lo=date(2006, 1, 1), hi=date(2026, 9, 1))),
    ("valid_till", G(lambda r, i, C, x: years_after(x["issue_date"], 10), "date"))])
T("customer_addresses", "Адреса клиентов", 2.5, cols=[
    ("customer_id", FK("customers")), ("kind", CH(["регистрация", "проживание", "доставка"])), ("address", ADDR), ("city", CITY), ("is_primary", BOOL(0.5))])
T("customer_contacts", "Контакты клиентов", 2.5, cols=[
    ("customer_id", FK("customers")), ("kind", CH(["мобильный", "рабочий", "домашний", "доверенное лицо"])), ("phone", PHONE), ("contact_fio", FIO), ("preferred", BOOL(0.3))])
T("customer_bank_cards", "Карты клиентов", 2.5, cols=[
    ("customer_id", FK("customers")), ("card_no", CARD), ("holder_name", HOLDER("customer_id", "customers")),
    ("expiry", G(lambda r, i, C, x: f"{r.randrange(1, 13):02d}/{r.randrange(26, 32)}", "varchar(5)", "Срок действия карты"))])
T("customer_consents", "Согласия на обработку ПДн", 3.0, cols=[
    ("customer_id", FK("customers")), ("consent_type_id", FK("consent_types")),
    ("given_at", DATE_AFTER("customer_id", "customers", "registered_at", sql="timestamp")), ("ip_address", IP),
    ("revoked_at", G(lambda r, i, C, x: rts_between(r, x["given_at"]) if r.random() < 0.1 else None, "timestamp"))])
T("customer_loyalty", "Программа лояльности", 1.5, cols=[
    ("customer_id", FK("customers")), ("card_no", G(lambda r, i, C, x: digits(r, 12), "varchar(12)")), ("points", INT(0, 90000)),
    ("loyalty_level", CH(["Basic", "Silver", "Gold", "Platinum"])), ("joined_at", DT(2015, 2026))])
T("customer_feedback", "Отзывы клиентов", 1.5, cols=[
    ("customer_id", FK("customers")), ("rating", INT(1, 5)), ("created_at", DATE_AFTER("customer_id", "customers", "registered_at", sql="timestamp")),
    ("comment", G(lambda r, i, C, x: f"Отзыв от {short(*(ROW(C, 'customers', x['customer_id'])[k] for k in ('last_name', 'first_name', 'middle_name')))} "
                                     f"({ROW(C, 'customers', x['customer_id'])['phone']}): " + r.choice(["всё отлично", "долго ждал запчасти",
                                     "хамство на ресепшене", "рекомендую сервис", "цены завышены"]), "text", "Свободный текст с ПДн"))])
T("customer_document_scans", "Сканы документов клиентов", 2.0, cols=[
    ("customer_id", FK("customers")), ("document_type_id", FK("document_types")),
    ("file_name", G(lambda r, i, C, x: f"scan_{translit(P(r, x)[0])}_{i}.pdf", "text", "Файл со сканом документа")),
    ("file_hash", G(lambda r, i, C, x: hashlib.md5(str(i).encode()).hexdigest(), "char(32)")), ("uploaded_at", TS(2018, 2026))])
T("leads", "Лиды", 1.5, cols=[
    ("last_name", LN), ("first_name", FN), ("phone", PHONE), ("email", EMAIL), ("model_id", FK("vehicle_models")), ("created_at", TS(2020, 2026)),
    ("source", CH(["сайт", "соцсети", "шоурум", "звонок"])),
    ("comment", PT("Интересует {model}. Связаться с {fio} по тел. {phone}.", model=MODELS))])
T("marketing_campaigns", "Маркетинговые кампании", fixed=500, cols=[
    ("name", G(lambda r, i, C, x: f"Кампания {i}: {r.choice(['Весна', 'Лето', 'Осень', 'Зима'])} {r.randrange(2018, 2027)}")),
    ("start_date", DT(2018, 2026)), ("end_date", AFTER("start_date", 7, 90)), ("channel", CH(["email", "sms", "push", "печать"])), ("budget", NUM(50000, 5000000))])
T("campaign_recipients", "Получатели рассылок", 4.0, cols=[
    ("campaign_id", FK("marketing_campaigns")), ("customer_id", FK("customers")), ("email", EMAIL), ("phone", PHONE),
    ("sent_at", TS(2018, 2026)), ("opened", BOOL(0.3))])
T("newsletter_subscriptions", "Подписки на рассылку", 1.0, cols=[
    ("customer_id", FK("customers")), ("email", EMAIL), ("subscribed_at", TS(2016, 2026)), ("ip_address", IP)])

# ================================ ДИЛЕРЫ ===================================
T("dealers", "Дилеры", fixed=400, cols=[
    ("name", ORG), ("inn", INN_ORG), ("city", CITY), ("address", ADDR), ("director_fio", FIO), ("phone", PHONE), ("email", EMAIL), ("region_id", FK("regions"))])
T("dealer_employees", "Сотрудники дилеров", 0.4, cols=[
    ("dealer_id", FK("dealers")), ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("phone", PHONE), ("email", EMAIL),
    ("hire_date", DT(2010, 2026)), ("snils", SNILS)])
T("dealer_contracts", "Дилерские договоры", 0.1, cols=[
    ("dealer_id", FK("dealers")), ("contract_no", SEQNO("ДД")), ("signed_at", DT(2012, 2026)), ("valid_till", DT(2026, 2032)),
    ("contact_person", PT("{fio}, тел. {phone}"))])

# ================================ ПРОДАЖИ ==================================
T("vehicles", "Автомобили (по VIN)", 2.5, cols=[
    ("vin", G(lambda r, i, C, x: vehicle_attrs(i)[0], "char(17)", "VIN")),
    ("model_id", G(lambda r, i, C, x: vehicle_attrs(i)[1] + 1, "bigint", parent="vehicle_models")),
    ("trim_id", FK("vehicle_trims")), ("color_id", FK("colors")), ("engine_type_id", FK("engine_types")),
    ("plant_id", G(lambda r, i, C, x: vehicle_attrs(i)[3] + 1, "bigint", parent="plants")),
    ("production_year", G(lambda r, i, C, x: vehicle_attrs(i)[2], "int")),
    ("produced_at", G(lambda r, i, C, x: date(vehicle_attrs(i)[2], 1, 1) + timedelta(days=r.randrange(365)), "date")),
    ("status", G(lambda r, i, C, x: "продан" if vehicle_sold(i, C) else r.choice(["на складе", "на складе", "в пути", "списан"])))])
T("vehicle_options", "Опции автомобилей", 2.0, cols=[
    ("vehicle_id", FK("vehicles")), ("option_name", CH(["Люк", "Кожаный салон", "Камера 360", "Адаптивный круиз", "Подогрев руля", "Фаркоп"])), ("price", INT(5000, 150000))])
SALE_B, SALE_M = 5, 4      # блок из 5 автомобилей на 4 заказа: в заказе 1–2 автомобиля
PAY_B, PAY_M = 6, 2        # 6 платежей на 2 договора: 1–5 платежей по договору (взнос + рассрочка)
WORK_B, WORK_M = 6, 2      # работы заказ-наряда
PART_B, PART_M = 6, 2      # запчасти заказ-наряда


def sale_vehicle(iid, C):
    """Проданный автомобиль позиции: перестановка id — каждый автомобиль продаётся один раз (пока позиций не больше, чем машин)."""
    n = C["vehicles"]
    step = next(p for p in (1_000_003, 999_983, 999_979, 104_729) if n % p)
    return (iid * step) % n + 1


def vehicle_sold(vid, C):
    """Обратная перестановка к sale_vehicle: продан ли автомобиль vid."""
    n = C["vehicles"]
    step = next(p for p in (1_000_003, 999_983, 999_979, 104_729) if n % p)
    iid = ((vid - 1) * pow(step, -1, n)) % n or n
    return iid <= C["sales_order_items"]


def SOLD(r, C, x):
    """Случайный проданный автомобиль (через случайную позицию продажи) — у него есть владелец и дата продажи."""
    if "_item" not in x:
        x["_item"] = r.randrange(1, C["sales_order_items"] + 1)
    return x["_item"]


def owner(C, item):
    return ROW(C, "customers", ROW(C, "sales_orders", ROW(C, "sales_order_items", item)["order_id"])["customer_id"])


def sold_on(C, item):
    return ROW(C, "vehicle_registrations", item)["registered_at"]


SOLD_VEHICLE = G(lambda r, i, C, x: ROW(C, "sales_order_items", SOLD(r, C, x))["vehicle_id"], "bigint", parent="vehicles")


def sale_item(iid, C):
    return ROW(C, "sales_order_items", iid)


def contract_customer(C, cid):
    return ROW(C, "customers", ROW(C, "sales_orders", cid)["customer_id"])


def reg_of(C, rid):
    """Регистрация: (автомобиль, владелец, дата)."""
    rr = ROW(C, "vehicle_registrations", rid)
    return rr["vehicle_id"], rr["customer_id"], rr["registered_at"]


def RANDOM_REG(r, C):
    return r.randrange(1, C["vehicle_registrations"] + 1)


T("sales_orders", "Заказы на продажу", 2.0, cols=[
    ("customer_id", FK("customers")), ("dealer_id", FK("dealers")), ("manager_id", FK("dealer_employees")),
    ("status_id", G(lambda r, i, C, x: r.choice([4, 5, 5, 5, 5]), "bigint", parent="order_statuses")),
    ("created_at", G(lambda r, i, C, x: rts_between(r, max([as_date(ROW(C, "customers", x["customer_id"])["registered_at"]), date(2015, 1, 1)]
                                                           + [ROW(C, "vehicles", sale_item(c, C)["vehicle_id"])["produced_at"] + timedelta(days=14)
                                                              for c in children(i, SALE_B, SALE_M, 11)])), "timestamp")),
    ("total", G(lambda r, i, C, x: round(sum(sale_item(c, C)["price"] - sale_item(c, C)["discount"] for c in children(i, SALE_B, SALE_M, 11)), 2), "numeric(14,2)")),
    ("updated_at", G(lambda r, i, C, x: rts_between(r, x["created_at"]), "timestamp")),
    ("comment", G(lambda r, i, C, x: (lambda c, p: f"Клиент {c['last_name']} {c['first_name']} {c['middle_name']}, тел. {c['phone']}, паспорт {p['series']} {p['number_']}. "
                                                  f"Доставка: {c['address']}. Оплата: " + r.choice(["Кредит", "Рассрочка", "Наличные", "Trade-in"]) + ".")(
        ROW(C, "customers", x["customer_id"]), ROW(C, "customer_passports", x["customer_id"])), "text", "Свободный текст с ПДн"))])
T("sales_order_items", "Позиции заказов", derive=("sales_orders", SALE_B, SALE_M), cols=[
    ("order_id", CHILD("sales_orders", SALE_B, SALE_M, 11)),
    ("vehicle_id", G(lambda r, i, C, x: sale_vehicle(i, C), "bigint", parent="vehicles")),
    ("trim_id", REF("vehicle_id", "vehicles", "trim_id", sql="bigint", parent="vehicle_trims")),
    ("price", G(lambda r, i, C, x: float(ROW(C, "vehicle_trims", x["trim_id"])["base_price"] + r.choice([0, 0, 50000, 120000, 250000])), "numeric(14,2)")),
    ("discount", G(lambda r, i, C, x: round(x["price"] * r.choice([0, 0, 0, 0.02, 0.05, 0.08]), 2), "numeric(14,2)"))])
T("sales_contracts", "Договоры купли-продажи", derive=("sales_orders", 1, 1), cols=[
    ("order_id", SELF("sales_orders")), ("customer_id", REF("order_id", "sales_orders", "customer_id", sql="bigint", parent="customers")),
    ("contract_no", SEQNO("КП")), ("signed_at", G(lambda r, i, C, x: rdate_between(r, ROW(C, "sales_orders", i)["created_at"], years_after(ROW(C, "sales_orders", i)["created_at"], 0.05)), "date")),
    ("amount", REF("order_id", "sales_orders", "total", sql="numeric(14,2)")), ("payment_method_id", FK("payment_methods")), ("payment_card", CARD),
    ("delivery_address", REF("customer_id", "customers", "address", pii="Адрес")),
    ("comment", G(lambda r, i, C, x: (lambda c, p: f"Клиент {c['last_name']} {c['first_name']} {c['middle_name']}, тел. {c['phone']}, паспорт {p['series']} {p['number_']}. "
                                                  f"Доставка по адресу: {c['address']}.")(ROW(C, "customers", x["customer_id"]), ROW(C, "customer_passports", x["customer_id"])),
                  "text", "Свободный текст с ПДн"))])
T("payments", "Платежи", derive=("sales_contracts", PAY_B, PAY_M), cols=[
    ("contract_id", CHILD("sales_contracts", PAY_B, PAY_M, 12)),
    ("paid_at", G(lambda r, i, C, x: datetime.combine(add_months(ROW(C, "sales_contracts", x["contract_id"])["signed_at"], i - children(x["contract_id"], PAY_B, PAY_M, 12).start), datetime.min.time()) + timedelta(seconds=r.randrange(36000, 72000)), "timestamp")),
    ("amount", G(lambda r, i, C, x: (lambda rg, total: split_sum(total, len(rg), i - rg.start, 0))(children(x["contract_id"], PAY_B, PAY_M, 12), float(ROW(C, "sales_contracts", x["contract_id"])["amount"])), "numeric(14,2)")),
    ("payment_method_id", REF("contract_id", "sales_contracts", "payment_method_id", sql="bigint", parent="payment_methods")),
    ("card_no", REF("contract_id", "sales_contracts", "payment_card", sql="varchar(16)", pii="Номер банковской карты")),
    ("payer_fio", G(lambda r, i, C, x: " ".join(contract_customer(C, x["contract_id"])[k] for k in ("last_name", "first_name", "middle_name")), "text", "ФИО (полное)")),
    ("purpose", G(lambda r, i, C, x: "Полная оплата" if len(children(x["contract_id"], PAY_B, PAY_M, 12)) == 1 else
                  ("Первоначальный взнос" if i == children(x["contract_id"], PAY_B, PAY_M, 12).start else "Платёж по рассрочке"), "text"))])
T("credit_applications", "Кредитные заявки", 1.2, cols=[
    ("customer_id", FK("customers")), ("bank_name", CH(BANKS)), ("amount", NUM(300000, 4000000)), ("term_months", INT(12, 84)),
    ("monthly_income", INT(40000, 500000)), ("employer", ORG), ("employer_inn", INN_ORG), ("applicant_phone", PHONE),
    ("status", CH(["одобрено", "отказ", "на рассмотрении"])), ("created_at", TS(2015, 2026))])
T("insurance_policies", "Страховые полисы", 2.0, cols=[
    ("vehicle_id", G(lambda r, i, C, x: reg_of(C, x.setdefault("_reg", RANDOM_REG(r, C)))[0], "bigint", parent="vehicles")),
    ("customer_id", G(lambda r, i, C, x: reg_of(C, x["_reg"])[1], "bigint", parent="customers")),
    ("company_id", FK("insurance_companies")), ("policy_no", SEQNO("XXX")), ("kind", CH(["ОСАГО", "КАСКО"])),
    ("valid_from", G(lambda r, i, C, x: rdate_between(r, reg_of(C, x["_reg"])[2]), "date")), ("valid_till", AFTER("valid_from", 360, 366)),
    ("premium", NUM(5000, 120000)), ("insured_fio", FIO_OF("customer_id", "customers")), ("driver_license", DLIC)])
T("vehicle_registrations", "Регистрация ТС в ГИБДД", derive=("sales_order_items", 1, 1), cols=[
    ("vehicle_id", REF("id", "sales_order_items", "vehicle_id", sql="bigint", parent="vehicles")),
    ("customer_id", G(lambda r, i, C, x: ROW(C, "sales_orders", ROW(C, "sales_order_items", i)["order_id"])["customer_id"], "bigint", parent="customers")),
    ("reg_plate", PLATE),
    ("sts_no", G(lambda r, i, C, x: f"{digits(r, 2)} {digits(r, 2)} {digits(r, 6)}", "varchar(14)", "Номер СТС")),
    ("pts_no", G(lambda r, i, C, x: f"{digits(r, 2)}{r.choice('АВЕКМНОРСТУХ')}{r.choice('АВЕКМНОРСТУХ')} {digits(r, 6)}", "varchar(12)", "Номер ПТС")),
    ("registered_at", G(lambda r, i, C, x: rdate_between(r, ROW(C, "sales_contracts", ROW(C, "sales_order_items", i)["order_id"])["signed_at"] + timedelta(days=3),
                                                         ROW(C, "sales_contracts", ROW(C, "sales_order_items", i)["order_id"])["signed_at"] + timedelta(days=20)), "date")),
    ("region_id", FK("regions"))])
T("vehicle_ownership_history", "История владения ТС", derive=("vehicle_registrations", 1, 1), cols=[
    ("vehicle_id", REF("id", "vehicle_registrations", "vehicle_id", sql="bigint", parent="vehicles")),
    ("customer_id", REF("id", "vehicle_registrations", "customer_id", sql="bigint", parent="customers")),
    ("date_from", REF("id", "vehicle_registrations", "registered_at", sql="date")),
    ("date_to", G(lambda r, i, C, x: rdate_between(r, x["date_from"] + timedelta(days=90)) if r.random() < 0.3 else None, "date"))])
T("warranty_claims", "Гарантийные обращения", 1.0, cols=[
    ("vehicle_id", G(lambda r, i, C, x: reg_of(C, x.setdefault("_reg", RANDOM_REG(r, C)))[0], "bigint", parent="vehicles")),
    ("customer_id", G(lambda r, i, C, x: reg_of(C, x["_reg"])[1], "bigint", parent="customers")),
    ("claim_date", G(lambda r, i, C, x: rdate_between(r, reg_of(C, x["_reg"])[2] + timedelta(days=10), min(END, years_after(reg_of(C, x["_reg"])[2], 3))), "date")),
    ("defect_type_id", FK("defect_types")), ("status", CH(["открыта", "одобрена", "отклонена", "закрыта"])), ("amount", NUM(1000, 400000)),
    ("description", G(lambda r, i, C, x: (lambda c: f"Заявитель {c['last_name']} {c['first_name']} {c['middle_name']}, тел. {c['phone']}. "
                                                    f"VIN {ROW(C, 'vehicles', x['vehicle_id'])['vin']}. Дефект: {r.choice(DEFECTS)}.")(ROW(C, "customers", x["customer_id"])),
                      "text", "Свободный текст с ПДн"))])
T("recalls", "Отзывные кампании", fixed=40, cols=[
    ("name", G(lambda r, i, C, x: f"Отзыв №{i}: {r.choice(DEFECTS)}")), ("model_id", FK("vehicle_models")), ("start_date", DT(2016, 2026))])
T("recall_vehicles", "Автомобили в отзывных кампаниях", 1.0, cols=[
    ("recall_id", FK("recalls")), ("vehicle_id", SOLD_VEHICLE),
    ("notified_at", G(lambda r, i, C, x: rts_between(r, sold_on(C, x["_item"])), "timestamp")),
    ("owner_phone", G(lambda r, i, C, x: owner(C, x["_item"])["phone"], "varchar(20)", "Телефон")),
    ("status", CH(["уведомлён", "выполнено", "не выполнено"]))])

# ================================= СЕРВИС ==================================
T("service_centers", "Сервисные центры", fixed=300, cols=[
    ("name", ORG), ("dealer_id", FK("dealers")), ("city", CITY), ("address", ADDR), ("phone", PHONE)])
T("service_appointments", "Записи на сервис", 1.5, cols=[
    ("customer_id", G(lambda r, i, C, x: reg_of(C, x.setdefault("_reg", RANDOM_REG(r, C)))[1], "bigint", parent="customers")),
    ("vehicle_id", G(lambda r, i, C, x: reg_of(C, x["_reg"])[0], "bigint", parent="vehicles")),
    ("center_id", FK("service_centers")), ("scheduled_at", G(lambda r, i, C, x: rts_between(r, reg_of(C, x["_reg"])[2]), "timestamp")),
    ("phone", REF("customer_id", "customers", "phone", sql="varchar(20)", pii="Телефон")),
    ("comment", G(lambda r, i, C, x: (lambda c: f"Клиент {short(c['last_name'], c['first_name'], c['middle_name'])}, тел. {c['phone']}: {r.choice(COMPLAINTS)}")(
        ROW(C, "customers", x["customer_id"])), "text", "Свободный текст с ПДн"))])
T("service_orders", "Заказ-наряды", 3.0, cols=[
    ("vehicle_id", G(lambda r, i, C, x: reg_of(C, x.setdefault("_reg", RANDOM_REG(r, C)))[0], "bigint", parent="vehicles")),
    ("customer_id", G(lambda r, i, C, x: reg_of(C, x["_reg"])[1], "bigint", parent="customers")),
    ("center_id", FK("service_centers")),
    ("status_id", G(lambda r, i, C, x: r.choices([1, 2, 3, 4, 5, 6], [2, 4, 2, 2, 85, 5])[0], "bigint", parent="order_statuses")),
    ("opened_at", G(lambda r, i, C, x: rts_between(r, reg_of(C, x["_reg"])[2]), "timestamp")),
    ("closed_at", G(lambda r, i, C, x: x["opened_at"] + timedelta(seconds=r.randrange(3600, 864000)) if x["status_id"] in (5, 6) else None, "timestamp")),
    ("mileage_km", INT(500, 250000)),
    ("total_cost", G(lambda r, i, C, x: round(sum(ROW(C, "service_order_works", w)["cost"] for w in children(i, WORK_B, WORK_M, 13))
                                             + sum(ROW(C, "service_order_parts", q)["qty"] * ROW(C, "service_order_parts", q)["price"] for q in children(i, PART_B, PART_M, 14)), 2), "numeric(14,2)")),
    ("contact_phone", REF("customer_id", "customers", "phone", sql="varchar(20)", pii="Телефон")),
    ("updated_at", G(lambda r, i, C, x: rts_between(r, x["opened_at"]), "timestamp")),
    ("comment", G(lambda r, i, C, x: (lambda c: f"Владелец {short(c['last_name'], c['first_name'], c['middle_name'])}, контакт {c['phone']}. "
                                                f"Жалоба: {r.choice(COMPLAINTS)}. Выполнено: {r.choice(WORKS)}.")(ROW(C, "customers", x["customer_id"])), "text", "Свободный текст с ПДн"))])
T("service_order_works", "Работы по заказ-нарядам", derive=("service_orders", WORK_B, WORK_M), cols=[
    ("order_id", CHILD("service_orders", WORK_B, WORK_M, 13)), ("service_type_id", FK("service_types")), ("mechanic_id", FK("employees")),
    ("hours", NUM(0.2, 12)), ("cost", G(lambda r, i, C, x: round(x["hours"] * r.choice([1800, 2200, 2500, 3000]), 2), "numeric(14,2)"))])
T("service_order_parts", "Запчасти по заказ-нарядам", derive=("service_orders", PART_B, PART_M), cols=[
    ("order_id", CHILD("service_orders", PART_B, PART_M, 14)), ("part_id", FK("parts")), ("qty", INT(1, 8)),
    ("price", REF("part_id", "parts", "price", sql="numeric(14,2)"))])
T("service_order_status_history", "История статусов заказ-нарядов", 2.0, cols=[
    ("order_id", FK("service_orders")), ("old_status_id", FK("order_statuses", null=0.2)), ("new_status_id", FK("order_statuses")),
    ("changed_at", TS(2015, 2026)), ("changed_by", G(lambda r, i, C, x: translit(r.choice(SUR_M)) + str(r.randrange(100)), "text", "Логин"))])
T("diagnostics_reports", "Отчёты диагностики", 2.5, cols=[
    ("vehicle_id", FK("vehicles")), ("order_id", FK("service_orders", null=0.3)), ("ts", TS(2018, 2026)), ("dtc_code_id", FK("dtc_codes")),
    ("mileage_km", INT(500, 250000)), ("technician_note", PT(["Владелец {short}, тел. {phone}. Ошибка подтверждена.", "Сброс ошибки, клиент {short} проинформирован."]))])

# ============================== ПРОИЗВОДСТВО ===============================
T("production_lines", "Производственные линии", fixed=36, cols=[
    ("plant_id", FK("plants")), ("name", G(lambda r, i, C, x: f"Линия {i}")), ("capacity_per_day", INT(100, 900))])
T("equipment", "Оборудование", fixed=3000, cols=[
    ("line_id", FK("production_lines")), ("name", CH(["Сварочный робот", "Пресс", "Конвейер", "Окрасочная камера", "Станок ЧПУ", "Манипулятор"])),
    ("serial_no", SEQNO("EQ")), ("commissioned_at", DT(2005, 2025)), ("responsible_employee_id", FK("employees"))])
T("maintenance_logs", "Журнал обслуживания оборудования", 0.8, cols=[
    ("equipment_id", FK("equipment")), ("performed_by", FK("employees")), ("performed_at", DT(2018, 2026)),
    ("kind", CH(["ТО-1", "ТО-2", "ремонт", "калибровка"])), ("description", PT("Работы выполнил {short}, тел. {phone}."))])
T("shifts", "Смены", 0.5, cols=[
    ("line_id", FK("production_lines")), ("shift_type_id", FK("shift_types")), ("shift_date", DT(2022, 2026)), ("supervisor_id", FK("employees"))])
T("shift_assignments", "Назначения на смены", 1.5, cols=[
    ("shift_id", FK("shifts")), ("employee_id", FK("employees")), ("role", CH(["сборщик", "оператор", "контролёр", "наладчик"]))])
T("production_orders", "Производственные заказы", 0.2, cols=[
    ("plant_id", FK("plants")), ("model_id", FK("vehicle_models")), ("qty", INT(50, 5000)), ("start_date", DT(2018, 2026)), ("end_date", AFTER("start_date", 5, 120)),
    ("status", CH(["план", "в работе", "выполнен"]))])
T("production_batches", "Производственные партии", 0.5, cols=[
    ("order_id", FK("production_orders")), ("line_id", FK("production_lines")), ("produced_at", TS(2018, 2026)), ("qty", INT(10, 500))])
T("assembly_operations", "Операции сборки", 5.0, cols=[
    ("vehicle_id", FK("vehicles")), ("line_id", FK("production_lines")), ("operator_id", FK("employees")),
    ("operation_name", CH(["Установка двигателя", "Сварка кузова", "Покраска", "Монтаж салона", "Установка колёс", "Проверка электрики"])),
    ("started_at", TS(2018, 2026)), ("duration_s", INT(30, 3600))])
T("quality_inspections", "Контроль качества", 2.0, cols=[
    ("vehicle_id", FK("vehicles")), ("inspector_id", FK("employees")), ("inspected_at", TS(2018, 2026)), ("result", CH(["pass", "pass", "pass", "fail", "rework"])),
    ("notes", PT(["Контролёр {short}: замечаний нет.", "Контролёр {short}, тел. {phone}: выявлен дефект."]))])
T("defects", "Выявленные дефекты", 1.0, cols=[
    ("inspection_id", FK("quality_inspections")), ("defect_type_id", FK("defect_types")), ("severity", INT(1, 5)), ("description", CH(DEFECTS))])
T("line_sensor_readings", "Показания датчиков линий (IoT)", 10.0, cols=[
    ("equipment_id", FK("equipment")), ("ts", TS(2024, 2026)), ("metric", CH(["temp_c", "vibration", "pressure", "current_a", "speed_rpm"])),
    ("value", G(lambda r, i, C, x: round(r.uniform(0, 1000), 3), "float8"))])
T("energy_consumption", "Потребление энергии", 1.5, cols=[
    ("plant_id", FK("plants")), ("ts", TS(2022, 2026)), ("kwh", NUM(100, 90000))])

# ============================== СНАБЖЕНИЕ ==================================
T("suppliers", "Поставщики", fixed=1500, cols=[
    ("name", ORG), ("inn", INN_ORG), ("country_id", FK("countries")), ("director_fio", FIO), ("phone", PHONE), ("email", EMAIL), ("address", ADDR)])
T("supplier_contacts", "Контакты поставщиков", 0.2, cols=[
    ("supplier_id", FK("suppliers")), ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("phone", PHONE), ("email", EMAIL)])
T("supplier_contracts", "Договоры с поставщиками", 0.1, cols=[
    ("supplier_id", FK("suppliers")), ("contract_no", SEQNO("ДП")), ("signed_at", DT(2012, 2026)), ("amount", NUM(500000, 90000000))])
T("parts", "Номенклатура запчастей", 0.8, cols=[
    ("sku", SEQNO("P")), ("name", G(lambda r, i, C, x: f"{r.choice(['Фильтр', 'Колодка', 'Датчик', 'Ремень', 'Свеча', 'Амортизатор', 'Фара', 'Бампер'])} {r.randrange(1000, 9999)}")),
    ("category_id", FK("part_categories")), ("supplier_id", FK("suppliers")), ("price", NUM(100, 90000))])
T("bill_of_materials", "Спецификации (BOM)", 0.8, cols=[
    ("model_id", FK("vehicle_models")), ("part_id", FK("parts")), ("qty", INT(1, 40))])
T("warehouses", "Склады", fixed=24, cols=[("plant_id", FK("plants")), ("name", G(lambda r, i, C, x: f"Склад {i}")), ("city", CITY)])
T("inventory", "Остатки на складах", 1.5, cols=[("warehouse_id", FK("warehouses")), ("part_id", FK("parts")), ("qty", INT(0, 5000)), ("updated_at", TS(2024, 2026))])
T("inventory_movements", "Движения по складам", 4.0, cols=[
    ("part_id", FK("parts")), ("warehouse_id", FK("warehouses")), ("qty_delta", INT(-500, 2000)), ("ts", TS(2020, 2026)), ("employee_id", FK("employees")), ("doc_no", SEQNO("ТН"))])
T("purchase_orders", "Заказы поставщикам", 0.8, cols=[
    ("supplier_id", FK("suppliers")), ("created_by", FK("employees")), ("created_at", TS(2018, 2026)), ("total", NUM(10000, 20000000)),
    ("status", CH(["создан", "отправлен", "получен", "закрыт"]))])
T("purchase_order_items", "Позиции заказов поставщикам", 2.0, cols=[
    ("po_id", FK("purchase_orders")), ("part_id", FK("parts")), ("qty", INT(1, 10000)), ("price", NUM(10, 80000))])
T("carriers", "Транспортные компании", fixed=60, cols=[("name", ORG), ("inn", INN_ORG), ("phone", PHONE)])
T("drivers", "Водители перевозчиков", 0.2, cols=[
    ("carrier_id", FK("carriers")), ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("birth_date", BIRTH(1960, 2002)),
    ("license_no", DLIC), ("passport_series", PSER), ("passport_no", PNUM), ("phone", PHONE)])
T("shipments", "Отгрузки", 1.0, cols=[
    ("carrier_id", FK("carriers")), ("driver_id", FK("drivers")), ("warehouse_id", FK("warehouses")), ("dealer_id", FK("dealers")),
    ("shipped_at", TS(2018, 2026)), ("truck_plate", PLATE), ("status", CH(["в пути", "доставлено", "задержка"]))])
T("shipment_items", "Состав отгрузок", 2.0, cols=[
    ("shipment_id", FK("shipments")), ("vehicle_id", FK("vehicles", null=0.5)), ("part_id", FK("parts", null=0.5)), ("qty", INT(1, 100))])

# =========================== ТЕЛЕМАТИКА / ИТ / ПОДДЕРЖКА ====================
T("telematics_events", "События телематики", 14.0, cols=[
    ("vehicle_id", SOLD_VEHICLE), ("vin", VINOF("vehicle_id")),
    ("ts", G(lambda r, i, C, x: rts_between(r, max(sold_on(C, x["_item"]), date(2022, 1, 1))), "timestamp")), ("lat", LAT), ("lon", LON),
    ("speed_kmh", INT(0, 220)), ("odometer_km", INT(0, 300000)),
    ("driver_phone", G(lambda r, i, C, x: owner(C, x["_item"])["phone"], "varchar(20)", "Телефон")),
    ("payload", G(lambda r, i, C, x: json.dumps({"rpm": r.randrange(700, 6000), "coolant_c": r.randrange(60, 110), "fuel_pct": r.randrange(0, 100),
                                                 "dtc": r.choice(["", "P0300", "P0420", "U0100"]),
                                                 "app_user": translit(owner(C, x["_item"])["last_name"]) + str(r.randrange(99))}, ensure_ascii=False),
                  "jsonb"))])
T("trips", "Поездки", 3.0, cols=[
    ("vehicle_id", SOLD_VEHICLE),
    ("driver_customer_id", G(lambda r, i, C, x: ROW(C, "sales_orders", ROW(C, "sales_order_items", x["_item"])["order_id"])["customer_id"], "bigint", parent="customers")),
    ("start_ts", G(lambda r, i, C, x: rts_between(r, max(sold_on(C, x["_item"]), date(2023, 1, 1))), "timestamp")),
    ("end_ts", AFTER("start_ts", 300, 14400, "seconds")),
    ("distance_km", NUM(1, 900)), ("start_lat", LAT), ("start_lon", LON), ("end_lat", LAT), ("end_lon", LON)])
T("gps_points", "GPS-треки", 14.0, cols=[
    ("trip_id", FK("trips")), ("ts", TS(2023, 2026)), ("lat", LAT), ("lon", LON), ("speed_kmh", INT(0, 180))])
T("driving_alerts", "Оповещения о стиле вождения", 1.0, cols=[
    ("vehicle_id", SOLD_VEHICLE), ("ts", G(lambda r, i, C, x: rts_between(r, max(sold_on(C, x["_item"]), date(2023, 1, 1))), "timestamp")),
    ("alert_type", CH(["overspeed", "harsh_brake", "crash"])), ("speed_kmh", INT(0, 250)),
    ("driver_phone", G(lambda r, i, C, x: owner(C, x["_item"])["phone"], "varchar(20)", "Телефон"))])
T("mobile_app_users", "Пользователи мобильного приложения", 1.5, cols=[
    ("customer_id", FK("customers")),
    ("login", G(lambda r, i, C, x: translit(ROW(C, "customers", x["customer_id"])["last_name"]) + str(r.randrange(1000)), "text", "Логин")),
    ("email", REF("customer_id", "customers", "email", pii="E-mail")), ("phone", REF("customer_id", "customers", "phone", sql="varchar(20)", pii="Телефон")),
    ("password_hash", PWDH), ("device_imei", IMEI), ("registered_at", DATE_AFTER("customer_id", "customers", "registered_at", lo=date(2019, 1, 1), sql="timestamp"))])
T("mobile_app_sessions", "Сессии мобильного приложения", 4.0, cols=[
    ("user_id", FK("mobile_app_users")), ("started_at", TS(2023, 2026)), ("ip_address", IP), ("device_model", CH(["Pixel 7", "iPhone 14", "Galaxy S23", "Redmi Note 12"])),
    ("os", CH(["Android 13", "Android 14", "iOS 16", "iOS 17"])), ("lat", LAT), ("lon", LON)])
T("support_tickets", "Обращения в поддержку", 2.0, cols=[
    ("customer_id", FK("customers")), ("category_id", FK("ticket_categories")), ("created_at", TS(2018, 2026)), ("channel", CH(CHANNELS)),
    ("contact_email", EMAIL), ("contact_phone", PHONE), ("subject", CH(SUBJECTS)), ("status", CH(["open", "in_progress", "closed", "closed"])),
    ("body", PT("Здравствуйте! Меня зовут {fio}. {subj}. Мой телефон {phone}, почта {email}. VIN {vin}, проживаю по адресу {addr}. Паспорт {pas}, СНИЛС {snils}. Прошу связаться со мной.", subj=SUBJECTS))])
T("ticket_messages", "Сообщения в обращениях", 5.0, cols=[
    ("ticket_id", FK("support_tickets")), ("author", CH(["customer", "agent"])), ("ts", TS(2018, 2026)),
    ("message", PT(["Это {fio}, мой номер {phone}, перезвоните пожалуйста.", "Добрый день, {short}! Ваш VIN {vin}, обращение принято.",
                    "Отправьте скан паспорта {pas} на {email}.", "Адрес доставки: {addr}. Получатель {fio}."]))])
T("call_center_calls", "Звонки колл-центра", 4.0, cols=[
    ("customer_id", FK("customers")), ("phone", PHONE), ("agent_id", FK("employees")), ("started_at", TS(2020, 2026)), ("duration_s", INT(10, 3000)),
    ("recording_path", G(lambda r, i, C, x: f"/rec/{2020 + i % 7}/{i}.wav", "text")),
    ("transcript", PT(["Оператор: Здравствуйте, чем могу помочь? Клиент: Это {fio}, мой номер {phone}. Хочу записаться на ТО, VIN {vin}. Оператор: Назовите дату рождения. Клиент: {bd}.",
                       "Клиент {short}: у меня {complaint}. Оператор: Подтвердите адрес. Клиент: {addr}."], complaint=COMPLAINTS))])
T("it_users", "Учётные записи ИТ (AD)", 0.2, cols=[
    ("employee_id", FK("employees")),
    ("login", G(lambda r, i, C, x: translit(ROW(C, "employees", x["employee_id"])["last_name"]) + "." + translit(ROW(C, "employees", x["employee_id"])["first_name"])[:1], "text", "Логин")),
    ("email", REF("employee_id", "employees", "email", pii="E-mail")), ("last_login_ip", IP), ("password_hash", PWDH)])
T("access_logs", "Логи веб-доступа", 6.0, cols=[
    ("user_id", FK("it_users")), ("ts", TS(2024, 2026)), ("ip_address", IP), ("url", CH(["/crm", "/erp", "/hr", "/portal", "/api/customers", "/api/vehicles"])), ("status_code", CH([200, 200, 200, 302, 403, 500], "int"))])
T("audit_log", "Журнал аудита", 2.0, cols=[
    ("table_name", CH(["customers", "employees", "sales_contracts", "service_orders"])), ("op", CH(["INSERT", "UPDATE", "DELETE"])),
    ("changed_at", TS(2022, 2026)), ("changed_by", LOGIN),
    ("row_data", G(lambda r, i, C, x: json.dumps({"fio": " ".join(P(r, x)[:3]), "phone": phone(r), "inn": inn12(r, "77"), "address": A(r, x)[0]}, ensure_ascii=False),
                   "jsonb", "Свободный текст с ПДн"))])

# ================================ ФИНАНСЫ ==================================
T("invoices", "Счета-фактуры", derive=("sales_contracts", 1, 1), cols=[
    ("contract_id", SELF("sales_contracts")), ("invoice_no", SEQNO("СФ")), ("issued_at", REF("contract_id", "sales_contracts", "signed_at", sql="date")),
    ("amount", REF("contract_id", "sales_contracts", "amount", sql="numeric(14,2)")),
    ("vat", G(lambda r, i, C, x: float((Decimal(str(x["amount"])) * 20 / 120).quantize(Decimal("0.01"), ROUND_HALF_UP)), "numeric(14,2)")),
    ("payer_name", G(lambda r, i, C, x: " ".join(contract_customer(C, i)[k] for k in ("last_name", "first_name", "middle_name")), "text", "ФИО (полное)")),
    ("payer_inn", G(lambda r, i, C, x: contract_customer(C, i)["inn"], "varchar(12)", "ИНН физлица"))])
T("accounting_entries", "Бухгалтерские проводки", 3.0, cols=[
    ("debit_acc", CH(["10", "20", "41", "51", "60", "62", "70", "90"])), ("credit_acc", CH(["10", "20", "41", "51", "60", "62", "70", "90"])),
    ("amount", NUM(100, 9000000)), ("posted_at", DT(2018, 2026)),
    ("description", PT("Оплата по договору, плательщик {fio}, ИНН {inn}, счёт {card}"))])
T("documents_registry", "Реестр документов (ЭДО)", 1.5, cols=[
    ("doc_type_id", FK("document_types")), ("doc_no", SEQNO("ЭД")), ("author_id", FK("employees")), ("counterparty_inn", INN_ORG),
    ("created_at", TS(2018, 2026)), ("file_name", G(lambda r, i, C, x: f"doc_{i}_{translit(P(r, x)[0])}.pdf", "text", "Файл со сканом документа"))])



# ===================== ОБЩЕЕ ДЛЯ ФИНАНСОВЫХ ТЕМАТИК =========================
MCC = ["5411 Супермаркеты", "5541 АЗС", "5812 Рестораны", "5912 Аптеки", "5999 Розничная торговля", "4121 Такси",
       "5651 Одежда", "4814 Связь", "5732 Электроника", "6011 Снятие наличных", "4829 Денежные переводы", "7011 Гостиницы"]
MERCHANTS = ["Супермаркет «Корзинка»", "АЗС «ТопливоПлюс»", "Кафе «Уют»", "Аптека «Здоровье»", "Такси «Быстрое»",
             "Магазин «Электромир»", "Связь «МобилТел»", "Продукты «Ромашка»", "Ресторан «Волна»", "Маркетплейс «ВсёТут»",
             "Гостиница «Центральная»", "Одежда «Стиль»"]
SECURITY_ISSUERS = ["СеверМеталл", "ВолгаНефть", "УралХим", "СибЭнерго", "НеваТелеком", "КамаАвто", "ЮгАгро", "ТехноСофт",
                    "ГородСтрой", "ТрансЛогистик", "ПромИнвест", "ЗолотоДобыча"]
FIN_POSITIONS = ["Финансовый консультант", "Брокер", "Андеррайтер", "Специалист по урегулированию убытков", "Менеджер по лизингу",
                 "Кредитный эксперт", "Бухгалтер", "Юрист", "Специалист контакт-центра", "Аналитик"]
BANK_POSITIONS = ["Операционист", "Кредитный специалист", "Менеджер по работе с клиентами", "Кассир", "Специалист по ПОД/ФТ",
                  "Специалист по взысканию", "Управляющий отделением", "Ипотечный менеджер", "Оператор контакт-центра"]
CREDIT_BUREAUS = ["БКИ «КредитИнфо»", "БКИ «Национальное досье»", "БКИ «ФинРейтинг»"]


def ACC(prefix, pii="Номер банковского счёта"):
    """20-значный номер счёта с балансовым счётом второго порядка в начале (40817 — физлица, 40702 — юрлица…)."""
    return G(lambda r, i, C, x: prefix + digits(r, 20 - len(prefix)), "varchar(20)", pii)


BIC = G(lambda r, i, C, x: "04" + digits(r, 7), "varchar(9)")
OGRN = G(lambda r, i, C, x: r.choice("15") + digits(r, 12), "varchar(13)")
KPP = G(lambda r, i, C, x: digits(r, 4) + "01001", "varchar(9)")
ORGADDR = G(lambda r, i, C, x: address(r)[0].rsplit(", кв.", 1)[0] + f", офис {r.randrange(1, 40)}", "text")  # адрес организации — не ПДн
PFULL = G(lambda r, i, C, x: f"{digits(r, 2)} {digits(r, 2)} {digits(r, 6)}", "varchar(12)", "Паспорт (серия и номер)")
BIRTHPLACE = G(lambda r, i, C, x: "г. " + r.choice(CITIES)[0], "text", "Паспорт (место рождения)")
EXPIRY = G(lambda r, i, C, x: f"{r.randrange(1, 13):02d}/{r.randrange(26, 32)}", "varchar(5)", "Срок действия карты")
SHORTFIO = G(lambda r, i, C, x: f"{P(r, x)[0]} {P(r, x)[1][0]}.{P(r, x)[2][0]}.", "text", "ФИО (сокращённое)")


def person_text(c, doc=None):
    """Поля человека для текстов: ФИО, сокращённое ФИО, телефон, e-mail, адрес, паспорт, дата рождения, ИНН, СНИЛС."""
    d = {"fio": f"{c['last_name']} {c['first_name']} {c['middle_name']}", "short": short(c["last_name"], c["first_name"], c["middle_name"]),
         "phone": c.get("phone"), "email": c.get("email"), "addr": c.get("address") or c.get("reg_address"),
         "bd": c["birth_date"].strftime("%d.%m.%Y") if c.get("birth_date") else None, "inn": c.get("inn"), "snils": c.get("snils")}
    if doc:
        d["pas"] = f"{doc['series']} {doc['number_']}"
    return d


def TEXT_OF(fk, table, doc_table, templates, **lists):
    """Свободный текст с ПДн того же человека (из строки table и его паспорта из doc_table c тем же id)."""
    def f(r, i, C, x):
        pid = x[fk]
        d = person_text(ROW(C, table, pid), ROW(C, doc_table, pid) if doc_table else None)
        for k, v in lists.items():
            d[k] = r.choice(v)
        return r.choice(templates).format(**d) if isinstance(templates, list) else templates.format(**d)
    return G(f, "text", "Свободный текст с ПДн")


def JSON_OF(fk, table, doc_table, *keys):
    def f(r, i, C, x):
        d = person_text(ROW(C, table, x[fk]), ROW(C, doc_table, x[fk]))
        return json.dumps({k: d[k] for k in keys}, ensure_ascii=False)
    return G(f, "jsonb", "Свободный текст с ПДн")


def PII_JSON(*keys):
    """JSON-документ с ПДн (ответы БКИ, анкеты): ключи из pp()."""
    def f(r, i, C, x):
        d = pp(r)
        return json.dumps({k: d[k] for k in keys}, ensure_ascii=False)
    return G(f, "jsonb", "Свободный текст с ПДн")


# ================================ ФИНАНСЫ ==================================
theme("finance")
D("instrument_types", "Виды финансовых инструментов", ["Акция", "Облигация", "Государственная облигация", "Биржевой фонд", "Фьючерс", "Валюта"])
D("insurance_products", "Страховые продукты", ["Страхование жизни", "Страхование от несчастных случаев", "ДМС", "Ипотечное страхование",
                                               "Страхование имущества", "Страхование путешественников"])
D("leasing_object_types", "Виды предметов лизинга", ["Легковой автомобиль", "Грузовой автомобиль", "Спецтехника", "Оборудование", "Коммерческая недвижимость"])
T("fin_offices", "Офисы обслуживания", fixed=80, cols=[
    ("name", G(lambda r, i, C, x: f"Офис №{i}")), ("city", CITY), ("address", ORGADDR), ("phone", PHONE), ("opened_at", DT(2005, 2025))])
T("fin_employees", "Сотрудники финансовой группы", 0.3, cols=[
    ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("birth_date", BIRTH(1960, 2004)), ("passport_series", PSER), ("passport_no", PNUM),
    ("inn", INN), ("snils", SNILS), ("address", ADDR), ("phone", PHONE), ("email", EMAIL), ("office_id", FK("fin_offices")),
    ("position", CH(FIN_POSITIONS)), ("hired_at", DT(2008, 2026)), ("salary", INT(50000, 450000))])
T("fin_clients", "Клиенты (физлица)", 3.0, cols=[
    ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("gender", SEX), ("birth_date", BIRTH()), ("birth_place", BIRTHPLACE),
    ("inn", INN), ("snils", SNILS), ("phone", PHONE), ("email", EMAIL), ("address", ADDR), ("city", CITY),
    ("qualified_investor", BOOL(0.08)), ("risk_profile", CH(["консервативный", "умеренный", "агрессивный"])), ("office_id", FK("fin_offices")),
    ("created_at", TS(2012, 2026)), ("updated_at", TS(2023, 2026))])
T("fin_client_passports", "Паспорта клиентов", derive=("fin_clients", 1, 1), cols=[
    ("client_id", SELF("fin_clients")), ("series", PSER), ("number_", PNUM), ("issued_by", PISS),
    ("issue_date", PASS_ISSUE("client_id", "fin_clients")), ("dept_code", G(DEPCODE, "varchar(7)", "Паспорт (код подразделения)"))])
T("investor_questionnaires", "Анкеты инвестора (риск-профиль)", 1.0, cols=[
    ("client_id", FK("fin_clients")), ("filled_at", DATE_AFTER("client_id", "fin_clients", "created_at", sql="timestamp")),
    ("experience_years", INT(0, 25)), ("income_bracket", CH(["до 50 тыс.", "50–150 тыс.", "150–500 тыс.", "свыше 500 тыс."])),
    ("answers", JSON_OF("client_id", "fin_clients", "fin_client_passports", "fio", "bd", "pas", "addr", "phone"))])
T("brokerage_accounts", "Брокерские счета", 1.5, cols=[
    ("client_id", FK("fin_clients")), ("contract_no", SEQNO("БО")), ("account_code", G(lambda r, i, C, x: f"БС-{i:07d}", "varchar(12)")),
    ("opened_at", DATE_AFTER("client_id", "fin_clients", "created_at")), ("tariff", CH(["Инвестор", "Трейдер", "Премиум"])), ("iis", BOOL(0.3)),
    ("status", CH(["открыт", "открыт", "закрыт"]))])
T("securities", "Ценные бумаги (справочник)", fixed=400, cols=[
    ("ticker", G(lambda r, i, C, x: translit(SECURITY_ISSUERS[(i - 1) % len(SECURITY_ISSUERS)])[:4].upper() + str((i - 1) // len(SECURITY_ISSUERS) or ""), "varchar(12)")),
    ("issuer", G(lambda r, i, C, x: f"ПАО «{SECURITY_ISSUERS[(i - 1) % len(SECURITY_ISSUERS)]}»")),
    ("isin", G(lambda r, i, C, x: "RU000A" + "".join(r.choice("0123456789ABCDEFGHJKLMNPRSTUVWXYZ") for _ in range(6)), "varchar(12)")),
    ("instrument_type_id", FK("instrument_types")), ("currency", CH(["RUB", "RUB", "RUB", "USD", "CNY"])), ("nominal", NUM(1, 1000))])
T("trade_orders", "Поручения на сделки", 6.0, cols=[
    ("brokerage_account_id", FK("brokerage_accounts")), ("security_id", FK("securities")), ("side", CH(["buy", "sell"])), ("qty", INT(1, 5000)),
    ("price", G(lambda r, i, C, x: round(ROW(C, "securities", x["security_id"])["nominal"] * r.uniform(0.6, 1.6), 2), "numeric(14,2)")),
    ("ts", DATE_AFTER("brokerage_account_id", "brokerage_accounts", "opened_at", sql="timestamp")),
    ("status", CH(["исполнено", "исполнено", "отменено", "частично"])), ("channel", CH(["терминал", "мобильное приложение", "телефон", "API"]))])
T("portfolio_positions", "Позиции портфелей", 3.0, cols=[
    ("brokerage_account_id", FK("brokerage_accounts")), ("security_id", FK("securities")), ("qty", INT(1, 20000)),
    ("avg_price", G(lambda r, i, C, x: round(ROW(C, "securities", x["security_id"])["nominal"] * r.uniform(0.7, 1.4), 2), "numeric(14,2)")),
    ("updated_at", DATE_AFTER("brokerage_account_id", "brokerage_accounts", "opened_at", lo=date(2024, 1, 1), sql="timestamp"))])
T("broker_cash_movements", "Движение денег на брокерских счетах", 3.0, cols=[
    ("brokerage_account_id", FK("brokerage_accounts")), ("ts", DATE_AFTER("brokerage_account_id", "brokerage_accounts", "opened_at", sql="timestamp")),
    ("amount", NUM(100, 3000000)), ("kind", CH(["пополнение", "вывод", "купон", "дивиденды", "комиссия", "налог"])), ("bank_account", ACCT),
    ("payer_fio", G(lambda r, i, C, x: person_text(ROW(C, "fin_clients", ROW(C, "brokerage_accounts", x["brokerage_account_id"])["client_id"]))["fio"]
                    if x["kind"] in ("пополнение", "вывод") else None, "text", "ФИО (полное)"))])
T("tax_reports", "Налоговые документы клиентов (2-НДФЛ, 3-НДФЛ)", 0.6, cols=[
    ("client_id", FK("fin_clients")), ("tax_year", G(lambda r, i, C, x: r.randint(min(2025, max(2016, ROW(C, "fin_clients", x["client_id"])["created_at"].year)), 2025), "int")),
    ("income", NUM(10000, 9000000)), ("tax", G(lambda r, i, C, x: pct(x["income"], "0.13"), "numeric(14,2)")),
    ("taxpayer_fio", G(lambda r, i, C, x: person_text(ROW(C, "fin_clients", x["client_id"]))["fio"], "text", "ФИО (полное)")),
    ("inn", REF("client_id", "fin_clients", "inn", sql="varchar(12)", pii="ИНН физлица")),
    ("address", REF("client_id", "fin_clients", "address", pii="Адрес"))])
T("ins_policies", "Договоры страхования", 2.0, cols=[
    ("client_id", FK("fin_clients")), ("product_id", FK("insurance_products")), ("policy_no", SEQNO("СП")),
    ("start_date", DATE_AFTER("client_id", "fin_clients", "created_at")), ("end_date", AFTER("start_date", 180, 3650)),
    ("sum_insured", NUM(100000, 30000000)),
    ("premium", G(lambda r, i, C, x: round(x["sum_insured"] * r.uniform(0.005, 0.04), 2), "numeric(14,2)")),
    ("insured_fio", G(lambda r, i, C, x: person_text(ROW(C, "fin_clients", x["client_id"]))["fio"], "text", "ФИО (полное)")),
    ("insured_birth_date", REF("client_id", "fin_clients", "birth_date", sql="date", pii="Дата рождения")),
    ("insured_address", REF("client_id", "fin_clients", "address", pii="Адрес")),
    ("insured_passport", G(lambda r, i, C, x: (lambda d: f"{d['series']} {d['number_']}")(ROW(C, "fin_client_passports", x["client_id"])), "varchar(12)", "Паспорт (серия и номер)")),
    ("beneficiary_fio", G(lambda r, i, C, x: " ".join(person(r)[:3]), "text", "ФИО (полное)"))])
T("ins_claims", "Страховые случаи", 0.6, cols=[
    ("policy_id", FK("ins_policies")),
    ("event_date", G(lambda r, i, C, x: rdate_between(r, ROW(C, "ins_policies", x["policy_id"])["start_date"], min(END, ROW(C, "ins_policies", x["policy_id"])["end_date"])), "date")),
    ("amount", G(lambda r, i, C, x: round(float(ROW(C, "ins_policies", x["policy_id"])["sum_insured"]) * r.uniform(0.01, 0.6), 2), "numeric(14,2)")),
    ("status", CH(["заявлено", "на рассмотрении", "выплачено", "отказ"])),
    ("description", G(lambda r, i, C, x: (lambda pl: (lambda d: f"Заявитель {d['fio']}, паспорт {d['pas']}, проживает: {d['addr']}. Событие: "
                                                               f"{r.choice(['ДТП', 'залив квартиры', 'травма', 'госпитализация', 'кража', 'пожар'])}. Контакт: {d['phone']}.")(
        person_text(ROW(C, "fin_clients", pl["client_id"]), ROW(C, "fin_client_passports", pl["client_id"]))))(ROW(C, "ins_policies", x["policy_id"])),
        "text", "Свободный текст с ПДн"))])
T("ins_medical_reports", "Медицинские заключения по страховым случаям", 0.3, cols=[
    ("claim_id", FK("ins_claims")), ("diagnosis", HEALTH), ("clinic", CH(["Поликлиника №3", "МедЦентр «Здоровье»", "Городская больница №1"])),
    ("doctor_fio", FIO), ("issued_at", DATE_AFTER("claim_id", "ins_claims", "event_date"))])
LEASE_B, LEASE_M = 48, 2   # график лизинга: 1–47 ежемесячных платежей, в среднем 24
PENS_B, PENS_M = 24, 2     # пенсионные взносы: 1–23 на счёт


def schedule_pos(cid, B, M, salt, i):
    """(номер платежа k с нуля, всего платежей n) для дочерней строки i."""
    rg = children(cid, B, M, salt)
    return i - rg.start, len(rg)


T("leasing_contracts", "Договоры лизинга", 0.8, cols=[
    ("client_id", FK("fin_clients")), ("contract_no", SEQNO("ДЛ")), ("object_type_id", FK("leasing_object_types")),
    ("cost", NUM(500000, 40000000)), ("advance", G(lambda r, i, C, x: round(x["cost"] * r.choice([0, 0.1, 0.15, 0.2, 0.3]), 2), "numeric(14,2)")),
    ("term_months", G(lambda r, i, C, x: len(children(i, LEASE_B, LEASE_M, 21)), "int")),
    ("signed_at", DATE_AFTER("client_id", "fin_clients", "created_at", lo=date(2014, 1, 1))),
    ("guarantor_fio", FIO), ("guarantor_passport", PFULL), ("guarantor_address", ADDR)])
T("leasing_objects", "Предметы лизинга", derive=("leasing_contracts", 1, 1), cols=[
    ("contract_id", SELF("leasing_contracts")),
    ("description", G(lambda r, i, C, x: {1: "Седан бизнес-класса", 2: "Тягач седельный", 3: "Экскаватор", 4: "Станок ЧПУ", 5: "Складское помещение"}[
        ROW(C, "leasing_contracts", i)["object_type_id"]])),
    ("vin", G(lambda r, i, C, x: vehicle_attrs(r.randrange(1, 10 ** 7))[0] if ROW(C, "leasing_contracts", i)["object_type_id"] in (1, 2, 3) else None, "char(17)", "VIN")),
    ("reg_plate", G(lambda r, i, C, x: reg_plate(r) if ROW(C, "leasing_contracts", i)["object_type_id"] in (1, 2, 3) else None, "varchar(12)", "Госномер ТС")),
    ("location", ORGADDR), ("insured", BOOL(0.9))])
T("leasing_payments", "Платежи по лизингу", derive=("leasing_contracts", LEASE_B, LEASE_M), cols=[
    ("contract_id", CHILD("leasing_contracts", LEASE_B, LEASE_M, 21)),
    ("due_date", G(lambda r, i, C, x: add_months(ROW(C, "leasing_contracts", x["contract_id"])["signed_at"], schedule_pos(x["contract_id"], LEASE_B, LEASE_M, 21, i)[0] + 1), "date")),
    ("amount", G(lambda r, i, C, x: (lambda c, kn: split_sum(round(c["cost"] - c["advance"], 2), kn[1], kn[0], 0))(
        ROW(C, "leasing_contracts", x["contract_id"]), schedule_pos(x["contract_id"], LEASE_B, LEASE_M, 21, i)), "numeric(14,2)")),
    ("paid_at", G(lambda r, i, C, x: x["due_date"] - timedelta(days=r.randrange(0, 5)) if x["due_date"] <= END and r.random() < 0.97 else None, "date"))])
T("microloans", "Микрозаймы", 1.5, cols=[
    ("client_id", FK("fin_clients")), ("amount", NUM(3000, 100000)), ("term_days", INT(7, 365)), ("rate_pct_day", NUM(0.1, 0.8)),
    ("issued_at", DATE_AFTER("client_id", "fin_clients", "created_at", lo=date(2018, 1, 1), sql="timestamp")), ("card_no", CARD),
    ("status", CH(["погашен", "погашен", "активен", "просрочен", "продан коллекторам"])),
    ("workplace", ORG), ("contact_person_fio", FIO), ("contact_person_phone", PHONE)])
T("microloan_collections", "Взыскание по микрозаймам", 0.8, cols=[
    ("loan_id", G(lambda r, i, C, x: pick(r, C, "microloans", lambda l: l["status"] in ("просрочен", "продан коллекторам")), "bigint", parent="microloans")),
    ("debtor_fio", G(lambda r, i, C, x: person_text(ROW(C, "fin_clients", ROW(C, "microloans", x["loan_id"])["client_id"]))["fio"], "text", "ФИО (полное)")),
    ("debtor_address", G(lambda r, i, C, x: ROW(C, "fin_clients", ROW(C, "microloans", x["loan_id"])["client_id"])["address"], "text", "Адрес")),
    ("visit_at", G(lambda r, i, C, x: rts_between(r, ROW(C, "microloans", x["loan_id"])["issued_at"] + timedelta(days=ROW(C, "microloans", x["loan_id"])["term_days"] + 5)), "timestamp")),
    ("result", CH(["обещание оплаты", "не застали", "отказ", "оплачено"])),
    ("note", G(lambda r, i, C, x: (lambda cid: (lambda d: f"Выезд к должнику {d['fio']} по адресу {d['addr']}. Паспорт {d['pas']}. Тел.: {d['phone']}.")(
        person_text(ROW(C, "fin_clients", cid), ROW(C, "fin_client_passports", cid))))(ROW(C, "microloans", x["loan_id"])["client_id"]), "text", "Свободный текст с ПДн"))])
T("pension_accounts", "Пенсионные счета (НПФ)", 1.0, cols=[
    ("client_id", FK("fin_clients")), ("snils", REF("client_id", "fin_clients", "snils", sql="varchar(14)", pii="СНИЛС")),
    ("contract_no", SEQNO("НПФ")), ("opened_at", DATE_AFTER("client_id", "fin_clients", "created_at", lo=date(2005, 1, 1))),
    ("balance", G(lambda r, i, C, x: money_sum(ROW(C, "pension_contributions", c)["amount"] for c in children(i, PENS_B, PENS_M, 22)), "numeric(14,2)")),
    ("successor_fio", FIO), ("successor_passport", PFULL), ("successor_address", ADDR)])
T("pension_contributions", "Пенсионные взносы", derive=("pension_accounts", PENS_B, PENS_M), cols=[
    ("account_id", CHILD("pension_accounts", PENS_B, PENS_M, 22)),
    ("period", G(lambda r, i, C, x: add_months(ROW(C, "pension_accounts", x["account_id"])["opened_at"], 3 * schedule_pos(x["account_id"], PENS_B, PENS_M, 22, i)[0]).replace(day=1), "date")),
    ("amount", NUM(500, 60000)), ("source", CH(["работодатель", "личный взнос", "софинансирование", "доход от инвестирования"]))])
T("fin_counterparties", "Контрагенты (юрлица)", fixed=1500, cols=[
    ("name", ORG), ("inn", INN_ORG), ("kpp", KPP), ("ogrn", OGRN), ("director_fio", FIO), ("legal_address", ORGADDR),
    ("bank_account", ACC("40702", None)), ("bic", BIC)])
T("gl_entries", "Бухгалтерские проводки", 4.0, cols=[
    ("debit_acc", CH(["20", "26", "51", "57", "58", "60", "62", "76", "91"])), ("credit_acc", CH(["20", "26", "51", "57", "58", "60", "62", "76", "91"])),
    ("amount", NUM(100, 50000000)), ("posted_at", DT(2018, 2026)), ("counterparty_id", FK("fin_counterparties", null=0.5)),
    ("description", PT(["Поступление от клиента {fio}, ИНН {inn}", "Выплата страхового возмещения {fio}, карта {card}", "Комиссия за обслуживание"]))])
T("fin_payroll", "Зарплатная ведомость", 1.5, cols=[
    ("employee_id", FK("fin_employees")),
    ("period", G(lambda r, i, C, x: rdate_between(r, max(ROW(C, "fin_employees", x["employee_id"])["hired_at"], date(2018, 1, 1))).replace(day=1), "date")),
    ("gross", G(lambda r, i, C, x: round(ROW(C, "fin_employees", x["employee_id"])["salary"] * r.uniform(0.85, 1.35), 2), "numeric(14,2)")),
    ("net", G(lambda r, i, C, x: pct(x["gross"], "0.87"), "numeric(14,2)")), ("card_no", CARD)])
T("client_requests", "Обращения клиентов", 1.2, cols=[
    ("client_id", FK("fin_clients")), ("created_at", DATE_AFTER("client_id", "fin_clients", "created_at", sql="timestamp")), ("channel", CH(CHANNELS)),
    ("subject", CH(["Вывод средств", "Налоговый вычет по ИИС", "Страховая выплата", "Досрочное погашение", "Смена паспортных данных", "Жалоба"])),
    ("body", TEXT_OF("client_id", "fin_clients", "fin_client_passports",
                     "Я, {fio}, паспорт {pas}, проживаю по адресу {addr}. Прошу рассмотреть обращение. Телефон {phone}, e-mail {email}.")),
    ("status", CH(["open", "in_progress", "closed", "closed"]))])
T("fin_app_users", "Пользователи мобильного приложения", 1.0, cols=[
    ("client_id", FK("fin_clients")),
    ("login", G(lambda r, i, C, x: translit(ROW(C, "fin_clients", x["client_id"])["last_name"]) + str(r.randrange(1000)), "text", "Логин")),
    ("email", REF("client_id", "fin_clients", "email", pii="E-mail")), ("phone", REF("client_id", "fin_clients", "phone", sql="varchar(20)", pii="Телефон")),
    ("password_hash", PWDH), ("device_imei", IMEI), ("registered_at", DATE_AFTER("client_id", "fin_clients", "created_at", lo=date(2018, 1, 1), sql="timestamp"))])
T("fin_app_sessions", "Сессии мобильного приложения", 3.0, cols=[
    ("user_id", FK("fin_app_users")), ("started_at", DATE_AFTER("user_id", "fin_app_users", "registered_at", lo=date(2023, 1, 1), sql="timestamp")), ("ip_address", IP),
    ("device_model", CH(["Pixel 7", "iPhone 14", "Galaxy S23", "Redmi Note 12"])), ("lat", LAT), ("lon", LON)])

# ================================== БАНК ===================================
theme("bank")
D("bank_products", "Банковские продукты", ["Текущий счёт", "Зарплатная карта", "Кредитная карта", "Потребительский кредит", "Автокредит",
                                           "Ипотека", "Вклад «Надёжный»", "Вклад «Доходный»", "Накопительный счёт", "Расчётный счёт юрлица"])
D("transaction_types", "Типы операций", ["Перевод между своими счетами", "Перевод клиенту банка", "Перевод в другой банк", "Пополнение наличными",
                                        "Снятие наличных", "Оплата услуг", "Зачисление зарплаты", "Погашение кредита", "Начисление процентов", "Комиссия"])
D("mcc_codes", "Коды категорий торговых точек (MCC)", MCC)
D("loan_purposes", "Цели кредитования", ["Ремонт", "Покупка автомобиля", "Покупка жилья", "Образование", "Лечение", "Рефинансирование", "Отпуск", "Бизнес"])
T("bank_branches", "Отделения банка", fixed=120, cols=[
    ("name", G(lambda r, i, C, x: f"Дополнительный офис №{i}")), ("city", CITY), ("address", ORGADDR), ("phone", PHONE),
    ("bic", BIC), ("opened_at", DT(1995, 2025))])
T("atms", "Банкоматы", fixed=800, cols=[
    ("branch_id", FK("bank_branches")), ("serial_no", SEQNO("ATM")), ("city", CITY), ("address", ORGADDR),
    ("installed_at", DT(2008, 2026)), ("status", CH(["работает", "работает", "работает", "нет наличных", "неисправен"]))])
T("bank_employees", "Сотрудники банка", 0.3, cols=[
    ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("birth_date", BIRTH(1960, 2004)), ("passport_series", PSER), ("passport_no", PNUM),
    ("inn", INN), ("snils", SNILS), ("address", ADDR), ("phone", PHONE), ("email", EMAIL), ("branch_id", FK("bank_branches")),
    ("position", CH(BANK_POSITIONS)), ("hired_at", DT(2005, 2026)), ("salary", INT(45000, 400000))])
T("bank_clients", "Клиенты банка (физлица)", 3.0, cols=[
    ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("gender", SEX), ("birth_date", BIRTH()), ("birth_place", BIRTHPLACE),
    ("citizenship", CH(["РФ", "РФ", "РФ", "РФ", "Беларусь", "Казахстан"])), ("inn", INN), ("snils", SNILS), ("phone", PHONE), ("email", EMAIL),
    ("reg_address", ADDR), ("fact_address", G(lambda r, i, C, x: address(r)[0], "text", "Адрес")),
    ("segment", CH(["массовый", "массовый", "премиальный", "зарплатный", "пенсионный"])), ("branch_id", FK("bank_branches")),
    ("risk_level", CH(["низкий", "низкий", "средний", "высокий"])), ("created_at", TS(2005, 2026)), ("updated_at", TS(2023, 2026))])
T("client_documents", "Документы, удостоверяющие личность", derive=("bank_clients", 1, 1), cols=[
    ("client_id", SELF("bank_clients")),
    ("doc_type", G(lambda r, i, C, x: "Паспорт РФ" if ROW(C, "bank_clients", i)["citizenship"] == "РФ" else "Вид на жительство")),
    ("series", PSER), ("number_", PNUM), ("issued_by", PISS), ("issue_date", PASS_ISSUE("client_id", "bank_clients")),
    ("dept_code", G(DEPCODE, "varchar(7)", "Паспорт (код подразделения)")),
    ("valid_till", G(lambda r, i, C, x: years_after(x["issue_date"], 5) if x["doc_type"] != "Паспорт РФ" else None, "date"))])
T("client_addresses", "Адреса клиентов", 2.0, cols=[
    ("client_id", FK("bank_clients")), ("kind", CH(["регистрация", "проживание", "почтовый"])), ("address", ADDR), ("city", CITY),
    ("valid_from", DT(2000, 2026))])
T("client_contacts", "Контакты клиентов", 2.0, cols=[
    ("client_id", FK("bank_clients")), ("kind", CH(["мобильный", "рабочий", "доверенное лицо"])), ("phone", PHONE), ("email", EMAIL),
    ("contact_fio", FIO)])
T("client_kyc", "Анкеты KYC / ПОД/ФТ (115-ФЗ)", 1.5, cols=[
    ("client_id", FK("bank_clients")), ("source_of_funds", CH(["заработная плата", "пенсия", "предпринимательство", "наследство", "продажа имущества"])),
    ("pep", BOOL(0.01)), ("employer", ORG), ("position", CH(POSITIONS)), ("monthly_income", INT(20000, 900000)),
    ("questionnaire", TEXT_OF("client_id", "bank_clients", "client_documents",
                              "Анкета клиента {fio}, {bd} г.р., паспорт {pas}, адрес регистрации: {addr}. ИНН {inn}, СНИЛС {snils}. Тел. {phone}.")),
    ("checked_at", DATE_AFTER("client_id", "bank_clients", "created_at", sql="timestamp")), ("officer_id", FK("bank_employees"))])
T("legal_entities", "Клиенты-юрлица", 0.5, cols=[
    ("name", ORG), ("inn", INN_ORG), ("kpp", KPP), ("ogrn", OGRN), ("legal_address", ORGADDR),
    ("director_fio", FIO), ("director_passport", PFULL), ("accountant_fio", G(lambda r, i, C, x: " ".join(person(r)[:3]), "text", "ФИО (полное)")),
    ("phone", PHONE), ("branch_id", FK("bank_branches")), ("registered_at", DT(2000, 2026))])
T("beneficial_owners", "Бенефициарные владельцы юрлиц", 0.3, cols=[
    ("entity_id", FK("legal_entities")), ("owner_fio", FIO), ("birth_date", BIRTH()), ("passport", PFULL), ("address", ADDR),
    ("share_pct", NUM(5, 100))])
T("bank_accounts", "Счета физлиц", 3.0, cols=[
    ("client_id", FK("bank_clients")), ("account_no", ACC("40817")), ("currency", CH(["RUB", "RUB", "RUB", "RUB", "USD", "EUR", "CNY"])),
    ("product_id", FK("bank_products")), ("opened_at", DATE_AFTER("client_id", "bank_clients", "created_at")),
    ("closed_at", G(lambda r, i, C, x: rdate_between(r, x["opened_at"] + timedelta(days=30)) if r.random() < 0.15 else None, "date")),
    ("balance", G(lambda r, i, C, x: 0.0 if x["closed_at"] else round(r.uniform(0, 5000000), 2), "numeric(14,2)")),
    ("status", G(lambda r, i, C, x: "закрыт" if x["closed_at"] else r.choice(["открыт"] * 12 + ["арестован"])))])
T("corporate_accounts", "Расчётные счета юрлиц", 0.6, cols=[
    ("entity_id", FK("legal_entities")), ("account_no", ACC("40702", None)), ("currency", CH(["RUB", "RUB", "USD", "CNY"])),
    ("opened_at", DATE_AFTER("entity_id", "legal_entities", "registered_at")), ("balance", NUM(0, 900000000))])
T("bank_cards", "Банковские карты", 2.5, cols=[
    ("account_id", FK("bank_accounts")), ("card_no", CARD),
    ("holder_name", G(lambda r, i, C, x: (lambda c: latin(c["last_name"], c["first_name"]))(ROW(C, "bank_clients", ROW(C, "bank_accounts", x["account_id"])["client_id"])), "text", "ФИО (латиница)")),
    ("issued_at", G(lambda r, i, C, x: rdate_between(r, ROW(C, "bank_accounts", x["account_id"])["opened_at"], ROW(C, "bank_accounts", x["account_id"])["closed_at"] or END), "date")),
    ("expiry", G(lambda r, i, C, x: (lambda d: f"{d.month:02d}/{d.year % 100:02d}")(years_after(x["issued_at"], 5)), "varchar(5)", "Срок действия карты")),
    ("payment_system", CH(["Мир", "Мир", "Мир", "UnionPay"])), ("card_kind", CH(["дебетовая", "дебетовая", "кредитная", "зарплатная"])),
    ("status", G(lambda r, i, C, x: "заблокирована" if ROW(C, "bank_accounts", x["account_id"])["closed_at"] else
                 ("истёк срок" if years_after(x["issued_at"], 5) < END else r.choice(["активна"] * 8 + ["заблокирована", "перевыпущена"])))),
    ("pin_hash", PWDH)])
T("card_transactions", "Операции по картам", 14.0, cols=[
    ("card_id", FK("bank_cards")), ("ts", DATE_AFTER("card_id", "bank_cards", "issued_at", lo=date(2022, 1, 1), sql="timestamp")), ("amount", NUM(10, 300000)), ("currency", CH(["RUB", "RUB", "RUB", "RUB", "USD", "EUR"])),
    ("mcc_id", FK("mcc_codes")), ("merchant", CH(MERCHANTS)), ("city", CITY), ("auth_code", G(lambda r, i, C, x: digits(r, 6), "varchar(6)")),
    ("status", CH(["успешно", "успешно", "успешно", "отклонено", "возврат"]))])
T("account_transactions", "Операции по счетам", 10.0, cols=[
    ("account_id", FK("bank_accounts")), ("ts", DATE_AFTER("account_id", "bank_accounts", "opened_at", lo=date(2020, 1, 1), sql="timestamp")),
    ("amount", NUM(10, 2000000)), ("direction", CH(["debit", "credit"])),
    ("type_id", FK("transaction_types")), ("counterparty_name", FIO), ("counterparty_account", ACCT),
    ("purpose", PT(["Перевод от {fio} по номеру телефона {phone}", "Перевод собственных средств", "Оплата по договору, плательщик {short}",
                    "Возврат долга {fio}", "Зачисление заработной платы"])), ("balance_after", NUM(0, 5000000))])
T("sbp_transfers", "Переводы через СБП", 4.0, cols=[
    ("sender_account_id", FK("bank_accounts")), ("recipient_phone", PHONE), ("recipient_fio", SHORTFIO), ("recipient_bank", CH(BANKS)),
    ("amount", NUM(10, 300000)), ("ts", DATE_AFTER("sender_account_id", "bank_accounts", "opened_at", lo=date(2021, 1, 1), sql="timestamp")),
    ("status", CH(["выполнен", "выполнен", "отклонён"])),
    ("message", CH(["", "За обед", "Долг", "На подарок", "Аренда", "Спасибо!"], null=0.5))])
T("payment_orders", "Платёжные поручения юрлиц", 2.0, cols=[
    ("corp_account_id", FK("corporate_accounts")), ("doc_no", SEQNO("ПП")),
    ("ts", DATE_AFTER("corp_account_id", "corporate_accounts", "opened_at", lo=date(2018, 1, 1), sql="timestamp")), ("amount", NUM(1000, 90000000)),
    ("payee_name", ORG), ("payee_inn", INN_ORG), ("payee_account", ACC("40702", None)), ("payee_bic", BIC),
    ("purpose", PT(["Оплата по счёту №{inn}", "Заработная плата за месяц, {fio}, счёт {card}", "Возмещение подотчётных сумм {short}"]))])
LOAN_B, LOAN_M = 36, 3      # график кредита: 1–34 ежемесячных платежа, в среднем 12
APPROVED = 7                 # из каждых 10 заявок одобряются 7 — по ним выдаются кредиты (1:1)


def app_of_loan(lid):
    return (lid - 1) // APPROVED * 10 + (lid - 1) % APPROVED + 1


def loan_of_app(aid):
    return (aid - 1) // 10 * APPROVED + (aid - 1) % 10 + 1 if (aid - 1) % 10 < APPROVED else None


T("loan_applications", "Кредитные заявки", 1.5, cols=[
    ("client_id", FK("bank_clients")), ("product_id", G(lambda r, i, C, x: r.choice([4, 4, 4, 5, 6, 3]), "bigint", parent="bank_products")),
    ("amount", G(lambda r, i, C, x: round(r.uniform(*{4: (30000, 3000000), 5: (300000, 5000000), 6: (1500000, 15000000), 3: (30000, 500000)}[x["product_id"]]), -3), "numeric(14,2)")),
    ("term_months", G(lambda r, i, C, x: len(children(loan_of_app(i), LOAN_B, LOAN_M, 31)) if loan_of_app(i) else r.choice([12, 24, 36, 60]), "int")),
    ("purpose_id", FK("loan_purposes")),
    ("monthly_income", INT(20000, 900000)), ("employer", ORG),
    ("applicant_phone", REF("client_id", "bank_clients", "phone", sql="varchar(20)", pii="Телефон")),
    ("created_at", DATE_AFTER("client_id", "bank_clients", "created_at", lo=date(2015, 1, 1), hi=date(2026, 6, 1), sql="timestamp")),
    ("decision", G(lambda r, i, C, x: "одобрено" if loan_of_app(i) else r.choice(["отказ", "отказ", "на рассмотрении"]))),
    ("score", G(lambda r, i, C, x: r.randint(620, 900) if loan_of_app(i) else r.randint(300, 640), "int"))])
T("credit_scoring", "Запросы в бюро кредитных историй", derive=("loan_applications", 1, 1), cols=[
    ("application_id", SELF("loan_applications")), ("bureau", CH(CREDIT_BUREAUS)),
    ("score", REF("application_id", "loan_applications", "score", sql="int")),
    ("requested_at", G(lambda r, i, C, x: ROW(C, "loan_applications", i)["created_at"] + timedelta(seconds=r.randrange(30, 3600)), "timestamp")),
    ("request_payload", G(lambda r, i, C, x: (lambda cid: json.dumps({k: v for k, v in person_text(ROW(C, "bank_clients", cid), ROW(C, "client_documents", cid)).items()
                                                                   if k in ("fio", "bd", "pas", "addr", "inn", "snils")}, ensure_ascii=False))(
        ROW(C, "loan_applications", i)["client_id"]), "jsonb", "Свободный текст с ПДн"))])
T("loans", "Кредитные договоры", derive=("loan_applications", APPROVED, 10), cols=[
    ("client_id", G(lambda r, i, C, x: ROW(C, "loan_applications", app_of_loan(i))["client_id"], "bigint", parent="bank_clients")),
    ("application_id", G(lambda r, i, C, x: app_of_loan(i), "bigint", parent="loan_applications")), ("contract_no", SEQNO("КД")),
    ("amount", G(lambda r, i, C, x: ROW(C, "loan_applications", app_of_loan(i))["amount"], "numeric(14,2)")),
    ("rate_pct", NUM(5, 35)),
    ("issued_at", G(lambda r, i, C, x: as_date(ROW(C, "loan_applications", app_of_loan(i))["created_at"]) + timedelta(days=r.randrange(1, 10)), "date")),
    ("maturity", G(lambda r, i, C, x: add_months(x["issued_at"], len(children(i, LOAN_B, LOAN_M, 31))), "date")),
    ("loan_account", ACC("45507")),
    ("status", G(lambda r, i, C, x: "погашен" if x["maturity"] <= END else r.choice(["действует"] * 9 + ["просрочен"])))])
T("loan_payments", "Платежи по кредитам", derive=("loans", LOAN_B, LOAN_M), cols=[
    ("loan_id", CHILD("loans", LOAN_B, LOAN_M, 31)),
    ("due_date", G(lambda r, i, C, x: add_months(ROW(C, "loans", x["loan_id"])["issued_at"], schedule_pos(x["loan_id"], LOAN_B, LOAN_M, 31, i)[0] + 1), "date")),
    ("principal", G(lambda r, i, C, x: (lambda l, kn: split_sum(float(l["amount"]), kn[1], kn[0], 0))(ROW(C, "loans", x["loan_id"]), schedule_pos(x["loan_id"], LOAN_B, LOAN_M, 31, i)), "numeric(14,2)")),
    ("interest", G(lambda r, i, C, x: (lambda l, kn: round(float(l["amount"]) * (kn[1] - kn[0]) / kn[1] * float(l["rate_pct"]) / 1200, 2))(
        ROW(C, "loans", x["loan_id"]), schedule_pos(x["loan_id"], LOAN_B, LOAN_M, 31, i)), "numeric(14,2)")),
    ("paid_at", G(lambda r, i, C, x: None if x["due_date"] > END or (ROW(C, "loans", x["loan_id"])["status"] == "просрочен" and x["due_date"] > END - timedelta(days=120))
                  else x["due_date"] - timedelta(days=r.randrange(0, 4)), "date")),
    ("overdue_days", G(lambda r, i, C, x: (END - x["due_date"]).days if x["paid_at"] is None and x["due_date"] <= END else 0, "int"))])
T("mortgages", "Ипотечные договоры", 0.4, cols=[
    ("loan_id", G(lambda r, i, C, x: pick(r, C, "loans", lambda l: ROW(C, "loan_applications", l["application_id"])["product_id"] == 6), "bigint", parent="loans")),
    ("property_address", ADDR),
    ("cadastral_no", G(lambda r, i, C, x: f"{r.randrange(1, 90):02d}:{r.randrange(1, 99):02d}:{digits(r, 7)}:{r.randrange(1, 9999)}", "varchar(24)")),
    ("property_value", G(lambda r, i, C, x: round(float(ROW(C, "loans", x["loan_id"])["amount"]) * r.uniform(1.15, 2.0), -3), "numeric(14,2)")),
    ("appraiser", ORG), ("co_borrower_fio", FIO)])
T("collaterals", "Залоговое имущество", 0.4, cols=[
    ("loan_id", FK("loans")), ("kind", CH(["автомобиль", "квартира", "земельный участок", "депозит"])),
    ("value", G(lambda r, i, C, x: round(float(ROW(C, "loans", x["loan_id"])["amount"]) * r.uniform(1.0, 1.8), -3), "numeric(14,2)")),
    ("description", G(lambda r, i, C, x: (lambda cid: (lambda d: f"Залог. Собственник {d['fio']}, паспорт {d['pas']}, адрес регистрации: {d['addr']}.")(
        person_text(ROW(C, "bank_clients", cid), ROW(C, "client_documents", cid))))(ROW(C, "loans", x["loan_id"])["client_id"]), "text", "Свободный текст с ПДн"))])
T("guarantors", "Поручители по кредитам", 0.3, cols=[
    ("loan_id", FK("loans")), ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("birth_date", BIRTH()),
    ("passport_series", PSER), ("passport_no", PNUM), ("address", ADDR), ("phone", PHONE)])
T("deposits", "Вклады", 1.0, cols=[
    ("client_id", G(lambda r, i, C, x: ROW(C, "bank_accounts", x.setdefault("_acc", r.randrange(1, C["bank_accounts"] + 1)))["client_id"], "bigint", parent="bank_clients")),
    ("account_id", G(lambda r, i, C, x: x["_acc"], "bigint", parent="bank_accounts")), ("contract_no", SEQNO("ДВ")), ("amount", NUM(10000, 30000000)),
    ("rate_pct", NUM(3, 22)), ("opened_at", DATE_AFTER("account_id", "bank_accounts", "opened_at")),
    ("term_days", CH([91, 181, 367, 548, 730, 1095], "int")), ("capitalization", BOOL(0.6)),
    ("heir_fio", G(lambda r, i, C, x: " ".join(person(r)[:3]) if r.random() < 0.3 else None, "text", "ФИО (полное)"))])
T("overdue_collections", "Работа с просроченной задолженностью", 0.6, cols=[
    ("loan_id", G(lambda r, i, C, x: pick(r, C, "loans", lambda l: l["status"] == "просрочен"), "bigint", parent="loans")),
    ("debtor_fio", G(lambda r, i, C, x: person_text(ROW(C, "bank_clients", ROW(C, "loans", x["loan_id"])["client_id"]))["fio"], "text", "ФИО (полное)")),
    ("debtor_phone", G(lambda r, i, C, x: ROW(C, "bank_clients", ROW(C, "loans", x["loan_id"])["client_id"])["phone"], "varchar(20)", "Телефон")),
    ("debtor_address", G(lambda r, i, C, x: ROW(C, "bank_clients", ROW(C, "loans", x["loan_id"])["client_id"])["reg_address"], "text", "Адрес")),
    ("overdue_amount", G(lambda r, i, C, x: money_sum(v for p in children(x["loan_id"], LOAN_B, LOAN_M, 31) if ROW(C, "loan_payments", p)["overdue_days"] > 0
                                                     for v in (ROW(C, "loan_payments", p)["principal"], ROW(C, "loan_payments", p)["interest"])), "numeric(14,2)")),
    ("contacted_at", G(lambda r, i, C, x: rts_between(r, END - timedelta(days=100)), "timestamp")),
    ("result", CH(["обещание оплаты", "не дозвонились", "отказ", "реструктуризация"])),
    ("note", G(lambda r, i, C, x: (lambda cid: (lambda d: f"Звонок {d['fio']} по тел. {d['phone']}. Сверены паспортные данные {d['pas']}. Адрес для претензии: {d['addr']}.")(
        person_text(ROW(C, "bank_clients", cid), ROW(C, "client_documents", cid))))(ROW(C, "loans", x["loan_id"])["client_id"]), "text", "Свободный текст с ПДн"))])
T("online_banking_users", "Пользователи интернет-банка", 1.5, cols=[
    ("client_id", FK("bank_clients")),
    ("login", G(lambda r, i, C, x: translit(ROW(C, "bank_clients", x["client_id"])["last_name"]) + str(r.randrange(1000)), "text", "Логин")),
    ("phone", REF("client_id", "bank_clients", "phone", sql="varchar(20)", pii="Телефон")), ("email", REF("client_id", "bank_clients", "email", pii="E-mail")),
    ("password_hash", PWDH), ("registered_at", DATE_AFTER("client_id", "bank_clients", "created_at", lo=date(2012, 1, 1), sql="timestamp")), ("last_login_ip", IP)])
T("online_banking_sessions", "Сессии интернет-банка", 5.0, cols=[
    ("user_id", FK("online_banking_users")), ("started_at", DATE_AFTER("user_id", "online_banking_users", "registered_at", lo=date(2023, 1, 1), sql="timestamp")),
    ("ip_address", IP),
    ("device", CH(["Android", "iOS", "Windows", "macOS"])), ("lat", LAT), ("lon", LON)])
T("bank_complaints", "Обращения клиентов банка", 1.2, cols=[
    ("client_id", FK("bank_clients")), ("channel", CH(CHANNELS)), ("created_at", DATE_AFTER("client_id", "bank_clients", "created_at", lo=date(2016, 1, 1), sql="timestamp")),
    ("subject", CH(["Списание без согласия", "Блокировка карты", "Ошибочный перевод", "Начисление процентов", "Смена паспорта", "Мошенничество"])),
    ("body", TEXT_OF("client_id", "bank_clients", "client_documents",
                     "Я, {fio}, паспорт {pas}, проживаю: {addr}. По моей карте прошло списание, которое я не совершал(а). Тел. {phone}.")),
    ("status", CH(["open", "in_progress", "closed", "closed"]))])
T("bank_calls", "Звонки в контакт-центр банка", 2.0, cols=[
    ("client_id", FK("bank_clients")), ("phone", REF("client_id", "bank_clients", "phone", sql="varchar(20)", pii="Телефон")),
    ("operator_id", FK("bank_employees")), ("started_at", DATE_AFTER("client_id", "bank_clients", "created_at", lo=date(2020, 1, 1), sql="timestamp")),
    ("duration_s", INT(15, 2400)),
    ("transcript", TEXT_OF("client_id", "bank_clients", "client_documents",
                           ["Оператор: Назовите ФИО и кодовое слово. Клиент: {fio}. Оператор: Дата рождения? Клиент: {bd}. Паспорт {pas}.",
                            "Клиент {short}: заблокируйте карту. Оператор: Подтвердите адрес регистрации. Клиент: {addr}."]))])
T("aml_alerts", "Подозрительные операции (115-ФЗ)", 0.4, cols=[
    ("transaction_id", FK("account_transactions")),
    ("client_id", G(lambda r, i, C, x: ROW(C, "bank_accounts", ROW(C, "account_transactions", x["transaction_id"])["account_id"])["client_id"], "bigint", parent="bank_clients")),
    ("rule", CH(["Транзитные операции", "Обналичивание", "Дробление платежей", "Операции с высокорисковыми странами", "Нетипичный объём"])),
    ("amount", REF("transaction_id", "account_transactions", "amount", sql="numeric(14,2)")),
    ("created_at", G(lambda r, i, C, x: ROW(C, "account_transactions", x["transaction_id"])["ts"] + timedelta(seconds=r.randrange(60, 86400 * 3)), "timestamp")),
    ("officer_id", FK("bank_employees")),
    ("comment", TEXT_OF("client_id", "bank_clients", "client_documents", "Клиент {fio}, паспорт {pas}, адрес {addr}: запрошены документы об источнике средств."))])
T("safe_deposit_boxes", "Аренда банковских ячеек", 0.1, cols=[
    ("client_id", FK("bank_clients")), ("branch_id", FK("bank_branches")), ("box_no", INT(1, 900)), ("rented_from", DT(2010, 2026)),
    ("rented_to", AFTER("rented_from", 30, 1095)), ("trustee_fio", FIO)])
T("powers_of_attorney", "Доверенности", 0.3, cols=[
    ("client_id", FK("bank_clients")), ("trustee_fio", FIO), ("trustee_passport", PFULL), ("trustee_address", ADDR),
    ("issued_at", DATE_AFTER("client_id", "bank_clients", "created_at", lo=date(2015, 1, 1))), ("valid_till", AFTER("issued_at", 30, 1825)),
    ("notary", G(lambda r, i, C, x: f"Нотариус {r.choice(SUR_M)} {r.choice(M_NAMES)[0][0]}.{r.choice(M_NAMES)[0][0]}.", "text"))])


# ============================= ИНТЕРНЕТ-МАГАЗИН ============================
theme("ecommerce")
SHOP_BRANDS = ["Альфа", "Вега", "Норд", "Полюс", "Сфера", "ТехноЛайн", "Уют", "Стиль", "Зенит", "Аврора", "Космос", "Радуга"]
SHOP_GOODS = {  # категория -> [(товар, цена от, цена до ₽, вес от, вес до кг)]
    "Электроника": [("Смартфон", 7000, 150000, 0.15, 0.25), ("Наушники беспроводные", 1500, 35000, 0.05, 0.4),
                    ("Планшет", 9000, 120000, 0.3, 0.7), ("Умные часы", 2500, 60000, 0.04, 0.1),
                    ("Power bank", 900, 6000, 0.2, 0.5), ("Ноутбук", 30000, 250000, 1.1, 3.0)],
    "Бытовая техника": [("Пылесос", 4000, 70000, 2.5, 8), ("Чайник", 900, 9000, 0.8, 1.8), ("Микроволновая печь", 5000, 25000, 10, 16),
                        ("Кофемашина", 15000, 150000, 4, 12), ("Утюг", 1500, 12000, 1, 2.2), ("Блендер", 2000, 15000, 1, 4)],
    "Одежда": [("Футболка", 500, 4000, 0.15, 0.3), ("Джинсы", 1800, 12000, 0.5, 0.9), ("Куртка", 3500, 35000, 0.8, 2.5),
               ("Худи", 1500, 9000, 0.4, 0.8), ("Платье", 1500, 15000, 0.2, 0.6), ("Рубашка", 1200, 8000, 0.2, 0.4)],
    "Обувь": [("Кроссовки", 2500, 20000, 0.6, 1.2), ("Ботинки", 3500, 25000, 1, 2), ("Туфли", 2500, 18000, 0.5, 1),
              ("Сандалии", 1000, 7000, 0.3, 0.7), ("Кеды", 1500, 9000, 0.5, 1)],
    "Детские товары": [("Коляска", 12000, 90000, 7, 15), ("Конструктор", 800, 15000, 0.3, 3), ("Автокресло", 5000, 40000, 3, 10),
                       ("Кукла", 500, 6000, 0.2, 1), ("Подгузники", 900, 3500, 1.5, 4)],
    "Книги": [("Роман", 350, 1500, 0.3, 0.7), ("Учебник", 500, 3000, 0.4, 1.2), ("Детская книга", 300, 1500, 0.2, 0.8),
              ("Комикс", 400, 1800, 0.2, 0.6), ("Справочник", 600, 4000, 0.5, 1.5)],
    "Продукты": [("Кофе в зёрнах", 500, 3500, 0.25, 1), ("Чай листовой", 250, 2500, 0.1, 0.5), ("Шоколад", 80, 600, 0.08, 0.2),
                 ("Оливковое масло", 600, 2500, 0.5, 1), ("Мёд", 400, 2000, 0.3, 1)],
    "Красота и здоровье": [("Шампунь", 250, 2500, 0.25, 1), ("Крем для лица", 400, 8000, 0.05, 0.2), ("Зубная щётка", 150, 9000, 0.03, 0.6),
                           ("Парфюм", 1500, 25000, 0.1, 0.4), ("Витамины", 300, 3000, 0.05, 0.3)],
    "Спорт и отдых": [("Велосипед", 12000, 120000, 10, 18), ("Гантели", 1000, 12000, 2, 20), ("Палатка", 3000, 40000, 2, 8),
                      ("Коврик для йоги", 600, 5000, 0.5, 2), ("Самокат", 3000, 40000, 3, 15)],
    "Дом и сад": [("Постельное бельё", 1500, 12000, 1, 2.5), ("Сковорода", 800, 9000, 0.8, 2.5), ("Набор инструментов", 1500, 25000, 1.5, 12),
                  ("Лампа", 700, 9000, 0.3, 2), ("Садовый шланг", 600, 5000, 1, 4)],
    "Зоотовары": [("Корм для кошек", 300, 5000, 0.4, 10), ("Корм для собак", 400, 7000, 1, 15), ("Лежанка", 700, 6000, 0.5, 3),
                  ("Когтеточка", 500, 8000, 0.8, 12)],
    "Автотовары": [("Видеорегистратор", 2000, 25000, 0.1, 0.4), ("Автомобильный пылесос", 1500, 8000, 0.8, 2),
                   ("Коврики в салон", 1200, 9000, 2, 6), ("Зарядное устройство", 1500, 15000, 1, 5)],
}
SHOP_CATS = list(SHOP_GOODS)
SEARCHES = ["смартфон", "наушники беспроводные", "кроссовки мужские", "детская коляска", "кофемашина", "платье летнее",
            "пылесос робот", "корм для кошек", "палатка 4 местная", "подарок маме", "видеорегистратор", "постельное бельё евро"]
RETURN_REASONS = ["Не подошёл размер", "Брак", "Не соответствует описанию", "Передумал", "Повреждён при доставке", "Пришёл не тот товар"]


def HEX(n, sql=None):
    return G(lambda r, i, C, x: hashlib.md5(f"{i}{r.random()}".encode()).hexdigest()[:n], sql or f"varchar({n})")


def _nice_price(v):
    """Цена «как в магазине»: 1 490, 12 990, 349."""
    if v >= 1000:
        return float(max(990, int(round(v, -2)) - 10))
    return float(max(49, int(round(v, -1)) - 1))


@functools.lru_cache(maxsize=200_000)
def product_attrs(pid):
    """Свойства товара детерминированно по id: (категория 1..N, название, бренд, цена, вес).
    Нужны, чтобы цены в корзинах, заказах и возвратах совпадали с карточкой товара."""
    r = random.Random(pid * 7919 + 17)
    ci = r.randrange(len(SHOP_CATS))
    noun, plo, phi, wlo, whi = r.choice(SHOP_GOODS[SHOP_CATS[ci]])
    brand = r.choice(SHOP_BRANDS)
    name = f"{noun} {brand} {r.choice('ABCDEKMNPSTX')}{r.randrange(10, 999)}"
    price = _nice_price(plo * (phi / plo) ** r.random())  # лог-равномерно: дешёвых моделей больше
    return ci + 1, name, brand, price, round(r.uniform(wlo, whi), 2)


def _item(iid, C):
    """Позиция заказа детерминированно по id: (товар, кол-во, цена за штуку)."""
    return _item_n(iid, C["products"])


@functools.lru_cache(maxsize=100_000)
def _item_n(iid, n_products):
    pid = (iid * 2654435761) % n_products + 1
    r = random.Random(iid * 31 + 7)
    qty = r.choice([1, 1, 1, 1, 1, 2, 2, 3]) if product_attrs(pid)[3] < 30000 else 1
    disc = r.choice([0, 0, 0, 0.05, 0.1, 0.15])
    return pid, qty, _nice_price(product_attrs(pid)[3] * (1 - disc))


# --- структура заказов и корзин: всё вычисляется из id, поэтому таблицы согласованы при параллельной загрузке ---
ORDER_B, ORDER_M = 10, 4   # блок из 10 позиций делится на 4 заказа (1–7 позиций в заказе, в среднем 2,5)
CART_B, CART_M = 6, 2      # блок из 6 позиций делится на 2 корзины
DELIVERY_FEE = {1: 299.0, 4: 199.0}  # курьер, почта; ПВЗ, постамат, самовывоз — бесплатно
FREE_DELIVERY_FROM = 3000


def promo_pct(promo_id):
    return random.Random(promo_id * 97 + 3).choice([5, 10, 10, 15, 15, 20, 25, 30])


@functools.lru_cache(maxsize=100_000)
def _order_n(oid, n_products, n_promos):
    """Заказ: (способ доставки, статус, промокод, сумма товаров, скидка, доставка, итого, дата оформления)."""
    r = random.Random(oid * 131 + 5)
    created = datetime(2018, 1, 1) + timedelta(seconds=r.randrange(275_000_000))
    method = r.choices([1, 2, 3, 4, 5], [35, 40, 12, 5, 8])[0]
    status = r.choices([1, 2, 3, 4, 5, 6, 7], [3, 5, 4, 7, 70, 7, 4])[0]
    promo = r.randrange(1, n_promos + 1) if r.random() < 0.2 else None
    items_total = round(sum(q * pr for _, q, pr in (_item_n(i, n_products) for i in children(oid, ORDER_B, ORDER_M, 1))), 2)
    discount = pct(items_total, promo_pct(promo) / 100) if promo else 0.0
    fee = 0.0 if items_total >= FREE_DELIVERY_FROM else DELIVERY_FEE.get(method, 0.0)
    return method, status, promo, items_total, discount, fee, round(items_total - discount + fee, 2), created


def order(oid, C):
    return _order_n(oid, C["products"], C["promo_codes"])


@functools.lru_cache(maxsize=100_000)
def recipient(oid):
    """Получатель заказа (одинаковый в заказе и доставке)."""
    r = random.Random(oid * 7 + 99)
    ln, fn, mn, _ = person(r)
    return f"{ln} {fn} {mn}", phone(r), address(r)[0]


@functools.lru_cache(maxsize=100_000)
def _cart_item_n(cid, n_products):
    r = random.Random(cid * 53 + 11)
    pid = r.randrange(1, n_products + 1)
    price = product_attrs(pid)[3]
    return pid, (r.choice([1, 1, 1, 2, 3]) if price < 30000 else 1), price


def cart(cart_id, C):
    """(кол-во единиц, сумма) корзины."""
    its = [_cart_item_n(i, C["products"]) for i in children(cart_id, CART_B, CART_M, 2)]
    return sum(q for _, q, _ in its), round(sum(q * pr for _, q, pr in its), 2)


def return_item(rid, C):
    """Позиция для возврата: берём только из доставленных заказов (статус «Доставлен» или «Возврат»)."""
    n = C["shop_order_items"]
    for k in range(200):
        iid = (rid * 2246822519 + k * 40503 + 3) % n + 1
        if order(parent_of(iid, ORDER_B, ORDER_M, 1), C)[1] in (5, 7):
            return iid
    return iid


def product_seller(pid, C):
    return random.Random(pid * 13 + 1).randrange(1, C["sellers"] + 1)


def short_name(fio):
    ln, fn, mn = fio.split()
    return f"{ln} {fn[0]}.{mn[0]}."


def delivery_times(oid, C):
    """(отгрузка, вручение) заказа: отгрузка через 0,5–3 дня после оформления, вручение через 1 ч – 7 дней."""
    status, created = order(oid, C)[1], order(oid, C)[7]
    if status in (1, 2, 3, 6):
        return None, None
    r = random.Random(oid * 17 + 3)
    shipped = created + timedelta(seconds=r.randrange(43200, 259200))
    return shipped, (shipped + timedelta(seconds=r.randrange(3600, 604800)) if status in (5, 7) else None)


def after(base, lo_s, hi_s, r):
    return base + timedelta(seconds=r.randrange(lo_s, hi_s))


ORD = lambda k: (lambda r, i, C, x: order(i, C)[k])

D("shop_categories", "Категории товаров", SHOP_CATS)
D("shop_order_statuses", "Статусы заказов", ["Оформлен", "Оплачен", "Собирается", "Передан в доставку", "Доставлен", "Отменён", "Возврат"])
D("delivery_methods", "Способы доставки", ["Курьер", "Пункт выдачи", "Постамат", "Почта", "Самовывоз из магазина"])
D("shop_payment_methods", "Способы оплаты", ["Банковская карта онлайн", "СБП", "Оплата при получении", "Рассрочка", "Подарочный сертификат", "Баллы"])
T("sellers", "Продавцы маркетплейса (юрлица)", fixed=600, cols=[
    ("name", ORG), ("inn", INN_ORG), ("kpp", KPP), ("ogrn", OGRN), ("legal_address", ORGADDR), ("contact_fio", FIO),
    ("contact_phone", PHONE), ("contact_email", EMAIL), ("bank_account", ACC("40702", None)), ("bic", BIC),
    ("registered_at", DT(2016, 2026)), ("rating", NUM(3, 5))])
T("seller_individuals", "Продавцы-ИП и самозанятые", 0.15, cols=[
    ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("birth_date", BIRTH(1960, 2005)), ("passport", PFULL),
    ("passport_issued_by", PISS), ("reg_address", ADDR), ("inn", INN), ("phone", PHONE), ("email", EMAIL),
    ("tax_regime", CH(["ИП, УСН", "ИП, патент", "Самозанятый (НПД)"])), ("bank_account", ACC("40802")), ("registered_at", DT(2019, 2026))])
T("fulfillment_centers", "Склады (фулфилмент)", fixed=30, cols=[
    ("name", G(lambda r, i, C, x: f"Фулфилмент-центр №{i}")), ("city", CITY), ("address", ORGADDR), ("area_m2", INT(5000, 150000))])
T("pickup_points", "Пункты выдачи и постаматы", fixed=2000, cols=[
    ("kind", CH(["ПВЗ", "ПВЗ", "постамат"])), ("city", CITY), ("address", ORGADDR),
    ("work_hours", CH(["09:00–21:00", "10:00–22:00", "круглосуточно"])), ("opened_at", DT(2018, 2026))])
T("products", "Товары", 1.5, cols=[
    ("seller_id", G(lambda r, i, C, x: product_seller(i, C), "bigint", parent="sellers")),
    ("category_id", G(lambda r, i, C, x: product_attrs(i)[0], "bigint", parent="shop_categories")),
    ("sku", SEQNO("SKU")), ("name", G(lambda r, i, C, x: product_attrs(i)[1])), ("brand", G(lambda r, i, C, x: product_attrs(i)[2])),
    ("price", G(lambda r, i, C, x: product_attrs(i)[3], "numeric(14,2)")), ("weight_kg", G(lambda r, i, C, x: product_attrs(i)[4], "numeric(14,2)")),
    ("rating", G(lambda r, i, C, x: round(r.triangular(2.5, 5, 4.7), 1), "numeric(14,2)")),
    ("created_at", TS(2017, 2026)), ("is_active", BOOL(0.9))])
T("product_stock", "Остатки товаров на складах", 1.0, cols=[
    ("product_id", FK("products")), ("center_id", FK("fulfillment_centers")), ("qty", INT(0, 3000)), ("updated_at", TS(2025, 2026))])
T("shop_customers", "Покупатели", 3.0, cols=[
    ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("gender", SEX), ("birth_date", BIRTH(1940, 2008)),
    ("phone", PHONE), ("email", EMAIL), ("address", ADDR), ("city", CITY), ("registered_at", TS(2015, 2026)),
    ("loyalty_level", CH(["Базовый", "Серебряный", "Золотой", "Платиновый"])), ("marketing_consent", BOOL(0.6)), ("last_login_ip", IP)])
T("shop_logins", "Учётные записи покупателей", derive=("shop_customers", 1, 1), cols=[
    ("customer_id", SELF("shop_customers")), ("login", REF("customer_id", "shop_customers", "email", pii="E-mail")),
    ("phone", REF("customer_id", "shop_customers", "phone", sql="varchar(20)", pii="Телефон")), ("password_hash", PWDH), ("two_factor", BOOL(0.3)),
    ("created_at", REF("customer_id", "shop_customers", "registered_at", sql="timestamp"))])
T("customer_delivery_addresses", "Адреса доставки покупателей", 2.5, cols=[
    ("customer_id", FK("shop_customers")), ("label", CH(["Дом", "Работа", "Родители", "Дача"])), ("recipient_fio", FIO),
    ("address", ADDR), ("courier_note", PT(["Домофон {dom}, позвонить за час: {phone}", "Оставить у двери, получатель {short}", ""], dom=["12", "45К", "103", "7"])),
    ("is_default", BOOL(0.4))])
T("saved_cards", "Сохранённые карты покупателей", 1.5, cols=[
    ("customer_id", FK("shop_customers")), ("card_no", CARD), ("holder_name", HOLDER("customer_id", "shop_customers")), ("expiry", EXPIRY),
    ("token", HEX(32)), ("added_at", DATE_AFTER("customer_id", "shop_customers", "registered_at", sql="timestamp"))])
T("promo_codes", "Промокоды", fixed=1000, cols=[
    ("code", G(lambda r, i, C, x: f"PROMO{i:04d}{r.choice('ABCDEFGHKMNPRSTUVWXYZ')}", "varchar(12)")), ("discount_pct", G(lambda r, i, C, x: promo_pct(i), "int")),
    ("valid_from", DT(2020, 2026)), ("valid_to", AFTER("valid_from", 7, 120))])
T("carts", "Корзины", 2.0, cols=[
    ("customer_id", FK("shop_customers")), ("created_at", TS(2022, 2026)), ("updated_at", TS(2024, 2026)),
    ("items_count", G(lambda r, i, C, x: cart(i, C)[0], "int")), ("total", G(lambda r, i, C, x: cart(i, C)[1], "numeric(14,2)")),
    ("abandoned", BOOL(0.4))])
T("cart_items", "Товары в корзинах", derive=("carts", CART_B, CART_M), cols=[
    ("cart_id", G(lambda r, i, C, x: parent_of(i, CART_B, CART_M, 2), "bigint", parent="carts")),
    ("product_id", G(lambda r, i, C, x: _cart_item_n(i, C["products"])[0], "bigint", parent="products")),
    ("qty", G(lambda r, i, C, x: _cart_item_n(i, C["products"])[1], "int")),
    ("price", G(lambda r, i, C, x: _cart_item_n(i, C["products"])[2], "numeric(14,2)"))])
T("shop_orders", "Заказы", 4.0, cols=[
    ("customer_id", FK("shop_customers")), ("created_at", G(ORD(7), "timestamp")),
    ("status_id", G(ORD(1), "bigint", parent="shop_order_statuses")), ("delivery_method_id", G(ORD(0), "bigint", parent="delivery_methods")),
    ("pickup_point_id", G(lambda r, i, C, x: r.randrange(1, C["pickup_points"] + 1) if order(i, C)[0] in (2, 3) else None, "bigint", parent="pickup_points")),
    ("recipient_fio", G(lambda r, i, C, x: recipient(i)[0], "text", "ФИО (полное)")),
    ("recipient_phone", G(lambda r, i, C, x: recipient(i)[1], "varchar(20)", "Телефон")),
    ("delivery_address", G(lambda r, i, C, x: recipient(i)[2] if order(i, C)[0] in (1, 4) else None, "text", "Адрес")),
    ("promo_code_id", G(ORD(2), "bigint", parent="promo_codes")),
    ("items_total", G(ORD(3), "numeric(14,2)")), ("discount", G(ORD(4), "numeric(14,2)")),
    ("delivery_cost", G(ORD(5), "numeric(14,2)")), ("total", G(ORD(6), "numeric(14,2)")),
    ("comment", G(lambda r, i, C, x: r.choice([f"Позвонить получателю {short_name(recipient(i)[0])} по номеру {recipient(i)[1]}",
                                               f"Подъезд {r.randrange(1, 9)}, код домофона {r.randrange(10, 400)}",
                                               "Не звонить, оставить у двери", None]), "text", "Свободный текст с ПДн"))])
T("shop_order_items", "Позиции заказов", derive=("shop_orders", ORDER_B, ORDER_M), cols=[
    ("order_id", G(lambda r, i, C, x: parent_of(i, ORDER_B, ORDER_M, 1), "bigint", parent="shop_orders")),
    ("product_id", G(lambda r, i, C, x: _item(i, C)[0], "bigint", parent="products")),
    ("seller_id", G(lambda r, i, C, x: product_seller(_item(i, C)[0], C), "bigint", parent="sellers")),
    ("qty", G(lambda r, i, C, x: _item(i, C)[1], "int")),
    ("price", G(lambda r, i, C, x: _item(i, C)[2], "numeric(14,2)")),
    ("amount", G(lambda r, i, C, x: round(_item(i, C)[1] * _item(i, C)[2], 2), "numeric(14,2)"))])
PAY_STATUS = {1: "ожидает оплаты", 6: "отменено", 7: "возврат"}
T("shop_payments", "Оплаты заказов", derive=("shop_orders", 1, 1), cols=[
    ("order_id", G(lambda r, i, C, x: i, "bigint", parent="shop_orders")), ("payment_method_id", FK("shop_payment_methods")),
    ("amount", G(ORD(6), "numeric(14,2)")),
    ("paid_at", G(lambda r, i, C, x: None if order(i, C)[1] == 1 else after(order(i, C)[7], 60, 3600, r), "timestamp")),
    ("card_no", G(lambda r, i, C, x: luhn_card(r) if r.random() < 0.7 else None, "varchar(16)", "Номер банковской карты")),
    ("payer_fio", G(lambda r, i, C, x: person_text(ROW(C, "shop_customers", ROW(C, "shop_orders", i)["customer_id"]))["fio"], "text", "ФИО (полное)")),
    ("status", G(lambda r, i, C, x: PAY_STATUS.get(order(i, C)[1], "успешно"))), ("acquirer_txn_id", HEX(24))])
T("couriers", "Курьеры", 0.1, cols=[
    ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("birth_date", BIRTH(1965, 2006)), ("passport_series", PSER),
    ("passport_no", PNUM), ("address", ADDR), ("phone", PHONE), ("inn", INN), ("vehicle_plate", PLATE), ("hired_at", DT(2018, 2026))])
T("deliveries", "Доставки", derive=("shop_orders", 1, 1), cols=[
    ("order_id", G(lambda r, i, C, x: i, "bigint", parent="shop_orders")), ("center_id", FK("fulfillment_centers")),
    ("courier_id", G(lambda r, i, C, x: r.randrange(1, C["couriers"] + 1) if order(i, C)[0] == 1 else None, "bigint", parent="couriers")),
    ("tracking_no", G(lambda r, i, C, x: f"TRK{i:010d}", "varchar(14)")),
    ("shipped_at", G(lambda r, i, C, x: delivery_times(i, C)[0], "timestamp")),
    ("delivered_at", G(lambda r, i, C, x: delivery_times(i, C)[1], "timestamp")),
    ("recipient_fio", G(lambda r, i, C, x: recipient(i)[0], "text", "ФИО (полное)")),
    ("recipient_address", G(lambda r, i, C, x: recipient(i)[2] if order(i, C)[0] in (1, 4) else None, "text", "Адрес")),
    ("handover_note", G(lambda r, i, C, x: None if not x["delivered_at"] else r.choice([
        f"Вручено лично {short_name(recipient(i)[0])}",
        f"Вручено по паспорту {digits(r, 2)} {digits(r, 2)} {digits(r, 6)}, получатель {recipient(i)[0]}",
        f"Оставлено у двери, фото отправлено на {recipient(i)[1]}"]), "text", "Свободный текст с ПДн"))])
T("returns", "Возвраты", 0.8, cols=[
    ("order_id", G(lambda r, i, C, x: parent_of(return_item(i, C), ORDER_B, ORDER_M, 1), "bigint", parent="shop_orders")),
    ("item_id", G(lambda r, i, C, x: return_item(i, C), "bigint", parent="shop_order_items")),
    ("reason", CH(RETURN_REASONS)), ("created_at", G(lambda r, i, C, x: after(delivery_times(x["order_id"], C)[1] or order(x["order_id"], C)[7], 86400, 14 * 86400, r), "timestamp")),
    ("refund_amount", G(lambda r, i, C, x: round(_item(x["item_id"], C)[1] * _item(x["item_id"], C)[2], 2), "numeric(14,2)")),
    ("refund_card", CARD), ("status", CH(["создан", "товар получен", "деньги возвращены", "отказ"])),
    ("comment", PT("Возврат оформил {fio}, тел. {phone}. Забрать товар по адресу: {addr}."))])
T("product_reviews", "Отзывы о товарах", 3.0, cols=[
    ("product_id", FK("products")), ("customer_id", FK("shop_customers")), ("rating", INT(1, 5)),
    ("created_at", DATE_AFTER("customer_id", "shop_customers", "registered_at", sql="timestamp")),
    ("author_name", G(lambda r, i, C, x: (lambda c: f"{c['first_name']} {c['last_name'][0]}.")(ROW(C, "shop_customers", x["customer_id"])), "text", "ФИО (сокращённое)")),
    ("text", G(lambda r, i, C, x: (lambda c: r.choice(["Всё отлично, доставили быстро!", "Курьер опоздал, но товар хороший.",
                                                       f"Брак, пишите мне {c['email']}, расскажу подробности.", "Не соответствует описанию."]))(
        ROW(C, "shop_customers", x["customer_id"])), "text", "Свободный текст с ПДн"))])
T("product_questions", "Вопросы о товарах", 1.0, cols=[
    ("product_id", FK("products")), ("customer_id", FK("shop_customers")), ("created_at", TS(2018, 2026)),
    ("question", PT(["Есть ли доставка в {city}?", "Перезвоните, пожалуйста: {phone}", "Подойдёт ли для ребёнка 5 лет?"], city=[c[0] for c in CITIES])),
    ("answer", CH(["Да", "Уточните у продавца", "Нет", ""], null=0.3))])
T("wishlists", "Избранное", 1.5, cols=[
    ("customer_id", FK("shop_customers")), ("product_id", FK("products")), ("added_at", TS(2019, 2026))])
T("product_views", "Просмотры товаров (клик-стрим)", 12.0, cols=[
    ("customer_id", FK("shop_customers", null=0.3)), ("product_id", FK("products")), ("ts", TS(2025, 2026)), ("session_id", HEX(16)),
    ("ip_address", IP), ("user_agent", CH(["Chrome 129 / Windows 11", "Safari / iOS 17", "Chrome / Android 14", "Яндекс Браузер / Windows 10", "Firefox / Linux"])),
    ("referrer", CH(["поиск", "реклама", "рассылка", "прямой заход", "соцсети"]))])
T("search_queries", "Поисковые запросы", 4.0, cols=[
    ("customer_id", FK("shop_customers", null=0.4)), ("ts", TS(2025, 2026)), ("query", CH(SEARCHES)), ("results", INT(0, 5000))])
T("shop_support_chats", "Чаты поддержки", 1.2, cols=[
    ("customer_id", FK("shop_customers")), ("order_id", FK("shop_orders", null=0.3)),
    ("created_at", DATE_AFTER("customer_id", "shop_customers", "registered_at", sql="timestamp")), ("channel", CH(["чат", "email", "телефон", "мессенджер"])),
    ("transcript", TEXT_OF("customer_id", "shop_customers", None,
                           ["Клиент: Здравствуйте, это {fio}. Заказ не доставлен по адресу {addr}. Мой телефон {phone}.",
                            "Клиент {short}: верните деньги на карту. Оператор: Уточните e-mail. Клиент: {email}."])),
    ("status", CH(["open", "closed", "closed"]))])
T("shop_notifications", "Уведомления покупателям", 5.0, cols=[
    ("customer_id", FK("shop_customers")), ("channel", CH(["sms", "email", "push"])), ("sent_at", TS(2023, 2026)),
    ("body", PT(["Заказ передан курьеру. Получатель {short}, тел. {phone}.", "Ваш код получения: {code}", "Скидка 15% для вас, {short}!"],
                code=["4821", "1937", "7710", "5506"]))])
T("loyalty_transactions", "Начисления и списания баллов", 3.0, cols=[
    ("customer_id", FK("shop_customers")), ("ts", TS(2019, 2026)), ("points", INT(-5000, 5000)),
    ("reason", CH(["покупка", "отзыв", "день рождения", "списание при оплате", "сгорание"]))])
T("gift_certificates", "Подарочные сертификаты", 0.3, cols=[
    ("code", HEX(12)), ("amount", CH([1000, 3000, 5000, 10000, 15000], "int")), ("buyer_id", FK("shop_customers")),
    ("recipient_fio", FIO), ("recipient_email", EMAIL), ("message", PT(["С днём рождения, {short}!", "Для {fio}. Поздравляем!", ""])),
    ("issued_at", TS(2019, 2026))])
T("seller_payouts", "Выплаты продавцам", 1.0, cols=[
    ("seller_id", FK("sellers")), ("period", DT(2019, 2026)), ("amount", NUM(1000, 30000000)), ("bank_account", ACC("40702", None)),
    ("status", CH(["выплачено", "выплачено", "в обработке", "удержано"]))])


# ======================= ТРИ КАТЕГОРИИ ПДн В КОММЕНТАРИЯХ ====================
PII_CATEGORIES = ("ФИО", "Адрес", "Паспорт")


def pii_of(label, mode="three"):
    """Метка генератора -> (категория, уточнение) или None.

    mode="three": в комментарии и каталог попадают только ФИО, Адрес и Паспорт.
    mode="all":   помечаются все ПДн (категория = исходная метка).
    """
    if not label:
        return None
    for cat in PII_CATEGORIES:
        if label == cat or label.startswith(cat + " "):
            detail = label[len(cat):].strip(" ()")
            return cat, detail
    return (label, "") if mode == "all" else None


# ============================ ШИРОКИЕ ТАБЛИЦЫ ===============================
def _addr_only(r, i, C, x):
    return address(r)[0]


def _passport_full(r, i, C, x):
    return f"{digits(r, 2)} {digits(r, 2)} {digits(r, 6)}"


WIDE_PII = {  # группа -> варианты наборов колонок
    "ФИО": [[("last_name", LN), ("first_name", FN), ("middle_name", MN), ("full_name", FIO)],
            [("last_name", LN), ("first_name", FN), ("middle_name", MN)],
            [("full_name", FIO)],
            [("client_fio", FIO), ("contact_fio", G(lambda r, i, C, x: " ".join(person(r)[:3]), "text", "ФИО (полное)"))]],
    "Адрес": [[("reg_address", ADDR), ("fact_address", G(_addr_only, "text", "Адрес"))],
              [("address", ADDR)],
              [("reg_address", ADDR), ("fact_address", G(_addr_only, "text", "Адрес")), ("delivery_address", G(_addr_only, "text", "Адрес"))]],
    "Паспорт": [[("passport_series", PSER), ("passport_number", PNUM), ("passport_issued_by", PISS),
                 ("passport_issue_date", PDATE()), ("passport_dept_code", G(DEPCODE, "varchar(7)", "Паспорт (код подразделения)"))],
                [("passport_series", PSER), ("passport_number", PNUM)],
                [("passport", G(_passport_full, "varchar(12)", "Паспорт (серия и номер)")), ("passport_issued_by", PISS), ("passport_issue_date", PDATE())]],
}
WIDE_POOL = [
    ("doc_no", SEQNO("ДОК")), ("external_id", G(lambda r, i, C, x: hashlib.md5(f"w{i}{r.random()}".encode()).hexdigest()[:20], "varchar(20)")),
    ("source_system", CH(["1С:ЗУП", "SAP ERP", "CRM", "Портал", "Колл-центр"])), ("status", CH(["новый", "в работе", "закрыт", "архив"])),
    ("category", CH(["A", "B", "C", "D"])), ("priority", INT(1, 5)), ("department", CH(DEPTS)), ("position", CH(POSITIONS)),
    ("plant", CH([p[0] for p in PLANTS])), ("city", CITY), ("org_name", ORG), ("org_inn", INN_ORG),
    ("product", CH(MODELS)), ("color", CH(COLORS)), ("qty", INT(1, 500)), ("price", NUM(100, 900000)),
    ("amount", NUM(1000, 5000000)), ("vat", NUM(100, 900000)), ("discount_pct", NUM(0, 30)), ("currency", CH(["RUB", "RUB", "RUB", "USD", "EUR", "CNY"])),
    ("weight_kg", NUM(0.1, 2500)), ("mileage_km", INT(0, 300000)), ("hours", NUM(0.5, 12)), ("rating", INT(1, 5)),
    ("score", G(lambda r, i, C, x: round(r.uniform(0, 100), 3), "float8")), ("is_active", BOOL(0.8)), ("is_deleted", BOOL(0.03)),
    ("channel", CH(CHANNELS)), ("valid_from", DT(2015, 2026)), ("valid_to", AFTER("valid_from", 30, 1500)),
    ("created_at", TS(2015, 2026)), ("updated_at", TS(2023, 2026)), ("version", INT(1, 40)),
    ("checksum", G(lambda r, i, C, x: hashlib.md5(str(r.random()).encode()).hexdigest(), "char(32)")),
    ("note", CH(["", "Проверено", "Требует уточнения", "Импорт из архива", "Создано автоматически"], null=0.3)),
    ("remark", PT(["Клиент {fio}, паспорт {pas}. Адрес: {addr}.", "Связаться с {short} по адресу {addr}.", "Документ: паспорт {pas}, выдан на имя {fio}."])),
    ("batch_no", SEQNO("ПТ")), ("warehouse", CH(["Склад 1", "Склад 2", "Склад 3", "Транзит"])), ("year", INT(2015, 2026)), ("month", INT(1, 12)),
]
WIDE_SUBJECTS = ["Анкеты клиентов", "Кадровые карточки", "Заявки на кредит", "Договоры", "Реестр получателей",
                 "Карточки посетителей", "Заявления", "Реестр выплат", "Анкеты кандидатов", "Страховые анкеты"]


def build_wide(count, cmin, cmax, seed):
    """Описания широких таблиц: [(name, comment, cols)]. Детерминированно по seed."""
    out = []
    cmin, cmax = max(15, int(cmin)), max(int(cmin), int(cmax))
    for k in range(1, int(count) + 1):
        r = random.Random(seed * 7919 + k)
        target = r.randint(cmin, cmax)
        pii = []
        for grp in ("ФИО", "Адрес", "Паспорт"):
            pii += r.choice(WIDE_PII[grp])
        rest = max(0, target - 1 - len(pii))
        # бизнес-колонки: случайное подмножество пула в исходном порядке (зависимые пары — вместе)
        idx = set(r.sample(range(len(WIDE_POOL)), min(rest, len(WIDE_POOL))))
        i_from, i_to = (next(j for j, p in enumerate(WIDE_POOL) if p[0] == n) for n in ("valid_from", "valid_to"))
        if i_to in idx and i_from not in idx:  # valid_to вычисляется от valid_from
            idx = (idx - {i_to}) | {i_from}
        biz = [WIDE_POOL[i] for i in sorted(idx)]
        extra = 0
        while 1 + len(pii) + len(biz) < target:  # пул исчерпан — добавляем числовые атрибуты
            extra += 1
            biz.append((f"attr_{extra:02d}", NUM(0, 100000)))
        # группы ПДн (ФИО, адрес, паспорт) вставляются в случайные места среди бизнес-колонок
        groups = [[c for c in pii if (c[1].pii or "").startswith(cat)] for cat in PII_CATEGORIES]
        cols = list(biz)
        for p, grp in sorted(zip(sorted(r.sample(range(len(biz) + 1), 3)), groups), key=lambda z: -z[0]):
            cols[p:p] = grp
        name = f"wide_table_{k:02d}"
        comment = f"Широкая таблица №{k}: {WIDE_SUBJECTS[(k - 1) % len(WIDE_SUBJECTS)]}, колонок: {len(cols) + 1}"
        out.append((name, comment, [("id", G(lambda r, i, C, x: i, "bigint"))] + cols))
    return out


# ================================ МОДЕЛЬ ====================================
def themes_of(opts):
    """Выбранные тематики. Старый параметр base=True (без themes) означает «Производство»."""
    th = opts.get("themes")
    if th is None:
        th = ["manufacturing"] if opts.get("base", True) else []
    return [t for t in THEMES if t in th]


def themes_info():
    out = []
    for k, (label, desc) in THEMES.items():
        ts = [s for s in TABLES.values() if s["theme"] == k]
        out.append({"id": k, "label": label, "description": desc, "tables": len(ts),
                    "pii_columns": sum(1 for s in ts for _, g in s["cols"] if pii_of(g.pii))})
    return out


class Model:
    """Набор таблиц для генерации: тематики (производство, финансы, банк) и/или широкие таблицы."""

    def __init__(self, opts):
        self.opts = opts
        self.themes = themes_of(opts)
        self.tables = {}  # name -> {comment, cols, rows, base, theme}
        for t, s in TABLES.items():
            if s["theme"] in self.themes:
                self.tables[t] = {"comment": s["comment"], "cols": s["cols"], "rows": 0, "base": True, "w": s["w"],
                                  "fixed": s["fixed"], "theme": s["theme"], "derive": s.get("derive")}
        for name, comment, cols in build_wide(opts.get("wide_count", 0), opts.get("wide_cols_min", 30),
                                              opts.get("wide_cols_max", 40), opts.get("seed", 42)):
            self.tables[name] = {"comment": comment, "cols": cols, "rows": int(opts.get("wide_rows", 10000)), "base": False, "theme": "wide"}
        self.counts = {}
        self._rows = {}
        self._plan()

    def _plan(self):
        # объём делится поровну между выбранными тематиками, внутри тематики — по весам таблиц
        C = {t: (s["fixed"] or 1000) for t, s in TABLES.items()}
        C["__m"] = self
        total = float(self.opts.get("target_mb", 50)) * 1024 ** 2 / max(1, len(self.themes))
        avgs = {}
        for th in self.themes:
            base = {t: s for t, s in self.tables.items() if s["theme"] == th}
            avg = avgs[th] = {t: self.row_bytes(t, C) for t in base if not base[t]["fixed"]}
            wsum = sum(s["w"] for s in base.values()) or 1
            for t, s in base.items():
                s["rows"] = s["fixed"] or max(50, int(total * s["w"] / wsum / avg[t]))
        self._plan_derived()
        # дочерние таблицы (графики платежей, позиции) добавляют объём сверх весов — масштабируем основные,
        # чтобы итог тематики совпал с заданным объёмом
        for th in self.themes:
            avg = avgs[th]
            est = sum(avg[t] * self.tables[t]["rows"] for t in avg)
            k = total / est if est else 1
            for t in avg:
                s = self.tables[t]
                if s["w"] and not s.get("derive"):
                    s["rows"] = max(50, int(s["rows"] * k))
        self._plan_derived()
        self.counts = {t: s["rows"] for t, s in self.tables.items()}
        # FK-генераторам базовой модели нужны размеры всех базовых таблиц
        for t, s in TABLES.items():
            self.counts.setdefault(t, s["fixed"] or 1000)
        self.counts["__m"] = self
        self._rows = {}  # строки, посчитанные при оценке объёма, сделаны с другими размерами таблиц

    def rng(self, table, i):
        seed = int(self.opts.get("seed", 42))
        return random.Random((zlib.crc32(table.encode()) * 1_000_000_007 + i) * 1_000_003 + seed)

    def _plan_derived(self):
        """Производные таблицы (derive=(родитель, num, den)): строк ровно родитель*num/den по всей цепочке.
        Корень цепочки уменьшается до ближайшего числа строк, при котором все уровни делятся нацело."""
        der = {t: s["derive"] for t, s in self.tables.items() if s.get("derive") and s["derive"][0] in self.tables}
        kids = {}
        for t, (par, _, _) in der.items():
            kids.setdefault(par, []).append(t)

        def fits(t, rows):
            for k in kids.get(t, ()):
                _, num, den = der[k]
                if rows % den or not fits(k, rows * num // den):
                    return False
            return True

        def assign(t, rows):
            self.tables[t]["rows"] = rows
            for k in kids.get(t, ()):
                _, num, den = der[k]
                assign(k, rows * num // den)

        for root in [t for t in kids if t not in der]:
            n0 = self.tables[root]["rows"]
            n = next((n for n in range(n0, 0, -1) if fits(root, n)), None) or next(n for n in range(n0 + 1, n0 + 100_000) if fits(root, n))
            assign(root, n)

    def gen_row(self, table, i, r=None):
        """Строка i таблицы table. Без r генератор сеется от (seed, таблица, id): строка воспроизводима."""
        r = r or self.rng(table, i)
        x, row = {}, []
        for name, g in self.tables[table]["cols"]:
            v = g(r, i, self.counts, x)
            x[name] = v
            row.append(v)
        return row

    def row(self, table, i):
        """Строка родителя для ссылок из дочерних таблиц (с кэшем). Колонки вычисляются лениво и по порядку,
        поэтому агрегат родителя (например, остаток = сумма взносов) может зависеть от детей, которые
        сами читают у родителя только более ранние колонки (дату открытия)."""
        cache = self._rows.setdefault(table, {})
        hit = cache.get(i)
        if hit is None:
            if len(cache) > 200_000:
                cache.clear()
            hit = cache[i] = LazyRow(self, table, i)
        return hit


    def row_bytes(self, table, C=None):
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        n = min(300, self.tables[table].get("fixed") or 300)
        save, self.counts = self.counts, (C or self.counts)
        save_rows, self._rows = self._rows, {}
        try:
            for i in range(1, n + 1):
                w.writerow(self.gen_row(table, i))
        finally:
            self.counts, self._rows = save, save_rows
        return len(buf.getvalue().encode()) / n

    def plan(self):
        """Сводка для интерфейса: таблицы, строки, оценка объёма."""
        out = []
        for t, s in self.tables.items():
            out.append({"table": t, "comment": s["comment"], "rows": s["rows"], "columns": len(s["cols"]), "wide": not s["base"],
                        "theme": THEMES[s["theme"]][0] if s["theme"] in THEMES else "Широкие таблицы",
                        "pii": sum(1 for _, g in s["cols"] if pii_of(g.pii, self.opts.get("pii_mode", "three")))})
        est = sum(self.row_bytes(t) * s["rows"] for t, s in self.tables.items() if s["rows"])
        return {"tables": out, "rows": sum(s["rows"] for s in self.tables.values()), "est_bytes": int(est)}

    def catalog(self):
        """[(table, column, category, detail)] для pii_catalog и комментариев."""
        mode = self.opts.get("pii_mode", "three")
        out = []
        for t, s in self.tables.items():
            for n, g in s["cols"]:
                p = pii_of(g.pii, mode)
                if p:
                    out.append((t, n, p[0], p[1]))
        return out

    def fks(self):
        """[(table, column, parent)] — внешние ключи базовой модели."""
        return [(t, n, g.parent) for t, s in self.tables.items() for n, g in s["cols"] if g.parent and g.parent in self.tables]


class LazyRow:
    """Строка (таблица, id), колонки которой считаются по требованию в порядке описания — те же значения, что gen_row."""
    __slots__ = ("m", "table", "i", "r", "x", "k", "busy")

    def __init__(self, m, table, i):
        self.m, self.table, self.i = m, table, i
        self.r, self.x, self.k, self.busy = m.rng(table, i), {}, 0, False

    def __getitem__(self, field):
        if field in self.x:
            return self.x[field]
        cols = self.m.tables[self.table]["cols"]
        if self.busy:
            raise RuntimeError(f"Циклическая ссылка на {self.table}.{field} (id {self.i})")
        self.busy = True
        try:
            while field not in self.x:
                if self.k >= len(cols):
                    raise KeyError(field)
                name, g = cols[self.k]
                self.x[name] = g(self.r, self.i, self.m.counts, self.x)
                self.k += 1
        finally:
            self.busy = False
        return self.x[field]

    def get(self, field, default=None):
        try:
            return self[field]
        except KeyError:
            return default
