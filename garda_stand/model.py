# -*- coding: utf-8 -*-
"""
Модель синтетической БД промышленного предприятия (автопроизводитель) с ПДн:
~100 связанных таблиц (перенесено из gen_auto_pdn.py) + «широкие» таблицы на 30–40 колонок.
Все данные вымышленные.

Колонки описываются абстрактными типами (bigint, int, text, varchar(n), char(n), numeric(p,s),
date, timestamp, boolean, float8, inet, jsonb); dialects.py переводит их в типы конкретной СУБД.
Метки ПДн сведены к трём категориям: ФИО, Адрес, Паспорт (см. PII_MAP).
"""
import bisect, csv, functools, hashlib, io, json, random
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
    ("hire_date", DT(2000, 2026)), ("salary", INT(45000, 350000)),
    ("status", CH(["active", "active", "active", "dismissed", "on_leave"])), ("updated_at", TS(2023, 2026))])
T("employee_passports", "Паспортные данные сотрудников", 0.3, cols=[
    ("employee_id", FK("employees")), ("series", PSER), ("number_", PNUM), ("issued_by", PISS),
    ("issue_date", PDATE()), ("dept_code", G(DEPCODE, "varchar(7)", "Паспорт (код подразделения)"))])
T("employee_bank_accounts", "Банковские реквизиты сотрудников", 0.3, cols=[
    ("employee_id", FK("employees")), ("bank_name", CH(BANKS)), ("account_no", ACCT), ("card_no", CARD)])
T("employee_medical_checks", "Медосмотры (специальная категория ПДн)", 0.6, cols=[
    ("employee_id", FK("employees")), ("check_date", DT(2015, 2026)), ("clinic", CH(["Поликлиника №1", "МедЦентр «Здоровье»", "Медсанчасть завода"])),
    ("diagnosis", HEALTH), ("fit_for_work", BOOL(0.93)), ("doctor_name", FIO)])
T("employee_payroll", "Расчётные листки", 2.0, cols=[
    ("employee_id", FK("employees")), ("period_start", DT(2018, 2026)), ("gross", NUM(40000, 400000)),
    ("tax", NUM(5000, 52000)), ("net", NUM(35000, 350000)), ("card_no", CARD)])
T("employee_timesheets", "Табель учёта рабочего времени", 3.0, cols=[
    ("employee_id", FK("employees")), ("work_date", DT(2022, 2026)), ("hours", INT(4, 12)), ("shift_type_id", FK("shift_types"))])
T("employee_vacations", "Отпуска", 0.5, cols=[
    ("employee_id", FK("employees")), ("leave_type_id", FK("leave_types")), ("date_from", DT(2018, 2026)),
    ("date_to", AFTER("date_from", 5, 28)), ("order_no", SEQNO("ПР"))])
T("employee_sick_leaves", "Больничные листы", 0.4, cols=[
    ("employee_id", FK("employees")), ("sick_leave_no", G(lambda r, i, C, x: digits(r, 12), "varchar(12)", "Номер больничного листа")),
    ("diagnosis", HEALTH), ("date_from", DT(2018, 2026)), ("date_to", AFTER("date_from", 3, 21))])
T("employee_trainings", "Обучение сотрудников", 0.6, cols=[
    ("employee_id", FK("employees")), ("course_id", FK("training_courses")), ("completed_at", DT(2018, 2026)), ("certificate_no", SEQNO("СР"))])
T("employee_family", "Члены семьи сотрудников", 0.5, cols=[
    ("employee_id", FK("employees")), ("relative_fio", FIO), ("relation", CH(["супруг(а)", "ребёнок", "мать", "отец"])),
    ("birth_date", BIRTH(1930, 2022)), ("phone", PHONE)])
T("employee_biometrics", "Биометрические шаблоны (СКУД)", 0.3, cols=[
    ("employee_id", FK("employees")), ("kind", CH(["face", "fingerprint"])), ("template_hash", BIOHASH), ("enrolled_at", TS(2019, 2026))])
T("employee_tax_certs", "Справки 2-НДФЛ", 0.4, cols=[
    ("employee_id", FK("employees")), ("tax_year", INT(2015, 2025)), ("income", NUM(500000, 4000000)), ("tax_withheld", NUM(60000, 520000)),
    ("inn", INN), ("snils", SNILS)])
T("employee_loans", "Займы сотрудникам", 0.1, cols=[
    ("employee_id", FK("employees")), ("amount", NUM(20000, 500000)), ("issued_at", DT(2018, 2026)), ("account_no", ACCT)])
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
T("customer_passports", "Паспорта клиентов", 2.5, cols=[
    ("customer_id", FK("customers")), ("series", PSER), ("number_", PNUM), ("issued_by", PISS), ("issue_date", PDATE()),
    ("dept_code", G(DEPCODE, "varchar(7)", "Паспорт (код подразделения)"))])
T("customer_driver_licenses", "Водительские удостоверения клиентов", 2.0, cols=[
    ("customer_id", FK("customers")), ("license_no", DLIC), ("category", CH(["B", "B,C", "A,B", "B,BE"])),
    ("issue_date", DT(2005, 2024)), ("valid_till", DT(2026, 2036))])
T("customer_addresses", "Адреса клиентов", 2.5, cols=[
    ("customer_id", FK("customers")), ("kind", CH(["регистрация", "проживание", "доставка"])), ("address", ADDR), ("city", CITY), ("is_primary", BOOL(0.5))])
T("customer_contacts", "Контакты клиентов", 2.5, cols=[
    ("customer_id", FK("customers")), ("kind", CH(["мобильный", "рабочий", "домашний", "доверенное лицо"])), ("phone", PHONE), ("contact_fio", FIO), ("preferred", BOOL(0.3))])
