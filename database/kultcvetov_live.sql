-- =====================================================================
-- КУРСОВОЙ ПРОЕКТ ПО УЧЕБНОМУ ПРЕДМЕТУ
-- «БАЗЫ ДАННЫХ И СИСТЕМЫ УПРАВЛЕНИЯ БАЗАМИ ДАННЫХ»
-- Тема: Проектирование и реализация базы данных
--       «Интернет-магазин цветов «Культ цветов»»
-- СУБД: MySQL 8.0+ (кодировка UTF-8 / utf8mb4)
-- =====================================================================
-- Состав скрипта:
--   * 19 связанных таблиц в 3НФ и НФБК (BCNF)
--   * Ограничения: PRIMARY KEY, FOREIGN KEY (ON DELETE / ON UPDATE),
--     NOT NULL, UNIQUE, CHECK, DEFAULT
--   * Не менее 10 осмысленных записей в каждой таблице и 20–88 записей
--     в основных таблицах (всего более 430 записей)
--   * 11 представлений (VIEW) для витрины, аналитики и отчетов
--   * 6 триггеров (автопересчет заказов, остатков, бонусов, аудит)
--   * 3 хранимые процедуры и 2 пользовательские функции
--   * 2 роли пользователей СУБД с разграничением прав (GRANT)
--   * 15 запросов SELECT (WHERE, ORDER BY, JOIN, LEFT JOIN, GROUP BY,
--     HAVING, подзапросы, LIKE) и запросы INSERT, UPDATE, DELETE
-- =====================================================================

SET NAMES utf8mb4;
SET CHARACTER SET utf8mb4;

DROP DATABASE IF EXISTS kultcvetov_live;
CREATE DATABASE kultcvetov_live
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;
USE kultcvetov_live;

-- =====================================================================
-- 1. СОЗДАНИЕ ТАБЛИЦ БАЗЫ ДАННЫХ (19 ТАБЛИЦ)
-- =====================================================================

