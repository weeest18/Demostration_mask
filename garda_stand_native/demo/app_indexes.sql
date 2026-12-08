-- Индексы, нужные веб-приложению для быстрых точечных запросов на больших объёмах.
-- Выполнить в ОБЕИХ базах (исходной и замаскированной):
--   psql -d autodb          -f app_indexes.sql
--   psql -d autodb_masked   -f app_indexes.sql
-- Без них карточки записей могут упираться в таймаут (statement_timeout, 20 с).
SET search_path = auto;

-- поиск по фамилии (префикс) в списках
CREATE INDEX IF NOT EXISTS ix_app_customers_last_name  ON customers (last_name text_pattern_ops);
CREATE INDEX IF NOT EXISTS ix_app_employees_last_name  ON employees (last_name text_pattern_ops);

-- карточка клиента
CREATE INDEX IF NOT EXISTS ix_app_cust_passports   ON customer_passports (customer_id);
CREATE INDEX IF NOT EXISTS ix_app_cust_licenses    ON customer_driver_licenses (customer_id);
CREATE INDEX IF NOT EXISTS ix_app_cust_addresses   ON customer_addresses (customer_id);
CREATE INDEX IF NOT EXISTS ix_app_cust_contacts    ON customer_contacts (customer_id);
CREATE INDEX IF NOT EXISTS ix_app_cust_cards       ON customer_bank_cards (customer_id);
CREATE INDEX IF NOT EXISTS ix_app_cust_consents    ON customer_consents (customer_id);
CREATE INDEX IF NOT EXISTS ix_app_cust_scans       ON customer_document_scans (customer_id);
CREATE INDEX IF NOT EXISTS ix_app_contracts_cust   ON sales_contracts (customer_id);
CREATE INDEX IF NOT EXISTS ix_app_orders_cust      ON service_orders (customer_id);
CREATE INDEX IF NOT EXISTS ix_app_orders_vehicle   ON service_orders (vehicle_id);
CREATE INDEX IF NOT EXISTS ix_app_tickets_cust     ON support_tickets (customer_id);
CREATE INDEX IF NOT EXISTS ix_app_calls_cust       ON call_center_calls (customer_id);
CREATE INDEX IF NOT EXISTS ix_app_reg_cust         ON vehicle_registrations (customer_id);
CREATE INDEX IF NOT EXISTS ix_app_mobile_cust      ON mobile_app_users (customer_id);

-- карточка сотрудника
CREATE INDEX IF NOT EXISTS ix_app_emp_passports    ON employee_passports (employee_id);
CREATE INDEX IF NOT EXISTS ix_app_emp_bank         ON employee_bank_accounts (employee_id);
CREATE INDEX IF NOT EXISTS ix_app_emp_medical      ON employee_medical_checks (employee_id);
CREATE INDEX IF NOT EXISTS ix_app_emp_sick         ON employee_sick_leaves (employee_id);
CREATE INDEX IF NOT EXISTS ix_app_emp_payroll      ON employee_payroll (employee_id);
CREATE INDEX IF NOT EXISTS ix_app_emp_family       ON employee_family (employee_id);
CREATE INDEX IF NOT EXISTS ix_app_emp_vacations    ON employee_vacations (employee_id);
CREATE INDEX IF NOT EXISTS ix_app_emp_biometrics   ON employee_biometrics (employee_id);
CREATE INDEX IF NOT EXISTS ix_app_it_users_emp     ON it_users (employee_id);

-- карточка автомобиля и обращения
CREATE INDEX IF NOT EXISTS ix_app_reg_vehicle      ON vehicle_registrations (vehicle_id);
CREATE INDEX IF NOT EXISTS ix_app_policies_vehicle ON insurance_policies (vehicle_id);
CREATE INDEX IF NOT EXISTS ix_app_claims_vehicle   ON warranty_claims (vehicle_id);
CREATE INDEX IF NOT EXISTS ix_app_msgs_ticket      ON ticket_messages (ticket_id);
-- телематика ищется по VIN: индекс ix_telematics_vin создаёт indexes.sql
ANALYZE;
