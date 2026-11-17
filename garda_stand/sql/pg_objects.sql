-- ============================================================================
-- Дополнительные объекты схемы auto: последовательности, функции, процедуры,
-- представления, триггеры, роли. PostgreSQL 12+.
-- Запускать ПОСЛЕ загрузки данных и indexes.sql (load.sh делает это сам):
-- триггеры не должны срабатывать во время массовой загрузки.
-- ============================================================================
SET search_path = auto, public;

-- ---------------------------------------------------------------------------
-- 0. Последовательности и DEFAULT для id (чтобы работали обычные INSERT)
-- ---------------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'auto' AND tablename <> 'pii_catalog' LOOP
    EXECUTE format('CREATE SEQUENCE IF NOT EXISTS auto.seq_%s', t);
    EXECUTE format('SELECT setval(%L, coalesce((SELECT max(id) FROM auto.%I), 0) + 1, false)', 'auto.seq_' || t, t);
    EXECUTE format('ALTER TABLE auto.%I ALTER COLUMN id SET DEFAULT nextval(%L)', t, 'auto.seq_' || t);
  END LOOP;
END $$;

-- индексы, нужные функциям и триггерам ниже
CREATE INDEX IF NOT EXISTS ix_sales_contracts_customer ON sales_contracts (customer_id);
CREATE INDEX IF NOT EXISTS ix_service_orders_vehicle   ON service_orders (vehicle_id);
CREATE INDEX IF NOT EXISTS ix_customer_passports_cust  ON customer_passports (customer_id);
CREATE INDEX IF NOT EXISTS ix_employee_biometrics_emp  ON employee_biometrics (employee_id);

-- ---------------------------------------------------------------------------
-- 1. ФУНКЦИИ
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_full_name(p_last text, p_first text, p_middle text)
RETURNS text LANGUAGE sql IMMUTABLE AS
$$ SELECT trim(concat_ws(' ', p_last, p_first, p_middle)) $$;

CREATE OR REPLACE FUNCTION fn_age(p_birth date)
RETURNS int LANGUAGE sql STABLE AS
$$ SELECT date_part('year', age(current_date, p_birth))::int $$;

CREATE OR REPLACE FUNCTION fn_net_salary(p_gross numeric)
RETURNS numeric LANGUAGE sql IMMUTABLE AS
$$ SELECT round(p_gross * 0.87, 2) $$;

CREATE OR REPLACE FUNCTION fn_validate_inn12(p_inn text)
RETURNS boolean LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  w1 int[] := ARRAY[7,2,4,10,3,5,9,4,6,8];
  w2 int[] := ARRAY[3,7,2,4,10,3,5,9,4,6,8];
  s1 int := 0; s2 int := 0; i int;
BEGIN
  IF p_inn IS NULL OR p_inn !~ '^\d{12}$' THEN RETURN false; END IF;
  FOR i IN 1..10 LOOP s1 := s1 + w1[i] * substr(p_inn, i, 1)::int; END LOOP;
  FOR i IN 1..11 LOOP s2 := s2 + w2[i] * substr(p_inn, i, 1)::int; END LOOP;
  RETURN (s1 % 11 % 10) = substr(p_inn, 11, 1)::int AND (s2 % 11 % 10) = substr(p_inn, 12, 1)::int;
END $$;

CREATE OR REPLACE FUNCTION fn_validate_snils(p_snils text)
RETURNS boolean LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE d text; s int := 0; i int; ctrl int;
BEGIN
  d := regexp_replace(coalesce(p_snils, ''), '\D', '', 'g');
  IF length(d) <> 11 THEN RETURN false; END IF;
  FOR i IN 1..9 LOOP s := s + (10 - i) * substr(d, i, 1)::int; END LOOP;
  ctrl := CASE WHEN s < 100 THEN s WHEN s IN (100, 101) THEN 0 ELSE s % 101 END;
  IF ctrl = 100 THEN ctrl := 0; END IF;
  RETURN ctrl = substr(d, 10, 2)::int;
END $$;