-- 1.1. Категории (поводы для букетов)
CREATE TABLE categories (
  category_id   INT AUTO_INCREMENT PRIMARY KEY,
  slug          VARCHAR(40)  NOT NULL UNIQUE,
  name          VARCHAR(100) NOT NULL UNIQUE,
  description   VARCHAR(300) NOT NULL DEFAULT '',
  sort_order    INT          NOT NULL DEFAULT 100,
  is_active     TINYINT(1)   NOT NULL DEFAULT 1,
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_categories_sort CHECK (sort_order >= 0),
  CONSTRAINT chk_categories_active CHECK (is_active IN (0, 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 1.2. Типы основных цветов
CREATE TABLE flower_types (
  flower_type_id INT AUTO_INCREMENT PRIMARY KEY,
  slug           VARCHAR(40)  NOT NULL UNIQUE,
  name           VARCHAR(100) NOT NULL UNIQUE,
  season         VARCHAR(80)  NOT NULL DEFAULT 'Круглый год',
  care_tip       VARCHAR(300) NOT NULL DEFAULT '',
  sort_order     INT          NOT NULL DEFAULT 100,
  CONSTRAINT chk_flower_types_sort CHECK (sort_order >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 1.3. Букеты (каталог товаров)
CREATE TABLE bouquets (
  bouquet_id       INT AUTO_INCREMENT PRIMARY KEY,
  slug             VARCHAR(80)   NOT NULL UNIQUE,
  name             VARCHAR(140)  NOT NULL,
  tagline          VARCHAR(240)  NOT NULL DEFAULT '',
  category_id      INT           NOT NULL,
  flower_type_id   INT           NOT NULL,
  price            DECIMAL(10,2) NOT NULL,
  old_price        DECIMAL(10,2) NULL,
  stems            INT           NOT NULL DEFAULT 15,
  size_label       VARCHAR(40)   NOT NULL DEFAULT '35×40 см',
  vase_life        VARCHAR(40)   NOT NULL DEFAULT '7–10 дней',

  aroma            VARCHAR(80)   NOT NULL DEFAULT 'Лёгкий',
  Badge            VARCHAR(40)   NULL,
  featured         TINYINT(1)    NOT NULL DEFAULT 0,
  popularity       INT           NOT NULL DEFAULT 80,
  stock_qty        INT           NOT NULL DEFAULT 15,
  image_url        VARCHAR(255)  NOT NULL DEFAULT 'assets/img/pastel-roses.jpg',
  image_alt        VARCHAR(255)  NOT NULL DEFAULT '',
  description      TEXT          NULL,

  care_text        TEXT          NULL,

  is_active        TINYINT(1)    NOT NULL DEFAULT 1,
  created_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_bouquets_category
    FOREIGN KEY (category_id) REFERENCES categories(category_id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_bouquets_flower_type
    FOREIGN KEY (flower_type_id) REFERENCES flower_types(flower_type_id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT chk_bouquets_price CHECK (price > 0),
  CONSTRAINT chk_bouquets_stems CHECK (stems > 0),
  CONSTRAINT chk_bouquets_stock CHECK (stock_qty >= 0),
  CONSTRAINT chk_bouquets_popularity CHECK (popularity BETWEEN 0 AND 100)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 1.4. Варианты размеров букета (S / M / L)
CREATE TABLE bouquet_sizes (
  bouquet_size_id INT AUTO_INCREMENT PRIMARY KEY,
  bouquet_id      INT           NOT NULL,
  size_code       CHAR(1)       NOT NULL,
  size_title      VARCHAR(40)   NOT NULL,
  diameter_cm     VARCHAR(30)   NOT NULL,
  price_mult      DECIMAL(4,2)  NOT NULL DEFAULT 1.00,
  stems_mult      DECIMAL(4,2)  NOT NULL DEFAULT 1.00,
  UNIQUE KEY uq_bouquet_size (bouquet_id, size_code),
  CONSTRAINT fk_bs_bouquet
    FOREIGN KEY (bouquet_id) REFERENCES bouquets(bouquet_id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT chk_bs_code CHECK (size_code IN ('S', 'M', 'L')),
  CONSTRAINT chk_bs_price_mult CHECK (price_mult > 0),
  CONSTRAINT chk_bs_stems_mult CHECK (stems_mult > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------------------------------------------------------------------------
-- 1.4а. Таблица: palette_colors (Справочник оттенков палитры букетов) — 3НФ, НФБК
-- ---------------------------------------------------------------------------
CREATE TABLE palette_colors (
  color_id         INT AUTO_INCREMENT PRIMARY KEY,
  color_name       VARCHAR(80)  CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL UNIQUE,
  color_hex        CHAR(7)      NOT NULL DEFAULT '#e9b7b6',
  CONSTRAINT chk_pc_hex CHECK (color_hex LIKE '#______')
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------------
-- 1.4б. Таблица: bouquet_palette (Связь М:М букетов и оттенков палитры) — 3НФ, НФБК
-- ---------------------------------------------------------------------------
CREATE TABLE bouquet_palette (
  bouquet_id       INT          NOT NULL,
  palette_order    TINYINT      NOT NULL DEFAULT 1,
  color_id         INT          NOT NULL,
  PRIMARY KEY (bouquet_id, palette_order),
  UNIQUE KEY uq_bouquet_palette_color (bouquet_id, color_id),
  CONSTRAINT fk_bp_bouquet
    FOREIGN KEY (bouquet_id) REFERENCES bouquets(bouquet_id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_bp_color
    FOREIGN KEY (color_id) REFERENCES palette_colors(color_id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT chk_bp_order CHECK (palette_order >= 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------------
-- 1.4в. Таблица: bouquet_components (Позиции цветочного состава букетов) — 3НФ, НФБК
-- ---------------------------------------------------------------------------
CREATE TABLE bouquet_components (
  component_id     INT AUTO_INCREMENT PRIMARY KEY,
  bouquet_id       INT          NOT NULL,
  component_order  TINYINT      NOT NULL DEFAULT 1,
  component_name   VARCHAR(140) NOT NULL,
  quantity_text    VARCHAR(60)  NOT NULL,
  note             VARCHAR(180) NOT NULL DEFAULT '',
  UNIQUE KEY uq_bouquet_component_order (bouquet_id, component_order),
  CONSTRAINT fk_bc_bouquet
    FOREIGN KEY (bouquet_id) REFERENCES bouquets(bouquet_id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT chk_bc_order CHECK (component_order >= 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------------
-- 1.4г. Таблица: bouquet_occasions (Дополнительные поводы букетов, связь М:М) — 3НФ, НФБК
-- ---------------------------------------------------------------------------
CREATE TABLE bouquet_occasions (
  bouquet_id       INT          NOT NULL,
  category_id      INT          NOT NULL,
  PRIMARY KEY (bouquet_id, category_id),
  CONSTRAINT fk_bo_bouquet
    FOREIGN KEY (bouquet_id) REFERENCES bouquets(bouquet_id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_bo_category
    FOREIGN KEY (category_id) REFERENCES categories(category_id)
    ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 1.5. Клиенты
CREATE TABLE clients (
  client_id     INT AUTO_INCREMENT PRIMARY KEY,
  full_name     VARCHAR(140)  NOT NULL,
  phone         VARCHAR(32)   NOT NULL UNIQUE,
  email         VARCHAR(140)  NULL,
  city          VARCHAR(80)   NOT NULL DEFAULT 'Минск',
  address       VARCHAR(255)  NULL,
  bonus_points  DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  discount_pct  DECIMAL(5,2)  NOT NULL DEFAULT 0.00,
  notes         VARCHAR(300)  NULL,
  login         VARCHAR(50)   NULL UNIQUE,
  password_hash VARCHAR(128)  NULL,
  is_active     TINYINT(1)    NOT NULL DEFAULT 1,
  last_login_at DATETIME      NULL,
  created_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_clients_bonus CHECK (bonus_points >= 0),
  CONSTRAINT chk_clients_discount CHECK (discount_pct BETWEEN 0 AND 50),
  CONSTRAINT chk_clients_active CHECK (is_active IN (0, 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 1.6. Зоны и тарифы доставки
CREATE TABLE delivery_zones (
  zone_id         INT AUTO_INCREMENT PRIMARY KEY,
  code            VARCHAR(30)   NOT NULL UNIQUE,
  name            VARCHAR(120)  NOT NULL,
  base_fee        DECIMAL(10,2) NOT NULL DEFAULT 15.00,
  free_from_total DECIMAL(10,2) NOT NULL DEFAULT 250.00,
  eta_text        VARCHAR(80)   NOT NULL DEFAULT '2–3 часа',
  CONSTRAINT chk_zones_fee CHECK (base_fee >= 0),
  CONSTRAINT chk_zones_free CHECK (free_from_total >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 1.7. Заказы
CREATE TABLE orders (
  order_id         INT AUTO_INCREMENT PRIMARY KEY,
  order_number     VARCHAR(32)   NOT NULL UNIQUE,
  client_id        INT           NOT NULL,
  zone_id          INT           NOT NULL DEFAULT 1,
  recipient_name   VARCHAR(140)  NULL,
  recipient_phone  VARCHAR(32)   NULL,
  delivery_method  ENUM('courier','pickup') NOT NULL DEFAULT 'courier',
  delivery_address VARCHAR(255)  NULL,
  delivery_date    DATE          NULL,
  delivery_slot    VARCHAR(40)   NULL,
  card_text        VARCHAR(500)  NULL,
  payment_method   ENUM('card','cash','erip') NOT NULL DEFAULT 'card',
  payment_status   ENUM('pending','paid','refunded') NOT NULL DEFAULT 'pending',
  is_anonymous     TINYINT(1)    NOT NULL DEFAULT 0,
  status           ENUM('new','confirmed','assembling','delivering','completed','cancelled')
                                 NOT NULL DEFAULT 'new',
  subtotal         DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  delivery_fee     DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  discount_amount  DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  total            DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  source           VARCHAR(30)   NOT NULL DEFAULT 'site',
  comment_internal VARCHAR(300)  NULL,
  created_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_orders_client
    FOREIGN KEY (client_id) REFERENCES clients(client_id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_orders_zone
    FOREIGN KEY (zone_id) REFERENCES delivery_zones(zone_id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT chk_orders_subtotal CHECK (subtotal >= 0),
  CONSTRAINT chk_orders_delivery_fee CHECK (delivery_fee >= 0),
  CONSTRAINT chk_orders_total CHECK (total >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 1.8. Позиции заказа (промежуточная таблица связи М:М между orders и bouquets)
CREATE TABLE order_items (
  order_item_id  INT AUTO_INCREMENT PRIMARY KEY,
  order_id       INT           NOT NULL,
  bouquet_id     INT           NOT NULL,
  size_code      CHAR(1)       NOT NULL DEFAULT 'M',
  bouquet_title  VARCHAR(140)  NOT NULL,
  unit_price     DECIMAL(10,2) NOT NULL,
  qty            INT           NOT NULL DEFAULT 1,
  line_total     DECIMAL(10,2) NOT NULL,
  CONSTRAINT fk_oi_order
    FOREIGN KEY (order_id) REFERENCES orders(order_id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_oi_bouquet
    FOREIGN KEY (bouquet_id) REFERENCES bouquets(bouquet_id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT chk_oi_size CHECK (size_code IN ('S', 'M', 'L')),
  CONSTRAINT chk_oi_price CHECK (unit_price >= 0),
  CONSTRAINT chk_oi_qty CHECK (qty > 0),
  CONSTRAINT chk_oi_total CHECK (line_total >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 1.9. История изменения статусов заказов
CREATE TABLE order_status_history (
  history_id  INT AUTO_INCREMENT PRIMARY KEY,
  order_id    INT          NOT NULL,
  old_status  VARCHAR(30)  NULL,
  new_status  VARCHAR(30)  NOT NULL,
  changed_by  VARCHAR(80)  NOT NULL DEFAULT 'system',
  note        VARCHAR(255) NULL,
  changed_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_osh_order
    FOREIGN KEY (order_id) REFERENCES orders(order_id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 1.10. Отзывы покупателей
CREATE TABLE reviews (
  review_id    INT AUTO_INCREMENT PRIMARY KEY,
  client_id    INT          NULL,
  bouquet_id   INT          NULL,
  author_name  VARCHAR(120) NOT NULL,
  rating       TINYINT      NOT NULL DEFAULT 5,
  comment_text TEXT         NOT NULL,
  is_published TINYINT(1)   NOT NULL DEFAULT 1,
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_rev_client
    FOREIGN KEY (client_id) REFERENCES clients(client_id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_rev_bouquet
    FOREIGN KEY (bouquet_id) REFERENCES bouquets(bouquet_id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_reviews_rating CHECK (rating BETWEEN 1 AND 5),
  CONSTRAINT chk_reviews_pub CHECK (is_published IN (0, 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 1.11. События корзин посетителей в реальном времени
CREATE TABLE cart_events (
  event_id      BIGINT AUTO_INCREMENT PRIMARY KEY,
  session_id    VARCHAR(64)   NOT NULL,
  event_type    ENUM('add','update','remove','clear','open_checkout','Quick_order')
                              NOT NULL DEFAULT 'add',
  bouquet_id    INT           NULL,
  bouquet_title VARCHAR(140)  NULL,
  size_code     CHAR(1)       NULL,
  qty           INT           NOT NULL DEFAULT 1,
  unit_price    DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  cart_total    DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  cart_count    INT           NOT NULL DEFAULT 0,
  client_hint   VARCHAR(140)  NULL,
  created_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_cart_session (session_id, created_at),
  CONSTRAINT fk_ce_bouquet
    FOREIGN KEY (bouquet_id) REFERENCES bouquets(bouquet_id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_ce_total CHECK (cart_total >= 0),
  CONSTRAINT chk_ce_count CHECK (cart_count >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 1.12. Сотрудники и пользователи панели управления (администраторы и менеджеры)
CREATE TABLE admin_users (
  user_id       INT AUTO_INCREMENT PRIMARY KEY,
  username      VARCHAR(60)  NOT NULL UNIQUE,
  password_hash VARCHAR(128) NOT NULL,
  full_name     VARCHAR(140) NOT NULL,
  role          ENUM('admin','manager') NOT NULL DEFAULT 'manager',
  is_active     TINYINT(1)   NOT NULL DEFAULT 1,
  last_login_at DATETIME     NULL,
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_admin_users_active CHECK (is_active IN (0, 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 1.13. Настройки магазина
CREATE TABLE settings (
  setting_key   VARCHAR(64)  PRIMARY KEY,
  setting_value VARCHAR(500) NOT NULL,
  title         VARCHAR(140) NOT NULL,
  updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 1.14. Журнал действий администратора и менеджеров
CREATE TABLE admin_actions (
  action_id   BIGINT AUTO_INCREMENT PRIMARY KEY,
  username    VARCHAR(60)  NOT NULL,
  role        VARCHAR(30)  NOT NULL,
  action_type VARCHAR(60)  NOT NULL,
  entity_name VARCHAR(60)  NOT NULL,
  entity_id   VARCHAR(60)  NULL,
  details     VARCHAR(500) NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 1.15. Серверный учёт неудачных попыток входа и блокировки (КД)
CREATE TABLE login_attempts (
  attempt_id     INT AUTO_INCREMENT PRIMARY KEY,
  username       VARCHAR(60) NOT NULL,
  role           VARCHAR(20) NOT NULL,
  failed_count   INT         NOT NULL DEFAULT 0,
  last_failed_at DATETIME    NULL,
  locked_until   DATETIME    NULL,
  updated_at     DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_login_attempt (username, role),
  CONSTRAINT chk_login_attempts_count CHECK (failed_count >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- =====================================================================
-- 2. ТРИГГЕРЫ (6 ТРИГГЕРОВ ДЛЯ АВТОМАТИЧЕСКОГО ОБНОВЛЕНИЯ ДАННЫХ)
-- =====================================================================

DELIMITER $$

-- 2.1. После добавления позиции заказа: пересчет заказа, списание остатка, начисление бонусов
CREATE TRIGGER trg_order_items_ai
AFTER INSERT ON order_items
FOR EACH ROW
BEGIN
  DECLARE v_sub DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_del DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_disc DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_zone INT DEFAULT 1;
  DECLARE v_method VARCHAR(20) DEFAULT 'courier';
  DECLARE v_base DECIMAL(10,2) DEFAULT 15.00;
  DECLARE v_free DECIMAL(10,2) DEFAULT 250.00;
  DECLARE v_client INT;

  SELECT COALESCE(SUM(line_total), 0.00) INTO v_sub
  FROM order_items WHERE order_id = NEW.order_id;

  SELECT zone_id, delivery_method, discount_amount, client_id
    INTO v_zone, v_method, v_disc, v_client
  FROM orders WHERE order_id = NEW.order_id;

  SELECT base_fee, free_from_total INTO v_base, v_free
  FROM delivery_zones WHERE zone_id = v_zone;

  IF v_method = 'pickup' OR v_sub >= v_free OR v_sub = 0 THEN
    SET v_del = 0.00;
  ELSE
    SET v_del = v_base;
  END IF;

  UPDATE orders
     SET subtotal     = v_sub,
         delivery_fee = v_del,
         total        = GREATEST(0.00, v_sub - v_disc) + v_del
   WHERE order_id = NEW.order_id;

  UPDATE bouquets
     SET stock_qty  = GREATEST(0, stock_qty - NEW.qty),
         popularity = LEAST(100, popularity + 1)
   WHERE bouquet_id = NEW.bouquet_id;

  IF v_client IS NOT NULL THEN
    UPDATE clients
       SET bonus_points = ROUND(bonus_points + (NEW.line_total * 0.05), 2)
     WHERE client_id = v_client;
  END IF;
END$$

-- 2.2. После обновления позиции заказа: пересчет итоговой суммы заказа,
--      корректировка остатка букета и бонусов клиента
CREATE TRIGGER trg_order_items_au
AFTER UPDATE ON order_items
FOR EACH ROW
BEGIN
  DECLARE v_sub DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_del DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_disc DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_zone INT DEFAULT 1;
  DECLARE v_method VARCHAR(20) DEFAULT 'courier';
  DECLARE v_base DECIMAL(10,2) DEFAULT 15.00;
  DECLARE v_free DECIMAL(10,2) DEFAULT 250.00;
  DECLARE v_client_old INT;
  DECLARE v_client_new INT;

  SELECT COALESCE(SUM(line_total), 0.00) INTO v_sub
  FROM order_items WHERE order_id = NEW.order_id;

  SELECT zone_id, delivery_method, discount_amount
    INTO v_zone, v_method, v_disc
  FROM orders WHERE order_id = NEW.order_id;

  SELECT base_fee, free_from_total INTO v_base, v_free
  FROM delivery_zones WHERE zone_id = v_zone;

  IF v_method = 'pickup' OR v_sub >= v_free OR v_sub = 0 THEN
    SET v_del = 0.00;
  ELSE
    SET v_del = v_base;
  END IF;

  UPDATE orders
     SET subtotal     = v_sub,
         delivery_fee = v_del,
         total        = GREATEST(0.00, v_sub - v_disc) + v_del
   WHERE order_id = NEW.order_id;

  -- остаток: возвращаем прежнее количество и списываем новое
  UPDATE bouquets
     SET stock_qty = stock_qty + OLD.qty
   WHERE bouquet_id = OLD.bouquet_id;

  UPDATE bouquets
     SET stock_qty = GREATEST(0, stock_qty - NEW.qty)
   WHERE bouquet_id = NEW.bouquet_id;

  -- бонусы: снимаем начисление по прежней сумме и начисляем по новой
  SELECT client_id INTO v_client_old FROM orders WHERE order_id = OLD.order_id;
  SELECT client_id INTO v_client_new FROM orders WHERE order_id = NEW.order_id;

  IF v_client_old IS NOT NULL THEN
    UPDATE clients
       SET bonus_points = GREATEST(0.00, ROUND(bonus_points - (OLD.line_total * 0.05), 2))
     WHERE client_id = v_client_old;
  END IF;

  IF v_client_new IS NOT NULL THEN
    UPDATE clients
       SET bonus_points = ROUND(bonus_points + (NEW.line_total * 0.05), 2)
     WHERE client_id = v_client_new;
  END IF;
END$$

-- 2.3. После удаления позиции заказа: пересчет суммы, возврат букета на склад
--      и списание начисленных за позицию бонусов
CREATE TRIGGER trg_order_items_ad
AFTER DELETE ON order_items
FOR EACH ROW
BEGIN
  DECLARE v_sub DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_del DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_disc DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_zone INT DEFAULT 1;
  DECLARE v_method VARCHAR(20) DEFAULT 'courier';
  DECLARE v_base DECIMAL(10,2) DEFAULT 15.00;
  DECLARE v_free DECIMAL(10,2) DEFAULT 250.00;
  DECLARE v_client INT;

  SELECT COALESCE(SUM(line_total), 0.00) INTO v_sub
  FROM order_items WHERE order_id = OLD.order_id;

  SELECT zone_id, delivery_method, discount_amount, client_id
    INTO v_zone, v_method, v_disc, v_client
  FROM orders WHERE order_id = OLD.order_id;

  IF v_zone IS NOT NULL THEN
    SELECT base_fee, free_from_total INTO v_base, v_free
    FROM delivery_zones WHERE zone_id = v_zone;

    IF v_method = 'pickup' OR v_sub >= v_free OR v_sub = 0 THEN
      SET v_del = 0.00;
    ELSE
      SET v_del = v_base;
    END IF;

    UPDATE orders
       SET subtotal     = v_sub,
           delivery_fee = v_del,
           total        = GREATEST(0.00, v_sub - v_disc) + v_del
     WHERE order_id = OLD.order_id;
  END IF;

  UPDATE bouquets
     SET stock_qty = stock_qty + OLD.qty
   WHERE bouquet_id = OLD.bouquet_id;

  IF v_client IS NOT NULL THEN
    UPDATE clients
       SET bonus_points = GREATEST(0.00, ROUND(bonus_points - (OLD.line_total * 0.05), 2))
     WHERE client_id = v_client;
  END IF;
END$$

-- 2.4. Автоматическая запись в историю при смене статуса заказа
CREATE TRIGGER trg_orders_status_au
AFTER UPDATE ON orders
FOR EACH ROW
BEGIN
  IF OLD.status <> NEW.status THEN
    INSERT INTO order_status_history (order_id, old_status, new_status, changed_by, note)
    VALUES (NEW.order_id, OLD.status, NEW.status, 'trigger',
            CONCAT('Статус изменён с «', OLD.status, '» на «', NEW.status, '»'));
  END IF;
END$$

-- 2.5. Валидация цены и остатка перед обновлением букета
CREATE TRIGGER trg_bouquets_bu
BEFORE UPDATE ON bouquets
FOR EACH ROW
BEGIN
  IF NEW.stock_qty < 0 THEN
    SET NEW.stock_qty = 0;
  END IF;
  IF NEW.price <= 0 THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'Цена букета должна быть больше нуля';
  END IF;
END$$

-- 2.6. Нормализация рейтинга отзыва (1..5) перед вставкой
CREATE TRIGGER trg_reviews_bi
BEFORE INSERT ON reviews
FOR EACH ROW
BEGIN
  IF NEW.rating < 1 THEN SET NEW.rating = 1; END IF;
  IF NEW.rating > 5 THEN SET NEW.rating = 5; END IF;
END$$

DELIMITER ;

-- =====================================================================
-- 3. ЗАПОЛНЕНИЕ ТАБЛИЦ ДАННЫМИ (>= 10 ЗАПИСЕЙ В КАЖДОЙ, >= 20 В ОСНОВНЫХ)
-- =====================================================================

-- 3.1. Категории (10 записей)
INSERT INTO categories (category_id, slug, name, description, sort_order, is_active) VALUES
(1,  'love',          'Романтика',              'Нежные и чувственные букеты для признаний и свиданий', 10, 1),
(2,  'birthday',      'День рождения',          'Яркие и праздничные композиции для именинников',       20, 1),
(3,  'wedding',       'Свадьба',                'Свадебные букеты невесты и оформление торжеств',       30, 1),
(4,  'thanks',        'Благодарность',          'Тёплые букеты в знак признательности близким и коллегам', 40, 1),
(5,  'just',          'Без повода',             'Авторские букеты для уютного дома и хорошего настроения', 50, 1),
(6,  'anniversary',   'Юбилей',                 'Торжественные пышные композиции для важных семейных дат', 60, 1),
(7,  'newborn',       'Выписка из роддома',     'Воздушные пастельные букеты без резкого аромата',      70, 1),
(8,  'corporate',     'Корпоративный подарок',  'Сдержанные стильные композиции для партнёров и коллег', 80, 1),
(9,  'housewarming',  'Новоселье',              'Интерьерные букеты и сухоцветы для нового дома',       90, 1),
(10, 'date',          'Первое свидание',        'Компактные и лёгкие букеты для прогулки по городу',   100, 1);

-- 3.2. Типы основных цветов (10 записей)
INSERT INTO flower_types (flower_type_id, slug, name, season, care_tip, sort_order) VALUES
(1,  'peony',          'Пионы',                   'Май – Июль',        'Прохладная вода, подрезать стебли под углом 45° каждые 2 дня', 10),
(2,  'rose',           'Розы',                    'Круглый год',       'Удалять нижние листья, менять воду ежедневно',                  20),
(3,  'tulip',          'Тюльпаны',                'Январь – Май',      'Очень холодная вода, прямой срез, беречь от солнца',            30),
(4,  'field',          'Полевые и сезонные',      'Апрель – Октябрь',  'Свежая вода каждые сутки, прохладное место без сквозняков',     40),
(5,  'dried',          'Сухоцветы',               'Круглый год',       'Не ставить в воду, беречь от влажности и прямого солнца',       50),
(6,  'hydrangea',      'Гортензии',               'Март – Ноябрь',     'Много прохладной воды и ежедневное опрыскивание лепестков',     60),
(7,  'eustoma',        'Эустомы и ранункулюсы',   'Круглый год',       'Чистая ваза, удаление увядших бутонов для раскрытия новых',    70),
(8,  'orchid',         'Орхидеи и каллы',         'Круглый год',       'Умеренный уровень воды, комнатная температура без сквозняка',   80),
(9,  'chrysanthemum',  'Хризантемы и георгины',   'Август – Декабрь',  'Подрезать стебли и промывать вазу каждые два дня',              90),
(10, 'mixed',          'Авторские миксы',         'Круглый год',       'Использовать подкормку Chrysal и менять воду раз в 2 дня',     100);

-- 3.3. Зоны доставки (10 записей)
INSERT INTO delivery_zones (zone_id, code, name, base_fee, free_from_total, eta_text) VALUES
(1,  'minsk_center',   'Минск — Центр',                     15.00, 250.00, '1.5–2 часа'),
(2,  'minsk_mkad',     'Минск — в пределах МКАД',           15.00, 250.00, '2–4 часа'),
(3,  'minsk_region',   'Минская область (до 15 км)',        25.00, 350.00, '3–5 часов'),
(4,  'borovlyany',     'Боровляны и Лесной',                20.00, 300.00, '2–3.5 часа'),
(5,  'zhdanovichi',    'Ждановичи и Ратомка',               22.00, 300.00, '2.5–4 часа'),
(6,  'kolodischi',     'Колодищи и Озерище',                22.00, 300.00, '2.5–4 часа'),
(7,  'senitsa',        'Сеница и Прилуки',                  20.00, 290.00, '2–3.5 часа'),
(8,  'zaslavl',        'Заславль и Фаниполь',               30.00, 380.00, '3–5 часов'),
(9,  'express_minsk',  'Срочная доставка по Минску (1 час)', 30.00, 450.00, '60–90 минут'),
(10, 'pickup',         'Самовывоз (ул. Зыбицкая, 12)',       0.00,   0.00, 'К выбранному времени');

-- 3.4. Букеты — основная таблица (20 записей)
INSERT INTO bouquets (
  bouquet_id, slug, name, tagline, category_id, flower_type_id,
  price, old_price, stems, size_label, vase_life, aroma,
  badge, featured, popularity, stock_qty, image_url, image_alt,
  description, care_text, is_active
) VALUES
(1, 'pudrovy-rassvet', 'Пудровый рассвет', 'Пионовидные розы, эустома и серебристый эвкалипт', 1, 2, 169.00, NULL, 21, '35×40 см', '8–10 дней', 'Тонкий, розовый', 'Хит', 1, 98, 18, 'assets/img/pastel-roses.jpg', 'Букет из пудрово-розовых роз и эустомы', 'Нежный, словно утренний свет в спальне. Пышные пионовидные розы раскрываются постепенно в окружении воздушной эустомы.', 'Подрежьте стебли под углом 45°, поставьте в прохладную воду.', 1),
(2, 'piony-v-oblakah', 'Пионы в облаках', 'Семь крупных розовых пионов Сара Бернар', 1, 1, 249.00, 279.00, 15, '40×45 см', '7–9 дней', 'Насыщенный, сладкий', 'Сезон', 1, 96, 14, 'assets/img/peonies.jpg', 'Букет из розовых пионов в светлой упаковке', 'Пионы сорта «Сара Бернар» приходят к нам полураскрытыми и за пару дней превращаются в огромные шелковые облака.', 'Пионы любят прохладу и много чистой воды.', 1),
(3, 'utro-v-sadu', 'Утро в саду', 'Белые и кремовые пионы с веточками эвкалипта', 3, 1, 229.00, NULL, 17, '38×42 см', '8–10 дней', 'Свежий, медовый', NULL, 0, 88, 12, 'assets/img/white-bouquet.jpg', 'Белый букет из пионов и роз в руках', 'Чистый и светлый букет, в котором нет ничего лишнего: фарфоровые лепестки белых пионов и прохладная зелень.', 'Обновляйте срез каждые два дня.', 1),
(4, 'solnechny- veter', 'Солнечный ветер', 'Подсолнухи, ромашки и полевые травы', 2, 4, 149.00, NULL, 19, '36×40 см', '9–12 дней', 'Луговой, тёплый', NULL, 1, 91, 16, 'assets/img/sunflower.jpg', 'Букет с подсолнухом и полевыми цветами', 'Букет-улыбка. Крупные солнечные подсолнухи в компании садовой матрикарии и колосков пшеницы.', 'Меняйте воду каждый день — подсолнухи пьют много.', 1),
(5, 'golubaya-gortenziya', 'Голубая лагуна', 'Объёмная гортензия небесного оттенка и белая фрезия', 2, 6, 199.00, NULL, 13, '38×42 см', '7–9 дней', 'Свежий, цитрусово-цветочный', 'Выбор флориста', 1, 94, 11, 'assets/img/hydrangea.jpg', 'Букет из голубой гортензии в стеклянной вазе', 'Три пышные шапки голландской гортензии создают объём целого облака, а белая фрезия добавляет тонкий весенний аромат.', 'Гортензия обожает воду: наливайте полную вазу и опрыскивайте лепестки.', 1),
(6, 'vesenniy-vals', 'Весенний вальс', 'Хрустящие тюльпаны двух оттенков — алые и молочные', 4, 3, 139.00, 159.00, 25, '32×38 см', '6–8 дней', 'Свежий, весенний', NULL, 0, 85, 22, 'assets/img/tulips-red-white.jpg', 'Букет из красных и белых тюльпанов', 'Двадцать пять плотных голландских тюльпанов, которые хрустят в руках и продолжают расти в вазе.', 'Тюльпанам нужна очень холодная вода (можно добавить пару кубиков льда) и прямой срез.', 1),
(7, 'suhocvet-osen', 'Шёпот трав', 'Долговечная композиция из лагуруса, хлопка и сухоцветов', 5, 5, 179.00, NULL, 35, '34×45 см', 'до 12 месяцев', 'Тёплый, травяной', 'До 1 года', 0, 83, 15, 'assets/img/dry-flowers.jpg', 'Интерьерный букет из сухоцветов', 'Интерьерный букет, который не требует воды и сохраняет форму целый год.', 'Не ставьте в воду! Берегите от прямого солнца и высокой влажности.', 1),
(8, 'korolevskiy-sad', 'Королевский сад', 'Большой авторский букет из садовых роз, пионов и клематиса', 1, 2, 319.00, NULL, 29, '48×50 см', '8–10 дней', 'Глубокий, садовый', 'Премиум', 1, 97, 9, 'assets/img/luxury-bouquet.jpg', 'Большой авторский букет из садовых роз и пионов', 'Флагманская работа нашей мастерской для самых важных моментов. Английские розы Дэвида Остина, пионы и вьющийся клематис.', 'Используйте широкую вазу и меняйте воду ежедневно.', 1),
(9, 'nevesta-avrora', 'Аврора', 'Свадебный букет из белых ранункулюсов, роз и фрезии', 3, 7, 259.00, NULL, 23, '30×34 см', '8–10 дней', 'Нежный, фрезиевый', 'Свадьба', 0, 86, 10, 'assets/img/bridal.jpg', 'Свадебный букет невесты с шёлковыми лентами', 'Собран на собственных стеблях и перевязан длинными лентами из натурального шёлка ручного окрашивания.', 'В комплекте — аквабокс для перевозки и бутоньерка для жениха.', 1),
(10, 'dikaya-myata', 'Дикая мята', 'Полевой букет с ромашками, васильками и душистой зеленью', 5, 4, 159.00, NULL, 27, '36×42 см', '8–11 дней', 'Мятно-луговой', NULL, 0, 84, 19, 'assets/img/wildflower.jpg', 'Полевой букет с ромашками в стеклянной вазе', 'Будто вы только что вернулись с прогулки по июльскому лугу.', 'Поставьте в прохладное место вдали от фруктов.', 1),
(11, 'persikovy-satin', 'Персиковый сатин', 'Кустовые розы тёплого абрикосового оттенка и гвоздика Шабо', 2, 2, 189.00, 209.00, 21, '36×40 см', '9–12 дней', 'Лёгкий, пряно-розовый', NULL, 0, 89, 17, 'assets/img/sweet-bouquet.jpg', 'Персиково-розовый букет на светлом фоне', 'Тёплый, обволакивающий оттенок спелого персика и карамельной диантус-гвоздики.', 'Диантус и кустовая роза стоят до 12 дней при смене воды раз в два дня.', 1),
(12, 'tihiy-vecher', 'Тихий вечер', 'Камерный букет из тюльпанов, ранункулюсов и веток вишни', 5, 3, 165.00, NULL, 17, '33×38 см', '7–9 дней', 'Тонкий, весенний', 'Новинка', 1, 90, 14, 'assets/img/spring-flowers.jpg', 'Весенний букет из тюльпанов и цветущих веток', 'Акварельная композиция для тех, кто ценит полутона: махровые пионовидные тюльпаны и цветущие ветки.', 'Поставьте букет в прохладную воду.', 1),
(13, 'lavandovy-tuman', 'Лавандовый туман', 'Сиреневые розы Memory Lane, маттиола и эвкалипт', 1, 10, 195.00, NULL, 19, '36×42 см', '8–10 дней', 'Душистая маттиола', 'Ароматный', 0, 87, 13, 'assets/img/purple-bouquet.jpg', 'Сиренево-лавандовый букет из роз и маттиолы', 'Бархатные лепестки сиреневых роз в сочетании с вечерним ароматом маттиолы и серебристой листвой эвкалипта.', 'Подрезайте стебли маттиолы каждые два дня и промывайте вазу.', 1),
(14, 'alye-parusa', 'Алые паруса', 'Охапка из 29 бархатных красных тюльпанов премиум-класса', 1, 3, 175.00, 195.00, 29, '35×40 см', '7–8 дней', 'Свежий весенний', NULL, 0, 86, 20, 'assets/img/red-tulips.jpg', 'Букет из ярко-красных тюльпанов', 'Яркий монобукет из отборных голландских тюльпанов насыщенного рубинового оттенка в матовой дизайнерской бумаге.', 'Наливайте в вазу только холодную воду на 7–10 см.', 1),
(15, 'solnechnaya-mimosa', 'Золотой полдень', 'Жёлтые тюльпаны, нарциссы и веточки мимозы', 2, 3, 145.00, NULL, 23, '34×38 см', '6–8 дней', 'Медовая мимоза', NULL, 0, 82, 18, 'assets/img/yellow-tulips.jpg', 'Солнечный букет из жёлтых тюльпанов', 'Солнечный весенний букет, мгновенно наполняющий комнату светом и тёплым медовым ароматом мимозы.', 'Держите вдали от батарей и прямых солнечных лучей.', 1),
(16, ' rozovy-barhat', 'Розовый бархат', 'Монобукет из 19 розовых эквадорских роз Pink Floyd', 6, 2, 215.00, NULL, 19, '38×45 см', '9–12 дней', 'Яркий розовый', 'Стойкий', 0, 92, 16, 'assets/img/pink-roses.jpg', 'Пышный букет из ярко-розовых роз', 'Эквадорские розы сорта Pink Floyd знамениты огромным бокалом, плотным лепестком и исключительной стойкостью.', 'Удаляйте листья, попадающие в воду, и обновляйте срез на 1 см.', 1),
(17, ' mandarini-v-sadu', 'Мандариновый закат', 'Оранжевые розы, ранункулюсы и гиперикум', 8, 2, 185.00, NULL, 19, '36×40 см', '8–11 дней', 'Пряный, тёплый', NULL, 0, 81, 14, 'assets/img/orange-roses.jpg', 'Букет из кораллово-оранжевых роз', 'Энергичный и согревающий букет в янтарно-коралловой гамме — отличный выбор для поздравления коллег и друзей.', 'Меняйте воду раз в два дня и подрезайте стебли.', 1),
(18, 'nezhnost-oblakov', 'Нежность утра', 'Кремово-персиковые розы и эустома для молодой мамы', 7, 7, 179.00, NULL, 17, '35×38 см', '8–10 дней', 'Без резкого запаха', 'Гипоаллергенно', 0, 88, 15, 'assets/img/peach-rose.jpg', 'Нежный персиково-кремовый букет', 'Специально подобранный состав без пыльцы и сильного запаха — идеально подходит для выписки из роддома.', 'Доставляется в аквабоксе, чтобы букет не требовал вазы в первые сутки.', 1),
(19, 'yarkiy-karnaval', 'Ботанический этюд', 'Авторский микс из гортензии, георгинов и сезонных цветов', 6, 9, 239.00, 259.00, 21, '42×45 см', '8–10 дней', 'Свежий садовый', 'Авторский', 0, 90, 11, 'assets/img/colorful-arrangement.jpg', 'Фактурный авторский букет в сложной палитре', 'Сложная живописная композиция с асимметричным силуэтом: садовые георгины, гортензия и фактурная зелень.', 'Наливайте прохладную воду на две трети высоты вазы.', 1),
(20, 'vintazhnaya-gortenziya', 'Винтажный гербарий', 'Стабилизированная гортензия и сухоцветы в керамике', 9, 5, 189.00, NULL, 25, '32×38 см', 'до 12 месяцев', 'Лёгкий лавандовый', 'Интерьер', 0, 84, 12, 'assets/img/dry-hydrangea.jpg', 'Композиция из сухой гортензии для интерьера', 'Стильная интерьерная композиция из стабилизированной гортензии и сухоцветов — прекрасный подарок на новоселье.', 'Не поливать; раз в месяц можно обдувать холодным воздухом фена.', 1);

-- 3.4а. Нормализованный состав, палитра и дополнительные поводы букетов (68 + 45 + 53 + 39 записей)
INSERT INTO bouquet_components (bouquet_id, component_order, component_name, quantity_text, note) VALUES
  ('1', '1', 'Роза пионовидная Kahala', '7 шт.', 'Эквадор, 50 см'),
  ('1', '2', 'Роза кустовая кремовая', '5 веток', 'до 25 бутонов'),
  ('1', '3', 'Эустома махровая белая', '5 шт.', 'Голландия'),
  ('1', '4', 'Эвкалипт Цинерея', '4 ветки', 'свежий аромат'),
  ('2', '1', 'Пион Sarah Bernhardt', '7 шт.', 'бутон 14–16 см'),
  ('2', '2', 'Астильба розовая', '4 ветки', 'кружевная фактура'),
  ('2', '3', 'Писташ (фисташка)', '4 ветки', 'изумрудная зелень'),
  ('3', '1', 'Пион Duchesse de Nemours', '5 шт.', 'молочно-белый'),
  ('3', '2', 'Роза белая Mondial', '5 шт.', 'крупный бутон'),
  ('3', '3', 'Вероника белая', '4 шт.', 'вертикальный акцент'),
  ('3', '4', 'Эвкалипт Популус', '3 ветки', 'матовый лист'),
  ('4', '1', 'Подсолнух декоративный', '3 шт.', 'тёмная серединка'),
  ('4', '2', 'Матрикария (ромашка)', '7 веток', 'садовая'),
  ('4', '3', 'Солидаго золотистый', '4 ветки', 'пушистые соцветия'),
  ('4', '4', 'Пшеница сухая', '5 колосков', 'фактурный акцент'),
  ('5', '1', 'Гортензия голубая премиум', '3 шт.', 'шапка 22 см'),
  ('5', '2', 'Фрезия белая', '6 шт.', 'тонкий аромат'),
  ('5', '3', 'Озотамнус белый', '4 ветки', 'мелкие бутоны'),
  ('6', '1', 'Тюльпан белый Antarctica', '13 шт.', 'Голландия, 40 см'),
  ('6', '2', 'Тюльпан красный Strong Love', '12 шт.', 'плотный бутон'),
  ('7', '1', 'Лагурус (зайцехвост)', '15 шт.', 'натуральный и карамель'),
  ('7', '2', 'Коробочки хлопка', '5 шт.', 'крупные'),
  ('7', '3', 'Фаларис и овёс', '10 шт.', 'золотистый оттенок'),
  ('7', '4', 'Банксия сухая', '1 шт.', 'центральный акцент'),
  ('7', '5', 'Статица и гипсофила', '4 ветки', 'объём'),
  ('8', '1', 'Роза David Austin Juliet', '7 шт.', 'персиковый градиент'),
  ('8', '2', 'Пион Coral Charm', '5 шт.', 'меняет оттенок'),
  ('8', '3', 'Клематис сиреневый', '5 шт.', 'живая линия'),
  ('8', '4', 'Ранункулюс Клуни', '6 шт.', 'многослойный бутон'),
  ('8', '5', 'Эвкалипт и малина', '6 веток', 'садовая зелень'),
  ('9', '1', 'Ранункулюс белый Hanoi', '7 шт.', 'кружевной бутон'),
  ('9', '2', 'Роза Playa Blanca', '7 шт.', 'сливочный оттенок'),
  ('9', '3', 'Фрезия белая', '5 шт.', 'аромат'),
  ('9', '4', 'Рускус итальянский', '4 ветки', 'тонкая линия'),
  ('10', '1', 'Танацетум (луговая ромашка)', '9 веток', 'воздушное облако'),
  ('10', '2', 'Скабиоза лавандовая', '6 шт.', 'живой изгиб'),
  ('10', '3', 'Вероника синяя', '6 шт.', 'тонкие колоски'),
  ('10', '4', 'Мята и эвкалипт', '6 веток', 'свежий аромат'),
  ('11', '1', 'Роза кустовая Juliet Spray', '7 веток', 'до 30 бутонов'),
  ('11', '2', 'Диантус карамельный', '7 шт.', 'кружевной лепесток'),
  ('11', '3', 'Лизиантус кремовый', '4 ветки', 'нежные колокольчики'),
  ('11', '4', 'Эвкалипт Бэби Блю', '3 ветки', 'серебристый лист'),
  ('12', '1', 'Тюльпан пионовидный La Belle Epoque', '9 шт.', 'кофейно-розовый'),
  ('12', '2', 'Ранункулюс кремовый', '5 шт.', 'шёлковый бутон'),
  ('12', '3', 'Ветки вишни цветущие', '3 ветки', 'весенняя графика'),
  ('13', '1', 'Роза Memory Lane', '9 шт.', 'пепельно-сиреневая'),
  ('13', '2', 'Маттиола лавандовая', '6 шт.', 'вечерний аромат'),
  ('13', '3', 'Эвкалипт Парвифолия', '4 ветки', 'ажурная зелень'),
  ('14', '1', 'Тюльпан Red Impression', '25 шт.', 'крупный бокал 6 см'),
  ('14', '2', 'Салал зелёный', '4 ветки', 'глянцевый лист'),
  ('15', '1', 'Тюльпан Yellow Flight', '17 шт.', 'солнечно-жёлтый'),
  ('15', '2', 'Мимоза серебристая', '3 ветки', 'пушистые соцветия'),
  ('15', '3', 'Писташ', '3 ветки', 'свежая зелень'),
  ('16', '1', 'Роза Pink Floyd Эквадор', '15 шт.', 'высота 60 см'),
  ('16', '2', 'Эвкалипт Популус', '4 ветки', 'благородная зелень'),
  ('17', '1', 'Роза Free Spirit', '9 шт.', 'ажурный край лепестка'),
  ('17', '2', 'Гиперикум коралловый', '5 веток', 'ягодный акцент'),
  ('17', '3', 'Альстромерия оранжевая', '5 шт.', 'стойкость до 14 дней'),
  ('18', '1', 'Эустома махровая шампань', '7 веток', 'воздушные бутоны'),
  ('18', '2', 'Роза персиковая Miss Piggy', '7 шт.', 'нежный градиент'),
  ('18', '3', 'Рускус', '3 ветки', 'стойкая зелень'),
  ('19', '1', 'Георгин Cafe au Lait', '5 шт.', 'кремово-розовый'),
  ('19', '2', 'Гортензия фисташковая', '2 шт.', 'объёмная основа'),
  ('19', '3', 'Хризантема одноголовая', '5 шт.', 'стойкий акцент'),
  ('19', '4', 'Скабиоза и эвкалипт', '9 шт.', 'динамика линий'),
  ('20', '1', 'Гортензия стабилизированная', '3 ветки', 'винтажный оттенок'),
  ('20', '2', 'Лаванда крымская', '7 веток', 'натуральный аромат'),
  ('20', '3', 'Фаларис и лагурус', '15 шт.', 'мягкая фактура');

INSERT INTO palette_colors (color_id, color_name, color_hex) VALUES
  ('1', 'Пудрово-розовая', '#e9b7b6'),
  ('2', 'кремовая', '#f3e7d8'),
  ('3', 'шалфейная', '#9aab8c'),
  ('4', 'Нежно-розовая', '#e8a1b5'),
  ('5', 'жемчужная', '#e8e1d5'),
  ('6', 'Молочно-белая', '#f7f5f0'),
  ('7', 'Солнечно-жёлтая', '#f2c94c'),
  ('8', 'белая', '#f7f5f0'),
  ('9', 'травяная', '#6b8e23'),
  ('10', 'Небесно-голубая', '#8ecae6'),
  ('11', 'снежно-белая', '#f7f5f0'),
  ('12', 'Алая', '#9e1b32'),
  ('13', 'сливочно-белая', '#f3e7d8'),
  ('14', 'Песочная', '#d9bf9b'),
  ('15', 'карамельная', '#c68e5f'),
  ('16', 'терракотовая', '#c76f51'),
  ('17', 'Винно-розовая', '#b5485d'),
  ('18', 'персиковая', '#f4b183'),
  ('19', 'изумрудная', '#2e8b57'),
  ('20', 'Сливочно-белая', '#f3e7d8'),
  ('21', 'пудровая', '#e9b7b6'),
  ('22', 'зелёная', '#7fa67a'),
  ('23', 'Белая', '#f7f5f0'),
  ('24', 'лавандовая', '#b8a1d9'),
  ('25', 'мятно-зелёная', '#8ca18b'),
  ('26', 'Персиковая', '#f4b183'),
  ('27', 'Пудровая', '#e9b7b6'),
  ('28', 'винная', '#722f37'),
  ('29', 'молочная', '#f5f0e6'),
  ('30', 'Сиреневая', '#c3aed6'),
  ('31', 'серебристая', '#c0c0c0'),
  ('32', 'Глубокая алая', '#8c1d40'),
  ('33', 'Ярко-жёлтая', '#f2c94c'),
  ('34', 'лаймовая', '#b6d957'),
  ('35', 'Ярко-розовая', '#d65a82'),
  ('36', 'фуксия', '#d63384'),
  ('37', 'Янтарная', '#ffbf00'),
  ('38', 'коралловая', '#e07a5f'),
  ('39', 'Сливочная', '#f3e7d8'),
  ('40', 'белоснежная', '#f7f5f0'),
  ('41', 'Ягодная', '#9d174d'),
  ('42', 'фисташковая', '#93a687'),
  ('43', 'Оливковая', '#808000'),
  ('44', 'пыльно-розовая', '#c48695'),
  ('45', 'бежевая', '#d9bf9b');

INSERT INTO bouquet_palette (bouquet_id, color_id, palette_order) VALUES
  ('1', '1', '1'),
  ('1', '2', '2'),
  ('1', '3', '3'),
  ('2', '4', '1'),
  ('2', '5', '2'),
  ('3', '6', '1'),
  ('3', '3', '2'),
  ('4', '7', '1'),
  ('4', '8', '2'),
  ('4', '9', '3'),
  ('5', '10', '1'),
  ('5', '11', '2'),
  ('6', '12', '1'),
  ('6', '13', '2'),
  ('7', '14', '1'),
  ('7', '15', '2'),
  ('7', '16', '3'),
  ('8', '17', '1'),
  ('8', '18', '2'),
  ('8', '19', '3'),
  ('9', '20', '1'),
  ('9', '21', '2'),
  ('9', '22', '3'),
  ('10', '23', '1'),
  ('10', '24', '2'),
  ('10', '25', '3'),
  ('11', '26', '1'),
  ('11', '15', '2'),
  ('11', '2', '3'),
  ('12', '27', '1'),
  ('12', '28', '2'),
  ('12', '29', '3'),
  ('13', '30', '1'),
  ('13', '24', '2'),
  ('13', '31', '3'),
  ('14', '32', '1'),
  ('14', '19', '2'),
  ('15', '33', '1'),
  ('15', '34', '2'),
  ('16', '35', '1'),
  ('16', '36', '2'),
  ('17', '37', '1'),
  ('17', '38', '2'),
  ('17', '16', '3'),
  ('18', '39', '1'),
  ('18', '18', '2'),
  ('18', '40', '3'),
  ('19', '41', '1'),
  ('19', '21', '2'),
  ('19', '42', '3'),
  ('20', '43', '1'),
  ('20', '44', '2'),
  ('20', '45', '3');

INSERT INTO bouquet_occasions (bouquet_id, category_id) VALUES
  ('1', '2'),
  ('1', '4'),
  ('2', '2'),
  ('2', '3'),
  ('3', '1'),
  ('3', '4'),
  ('4', '4'),
  ('4', '5'),
  ('5', '1'),
  ('5', '4'),
  ('6', '2'),
  ('6', '5'),
  ('7', '4'),
  ('7', '9'),
  ('8', '2'),
  ('8', '3'),
  ('9', '1'),
  ('10', '4'),
  ('10', '2'),
  ('11', '4'),
  ('11', '1'),
  ('12', '1'),
  ('12', '4'),
  ('13', '10'),
  ('13', '2'),
  ('14', '2'),
  ('14', '6'),
  ('15', '4'),
  ('15', '5'),
  ('16', '2'),
  ('16', '1'),
  ('17', '2'),
  ('17', '4'),
  ('18', '1'),
  ('18', '4'),
  ('19', '2'),
  ('19', '8'),
  ('20', '4'),
  ('20', '8');

-- 3.5. Размеры букетов S / M / L (60 записей — по 3 размера на каждый из 20 букетов)
INSERT INTO bouquet_sizes (bouquet_id, size_code, size_title, diameter_cm, price_mult, stems_mult)
SELECT bouquet_id, 'S', 'Камерный', '28–32 см', 0.80, 0.75 FROM bouquets
UNION ALL
SELECT bouquet_id, 'M', 'Классический', '35–40 см', 1.00, 1.00 FROM bouquets
UNION ALL
SELECT bouquet_id, 'L', 'Большой', '45–52 см', 1.35, 1.40 FROM bouquets;

-- 3.6. Клиенты (24 записи)
INSERT INTO clients (client_id, full_name, phone, email, city, address, bonus_points, discount_pct, notes, created_at) VALUES
(1,  'Мария Ковалёва',        '+375 29 311-42-18', 'm.kovaleva@gmail.com',     'Минск', 'пр-т Независимости, 44, кв. 12',  48.50, 5.00,  'Любит пудровые оттенки и пионы',           '2026-01-12 11:20:00'),
(2,  'Алексей Воронов',       '+375 29 614-88-09', 'voronov.al@yandex.by',     'Минск', 'ул. Сурганова, 57Б, кв. 84',      62.00, 7.00,  'Постоянный клиент, заказывает жене Дине',  '2026-01-18 14:05:00'),
(3,  'Ольга Верещагина',      '+375 44 712-90-33', 'olga.ver@mail.ru',         'Минск', 'ул. Немига, 12, оф. 305',         29.40, 3.00,  'Предпочитает сухоцветы в офис',            '2026-01-25 16:40:00'),
(4,  'Дмитрий Савицкий',      '+375 29 198-54-71', 'd.savitsky@tut.by',        'Минск', 'ул. Притыцкого, 83, кв. 41',      19.80, 0.00,  'Просит фото букета перед выездом курьера', '2026-02-02 10:15:00'),
(5,  'Екатерина Белова',      '+375 33 605-19-44', 'kate.belova@gmail.com',    'Минск', 'ул. Победителей, 119, кв. 67',    84.10, 10.00, 'VIP-клиент, корпоративные заказы',         '2026-02-09 12:30:00'),
(6,  'Игорь Литвинов',        '+375 29 755-63-20', 'litvinov.igor@gmail.com',  'Минск', 'ул. Карла Маркса, 21, кв. 9',     15.40, 0.00,  NULL,                                        '2026-02-13 18:10:00'),
(7,  'Анна Сташевская',       '+375 44 501-77-62', 'anna.stash@icloud.com',    'Минск', 'ул. Богдановича, 108, кв. 52',    41.20, 5.00,  'Любит голубую гортензию',                   '2026-02-14 09:05:00'),
(8,  'Павел Дорофеев',        '+375 29 842-30-15', 'p.dorofeev@gmail.com',     'Боровляны', 'ул. Берёзовая роща, 14',      27.90, 3.00,  'Доставка за МКАД',                          '2026-02-20 15:50:00'),
(9,  'Наталья Кравцова',      '+375 29 339-12-87', 'n.kravtsova@mail.ru',      'Минск', 'ул. Якуба Коласа, 37, кв. 19',    33.60, 3.00,  NULL,                                        '2026-02-27 13:25:00'),
(10, 'Сергей Мельников',      '+375 44 789-41-06', 's.melnikov@gmail.com',     'Минск', 'ул. Тимирязева, 65, оф. 412',     54.00, 5.00,  'Заказывает букеты к праздникам',            '2026-03-04 11:00:00'),
(11, 'Вероника Жукова',       '+375 29 672-55-91', 'v.zhukova@yandex.by',      'Минск', 'ул. Маяковского, 18, кв. 110',    22.10, 0.00,  NULL,                                        '2026-03-07 17:45:00'),
(12, 'Артём Климович',        '+375 33 310-84-29', 'artem.klim@gmail.com',     'Минск', 'ул. Дзержинского, 104, кв. 73',   38.75, 5.00,  'Часто берёт анонимную доставку',           '2026-03-08 08:30:00'),
(13, 'Дарья Романовская',     '+375 29 514-07-68', 'daria.rom@gmail.com',      'Минск', 'ул. Киселёва, 28, кв. 15',        46.90, 5.00,  'Невеста, свадебный заказ',                  '2026-03-14 14:20:00'),
(14, 'Максим Громов',         '+375 44 760-23-51', 'm.gromov@gmail.com',       'Заславль', 'ул. Советская, 42',            18.50, 0.00,  NULL,                                        '2026-03-19 16:00:00'),
(15, 'Елена Чернецкая',       '+375 29 208-94-13', 'elena.chern@mail.ru',      'Минск', 'ул. Кальварийская, 25, кв. 31',   31.00, 3.00,  'Любит полевые букеты',                      '2026-03-23 12:10:00'),
(16, 'Кирилл Захаров',        '+375 29 690-18-74', 'k.zaharov@gmail.com',      'Минск', 'ул. Интернациональная, 16, кв. 4', 71.30, 7.00, 'Постоянный клиент',                         '2026-03-27 19:05:00'),
(17, 'Татьяна Лещинская',     '+375 44 553-62-40', 't.lesch@yandex.by',        'Минск', 'ул. Ложинская, 9, кв. 95',        14.20, 0.00,  NULL,                                        '2026-03-30 10:40:00'),
(18, 'Владислав Корень',      '+375 29 874-51-36', 'vlad.koren@gmail.com',     'Минск', 'ул. Ратомская, 7, кв. 22',        26.80, 3.00,  NULL,                                        '2026-04-01 15:15:00'),
(19, 'Алина Садовская',       '+375 33 641-09-82', 'alina.sad@icloud.com',     'Минск', 'ул. Сторожовская, 6, кв. 148',    58.90, 5.00,  'Любит пионы Сара Бернар',                   '2026-04-04 11:50:00'),
(20, 'Роман Богданович',      '+375 29 317-46-55', 'r.bogdanovich@gmail.com',  'Сеница', 'ул. Зелёная, 11, кв. 8',         12.40, 0.00,  NULL,                                        '2026-04-07 17:30:00'),
(21, 'Юлия Мартынова',        '+375 29 741-82-19', 'y.martynova@gmail.com',    'Минск', 'ул. Червякова, 55, кв. 40',       21.50, 0.00,  NULL,                                        '2026-04-09 13:00:00'),
(22, 'Андрей Кузнецов',       '+375 44 592-37-64', 'a.kuznetsov@gmail.com',    'Минск', 'пр-т Дзержинского, 19, кв. 62',   35.10, 3.00,  NULL,                                        '2026-04-11 18:20:00'),
(23, 'Светлана Полякова',     '+375 29 605-74-90', 'sveta.polyak@mail.ru',     'Минск', 'ул. Веры Хоружей, 29, кв. 17',    19.00, 0.00,  'Самовывоз с Зыбицкой',                      '2026-04-13 12:00:00'),
(24, 'Виктор Радкевич',       '+375 29 388-15-02', 'v.radkevich@gmail.com',    'Минск', 'ул. Победителей, 65, оф. 12',     44.60, 5.00,  'Заказывает в офис каждую пятницу',         '2026-04-15 09:45:00');

-- 3.6а. Демонстрационная учётная запись клиента: логин client, пароль client123
UPDATE clients
   SET login = 'client',
       password_hash = '186474c1f2c2f735a54c2cf82ee8e87f2a5cd30940e280029363fecedfc5328c',
       is_active = 1
 WHERE client_id = 1;

-- 3.7. Заказы — основная таблица (48 записей за Январь – Апрель 2026)
INSERT INTO orders (
  order_id, order_number, client_id, zone_id, recipient_name, recipient_phone,
  delivery_method, delivery_address, delivery_date, delivery_slot, card_text,
  payment_method, is_anonymous, status, discount_amount, source, comment_internal, created_at
) VALUES
(1,  'KC-2026-0101', 1,  1,  'Галина Петровна',   '+375 29 311-00-11', 'courier', 'пр-т Независимости, 44, кв. 12', '2026-01-14', '12:00–15:00', 'Любимой маме с днём рождения!', 'card', 0, 'completed',  0.00, 'site',  'Подписали открытку от руки', '2026-01-14 09:30:00'),
(2,  'KC-2026-0102', 2,  1,  'Дина Воронова',     '+375 29 614-88-10', 'courier', 'ул. Сурганова, 57Б, кв. 84',      '2026-01-19', '18:00–21:00', 'Спасибо за каждый наш день',     'card', 0, 'completed',  0.00, 'site',  NULL,                         '2026-01-19 14:10:00'),
(3,  'KC-2026-0103', 3,  1,  'Ольга Верещагина',  '+375 44 712-90-33', 'pickup',  'Самовывоз (ул. Зыбицкая, 12)',    '2026-01-25', '15:00–18:00', NULL,                              'card', 0, 'completed',  0.00, 'site',  NULL,                         '2026-01-25 16:45:00'),
(4,  'KC-2026-0104', 4,  2,  'Марина Савицкая',   '+375 29 198-54-72', 'courier', 'ул. Притыцкого, 83, кв. 41',      '2026-01-29', '12:00–15:00', 'Просто чтобы ты улыбнулась',     'erip', 0, 'completed',  0.00, 'site',  'Отправлено фото в Telegram', '2026-01-29 10:05:00'),
(5,  'KC-2026-0201', 5,  1,  'Партнёры компании', '+375 33 605-19-44', 'courier', 'пр-т Победителей, 119, оф. 200',  '2026-02-05', '09:00–12:00', 'С благодарностью за сотрудничество', 'card', 0, 'completed', 20.00, 'phone', 'Корпоративный счёт',     '2026-02-05 08:50:00'),
(6,  'KC-2026-0202', 6,  1,  'Ксения',            '+375 29 755-11-22', 'courier', 'ул. Карла Маркса, 21, кв. 9',     '2026-02-14', '09:00–12:00', 'С 14 февраля, моя любовь!',      'card', 1, 'completed',  0.00, 'site',  'Анонимная доставка',         '2026-02-13 18:15:00'),
(7,  'KC-2026-0203', 7,  1,  'Анна Сташевская',   '+375 44 501-77-62', 'courier', 'ул. Богдановича, 108, кв. 52',    '2026-02-14', '12:00–15:00', 'Ты — моё вдохновение',           'card', 0, 'completed',  0.00, 'site',  NULL,                         '2026-02-14 09:10:00'),
(8,  'KC-2026-0204', 2,  1,  'Дина Воронова',     '+375 29 614-88-10', 'courier', 'ул. Сурганова, 57Б, кв. 84',      '2026-02-14', '18:00–21:00', 'Люблю тебя бесконечно',          'card', 0, 'completed', 15.00, 'site',  NULL,                         '2026-02-14 11:30:00'),
(9,  'KC-2026-0205', 8,  4,  'Ирина Дорофеева',   '+375 29 842-30-16', 'courier', 'Боровляны, ул. Берёзовая роща, 14','2026-02-20', '15:00–18:00', 'С юбилеем, родная!',             'cash', 0, 'completed',  0.00, 'site',  NULL,                         '2026-02-20 15:55:00'),
(10, 'KC-2026-0206', 9,  1,  'Наталья Кравцова',  '+375 29 339-12-87', 'courier', 'ул. Якуба Коласа, 37, кв. 19',    '2026-02-27', '12:00–15:00', 'С тёплыми пожеланиями',          'erip', 0, 'completed',  0.00, 'site',  NULL,                         '2026-02-27 13:30:00'),
(11, 'KC-2026-0301', 10, 2,  'Елена Мельникова',  '+375 44 789-41-07', 'courier', 'ул. Тимирязева, 65, оф. 412',     '2026-03-06', '09:00–12:00', 'С наступающим 8 Марта!',         'card', 0, 'completed', 10.00, 'site',  NULL,                         '2026-03-05 14:20:00'),
(12, 'KC-2026-0302', 11, 2,  'Лариса Николаевна', '+375 29 672-55-92', 'courier', 'ул. Маяковского, 18, кв. 110',    '2026-03-07', '15:00–18:00', 'Любимой бабушке весной',         'card', 0, 'completed',  0.00, 'site',  NULL,                         '2026-03-07 17:50:00'),
(13, 'KC-2026-0303', 12, 2,  'Полина',            '+375 33 310-00-99', 'courier', 'пр-т Дзержинского, 104, кв. 73',  '2026-03-08', '09:00–12:00', 'С праздником весны! Угадай от кого', 'card', 1, 'completed', 0.00, 'site', 'Анонимно по просьбе клиента', '2026-03-08 08:35:00'),
(14, 'KC-2026-0304', 1,  1,  'Мария Ковалёва',    '+375 29 311-42-18', 'courier', 'пр-т Независимости, 44, кв. 12',  '2026-03-08', '12:00–15:00', 'С 8 Марта!',                     'card', 0, 'completed', 10.00, 'site',  NULL,                         '2026-03-08 10:15:00'),
(15, 'KC-2026-0305', 5,  1,  'Коллегам отдела',   '+375 33 605-19-44', 'courier', 'пр-т Победителей, 119, оф. 200',  '2026-03-08', '09:00–12:00', 'Прекрасным дамам нашего офиса!', 'card', 0, 'completed', 30.00, 'phone', 'Крупный заказ на 8 марта',   '2026-03-08 07:45:00'),
(16, 'KC-2026-0306', 13, 1,  'Дарья Романовская', '+375 29 514-07-68', 'courier', 'ул. Киселёва, 28, кв. 15',        '2026-03-15', '09:00–12:00', 'В наш самый счастливый день',    'card', 0, 'completed', 15.00, 'site',  'Свадебный букет + бутоньерка','2026-03-14 14:30:00'),
(17, 'KC-2026-0307', 14, 8,  'Оксана Громова',    '+375 44 760-23-52', 'courier', 'Заславль, ул. Советская, 42',     '2026-03-19', '15:00–18:00', 'С днём рождения!',               'cash', 0, 'completed',  0.00, 'site',  NULL,                         '2026-03-19 16:05:00'),
(18, 'KC-2026-0308', 15, 2,  'Елена Чернецкая',   '+375 29 208-94-13', 'pickup',  'Самовывоз (ул. Зыбицкая, 12)',    '2026-03-23', '12:00–15:00', NULL,                              'card', 0, 'completed',  0.00, 'site',  NULL,                         '2026-03-23 12:15:00'),
(19, 'KC-2026-0309', 16, 1,  'Маргарита',         '+375 29 690-18-75', 'courier', 'ул. Интернациональная, 16, кв. 4','2026-03-27', '18:00–21:00', 'Моей единственной',              'card', 0, 'completed', 20.00, 'site',  NULL,                         '2026-03-27 19:10:00'),
(20, 'KC-2026-0310', 17, 2,  'Татьяна Лещинская', '+375 44 553-62-40', 'courier', 'ул. Ложинская, 9, кв. 95',        '2026-03-30', '12:00–15:00', NULL,                              'erip', 0, 'cancelled',  0.00, 'site',  'Клиент перенёс поездку',     '2026-03-30 10:45:00'),
(21, 'KC-2026-0401', 18, 2,  'Вера Корень',       '+375 29 874-51-37', 'courier', 'ул. Ратомская, 7, кв. 22',        '2026-04-01', '15:00–18:00', 'С годовщиной!',                  'card', 0, 'completed',  0.00, 'site',  NULL,                         '2026-04-01 15:20:00'),
(22, 'KC-2026-0402', 19, 1,  'Алина Садовская',   '+375 33 641-09-82', 'courier', 'ул. Сторожовская, 6, кв. 148',    '2026-04-04', '12:00–15:00', 'Пусть дома пахнет весной',       'card', 0, 'completed', 10.00, 'site',  NULL,                         '2026-04-04 11:55:00'),
(23, 'KC-2026-0403', 20, 7,  'Светлана',          '+375 29 317-46-56', 'courier', 'Сеница, ул. Зелёная, 11, кв. 8',  '2026-04-07', '18:00–21:00', 'Спасибо за заботу!',             'cash', 0, 'completed',  0.00, 'site',  NULL,                         '2026-04-07 17:35:00'),
(24, 'KC-2026-0404', 21, 1,  'Юлия Мартынова',    '+375 29 741-82-19', 'courier', 'ул. Червякова, 55, кв. 40',       '2026-04-09', '12:00–15:00', 'С днём рождения, подруга!',      'card', 0, 'completed',  0.00, 'site',  NULL,                         '2026-04-09 13:05:00'),
(25, 'KC-2026-0405', 22, 2,  'Евгения Кузнецова', '+375 44 592-37-65', 'courier', 'пр-т Дзержинского, 19, кв. 62',   '2026-04-11', '18:00–21:00', 'Люблю!',                         'card', 0, 'completed',  0.00, 'site',  NULL,                         '2026-04-11 18:25:00'),
(26, 'KC-2026-0406', 23, 10, 'Светлана Полякова', '+375 29 605-74-90', 'pickup',  'Самовывоз (ул. Зыбицкая, 12)',    '2026-04-13', '12:00–15:00', NULL,                              'card', 0, 'completed',  0.00, 'site',  NULL,                         '2026-04-13 12:05:00'),
(27, 'KC-2026-0407', 24, 1,  'Ресепшен студии',   '+375 29 388-15-02', 'courier', 'пр-т Победителей, 65, оф. 12',    '2026-04-14', '09:00–12:00', NULL,                              'erip', 0, 'completed', 10.00, 'phone', 'Еженедельный букет в офис',  '2026-04-14 09:00:00'),
(28, 'KC-2026-0408', 2,  1,  'Дина Воронова',     '+375 29 614-88-10', 'courier', 'ул. Сурганова, 57Б, кв. 84',      '2026-04-15', '18:00–21:00', 'Просто так, среди недели',       'card', 0, 'completed', 15.00, 'site',  NULL,                         '2026-04-15 11:20:00'),
(29, 'KC-2026-0409', 7,  1,  'Анна Сташевская',   '+375 44 501-77-62', 'courier', 'ул. Богдановича, 108, кв. 52',    '2026-04-16', '12:00–15:00', 'Хорошего дня!',                  'card', 0, 'delivering', 0.00, 'site',  'Курьер Антон в пути',        '2026-04-16 10:30:00'),
(30, 'KC-2026-0410', 12, 2,  'Полина',            '+375 33 310-00-99', 'courier', 'пр-т Дзержинского, 104, кв. 73',  '2026-04-16', '15:00–18:00', 'Улыбнись :)',                    'card', 1, 'assembling', 0.00, 'site',  'Флорист Марк собирает',      '2026-04-16 12:15:00'),
(31, 'KC-2026-0411', 16, 1,  'Маргарита',         '+375 29 690-18-75', 'courier', 'ул. Интернациональная, 16, кв. 4','2026-04-16', '18:00–21:00', 'Жду тебя вечером в ресторане',   'card', 0, 'confirmed', 15.00, 'site',  NULL,                         '2026-04-16 13:40:00'),
(32, 'KC-2026-0412', 19, 1,  'Алина Садовская',   '+375 33 641-09-82', 'courier', 'ул. Сторожовская, 6, кв. 148',    '2026-04-16', '18:00–21:00', 'С любовью!',                     'card', 0, 'new',        0.00, 'site',  'Новый заказ с сайта',        '2026-04-16 14:05:00'),
(33, 'KC-2026-0413', 1,  1,  'Мария Ковалёва',    '+375 29 311-42-18', 'courier', 'пр-т Независимости, 44, кв. 12',  '2026-04-17', '09:00–12:00', 'Доброе весеннее утро!',          'card', 0, 'completed',  5.00, 'site',  NULL,                         '2026-04-17 08:40:00'),
(34, 'KC-2026-0414', 3,  1,  'Ольга Верещагина',  '+375 44 712-90-33', 'courier', 'ул. Немига, 12, оф. 305',         '2026-04-17', '12:00–15:00', 'Для уютной переговорной',        'erip', 0, 'completed',  0.00, 'site',  NULL,                         '2026-04-17 10:20:00'),
(35, 'KC-2026-0415', 4,  2,  'Марина Савицкая',   '+375 29 198-54-72', 'courier', 'ул. Притыцкого, 83, кв. 41',      '2026-04-17', '15:00–18:00', 'Ты лучшая мама!',                'card', 0, 'completed',  0.00, 'site',  NULL,                         '2026-04-17 12:10:00'),
(36, 'KC-2026-0416', 5,  1,  'Екатерина Белова',  '+375 33 605-19-44', 'courier', 'пр-т Победителей, 119, кв. 67',   '2026-04-17', '18:00–21:00', 'С юбилеем компании!',            'card', 0, 'completed', 25.00, 'phone', NULL,                         '2026-04-17 15:00:00'),
(37, 'KC-2026-0417', 6,  1,  'Ксения',            '+375 29 755-11-22', 'courier', 'ул. Карла Маркса, 21, кв. 9',     '2026-04-18', '12:00–15:00', 'Скучаю по тебе',                 'card', 0, 'completed',  0.00, 'site',  NULL,                         '2026-04-18 09:50:00'),
(38, 'KC-2026-0418', 8,  4,  'Ирина Дорофеева',   '+375 29 842-30-16', 'courier', 'Боровляны, ул. Берёзовая роща, 14','2026-04-18', '15:00–18:00', 'Для хорошего настроения',        'cash', 0, 'completed',  0.00, 'site',  NULL,                         '2026-04-18 11:30:00'),
(39, 'KC-2026-0419', 9,  1,  'Наталья Кравцова',  '+375 29 339-12-87', 'courier', 'ул. Якуба Коласа, 37, кв. 19',    '2026-04-18', '18:00–21:00', 'С днём рождения!',               'card', 0, 'completed',  5.00, 'site',  NULL,                         '2026-04-18 14:40:00'),
(40, 'KC-2026-0420', 10, 2,  'Елена Мельникова',  '+375 44 789-41-07', 'courier', 'ул. Тимирязева, 65, оф. 412',     '2026-04-19', '09:00–12:00', 'Поздравляем с повышением!',      'card', 0, 'completed', 10.00, 'site',  NULL,                         '2026-04-19 08:25:00'),
(41, 'KC-2026-0421', 11, 2,  'Вероника Жукова',   '+375 29 672-55-91', 'courier', 'ул. Маяковского, 18, кв. 110',    '2026-04-19', '12:00–15:00', 'Весны в душе!',                  'erip', 0, 'completed',  0.00, 'site',  NULL,                         '2026-04-19 10:45:00'),
(42, 'KC-2026-0422', 13, 1,  'Дарья Романовская', '+375 29 514-07-68', 'courier', 'ул. Киселёва, 28, кв. 15',        '2026-04-19', '15:00–18:00', 'Маме от всей семьи',             'card', 0, 'completed', 10.00, 'site',  NULL,                         '2026-04-19 13:15:00'),
(43, 'KC-2026-0423', 15, 10, 'Елена Чернецкая',   '+375 29 208-94-13', 'pickup',  'Самовывоз (ул. Зыбицкая, 12)',    '2026-04-20', '12:00–15:00', NULL,                              'card', 0, 'completed',  0.00, 'site',  NULL,                         '2026-04-20 11:00:00'),
(44, 'KC-2026-0424', 18, 5,  'Вера Корень',       '+375 29 874-51-37', 'courier', 'Ратомка, ул. Парковая, 5',        '2026-04-20', '15:00–18:00', 'Для нашего дома',                'card', 0, 'completed',  0.00, 'site',  NULL,                         '2026-04-20 12:50:00'),
(45, 'KC-2026-0425', 21, 1,  'Юлия Мартынова',    '+375 29 741-82-19', 'courier', 'ул. Червякова, 55, кв. 40',       '2026-04-20', '18:00–21:00', 'Спасибо за тёплый вечер',        'card', 0, 'delivering', 0.00, 'site',  'Курьер выехал',              '2026-04-20 16:10:00'),
(46, 'KC-2026-0426', 22, 2,  'Евгения Кузнецова', '+375 44 592-37-65', 'courier', 'пр-т Дзержинского, 19, кв. 62',   '2026-04-20', '18:00–21:00', 'Самой нежной!',                  'card', 0, 'assembling', 0.00, 'site',  'В сборке у флориста Анны',   '2026-04-20 16:40:00'),
(47, 'KC-2026-0427', 24, 1,  'Виктор Радкевич',   '+375 29 388-15-02', 'courier', 'пр-т Победителей, 65, оф. 12',    '2026-04-21', '09:00–12:00', 'Хорошей рабочей недели!',        'erip', 0, 'confirmed', 10.00, 'phone', NULL,                         '2026-04-20 17:15:00'),
(48, 'KC-2026-0428', 1,  9,  'Мария Ковалёва',    '+375 29 311-42-18', 'courier', 'пр-т Независимости, 44, кв. 12',  '2026-04-21', '12:00–15:00', 'Срочно к приезду гостей!',       'card', 0, 'new',        0.00, 'site',  'Экспресс-доставка',          '2026-04-20 17:45:00');

-- 3.8. Позиции заказов — основная таблица (88 записей; триггер пересчитает суммы заказов)
INSERT INTO order_items (order_id, bouquet_id, size_code, bouquet_title, unit_price, qty, line_total) VALUES
(1,  1,  'M', 'Пудровый рассвет',   169.00, 1, 169.00),
(1,  6,  'S', 'Весенний вальс',     111.00, 1, 111.00),
(2,  2,  'M', 'Пионы в облаках',    249.00, 1, 249.00),
(3,  7,  'M', 'Шёпот трав',         179.00, 1, 179.00),
(3,  4,  'S', 'Солнечный ветер',    119.00, 1, 119.00),
(4,  11, 'M', 'Персиковый сатин',   189.00, 1, 189.00),
(5,  8,  'L', 'Королевский сад',    431.00, 2, 862.00),
(5,  1,  'M', 'Пудровый рассвет',   169.00, 2, 338.00),
(6,  1,  'L', 'Пудровый рассвет',   228.00, 1, 228.00),
(6,  12, 'M', 'Тихий вечер',        165.00, 1, 165.00),
(7,  5,  'M', 'Голубая лагуна',     199.00, 1, 199.00),
(7,  3,  'S', 'Утро в саду',        183.00, 1, 183.00),
(8,  8,  'M', 'Королевский сад',    319.00, 1, 319.00),
(8,  2,  'M', 'Пионы в облаках',    249.00, 1, 249.00),
(9,  3,  'L', 'Утро в саду',        309.00, 1, 309.00),
(10, 10, 'M', 'Дикая мята',         159.00, 1, 159.00),
(10, 6,  'M', 'Весенний вальс',     139.00, 1, 139.00),
(11, 2,  'L', 'Пионы в облаках',    336.00, 1, 336.00),
(11, 5,  'M', 'Голубая лагуна',     199.00, 1, 199.00),
(12, 4,  'M', 'Солнечный ветер',    149.00, 1, 149.00),
(12, 6,  'M', 'Весенний вальс',     139.00, 1, 139.00),
(13, 1,  'M', 'Пудровый рассвет',   169.00, 1, 169.00),
(13, 11, 'M', 'Персиковый сатин',   189.00, 1, 189.00),
(14, 2,  'M', 'Пионы в облаках',    249.00, 1, 249.00),
(15, 6,  'M', 'Весенний вальс',     139.00, 5, 695.00),
(15, 1,  'M', 'Пудровый рассвет',   169.00, 3, 507.00),
(16, 9,  'M', 'Аврора',             259.00, 1, 259.00),
(16, 3,  'M', 'Утро в саду',        229.00, 1, 229.00),
(17, 5,  'L', 'Голубая лагуна',     269.00, 1, 269.00),
(18, 10, 'M', 'Дикая мята',         159.00, 1, 159.00),
(18, 7,  'S', 'Шёпот трав',         143.00, 1, 143.00),
(19, 8,  'L', 'Королевский сад',    431.00, 1, 431.00),
(19, 12, 'M', 'Тихий вечер',        165.00, 1, 165.00),
(20, 6,  'M', 'Весенний вальс',     139.00, 1, 139.00),
(21, 11, 'L', 'Персиковый сатин',   255.00, 1, 255.00),
(22, 2,  'L', 'Пионы в облаках',    336.00, 1, 336.00),
(22, 1,  'M', 'Пудровый рассвет',   169.00, 1, 169.00),
(23, 4,  'M', 'Солнечный ветер',    149.00, 1, 149.00),
(23, 10, 'M', 'Дикая мята',         159.00, 1, 159.00),
(24, 5,  'M', 'Голубая лагуна',     199.00, 1, 199.00),
(25, 1,  'L', 'Пудровый рассвет',   228.00, 1, 228.00),
(25, 12, 'M', 'Тихий вечер',        165.00, 1, 165.00),
(26, 7,  'M', 'Шёпот трав',         179.00, 1, 179.00),
(27, 3,  'M', 'Утро в саду',        229.00, 1, 229.00),
(27, 4,  'M', 'Солнечный ветер',    149.00, 1, 149.00),
(28, 2,  'M', 'Пионы в облаках',    249.00, 1, 249.00),
(28, 11, 'S', 'Персиковый сатин',   151.00, 1, 151.00),
(29, 5,  'L', 'Голубая лагуна',     269.00, 1, 269.00),
(29, 12, 'M', 'Тихий вечер',        165.00, 1, 165.00),
(30, 1,  'M', 'Пудровый рассвет',   169.00, 1, 169.00),
(30, 10, 'M', 'Дикая мята',         159.00, 1, 159.00),
(31, 8,  'M', 'Королевский сад',    319.00, 1, 319.00),
(31, 9,  'M', 'Аврора',             259.00, 1, 259.00),
(32, 2,  'M', 'Пионы в облаках',    249.00, 1, 249.00),
(32, 6,  'M', 'Весенний вальс',     139.00, 1, 139.00),
(33, 13, 'M', 'Лавандовый туман',   195.00, 1, 195.00),
(33, 15, 'S', 'Золотой полдень',    116.00, 1, 116.00),
(34, 20, 'M', 'Винтажный гербарий', 189.00, 1, 189.00),
(34, 7,  'M', 'Шёпот трав',         179.00, 1, 179.00),
(35, 18, 'M', 'Нежность утра',      179.00, 1, 179.00),
(35, 1,  'S', 'Пудровый рассвет',   135.00, 1, 135.00),
(36, 19, 'L', 'Ботанический этюд',  323.00, 2, 646.00),
(36, 17, 'M', 'Мандариновый закат', 185.00, 2, 370.00),
(37, 14, 'M', 'Алые паруса',        175.00, 1, 175.00),
(37, 13, 'M', 'Лавандовый туман',   195.00, 1, 195.00),
(38, 15, 'M', 'Золотой полдень',    145.00, 1, 145.00),
(38, 4,  'M', 'Солнечный ветер',    149.00, 1, 149.00),
(39, 16, 'M', 'Розовый бархат',     215.00, 1, 215.00),
(39, 11, 'M', 'Персиковый сатин',   189.00, 1, 189.00),
(40, 17, 'L', 'Мандариновый закат', 250.00, 1, 250.00),
(40, 19, 'M', 'Ботанический этюд',  239.00, 1, 239.00),
(41, 13, 'M', 'Лавандовый туман',   195.00, 1, 195.00),
(41, 12, 'S', 'Тихий вечер',        132.00, 1, 132.00),
(42, 16, 'L', 'Розовый бархат',     290.00, 1, 290.00),
(42, 18, 'M', 'Нежность утра',      179.00, 1, 179.00),
(43, 20, 'M', 'Винтажный гербарий', 189.00, 1, 189.00),
(43, 10, 'S', 'Дикая мята',         127.00, 1, 127.00),
(44, 20, 'L', 'Винтажный гербарий', 255.00, 1, 255.00),
(44, 7,  'M', 'Шёпот трав',         179.00, 1, 179.00),
(45, 14, 'L', 'Алые паруса',        236.00, 1, 236.00),
(45, 15, 'M', 'Золотой полдень',    145.00, 1, 145.00),
(46, 18, 'L', 'Нежность утра',      242.00, 1, 242.00),
(46, 13, 'M', 'Лавандовый туман',   195.00, 1, 195.00),
(47, 17, 'M', 'Мандариновый закат', 185.00, 1, 185.00),
(47, 19, 'M', 'Ботанический этюд',  239.00, 1, 239.00),
(48, 16, 'M', 'Розовый бархат',     215.00, 1, 215.00),
(48, 2,  'M', 'Пионы в облаках',    249.00, 1, 249.00),
(48, 5,  'S', 'Голубая лагуна',     159.00, 1, 159.00);

-- 3.9. История изменения статусов заказов — основная таблица (55 записей)
INSERT INTO order_status_history (order_id, old_status, new_status, changed_by, note, changed_at) VALUES
(1,  NULL,         'new',        'site',    'Заказ создан на сайте',             '2026-01-14 09:30:00'),
(1,  'new',        'confirmed',  'manager', 'Подтверждён по телефону',           '2026-01-14 09:42:00'),
(1,  'confirmed',  'assembling', 'florist', 'Начата сборка букета',              '2026-01-14 10:30:00'),
(1,  'assembling', 'delivering', 'courier', 'Передан курьеру',                   '2026-01-14 11:50:00'),
(1,  'delivering', 'completed',  'courier', 'Вручён получателю',                 '2026-01-14 13:10:00'),
(2,  NULL,         'new',        'site',    'Заказ создан на сайте',             '2026-01-19 14:10:00'),
(2,  'new',        'completed',  'manager', 'Доставлен вовремя',                 '2026-01-19 19:20:00'),
(3,  NULL,         'new',        'site',    'Самовывоз оформлен',                '2026-01-25 16:45:00'),
(3,  'new',        'completed',  'manager', 'Выдан в мастерской',                '2026-01-25 17:40:00'),
(4,  NULL,         'new',        'site',    'Заказ создан на сайте',             '2026-01-29 10:05:00'),
(4,  'new',        'completed',  'courier', 'Фото отправлено, доставлен',        '2026-01-29 13:30:00'),
(5,  NULL,         'new',        'admin',   'Корпоративный заказ',               '2026-02-05 08:50:00'),
(5,  'new',        'completed',  'admin',   'Оплачен по безналу и вручён',       '2026-02-05 11:45:00'),
(6,  NULL,         'new',        'site',    'Заказ на 14 февраля (анонимно)',    '2026-02-13 18:15:00'),
(6,  'new',        'completed',  'courier', 'Вручён утром 14 февраля',           '2026-02-14 10:20:00'),
(7,  NULL,         'new',        'site',    'Заказ на 14 февраля',               '2026-02-14 09:10:00'),
(7,  'new',        'completed',  'courier', 'Вручён',                            '2026-02-14 13:05:00'),
(8,  NULL,         'new',        'site',    'VIP-заказ',                         '2026-02-14 11:30:00'),
(8,  'new',        'completed',  'courier', 'Вручён лично в руки',               '2026-02-14 19:15:00'),
(9,  NULL,         'new',        'site',    'Доставка в Боровляны',              '2026-02-20 15:55:00'),
(9,  'new',        'completed',  'courier', 'Вручён',                            '2026-02-20 17:50:00'),
(10, NULL,         'new',        'site',    'Заказ создан',                      '2026-02-27 13:30:00'),
(10, 'new',        'completed',  'courier', 'Вручён',                            '2026-02-27 14:55:00'),
(11, NULL,         'new',        'site',    'Предзаказ к 8 марта',               '2026-03-05 14:20:00'),
(11, 'new',        'completed',  'courier', 'Доставлен в офис',                  '2026-03-06 10:40:00'),
(13, NULL,         'new',        'site',    'Праздничный заказ',                 '2026-03-08 08:35:00'),
(13, 'new',        'completed',  'courier', 'Доставлен',                         '2026-03-08 11:10:00'),
(15, NULL,         'new',        'admin',   'Корпоративный заказ 8 букетов',     '2026-03-08 07:45:00'),
(15, 'new',        'completed',  'admin',   'Доставлен двумя курьерами',         '2026-03-08 10:00:00'),
(16, NULL,         'new',        'site',    'Свадебный заказ',                   '2026-03-14 14:30:00'),
(16, 'new',        'completed',  'florist', 'Передан невесте за час до ЗАГСа',   '2026-03-15 09:40:00'),
(20, NULL,         'new',        'site',    'Заказ создан',                      '2026-03-30 10:45:00'),
(20, 'new',        'cancelled',  'manager', 'Отменён по звонку клиента',         '2026-03-30 11:15:00'),
(28, NULL,         'new',        'site',    'Заказ создан',                      '2026-04-15 11:20:00'),
(28, 'new',        'completed',  'courier', 'Доставлен',                         '2026-04-15 19:00:00'),
(29, NULL,         'new',        'site',    'Заказ создан',                      '2026-04-16 10:30:00'),
(29, 'new',        'confirmed',  'manager', 'Подтверждён',                       '2026-04-16 10:40:00'),
(29, 'confirmed',  'assembling', 'florist', 'Собран, фото отправлено',           '2026-04-16 11:30:00'),
(29, 'assembling', 'delivering', 'courier', 'Курьер выехал',                     '2026-04-16 12:10:00'),
(30, NULL,         'new',        'site',    'Заказ создан',                      '2026-04-16 12:15:00'),
(30, 'new',        'confirmed',  'manager', 'Подтверждён',                       '2026-04-16 12:25:00'),
(30, 'confirmed',  'assembling', 'florist', 'В сборке у Марка Соколова',         '2026-04-16 13:05:00'),
(31, NULL,         'new',        'site',    'Заказ создан',                      '2026-04-16 13:40:00'),
(31, 'new',        'confirmed',  'manager', 'Подтверждён менеджером',            '2026-04-16 13:50:00'),
(32, NULL,         'new',        'site',    'Ожидает звонка менеджера',          '2026-04-16 14:05:00'),
(33, NULL,         'new',        'site',    'Заказ создан на сайте',             '2026-04-17 08:40:00'),
(33, 'new',        'completed',  'courier', 'Доставлен к утреннему кофе',        '2026-04-17 10:30:00'),
(36, NULL,         'new',        'admin',   'Корпоративный заказ к юбилею',      '2026-04-17 15:00:00'),
(36, 'new',        'completed',  'courier', 'Доставлен в бизнес-центр',          '2026-04-17 18:45:00'),
(42, NULL,         'new',        'site',    'Заказ создан',                      '2026-04-19 13:15:00'),
(42, 'new',        'completed',  'courier', 'Вручён получателю',                 '2026-04-19 16:20:00'),
(45, NULL,         'new',        'site',    'Заказ создан',                      '2026-04-20 16:10:00'),
(45, 'new',        'delivering', 'courier', 'Курьер в пути по ул. Червякова',    '2026-04-20 17:05:00'),
(46, NULL,         'new',        'site',    'Заказ создан',                      '2026-04-20 16:40:00'),
(46, 'new',        'assembling', 'florist', 'Начата сборка букета',              '2026-04-20 17:10:00');

-- 3.10. Отзывы покупателей — основная таблица (24 записи)
INSERT INTO reviews (review_id, client_id, bouquet_id, author_name, rating, comment_text, is_published, created_at) VALUES
(1,  1,  1,  'Мария К.',          5, 'Заказывала «Пудровый рассвет» маме на день рождения. Она сказала, что это самый красивый букет в её жизни. Отдельное спасибо за открытку от руки!', 1, '2026-01-15 14:20:00'),
(2,  2,  2,  'Алексей и Дина',    5, 'Пионы раскрылись на второй день и заполнили ароматом всю гостиную. Держались почти две недели!', 1, '2026-01-22 18:10:00'),
(3,  3,  7,  'Ольга В.',          5, 'Букет «Шёпот трав» стоит у меня в кабинете уже третий месяц и выглядит как в первый день. Очень стильное сочетание.', 1, '2026-02-01 11:05:00'),
(4,  4,  11, 'Дмитрий С.',        5, 'Прислали фото готового букета в Telegram перед выездом курьера. Доставили минута в минуту в термобоксе.', 1, '2026-02-03 16:40:00'),
(5,  5,  8,  'Екатерина Белова',  5, 'Заказывали два больших «Королевских сада» для ключевых партнёров. Выглядят дорого, благородно, без кричащей упаковки.', 1, '2026-02-07 10:30:00'),
(6,  6,  1,  'Игорь Л.',          5, 'Анонимная доставка на 14 февраля сработала безупречно. Девушка в восторге!', 1, '2026-02-15 12:15:00'),
(7,  7,  5,  'Анна Сташевская',   5, '«Голубая лагуна» — это просто облако! Гортензия огромная, свежая, фрезия пахнет весной.', 1, '2026-02-16 15:50:00'),
(8,  8,  3,  'Павел Д.',          4, 'Букет «Утро в саду» шикарный, привезли в Боровляны в аквабоксе. Курьер задержался на 15 минут из-за снега, но предупредил заранее.', 1, '2026-02-21 19:00:00'),
(9,  9,  10, 'Наталья Кравцова',  5, 'Очень люблю полевые букеты, а «Дикая мята» превзошла все ожидания — живой, лёгкий и пахнет мятой.', 1, '2026-02-28 13:25:00'),
(10, 10, 2,  'Сергей Мельников',  5, 'Брал размер L «Пионы в облаках». Жена фотографировала букет полвечера!', 1, '2026-03-07 17:10:00'),
(11, 11, 4,  'Вероника Ж.',       5, '«Солнечный ветер» с подсолнухами подарил бабушке море радости. Стоял 11 дней!', 1, '2026-03-09 11:45:00'),
(12, 12, 11, 'Артём Климович',    5, 'Персиковый сатин — невероятно нежная палитра. Сервис на высоте.', 1, '2026-03-10 14:00:00'),
(13, 13, 9,  'Дарья и Максим',    5, 'Свадебный букет «Аврора» пережил весь день съёмок на ветру и остался идеально свежим. Шёлковые ленты — любовь!', 1, '2026-03-17 16:30:00'),
(14, 14, 5,  'Максим Громов',     5, 'Доставили в Заславль точно к назначенному часу. Гортензия стояла 9 дней.', 1, '2026-03-21 12:00:00'),
(15, 15, 10, 'Елена Чернецкая',   5, 'Забирала самовывозом с Зыбицкой — в мастерской невероятный аромат и угостили вкусным кофе, пока упаковывали букет.', 1, '2026-03-24 18:20:00'),
(16, 16, 8,  'Кирилл Захаров',    5, '«Королевский сад» — лучший букет в Минске. Розы Дэвида Остина настоящие, ароматные.', 1, '2026-03-29 20:05:00'),
(17, 18, 11, 'Владислав К.',      4, 'Красивый букет и аккуратная упаковка. Хотелось бы ещё больше вариантов открыток.', 1, '2026-04-02 15:10:00'),
(18, 19, 2,  'Алина Садовская',   5, 'Уже четвёртый раз заказываю в «Культе цветов». Всегда свежайшие стебли и честный состав.', 1, '2026-04-05 13:40:00'),
(19, 20, 4,  'Роман Б.',          5, 'Быстрая доставка в Сеницу, букет приехал в воде и с подкормкой Chrysal.', 1, '2026-04-08 19:30:00'),
(20, 21, 5,  'Юлия Мартынова',    5, 'Подруга была в восторге от голубой гортензии! Спасибо флористу Марку.', 1, '2026-04-10 11:15:00'),
(21, 22, 12, 'Андрей Кузнецов',   5, '«Тихий вечер» с цветущими ветками вишни — настоящее произведение искусства.', 1, '2026-04-12 17:45:00'),
(22, 24, 3,  'Виктор Радкевич',   5, 'Оформляем подписку на букеты для офиса уже второй месяц. Клиенты всегда делают комплименты.', 1, '2026-04-15 10:20:00'),
(23, 1,  13, 'Мария Ковалёва',    5, '«Лавандовый туман» пахнет маттиолой на всю квартиру! Очень нежное сочетание с эвкалиптом.', 1, '2026-04-18 11:30:00'),
(24, 13, 18, 'Дарья Романовская', 5, 'Брали «Нежность утра» подруге на выписку из роддома — без резкого запаха, в удобном аквабоксе.', 1, '2026-04-20 14:15:00');

-- 3.11. События корзин (46 записей)
INSERT INTO cart_events (session_id, event_type, bouquet_id, bouquet_title, size_code, qty, unit_price, cart_total, cart_count, client_hint, created_at) VALUES
('sess_a01', 'add',           1,  'Пудровый рассвет', 169.00 IS NOT NULL AND 'M'='M' THEN 'M' ELSE 'M', 1, 169.00, 169.00, 1, 'Мария (+375 29 311-42-18)', '2026-04-14 10:01:12');
-- Перезапишем вставку cart_events чистыми литералами для совместимости с MySQL и SQLite
DELETE FROM cart_events;

INSERT INTO cart_events (session_id, event_type, bouquet_id, bouquet_title, size_code, qty, unit_price, cart_total, cart_count, client_hint, created_at) VALUES
('sess_a01', 'add',           1,  'Пудровый рассвет', 'M', 1, 169.00, 169.00, 1, 'Мария (+375 29 311-42-18)',       '2026-04-14 10:01:12'),
('sess_a01', 'add',           6,  'Весенний вальс',   'S', 1, 111.00, 280.00, 2, 'Мария (+375 29 311-42-18)',       '2026-04-14 10:03:40'),
('sess_a01', 'open_checkout', 1,  'Пудровый рассвет', 'M', 1, 169.00, 280.00, 2, 'Мария (+375 29 311-42-18)',       '2026-04-14 10:05:02'),
('sess_a02', 'add',           2,  'Пионы в облаках',  'M', 1, 249.00, 249.00, 1, 'Алексей (+375 29 614-88-09)',     '2026-04-14 12:14:20'),
('sess_a02', 'update',        2,  'Пионы в облаках',  'L', 1, 336.00, 336.00, 1, 'Алексей (+375 29 614-88-09)',     '2026-04-14 12:15:08'),
('sess_a02', 'open_checkout', 2,  'Пионы в облаках',  'L', 1, 336.00, 336.00, 1, 'Алексей (+375 29 614-88-09)',     '2026-04-14 12:16:30'),
('sess_a03', 'add',           7,  'Шёпот трав',       'M', 1, 179.00, 179.00, 1, 'Гость (Минск)',                   '2026-04-14 15:22:11'),
('sess_a03', 'remove',        7,  'Шёпот трав',       'M', 0, 179.00,   0.00, 0, 'Гость (Минск)',                   '2026-04-14 15:24:00'),
('sess_a04', 'add',           5,  'Голубая лагуна',   'M', 1, 199.00, 199.00, 1, 'Анна (+375 44 501-77-62)',        '2026-04-14 18:05:44'),
('sess_a04', 'add',           12, 'Тихий вечер',      'M', 1, 165.00, 364.00, 2, 'Анна (+375 44 501-77-62)',        '2026-04-14 18:07:19'),
('sess_a04', 'open_checkout', 5,  'Голубая лагуна',   'M', 1, 199.00, 364.00, 2, 'Анна (+375 44 501-77-62)',        '2026-04-14 18:09:01'),
('sess_a05', 'add',           8,  'Королевский сад',  'M', 1, 319.00, 319.00, 1, 'Кирилл (+375 29 690-18-74)',      '2026-04-15 09:40:10'),
('sess_a05', 'add',           9,  'Аврора',           'M', 1, 259.00, 578.00, 2, 'Кирилл (+375 29 690-18-74)',      '2026-04-15 09:42:55'),
('sess_a05', 'open_checkout', 8,  'Королевский сад',  'M', 1, 319.00, 578.00, 2, 'Кирилл (+375 29 690-18-74)',      '2026-04-15 09:44:12'),
('sess_a06', 'add',           4,  'Солнечный ветер',  'M', 1, 149.00, 149.00, 1, 'Гость (Минск)',                   '2026-04-15 11:12:00'),
('sess_a06', 'update',        4,  'Солнечный ветер',  'M', 2, 149.00, 298.00, 2, 'Гость (Минск)',                   '2026-04-15 11:13:22'),
('sess_a07', 'add',           10, 'Дикая мята',       'M', 1, 159.00, 159.00, 1, 'Елена (+375 29 208-94-13)',       '2026-04-15 13:30:05'),
('sess_a07', 'open_checkout', 10, 'Дикая мята',       'M', 1, 159.00, 159.00, 1, 'Елена (+375 29 208-94-13)',       '2026-04-15 13:31:40'),
('sess_a08', 'add',           11, 'Персиковый сатин', 'M', 1, 189.00, 189.00, 1, 'Дмитрий (+375 29 198-54-71)',     '2026-04-15 16:02:18'),
('sess_a08', 'add',           6,  'Весенний вальс',   'M', 1, 139.00, 328.00, 2, 'Дмитрий (+375 29 198-54-71)',     '2026-04-15 16:04:09'),
('sess_a09', 'add',           3,  'Утро в саду',      'M', 1, 229.00, 229.00, 1, 'Виктор (+375 29 388-15-02)',      '2026-04-15 17:45:30'),
('sess_a09', 'open_checkout', 3,  'Утро в саду',      'M', 1, 229.00, 229.00, 1, 'Виктор (+375 29 388-15-02)',      '2026-04-15 17:47:00'),
('sess_a10', 'add',           1,  'Пудровый рассвет', 'L', 1, 228.00, 228.00, 1, 'Артём (+375 33 310-84-29)',       '2026-04-16 09:15:11'),
('sess_a10', 'add',           10, 'Дикая мята',       'M', 1, 159.00, 387.00, 2, 'Артём (+375 33 310-84-29)',       '2026-04-16 09:17:04'),
('sess_a10', 'open_checkout', 1,  'Пудровый рассвет', 'L', 1, 228.00, 387.00, 2, 'Артём (+375 33 310-84-29)',       '2026-04-16 09:18:22'),
('sess_a11', 'add',           2,  'Пионы в облаках',  'M', 1, 249.00, 249.00, 1, 'Алина (+375 33 641-09-82)',       '2026-04-16 11:02:45'),
('sess_a11', 'add',           6,  'Весенний вальс',   'M', 1, 139.00, 388.00, 2, 'Алина (+375 33 641-09-82)',       '2026-04-16 11:04:10'),
('sess_a11', 'open_checkout', 2,  'Пионы в облаках',  'M', 1, 249.00, 388.00, 2, 'Алина (+375 33 641-09-82)',       '2026-04-16 11:05:33'),
('sess_a12', 'add',           5,  'Голубая лагуна',   'L', 1, 269.00, 269.00, 1, 'Гость (Минск, Центр)',            '2026-04-16 12:20:14'),
('sess_a12', 'update',        5,  'Голубая лагуна',   'L', 2, 269.00, 538.00, 2, 'Гость (Минск, Центр)',            '2026-04-16 12:22:01'),
('sess_a13', 'add',           12, 'Тихий вечер',      'M', 1, 165.00, 165.00, 1, 'Юлия (+375 29 741-82-19)',        '2026-04-16 13:01:09'),
('sess_a13', 'add',           4,  'Солнечный ветер',  'M', 1, 149.00, 314.00, 2, 'Юлия (+375 29 741-82-19)',        '2026-04-16 13:02:50'),
('sess_a14', 'add',           8,  'Королевский сад',  'L', 1, 431.00, 431.00, 1, 'Екатерина (+375 33 605-19-44)',   '2026-04-16 13:40:00'),
('sess_a14', 'open_checkout', 8,  'Королевский сад',  'L', 1, 431.00, 431.00, 1, 'Екатерина (+375 33 605-19-44)',   '2026-04-16 13:42:15'),
('sess_a15', 'add',           9,  'Аврора',           'M', 1, 259.00, 259.00, 1, 'Дарья (+375 29 514-07-68)',       '2026-04-16 14:10:05'),
('sess_a15', 'add',           3,  'Утро в саду',      'M', 1, 229.00, 488.00, 2, 'Дарья (+375 29 514-07-68)',       '2026-04-16 14:11:48'),
('sess_a16', 'add',           7,  'Шёпот трав',       'M', 1, 179.00, 179.00, 1, 'Ольга (+375 44 712-90-33)',       '2026-04-16 14:35:20'),
('sess_a16', 'update',        7,  'Шёпот трав',       'L', 1, 242.00, 242.00, 1, 'Ольга (+375 44 712-90-33)',       '2026-04-16 14:36:12'),
('sess_a17', 'add',           1,  'Пудровый рассвет', 'M', 1, 169.00, 169.00, 1, 'Посетитель сайта #17',            '2026-04-16 15:00:04'),
('sess_a17', 'add',           2,  'Пионы в облаках',  'M', 1, 249.00, 418.00, 2, 'Посетитель сайта #17',            '2026-04-16 15:01:39'),
('sess_a17', 'open_checkout', 2,  'Пионы в облаках',  'M', 1, 249.00, 418.00, 2, 'Посетитель сайта #17',            '2026-04-16 15:03:00'),
('sess_a18', 'add',           11, 'Персиковый сатин', 'M', 1, 189.00, 189.00, 1, 'Андрей (+375 44 592-37-64)',      '2026-04-16 15:18:27'),
('sess_a18', 'add',           5,  'Голубая лагуна',   'M', 1, 199.00, 388.00, 2, 'Андрей (+375 44 592-37-64)',      '2026-04-16 15:19:55'),
('sess_a19', 'add',           6,  'Весенний вальс',   'L', 1, 188.00, 188.00, 1, 'Сергей (+375 44 789-41-06)',      '2026-04-16 15:40:10'),
('sess_a19', 'open_checkout', 6,  'Весенний вальс',   'L', 1, 188.00, 188.00, 1, 'Сергей (+375 44 789-41-06)',      '2026-04-16 15:41:44'),
('sess_a20', 'add',           12, 'Тихий вечер',      'L', 1, 223.00, 223.00, 1, 'Наталья (+375 29 339-12-87)',     '2026-04-16 15:55:00');

-- 3.12. Сотрудники и пользователи панели управления (10 записей)
-- Пароли основных аккаунтов: admin -> admin123, manager -> manager123
INSERT INTO admin_users (user_id, username, password_hash, full_name, role, is_active, last_login_at) VALUES
(1,  'admin',            SHA2('admin123', 256),   'Анна Верейская (Администратор)',          'admin',   1, '2026-04-20 17:30:00'),
(2,  'manager',          SHA2('manager123', 256), 'Марк Соколов (Старший менеджер)',         'manager', 1, '2026-04-20 17:40:00'),
(3,  'eva.florist',      SHA2('manager123', 256), 'Ева Лебедева (Флорист-декоратор)',        'manager', 1, '2026-04-20 15:10:00'),
(4,  'alina.shift',      SHA2('manager123', 256), 'Алина Морозова (Менеджер утренней смены)','manager', 1, '2026-04-20 12:00:00'),
(5,  'denis.logistics',  SHA2('manager123', 256), 'Денис Карпович (Координатор доставки)',   'manager', 1, '2026-04-20 16:45:00'),
(6,  'olga.corporate',   SHA2('manager123', 256), 'Ольга Семенова (Менеджер B2B-заказов)',   'manager', 1, '2026-04-19 18:20:00'),
(7,  'pavel.admin',      SHA2('admin123', 256),   'Павел Верейский (Технический директор)',  'admin',   1, '2026-04-19 20:00:00'),
(8,  'ksenia.wedding',   SHA2('manager123', 256), 'Ксения Глебова (Свадебный флорист)',      'manager', 1, '2026-04-18 17:00:00'),
(9,  'ivan.supply',      SHA2('manager123', 256), 'Иван Дорожкин (Менеджер поставок)',       'manager', 1, '2026-04-18 11:30:00'),
(10, 'daria.support',    SHA2('manager123', 256), 'Дарья Козлова (Оператор клиентского чата)','manager',1, '2026-04-20 17:00:00');

-- 3.13. Настройки магазина (12 записей)
INSERT INTO settings (setting_key, setting_value, title) VALUES
('shop_name',          'Культ цветов',                 'Название цветочной мастерской'),
('shop_address',       'г. Минск, ул. Зыбицкая, 12',   'Адрес мастерской'),
('shop_phone',         '+375 29 123-45-67',            'Контактный телефон'),
('shop_email',         'hello@kultcvetov.by',          'Электронная почта мастерской'),
('work_hours',         'Ежедневно 09:00–21:00',        'Режим работы мастерской'),
('free_delivery_from', '250',                          'Бесплатная доставка по Минску от (BYN)'),
('default_delivery',   '15',                           'Базовый тариф доставки по Минску (BYN)'),
('express_surcharge',  '15',                           'Доплата за срочную доставку за 1–2 часа (BYN)'),
('bonus_cashback_pct', '5',                            'Начисление бонусов с каждого заказа (%)'),
('freshness_warranty', '48 часов',                     'Гарантия свежести букета после доставки'),
('instagram_handle',   '@kult.cvetov',                 'Официальный аккаунт в Instagram'),
('assembly_time_min',  '120',                          'Стандартное время сборки букета (минут)');

-- 3.14. Журнал действий администратора и менеджеров (12 записей)
INSERT INTO admin_actions (username, role, action_type, entity_name, entity_id, details, created_at) VALUES
('admin',           'admin',   'init',          'database', 'kultcvetov_live', 'Инициализация базы данных цветочной мастерской',             '2026-04-10 09:00:00'),
('admin',           'admin',   'update_price',  'bouquets', '2',               'Сезонная цена на «Пионы в облаках»: 249.00 BYN',              '2026-04-12 10:15:00'),
('manager',         'manager', 'status_change', 'orders',   '28',              'Заказ KC-2026-0408 переведён в статус «completed»',          '2026-04-15 19:00:00'),
('manager',         'manager', 'status_change', 'orders',   '29',              'Заказ KC-2026-0409 передан курьеру (delivering)',             '2026-04-16 12:10:00'),
('manager',         'manager', 'status_change', 'orders',   '30',              'Заказ KC-2026-0410 передан на сборку (assembling)',           '2026-04-16 13:05:00'),
('admin',           'admin',   'stock_restock', 'bouquets', '6',               'Поставка голландских тюльпанов: +10 букетов на склад',        '2026-04-16 13:30:00'),
('eva.florist',     'manager', 'status_change', 'orders',   '33',              'Собран и отправлен заказ KC-2026-0413 «Лавандовый туман»',   '2026-04-17 09:50:00'),
('olga.corporate',  'manager', 'create_order',  'orders',   '36',              'Оформлен корпоративный заказ KC-2026-0416 для VIP-клиента',   '2026-04-17 15:05:00'),
('ivan.supply',     'manager', 'stock_restock', 'bouquets', '16',              'Приёмка поставки роз Pink Floyd Эквадор (+16 шт.)',           '2026-04-18 11:40:00'),
('admin',           'admin',   'create_bouquet','bouquets', '20',              'Добавлена композиция «Винтажный гербарий» в каталог',         '2026-04-19 10:20:00'),
('denis.logistics', 'manager', 'status_change', 'orders',   '45',              'Назначен курьер на заказ KC-2026-0425 (ул. Червякова, 55)',   '2026-04-20 17:05:00'),
('manager',         'manager', 'status_change', 'orders',   '46',              'Заказ KC-2026-0426 передан в сборку флористу',                '2026-04-20 17:10:00');

-- =====================================================================
-- 4. ПРЕДСТАВЛЕНИЯ (11 ПРЕДСТАВЛЕНИЙ VIEW)
-- =====================================================================

-- 4.1. Полная витрина каталога букетов со средним рейтингом и числом заказов
CREATE OR REPLACE VIEW v_catalog AS
SELECT
  b.bouquet_id,
  b.slug,
  b.name,
  b.tagline,
  c.slug        AS category_slug,
  c.name        AS category_name,
  ft.slug       AS flower_type_slug,
  ft.name       AS flower_type_name,
  b.price,
  b.old_price,
  b.stems,
  b.size_label,
  b.vase_life,
  COALESCE((
    SELECT GROUP_CONCAT(pc.color_name ORDER BY bp.palette_order SEPARATOR ', ')
    FROM bouquet_palette bp
    INNER JOIN palette_colors pc ON pc.color_id = bp.color_id
    WHERE bp.bouquet_id = b.bouquet_id
  ), '') AS palette,
  COALESCE((
    SELECT CONCAT('[', GROUP_CONCAT(JSON_QUOTE(pc.color_hex) ORDER BY bp.palette_order SEPARATOR ','), ']')
    FROM bouquet_palette bp
    INNER JOIN palette_colors pc ON pc.color_id = bp.color_id
    WHERE bp.bouquet_id = b.bouquet_id
  ), '[]') AS palette_hex_json,
  b.aroma,
  b.badge,
  b.featured,
  b.popularity,
  b.stock_qty,
  b.image_url,
  b.image_alt,
  b.description,
  COALESCE((
    SELECT CONCAT('[', GROUP_CONCAT(
      JSON_OBJECT('name', bc.component_name, 'count', bc.quantity_text, 'note', bc.note)
      ORDER BY bc.component_order SEPARATOR ','
    ), ']')
    FROM bouquet_components bc
    WHERE bc.bouquet_id = b.bouquet_id
  ), '[]') AS composition_json,
  b.care_text,
  CONCAT(
    c.slug,
    COALESCE((
      SELECT CONCAT(',', GROUP_CONCAT(c2.slug ORDER BY c2.sort_order SEPARATOR ','))
      FROM bouquet_occasions bo
      INNER JOIN categories c2 ON c2.category_id = bo.category_id
      WHERE bo.bouquet_id = b.bouquet_id
        AND bo.category_id <> b.category_id
    ), '')
  ) AS occasions_csv,
  b.is_active,
  COALESCE(ROUND(AVG(r.rating), 2), 5.00) AS avg_rating,
  COUNT(DISTINCT r.review_id)             AS reviews_count,
  COALESCE((SELECT SUM(oi.qty) FROM order_items oi WHERE oi.bouquet_id = b.bouquet_id), 0) AS times_ordered
FROM bouquets b
JOIN categories   c  ON c.category_id     = b.category_id
JOIN flower_types ft ON ft.flower_type_id = b.flower_type_id
LEFT JOIN reviews r  ON r.bouquet_id      = b.bouquet_id AND r.is_published = 1
GROUP BY b.bouquet_id;

-- 4.2. Детализация всех заказов с клиентом, зоной доставки и составом букетов
CREATE OR REPLACE VIEW v_order_details AS
SELECT
  o.order_id,
  o.order_number,
  o.created_at,
  o.status,
  c.client_id,
  c.full_name        AS client_name,
  c.phone            AS client_phone,
  c.email            AS client_email,
  o.recipient_name,
  o.recipient_phone,
  o.delivery_method,
  dz.name            AS zone_name,
  o.delivery_address,
  o.delivery_date,
  o.delivery_slot,
  o.payment_method,
  o.payment_status,
  o.is_anonymous,
  o.card_text,
  o.subtotal,
  o.delivery_fee,
  o.discount_amount,
  o.total,
  o.source,
  COUNT(oi.order_item_id) AS items_count,
  COALESCE(SUM(oi.qty), 0) AS bouquets_qty,
  GROUP_CONCAT(CONCAT(oi.bouquet_title, ' (', oi.size_code, ' ×', oi.qty, ')') SEPARATOR ', ') AS items_summary
FROM orders o
JOIN clients c         ON c.client_id = o.client_id
JOIN delivery_zones dz ON dz.zone_id  = o.zone_id
LEFT JOIN order_items oi ON oi.order_id = o.order_id
GROUP BY o.order_id;

-- 4.3. Статистика по клиентам (число заказов, LTV, средний чек, бонусы)
CREATE OR REPLACE VIEW v_client_stats AS
SELECT
  c.client_id,
  c.full_name,
  c.phone,
  c.email,
  c.city,
  c.bonus_points,
  c.discount_pct,
  COUNT(o.order_id)                       AS orders_count,
  COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN o.total ELSE 0 END), 0.00) AS total_spent,
  COALESCE(ROUND(AVG(CASE WHEN o.status <> 'cancelled' THEN o.total END), 2), 0.00) AS avg_check,
  MAX(o.created_at)                       AS last_order_at
FROM clients c
LEFT JOIN orders o ON o.client_id = c.client_id
GROUP BY c.client_id;

-- 4.4. Топ продаваемых букетов
CREATE OR REPLACE VIEW v_top_bouquets AS
SELECT
  b.bouquet_id,
  b.slug,
  b.name,
  c.name  AS category_name,
  ft.name AS flower_type_name,
  b.price,
  b.stock_qty,
  COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN oi.qty ELSE 0 END), 0)        AS sold_qty,
  COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN oi.line_total ELSE 0 END), 0) AS revenue,
  COUNT(DISTINCT CASE WHEN o.status <> 'cancelled' THEN o.order_id END)             AS orders_with_bouquet
FROM bouquets b
JOIN categories c    ON c.category_id     = b.category_id
JOIN flower_types ft ON ft.flower_type_id = b.flower_type_id
LEFT JOIN order_items oi ON oi.bouquet_id = b.bouquet_id
LEFT JOIN orders o       ON o.order_id    = oi.order_id
GROUP BY b.bouquet_id
ORDER BY revenue DESC;

-- 4.5. Выручка по категориям
CREATE OR REPLACE VIEW v_sales_by_category AS
SELECT
  c.category_id,
  c.slug,
  c.name AS category_name,
  COUNT(DISTINCT b.bouquet_id) AS bouquets_in_category,
  COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN oi.qty ELSE 0 END), 0)        AS sold_qty,
  COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN oi.line_total ELSE 0 END), 0) AS revenue
FROM categories c
LEFT JOIN bouquets b     ON b.category_id = c.category_id
LEFT JOIN order_items oi ON oi.bouquet_id = b.bouquet_id
LEFT JOIN orders o       ON o.order_id    = oi.order_id
GROUP BY c.category_id
ORDER BY revenue DESC;

-- 4.6. Помесячная выручка и средний чек
CREATE OR REPLACE VIEW v_monthly_revenue AS
SELECT
  DATE_FORMAT(o.created_at, '%Y-%m') AS period_ym,
  COUNT(o.order_id)                  AS orders_total,
  SUM(CASE WHEN o.status <> 'cancelled' THEN 1 ELSE 0 END)       AS orders_valid,
  SUM(CASE WHEN o.status = 'completed'  THEN 1 ELSE 0 END)       AS orders_completed,
  COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN o.total ELSE 0 END), 0.00) AS gross_revenue,
  COALESCE(ROUND(AVG(CASE WHEN o.status <> 'cancelled' THEN o.total END), 2), 0.00) AS avg_order_total
FROM orders o
GROUP BY DATE_FORMAT(o.created_at, '%Y-%m')
ORDER BY period_ym;

-- 4.7. Ежедневная выручка
CREATE OR REPLACE VIEW v_daily_revenue AS
SELECT
  DATE(o.created_at) AS order_day,
  COUNT(o.order_id)  AS orders_count,
  COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN o.total ELSE 0 END), 0.00) AS day_revenue,
  COALESCE(ROUND(AVG(CASE WHEN o.status <> 'cancelled' THEN o.total END), 2), 0.00) AS avg_check
FROM orders o
GROUP BY DATE(o.created_at)
ORDER BY order_day DESC;

-- 4.8. Контроль складских остатков
CREATE OR REPLACE VIEW v_low_stock AS
SELECT
  b.bouquet_id,
  b.slug,
  b.name,
  c.name AS category_name,
  b.price,
  b.stock_qty,
  CASE
    WHEN b.stock_qty <= 5  THEN 'Критический остаток'
    WHEN b.stock_qty <= 12 THEN 'Требует пополнения'
    ELSE 'В наличии'
  END AS stock_status
FROM bouquets b
JOIN categories c ON c.category_id = b.category_id
ORDER BY b.stock_qty ASC;

-- 4.9. Мониторинг активных корзин на сайте в реальном времени
CREATE OR REPLACE VIEW v_cart_activity AS
SELECT
  ce.event_id,
  ce.session_id,
  ce.event_type,
  ce.bouquet_id,
  COALESCE(ce.bouquet_title, b.name) AS bouquet_title,
  ce.size_code,
  ce.qty,
  ce.unit_price,
  ce.cart_total,
  ce.cart_count,
  ce.client_hint,
  ce.created_at
FROM cart_events ce
LEFT JOIN bouquets b ON b.bouquet_id = ce.bouquet_id
ORDER BY ce.event_id DESC;

-- 4.10. Сводка заказов по статусам (воронка заказов)
CREATE OR REPLACE VIEW v_order_status AS
SELECT
  o.status,
  COUNT(o.order_id)         AS orders_count,
  COALESCE(SUM(o.total), 0) AS total_amount,
  COALESCE(ROUND(AVG(o.total), 2), 0) AS avg_amount
FROM orders o
GROUP BY o.status;

-- 4.11. Публичные отзывы с привязкой к букету и клиенту
CREATE OR REPLACE VIEW v_reviews_public AS
SELECT
  r.review_id,
  r.author_name,
  r.rating,
  r.comment_text,
  r.created_at,
  b.bouquet_id,
  b.slug AS bouquet_slug,
  b.name AS bouquet_name,
  c.city AS client_city
FROM reviews r
LEFT JOIN bouquets b ON b.bouquet_id = r.bouquet_id
LEFT JOIN clients  c ON c.client_id  = r.client_id
WHERE r.is_published = 1
ORDER BY r.created_at DESC;

-- =====================================================================
-- 5. ХРАНИМЫЕ ПРОЦЕДУРЫ И ПОЛЬЗОВАТЕЛЬСКИЕ ФУНКЦИИ
-- =====================================================================

DELIMITER $$

-- 5.1. Функция расчета цены букета по размеру S / M / L
CREATE FUNCTION fn_price_by_size(p_bouquet_id INT, p_size CHAR(1))
RETURNS DECIMAL(10,2)
DETERMINISTIC
READS SQL DATA
BEGIN
  DECLARE v_price DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_mult  DECIMAL(4,2)  DEFAULT 1.00;

  SELECT price INTO v_price FROM bouquets WHERE bouquet_id = p_bouquet_id;
  SELECT COALESCE(price_mult, 1.00) INTO v_mult
    FROM bouquet_sizes
   WHERE bouquet_id = p_bouquet_id AND size_code = p_size
   LIMIT 1;

  RETURN ROUND(v_price * v_mult, 0);
END$$

-- 5.2. Функция определения уровня лояльности клиента по сумме покупок
CREATE FUNCTION fn_client_level(p_client_id INT)
RETURNS VARCHAR(30)
DETERMINISTIC
READS SQL DATA
BEGIN
  DECLARE v_spent DECIMAL(10,2) DEFAULT 0.00;

  SELECT COALESCE(SUM(total), 0.00) INTO v_spent
    FROM orders
   WHERE client_id = p_client_id AND status <> 'cancelled';

  IF v_spent >= 1000 THEN
    RETURN 'Платиновый (10%)';
  ELSEIF v_spent >= 500 THEN
    RETURN 'Золотой (7%)';
  ELSEIF v_spent >= 250 THEN
    RETURN 'Серебряный (5%)';
  ELSE
    RETURN 'Базовый (3%)';
  END IF;
END$$

-- 5.3. Хранимая процедура быстрого создания заказа с одной позицией
CREATE PROCEDURE sp_add_order(
  IN p_full_name       VARCHAR(140),
  IN p_phone           VARCHAR(32),
  IN p_address         VARCHAR(255),
  IN p_delivery_method VARCHAR(20),
  IN p_payment_method  VARCHAR(20),
  IN p_card_text       VARCHAR(500),
  IN p_bouquet_id      INT,
  IN p_size_code       CHAR(1),
  IN p_qty             INT
)
BEGIN
  DECLARE v_client_id INT;
  DECLARE v_order_id  INT;
  DECLARE v_order_num VARCHAR(32);
  DECLARE v_title     VARCHAR(140);
  DECLARE v_uprice    DECIMAL(10,2);

  SELECT client_id INTO v_client_id FROM clients WHERE phone = p_phone LIMIT 1;
  IF v_client_id IS NULL THEN
    INSERT INTO clients (full_name, phone, address)
    VALUES (p_full_name, p_phone, p_address);
    SET v_client_id = LAST_INSERT_ID();
  END IF;

  SET v_order_num = CONCAT('KC-', DATE_FORMAT(NOW(), '%Y-%m%d-'), LPAD(FLOOR(RAND()*900+100), 3, '0'));

  INSERT INTO orders (
    order_number, client_id, zone_id, recipient_name, recipient_phone,
    delivery_method, delivery_address, delivery_date, delivery_slot,
    card_text, payment_method, status, source
  ) VALUES (
    v_order_num, v_client_id, IF(p_delivery_method='pickup', 10, 1),
    p_full_name, p_phone, p_delivery_method, p_address, CURDATE(),
    'Ближайшее (2 часа)', p_card_text, p_payment_method, 'new', 'site'
  );
  SET v_order_id = LAST_INSERT_ID();

  SELECT name INTO v_title FROM bouquets WHERE bouquet_id = p_bouquet_id;
  SET v_uprice = fn_price_by_size(p_bouquet_id, p_size_code);

  INSERT INTO order_items (order_id, bouquet_id, size_code, bouquet_title, unit_price, qty, line_total)
  VALUES (v_order_id, p_bouquet_id, p_size_code, v_title, v_uprice, p_qty, v_uprice * p_qty);

  SELECT * FROM v_order_details WHERE order_id = v_order_id;
END$$

-- 5.4. Хранимая процедура отчета о выручке за указанный год
CREATE PROCEDURE sp_monthly_revenue(IN p_year INT)
BEGIN
  SELECT
    DATE_FORMAT(o.created_at, '%Y-%m') AS month_period,
    COUNT(o.order_id)                  AS total_orders,
    SUM(CASE WHEN o.status <> 'cancelled' THEN o.total ELSE 0 END) AS revenue_byn,
    ROUND(AVG(CASE WHEN o.status <> 'cancelled' THEN o.total END), 2) AS avg_check_byn
  FROM orders o
  WHERE YEAR(o.created_at) = p_year
  GROUP BY DATE_FORMAT(o.created_at, '%Y-%m')
  ORDER BY month_period;
END$$

-- 5.5. Хранимая процедура получения истории заказов клиента по номеру телефона
CREATE PROCEDURE sp_client_orders(IN p_phone VARCHAR(32))
BEGIN
  SELECT
    o.order_number,
    o.created_at,
    o.status,
    o.delivery_method,
    o.total,
    GROUP_CONCAT(CONCAT(oi.bouquet_title, ' (', oi.size_code, ' ×', oi.qty, ')') SEPARATOR ', ') AS bouquets
  FROM orders o
  JOIN clients c ON c.client_id = o.client_id
  LEFT JOIN order_items oi ON oi.order_id = o.order_id
  WHERE c.phone LIKE CONCAT('%', p_phone, '%')
  GROUP BY o.order_id
  ORDER BY o.created_at DESC;
END$$

DELIMITER ;

-- =====================================================================
-- 6. ПОЛЬЗОВАТЕЛИ И ПРАВА ДОСТУПА СУБД (2 РОЛИ С РАЗНЫМИ ПРАВАМИ GRANT)
-- =====================================================================

-- 6.1. Роль администратора базы данных (полные права на чтение, модификацию и выполнение процедур)
CREATE ROLE IF NOT EXISTS 'role_kult_admin';
GRANT SELECT, INSERT, UPDATE, DELETE, EXECUTE, SHOW VIEW
   ON kultcvetov_live.* TO 'role_kult_admin';

-- 6.2. Роль менеджера заказов (чтение всех таблиц и представлений, работа с заказами,
--      позициями, клиентами и корзинами без права удаления товаров и настроек)
CREATE ROLE IF NOT EXISTS 'role_kult_manager';
GRANT SELECT, SHOW VIEW ON kultcvetov_live.* TO 'role_kult_manager';
GRANT INSERT, UPDATE ON kultcvetov_live.orders TO 'role_kult_manager';
GRANT INSERT, UPDATE ON kultcvetov_live.order_items TO 'role_kult_manager';
GRANT INSERT, UPDATE ON kultcvetov_live.order_status_history TO 'role_kult_manager';
GRANT INSERT, UPDATE ON kultcvetov_live.clients TO 'role_kult_manager';
GRANT INSERT, UPDATE ON kultcvetov_live.reviews TO 'role_kult_manager';
GRANT INSERT ON kultcvetov_live.admin_actions TO 'role_kult_manager';
GRANT EXECUTE ON PROCEDURE kultcvetov_live.sp_add_order TO 'role_kult_manager';
GRANT EXECUTE ON PROCEDURE kultcvetov_live.sp_client_orders TO 'role_kult_manager';

-- Создание пользователей СУБД и назначение им ролей
CREATE USER IF NOT EXISTS 'kult_admin_db'@'localhost' IDENTIFIED BY 'AdminPass2026!';
CREATE USER IF NOT EXISTS 'kult_manager_db'@'localhost' IDENTIFIED BY 'ManagerPass2026!';
GRANT 'role_kult_admin' TO 'kult_admin_db'@'localhost';
GRANT 'role_kult_manager' TO 'kult_manager_db'@'localhost';
SET DEFAULT ROLE ALL TO 'kult_admin_db'@'localhost', 'kult_manager_db'@'localhost';
FLUSH PRIVILEGES;

-- =====================================================================
-- 7. НАБОР ЗАПРОСОВ ДЛЯ ПРОВЕРКИ И РАЗДЕЛА 3.2 КУРСОВОГО ПРОЕКТА
--    (15 ЗАПРОСОВ SELECT + INSERT, UPDATE, DELETE)
-- =====================================================================

-- Запрос 1 (WHERE + ORDER BY): Активные букеты дороже 180 BYN по убыванию популярности
SELECT bouquet_id, name, price, stems, stock_qty, popularity
FROM bouquets
WHERE is_active = 1 AND price >= 180.00
ORDER BY popularity DESC, price DESC;

-- Запрос 2 (JOIN 3 таблиц): Каталог букетов с названием категории и типа цветов
SELECT b.bouquet_id, b.name AS bouquet_name, c.name AS category_name,
       ft.name AS flower_type, b.price, b.stock_qty
FROM bouquets b
INNER JOIN categories c ON c.category_id = b.category_id
INNER JOIN flower_types ft ON ft.flower_type_id = b.flower_type_id
ORDER BY c.sort_order, b.price;

-- Запрос 3 (JOIN 3 таблиц + фильтрация по статусу): Текущие заказы в работе (new, confirmed, assembling, delivering)
SELECT o.order_number, c.full_name AS client_name, c.phone,
       dz.name AS delivery_zone, o.status, o.total, o.created_at
FROM orders o
INNER JOIN clients c ON c.client_id = o.client_id
INNER JOIN delivery_zones dz ON dz.zone_id = o.zone_id
WHERE o.status IN ('new', 'confirmed', 'assembling', 'delivering')
ORDER BY o.created_at DESC;

-- Запрос 4 (LEFT JOIN): Все клиенты и количество их заказов (включая клиентов без завершенных заказов)
SELECT c.client_id, c.full_name, c.phone, c.city,
       COUNT(o.order_id) AS orders_count,
       COALESCE(SUM(o.total), 0.00) AS total_spent
FROM clients c
LEFT JOIN orders o ON o.client_id = c.client_id AND o.status <> 'cancelled'
GROUP BY c.client_id, c.full_name, c.phone, c.city
ORDER BY total_spent DESC;

-- Запрос 5 (LEFT JOIN): Букеты и их опубликованные отзывы (включая букеты, у которых пока нет отзывов)
SELECT b.bouquet_id, b.name, b.price,
       COUNT(r.review_id) AS reviews_qty,
       COALESCE(ROUND(AVG(r.rating), 2), 5.00) AS avg_rating
FROM bouquets b
LEFT JOIN reviews r ON r.bouquet_id = b.bouquet_id AND r.is_published = 1
GROUP BY b.bouquet_id, b.name, b.price
ORDER BY reviews_qty DESC, b.popularity DESC;

-- Запрос 6 (GROUP BY + агрегатные функции COUNT, SUM, AVG, MIN, MAX): Аналитика заказов по зонам доставки
SELECT dz.name AS zone_name,
       COUNT(o.order_id) AS orders_count,
       SUM(o.total) AS total_revenue,
       ROUND(AVG(o.total), 2) AS avg_order_check,
       MIN(o.total) AS min_order_check,
       MAX(o.total) AS max_order_check
FROM delivery_zones dz
INNER JOIN orders o ON o.zone_id = dz.zone_id
WHERE o.status <> 'cancelled'
GROUP BY dz.zone_id, dz.name
ORDER BY total_revenue DESC;

-- Запрос 7 (GROUP BY + HAVING): Категории букетов, выручка по которым превышает 1000 BYN
SELECT c.name AS category_name,
       COUNT(DISTINCT o.order_id) AS orders_count,
       SUM(oi.qty) AS bouquets_sold,
       SUM(oi.line_total) AS category_revenue
FROM categories c
INNER JOIN bouquets b ON b.category_id = c.category_id
INNER JOIN order_items oi ON oi.bouquet_id = b.bouquet_id
INNER JOIN orders o ON o.order_id = oi.order_id
WHERE o.status <> 'cancelled'
GROUP BY c.category_id, c.name
HAVING SUM(oi.line_total) > 1000.00
ORDER BY category_revenue DESC;

-- Запрос 8 (GROUP BY + HAVING): Постоянные клиенты, совершившие 3 и более заказов
SELECT c.client_id, c.full_name, c.phone,
       COUNT(o.order_id) AS orders_count,
       SUM(o.total) AS total_spent,
       c.bonus_points
FROM clients c
INNER JOIN orders o ON o.client_id = c.client_id
WHERE o.status <> 'cancelled'
GROUP BY c.client_id, c.full_name, c.phone, c.bonus_points
HAVING COUNT(o.order_id) >= 3
ORDER BY total_spent DESC;

-- Запрос 9 (Вложенный подзапрос): Букеты, цена которых выше средней цены по всему каталогу
SELECT b.bouquet_id, b.name, b.price, b.stems,
       (SELECT GROUP_CONCAT(pc.color_name ORDER BY bp.palette_order SEPARATOR ', ')
        FROM bouquet_palette bp
        INNER JOIN palette_colors pc ON pc.color_id = bp.color_id
        WHERE bp.bouquet_id = b.bouquet_id) AS palette
FROM bouquets b
WHERE b.price > (SELECT AVG(price) FROM bouquets WHERE is_active = 1)
ORDER BY b.price DESC;

-- Запрос 10 (Вложенный подзапрос с IN): Клиенты, заказывавшие букет «Пионы в облаках»
SELECT client_id, full_name, phone, city, bonus_points
FROM clients
WHERE client_id IN (
  SELECT DISTINCT o.client_id
  FROM orders o
  INNER JOIN order_items oi ON oi.order_id = o.order_id
  INNER JOIN bouquets b ON b.bouquet_id = oi.bouquet_id
  WHERE b.slug = 'piony-v-oblakah' AND o.status <> 'cancelled'
)
ORDER BY full_name;

-- Запрос 11 (Работа со строками LIKE): Поиск букетов, содержащих в названии или составе розы или эвкалипт
SELECT b.bouquet_id, b.name, b.tagline, b.price, b.aroma
FROM bouquets b
WHERE b.name LIKE '%роз%'
   OR b.tagline LIKE '%роз%'
   OR b.tagline LIKE '%эвкалипт%'
   OR EXISTS (
        SELECT 1 FROM bouquet_components bc
        WHERE bc.bouquet_id = b.bouquet_id
          AND (bc.component_name LIKE '%Эвкалипт%' OR bc.component_name LIKE '%роз%')
      )
ORDER BY b.popularity DESC;

-- Запрос 12 (Работа со строками LIKE по клиентам): Поиск клиентов из Минска с телефоном кода +375 29
SELECT client_id, full_name, phone, email, address
FROM clients
WHERE city = 'Минск' AND phone LIKE '+375 29%'
ORDER BY full_name;

-- Запрос 13 (Агрегация по способам оплаты): Распределение выручки по способам оплаты (card, erip, cash)
SELECT payment_method,
       COUNT(order_id) AS orders_count,
       SUM(total) AS total_amount,
       ROUND(AVG(total), 2) AS avg_amount
FROM orders
WHERE status <> 'cancelled'
GROUP BY payment_method
ORDER BY total_amount DESC;

-- Запрос 14 (Использование пользовательской функции fn_client_level): Рейтинг клиентов с расчетом уровня лояльности
SELECT c.client_id, c.full_name, c.phone,
       c.bonus_points,
       fn_client_level(c.client_id) AS loyalty_tier
FROM clients c
ORDER BY c.bonus_points DESC
LIMIT 10;

-- Запрос 15 (Сложный аналитический запрос по месяцам): Динамика заказов и выручки по месяцам 2026 года
SELECT DATE_FORMAT(created_at, '%Y-%m') AS month_2026,
       COUNT(order_id) AS orders_total,
       SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_orders,
       SUM(CASE WHEN status <> 'cancelled' THEN total ELSE 0 END) AS revenue_byn
FROM orders
GROUP BY DATE_FORMAT(created_at, '%Y-%m')
ORDER BY month_2026;

-- =====================================================================
-- 8. ПРИМЕРЫ ЗАПРОСОВ НА ИЗМЕНЕНИЕ ДАННЫХ (INSERT, UPDATE, DELETE)
--    (Демонстрационные транзакции для раздела 3.2 пояснительной записки)
-- =====================================================================

-- 8.1. Запрос INSERT: Добавление нового отзыва клиента о букете «Королевский сад»
-- INSERT INTO reviews (client_id, bouquet_id, author_name, rating, comment_text, is_published)
-- VALUES (5, 8, 'Екатерина Белова', 5, 'Великолепная сборка и свежайшие розы Дэвида Остина!', 1);

-- 8.2. Запрос UPDATE: Пополнение складского остатка и обновление популярности букета «Пудровый рассвет»
-- UPDATE bouquets
--    SET stock_qty = stock_qty + 5,
--        popularity = LEAST(100, popularity + 1)
--  WHERE slug = 'pudrovy-rassvet';

-- 8.3. Запрос DELETE: Удаление устаревших событий очистки корзины с нулевой суммой
-- DELETE FROM cart_events
--  WHERE event_type = 'remove' AND cart_total = 0.00 AND created_at < '2026-04-01 00:00:00';