T("customer_bank_cards", "Карты клиентов", 2.5, cols=[
    ("customer_id", FK("customers")), ("card_no", CARD), ("holder_name", FIOLAT), ("expiry", G(lambda r, i, C, x: f"{r.randrange(1, 13):02d}/{r.randrange(26, 32)}", "varchar(5)", "Срок действия карты"))])
T("customer_consents", "Согласия на обработку ПДн", 3.0, cols=[
    ("customer_id", FK("customers")), ("consent_type_id", FK("consent_types")), ("given_at", TS(2015, 2026)), ("ip_address", IP),
    ("revoked_at", TS(2022, 2026, null=0.9))])
T("customer_loyalty", "Программа лояльности", 1.5, cols=[
    ("customer_id", FK("customers")), ("card_no", G(lambda r, i, C, x: digits(r, 12), "varchar(12)")), ("points", INT(0, 90000)),
    ("loyalty_level", CH(["Basic", "Silver", "Gold", "Platinum"])), ("joined_at", DT(2015, 2026))])
T("customer_feedback", "Отзывы клиентов", 1.5, cols=[
    ("customer_id", FK("customers")), ("rating", INT(1, 5)), ("created_at", TS(2018, 2026)),
    ("comment", PT("Отзыв от {short} ({phone}): {fb}", fb=["всё отлично", "долго ждал запчасти", "хамство на ресепшене", "рекомендую сервис", "цены завышены"]))])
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
    ("status", CH(["на складе", "продан", "продан", "продан", "в пути", "списан"]))])
T("vehicle_options", "Опции автомобилей", 2.0, cols=[
    ("vehicle_id", FK("vehicles")), ("option_name", CH(["Люк", "Кожаный салон", "Камера 360", "Адаптивный круиз", "Подогрев руля", "Фаркоп"])), ("price", INT(5000, 150000))])
T("sales_orders", "Заказы на продажу", 2.0, cols=[
    ("customer_id", FK("customers")), ("dealer_id", FK("dealers")), ("manager_id", FK("dealer_employees")), ("status_id", FK("order_statuses")),
    ("created_at", TS(2015, 2026)), ("total", NUM(900000, 4500000)), ("updated_at", TS(2023, 2026)),
    ("comment", PT("Клиент {fio}, тел. {phone}, паспорт {pas}. Доставка: {addr}. Оплата: {pay}.", pay=["Кредит", "Рассрочка", "Наличные", "Trade-in"]))])
T("sales_order_items", "Позиции заказов", 2.0, cols=[
    ("order_id", FK("sales_orders")), ("vehicle_id", FK("vehicles")), ("trim_id", FK("vehicle_trims")), ("price", NUM(900000, 4500000)), ("discount", NUM(0, 250000))])
T("sales_contracts", "Договоры купли-продажи", 2.0, cols=[
    ("order_id", FK("sales_orders")), ("customer_id", FK("customers")), ("contract_no", SEQNO("КП")), ("signed_at", DT(2015, 2026)),
    ("amount", NUM(900000, 4500000)), ("payment_method_id", FK("payment_methods")), ("payment_card", CARD), ("delivery_address", ADDR),
    ("comment", PT("Клиент {fio}, тел. {phone}, паспорт {pas}. Доставка по адресу: {addr}."))])
T("payments", "Платежи", 3.0, cols=[
    ("contract_id", FK("sales_contracts")), ("paid_at", TS(2015, 2026)), ("amount", NUM(10000, 2000000)), ("payment_method_id", FK("payment_methods")),
    ("card_no", CARD), ("payer_fio", FIO), ("purpose", CH(["Первоначальный взнос", "Платёж по рассрочке", "Полная оплата", "Допоборудование"]))])
T("credit_applications", "Кредитные заявки", 1.2, cols=[
    ("customer_id", FK("customers")), ("bank_name", CH(BANKS)), ("amount", NUM(300000, 4000000)), ("term_months", INT(12, 84)),
    ("monthly_income", INT(40000, 500000)), ("employer", ORG), ("employer_inn", INN_ORG), ("applicant_phone", PHONE),
    ("status", CH(["одобрено", "отказ", "на рассмотрении"])), ("created_at", TS(2015, 2026))])
T("insurance_policies", "Страховые полисы", 2.0, cols=[
    ("vehicle_id", FK("vehicles")), ("customer_id", FK("customers")), ("company_id", FK("insurance_companies")), ("policy_no", SEQNO("XXX")),
    ("kind", CH(["ОСАГО", "КАСКО"])), ("valid_from", DT(2015, 2026)), ("valid_till", AFTER("valid_from", 360, 366)), ("premium", NUM(5000, 120000)),
    ("insured_fio", FIO), ("driver_license", DLIC)])
T("vehicle_registrations", "Регистрация ТС в ГИБДД", 1.5, cols=[
    ("vehicle_id", FK("vehicles")), ("customer_id", FK("customers")), ("reg_plate", PLATE),
    ("sts_no", G(lambda r, i, C, x: f"{digits(r, 2)} {digits(r, 2)} {digits(r, 6)}", "varchar(14)", "Номер СТС")),
    ("pts_no", G(lambda r, i, C, x: f"{digits(r, 2)}{r.choice('АВЕКМНОРСТУХ')}{r.choice('АВЕКМНОРСТУХ')} {digits(r, 6)}", "varchar(12)", "Номер ПТС")),
    ("registered_at", DT(2015, 2026)), ("region_id", FK("regions"))])
T("vehicle_ownership_history", "История владения ТС", 1.5, cols=[
    ("vehicle_id", FK("vehicles")), ("customer_id", FK("customers")), ("date_from", DT(2015, 2025)), ("date_to", AFTER("date_from", 90, 2000, null=0.4))])
T("warranty_claims", "Гарантийные обращения", 1.0, cols=[
    ("vehicle_id", FK("vehicles")), ("customer_id", FK("customers")), ("claim_date", DT(2016, 2026)), ("defect_type_id", FK("defect_types")),
    ("status", CH(["открыта", "одобрена", "отклонена", "закрыта"])), ("amount", NUM(1000, 400000)),
    ("description", PT("Заявитель {fio}, тел. {phone}. VIN {vin}. Дефект: {defect}.", defect=DEFECTS))])