CREATE OR REPLACE FUNCTION fn_validate_card_luhn(p_card text)
RETURNS boolean LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE d text; s int := 0; i int; n int;
BEGIN
  d := regexp_replace(coalesce(p_card, ''), '\D', '', 'g');
  IF length(d) < 13 THEN RETURN false; END IF;
  FOR i IN 1..length(d) LOOP
    n := substr(d, length(d) - i + 1, 1)::int;
    IF i % 2 = 0 THEN n := n * 2; IF n > 9 THEN n := n - 9; END IF; END IF;
    s := s + n;
  END LOOP;
  RETURN s % 10 = 0;
END $$;

CREATE OR REPLACE FUNCTION fn_validate_vin(p_vin text)
RETURNS boolean LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  v text := upper(p_vin);
  w int[] := ARRAY[8,7,6,5,4,3,2,10,0,9,8,7,6,5,4,3,2];
  tv int[] := ARRAY[1,2,3,4,5,6,7,8,0,1,2,3,4,5,0,7,0,9,2,3,4,5,6,7,8,9]; -- A..Z
  s int := 0; i int; ch text; val int; c int;
BEGIN
  IF v IS NULL OR v !~ '^[A-HJ-NPR-Z0-9]{17}$' THEN RETURN false; END IF;
  FOR i IN 1..17 LOOP
    ch := substr(v, i, 1);
    val := CASE WHEN ch ~ '\d' THEN ch::int ELSE tv[ascii(ch) - 64] END;
    s := s + val * w[i];
  END LOOP;
  c := s % 11;
  RETURN substr(v, 9, 1) = CASE WHEN c = 10 THEN 'X' ELSE c::text END;
END $$;

CREATE OR REPLACE FUNCTION fn_customer_total_spent(p_customer bigint)
RETURNS numeric LANGUAGE sql STABLE AS
$$ SELECT coalesce(sum(amount), 0) FROM sales_contracts WHERE customer_id = p_customer $$;

CREATE OR REPLACE FUNCTION fn_vehicle_service_cost(p_vehicle bigint)
RETURNS numeric LANGUAGE sql STABLE AS
$$ SELECT coalesce(sum(total_cost), 0) FROM service_orders WHERE vehicle_id = p_vehicle $$;

CREATE OR REPLACE FUNCTION fn_next_service_date(p_vehicle bigint)
RETURNS date LANGUAGE sql STABLE AS
$$ SELECT (max(opened_at) + interval '1 year')::date FROM service_orders WHERE vehicle_id = p_vehicle $$;

CREATE OR REPLACE FUNCTION fn_vin_to_model(p_vin text)
RETURNS text LANGUAGE sql STABLE AS
$$ SELECT m.name FROM vehicles v JOIN vehicle_models m ON m.id = v.model_id WHERE v.vin = p_vin $$;

-- Функции, возвращающие ПДн (для демонстрации маскирования результатов функций)
CREATE OR REPLACE FUNCTION fn_customer_profile(p_customer bigint)
RETURNS TABLE (customer_id bigint, full_name text, birth_date date, phone text, email text,
               inn text, snils text, passport text, address text)
LANGUAGE sql STABLE AS $$
  SELECT c.id, fn_full_name(c.last_name, c.first_name, c.middle_name), c.birth_date, c.phone::text, c.email,
         c.inn::text, c.snils::text, (p.series || ' ' || p.number_)::text, c.address
  FROM customers c
  LEFT JOIN customer_passports p ON p.customer_id = c.id
  WHERE c.id = p_customer
  LIMIT 1
$$;

CREATE OR REPLACE FUNCTION fn_search_customers(p_last_name text)
RETURNS TABLE (customer_id bigint, full_name text, phone text, email text)
LANGUAGE sql STABLE AS $$
  SELECT id, fn_full_name(last_name, first_name, middle_name), phone::text, email
  FROM customers WHERE last_name ILIKE p_last_name || '%' ORDER BY id LIMIT 100
$$;

