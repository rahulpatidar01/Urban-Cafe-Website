-- Urban Café – MySQL 8 schema
-- Run:  mysql -u USER -p < database/schema.sql
CREATE DATABASE IF NOT EXISTS urban_cafe CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE urban_cafe;

CREATE TABLE IF NOT EXISTS admins (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL,
  email VARCHAR(190) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  last_login_at DATETIME NULL,
  created_at DATETIME NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS staff (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL,
  username VARCHAR(80) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  role ENUM('kitchen','counter') NOT NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  last_login_at DATETIME NULL,
  created_at DATETIME NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS customers (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NULL,
  phone VARCHAR(20) NULL,
  email VARCHAR(190) NULL,
  created_at DATETIME NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS restaurant_tables (
  id INT AUTO_INCREMENT PRIMARY KEY,
  table_number VARCHAR(20) NOT NULL UNIQUE,
  label VARCHAR(120) NULL,
  capacity INT NOT NULL DEFAULT 4,
  qr_token VARCHAR(64) NOT NULL UNIQUE,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS table_sessions (
  id INT AUTO_INCREMENT PRIMARY KEY,
  table_id INT NOT NULL,
  status ENUM('ACTIVE','BILLED','CLOSED') NOT NULL DEFAULT 'ACTIVE',
  -- equals table_id while the session is open, NULL once closed => at most ONE open session per table
  active_key INT NULL UNIQUE,
  opened_at DATETIME NOT NULL,
  last_order_at DATETIME NULL,
  billing_due_at DATETIME NULL,
  bill_generated_at DATETIME NULL,
  closed_at DATETIME NULL,
  FOREIGN KEY (table_id) REFERENCES restaurant_tables(id)
) ENGINE=InnoDB;
CREATE INDEX idx_sessions_table ON table_sessions(table_id, status);
CREATE INDEX idx_sessions_due ON table_sessions(status, billing_due_at);

CREATE TABLE IF NOT EXISTS session_customers (
  id INT AUTO_INCREMENT PRIMARY KEY,
  session_id INT NOT NULL,
  customer_id INT NULL,
  display_name VARCHAR(120) NULL,
  token_hash CHAR(64) NOT NULL UNIQUE,
  joined_at DATETIME NOT NULL,
  FOREIGN KEY (session_id) REFERENCES table_sessions(id),
  FOREIGN KEY (customer_id) REFERENCES customers(id)
) ENGINE=InnoDB;
CREATE INDEX idx_sc_session ON session_customers(session_id);

CREATE TABLE IF NOT EXISTS categories (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL UNIQUE,
  description VARCHAR(255) NULL,
  image_url VARCHAR(500) NULL,
  sort_order INT NOT NULL DEFAULT 0,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS products (
  id INT AUTO_INCREMENT PRIMARY KEY,
  category_id INT NOT NULL,
  name VARCHAR(160) NOT NULL,
  description TEXT NULL,
  price DECIMAL(10,2) NOT NULL,
  image_url VARCHAR(500) NULL,
  is_veg TINYINT(1) NOT NULL DEFAULT 1,
  is_available TINYINT(1) NOT NULL DEFAULT 1,   -- 0 => "Out of Stock"
  is_active TINYINT(1) NOT NULL DEFAULT 1,      -- 0 => soft deleted / hidden
  sort_order INT NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  FOREIGN KEY (category_id) REFERENCES categories(id)
) ENGINE=InnoDB;
CREATE INDEX idx_products_cat ON products(category_id, is_active);
CREATE INDEX idx_products_name ON products(name);

CREATE TABLE IF NOT EXISTS product_variants (
  id INT AUTO_INCREMENT PRIMARY KEY,
  product_id INT NOT NULL,
  name VARCHAR(100) NOT NULL,
  extra_price DECIMAL(10,2) NOT NULL DEFAULT 0,
  is_available TINYINT(1) NOT NULL DEFAULT 1,
  FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
) ENGINE=InnoDB;
CREATE INDEX idx_variants_product ON product_variants(product_id);

CREATE TABLE IF NOT EXISTS restaurant_settings (
  setting_key VARCHAR(80) PRIMARY KEY,
  setting_value TEXT NULL,
  updated_at DATETIME NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS orders (
  id INT AUTO_INCREMENT PRIMARY KEY,
  order_number INT NULL UNIQUE,
  session_id INT NOT NULL,
  table_id INT NOT NULL,
  session_customer_id INT NULL,
  customer_name VARCHAR(120) NULL,
  status ENUM('PLACED','ACCEPTED','REJECTED','PREPARING','READY','SERVED','CANCELLED') NOT NULL DEFAULT 'PLACED',
  status_reason VARCHAR(255) NULL,
  notes VARCHAR(500) NULL,
  subtotal DECIMAL(10,2) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  FOREIGN KEY (session_id) REFERENCES table_sessions(id),
  FOREIGN KEY (table_id) REFERENCES restaurant_tables(id),
  FOREIGN KEY (session_customer_id) REFERENCES session_customers(id)
) ENGINE=InnoDB;
CREATE INDEX idx_orders_session ON orders(session_id);
CREATE INDEX idx_orders_status ON orders(status, created_at);

CREATE TABLE IF NOT EXISTS order_items (
  id INT AUTO_INCREMENT PRIMARY KEY,
  order_id INT NOT NULL,
  product_id INT NULL,
  variant_id INT NULL,
  product_name VARCHAR(160) NOT NULL,   -- snapshot
  variant_name VARCHAR(100) NULL,       -- snapshot
  category_name VARCHAR(120) NULL,      -- snapshot (for category-wise reports)
  unit_price DECIMAL(10,2) NOT NULL,    -- snapshot (base + variant)
  quantity INT NOT NULL,
  line_total DECIMAL(10,2) NOT NULL,
  instructions VARCHAR(300) NULL,
  status ENUM('NEW','ACCEPTED','PREPARING','READY','SERVED','CANCELLED') NOT NULL DEFAULT 'NEW',
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
  FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE SET NULL
) ENGINE=InnoDB;
CREATE INDEX idx_items_order ON order_items(order_id);
CREATE INDEX idx_items_status ON order_items(status);

CREATE TABLE IF NOT EXISTS order_item_status_history (
  id INT AUTO_INCREMENT PRIMARY KEY,
  order_item_id INT NOT NULL,
  old_status VARCHAR(20) NULL,
  new_status VARCHAR(20) NOT NULL,
  changed_by_type VARCHAR(20) NOT NULL,
  changed_by_id INT NULL,
  created_at DATETIME NOT NULL,
  FOREIGN KEY (order_item_id) REFERENCES order_items(id) ON DELETE CASCADE
) ENGINE=InnoDB;
CREATE INDEX idx_hist_item ON order_item_status_history(order_item_id);

CREATE TABLE IF NOT EXISTS offers (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL,
  code VARCHAR(40) NULL UNIQUE,
  discount_type ENUM('PERCENT','FIXED') NOT NULL DEFAULT 'PERCENT',
  discount_value DECIMAL(10,2) NOT NULL,
  min_order_value DECIMAL(10,2) NOT NULL DEFAULT 0,
  max_discount DECIMAL(10,2) NULL,
  online_only TINYINT(1) NOT NULL DEFAULT 1,
  auto_apply TINYINT(1) NOT NULL DEFAULT 1,
  valid_from DATETIME NULL,
  valid_until DATETIME NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bills (
  id INT AUTO_INCREMENT PRIMARY KEY,
  bill_number VARCHAR(30) NULL UNIQUE,
  session_id INT NOT NULL UNIQUE,       -- one final bill per session
  table_id INT NOT NULL,
  table_number VARCHAR(20) NOT NULL,    -- snapshot
  subtotal DECIMAL(10,2) NOT NULL,
  tax_name VARCHAR(30) NOT NULL DEFAULT 'GST',
  tax_percent DECIMAL(5,2) NOT NULL,
  tax_amount DECIMAL(10,2) NOT NULL,
  total_amount DECIMAL(10,2) NOT NULL,  -- cash payable (before online discount)
  discount_amount DECIMAL(10,2) NOT NULL DEFAULT 0,
  discount_offer_id INT NULL,
  discount_label VARCHAR(160) NULL,
  payable_amount DECIMAL(10,2) NOT NULL,
  status ENUM('UNPAID','CASH_PENDING','PAID') NOT NULL DEFAULT 'UNPAID',
  payment_method ENUM('ONLINE','CASH') NULL,
  paid_at DATETIME NULL,
  revision INT NOT NULL DEFAULT 1,
  cafe_snapshot TEXT NULL,
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  FOREIGN KEY (session_id) REFERENCES table_sessions(id),
  FOREIGN KEY (table_id) REFERENCES restaurant_tables(id)
) ENGINE=InnoDB;
CREATE INDEX idx_bills_status ON bills(status, created_at);

CREATE TABLE IF NOT EXISTS bill_items (
  id INT AUTO_INCREMENT PRIMARY KEY,
  bill_id INT NOT NULL,
  order_id INT NOT NULL,
  order_number INT NULL,
  order_item_id INT NOT NULL,
  category_name VARCHAR(120) NULL,
  product_name VARCHAR(160) NOT NULL,
  variant_name VARCHAR(100) NULL,
  unit_price DECIMAL(10,2) NOT NULL,
  quantity INT NOT NULL,
  line_total DECIMAL(10,2) NOT NULL,
  FOREIGN KEY (bill_id) REFERENCES bills(id) ON DELETE CASCADE
) ENGINE=InnoDB;
CREATE INDEX idx_bill_items_bill ON bill_items(bill_id);

CREATE TABLE IF NOT EXISTS payments (
  id INT AUTO_INCREMENT PRIMARY KEY,
  bill_id INT NOT NULL,
  method ENUM('ONLINE','CASH') NOT NULL,
  amount DECIMAL(10,2) NOT NULL,
  discount_amount DECIMAL(10,2) NOT NULL DEFAULT 0,
  offer_id INT NULL,
  status ENUM('CREATED','PENDING','SUCCESS','FAILED','CASH_PENDING','CANCELLED') NOT NULL,
  -- equals bill_id only while status = SUCCESS => only ONE successful settlement per bill
  success_key INT NULL UNIQUE,
  razorpay_order_id VARCHAR(64) NULL UNIQUE,
  razorpay_payment_id VARCHAR(64) NULL UNIQUE,
  razorpay_signature VARCHAR(255) NULL,
  confirmed_by_staff_id INT NULL,
  confirmed_by_name VARCHAR(120) NULL,
  failure_reason VARCHAR(255) NULL,
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  FOREIGN KEY (bill_id) REFERENCES bills(id)
) ENGINE=InnoDB;
CREATE INDEX idx_payments_bill ON payments(bill_id, status);

CREATE TABLE IF NOT EXISTS payment_events (
  id INT AUTO_INCREMENT PRIMARY KEY,
  event_id VARCHAR(120) NOT NULL UNIQUE,   -- idempotency key
  payment_id INT NULL,
  source VARCHAR(20) NOT NULL,
  event_type VARCHAR(60) NOT NULL,
  outcome VARCHAR(40) NULL,
  payload TEXT NULL,
  created_at DATETIME NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS notifications (
  id INT AUTO_INCREMENT PRIMARY KEY,
  audience ENUM('CUSTOMER','ADMIN','KITCHEN') NOT NULL,
  session_id INT NULL,
  type VARCHAR(40) NOT NULL,
  title VARCHAR(160) NOT NULL,
  message VARCHAR(500) NOT NULL,
  order_id INT NULL,
  is_read TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL
) ENGINE=InnoDB;
CREATE INDEX idx_notif_session ON notifications(audience, session_id, id);

CREATE TABLE IF NOT EXISTS notification_deliveries (
  id INT AUTO_INCREMENT PRIMARY KEY,
  notification_id INT NOT NULL,
  channel ENUM('SOCKET','WEBPUSH','SMS','WHATSAPP') NOT NULL,
  status VARCHAR(20) NOT NULL,
  provider_response VARCHAR(500) NULL,
  created_at DATETIME NOT NULL,
  FOREIGN KEY (notification_id) REFERENCES notifications(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS admin_activity_logs (
  id INT AUTO_INCREMENT PRIMARY KEY,
  actor_type VARCHAR(20) NOT NULL,
  actor_id INT NULL,
  actor_name VARCHAR(120) NULL,
  action VARCHAR(80) NOT NULL,
  entity VARCHAR(40) NULL,
  entity_id VARCHAR(40) NULL,
  details TEXT NULL,
  ip_address VARCHAR(64) NULL,
  created_at DATETIME NOT NULL
) ENGINE=InnoDB;
CREATE INDEX idx_logs_created ON admin_activity_logs(created_at);

CREATE TABLE IF NOT EXISTS contact_messages (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL,
  email VARCHAR(190) NOT NULL,
  subject VARCHAR(200) NULL,
  message TEXT NOT NULL,
  is_read TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL
) ENGINE=InnoDB;