T("recalls", "Отзывные кампании", fixed=40, cols=[
    ("name", G(lambda r, i, C, x: f"Отзыв №{i}: {r.choice(DEFECTS)}")), ("model_id", FK("vehicle_models")), ("start_date", DT(2016, 2026))])
T("recall_vehicles", "Автомобили в отзывных кампаниях", 1.0, cols=[
    ("recall_id", FK("recalls")), ("vehicle_id", FK("vehicles")), ("notified_at", TS(2016, 2026)), ("owner_phone", PHONE), ("status", CH(["уведомлён", "выполнено", "не выполнено"]))])

# ================================= СЕРВИС ==================================
T("service_centers", "Сервисные центры", fixed=300, cols=[
    ("name", ORG), ("dealer_id", FK("dealers")), ("city", CITY), ("address", ADDR), ("phone", PHONE)])
T("service_appointments", "Записи на сервис", 1.5, cols=[
    ("customer_id", FK("customers")), ("vehicle_id", FK("vehicles")), ("center_id", FK("service_centers")), ("scheduled_at", TS(2018, 2026)),
    ("phone", PHONE), ("comment", PT("Клиент {short}, тел. {phone}: {complaint}", complaint=COMPLAINTS))])
T("service_orders", "Заказ-наряды", 3.0, cols=[
    ("vehicle_id", FK("vehicles")), ("customer_id", FK("customers")), ("center_id", FK("service_centers")), ("status_id", FK("order_statuses")),
    ("opened_at", TS(2015, 2026)), ("closed_at", AFTER("opened_at", 3600, 864000, "seconds", null=0.1)),
    ("mileage_km", INT(500, 250000)), ("total_cost", NUM(1500, 90000)), ("contact_phone", PHONE), ("updated_at", TS(2023, 2026)),
    ("comment", PT("Владелец {short}, контакт {phone}. Жалоба: {complaint}. Выполнено: {work}.", complaint=COMPLAINTS, work=WORKS))])
T("service_order_works", "Работы по заказ-нарядам", 3.0, cols=[
    ("order_id", FK("service_orders")), ("service_type_id", FK("service_types")), ("mechanic_id", FK("employees")), ("hours", NUM(0.2, 12)), ("cost", NUM(500, 40000))])
T("service_order_parts", "Запчасти по заказ-нарядам", 3.0, cols=[
    ("order_id", FK("service_orders")), ("part_id", FK("parts")), ("qty", INT(1, 8)), ("price", NUM(100, 60000))])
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
    ("vehicle_id", FK("vehicles")), ("vin", VINOF("vehicle_id")), ("ts", TS(2022, 2026)), ("lat", LAT), ("lon", LON),
    ("speed_kmh", INT(0, 220)), ("odometer_km", INT(0, 300000)), ("driver_phone", PHONE),
    ("payload", G(lambda r, i, C, x: json.dumps({"rpm": r.randrange(700, 6000), "coolant_c": r.randrange(60, 110), "fuel_pct": r.randrange(0, 100),
                                                 "dtc": r.choice(["", "P0300", "P0420", "U0100"]), "app_user": translit(r.choice(SUR_M)) + str(r.randrange(99))}, ensure_ascii=False),
                  "jsonb"))])
T("trips", "Поездки", 3.0, cols=[
    ("vehicle_id", FK("vehicles")), ("driver_customer_id", FK("customers")), ("start_ts", TS(2023, 2026)), ("end_ts", AFTER("start_ts", 300, 14400, "seconds")),
    ("distance_km", NUM(1, 900)), ("start_lat", LAT), ("start_lon", LON), ("end_lat", LAT), ("end_lon", LON)])
T("gps_points", "GPS-треки", 14.0, cols=[
    ("trip_id", FK("trips")), ("ts", TS(2023, 2026)), ("lat", LAT), ("lon", LON), ("speed_kmh", INT(0, 180))])
T("driving_alerts", "Оповещения о стиле вождения", 1.0, cols=[
    ("vehicle_id", FK("vehicles")), ("ts", TS(2023, 2026)), ("alert_type", CH(["overspeed", "harsh_brake", "crash"])), ("speed_kmh", INT(0, 250)), ("driver_phone", PHONE)])
T("mobile_app_users", "Пользователи мобильного приложения", 1.5, cols=[
    ("customer_id", FK("customers")), ("login", LOGIN), ("email", EMAIL), ("phone", PHONE), ("password_hash", PWDH), ("device_imei", IMEI), ("registered_at", TS(2019, 2026))])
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
    ("employee_id", FK("employees")), ("login", LOGIN), ("email", EMAIL), ("last_login_ip", IP), ("password_hash", PWDH)])
T("access_logs", "Логи веб-доступа", 6.0, cols=[
    ("user_id", FK("it_users")), ("ts", TS(2024, 2026)), ("ip_address", IP), ("url", CH(["/crm", "/erp", "/hr", "/portal", "/api/customers", "/api/vehicles"])), ("status_code", CH([200, 200, 200, 302, 403, 500], "int"))])
T("audit_log", "Журнал аудита", 2.0, cols=[
    ("table_name", CH(["customers", "employees", "sales_contracts", "service_orders"])), ("op", CH(["INSERT", "UPDATE", "DELETE"])),
    ("changed_at", TS(2022, 2026)), ("changed_by", LOGIN),
    ("row_data", G(lambda r, i, C, x: json.dumps({"fio": " ".join(P(r, x)[:3]), "phone": phone(r), "inn": inn12(r, "77"), "address": A(r, x)[0]}, ensure_ascii=False),
                   "jsonb", "Свободный текст с ПДн"))])