-- ---------------------------------------------------------------------------
-- 2. ПРОЦЕДУРЫ
-- ---------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_close_service_order(p_order bigint)
LANGUAGE plpgsql AS $$
BEGIN
  UPDATE service_orders
     SET status_id = (SELECT id FROM order_statuses WHERE name = 'Закрыт'), closed_at = now()
   WHERE id = p_order;
  IF NOT FOUND THEN RAISE EXCEPTION 'Заказ-наряд % не найден', p_order; END IF;
END $$;

-- «Право на забвение»: обезличивание клиента и удаление связанных документов
CREATE OR REPLACE PROCEDURE sp_erase_customer(p_customer bigint)
LANGUAGE plpgsql AS $$
BEGIN
  UPDATE customers SET last_name = 'УДАЛЕНО', first_name = NULL, middle_name = NULL, birth_date = NULL, inn = NULL,
         snils = NULL, phone = NULL, email = NULL, address = NULL, notes = NULL WHERE id = p_customer;
  IF NOT FOUND THEN RAISE EXCEPTION 'Клиент % не найден', p_customer; END IF;
  DELETE FROM customer_passports WHERE customer_id = p_customer;
  DELETE FROM customer_driver_licenses WHERE customer_id = p_customer;
  DELETE FROM customer_bank_cards WHERE customer_id = p_customer;
  UPDATE customer_contacts SET phone = NULL, contact_fio = NULL WHERE customer_id = p_customer;
END $$;

-- ---------------------------------------------------------------------------
-- 3. ПРЕДСТАВЛЕНИЯ
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_customers_full AS
SELECT c.id, fn_full_name(c.last_name, c.first_name, c.middle_name) AS full_name, c.birth_date, c.inn, c.snils,
       c.phone, c.email, c.address, p.series AS passport_series, p.number_ AS passport_no,
       p.issued_by AS passport_issued_by, dl.license_no AS driver_license
FROM customers c
LEFT JOIN LATERAL (SELECT series, number_, issued_by FROM customer_passports
                    WHERE customer_id = c.id ORDER BY id DESC LIMIT 1) p ON true
LEFT JOIN LATERAL (SELECT license_no FROM customer_driver_licenses
                    WHERE customer_id = c.id ORDER BY id DESC LIMIT 1) dl ON true;

CREATE OR REPLACE VIEW v_employee_card AS
SELECT e.id, fn_full_name(e.last_name, e.first_name, e.middle_name) AS full_name, fn_age(e.birth_date) AS age,
       e.inn, e.snils, e.phone, e.email, e.address, d.name AS department, pos.name AS job_position,
       pl.name AS plant, e.salary, e.status, ep.series AS passport_series, ep.number_ AS passport_no,
       ba.account_no, ba.card_no
FROM employees e
JOIN departments d ON d.id = e.department_id
JOIN positions pos ON pos.id = e.position_id
JOIN plants pl ON pl.id = e.plant_id
LEFT JOIN LATERAL (SELECT series, number_ FROM employee_passports
                    WHERE employee_id = e.id ORDER BY id DESC LIMIT 1) ep ON true
LEFT JOIN LATERAL (SELECT account_no, card_no FROM employee_bank_accounts
                    WHERE employee_id = e.id ORDER BY id DESC LIMIT 1) ba ON true;

CREATE OR REPLACE VIEW v_vehicle_owner AS
SELECT v.id AS vehicle_id, v.vin, m.name AS model, r.reg_plate,
       fn_full_name(c.last_name, c.first_name, c.middle_name) AS owner_name, c.phone AS owner_phone, c.email AS owner_email
FROM vehicles v
JOIN vehicle_models m ON m.id = v.model_id
LEFT JOIN vehicle_registrations r ON r.vehicle_id = v.id
LEFT JOIN customers c ON c.id = r.customer_id;

CREATE OR REPLACE VIEW v_sales_report AS
SELECT date_trunc('month', sc.signed_at)::date AS month, d.name AS dealer, d.city,
       count(*) AS contracts, sum(sc.amount) AS revenue
FROM sales_contracts sc
JOIN sales_orders so ON so.id = sc.order_id
JOIN dealers d ON d.id = so.dealer_id
GROUP BY 1, 2, 3;

CREATE OR REPLACE VIEW v_service_history AS
SELECT so.id AS order_id, v.vin, fn_full_name(c.last_name, c.first_name, c.middle_name) AS owner_name,
       so.contact_phone, ctr.name AS service_center, st.name AS status, so.opened_at, so.closed_at,
       so.mileage_km, so.total_cost, so.comment
FROM service_orders so
JOIN vehicles v ON v.id = so.vehicle_id
JOIN customers c ON c.id = so.customer_id
JOIN service_centers ctr ON ctr.id = so.center_id
JOIN order_statuses st ON st.id = so.status_id;

CREATE OR REPLACE VIEW v_open_warranty_claims AS
SELECT w.id AS claim_id, w.claim_date, v.vin, fn_full_name(c.last_name, c.first_name, c.middle_name) AS claimant,
       c.phone, dt.name AS defect, w.amount, w.status
FROM warranty_claims w
JOIN vehicles v ON v.id = w.vehicle_id
JOIN customers c ON c.id = w.customer_id
JOIN defect_types dt ON dt.id = w.defect_type_id
WHERE w.status IN ('открыта', 'одобрена');

CREATE OR REPLACE VIEW v_production_daily AS
SELECT ao.started_at::date AS day, p.name AS plant, pl.name AS line,
       count(*) AS operations, round(avg(ao.duration_s), 1) AS avg_duration_s
FROM assembly_operations ao
JOIN production_lines pl ON pl.id = ao.line_id
JOIN plants p ON p.id = pl.plant_id
GROUP BY 1, 2, 3;

CREATE OR REPLACE VIEW v_defects_by_plant AS
SELECT p.name AS plant, dt.name AS defect_type, count(*) AS defects, round(avg(d.severity), 2) AS avg_severity
FROM defects d
JOIN quality_inspections qi ON qi.id = d.inspection_id
JOIN vehicles v ON v.id = qi.vehicle_id
JOIN plants p ON p.id = v.plant_id
JOIN defect_types dt ON dt.id = d.defect_type_id
GROUP BY 1, 2;

CREATE OR REPLACE VIEW v_inventory_low_stock AS
SELECT w.name AS warehouse, pa.sku, pa.name AS part, i.qty, i.updated_at
FROM inventory i
JOIN parts pa ON pa.id = i.part_id
JOIN warehouses w ON w.id = i.warehouse_id
WHERE i.qty < 50;

CREATE OR REPLACE VIEW v_supplier_turnover AS
SELECT s.id AS supplier_id, s.name, s.inn, s.director_fio, s.phone, count(po.id) AS orders, sum(po.total) AS turnover
FROM suppliers s
JOIN purchase_orders po ON po.supplier_id = s.id
GROUP BY s.id, s.name, s.inn, s.director_fio, s.phone;

CREATE OR REPLACE VIEW v_ticket_summary AS
SELECT t.id AS ticket_id, tc.name AS category, t.created_at, t.status, t.contact_email, t.contact_phone,
       count(m.id) AS messages, max(m.ts) AS last_message_at
FROM support_tickets t
JOIN ticket_categories tc ON tc.id = t.category_id
LEFT JOIN ticket_messages m ON m.ticket_id = t.id
GROUP BY t.id, tc.name, t.created_at, t.status, t.contact_email, t.contact_phone;

CREATE OR REPLACE VIEW v_customer_360 AS
SELECT c.id, fn_full_name(c.last_name, c.first_name, c.middle_name) AS full_name, c.phone, c.email, c.city,
       fn_customer_total_spent(c.id) AS total_spent,
       (SELECT count(*) FROM service_orders so WHERE so.customer_id = c.id) AS service_visits,
       (SELECT count(*) FROM support_tickets t WHERE t.customer_id = c.id) AS tickets
FROM customers c;

CREATE OR REPLACE VIEW v_employee_payroll_summary AS
SELECT e.id AS employee_id, fn_full_name(e.last_name, e.first_name, e.middle_name) AS full_name, e.inn,
       count(p.id) AS payslips, sum(p.gross) AS gross_total, sum(p.net) AS net_total