# ================================ ФИНАНСЫ ==================================
T("invoices", "Счета-фактуры", 1.5, cols=[
    ("contract_id", FK("sales_contracts")), ("invoice_no", SEQNO("СФ")), ("issued_at", DT(2015, 2026)), ("amount", NUM(10000, 4500000)),
    ("vat", NUM(1000, 750000)), ("payer_name", FIO), ("payer_inn", INN)])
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
T("fin_client_passports", "Паспорта клиентов", 2.5, cols=[
    ("client_id", FK("fin_clients")), ("series", PSER), ("number_", PNUM), ("issued_by", PISS), ("issue_date", PDATE()),
    ("dept_code", G(DEPCODE, "varchar(7)", "Паспорт (код подразделения)"))])
T("investor_questionnaires", "Анкеты инвестора (риск-профиль)", 1.0, cols=[
    ("client_id", FK("fin_clients")), ("filled_at", TS(2016, 2026)), ("experience_years", INT(0, 25)),
    ("income_bracket", CH(["до 50 тыс.", "50–150 тыс.", "150–500 тыс.", "свыше 500 тыс."])),
    ("answers", PII_JSON("fio", "bd", "pas", "addr", "phone"))])
T("brokerage_accounts", "Брокерские счета", 1.5, cols=[
    ("client_id", FK("fin_clients")), ("contract_no", SEQNO("БО")), ("account_code", G(lambda r, i, C, x: f"БС-{i:07d}", "varchar(12)")),
    ("opened_at", DT(2012, 2026)), ("tariff", CH(["Инвестор", "Трейдер", "Премиум"])), ("iis", BOOL(0.3)), ("status", CH(["открыт", "открыт", "закрыт"]))])