FROM employees e
JOIN employee_payroll p ON p.employee_id = e.id
GROUP BY e.id, e.last_name, e.first_name, e.middle_name, e.inn;

CREATE OR REPLACE VIEW v_telematics_last_position AS
SELECT DISTINCT ON (vehicle_id) vehicle_id, vin, ts, lat, lon, speed_kmh, driver_phone
FROM telematics_events
ORDER BY vehicle_id, ts DESC;

-- Эталонный перечень ПДн с оценкой числа строк (для проверки сканеров)
CREATE OR REPLACE VIEW v_pii_inventory AS
SELECT pc.table_name, pc.column_name, pc.pii_category, c.reltuples::bigint AS approx_rows
FROM pii_catalog pc
LEFT JOIN pg_class c ON c.relname = pc.table_name AND c.relnamespace = 'auto'::regnamespace;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_sales_by_model_month AS
SELECT date_trunc('month', sc.signed_at)::date AS month, m.name AS model,
       count(*) AS cnt, sum(soi.price - soi.discount) AS revenue
FROM sales_contracts sc
JOIN sales_order_items soi ON soi.order_id = sc.order_id
JOIN vehicles v ON v.id = soi.vehicle_id
JOIN vehicle_models m ON m.id = v.model_id
GROUP BY 1, 2
WITH NO DATA;   -- наполнить: REFRESH MATERIALIZED VIEW auto.mv_sales_by_model_month;

-- ---------------------------------------------------------------------------
-- 4. ТРИГГЕРНЫЕ ФУНКЦИИ И ТРИГГЕРЫ
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION tf_set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN NEW.updated_at := now(); RETURN NEW; END $$;

CREATE TRIGGER trg_customers_updated    BEFORE UPDATE ON customers    FOR EACH ROW EXECUTE FUNCTION tf_set_updated_at();
CREATE TRIGGER trg_employees_updated    BEFORE UPDATE ON employees    FOR EACH ROW EXECUTE FUNCTION tf_set_updated_at();
CREATE TRIGGER trg_service_orders_upd   BEFORE UPDATE ON service_orders FOR EACH ROW EXECUTE FUNCTION tf_set_updated_at();
CREATE TRIGGER trg_sales_orders_updated BEFORE UPDATE ON sales_orders FOR EACH ROW EXECUTE FUNCTION tf_set_updated_at();

-- Нормализация телефона к виду +7 (9XX) XXX-XX-XX
CREATE OR REPLACE FUNCTION tf_normalize_phone() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE d text;
BEGIN
  IF NEW.phone IS NOT NULL THEN
    d := regexp_replace(NEW.phone, '\D', '', 'g');
    IF length(d) = 11 AND left(d, 1) IN ('7', '8') THEN
      NEW.phone := '+7 (' || substr(d, 2, 3) || ') ' || substr(d, 5, 3) || '-' || substr(d, 8, 2) || '-' || substr(d, 10, 2);
    END IF;
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER trg_customers_phone BEFORE INSERT OR UPDATE OF phone ON customers FOR EACH ROW EXECUTE FUNCTION tf_normalize_phone();
CREATE TRIGGER trg_employees_phone BEFORE INSERT OR UPDATE OF phone ON employees FOR EACH ROW EXECUTE FUNCTION tf_normalize_phone();

-- Контроль VIN
CREATE OR REPLACE FUNCTION tf_check_vin() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT fn_validate_vin(NEW.vin) THEN RAISE EXCEPTION 'Некорректный VIN: %', NEW.vin; END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER trg_vehicles_vin BEFORE INSERT OR UPDATE OF vin ON vehicles FOR EACH ROW EXECUTE FUNCTION tf_check_vin();

-- Запрет удаления клиента с договорами
CREATE OR REPLACE FUNCTION tf_protect_customer() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM sales_contracts WHERE customer_id = OLD.id) THEN
    RAISE EXCEPTION 'Нельзя удалить клиента %: есть договоры купли-продажи', OLD.id;
  END IF;
  RETURN OLD;