T("securities", "Ценные бумаги (справочник)", fixed=400, cols=[
    ("ticker", G(lambda r, i, C, x: translit(SECURITY_ISSUERS[(i - 1) % len(SECURITY_ISSUERS)])[:4].upper() + str((i - 1) // len(SECURITY_ISSUERS) or ""), "varchar(12)")),
    ("issuer", G(lambda r, i, C, x: f"ПАО «{SECURITY_ISSUERS[(i - 1) % len(SECURITY_ISSUERS)]}»")),
    ("isin", G(lambda r, i, C, x: "RU000A" + "".join(r.choice("0123456789ABCDEFGHJKLMNPRSTUVWXYZ") for _ in range(6)), "varchar(12)")),
    ("instrument_type_id", FK("instrument_types")), ("currency", CH(["RUB", "RUB", "RUB", "USD", "CNY"])), ("nominal", NUM(1, 1000))])
T("trade_orders", "Поручения на сделки", 6.0, cols=[
    ("brokerage_account_id", FK("brokerage_accounts")), ("security_id", FK("securities")), ("side", CH(["buy", "sell"])), ("qty", INT(1, 5000)),
    ("price", NUM(1, 12000)), ("ts", TS(2020, 2026)), ("status", CH(["исполнено", "исполнено", "отменено", "частично"])),
    ("channel", CH(["терминал", "мобильное приложение", "телефон", "API"]))])
T("portfolio_positions", "Позиции портфелей", 3.0, cols=[
    ("brokerage_account_id", FK("brokerage_accounts")), ("security_id", FK("securities")), ("qty", INT(1, 20000)),
    ("avg_price", NUM(1, 12000)), ("updated_at", TS(2024, 2026))])
T("broker_cash_movements", "Движение денег на брокерских счетах", 3.0, cols=[
    ("brokerage_account_id", FK("brokerage_accounts")), ("ts", TS(2018, 2026)), ("amount", NUM(100, 3000000)),
    ("kind", CH(["пополнение", "вывод", "купон", "дивиденды", "комиссия", "налог"])), ("bank_account", ACCT), ("payer_fio", FIO)])
T("tax_reports", "Налоговые документы клиентов (2-НДФЛ, 3-НДФЛ)", 0.6, cols=[
    ("client_id", FK("fin_clients")), ("tax_year", INT(2016, 2025)), ("income", NUM(10000, 9000000)), ("tax", NUM(1000, 1200000)),
    ("taxpayer_fio", FIO), ("inn", INN), ("address", ADDR)])
T("ins_policies", "Договоры страхования", 2.0, cols=[
    ("client_id", FK("fin_clients")), ("product_id", FK("insurance_products")), ("policy_no", SEQNO("СП")), ("start_date", DT(2015, 2026)),
    ("end_date", AFTER("start_date", 180, 3650)), ("premium", NUM(1500, 300000)), ("sum_insured", NUM(100000, 30000000)),
    ("insured_fio", FIO), ("insured_birth_date", BIRTH()), ("insured_address", ADDR), ("insured_passport", PFULL),
    ("beneficiary_fio", G(lambda r, i, C, x: " ".join(person(r)[:3]), "text", "ФИО (полное)"))])
T("ins_claims", "Страховые случаи", 0.6, cols=[
    ("policy_id", FK("ins_policies")), ("event_date", DT(2015, 2026)), ("amount", NUM(5000, 5000000)),
    ("status", CH(["заявлено", "на рассмотрении", "выплачено", "отказ"])),
    ("description", PT("Заявитель {fio}, паспорт {pas}, проживает: {addr}. Событие: {ev}. Контакт: {phone}.",
                       ev=["ДТП", "залив квартиры", "травма", "госпитализация", "кража", "пожар"]))])
T("ins_medical_reports", "Медицинские заключения по страховым случаям", 0.3, cols=[
    ("claim_id", FK("ins_claims")), ("diagnosis", HEALTH), ("clinic", CH(["Поликлиника №3", "МедЦентр «Здоровье»", "Городская больница №1"])),
    ("doctor_fio", FIO), ("issued_at", DT(2015, 2026))])
T("leasing_contracts", "Договоры лизинга", 0.8, cols=[
    ("client_id", FK("fin_clients")), ("contract_no", SEQNO("ДЛ")), ("object_type_id", FK("leasing_object_types")),
    ("cost", NUM(500000, 40000000)), ("advance", NUM(0, 8000000)), ("term_months", INT(12, 84)), ("signed_at", DT(2014, 2026)),
    ("guarantor_fio", FIO), ("guarantor_passport", PFULL), ("guarantor_address", ADDR)])
T("leasing_objects", "Предметы лизинга", 0.8, cols=[
    ("contract_id", FK("leasing_contracts")), ("description", CH(["Седан бизнес-класса", "Тягач седельный", "Экскаватор", "Станок ЧПУ", "Складское помещение"])),
    ("vin", G(lambda r, i, C, x: vehicle_attrs(r.randrange(1, 10 ** 7))[0], "char(17)", "VIN")), ("reg_plate", PLATE),
    ("location", ORGADDR), ("insured", BOOL(0.9))])
T("leasing_payments", "Платежи по лизингу", 3.0, cols=[
    ("contract_id", FK("leasing_contracts")), ("due_date", DT(2014, 2027)), ("amount", NUM(10000, 900000)), ("paid_at", DT(2014, 2026, null=0.15))])
T("microloans", "Микрозаймы", 1.5, cols=[
    ("client_id", FK("fin_clients")), ("amount", NUM(3000, 100000)), ("term_days", INT(7, 365)), ("rate_pct_day", NUM(0.1, 0.8)),
    ("issued_at", TS(2018, 2026)), ("card_no", CARD), ("status", CH(["погашен", "активен", "просрочен", "продан коллекторам"])),
    ("workplace", ORG), ("contact_person_fio", FIO), ("contact_person_phone", PHONE)])
T("microloan_collections", "Взыскание по микрозаймам", 0.8, cols=[
    ("loan_id", FK("microloans")), ("debtor_fio", FIO), ("debtor_address", ADDR), ("visit_at", TS(2019, 2026)),
    ("result", CH(["обещание оплаты", "не застали", "отказ", "оплачено"])),
    ("note", PT("Выезд к должнику {fio} по адресу {addr}. Паспорт {pas}. Тел.: {phone}."))])
T("pension_accounts", "Пенсионные счета (НПФ)", 1.0, cols=[
    ("client_id", FK("fin_clients")), ("snils", SNILS), ("contract_no", SEQNO("НПФ")), ("opened_at", DT(2005, 2026)),
    ("balance", NUM(0, 3000000)), ("successor_fio", FIO), ("successor_passport", PFULL), ("successor_address", ADDR)])
T("pension_contributions", "Пенсионные взносы", 4.0, cols=[
    ("account_id", FK("pension_accounts")), ("period", DT(2010, 2026)), ("amount", NUM(500, 60000)),
    ("source", CH(["работодатель", "личный взнос", "софинансирование", "доход от инвестирования"]))])
T("fin_counterparties", "Контрагенты (юрлица)", fixed=1500, cols=[
    ("name", ORG), ("inn", INN_ORG), ("kpp", KPP), ("ogrn", OGRN), ("director_fio", FIO), ("legal_address", ORGADDR),
    ("bank_account", ACC("40702", None)), ("bic", BIC)])
T("gl_entries", "Бухгалтерские проводки", 4.0, cols=[
    ("debit_acc", CH(["20", "26", "51", "57", "58", "60", "62", "76", "91"])), ("credit_acc", CH(["20", "26", "51", "57", "58", "60", "62", "76", "91"])),
    ("amount", NUM(100, 50000000)), ("posted_at", DT(2018, 2026)), ("counterparty_id", FK("fin_counterparties", null=0.5)),
    ("description", PT(["Поступление от клиента {fio}, ИНН {inn}", "Выплата страхового возмещения {fio}, карта {card}", "Комиссия за обслуживание"]))])
T("fin_payroll", "Зарплатная ведомость", 1.5, cols=[
    ("employee_id", FK("fin_employees")), ("period", DT(2018, 2026)), ("gross", NUM(50000, 450000)), ("net", NUM(43000, 390000)), ("card_no", CARD)])
T("client_requests", "Обращения клиентов", 1.2, cols=[
    ("client_id", FK("fin_clients")), ("created_at", TS(2018, 2026)), ("channel", CH(CHANNELS)),
    ("subject", CH(["Вывод средств", "Налоговый вычет по ИИС", "Страховая выплата", "Досрочное погашение", "Смена паспортных данных", "Жалоба"])),
    ("body", PT("Я, {fio}, паспорт {pas}, проживаю по адресу {addr}. Прошу рассмотреть обращение. Телефон {phone}, e-mail {email}.")),
    ("status", CH(["open", "in_progress", "closed", "closed"]))])
T("fin_app_users", "Пользователи мобильного приложения", 1.0, cols=[
    ("client_id", FK("fin_clients")), ("login", LOGIN), ("email", EMAIL), ("phone", PHONE), ("password_hash", PWDH),
    ("device_imei", IMEI), ("registered_at", TS(2018, 2026))])
T("fin_app_sessions", "Сессии мобильного приложения", 3.0, cols=[
    ("user_id", FK("fin_app_users")), ("started_at", TS(2023, 2026)), ("ip_address", IP),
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
T("client_documents", "Документы, удостоверяющие личность", 2.5, cols=[
    ("client_id", FK("bank_clients")), ("doc_type", CH(["Паспорт РФ", "Паспорт РФ", "Паспорт РФ", "Загранпаспорт", "Вид на жительство"])),
    ("series", PSER), ("number_", PNUM), ("issued_by", PISS), ("issue_date", PDATE()),
    ("dept_code", G(DEPCODE, "varchar(7)", "Паспорт (код подразделения)")), ("valid_till", DT(2026, 2045, null=0.6))])
T("client_addresses", "Адреса клиентов", 2.0, cols=[
    ("client_id", FK("bank_clients")), ("kind", CH(["регистрация", "проживание", "почтовый"])), ("address", ADDR), ("city", CITY),
    ("valid_from", DT(2000, 2026))])
T("client_contacts", "Контакты клиентов", 2.0, cols=[
    ("client_id", FK("bank_clients")), ("kind", CH(["мобильный", "рабочий", "доверенное лицо"])), ("phone", PHONE), ("email", EMAIL),
    ("contact_fio", FIO)])
T("client_kyc", "Анкеты KYC / ПОД/ФТ (115-ФЗ)", 1.5, cols=[
    ("client_id", FK("bank_clients")), ("source_of_funds", CH(["заработная плата", "пенсия", "предпринимательство", "наследство", "продажа имущества"])),
    ("pep", BOOL(0.01)), ("employer", ORG), ("position", CH(POSITIONS)), ("monthly_income", INT(20000, 900000)),
    ("questionnaire", PT("Анкета клиента {fio}, {bd} г.р., паспорт {pas}, адрес регистрации: {addr}. ИНН {inn}, СНИЛС {snils}. Тел. {phone}.")),
    ("checked_at", TS(2015, 2026)), ("officer_id", FK("bank_employees"))])
T("legal_entities", "Клиенты-юрлица", 0.5, cols=[
    ("name", ORG), ("inn", INN_ORG), ("kpp", KPP), ("ogrn", OGRN), ("legal_address", ORGADDR),
    ("director_fio", FIO), ("director_passport", PFULL), ("accountant_fio", G(lambda r, i, C, x: " ".join(person(r)[:3]), "text", "ФИО (полное)")),
    ("phone", PHONE), ("branch_id", FK("bank_branches")), ("registered_at", DT(2000, 2026))])
T("beneficial_owners", "Бенефициарные владельцы юрлиц", 0.3, cols=[
    ("entity_id", FK("legal_entities")), ("owner_fio", FIO), ("birth_date", BIRTH()), ("passport", PFULL), ("address", ADDR),
    ("share_pct", NUM(5, 100))])
T("bank_accounts", "Счета физлиц", 3.0, cols=[
    ("client_id", FK("bank_clients")), ("account_no", ACC("40817")), ("currency", CH(["RUB", "RUB", "RUB", "RUB", "USD", "EUR", "CNY"])),
    ("product_id", FK("bank_products")), ("opened_at", DT(2005, 2026)), ("closed_at", DT(2015, 2026, null=0.85)),
    ("balance", NUM(0, 5000000)), ("status", CH(["открыт", "открыт", "открыт", "закрыт", "арестован"]))])
T("corporate_accounts", "Расчётные счета юрлиц", 0.6, cols=[
    ("entity_id", FK("legal_entities")), ("account_no", ACC("40702", None)), ("currency", CH(["RUB", "RUB", "USD", "CNY"])),
    ("opened_at", DT(2000, 2026)), ("balance", NUM(0, 900000000))])
T("bank_cards", "Банковские карты", 2.5, cols=[
    ("account_id", FK("bank_accounts")), ("card_no", CARD), ("holder_name", FIOLAT), ("expiry", EXPIRY),
    ("payment_system", CH(["Мир", "Мир", "Мир", "UnionPay"])), ("card_kind", CH(["дебетовая", "дебетовая", "кредитная", "зарплатная"])),
    ("issued_at", DT(2015, 2026)), ("status", CH(["активна", "активна", "заблокирована", "перевыпущена"])), ("pin_hash", PWDH)])
T("card_transactions", "Операции по картам", 14.0, cols=[
    ("card_id", FK("bank_cards")), ("ts", TS(2022, 2026)), ("amount", NUM(10, 300000)), ("currency", CH(["RUB", "RUB", "RUB", "RUB", "USD", "EUR"])),
    ("mcc_id", FK("mcc_codes")), ("merchant", CH(MERCHANTS)), ("city", CITY), ("auth_code", G(lambda r, i, C, x: digits(r, 6), "varchar(6)")),
    ("status", CH(["успешно", "успешно", "успешно", "отклонено", "возврат"]))])
T("account_transactions", "Операции по счетам", 10.0, cols=[
    ("account_id", FK("bank_accounts")), ("ts", TS(2020, 2026)), ("amount", NUM(10, 2000000)), ("direction", CH(["debit", "credit"])),
    ("type_id", FK("transaction_types")), ("counterparty_name", FIO), ("counterparty_account", ACCT),
    ("purpose", PT(["Перевод от {fio} по номеру телефона {phone}", "Перевод собственных средств", "Оплата по договору, плательщик {short}",
                    "Возврат долга {fio}", "Зачисление заработной платы"])), ("balance_after", NUM(0, 5000000))])
T("sbp_transfers", "Переводы через СБП", 4.0, cols=[
    ("sender_account_id", FK("bank_accounts")), ("recipient_phone", PHONE), ("recipient_fio", SHORTFIO), ("recipient_bank", CH(BANKS)),
    ("amount", NUM(10, 300000)), ("ts", TS(2021, 2026)), ("status", CH(["выполнен", "выполнен", "отклонён"])),
    ("message", CH(["", "За обед", "Долг", "На подарок", "Аренда", "Спасибо!"], null=0.5))])
T("payment_orders", "Платёжные поручения юрлиц", 2.0, cols=[
    ("corp_account_id", FK("corporate_accounts")), ("doc_no", SEQNO("ПП")), ("ts", TS(2018, 2026)), ("amount", NUM(1000, 90000000)),
    ("payee_name", ORG), ("payee_inn", INN_ORG), ("payee_account", ACC("40702", None)), ("payee_bic", BIC),
    ("purpose", PT(["Оплата по счёту №{inn}", "Заработная плата за месяц, {fio}, счёт {card}", "Возмещение подотчётных сумм {short}"]))])
T("loan_applications", "Кредитные заявки", 1.5, cols=[
    ("client_id", FK("bank_clients")), ("product_id", FK("bank_products")), ("amount", NUM(30000, 15000000)), ("term_months", INT(6, 360)),
    ("purpose_id", FK("loan_purposes")), ("monthly_income", INT(20000, 900000)), ("employer", ORG), ("applicant_phone", PHONE),
    ("created_at", TS(2015, 2026)), ("decision", CH(["одобрено", "отказ", "на рассмотрении"])), ("score", INT(300, 900))])
T("credit_scoring", "Запросы в бюро кредитных историй", 1.5, cols=[
    ("application_id", FK("loan_applications")), ("bureau", CH(CREDIT_BUREAUS)), ("score", INT(300, 900)), ("requested_at", TS(2015, 2026)),
    ("request_payload", PII_JSON("fio", "bd", "pas", "addr", "inn", "snils"))])
T("loans", "Кредитные договоры", 1.2, cols=[
    ("client_id", FK("bank_clients")), ("application_id", FK("loan_applications")), ("contract_no", SEQNO("КД")),
    ("amount", NUM(30000, 15000000)), ("rate_pct", NUM(5, 35)), ("issued_at", DT(2012, 2026)), ("maturity", AFTER("issued_at", 180, 10950)),
    ("loan_account", ACC("45507")), ("status", CH(["действует", "действует", "погашен", "просрочен"]))])
T("loan_payments", "Платежи по кредитам", 6.0, cols=[
    ("loan_id", FK("loans")), ("due_date", DT(2012, 2027)), ("paid_at", DT(2012, 2026, null=0.1)), ("principal", NUM(500, 300000)),
    ("interest", NUM(50, 150000)), ("overdue_days", CH([0, 0, 0, 0, 0, 0, 0, 3, 15, 45, 120], "int"))])
T("mortgages", "Ипотечные договоры", 0.4, cols=[
    ("loan_id", FK("loans")), ("property_address", ADDR),
    ("cadastral_no", G(lambda r, i, C, x: f"{r.randrange(1, 90):02d}:{r.randrange(1, 99):02d}:{digits(r, 7)}:{r.randrange(1, 9999)}", "varchar(24)")),
    ("property_value", NUM(1500000, 60000000)), ("appraiser", ORG), ("co_borrower_fio", FIO)])
T("collaterals", "Залоговое имущество", 0.4, cols=[
    ("loan_id", FK("loans")), ("kind", CH(["автомобиль", "квартира", "земельный участок", "депозит"])), ("value", NUM(100000, 50000000)),
    ("description", PT("Залог. Собственник {fio}, паспорт {pas}, адрес регистрации: {addr}."))])
T("guarantors", "Поручители по кредитам", 0.3, cols=[
    ("loan_id", FK("loans")), ("last_name", LN), ("first_name", FN), ("middle_name", MN), ("birth_date", BIRTH()),
    ("passport_series", PSER), ("passport_no", PNUM), ("address", ADDR), ("phone", PHONE)])
T("deposits", "Вклады", 1.0, cols=[
    ("client_id", FK("bank_clients")), ("account_id", FK("bank_accounts")), ("contract_no", SEQNO("ДВ")), ("amount", NUM(10000, 30000000)),
    ("rate_pct", NUM(3, 22)), ("opened_at", DT(2012, 2026)), ("term_days", CH([91, 181, 367, 548, 730, 1095], "int")), ("capitalization", BOOL(0.6)),
    ("heir_fio", G(lambda r, i, C, x: " ".join(person(r)[:3]) if r.random() < 0.3 else None, "text", "ФИО (полное)"))])
T("overdue_collections", "Работа с просроченной задолженностью", 0.6, cols=[
    ("loan_id", FK("loans")), ("debtor_fio", FIO), ("debtor_phone", PHONE), ("debtor_address", ADDR), ("overdue_amount", NUM(1000, 3000000)),
    ("contacted_at", TS(2016, 2026)), ("result", CH(["обещание оплаты", "не дозвонились", "отказ", "реструктуризация"])),
    ("note", PT("Звонок {fio} по тел. {phone}. Сверены паспортные данные {pas}. Адрес для претензии: {addr}."))])
T("online_banking_users", "Пользователи интернет-банка", 1.5, cols=[
    ("client_id", FK("bank_clients")), ("login", LOGIN), ("phone", PHONE), ("email", EMAIL), ("password_hash", PWDH),
    ("registered_at", TS(2012, 2026)), ("last_login_ip", IP)])
T("online_banking_sessions", "Сессии интернет-банка", 5.0, cols=[
    ("user_id", FK("online_banking_users")), ("started_at", TS(2023, 2026)), ("ip_address", IP),
    ("device", CH(["Android", "iOS", "Windows", "macOS"])), ("lat", LAT), ("lon", LON)])
T("bank_complaints", "Обращения клиентов банка", 1.2, cols=[
    ("client_id", FK("bank_clients")), ("channel", CH(CHANNELS)), ("created_at", TS(2016, 2026)),
    ("subject", CH(["Списание без согласия", "Блокировка карты", "Ошибочный перевод", "Начисление процентов", "Смена паспорта", "Мошенничество"])),
    ("body", PT("Я, {fio}, паспорт {pas}, проживаю: {addr}. По карте {card} прошло списание, которое я не совершал(а). Тел. {phone}.")),
    ("status", CH(["open", "in_progress", "closed", "closed"]))])
T("bank_calls", "Звонки в контакт-центр банка", 2.0, cols=[
    ("client_id", FK("bank_clients")), ("phone", PHONE), ("operator_id", FK("bank_employees")), ("started_at", TS(2020, 2026)),
    ("duration_s", INT(15, 2400)),
    ("transcript", PT(["Оператор: Назовите ФИО и кодовое слово. Клиент: {fio}. Оператор: Дата рождения? Клиент: {bd}. Паспорт {pas}.",
                       "Клиент {short}: заблокируйте карту {card}. Оператор: Подтвердите адрес регистрации. Клиент: {addr}."]))])
T("aml_alerts", "Подозрительные операции (115-ФЗ)", 0.4, cols=[
    ("transaction_id", FK("account_transactions")), ("client_id", FK("bank_clients")),
    ("rule", CH(["Транзитные операции", "Обналичивание", "Дробление платежей", "Операции с высокорисковыми странами", "Нетипичный объём"])),
    ("amount", NUM(100000, 50000000)), ("created_at", TS(2018, 2026)), ("officer_id", FK("bank_employees")),
    ("comment", PT("Клиент {fio}, паспорт {pas}, адрес {addr}: запрошены документы об источнике средств."))])
T("safe_deposit_boxes", "Аренда банковских ячеек", 0.1, cols=[
    ("client_id", FK("bank_clients")), ("branch_id", FK("bank_branches")), ("box_no", INT(1, 900)), ("rented_from", DT(2010, 2026)),
    ("rented_to", AFTER("rented_from", 30, 1095)), ("trustee_fio", FIO)])
T("powers_of_attorney", "Доверенности", 0.3, cols=[
    ("client_id", FK("bank_clients")), ("trustee_fio", FIO), ("trustee_passport", PFULL), ("trustee_address", ADDR),
    ("issued_at", DT(2015, 2026)), ("valid_till", AFTER("issued_at", 30, 1825)),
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
    discount = round(items_total * promo_pct(promo) / 100, 2) if promo else 0.0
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
T("shop_logins", "Учётные записи покупателей", 1.5, cols=[
    ("customer_id", FK("shop_customers")), ("login", EMAIL), ("phone", PHONE), ("password_hash", PWDH), ("two_factor", BOOL(0.3)),
    ("created_at", TS(2015, 2026))])
T("customer_delivery_addresses", "Адреса доставки покупателей", 2.5, cols=[
    ("customer_id", FK("shop_customers")), ("label", CH(["Дом", "Работа", "Родители", "Дача"])), ("recipient_fio", FIO),
    ("address", ADDR), ("courier_note", PT(["Домофон {dom}, позвонить за час: {phone}", "Оставить у двери, получатель {short}", ""], dom=["12", "45К", "103", "7"])),
    ("is_default", BOOL(0.4))])
T("saved_cards", "Сохранённые карты покупателей", 1.5, cols=[
    ("customer_id", FK("shop_customers")), ("card_no", CARD), ("holder_name", FIOLAT), ("expiry", EXPIRY), ("token", HEX(32)),
    ("added_at", TS(2017, 2026))])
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
    ("payer_fio", FIO), ("status", G(lambda r, i, C, x: PAY_STATUS.get(order(i, C)[1], "успешно"))), ("acquirer_txn_id", HEX(24))])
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
    ("product_id", FK("products")), ("customer_id", FK("shop_customers")), ("rating", INT(1, 5)), ("created_at", TS(2018, 2026)),
    ("author_name", G(lambda r, i, C, x: f"{P(r, x)[1]} {P(r, x)[0][0]}.", "text", "ФИО (сокращённое)")),
    ("text", PT(["Всё отлично, доставили быстро!", "Курьер опоздал, но товар хороший.", "Брак, пишите мне {email}, расскажу подробности.",
                 "Покупала для мамы, {short}, ей понравилось.", "Не соответствует описанию."]))])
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
    ("customer_id", FK("shop_customers")), ("order_id", FK("shop_orders", null=0.3)), ("created_at", TS(2018, 2026)), ("channel", CH(["чат", "email", "телефон", "мессенджер"])),
    ("transcript", PT(["Клиент: Здравствуйте, это {fio}. Заказ не доставлен по адресу {addr}. Мой телефон {phone}.",
                       "Клиент {short}: верните деньги на карту {card}. Оператор: Уточните e-mail. Клиент: {email}.",
                       "Клиент: Курьер требует паспорт, вот данные: {pas}, {fio}."])),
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
        self._plan()

    def _plan(self):
        # объём делится поровну между выбранными тематиками, внутри тематики — по весам таблиц
        C = {t: (s["fixed"] or 1000) for t, s in TABLES.items()}
        total = float(self.opts.get("target_mb", 50)) * 1024 ** 2 / max(1, len(self.themes))
        for th in self.themes:
            base = {t: s for t, s in self.tables.items() if s["theme"] == th}
            avg = {t: self.row_bytes(t, C) for t in base if not base[t]["fixed"]}
            wsum = sum(s["w"] for s in base.values()) or 1
            for t, s in base.items():
                s["rows"] = s["fixed"] or max(50, int(total * s["w"] / wsum / avg[t]))
        # производные таблицы: родитель округляется до целых блоков, число строк — точно по родителю
        derived = [(t, s["derive"]) for t, s in self.tables.items() if s.get("derive") and s["derive"][0] in self.tables]
        for _, (par, num, den) in derived:
            ps = self.tables[par]
            ps["rows"] = max(den, ps["rows"] // den * den)
        for t, (par, num, den) in derived:
            self.tables[t]["rows"] = self.tables[par]["rows"] * num // den
        self.counts = {t: s["rows"] for t, s in self.tables.items()}
        # FK-генераторам базовой модели нужны размеры всех базовых таблиц
        for t, s in TABLES.items():
            self.counts.setdefault(t, s["fixed"] or 1000)

    def gen_row(self, table, i, r):
        x, row = {}, []
        for name, g in self.tables[table]["cols"]:
            v = g(r, i, self.counts, x)
            x[name] = v
            row.append(v)
        return row

    def row_bytes(self, table, C=None):
        r = random.Random(7)
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        n = min(300, self.tables[table].get("fixed") or 300)
        save, self.counts = self.counts, (C or self.counts)
        try:
            for i in range(1, n + 1):
                w.writerow(self.gen_row(table, i, r))
        finally:
            self.counts = save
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