END $$;

CREATE TRIGGER trg_customers_protect BEFORE DELETE ON customers FOR EACH ROW EXECUTE FUNCTION tf_protect_customer();

-- История статусов заказ-нарядов
CREATE OR REPLACE FUNCTION tf_service_status_history() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO service_order_status_history (order_id, old_status_id, new_status_id, changed_at, changed_by)
  VALUES (NEW.id, OLD.status_id, NEW.status_id, now(), current_user);
  RETURN NEW;
END $$;

CREATE TRIGGER trg_service_orders_status AFTER UPDATE OF status_id ON service_orders
  FOR EACH ROW WHEN (OLD.status_id IS DISTINCT FROM NEW.status_id) EXECUTE FUNCTION tf_service_status_history();

-- Аудит изменений клиентов и сотрудников (в журнале оседают ПДн в jsonb)
CREATE OR REPLACE FUNCTION tf_audit_row() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v jsonb;
BEGIN
  IF TG_OP = 'DELETE' THEN v := to_jsonb(OLD); ELSE v := to_jsonb(NEW); END IF;
  INSERT INTO audit_log (table_name, op, changed_at, changed_by, row_data)
  VALUES (TG_TABLE_NAME, TG_OP, now(), current_user, v);
  RETURN NULL;
END $$;

CREATE TRIGGER trg_customers_audit AFTER INSERT OR UPDATE OR DELETE ON customers FOR EACH ROW EXECUTE FUNCTION tf_audit_row();
CREATE TRIGGER trg_employees_audit AFTER INSERT OR UPDATE OR DELETE ON employees FOR EACH ROW EXECUTE FUNCTION tf_audit_row();

-- Превышение скорости в телематике -> оповещение
CREATE OR REPLACE FUNCTION tf_overspeed_alert() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO driving_alerts (vehicle_id, ts, alert_type, speed_kmh, driver_phone)
  VALUES (NEW.vehicle_id, NEW.ts, 'overspeed', NEW.speed_kmh, NEW.driver_phone);
  RETURN NEW;
END $$;

CREATE TRIGGER trg_telematics_overspeed AFTER INSERT ON telematics_events
  FOR EACH ROW WHEN (NEW.speed_kmh > 180) EXECUTE FUNCTION tf_overspeed_alert();

-- Подписание договора закрывает заказ
CREATE OR REPLACE FUNCTION tf_contract_closes_order() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE sales_orders SET status_id = (SELECT id FROM order_statuses WHERE name = 'Закрыт') WHERE id = NEW.order_id;
  RETURN NEW;
END $$;

CREATE TRIGGER trg_sales_contracts_close AFTER INSERT ON sales_contracts FOR EACH ROW EXECUTE FUNCTION tf_contract_closes_order();

-- Увольнение сотрудника: удаление биометрических шаблонов
CREATE OR REPLACE FUNCTION tf_employee_dismissal() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  DELETE FROM employee_biometrics WHERE employee_id = NEW.id;
  RETURN NEW;
END $$;

CREATE TRIGGER trg_employees_dismissal AFTER UPDATE OF status ON employees
  FOR EACH ROW WHEN (NEW.status = 'dismissed' AND OLD.status IS DISTINCT FROM 'dismissed') EXECUTE FUNCTION tf_employee_dismissal();

-- ---------------------------------------------------------------------------
-- 5. РОЛИ ДЛЯ ДЕМОНСТРАЦИИ (динамическое маскирование по ролям)
-- ---------------------------------------------------------------------------
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'demo_analyst') THEN CREATE ROLE demo_analyst NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'demo_support') THEN CREATE ROLE demo_support NOLOGIN; END IF;
END $$;
GRANT USAGE ON SCHEMA auto TO demo_analyst, demo_support;
GRANT SELECT ON ALL TABLES IN SCHEMA auto TO demo_analyst;
GRANT SELECT ON v_customers_full, v_vehicle_owner, v_service_history, v_ticket_summary, v_customer_360 TO demo_support;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA auto TO demo_analyst, demo_support;
