#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Культ цветов — сервер интернет-магазина и панели управления (Администратор / Менеджер).
Поддерживает:
  1) Прямое подключение к MySQL (127.0.0.1:3306, база kultcvetov_live) с автоинициализацией
     и автообновлением из database/kultcvetov_live.sql.
  2) Автоматический бесшовный переход на локальный движок SQLite (database/kultcvetov_live.db),
     построенный из того же скрипта database/kultcvetov_live.sql (все 19 таблиц, 11 VIEW,
     6 триггеров), если служба MySQL на текущем ПК не запущена.
  3) Синхронизацию в реальном времени (/api/sync-version) между публичным сайтом (8780),
     панелью администратора и панелью менеджера (8781).
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
import mimetypes
import os
import random
import re
import shutil
import sqlite3
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

try:
    import pymysql
    import pymysql.cursors
    HAS_PYMYSQL = True
except Exception:
    HAS_PYMYSQL = False

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
_LOCAL_SITE_DIR = os.path.join(PROJECT_DIR, 'Рабочий сайт и БД')
# Локальная структура: server.py рядом с папкой «Рабочий сайт и БД».
# Структура репозитория/хостинга: server.py лежит прямо в корне сайта.
ROOT_DIR = _LOCAL_SITE_DIR if os.path.isdir(_LOCAL_SITE_DIR) else PROJECT_DIR
ADMIN_DIR = os.path.join(ROOT_DIR, 'admin')
DB_DIR = os.path.join(ROOT_DIR, 'database')
SQL_PATH = os.path.join(DB_DIR, 'kultcvetov_live.sql')
SQLITE_PATH = os.path.join(DB_DIR, 'kultcvetov_live.db')
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
from normalization import migrate_mysql_connection, migrate_sqlite_connection

DB_CONFIG = {
    'host': os.environ.get('KC_DB_HOST', '127.0.0.1'),
    'port': int(os.environ.get('KC_DB_PORT', '3306')),
    'user': os.environ.get('KC_DB_USER', 'root'),
    'password': os.environ.get('KC_DB_PASSWORD', '1111'),
    'database': os.environ.get('KC_DB_NAME', 'kultcvetov_live'),
    'charset': 'utf8mb4',
    'collation': 'utf8mb4_unicode_ci',
    'autocommit': True,
    'cursorclass': pymysql.cursors.DictCursor if HAS_PYMYSQL else None,
}

CLOUD_PORT = os.environ.get('PORT')
SINGLE_PORT_MODE = bool(CLOUD_PORT)
if SINGLE_PORT_MODE:
    SITE_PORT = int(CLOUD_PORT)
    ADMIN_PORT = SITE_PORT
else:
    SITE_PORT = int(os.environ.get('KC_SITE_PORT', '8780'))
    ADMIN_PORT = int(os.environ.get('KC_ADMIN_PORT', '8781'))
SERVER_HOST = os.environ.get('KC_HOST') or ('0.0.0.0' if SINGLE_PORT_MODE else '127.0.0.1')

DB_ENGINE = 'mysql'  # 'mysql' или 'sqlite'
SQLITE_LOCK = threading.RLock()

# Глобальный счетчик ревизий БД для real-time синхронизации всех открытых вкладок
SYNC_LOCK = threading.Lock()
SYNC_STATE = {
    'version': int(time.time() * 1000),
    'rev': int(time.time() * 1000),
    'last_event': 'init',
    'updated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
}

SESSIONS = {}

# Защита от подбора пароля: после 3 неудач вход блокируется на 30 секунд.
# Состояние хранится в таблице login_attempts, поэтому не сбрасывается
# при обновлении страницы или перезапуске браузера.
LOCK_AFTER_ATTEMPTS = 3
LOCK_SECONDS = 30
STAFF_LOGIN_SCOPE = 'staff'
CLIENT_LOGIN_SCOPE = 'client'

DEMO_CLIENT_LOGIN = 'client'
DEMO_CLIENT_PASSWORD = 'client123'

OCCASION_LABELS = {
    'love': 'Романтика',
    'birthday': 'День рождения',
    'wedding': 'Свадьба',
    'thanks': 'Благодарность',
    'just': 'Без повода',
    'anniversary': 'Юбилей',
    'newborn': 'Выписка из роддома',
    'corporate': 'Корпоративный подарок',
    'housewarming': 'Новоселье',
    'date': 'Первое свидание',
}


SIZE_CODE_ALIASES = {
    'S': 'S', 'SMALL': 'S', 'MINI': 'S', 'КОМПАКТ': 'S', 'КОМПАКТНЫЙ': 'S',
    'M': 'M', 'MEDIUM': 'M', 'CLASSIC': 'M', 'КЛАССИКА': 'M', 'СТАНДАРТ': 'M',
    'L': 'L', 'LARGE': 'L', 'GRAND': 'L', 'LUX': 'L', 'XL': 'L', 'ЩЕДРЫЙ': 'L', 'ГРАНД': 'L',
}


def normalize_size_code(value, default='M'):
    """Приводит размер букета с сайта или из панели к коду S/M/L из таблицы bouquet_sizes."""
    raw = str(value or '').strip().upper()
    if not raw:
        return default
    if raw in SIZE_CODE_ALIASES:
        return SIZE_CODE_ALIASES[raw]
    return SIZE_CODE_ALIASES.get(raw[:1], default)


BY_PHONE_CODES = frozenset(('15', '16', '17', '21', '22', '23', '25', '29', '33', '44'))
BY_PHONE_ERROR = 'Укажите белорусский номер телефона в формате +375 (29) 123-45-67.'


def normalize_by_phone(value):
    """Проверяет белорусский номер и возвращает его в едином формате +375 XX XXX-XX-XX."""
    raw = str(value or '').strip()
    if not raw:
        return None
    digits = re.sub(r'\D', '', raw)
    if digits.startswith('375'):
        national = digits[3:]
    elif digits.startswith('80') and len(digits) > 9:
        national = digits[2:]
    elif digits.startswith('0'):
        national = digits.lstrip('0')
    else:
        national = digits
    if national.startswith('80') and len(national) > 9:
        national = national[2:]
    if national.startswith('0'):
        national = national.lstrip('0')
    if len(national) != 9 or national[:2] not in BY_PHONE_CODES:
        return None
    return f"+375 {national[:2]} {national[2:5]}-{national[5:7]}-{national[7:9]}"


def describe_db_error(error):
    """Достаёт понятный текст из ошибки базы, вызванной триггером или ограничением."""
    raw = str(error)
    quoted = re.search(r"\((\d+),\s*['\"](.+?)['\"]\)", raw, re.S)
    if quoted:
        raw = quoted.group(2)
    if 'Цена букета' in raw:
        return 'Цена букета должна быть больше нуля'
    if 'stock_qty' in raw and ('CHECK' in raw or 'constraint' in raw.lower()):
        return 'Остаток не может быть отрицательным'
    if 'UNIQUE constraint failed: bouquets.slug' in raw:
        return 'Букет с таким кодом уже есть в каталоге'
    return raw


def bump_sync(event_name='update'):
    with SYNC_LOCK:
        v = int(time.time() * 1000)
        SYNC_STATE['version'] = v
        SYNC_STATE['rev'] = v
        SYNC_STATE['last_event'] = event_name
        SYNC_STATE['updated_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        return dict(SYNC_STATE)


def get_sync_state():
    with SYNC_LOCK:
        return dict(SYNC_STATE)


def json_default(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, (datetime, date)):
        return obj.isoformat(sep=' ') if isinstance(obj, datetime) else obj.isoformat()
    return str(obj)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def fmt_dt(value):
    """Единый формат даты-времени для MySQL и SQLite."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime('%Y-%m-%d %H:%M:%S')
    if isinstance(value, date):
        return value.strftime('%Y-%m-%d')
    return str(value)


def parse_dt(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def seconds_left(locked_until):
    locked = parse_dt(locked_until)
    if not locked:
        return 0
    return max(0, int((locked - datetime.now()).total_seconds()))


def get_login_state(conn, username, scope):
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM login_attempts WHERE username = %s AND role = %s LIMIT 1",
        (username, scope),
    )
    row = cur.fetchone()
    cur.close()
    return row


def register_failed_login(conn, username, scope):
    """Увеличивает счётчик неудач и при достижении лимита ставит блокировку."""
    row = get_login_state(conn, username, scope)
    now = datetime.now()
    failed = int((row or {}).get('failed_count') or 0) + 1
    locked = now + timedelta(seconds=LOCK_SECONDS) if failed >= LOCK_AFTER_ATTEMPTS else None
    cur = conn.cursor()
    if row:
        cur.execute(
            """UPDATE login_attempts
                  SET failed_count = %s, last_failed_at = %s, locked_until = %s, updated_at = %s
                WHERE attempt_id = %s""",
            (failed, fmt_dt(now), fmt_dt(locked), fmt_dt(now), row['attempt_id']),
        )
    else:
        cur.execute(
            """INSERT INTO login_attempts
               (username, role, failed_count, last_failed_at, locked_until, updated_at)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (username, scope, failed, fmt_dt(now), fmt_dt(locked), fmt_dt(now)),
        )
    cur.close()
    conn.commit()
    return failed, locked


def clear_login_attempts(conn, username, scope):
    cur = conn.cursor()
    cur.execute(
        "DELETE FROM login_attempts WHERE username = %s AND role = %s",
        (username, scope),
    )
    cur.close()
    conn.commit()


def login_status_payload(conn, username, scope):
    if not username:
        return {
            'locked': False,
            'seconds_left': 0,
            'failed_count': 0,
            'attempts_left': LOCK_AFTER_ATTEMPTS,
        }
    row = get_login_state(conn, username, scope)
    left = seconds_left((row or {}).get('locked_until'))
    failed = int((row or {}).get('failed_count') or 0)
    if left <= 0 and failed >= LOCK_AFTER_ATTEMPTS:
        # Блокировка истекла — счётчик можно начинать заново.
        clear_login_attempts(conn, username, scope)
        failed = 0
    return {
        'locked': left > 0,
        'seconds_left': left,
        'failed_count': failed,
        'attempts_left': max(0, LOCK_AFTER_ATTEMPTS - failed),
    }


DB_TRIGGERS = [
    {
        'name': 'trg_order_items_ai',
        'event': 'после добавления позиции заказа',
        'title': 'Пересчёт заказа, склада и бонусов',
        'description': 'После добавления позиции пересчитывает сумму заказа, доставку и итог, списывает количество букета со склада, повышает популярность и начисляет клиенту 5% бонусов.',
    },
    {
        'name': 'trg_order_items_au',
        'event': 'после изменения позиции заказа',
        'title': 'Пересчёт заказа и корректировка склада',
        'description': 'При изменении количества, цены или букета позиции заново считает сумму, доставку и итог заказа, возвращает или списывает разницу остатка и корректирует бонусы клиента.',
    },
    {
        'name': 'trg_order_items_ad',
        'event': 'после удаления позиции заказа',
        'title': 'Возврат букета на склад',
        'description': 'При удалении позиции возвращает количество букета на склад, пересчитывает итог заказа и списывает начисленные за позицию бонусы.',
    },
    {
        'name': 'trg_orders_status_au',
        'event': 'после изменения статуса заказа',
        'title': 'История статусов заказа',
        'description': 'При смене статуса заказа автоматически добавляет запись в историю статусов с прежним и новым значением.',
    },
    {
        'name': 'trg_bouquets_bu',
        'event': 'перед изменением букета',
        'title': 'Запрет нулевой цены',
        'description': 'Не позволяет сохранить букет с ценой 0 или меньше; отрицательный остаток дополнительно запрещён ограничением CHECK таблицы.',
    },
    {
        'name': 'trg_reviews_bi',
        'event': 'перед добавлением отзыва',
        'title': 'Ограничение рейтинга 1–5',
        'description': 'Контролирует рейтинг отзыва в диапазоне 1–5; в MySQL триггер приводит значение к допустимым границам до проверки CHECK.',
    },
]

DB_PROCEDURES = [
    {
        'name': 'sp_add_order',
        'title': 'Быстрое создание заказа',
        'description': 'Создаёт клиента (если его ещё нет), заказ и одну позицию, рассчитывает цену функцией fn_price_by_size и запускает триггеры пересчёта заказа, склада и бонусов.',
        'params': 'ФИО, телефон, адрес, способ доставки, оплата, открытка, букет, размер, количество',
    },
    {
        'name': 'sp_monthly_revenue',
        'title': 'Выручка по месяцам',
        'description': 'Возвращает количество заказов, выручку и средний чек по месяцам за указанный год.',
        'params': 'год',
    },
    {
        'name': 'sp_client_orders',
        'title': 'История заказов клиента',
        'description': 'Возвращает заказы клиента по номеру телефона с перечнем букетов.',
        'params': 'телефон',
    },
]

DB_FUNCTIONS = [
    {
        'name': 'fn_price_by_size',
        'title': 'Цена букета по размеру',
        'description': 'Возвращает цену букета с учётом множителя размера: маленький, средний или большой.',
    },
    {
        'name': 'fn_client_level',
        'title': 'Уровень лояльности клиента',
        'description': 'Определяет уровень клиента по сумме покупок: базовый, серебряный, золотой или платиновый.',
    },
]

DB_ROLES = [
    {
        'role': 'Администратор',
        'login': 'admin / admin123',
        'rights': 'Полный доступ: заказы, букеты, клиенты, отзывы, настройки, журнал действий, проверка триггеров и процедур.',
    },
    {
        'role': 'Менеджер',
        'login': 'manager / manager123',
        'rights': 'Заказы, корзины, клиенты и каталог. Настройки, журнал и удаление букетов недоступны.',
    },
    {
        'role': 'Клиент',
        'login': 'client / client123',
        'rights': 'Личный кабинет, свои заказы и бонусы. Доступ к панели и журналу администратора запрещён.',
    },
]


# =====================================================================
# АДАПТЕР БАЗЫ ДАННЫХ (MYSQL + АВТОМАТИЧЕСКОЕ ЗЕРКАЛО SQLITE)
# =====================================================================

class SQLiteDictCursor:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.cur = conn.cursor()
        self.lastrowid = None
        self.rowcount = 0

    def _translate_sql(self, sql: str) -> str:
        s = sql.strip()
        # Перевод плейсхолдеров %s -> ?
        s = s.replace('%s', '?')
        s = re.sub(r'\bGREATEST\s*\(', 'MAX(', s, flags=re.IGNORECASE)
        s = re.sub(r'\bLEAST\s*\(', 'MIN(', s, flags=re.IGNORECASE)
        s = re.sub(r'\bNOW\s*\(\s*\)', "datetime('now','localtime')", s, flags=re.IGNORECASE)
        s = re.sub(r'\bCURDATE\s*\(\s*\)', "date('now','localtime')", s, flags=re.IGNORECASE)
        s = re.sub(
            r"DATE_FORMAT\s*\(\s*([^,]+?)\s*,\s*'%Y-%m'\s*\)",
            r"strftime('%Y-%m', \1)",
            s,
            flags=re.IGNORECASE,
        )
        s = re.sub(
            r"GROUP_CONCAT\s*\(\s*CONCAT\s*\(([^)]+)\)\s+SEPARATOR\s+', '\s*\)",
            lambda m: "GROUP_CONCAT(" + " || ".join(p.strip() for p in m.group(1).split(',')) + ", ', ')",
            s,
            flags=re.IGNORECASE,
        )
        return s

    def execute(self, sql: str, params=()):
        q = self._translate_sql(sql)
        if params is None:
            params = ()
        elif not isinstance(params, (list, tuple)):
            params = (params,)
        with SQLITE_LOCK:
            self.cur.execute(q, tuple(params))
            self.lastrowid = self.cur.lastrowid
            self.rowcount = self.cur.rowcount
        return self.rowcount

    def fetchone(self):
        row = self.cur.fetchone()
        if row is None:
            return None
        return dict(row)

    def fetchall(self):
        return [dict(r) for r in self.cur.fetchall()]

    def close(self):
        self.cur.close()


class SQLiteConnectionWrapper:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=30.0)
        self.conn.row_factory = sqlite3.Row
        self.conn.create_function('SHA2', 2, lambda txt, bits: sha256_hex(str(txt or '')))
        self.conn.create_function(' fn_price_by_size', 2, self._fn_price_by_size)
        self.conn.create_function('fn_price_by_size', 2, self._fn_price_by_size)
        self.conn.create_function('fn_client_level', 1, self._fn_client_level)
        self.conn.execute('PRAGMA foreign_keys = ON;')

    def _fn_price_by_size(self, bouquet_id, size_code):
        cur = self.conn.cursor()
        cur.execute('SELECT price FROM bouquets WHERE bouquet_id = ?', (bouquet_id,))
        r1 = cur.fetchone()
        if not r1:
            return 0.0
        cur.execute(
            'SELECT price_mult FROM bouquet_sizes WHERE bouquet_id = ? AND size_code = ? LIMIT 1',
            (bouquet_id, size_code),
        )
        r2 = cur.fetchone()
        mult = float(r2[0]) if r2 else 1.0
        base = float(r1[0])
        if abs(mult - 1.0) < 1e-9:
            return base
        # Округление до 5 BYN — так же, как считает цена на витрине.
        return float(round(base * mult / 5) * 5)

    def _fn_client_level(self, client_id):
        cur = self.conn.cursor()
        cur.execute(
            "SELECT COALESCE(SUM(total), 0) FROM orders WHERE client_id = ? AND status <> 'cancelled'",
            (client_id,),
        )
        r = cur.fetchone()
        spent = float(r[0]) if r and r[0] is not None else 0.0
        if spent >= 1000:
            return 'Платиновый (10%)'
        if spent >= 500:
            return 'Золотой (7%)'
        if spent >= 250:
            return 'Серебряный (5%)'
        return 'Базовый (3%)'

    def cursor(self):
        return SQLiteDictCursor(self.conn)

    def commit(self):
        with SQLITE_LOCK:
            self.conn.commit()

    def rollback(self):
        with SQLITE_LOCK:
            self.conn.rollback()

    def close(self):
        with SQLITE_LOCK:
            self.conn.commit()
        self.conn.close()


def init_mysql_from_sql_file():
    """Create an absent MySQL database or safely migrate an existing one."""
    if not HAS_PYMYSQL:
        return False, 'Библиотека pymysql не установлена'
    try:
        conn = pymysql.connect(
            host=DB_CONFIG['host'],
            port=DB_CONFIG['port'],
            user=DB_CONFIG['user'],
            password=DB_CONFIG['password'],
            charset='utf8mb4',
            autocommit=True,
            connect_timeout=2,
            cursorclass=pymysql.cursors.DictCursor,
        )
    except Exception as e:
        return False, str(e)

    try:
        cur = conn.cursor()
        cur.execute("SHOW DATABASES LIKE %s", (DB_CONFIG['database'],))
        db_exists = cur.fetchone() is not None
        cur.close()

        if not db_exists:
            if not os.path.isfile(SQL_PATH):
                raise FileNotFoundError(f'MySQL schema file is missing: {SQL_PATH}')
            with open(SQL_PATH, 'r', encoding='utf-8') as f:
                raw_sql = f.read()
            execute_mysql_script(conn, raw_sql)

        cur = conn.cursor()
        cur.execute("SHOW DATABASES LIKE %s", (DB_CONFIG['database'],))
        if cur.fetchone() is None:
            cur.close()
            raise RuntimeError('MySQL database was not created')
        cur.execute(f"USE `{DB_CONFIG['database']}`")
        cur.execute("SHOW TABLES LIKE 'bouquets'")
        has_bouquets = cur.fetchone() is not None
        if not has_bouquets:
            conn.close()
            return False, 'В существующей БД MySQL нет таблицы bouquets; данные сохранены'

        migrate_mysql_connection(conn, SQL_PATH)
        conn.close()
        return True, 'MySQL подключен; схема проверена и обновлена'
    except Exception as e:
        try:
            conn.close()
        except Exception:
            pass
        return False, str(e)


def execute_mysql_script(conn, raw_sql: str):
    cur = conn.cursor()
    delimiter = ';'
    lines = raw_sql.splitlines()
    buf = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith('--'):
            continue
        if stripped.upper().startswith('DELIMITER '):
            delimiter = stripped.split(None, 1)[1].strip()
            continue
        buf.append(line)
        joined = '\n'.join(buf).strip()
        if joined.endswith(delimiter):
            stmt = joined[:-len(delimiter)].strip()
            buf = []
            if stmt:
                try:
                    cur.execute(stmt)
                except Exception:
                    pass
    cur.close()


SQLITE_TRIGGERS_SQL = """
DROP TRIGGER IF EXISTS trg_order_items_ai;
DROP TRIGGER IF EXISTS trg_order_items_au;
DROP TRIGGER IF EXISTS trg_order_items_ad;
DROP TRIGGER IF EXISTS trg_orders_status_au;
DROP TRIGGER IF EXISTS trg_bouquets_bu;
DROP TRIGGER IF EXISTS trg_reviews_bi;

CREATE TRIGGER trg_order_items_ai
AFTER INSERT ON order_items
BEGIN
  UPDATE orders
     SET subtotal = (SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = NEW.order_id),
         delivery_fee = CASE
           WHEN delivery_method = 'pickup'
             OR (SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = NEW.order_id) >=
                (SELECT free_from_total FROM delivery_zones WHERE zone_id = orders.zone_id)
             OR (SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = NEW.order_id) = 0
           THEN 0.00
           ELSE (SELECT base_fee FROM delivery_zones WHERE zone_id = orders.zone_id)
         END
   WHERE order_id = NEW.order_id;

  UPDATE orders
     SET total = MAX(0.00, subtotal - discount_amount) + delivery_fee,
         updated_at = datetime('now','localtime')
   WHERE order_id = NEW.order_id;

  UPDATE bouquets
     SET stock_qty  = MAX(0, stock_qty - NEW.qty),
         popularity = MIN(100, popularity + 1)
   WHERE bouquet_id = NEW.bouquet_id;

  UPDATE clients
     SET bonus_points = ROUND(bonus_points + (NEW.line_total * 0.05), 2)
   WHERE client_id = (SELECT client_id FROM orders WHERE order_id = NEW.order_id);
END;

CREATE TRIGGER trg_order_items_au
AFTER UPDATE ON order_items
BEGIN
  UPDATE orders
     SET subtotal = (SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = OLD.order_id),
         delivery_fee = CASE
           WHEN delivery_method = 'pickup'
             OR (SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = OLD.order_id) >=
                (SELECT free_from_total FROM delivery_zones WHERE zone_id = orders.zone_id)
             OR (SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = OLD.order_id) = 0
           THEN 0.00
           ELSE (SELECT base_fee FROM delivery_zones WHERE zone_id = orders.zone_id)
         END
   WHERE order_id = OLD.order_id AND OLD.order_id <> NEW.order_id;

  UPDATE orders
     SET total = MAX(0.00, subtotal - discount_amount) + delivery_fee,
         updated_at = datetime('now','localtime')
   WHERE order_id = OLD.order_id AND OLD.order_id <> NEW.order_id;

  UPDATE orders
     SET subtotal = (SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = NEW.order_id),
         delivery_fee = CASE
           WHEN delivery_method = 'pickup'
             OR (SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = NEW.order_id) >=
                (SELECT free_from_total FROM delivery_zones WHERE zone_id = orders.zone_id)
             OR (SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = NEW.order_id) = 0
           THEN 0.00
           ELSE (SELECT base_fee FROM delivery_zones WHERE zone_id = orders.zone_id)
         END
   WHERE order_id = NEW.order_id;

  UPDATE orders
     SET total = MAX(0.00, subtotal - discount_amount) + delivery_fee,
         updated_at = datetime('now','localtime')
   WHERE order_id = NEW.order_id;

  UPDATE bouquets
     SET stock_qty = MAX(0, stock_qty + OLD.qty - NEW.qty)
   WHERE bouquet_id = NEW.bouquet_id AND OLD.bouquet_id = NEW.bouquet_id;

  UPDATE bouquets
     SET stock_qty = stock_qty + OLD.qty
   WHERE bouquet_id = OLD.bouquet_id AND OLD.bouquet_id <> NEW.bouquet_id;

  UPDATE bouquets
     SET stock_qty = MAX(0, stock_qty - NEW.qty)
   WHERE bouquet_id = NEW.bouquet_id AND OLD.bouquet_id <> NEW.bouquet_id;

  UPDATE clients
     SET bonus_points = ROUND(MAX(0.00, bonus_points + ((NEW.line_total - OLD.line_total) * 0.05)), 2)
   WHERE OLD.order_id = NEW.order_id
     AND client_id = (SELECT client_id FROM orders WHERE order_id = NEW.order_id);

  UPDATE clients
     SET bonus_points = ROUND(MAX(0.00, bonus_points - (OLD.line_total * 0.05)), 2)
   WHERE OLD.order_id <> NEW.order_id
     AND client_id = (SELECT client_id FROM orders WHERE order_id = OLD.order_id);

  UPDATE clients
     SET bonus_points = ROUND(bonus_points + (NEW.line_total * 0.05), 2)
   WHERE OLD.order_id <> NEW.order_id
     AND client_id = (SELECT client_id FROM orders WHERE order_id = NEW.order_id);
END;

CREATE TRIGGER trg_order_items_ad
AFTER DELETE ON order_items
BEGIN
  UPDATE orders
     SET subtotal = (SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = OLD.order_id),
         delivery_fee = CASE
           WHEN delivery_method = 'pickup'
             OR (SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = OLD.order_id) >=
                (SELECT free_from_total FROM delivery_zones WHERE zone_id = orders.zone_id)
             OR (SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = OLD.order_id) = 0
           THEN 0.00
           ELSE (SELECT base_fee FROM delivery_zones WHERE zone_id = orders.zone_id)
         END
   WHERE order_id = OLD.order_id;

  UPDATE orders
     SET total = MAX(0.00, subtotal - discount_amount) + delivery_fee,
         updated_at = datetime('now','localtime')
   WHERE order_id = OLD.order_id;

  UPDATE bouquets
     SET stock_qty = stock_qty + OLD.qty
   WHERE bouquet_id = OLD.bouquet_id;

  UPDATE clients
     SET bonus_points = ROUND(MAX(0.00, bonus_points - (OLD.line_total * 0.05)), 2)
   WHERE client_id = (SELECT client_id FROM orders WHERE order_id = OLD.order_id);
END;

CREATE TRIGGER trg_orders_status_au
AFTER UPDATE OF status ON orders
WHEN OLD.status <> NEW.status
BEGIN
  INSERT INTO order_status_history (order_id, old_status, new_status, changed_by, note)
  VALUES (NEW.order_id, OLD.status, NEW.status, 'trigger',
          'Статус изменён с «' || OLD.status || '» на «' || NEW.status || '»');
END;

CREATE TRIGGER trg_bouquets_bu
BEFORE UPDATE ON bouquets
WHEN NEW.price <= 0
BEGIN
  SELECT RAISE(ABORT, 'Цена букета должна быть больше нуля');
END;

CREATE TRIGGER trg_reviews_bi
AFTER INSERT ON reviews
WHEN NEW.rating < 1 OR NEW.rating > 5
BEGIN
  UPDATE reviews
     SET rating = MIN(5, MAX(1, NEW.rating))
   WHERE review_id = NEW.review_id;
END;
"""


def ensure_sqlite_triggers(conn):
    """Recreate the six canonical SQLite triggers, keeping the existing data."""
    conn.executescript(SQLITE_TRIGGERS_SQL)
    conn.commit()


def init_sqlite_from_sql_file(force_rebuild=False):
    """Create a missing SQLite database or safely migrate the existing one."""
    os.makedirs(DB_DIR, exist_ok=True)

    if os.path.isfile(SQLITE_PATH):
        test_conn = sqlite3.connect(SQLITE_PATH, timeout=10)
        try:
            c = test_conn.cursor()
            c.execute("SELECT COUNT(*) FROM bouquets")
            bouquet_count = c.fetchone()[0]
            c.execute("SELECT sale_day, revenue FROM v_daily_revenue LIMIT 1")
            legacy_columns = {
                row[1]
                for row in c.execute("PRAGMA table_info(bouquets)").fetchall()
            }.intersection({"palette", "composition_json", "occasions_csv"})
            c.close()

            if force_rebuild:
                print("[БД] Принудительная пересборка пропущена: существующие данные сохранены.")
            if legacy_columns:
                backup_path = os.path.join(
                    DB_DIR,
                    f"kultcvetov_live_before_normalization_{time.strftime('%Y%m%d_%H%M%S')}.db",
                )
                backup_conn = sqlite3.connect(backup_path)
                try:
                    test_conn.backup(backup_conn)
                finally:
                    backup_conn.close()
            migrate_sqlite_connection(test_conn, SQL_PATH)
            ensure_sqlite_triggers(test_conn)
            test_conn.execute("SELECT COUNT(*) FROM v_catalog").fetchone()
            test_conn.execute("SELECT sale_day, revenue FROM v_daily_revenue LIMIT 1").fetchone()
            test_conn.commit()
            print(
                f"[БД] Существующая SQLite БД проверена: букетов={bouquet_count}, "
                "нормализованная схема активна."
            )
            return
        except Exception:
            raise
        finally:
            test_conn.close()

    wrapper = SQLiteConnectionWrapper(SQLITE_PATH)
    conn = wrapper.conn
    cur = conn.cursor()

    # 1. Создаем 19 таблиц
    cur.executescript("""
    PRAGMA foreign_keys = OFF;

    CREATE TABLE categories (
      category_id   INTEGER PRIMARY KEY AUTOINCREMENT,
      slug          TEXT NOT NULL UNIQUE,
      name          TEXT NOT NULL UNIQUE,
      description   TEXT NOT NULL DEFAULT '',
      sort_order    INTEGER NOT NULL DEFAULT 100,
      is_active     INTEGER NOT NULL DEFAULT 1,
      created_at    TEXT NOT NULL DEFAULT (datetime('now','localtime')),
      CHECK (sort_order >= 0),
      CHECK (is_active IN (0, 1))
    );

    CREATE TABLE flower_types (
      flower_type_id INTEGER PRIMARY KEY AUTOINCREMENT,
      slug           TEXT NOT NULL UNIQUE,
      name           TEXT NOT NULL UNIQUE,
      season         TEXT NOT NULL DEFAULT 'Круглый год',
      care_tip       TEXT NOT NULL DEFAULT '',
      sort_order     INTEGER NOT NULL DEFAULT 100,
      CHECK (sort_order >= 0)
    );

    CREATE TABLE bouquets (
      bouquet_id       INTEGER PRIMARY KEY AUTOINCREMENT,
      slug             TEXT NOT NULL UNIQUE,
      name             TEXT NOT NULL,
      tagline          TEXT NOT NULL DEFAULT '',
      category_id      INTEGER NOT NULL REFERENCES categories(category_id) ON DELETE RESTRICT ON UPDATE CASCADE,
      flower_type_id   INTEGER NOT NULL REFERENCES flower_types(flower_type_id) ON DELETE RESTRICT ON UPDATE CASCADE,
      price            REAL NOT NULL CHECK (price > 0),
      old_price        REAL NULL,
      stems            INTEGER NOT NULL DEFAULT 15 CHECK (stems > 0),
      size_label       TEXT NOT NULL DEFAULT '35×40 см',
      vase_life        TEXT NOT NULL DEFAULT '7–10 дней',
      palette          TEXT NOT NULL DEFAULT '',
      aroma            TEXT NOT NULL DEFAULT 'Лёгкий',
      badge            TEXT NULL,
      featured         INTEGER NOT NULL DEFAULT 0,
      popularity       INTEGER NOT NULL DEFAULT 80 CHECK (popularity BETWEEN 0 AND 100),
      stock_qty        INTEGER NOT NULL DEFAULT 15 CHECK (stock_qty >= 0),
      image_url        TEXT NOT NULL DEFAULT 'assets/img/pastel-roses.jpg',
      image_alt        TEXT NOT NULL DEFAULT '',
      description      TEXT NULL,
      composition_json TEXT NULL,
      care_text        TEXT NULL,
      occasions_csv    TEXT NOT NULL DEFAULT 'love,birthday',
      is_active        INTEGER NOT NULL DEFAULT 1,
      created_at       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
      updated_at       TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );

    CREATE TABLE bouquet_sizes (
      bouquet_size_id INTEGER PRIMARY KEY AUTOINCREMENT,
      bouquet_id      INTEGER NOT NULL REFERENCES bouquets(bouquet_id) ON DELETE CASCADE ON UPDATE CASCADE,
      size_code       TEXT NOT NULL CHECK (size_code IN ('S','M','L')),
      size_title      TEXT NOT NULL,
      diameter_cm     TEXT NOT NULL,
      price_mult      REAL NOT NULL DEFAULT 1.00 CHECK (price_mult > 0),
      stems_mult      REAL NOT NULL DEFAULT 1.00 CHECK (stems_mult > 0),
      UNIQUE (bouquet_id, size_code)
    );

    CREATE TABLE clients (
      client_id     INTEGER PRIMARY KEY AUTOINCREMENT,
      full_name     TEXT NOT NULL,
      phone         TEXT NOT NULL UNIQUE,
      email         TEXT NULL,
      city          TEXT NOT NULL DEFAULT 'Минск',
      address       TEXT NULL,
      bonus_points  REAL NOT NULL DEFAULT 0.00 CHECK (bonus_points >= 0),
      discount_pct  REAL NOT NULL DEFAULT 0.00 CHECK (discount_pct BETWEEN 0 AND 50),
      notes         TEXT NULL,
      login         TEXT NULL,
      password_hash TEXT NULL,
      is_active     INTEGER NOT NULL DEFAULT 1,
      last_login_at TEXT NULL,
      created_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );

    CREATE TABLE delivery_zones (
      zone_id         INTEGER PRIMARY KEY AUTOINCREMENT,
      code            TEXT NOT NULL UNIQUE,
      name            TEXT NOT NULL,
      base_fee        REAL NOT NULL DEFAULT 15.00 CHECK (base_fee >= 0),
      free_from_total REAL NOT NULL DEFAULT 250.00 CHECK (free_from_total >= 0),
      eta_text        TEXT NOT NULL DEFAULT '2–3 часа'
    );

    CREATE TABLE orders (
      order_id         INTEGER PRIMARY KEY AUTOINCREMENT,
      order_number     TEXT NOT NULL UNIQUE,
      client_id        INTEGER NOT NULL REFERENCES clients(client_id) ON DELETE RESTRICT ON UPDATE CASCADE,
      zone_id          INTEGER NOT NULL DEFAULT 1 REFERENCES delivery_zones(zone_id) ON DELETE RESTRICT ON UPDATE CASCADE,
      recipient_name   TEXT NULL,
      recipient_phone  TEXT NULL,
      delivery_method  TEXT NOT NULL DEFAULT 'courier',
      delivery_address TEXT NULL,
      delivery_date    TEXT NULL,
      delivery_slot    TEXT NULL,
      card_text        TEXT NULL,
      payment_method   TEXT NOT NULL DEFAULT 'card',
      payment_status   TEXT NOT NULL DEFAULT 'pending',
      is_anonymous     INTEGER NOT NULL DEFAULT 0,
      status           TEXT NOT NULL DEFAULT 'new',
      subtotal         REAL NOT NULL DEFAULT 0.00 CHECK (subtotal >= 0),
      delivery_fee     REAL NOT NULL DEFAULT 0.00 CHECK (delivery_fee >= 0),
      discount_amount  REAL NOT NULL DEFAULT 0.00,
      total            REAL NOT NULL DEFAULT 0.00 CHECK (total >= 0),
      source           TEXT NOT NULL DEFAULT 'site',
      comment_internal TEXT NULL,
      created_at       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
      updated_at       TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );

    CREATE TABLE order_items (
      order_item_id  INTEGER PRIMARY KEY AUTOINCREMENT,
      order_id       INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE CASCADE ON UPDATE CASCADE,
      bouquet_id     INTEGER NOT NULL REFERENCES bouquets(bouquet_id) ON DELETE RESTRICT ON UPDATE CASCADE,
      size_code      TEXT NOT NULL DEFAULT 'M' CHECK (size_code IN ('S','M','L')),
      bouquet_title  TEXT NOT NULL,
      unit_price     REAL NOT NULL CHECK (unit_price >= 0),
      qty            INTEGER NOT NULL DEFAULT 1 CHECK (qty > 0),
      line_total     REAL NOT NULL CHECK (line_total >= 0)
    );

    CREATE TABLE order_status_history (
      history_id  INTEGER PRIMARY KEY AUTOINCREMENT,
      order_id    INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE CASCADE ON UPDATE CASCADE,
      old_status  TEXT NULL,
      new_status  TEXT NOT NULL,
      changed_by  TEXT NOT NULL DEFAULT 'system',
      note        TEXT NULL,
      changed_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );

    CREATE TABLE reviews (
      review_id    INTEGER PRIMARY KEY AUTOINCREMENT,
      client_id    INTEGER NULL REFERENCES clients(client_id) ON DELETE SET NULL ON UPDATE CASCADE,
      bouquet_id   INTEGER NULL REFERENCES bouquets(bouquet_id) ON DELETE SET NULL ON UPDATE CASCADE,
      author_name  TEXT NOT NULL,
      rating       INTEGER NOT NULL DEFAULT 5 CHECK (rating BETWEEN 1 AND 5),
      comment_text TEXT NOT NULL,
      is_published INTEGER NOT NULL DEFAULT 1 CHECK (is_published IN (0, 1)),
      created_at   TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );

    CREATE TABLE cart_events (
      event_id      INTEGER PRIMARY KEY AUTOINCREMENT,
      session_id    TEXT NOT NULL,
      event_type    TEXT NOT NULL DEFAULT 'add',
      bouquet_id    INTEGER NULL REFERENCES bouquets(bouquet_id) ON DELETE SET NULL ON UPDATE CASCADE,
      bouquet_title TEXT NULL,
      size_code     TEXT NULL,
      qty           INTEGER NOT NULL DEFAULT 1,
      unit_price    REAL NOT NULL DEFAULT 0.00,
      cart_total    REAL NOT NULL DEFAULT 0.00 CHECK (cart_total >= 0),
      cart_count    INTEGER NOT NULL DEFAULT 0 CHECK (cart_count >= 0),
      client_hint   TEXT NULL,
      created_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );

    CREATE TABLE admin_users (
      user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
      username      TEXT NOT NULL UNIQUE,
      password_hash TEXT NOT NULL,
      full_name     TEXT NOT NULL,
      role          TEXT NOT NULL DEFAULT 'manager',
      is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
      last_login_at TEXT NULL,
      created_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );

    CREATE TABLE settings (
      setting_key   TEXT PRIMARY KEY,
      setting_value TEXT NOT NULL,
      title         TEXT NOT NULL,
      updated_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );

    CREATE TABLE admin_actions (
      action_id   INTEGER PRIMARY KEY AUTOINCREMENT,
      username    TEXT NOT NULL,
      role        TEXT NOT NULL,
      action_type TEXT NOT NULL,
      entity_name TEXT NOT NULL,
      entity_id   TEXT NULL,
      details     TEXT NULL,
      created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );

    CREATE TABLE login_attempts (
      attempt_id     INTEGER PRIMARY KEY AUTOINCREMENT,
      username       TEXT NOT NULL,
      role           TEXT NOT NULL,
      failed_count   INTEGER NOT NULL DEFAULT 0,
      last_failed_at TEXT NULL,
      locked_until   TEXT NULL,
      updated_at     TEXT NOT NULL DEFAULT (datetime('now','localtime')),
      UNIQUE (username, role)
    );
    """)

    # 2. Создаем 6 триггеров в SQLite (идентично MySQL)
    cur.executescript(SQLITE_TRIGGERS_SQL)

    # 3. Загружаем все INSERT из database/kultcvetov_live.sql
    if os.path.isfile(SQL_PATH):
        with open(SQL_PATH, 'r', encoding='utf-8') as f:
            raw_sql = f.read()
        # Выполняем только секцию 3 (заполнение таблиц данными)
        migrate_sqlite_connection(conn, SQL_PATH)
        sec3_start = raw_sql.find('-- 3. ЗАПОЛНЕНИЕ ТАБЛИЦ ДАННЫМИ')
        sec4_start = raw_sql.find('-- 4. ПРЕДСТАВЛЕНИЯ')
        data_sql = raw_sql[sec3_start:sec4_start] if (sec3_start != -1 and sec4_start != -1) else raw_sql

        stmts = []
        buf = []
        for line in data_sql.splitlines():
            st = line.strip()
            if not st or st.startswith('--'):
                continue
            buf.append(line)
            if st.endswith(';'):
                stmts.append('\n'.join(buf))
                buf = []

        for stmt in stmts:
            up = stmt.lstrip().upper()
            if up.startswith('INSERT INTO ') or up.startswith('DELETE FROM '):
                try:
                    cur.execute(stmt)
                except Exception:
                    pass

    # 4. Создаем 11 представлений (VIEW)
    cur.executescript("""
    CREATE VIEW IF NOT EXISTS v_catalog AS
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
      b.palette,
      b.aroma,
      b.badge,
      b.featured,
      b.popularity,
      b.stock_qty,
      b.image_url,
      b.image_alt,
      b.description,
      b.composition_json,
      b.care_text,
      b.occasions_csv,
      b.is_active,
      COALESCE(ROUND(AVG(r.rating), 2), 5.00) AS avg_rating,
      COUNT(DISTINCT r.review_id)             AS reviews_count,
      COALESCE((SELECT SUM(oi.qty) FROM order_items oi WHERE oi.bouquet_id = b.bouquet_id), 0) AS times_ordered
    FROM bouquets b
    JOIN categories   c  ON c.category_id     = b.category_id
    JOIN flower_types ft ON ft.flower_type_id = b.flower_type_id
    LEFT JOIN reviews r  ON r.bouquet_id      = b.bouquet_id AND r.is_published = 1
    GROUP BY b.bouquet_id;

    CREATE VIEW v_order_details AS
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
      GROUP_CONCAT(oi.bouquet_title || ' (' || oi.size_code || ' ×' || oi.qty || ')', ', ') AS items_summary
    FROM orders o
    JOIN clients c         ON c.client_id = o.client_id
    JOIN delivery_zones dz ON dz.zone_id  = o.zone_id
    LEFT JOIN order_items oi ON oi.order_id = o.order_id
    GROUP BY o.order_id;

    CREATE VIEW v_client_stats AS
    SELECT
      c.client_id,
      c.full_name,
      c.phone,
      c.email,
      c.city,
      c.bonus_points,
      c.discount_pct,
      COUNT(o.order_id) AS orders_count,
      COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN o.total ELSE 0 END), 0.00) AS total_spent,
      COALESCE(ROUND(AVG(CASE WHEN o.status <> 'cancelled' THEN o.total END), 2), 0.00) AS avg_check,
      MAX(o.created_at) AS last_order_at
    FROM clients c
    LEFT JOIN orders o ON o.client_id = c.client_id
    GROUP BY c.client_id;

    CREATE VIEW v_top_bouquets AS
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

    CREATE VIEW v_sales_by_category AS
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

    CREATE VIEW v_monthly_revenue AS
    SELECT
      strftime('%Y-%m', o.created_at) AS period_ym,
      COUNT(o.order_id)               AS orders_total,
      SUM(CASE WHEN o.status <> 'cancelled' THEN 1 ELSE 0 END) AS orders_valid,
      SUM(CASE WHEN o.status = 'completed'  THEN 1 ELSE 0 END) AS orders_completed,
      COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN o.total ELSE 0 END), 0.00) AS gross_revenue,
      COALESCE(ROUND(AVG(CASE WHEN o.status <> 'cancelled' THEN o.total END), 2), 0.00) AS avg_order_total
    FROM orders o
    GROUP BY strftime('%Y-%m', o.created_at)
    ORDER BY period_ym;

    CREATE VIEW v_daily_revenue AS
    SELECT
      date(o.created_at) AS sale_day,
      date(o.created_at) AS order_day,
      COUNT(o.order_id)  AS orders_count,
      COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN o.total ELSE 0 END), 0.00) AS revenue,
      COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN o.total ELSE 0 END), 0.00) AS day_revenue,
      COALESCE(ROUND(AVG(CASE WHEN o.status <> 'cancelled' THEN o.total END), 2), 0.00) AS avg_check
    FROM orders o
    GROUP BY date(o.created_at)
    ORDER BY sale_day DESC;

    CREATE VIEW v_low_stock AS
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

    CREATE VIEW v_cart_activity AS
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

    CREATE VIEW v_order_status AS
    SELECT
      o.status,
      COUNT(o.order_id)         AS orders_count,
      COALESCE(SUM(o.total), 0) AS total_amount,
      COALESCE(ROUND(AVG(o.total), 2), 0) AS avg_amount
    FROM orders o
    GROUP BY o.status;

    CREATE VIEW v_reviews_public AS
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
    """)

    conn.commit()
    wrapper.close()


def _table_exists(cur, table):
    if DB_ENGINE == 'mysql':
        cur.execute(
            """SELECT COUNT(*) AS cnt
                 FROM information_schema.tables
                WHERE table_schema = DATABASE() AND table_name = %s""",
            (table,),
        )
        return int((cur.fetchone() or {}).get('cnt') or 0) > 0
    cur.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = %s", (table,))
    return cur.fetchone() is not None


def _column_exists(cur, table, column):
    if DB_ENGINE == 'mysql':
        cur.execute(
            """SELECT COUNT(*) AS cnt
                 FROM information_schema.columns
                WHERE table_schema = DATABASE() AND table_name = %s AND column_name = %s""",
            (table, column),
        )
        return int((cur.fetchone() or {}).get('cnt') or 0) > 0
    cur.execute(f"PRAGMA table_info({table})")
    return any((row.get('name') == column) for row in cur.fetchall())


def _index_exists(cur, table, index_name):
    if DB_ENGINE == 'mysql':
        cur.execute(
            """SELECT COUNT(*) AS cnt
                 FROM information_schema.statistics
                WHERE table_schema = DATABASE() AND table_name = %s AND index_name = %s""",
            (table, index_name),
        )
        return int((cur.fetchone() or {}).get('cnt') or 0) > 0
    cur.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND name = %s", (index_name,))
    return cur.fetchone() is not None


def ensure_app_schema():
    """Доводит существующую БД до схемы приложения (авторизация, оплата, КД)."""
    conn = get_db()
    cur = conn.cursor()
    try:
        if not _table_exists(cur, 'login_attempts'):
            if DB_ENGINE == 'mysql':
                cur.execute(
                    """CREATE TABLE login_attempts (
                         attempt_id     INT AUTO_INCREMENT PRIMARY KEY,
                         username       VARCHAR(60) NOT NULL,
                         role           VARCHAR(20) NOT NULL,
                         failed_count   INT NOT NULL DEFAULT 0,
                         last_failed_at DATETIME NULL,
                         locked_until   DATETIME NULL,
                         updated_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                                        ON UPDATE CURRENT_TIMESTAMP,
                         UNIQUE KEY uq_login_attempt (username, role)
                       ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""
                )
            else:
                cur.execute(
                    """CREATE TABLE login_attempts (
                         attempt_id     INTEGER PRIMARY KEY AUTOINCREMENT,
                         username       TEXT NOT NULL,
                         role           TEXT NOT NULL,
                         failed_count   INTEGER NOT NULL DEFAULT 0,
                         last_failed_at TEXT NULL,
                         locked_until   TEXT NULL,
                         updated_at     TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                         UNIQUE (username, role)
                       )"""
                )

        client_columns = [
            ('login', "VARCHAR(50) NULL" if DB_ENGINE == 'mysql' else "TEXT NULL"),
            ('password_hash', "VARCHAR(128) NULL" if DB_ENGINE == 'mysql' else "TEXT NULL"),
            ('is_active', "TINYINT(1) NOT NULL DEFAULT 1" if DB_ENGINE == 'mysql' else "INTEGER NOT NULL DEFAULT 1"),
            ('last_login_at', "DATETIME NULL" if DB_ENGINE == 'mysql' else "TEXT NULL"),
        ]
        for column, ddl in client_columns:
            if not _column_exists(cur, 'clients', column):
                cur.execute(f"ALTER TABLE clients ADD COLUMN {column} {ddl}")

        if not _index_exists(cur, 'clients', 'uq_clients_login'):
            if DB_ENGINE == 'mysql':
                cur.execute("ALTER TABLE clients ADD UNIQUE KEY uq_clients_login (login)")
            else:
                cur.execute("CREATE UNIQUE INDEX uq_clients_login ON clients(login)")

        if not _column_exists(cur, 'orders', 'payment_status'):
            if DB_ENGINE == 'mysql':
                cur.execute(
                    """ALTER TABLE orders
                         ADD COLUMN payment_status ENUM('pending','paid','refunded')
                         NOT NULL DEFAULT 'pending' AFTER payment_method"""
                )
            else:
                cur.execute(
                    "ALTER TABLE orders ADD COLUMN payment_status TEXT NOT NULL DEFAULT 'pending'"
                )

        if DB_ENGINE == 'mysql':
            cur.execute(
                """SELECT DATA_TYPE
                     FROM information_schema.columns
                    WHERE table_schema = DATABASE()
                      AND table_name = 'cart_events'
                      AND column_name = 'event_type'"""
            )
            ce_col = cur.fetchone()
            if ce_col and str(ce_col.get('DATA_TYPE') or '').lower() == 'enum':
                cur.execute(
                    "ALTER TABLE cart_events MODIFY COLUMN event_type VARCHAR(32) NOT NULL DEFAULT 'add'"
                )

        if DB_ENGINE == 'mysql':
            cur.execute(
                """SELECT table_name AS name
                     FROM information_schema.tables
                    WHERE table_schema = DATABASE()
                      AND table_type = 'BASE TABLE'
                      AND table_collation <> 'utf8mb4_unicode_ci'"""
            )
            for row in cur.fetchall():
                cur.execute(
                    f"ALTER TABLE `{row['name']}` CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )

        if DB_ENGINE == 'mysql':
            cur.execute(
                """CREATE OR REPLACE VIEW v_order_details AS
                   SELECT
                     o.order_id, o.order_number, o.created_at, o.status,
                     c.client_id, c.full_name AS client_name, c.phone AS client_phone,
                     c.email AS client_email, o.recipient_name, o.recipient_phone,
                     o.delivery_method, dz.name AS zone_name, o.delivery_address,
                     o.delivery_date, o.delivery_slot, o.payment_method, o.payment_status,
                     o.is_anonymous, o.card_text, o.subtotal, o.delivery_fee,
                     o.discount_amount, o.total, o.source,
                     COUNT(oi.order_item_id) AS items_count,
                     COALESCE(SUM(oi.qty), 0) AS bouquets_qty,
                     GROUP_CONCAT(CONCAT(oi.bouquet_title, ' (', oi.size_code, ' ×', oi.qty, ')')
                                  SEPARATOR ', ') AS items_summary
                   FROM orders o
                   JOIN clients c         ON c.client_id = o.client_id
                   JOIN delivery_zones dz ON dz.zone_id  = o.zone_id
                   LEFT JOIN order_items oi ON oi.order_id = o.order_id
                   GROUP BY o.order_id"""
            )
        else:
            cur.execute("DROP VIEW IF EXISTS v_order_details")
            cur.execute(
                """CREATE VIEW v_order_details AS
                   SELECT
                     o.order_id, o.order_number, o.created_at, o.status,
                     c.client_id, c.full_name AS client_name, c.phone AS client_phone,
                     c.email AS client_email, o.recipient_name, o.recipient_phone,
                     o.delivery_method, dz.name AS zone_name, o.delivery_address,
                     o.delivery_date, o.delivery_slot, o.payment_method, o.payment_status,
                     o.is_anonymous, o.card_text, o.subtotal, o.delivery_fee,
                     o.discount_amount, o.total, o.source,
                     COUNT(oi.order_item_id) AS items_count,
                     COALESCE(SUM(oi.qty), 0) AS bouquets_qty,
                     GROUP_CONCAT(oi.bouquet_title || ' (' || oi.size_code || ' ×' || oi.qty || ')', ', ') AS items_summary
                   FROM orders o
                   JOIN clients c         ON c.client_id = o.client_id
                   JOIN delivery_zones dz ON dz.zone_id  = o.zone_id
                   LEFT JOIN order_items oi ON oi.order_id = o.order_id
                   GROUP BY o.order_id"""
            )

        cur.execute("SELECT client_id FROM clients WHERE login = %s LIMIT 1", (DEMO_CLIENT_LOGIN,))
        if not cur.fetchone():
            cur.execute("SELECT client_id FROM clients ORDER BY client_id ASC LIMIT 1")
            first_client = cur.fetchone()
            if first_client:
                cur.execute(
                    """UPDATE clients
                          SET login = %s, password_hash = %s, is_active = 1
                        WHERE client_id = %s""",
                    (
                        DEMO_CLIENT_LOGIN,
                        sha256_hex(DEMO_CLIENT_PASSWORD),
                        first_client['client_id'],
                    ),
                )
        conn.commit()
        print('[БД] Схема приложения проверена: авторизация клиентов, оплата заказов, учёт попыток входа.')
    finally:
        try:
            cur.close()
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass


def init_database(force_refresh: bool = False):
    global DB_ENGINE
    ok_mysql, msg_mysql = init_mysql_from_sql_file()
    init_sqlite_from_sql_file(force_rebuild=force_refresh)
    if ok_mysql:
        DB_ENGINE = 'mysql'
        print(f'  [БД] Активна СУБД MySQL ({DB_CONFIG["host"]}:{DB_CONFIG["port"]} / {DB_CONFIG["database"]})')
    else:
        DB_ENGINE = 'sqlite'
        print(f'  [БД] Служба MySQL не запущена ({msg_mysql}).')
        print(f'  [БД] Автоматически подключена локальная реляционная БД: {SQLITE_PATH}')
    ensure_app_schema()


def get_db():
    if DB_ENGINE == 'mysql' and HAS_PYMYSQL:
        try:
            return pymysql.connect(**DB_CONFIG)
        except Exception:
            pass
    return SQLiteConnectionWrapper(SQLITE_PATH)


def log_admin_action(conn, user, action_type, entity_name, entity_id=None, details=None):
    try:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO admin_actions (username, role, action_type, entity_name, entity_id, details)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (
                user.get('username', 'system'),
                user.get('role', 'system'),
                action_type,
                entity_name,
                str(entity_id) if entity_id is not None else None,
                details,
            ),
        )
        cur.close()
        conn.commit()
    except Exception:
        pass
    bump_sync(f'{action_type}:{entity_name}')


PALETTE_HEX_MAP = {
    'пудр': ['#e9b7b6', '#f3dcd0', '#9aab8c'],
    'крем': ['#f3e7d8', '#ead2ac', '#93a687'],
    'бел': ['#f7f5f0', '#dfe7d6', '#8da083'],
    'шампан': ['#f4e6ce', '#e6cba5', '#8fa382'],
    'малин': ['#c94a6a', '#e8a1b5', '#7f9571'],
    'коралл': ['#e07a5f', '#f2cc8f', '#81b29a'],
    'лаванд': ['#b8a1d9', '#e5dcf2', '#8da08e'],
    'сирен': ['#c3aed6', '#efdaf5', '#8ca18b'],
    'жёлт': ['#f2c94c', '#f7e39c', '#7fa67a'],
    'солнеч': ['#f4b942', '#f7df94', '#7ea172'],
    'красн': ['#9e1b32', '#d1495b', '#5e7453'],
    'рубин': ['#8c1d40', '#c94a6a', '#5c7352'],
    'борд': ['#6b1d2f', '#b5485d', '#627556'],
    'голуб': ['#8ecae6', '#d8eef8', '#7fa18b'],
    'песоч': ['#d9bf9b', '#ede0cc', '#9c8b75'],
}

CATEGORY_SITE_MAP = {
    'love': ('romance', 'Романтика'),
    'romance': ('romance', 'Романтика'),
    'birthday': ('birthday', 'День рождения'),
    'wedding': ('wedding', 'Свадьба'),
    'thankyou': ('thanks', 'Благодарность'),
    'thanks': ('thanks', 'Благодарность'),
    'home': ('interior', 'Для дома'),
    'interior': ('interior', 'Для дома'),
    'anniversary': ('anniversary', 'Юбилей'),
    'apology': ('apology', 'Извинение'),
    'newborn': ('newborn', 'Выписка'),
    'corporate': ('corporate', 'Корпоративный'),
    'sympathy': ('morning', 'Особый повод'),
}

TYPE_SITE_MAP = {
    'rose': ('roses', 'Розы'),
    'roses': ('roses', 'Розы'),
    'peony': ('peonies', 'Пионы'),
    'peonies': ('peonies', 'Пионы'),
    'tulip': ('tulips', 'Тюльпаны'),
    'tulips': ('tulips', 'Тюльпаны'),
    'mix': ('mix', 'Авторский микс'),
    'dried': ('dried', 'Сухоцветы'),
    'hydrangea': ('hydrangeas', 'Гортензии'),
    'hydrangeas': ('hydrangeas', 'Гортензии'),
    'eustoma': ('eustoma', 'Эустома'),
    'chrys': ('chrysanthemum', 'Хризантемы'),
    'chrysanthemum': ('chrysanthemum', 'Хризантемы'),
    'lily': ('lilies', 'Лилии'),
    'lilies': ('lilies', 'Лилии'),
    'orchid': ('orchid', 'Орхидеи'),
}


def resolve_palette_hex(palette_text):
    low = (palette_text or '').lower()
    for key, colors in PALETTE_HEX_MAP.items():
        if key in low:
            return colors
    return ['#e9b7b6', '#f3dcd0', '#9aab8c']


def normalize_composition(raw_comp, palette_hex, size_label='50 см'):
    if not isinstance(raw_comp, list) or not raw_comp:
        return [
            {'kind': 'Цветы', 'name': 'Авторский сезонный состав', 'qty': 11, 'role': 'основа', 'note': 'свежая срезка', 'color': palette_hex[0], 'stem': '50 см'},
            {'kind': 'Зелень', 'name': 'Эвкалипт парвифолия', 'qty': 4, 'role': 'зелень', 'note': 'ароматная листва', 'color': palette_hex[-1], 'stem': '45 см'},
        ]
    normalized = []
    for idx, item in enumerate(raw_comp):
        if isinstance(item, dict) and 'name' in item:
            normalized.append({
                'kind': item.get('kind') or item['name'].split()[0],
                'name': item['name'],
                'qty': str(item.get('qty') or item.get('count') or item.get('quantity_text') or '3'),
                'role': item.get('role') or ('основа' if idx == 0 else 'акцент'),
                'note': item.get('note') or 'свежая поставка',
                'color': item.get('color') or palette_hex[idx % len(palette_hex)],
                'stem': item.get('stem') or '50 см',
            })
        elif isinstance(item, str):
            parts = [p.strip() for p in re.split(r'[—\-–]', item, maxsplit=1)]
            fl_name = parts[0] if parts else item
            qty = 3
            if len(parts) > 1:
                m = re.search(r'(\d+)', parts[1])
                if m:
                    qty = int(m.group(1))
            low_name = fl_name.lower()
            is_green = any(g in low_name for g in ('эвкалипт', 'фисташ', 'рускус', 'папорот', 'зелен', 'коваль', 'стифа'))
            role = 'зелень' if is_green else ('основа' if idx == 0 else 'акцент')
            normalized.append({
                'kind': fl_name.split()[0],
                'name': fl_name,
                'qty': qty,
                'role': role,
                'note': 'свежая поставка' if not is_green else 'фактурная зелень',
                'color': palette_hex[-1] if is_green else palette_hex[idx % len(palette_hex)],
                'stem': size_label.split('×')[-1].strip() if '×' in size_label else '50 см',
            })
    return normalized


def format_bouquet_for_site(row):
    try:
        raw_comp = json.loads(row.get('composition_json') or '[]')
    except Exception:
        raw_comp = []
    palette_str = row.get('palette') or 'Пудрово-кремовая'
    try:
        palette_hex = json.loads(row.get('palette_hex_json') or '[]')
        if not isinstance(palette_hex, list) or not palette_hex:
            palette_hex = resolve_palette_hex(palette_str)
    except Exception:
        palette_hex = resolve_palette_hex(palette_str)
    size_label = row.get('size_label') or '35×40 см'
    comp = normalize_composition(raw_comp, palette_hex, size_label)

    raw_cat = (row.get('category_slug') or 'love').strip()
    cat_code, cat_label = CATEGORY_SITE_MAP.get(raw_cat, (raw_cat, row.get('category_name') or 'Романтика'))
    occasion_codes = []
    for slug in (row.get('occasions_csv') or raw_cat).split(','):
        slug = slug.strip()
        if not slug:
            continue
        code = CATEGORY_SITE_MAP.get(slug, (slug, ''))[0]
        if code not in occasion_codes:
            occasion_codes.append(code)
    if cat_code not in occasion_codes:
        occasion_codes.insert(0, cat_code)
    raw_type = (row.get('flower_type_slug') or 'rose').strip()
    type_code, type_label = TYPE_SITE_MAP.get(raw_type, (raw_type, row.get('flower_type_name') or 'Розы'))

    tags = []
    if row.get('badge'):
        tags.append(str(row['badge']))
    elif row.get('featured'):
        tags.append('Хит')
    tags.append(cat_label)
    if int(row.get('stock_qty') or 0) <= 5:
        tags.append(f"Осталось {int(row.get('stock_qty') or 0)} шт.")

    return {
        'id': row['slug'],
        'bouquet_id': row['bouquet_id'],
        'name': row['name'],
        'tagline': row.get('tagline') or '',
        'short': row.get('tagline') or row.get('description') or '',
        'price': int(round(float(row['price'] or 0))),
        'oldPrice': int(round(float(row['old_price']))) if row.get('old_price') else None,
        'stems': int(row.get('stems') or 15),
        'size': size_label,
        'height': size_label,
        'vaseLife': row.get('vase_life') or '7–10 дней',
        'palette': palette_hex,
        'paletteText': palette_str,
        'aroma': row.get('aroma') or 'Лёгкий',
        'category': cat_code,
        'categoryLabel': cat_label,
        'occasions': occasion_codes,
        'type': type_code,
        'typeLabel': type_label,
        'tags': tags[:3],
        'includes': [
            'Дизайнерская матовая упаковка и атласная лента',
            'Фирменная открытка с вашим текстом',
            'Подкормка Chrysal и памятка по уходу',
        ],
        'featured': bool(row.get('featured')),
        'popularity': int(row.get('popularity') or 80),
        'stock_qty': int(row.get('stock_qty') or 0),
        'image': row.get('image_url') or 'assets/img/pastel-roses.jpg',
        'alt': row.get('image_alt') or row['name'],
        'description': row.get('description') or '',
        'composition': comp,
        'care': row.get('care_text') or 'Подрежьте стебли под углом 45° и меняйте воду каждые 2 дня.',
        'avg_rating': float(row.get('avg_rating') or 5.0),
        'reviews_count': int(row.get('reviews_count') or 0),
        'times_ordered': int(row.get('times_ordered') or 0),
    }


def enrich_admin_bouquet(row):
    r = dict(row)
    r['id'] = r['bouquet_id']
    r['code'] = r['slug']
    r['image'] = r.get('image_url') or 'assets/img/pastel-roses.jpg'
    r['category_label'] = r.get('category_name') or ''
    r['type_label'] = r.get('flower_type_name') or ''
    r['stock'] = int(r.get('stock_qty') or 0)
    r['sold_qty'] = int(r.get('times_ordered') or 0)
    r['is_featured'] = 1 if r.get('featured') else 0
    r['height'] = r.get('size_label') or '45 см'
    r['height_cm'] = r.get('size_label') or '45 см'
    r['short_desc'] = r.get('tagline') or ''
    r['short_description'] = r.get('tagline') or ''
    r['care'] = r.get('care_text') or ''
    r['mood'] = r.get('aroma') or 'Нежный'
    tags_list = [t for t in [r.get('badge'), r.get('category_name')] if t]
    try:
        pal_list = json.loads(r.get('palette_hex_json') or '[]')
        if not isinstance(pal_list, list) or not pal_list:
            pal_list = resolve_palette_hex(r.get('palette') or '')
    except Exception:
        pal_list = resolve_palette_hex(r.get('palette') or '')
    inc_list = [
        'Дизайнерская матовая упаковка и лента',
        'Фирменная открытка с вашим текстом',
        'Подкормка Chrysal и памятка по уходу',
    ]
    r['tags_json'] = json.dumps(tags_list, ensure_ascii=False)
    r['palette_json'] = json.dumps(pal_list, ensure_ascii=False)
    r['includes_json'] = json.dumps(inc_list, ensure_ascii=False)
    return r


def _relation_values(value):
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text.startswith('['):
            try:
                value = json.loads(text)
            except Exception:
                value = text.split(',')
        else:
            value = text.split(',')
    if not isinstance(value, (list, tuple)):
        return [value]
    return list(value)


def _category_id_for_value(cur, value):
    slug = str(value or '').strip()
    if not slug:
        return None
    site_to_slug = {
        site_code: category_slug
        for category_slug, (site_code, _label) in CATEGORY_SITE_MAP.items()
    }
    slug = site_to_slug.get(slug, slug)
    cur.execute("SELECT category_id FROM categories WHERE slug = %s LIMIT 1", (slug,))
    row = cur.fetchone()
    return int(row['category_id']) if row else None


def _replace_bouquet_palette(cur, bouquet_id, palette_values):
    cur.execute("DELETE FROM bouquet_palette WHERE bouquet_id = %s", (bouquet_id,))
    for position, raw_value in enumerate(_relation_values(palette_values), start=1):
        value = str(raw_value or '').strip()
        if not value:
            continue
        color_id = None
        if re.fullmatch(r'#[0-9a-fA-F]{6}', value):
            color_hex = value.lower()
            cur.execute(
                "SELECT color_id FROM palette_colors WHERE color_hex = %s ORDER BY color_id LIMIT 1",
                (color_hex,),
            )
            row = cur.fetchone()
            if row:
                color_id = int(row['color_id'])
            else:
                cur.execute(
                    "INSERT INTO palette_colors (color_name, color_hex) VALUES (%s, %s)",
                    (color_hex, color_hex),
                )
                color_id = cur.lastrowid
        else:
            cur.execute(
                "SELECT color_id FROM palette_colors WHERE color_name = %s LIMIT 1",
                (value,),
            )
            row = cur.fetchone()
            if row:
                color_id = int(row['color_id'])
        if color_id is not None:
            cur.execute(
                """INSERT INTO bouquet_palette (bouquet_id, palette_order, color_id)
                   VALUES (%s, %s, %s)""",
                (bouquet_id, position, color_id),
            )


def _replace_bouquet_components(cur, bouquet_id, components):
    cur.execute("DELETE FROM bouquet_components WHERE bouquet_id = %s", (bouquet_id,))
    for position, item in enumerate(_relation_values(components), start=1):
        if isinstance(item, dict):
            name = str(item.get('name') or item.get('component_name') or '').strip()
            quantity = item.get('qty') or item.get('count') or item.get('quantity_text') or ''
            note = item.get('note') or ''
        else:
            name = str(item or '').strip()
            quantity = ''
            note = ''
        if not name:
            continue
        cur.execute(
            """INSERT INTO bouquet_components
               (bouquet_id, component_order, component_name, quantity_text, note)
               VALUES (%s, %s, %s, %s, %s)""",
            (bouquet_id, position, name, str(quantity), str(note)),
        )


def _replace_bouquet_occasions(cur, bouquet_id, primary_category_id, occasions):
    cur.execute("DELETE FROM bouquet_occasions WHERE bouquet_id = %s", (bouquet_id,))
    seen = {int(primary_category_id)}
    for value in _relation_values(occasions):
        category_id = _category_id_for_value(cur, value)
        if category_id is None or category_id in seen:
            continue
        cur.execute(
            """INSERT INTO bouquet_occasions (bouquet_id, category_id)
               VALUES (%s, %s)""",
            (bouquet_id, category_id),
        )
        seen.add(category_id)


def enrich_admin_order(row):
    r = dict(row)
    r['id'] = r['order_id']
    r['order_no'] = r['order_number']
    if r.get('status') == 'completed':
        r['status'] = 'done'
    r['phone'] = r.get('client_phone') or r.get('recipient_phone') or ''
    r['email'] = r.get('client_email') or ''
    r['item_count'] = int(r.get('items_count') or 1)
    r['time_slot'] = r.get('delivery_slot') or '12:00–15:00'
    r['delivery_price'] = float(r.get('delivery_fee') or 0)
    r['discount'] = float(r.get('discount_amount') or 0)
    r['payment_status'] = r.get('payment_status') or 'pending'
    return r


def get_client_profile(conn, client_id):
    cur = conn.cursor()
    cur.execute(
        """SELECT client_id, full_name, phone, email, city, address,
                  bonus_points, discount_pct, login, last_login_at
             FROM clients WHERE client_id = %s""",
        (client_id,),
    )
    row = cur.fetchone()
    cur.close()
    if not row:
        return None
    profile = dict(row)
    profile['id'] = row['client_id']
    profile['role'] = 'client'
    profile['bonus_points'] = float(row.get('bonus_points') or 0)
    profile['discount_pct'] = float(row.get('discount_pct') or 0)
    return profile


def db_table_inventory(conn):
    cur = conn.cursor()
    if DB_ENGINE == 'mysql':
        cur.execute(
            """SELECT table_name AS name
                 FROM information_schema.tables
                WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'
                ORDER BY table_name"""
        )
        names = [r['name'] for r in cur.fetchall()]
    else:
        cur.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        names = [r['name'] for r in cur.fetchall()]
    items = []
    for name in names:
        count = None
        try:
            cur.execute(f"SELECT COUNT(*) AS cnt FROM `{name}`")
            count = int((cur.fetchone() or {}).get('cnt') or 0)
        except Exception:
            count = None
        items.append({'name': name, 'rows': count})
    cur.close()
    return items


def client_order_status_label(status):
    return {
        'new': 'Новый',
        'confirmed': 'Подтверждён',
        'assembling': 'Собирается',
        'delivering': 'В доставке',
        'completed': 'Выполнен',
        'cancelled': 'Отменён',
    }.get(status, status)


class BaseAppHandler(SimpleHTTPRequestHandler):
    is_admin_app = False

    def log_message(self, fmt, *args):
        sys.stdout.write("[%s :%d] %s\n" % (
            self.log_date_time_string(),
            ADMIN_PORT if self.is_admin_app else SITE_PORT,
            fmt % args
        ))

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False, default=json_default).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-Auth-Token, Authorization')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, PATCH, DELETE, OPTIONS')
        self.send_header('Cache-Control', 'no-store, no-cache, must-revalidate')
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-Auth-Token, Authorization')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, PATCH, DELETE, OPTIONS')
        self.end_headers()

    def read_json_body(self):
        length = int(self.headers.get('Content-Length') or '0')
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode('utf-8', errors='replace')
        try:
            return json.loads(raw)
        except Exception:
            return {}

    def extract_token(self):
        auth = (self.headers.get('Authorization') or '').strip()
        if auth.lower().startswith('bearer '):
            return auth[7:].strip()
        token = (self.headers.get('X-Auth-Token') or '').strip()
        if token:
            return token
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        return (qs.get('token') or [''])[0].strip()

    def get_auth_user(self):
        token = self.extract_token()
        return SESSIONS.get(token)

    def require_auth(self, roles=('admin', 'manager')):
        user = self.get_auth_user()
        if not user:
            self.send_json({'ok': False, 'error': 'Требуется авторизация'}, status=401)
            return None
        if user.get('role') not in roles:
            try:
                conn = get_db()
                log_admin_action(
                    conn,
                    user,
                    'access_denied',
                    'api',
                    self.path,
                    f"Отказано в доступе к {self.path} для роли «{user.get('role')}»",
                )
                conn.close()
            except Exception:
                pass
            self.send_json({'ok': False, 'error': 'Недостаточно прав для данной операции'}, status=403)
            return None
        return user

    def require_client_auth(self):
        user = self.get_auth_user()
        if not user or user.get('role') != 'client':
            self.send_json({'ok': False, 'error': 'Требуется вход в личный кабинет'}, status=401)
            return None
        return user

    # -----------------------------------------------------------------
    # HTTP GET
    # -----------------------------------------------------------------
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        # Не отдаём по HTTP исходники сервера, файлы БД и служебные файлы репозитория.
        blocked_exact = {
            '/server.py', '/normalization.py', '/requirements.txt',
            '/render.yaml', '/README.md', '/.nojekyll',
        }
        if (
            path in blocked_exact
            or path == '/database'
            or path.startswith('/database/')
            or path.startswith('/.git')
            or path.startswith('/.env')
            or path.startswith('/.github')
        ):
            self.send_error(404, 'Not Found')
            return

        if path == '/api/sync-version':
            self.send_json({'ok': True, 'engine': DB_ENGINE, **get_sync_state()})
            return

        if path == '/api/catalog':
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("SELECT * FROM v_catalog WHERE is_active = 1 ORDER BY popularity DESC, bouquet_id ASC")
                rows = cur.fetchall()
                cur.execute("SELECT * FROM categories WHERE is_active = 1 ORDER BY sort_order ASC")
                categories = cur.fetchall()
                cur.execute("SELECT * FROM flower_types ORDER BY sort_order ASC")
                flower_types = cur.fetchall()
                cur.execute("SELECT * FROM v_reviews_public LIMIT 12")
                reviews = cur.fetchall()
                cur.execute("SELECT setting_key, setting_value FROM settings")
                settings = {r['setting_key']: r['setting_value'] for r in cur.fetchall()}
                cur.close()
                conn.close()
                self.send_json({
                    'ok': True,
                    'engine': DB_ENGINE,
                    'sync': get_sync_state(),
                    'bouquets': [format_bouquet_for_site(r) for r in rows],
                    'categories': categories,
                    'flower_types': flower_types,
                    'reviews': reviews,
                    'settings': settings,
                })
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path == '/api/health':
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("SELECT DATABASE() AS db_name" if DB_ENGINE == 'mysql' else "SELECT 'kultcvetov_live' AS db_name")
                db_name = (cur.fetchone() or {}).get('db_name', 'kultcvetov_live')
                cur.execute("SELECT COUNT(*) AS cnt FROM bouquets")
                b_cnt = cur.fetchone()['cnt']
                cur.execute("SELECT COUNT(*) AS cnt FROM orders")
                o_cnt = cur.fetchone()['cnt']
                cur.close()
                conn.close()
                self.send_json({
                    'ok': True,
                    'engine': DB_ENGINE,
                    'database': db_name,
                    'bouquets': b_cnt,
                    'orders': o_cnt,
                    'sync': get_sync_state(),
                })
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path == '/api/auth/status':
            username = (qs.get('username') or [''])[0].strip()
            scope = (qs.get('scope') or [STAFF_LOGIN_SCOPE])[0].strip()
            if scope not in (STAFF_LOGIN_SCOPE, CLIENT_LOGIN_SCOPE):
                scope = STAFF_LOGIN_SCOPE
            try:
                conn = get_db()
                payload = login_status_payload(conn, username, scope)
                conn.close()
                self.send_json({'ok': True, 'username': username, 'scope': scope, **payload})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path == '/api/client/me':
            user = self.require_client_auth()
            if not user:
                return
            try:
                conn = get_db()
                profile = get_client_profile(conn, user['client_id'])
                if not profile:
                    conn.close()
                    self.send_json({'ok': False, 'error': 'Клиент не найден'}, status=404)
                    return
                cur = conn.cursor()
                cur.execute("SELECT * FROM v_client_stats WHERE client_id = %s", (user['client_id'],))
                stats = cur.fetchone() or {}
                cur.close()
                conn.close()
                profile['orders_count'] = int(stats.get('orders_count') or 0)
                profile['total_spent'] = float(stats.get('total_spent') or 0)
                profile['avg_check'] = float(stats.get('avg_check') or 0)
                profile['last_order_at'] = stats.get('last_order_at')
                self.send_json({'ok': True, 'client': profile, 'engine': DB_ENGINE, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path == '/api/client/orders':
            user = self.require_client_auth()
            if not user:
                return
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute(
                    "SELECT * FROM v_order_details WHERE client_id = %s ORDER BY order_id DESC",
                    (user['client_id'],),
                )
                orders = []
                for row in cur.fetchall():
                    od = dict(row)
                    od['status_label'] = client_order_status_label(row.get('status'))
                    od['payment_status'] = row.get('payment_status') or 'pending'
                    od['payment_status_label'] = {
                        'pending': 'Ожидает оплаты',
                        'paid': 'Оплачен',
                        'refunded': 'Возврат',
                    }.get(od['payment_status'], od['payment_status'])
                    od['total'] = float(row.get('total') or 0)
                    orders.append(od)
                cur.close()
                conn.close()
                self.send_json({'ok': True, 'orders': orders, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path == '/api/admin/db-info':
            user = self.require_auth(roles=('admin',))
            if not user:
                return
            try:
                conn = get_db()
                inventory = db_table_inventory(conn)
                cur = conn.cursor()
                if DB_ENGINE == 'mysql':
                    cur.execute(
                        """SELECT trigger_name AS name, event_manipulation AS event_name,
                                  event_object_table AS table_name, action_timing,
                                  action_statement AS sql
                             FROM information_schema.triggers
                            WHERE trigger_schema = DATABASE()
                            ORDER BY trigger_name"""
                    )
                    db_triggers = cur.fetchall()
                    cur.execute(
                        """SELECT routine_name AS name, routine_type
                             FROM information_schema.routines
                            WHERE routine_schema = DATABASE()
                            ORDER BY routine_type, routine_name"""
                    )
                    routines = cur.fetchall()
                    cur.execute(
                        """SELECT table_name AS name
                             FROM information_schema.views
                            WHERE table_schema = DATABASE()
                            ORDER BY table_name"""
                    )
                    views = [r['name'] for r in cur.fetchall()]
                else:
                    cur.execute(
                        "SELECT name, tbl_name, sql FROM sqlite_master WHERE type = 'trigger' ORDER BY name"
                    )
                    db_triggers = []
                    for r in cur.fetchall():
                        sql_text = r.get('sql') or ''
                        # Событие берём из заголовка CREATE TRIGGER, а не из тела:
                        # внутри тела могут встречаться другие INSERT/UPDATE/DELETE.
                        header = re.search(
                            r'\b(BEFORE|AFTER)\s+(INSERT|UPDATE|DELETE)\b',
                            sql_text,
                            re.IGNORECASE,
                        )
                        if header:
                            timing = header.group(1).upper()
                            event_name = header.group(2).upper()
                        else:
                            upper_sql = sql_text.upper()
                            timing = 'BEFORE' if 'BEFORE' in upper_sql else 'AFTER'
                            event_name = ''
                            for token in ('INSERT', 'UPDATE', 'DELETE'):
                                if f' {token} ' in upper_sql or f' {token}\n' in upper_sql:
                                    event_name = token
                                    break
                        db_triggers.append({
                            'name': r['name'],
                            'event_name': event_name,
                            'table_name': r.get('tbl_name') or '',
                            'action_timing': timing,
                            'sql': sql_text,
                        })
                    routines = []
                    cur.execute("SELECT name FROM sqlite_master WHERE type = 'view' ORDER BY name")
                    views = [r['name'] for r in cur.fetchall()]
                cur.execute(
                    """SELECT COUNT(*) AS cnt, COALESCE(SUM(stock_qty), 0) AS total_stock,
                              COALESCE(MIN(stock_qty), 0) AS min_stock
                         FROM bouquets WHERE is_active = 1"""
                )
                stock_row = cur.fetchone() or {}
                cur.close()
                conn.close()
                self.send_json({
                    'ok': True,
                    'engine': DB_ENGINE,
                    'user': user,
                    'tables': inventory,
                    'table_count': len(inventory),
                    'views': views,
                    'view_count': len(views),
                    'triggers': DB_TRIGGERS,
                    'db_triggers': db_triggers,
                    'procedures': DB_PROCEDURES,
                    'functions': DB_FUNCTIONS,
                    'routines': routines,
                    'roles': DB_ROLES,
                    'stock': {
                        'active_bouquets': int(stock_row.get('cnt') or 0),
                        'total': int(stock_row.get('total_stock') or 0),
                        'min': int(stock_row.get('min_stock') or 0),
                    },
                    'lock_policy': {'attempts': LOCK_AFTER_ATTEMPTS, 'seconds': LOCK_SECONDS},
                    'sync': get_sync_state(),
                })
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path == '/api/admin/me':
            user = self.require_auth()
            if not user:
                return
            self.send_json({'ok': True, 'user': user, 'engine': DB_ENGINE, 'sync': get_sync_state()})
            return

        if path in ('/api/admin/dashboard', '/api/admin/overview'):
            user = self.require_auth()
            if not user:
                return
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("""
                    SELECT
                      COUNT(*) AS orders_count,
                      COUNT(*) AS total_orders,
                      COALESCE(SUM(CASE WHEN status = 'new' THEN 1 ELSE 0 END), 0) AS new_orders,
                      COALESCE(SUM(CASE WHEN status IN ('confirmed','assembling','delivering') THEN 1 ELSE 0 END), 0) AS delivering_orders,
                      COALESCE(SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END), 0) AS completed_orders,
                      COALESCE(SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END), 0) AS cancelled_orders,
                      COALESCE(SUM(CASE WHEN status <> 'cancelled' THEN total ELSE 0 END), 0) AS revenue_total,
                      COALESCE(ROUND(AVG(CASE WHEN status <> 'cancelled' THEN total END), 2), 0) AS avg_check
                    FROM orders
                """)
                kpi = cur.fetchone()
                cur.execute("SELECT COUNT(*) AS cnt FROM clients")
                kpi['clients_count'] = cur.fetchone()['cnt']
                cur.execute("SELECT COUNT(*) AS cnt, COALESCE(SUM(stock_qty),0) AS stock_sum FROM bouquets WHERE is_active = 1")
                b_row = cur.fetchone()
                kpi['bouquets_active'] = b_row['cnt']
                kpi['total_stock'] = b_row['stock_sum']
                cur.execute("SELECT COUNT(*) AS cnt, COALESCE(ROUND(AVG(rating),2),5.0) AS avg_r FROM reviews WHERE is_published = 1")
                r_row = cur.fetchone()
                kpi['reviews_published'] = r_row['cnt']
                kpi['avg_rating'] = r_row['avg_r']
                cur.execute("SELECT COUNT(DISTINCT session_id) AS cnt FROM cart_events")
                active_carts_cnt = cur.fetchone()['cnt']
                kpi['cart_events_today'] = active_carts_cnt
                cur.execute("SELECT COUNT(*) AS cnt FROM v_low_stock")
                low_stock_cnt = cur.fetchone()['cnt']
                kpi['low_stock_count'] = low_stock_cnt

                cur.execute("SELECT * FROM v_monthly_revenue")
                monthly_revenue = cur.fetchall()
                cur.execute("SELECT * FROM v_daily_revenue ORDER BY order_day ASC")
                daily_raw = cur.fetchall()
                daily = [{
                    **d,
                    'day': str(d.get('sale_day') or d.get('order_day') or ''),
                    'revenue': float(d.get('gross_revenue') or d.get('revenue') or d.get('day_revenue') or 0),
                    'orders_count': int(d.get('orders_count') or d.get('orders_total') or 0),
                } for d in daily_raw]

                today_iso = date.today().isoformat()
                current_ym = date.today().strftime('%Y-%m')
                daily_by_day = {str(d.get('day') or ''): d for d in daily}
                today_row = daily_by_day.get(today_iso) or (daily[-1] if daily else None)
                month_row = next(
                    (m for m in monthly_revenue if str(m.get('period_ym') or '') == current_ym),
                    None,
                ) or (monthly_revenue[-1] if monthly_revenue else None)
                today_info = {
                    'today_revenue': float(today_row['revenue']) if today_row else float(kpi['revenue_total']),
                    'today_orders': int(today_row['orders_count']) if today_row else int(kpi['total_orders']),
                }
                month_info = {
                    'month_revenue': float(month_row.get('gross_revenue') or month_row.get('revenue') or 0) if month_row else float(kpi['revenue_total']),
                    'month_orders': int(month_row.get('orders_count') or month_row.get('orders_total') or 0) if month_row else int(kpi['total_orders']),
                }

                cur.execute("SELECT * FROM v_top_bouquets LIMIT 10")
                top_bouquets = [{
                    **tb,
                    'revenue': float(tb.get('total_revenue') or tb.get('revenue') or 0),
                    'sold_qty': int(tb.get('units_sold') or tb.get('sold_qty') or 0),
                } for tb in cur.fetchall()]

                cur.execute("SELECT * FROM v_sales_by_category")
                sales_by_category = cur.fetchall()

                cur.execute("SELECT * FROM v_order_status")
                order_statuses = [{
                    **st,
                    'status': 'done' if st.get('status') == 'completed' else st.get('status'),
                    'revenue': float(st.get('total_amount') or st.get('total_sum') or st.get('revenue') or 0),
                    'orders_count': int(st.get('orders_count') or st.get('cnt') or 0),
                } for st in cur.fetchall()]

                cur.execute("SELECT * FROM v_low_stock LIMIT 10")
                low_stock = [{
                    **ls,
                    'stock': int(ls.get('stock_qty') or 0),
                    'stock_value': round(float(ls.get('price') or 0) * int(ls.get('stock_qty') or 0), 2),
                } for ls in cur.fetchall()]

                cur.execute("SELECT * FROM v_order_details ORDER BY order_id DESC LIMIT 8")
                recent_orders = [enrich_admin_order(r) for r in cur.fetchall()]
                cur.execute("SELECT * FROM v_cart_activity LIMIT 10")
                recent_cart_events = cur.fetchall()

                cur.close()
                conn.close()
                self.send_json({
                    'ok': True,
                    'engine': DB_ENGINE,
                    'sync': get_sync_state(),
                    'kpi': kpi,
                    'totals': {
                        'new_orders': int(kpi['new_orders'] or 0),
                        'total_orders': int(kpi['total_orders'] or 0),
                    },
                    'today': today_info,
                    'month': month_info,
                    'active_carts': active_carts_cnt,
                    'latest_orders': recent_orders,
                    'recent_orders': recent_orders,
                    'top_bouquets': top_bouquets,
                    'daily': daily,
                    'statuses': order_statuses,
                    'order_statuses': order_statuses,
                    'low_stock_count': low_stock_cnt,
                    'low_stock': low_stock,
                    'monthly_revenue': monthly_revenue,
                    'sales_by_category': sales_by_category,
                    'recent_cart_events': recent_cart_events,
                })
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path == '/api/admin/orders':
            user = self.require_auth()
            if not user:
                return
            status_filter = (qs.get('status') or [''])[0].strip()
            if status_filter == 'done':
                status_filter = 'completed'
            pay_filter = (qs.get('payment_status') or [''])[0].strip()
            client_id_filter = (qs.get('client_id') or [''])[0].strip()
            search_q = (qs.get('q') or [''])[0].strip()
            try:
                conn = get_db()
                cur = conn.cursor()
                sql = "SELECT * FROM v_order_details WHERE 1=1"
                params = []
                if status_filter and status_filter != 'all':
                    sql += " AND status = %s"
                    params.append(status_filter)
                if pay_filter and pay_filter != 'all':
                    sql += " AND payment_status = %s"
                    params.append(pay_filter)
                if client_id_filter:
                    sql += " AND client_id = %s"
                    params.append(int(client_id_filter))
                if search_q:
                    sql += " AND (order_number LIKE %s OR client_name LIKE %s OR client_phone LIKE %s OR recipient_name LIKE %s OR COALESCE(items_summary,'') LIKE %s)"
                    like = f"%{search_q}%"
                    params.extend([like, like, like, like, like])
                sql += " ORDER BY order_id DESC"
                cur.execute(sql, params)
                orders = [enrich_admin_order(r) for r in cur.fetchall()]

                cur.execute("SELECT status, COUNT(*) AS cnt FROM orders GROUP BY status")
                counts = {'new': 0, 'confirmed': 0, 'assembling': 0, 'delivering': 0, 'done': 0, 'cancelled': 0}
                for cr in cur.fetchall():
                    st_key = 'done' if cr['status'] == 'completed' else cr['status']
                    counts[st_key] = int(cr['cnt'])

                cur.execute("SELECT * FROM delivery_zones ORDER BY zone_id")
                zones = cur.fetchall()
                cur.close()
                conn.close()
                self.send_json({'ok': True, 'orders': orders, 'counts': counts, 'zones': zones, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path.startswith('/api/admin/orders/') and path.count('/') == 4:
            user = self.require_auth()
            if not user:
                return
            order_id = int(path.rsplit('/', 1)[1])
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("SELECT * FROM v_order_details WHERE order_id = %s", (order_id,))
                raw_order = cur.fetchone()
                if not raw_order:
                    cur.close()
                    conn.close()
                    self.send_json({'ok': False, 'error': 'Заказ не найден'}, status=404)
                    return
                order = enrich_admin_order(raw_order)
                cur.execute("SELECT bonus_points FROM clients WHERE client_id = %s", (order['client_id'],))
                cl_row = cur.fetchone()
                order['bonus_points'] = float((cl_row or {}).get('bonus_points') or 0)

                cur.execute("""
                    SELECT oi.*, b.image_url AS bouquet_image, b.slug AS bouquet_slug
                    FROM order_items oi
                    LEFT JOIN bouquets b ON b.bouquet_id = oi.bouquet_id
                    WHERE oi.order_id = %s
                    ORDER BY oi.order_item_id
                """, (order_id,))
                size_to_ui = {'S': 'compact', 'M': 'classic', 'L': 'grand'}
                items = []
                for it in cur.fetchall():
                    item_dict = dict(it)
                    item_dict['id'] = it['order_item_id']
                    item_dict['image'] = it.get('bouquet_image') or 'assets/img/pastel-roses.jpg'
                    item_dict['name'] = it.get('bouquet_title') or 'Букет'
                    item_dict['code'] = it.get('bouquet_slug') or f"bouquet-{it.get('bouquet_id')}"
                    item_dict['size_code'] = size_to_ui.get(it.get('size_code'), it.get('size_code') or 'classic')
                    items.append(item_dict)

                cur.execute("SELECT * FROM order_status_history WHERE order_id = %s ORDER BY history_id DESC", (order_id,))
                history = []
                for h in cur.fetchall():
                    hd = dict(h)
                    hd['old_status'] = 'done' if h.get('old_status') == 'completed' else (h.get('old_status') or 'new')
                    hd['new_status'] = 'done' if h.get('new_status') == 'completed' else (h.get('new_status') or 'new')
                    hd['created_at'] = h.get('changed_at') or h.get('created_at')
                    history.append(hd)

                order['items'] = items
                order['history'] = history
                cur.close()
                conn.close()
                self.send_json({'ok': True, 'order': order, 'items': items, 'history': history})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path in ('/api/admin/cart-events', '/api/admin/live-carts'):
            user = self.require_auth()
            if not user:
                return
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("""
                    SELECT
                      ce.*,
                      COALESCE(b.name, ce.bouquet_title) AS bouquet_name,
                      c.name AS category_label
                    FROM cart_events ce
                    LEFT JOIN bouquets b ON b.bouquet_id = ce.bouquet_id
                    LEFT JOIN categories c ON c.category_id = b.category_id
                    ORDER BY ce.event_id DESC
                    LIMIT 80
                """)
                raw_events = cur.fetchall()
                events = []
                sessions_map = {}
                for ev in raw_events:
                    ed = dict(ev)
                    ed['id'] = ev['event_id']
                    ed['price'] = float(ev.get('unit_price') or 0) * int(ev.get('qty') or 1)
                    events.append(ed)

                    sid = ev['session_id']
                    if sid not in sessions_map:
                        sessions_map[sid] = {
                            'session_id': sid,
                            'checkouts': 1 if ev.get('event_type') in ('open_checkout', 'quick_order', 'checkout') else 0,
                            'last_seen': ev.get('created_at'),
                            'total': float(ev.get('cart_total') or 0),
                            'items_by_name': {},
                        }
                    else:
                        if ev.get('event_type') in ('open_checkout', 'quick_order', 'checkout'):
                            sessions_map[sid]['checkouts'] = 1
                    bname = ed.get('bouquet_name')
                    if bname and ev.get('event_type') in ('add', 'update', 'quick_order'):
                        if bname not in sessions_map[sid]['items_by_name']:
                            sessions_map[sid]['items_by_name'][bname] = {
                                'name': bname,
                                'qty': int(ev.get('qty') or 1),
                                'price': float(ev.get('unit_price') or 0),
                            }

                carts = []
                for sid, sdata in list(sessions_map.items())[:16]:
                    items_list = list(sdata['items_by_name'].values())
                    calc_total = sum(i['qty'] * i['price'] for i in items_list)
                    carts.append({
                        'session_id': sid,
                        'checkouts': sdata['checkouts'],
                        'last_seen': sdata['last_seen'],
                        'total': sdata['total'] if sdata['total'] > 0 else calc_total,
                        'items': items_list,
                    })

                cur.close()
                conn.close()
                self.send_json({
                    'ok': True,
                    'active_carts': len(carts),
                    'events': events,
                    'carts': carts,
                    'sync': get_sync_state(),
                })
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path == '/api/admin/bouquets':
            user = self.require_auth()
            if not user:
                return
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("SELECT * FROM v_catalog ORDER BY bouquet_id ASC")
                bouquets = [enrich_admin_bouquet(r) for r in cur.fetchall()]
                cur.execute("SELECT * FROM categories ORDER BY sort_order ASC")
                categories = cur.fetchall()
                cur.execute("SELECT * FROM flower_types ORDER BY sort_order ASC")
                flower_types = cur.fetchall()
                cur.close()
                conn.close()
                self.send_json({
                    'ok': True,
                    'bouquets': bouquets,
                    'categories': categories,
                    'types': flower_types,
                    'flower_types': flower_types,
                    'sync': get_sync_state(),
                })
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path == '/api/admin/clients':
            user = self.require_auth()
            if not user:
                return
            search_q = (qs.get('q') or [''])[0].strip()
            try:
                conn = get_db()
                cur = conn.cursor()
                sql = """
                    SELECT vs.*, c.address, fn_client_level(vs.client_id) AS client_level
                    FROM v_client_stats vs
                    LEFT JOIN clients c ON c.client_id = vs.client_id
                    WHERE 1=1
                """
                params = []
                if search_q:
                    sql += " AND (vs.full_name LIKE %s OR vs.phone LIKE %s OR COALESCE(vs.email,'') LIKE %s OR COALESCE(vs.city,'') LIKE %s)"
                    like = f"%{search_q}%"
                    params.extend([like, like, like, like])
                sql += " ORDER BY vs.client_id DESC"
                cur.execute(sql, params)
                clients = []
                for r in cur.fetchall():
                    cd = dict(r)
                    cd['id'] = r['client_id']
                    cd['level'] = r.get('client_level') or 'Стандарт'
                    cd['last_order_at'] = r.get('last_order_at')
                    clients.append(cd)
                cur.close()
                conn.close()
                self.send_json({'ok': True, 'clients': clients, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path == '/api/admin/reviews':
            user = self.require_auth()
            if not user:
                return
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("""
                    SELECT r.*, b.name AS bouquet_name, COALESCE(c.full_name, r.author_name) AS client_name
                    FROM reviews r
                    LEFT JOIN bouquets b ON b.bouquet_id = r.bouquet_id
                    LEFT JOIN clients c ON c.client_id = r.client_id
                    ORDER BY r.review_id DESC
                """)
                reviews = []
                for r in cur.fetchall():
                    rd = dict(r)
                    rd['id'] = r['review_id']
                    rd['body'] = r.get('comment_text') or ''
                    reviews.append(rd)
                cur.close()
                conn.close()
                self.send_json({'ok': True, 'reviews': reviews, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path == '/api/admin/reports':
            user = self.require_auth()
            if not user:
                return
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("SELECT * FROM v_sales_by_category")
                sales_by_category = cur.fetchall()
                cur.execute("SELECT * FROM v_top_bouquets")
                top_bouquets = cur.fetchall()
                cur.execute("SELECT vs.*, fn_client_level(vs.client_id) AS client_level FROM v_client_stats vs ORDER BY vs.total_spent DESC")
                client_stats = cur.fetchall()
                cur.execute("SELECT * FROM v_monthly_revenue")
                monthly_revenue = cur.fetchall()
                cur.execute("SELECT * FROM v_daily_revenue LIMIT 30")
                daily_revenue = cur.fetchall()
                cur.execute("SELECT * FROM v_low_stock")
                low_stock = cur.fetchall()
                cur.execute("SELECT * FROM v_order_status")
                order_status = cur.fetchall()
                cur.execute("SELECT * FROM v_cart_activity LIMIT 50")
                cart_activity = cur.fetchall()
                cur.execute("SELECT * FROM v_reviews_public")
                reviews_public = cur.fetchall()
                cur.close()
                conn.close()
                reports_bundle = {
                    'sales_by_category': sales_by_category,
                    'top_bouquets': top_bouquets,
                    'client_stats': client_stats,
                    'monthly_revenue': monthly_revenue,
                    'daily_revenue': daily_revenue,
                    'low_stock': low_stock,
                    'order_status': order_status,
                    'cart_activity': cart_activity,
                    'reviews_public': reviews_public,
                }
                self.send_json({
                    'ok': True,
                    'reports': reports_bundle,
                    **reports_bundle,
                    'sync': get_sync_state(),
                })
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path == '/api/admin/settings':
            user = self.require_auth()
            if not user:
                return
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("SELECT * FROM settings ORDER BY setting_key")
                raw_settings = cur.fetchall()
                kv = {r['setting_key']: r['setting_value'] for r in raw_settings}
                aliases = {
                    'shop_name': kv.get('shop_name') or 'Культ цветов',
                    'currency': kv.get('currency') or 'BYN',
                    'delivery_price': kv.get('delivery_price') or kv.get('default_delivery_fee') or '15',
                    'delivery_free_from': kv.get('delivery_free_from') or kv.get('free_delivery_from') or '250',
                    'bonus_percent': kv.get('bonus_percent') or kv.get('bonus_cashback_pct') or '5',
                }
                settings_list = []
                seen = set()
                for r in raw_settings:
                    d = dict(r)
                    d['skey'] = r['setting_key']
                    d['svalue'] = r['setting_value']
                    settings_list.append(d)
                    seen.add(r['setting_key'])
                for ak, av in aliases.items():
                    if ak not in seen:
                        settings_list.append({'setting_key': ak, 'setting_value': str(av), 'skey': ak, 'svalue': str(av)})
                cur.close()
                conn.close()
                self.send_json({'ok': True, 'settings': settings_list, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path in ('/api/admin/journal', '/api/admin/audit'):
            user = self.require_auth(roles=('admin',))
            if not user:
                return
            section_filter = (qs.get('section') or [''])[0].strip()
            user_filter = (qs.get('username') or [''])[0].strip()
            role_filter = (qs.get('role') or [''])[0].strip()
            try:
                conn = get_db()
                cur = conn.cursor()
                entity_to_section = {
                    'orders': 'orders',
                    'order_items': 'orders',
                    'bouquets': 'bouquets',
                    'clients': 'clients',
                    'reviews': 'reviews',
                    'settings': 'settings',
                    'admin_users': 'auth',
                    'api': 'access',
                }
                action_labels = {
                    'login': 'Вход в систему',
                    'logout': 'Выход из системы',
                    'access_denied': 'Отказ в доступе',
                    'create_order': 'Создание заказа',
                    'update_order': 'Изменение заказа',
                    'delete_order': 'Удаление заказа',
                    'create_order_item': 'Добавление позиции',
                    'add_order_item': 'Добавление позиции',
                    'update_order_item': 'Изменение позиции',
                    'delete_order_item': 'Удаление позиции',
                    'create_bouquet': 'Создание букета',
                    'update_bouquet': 'Изменение букета',
                    'delete_bouquet': 'Удаление букета',
                    'create_client': 'Создание клиента',
                    'update_client': 'Изменение клиента',
                    'delete_client': 'Удаление клиента',
                    'moderate_review': 'Модерация отзыва',
                    'delete_review': 'Удаление отзыва',
                    'update_settings': 'Изменение настроек',
                }
                cur.execute("SELECT * FROM admin_actions ORDER BY action_id DESC LIMIT 300")
                all_actions = []
                for a in cur.fetchall():
                    ad = dict(a)
                    ad['id'] = a['action_id']
                    sec = entity_to_section.get(a.get('entity_name') or '', a.get('entity_name') or 'orders')
                    act = (a.get('action_type') or 'update').split('_')[0]
                    if a.get('action_type') in action_labels:
                        act = a.get('action_type')
                    ad['section'] = sec
                    ad['action'] = act
                    ad['action_label'] = action_labels.get(a.get('action_type') or '', a.get('action_type') or '')
                    ad['target'] = f"{a.get('entity_name') or ''} #{a.get('entity_id') or ''}".strip(' #')
                    if section_filter and sec != section_filter:
                        continue
                    if user_filter and a.get('username') != user_filter:
                        continue
                    if role_filter and a.get('role') != role_filter:
                        continue
                    all_actions.append(ad)

                cur.execute("SELECT DISTINCT username FROM admin_actions ORDER BY username")
                user_names = [u['username'] for u in cur.fetchall()]
                cur.execute("SELECT DISTINCT role FROM admin_actions ORDER BY role")
                roles = [r['role'] for r in cur.fetchall()]
                cur.close()
                conn.close()
                self.send_json({
                    'ok': True,
                    'actions': all_actions,
                    'sections': ['orders', 'bouquets', 'clients', 'reviews', 'settings', 'auth', 'access'],
                    'users': user_names,
                    'roles': roles,
                    'total': len(all_actions),
                    'sync': get_sync_state(),
                })
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        return super().do_GET()

    # -----------------------------------------------------------------
    # HTTP POST
    # -----------------------------------------------------------------
    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        data = self.read_json_body()

        # 1. Событие корзины в реальном времени с сайта
        if path == '/api/cart-event':
            try:
                conn = get_db()
                cur = conn.cursor()
                slug = (data.get('bouquet_slug') or data.get('slug') or data.get('code') or '').strip()
                bouquet_id = data.get('bouquet_id')
                bouquet_title = (data.get('bouquet_title') or data.get('name') or data.get('product_name') or '').strip()
                if slug and not bouquet_id:
                    cur.execute("SELECT bouquet_id, name FROM bouquets WHERE slug = %s LIMIT 1", (slug,))
                    b = cur.fetchone()
                    if b:
                        bouquet_id = b['bouquet_id']
                        if not bouquet_title:
                            bouquet_title = b['name']
                if bouquet_id and not bouquet_title:
                    cur.execute("SELECT name FROM bouquets WHERE bouquet_id = %s LIMIT 1", (bouquet_id,))
                    b = cur.fetchone()
                    if b:
                        bouquet_title = b['name']

                ev_type = data.get('event_type') or 'add'
                if ev_type not in ('view', 'add', 'update', 'remove', 'clear', 'open_checkout', 'quick_order', 'checkout'):
                    ev_type = 'add'
                qty_raw = data.get('qty')
                qty = int(qty_raw) if qty_raw is not None else 1
                unit_price = data.get('unit_price')
                if unit_price is None:
                    unit_price = data.get('price')
                cart_total = data.get('cart_total')
                if cart_total is None:
                    cart_total = data.get('total')
                size_code = (data.get('size_code') or data.get('size') or 'M')
                size_code = str(size_code).strip().upper()[:1] or 'M'

                cur.execute(
                    """INSERT INTO cart_events
                       (session_id, event_type, bouquet_id, bouquet_title, size_code, qty, unit_price, cart_total, cart_count, client_hint)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (
                        (data.get('session_id') or 'guest')[:64],
                        ev_type,
                        bouquet_id,
                        (bouquet_title or None),
                        size_code,
                        qty,
                        float(unit_price or 0),
                        float(cart_total or 0),
                        int(data.get('cart_count') or 0),
                        (data.get('client_hint') or 'Посетитель сайта')[:140],
                    ),
                )
                event_id = cur.lastrowid
                cur.close()
                conn.commit()
                conn.close()
                bump_sync('cart_event')
                self.send_json({'ok': True, 'event_id': event_id, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        # 2. Оформление заказа с сайта (корзина или быстрый заказ)
        if path == '/api/order':
            client_user = self.require_client_auth()
            if not client_user:
                return
            phone = normalize_by_phone(data.get('phone'))
            if not phone:
                self.send_json({'ok': False, 'error': BY_PHONE_ERROR}, status=400)
                return
            recipient_phone = phone
            if data.get('recipientPhone'):
                recipient_phone = normalize_by_phone(data.get('recipientPhone'))
                if not recipient_phone:
                    self.send_json({'ok': False, 'error': BY_PHONE_ERROR}, status=400)
                    return
            try:
                conn = get_db()
                cur = conn.cursor()
                full_name = (data.get('name') or 'Гость сайта').strip()
                email = (data.get('email') or '').strip() or None
                delivery_method = data.get('delivery') or 'courier'
                if delivery_method not in ('courier', 'pickup'):
                    delivery_method = 'courier'
                address = (data.get('address') or '').strip()
                if delivery_method == 'pickup' and not address:
                    address = 'Самовывоз (ул. Зыбицкая, 12)'
                recipient_name = (data.get('recipientName') or full_name).strip()
                delivery_date = data.get('date') or date.today().isoformat()
                delivery_slot = data.get('slot') or data.get('time') or '12:00–15:00'
                card_text = (data.get('card') or data.get('comment') or '').strip() or None
                payment_method = data.get('payment') or 'card'
                if payment_method not in ('card', 'cash', 'erip'):
                    payment_method = 'card'
                is_anonymous = 1 if data.get('anon') else 0
                zone_id = int(data.get('zone_id') or (10 if delivery_method == 'pickup' else 1))
                source = (data.get('source') or 'site')[:30]

                auth_client_id = client_user.get('client_id')
                cur.execute(
                    "SELECT client_id, bonus_points FROM clients WHERE client_id = %s AND is_active = 1 LIMIT 1",
                    (auth_client_id,),
                )
                client_row = cur.fetchone()
                if not client_row:
                    cur.close()
                    conn.close()
                    SESSIONS.pop(self.extract_token(), None)
                    self.send_json({'ok': False, 'error': 'Личный кабинет не найден — войдите заново.'}, status=401)
                    return
                client_id = client_row['client_id']
                bonus_before = float(client_row['bonus_points'] or 0)
                cur.execute(
                    "UPDATE clients SET full_name = %s, address = COALESCE(%s, address), email = COALESCE(%s, email) WHERE client_id = %s",
                    (full_name, address or None, email, client_id),
                )

                order_number = f"KC-{datetime.now().strftime('%Y-%m%d')}-{random.randint(100, 999)}"
                cur.execute(
                    """INSERT INTO orders
                       (order_number, client_id, zone_id, recipient_name, recipient_phone,
                        delivery_method, delivery_address, delivery_date, delivery_slot,
                        card_text, payment_method, is_anonymous, status, source)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'new', %s)""",
                    (
                        order_number, client_id, zone_id, recipient_name, recipient_phone,
                        delivery_method, address, delivery_date, delivery_slot,
                        card_text, payment_method, is_anonymous, source,
                    ),
                )
                order_id = cur.lastrowid

                cur.execute(
                    """INSERT INTO order_status_history (order_id, old_status, new_status, changed_by, note)
                       VALUES (%s, NULL, 'new', %s, 'Заказ оформлен на сайте и записан в БД')""",
                    (order_id, source),
                )

                items = data.get('items') or []
                if not items:
                    b_slug = (data.get('bouquet') or '').strip()
                    if b_slug and b_slug != 'custom':
                        cur.execute("SELECT bouquet_id, name, price FROM bouquets WHERE slug = %s LIMIT 1", (b_slug,))
                    else:
                        cur.execute("SELECT bouquet_id, name, price FROM bouquets WHERE is_active = 1 ORDER BY popularity DESC LIMIT 1")
                    b = cur.fetchone()
                    if b:
                        items = [{
                            'bouquet_id': b['bouquet_id'],
                            'slug': b_slug,
                            'title': b['name'],
                            'size': data.get('size') or 'M',
                            'price': float(b['price']),
                            'qty': int(data.get('qty') or 1),
                        }]

                inserted_items = []
                for it in items:
                    b_id = it.get('bouquet_id')
                    b_slug = it.get('code') or it.get('id') or it.get('slug')
                    b_title = it.get('title') or it.get('name') or ''
                    u_price = float(it.get('price') or 0)
                    qty = max(1, int(it.get('qty') or 1))
                    size_code = normalize_size_code(it.get('size'))

                    if not b_id and b_slug:
                        cur.execute("SELECT bouquet_id, name, price FROM bouquets WHERE slug = %s LIMIT 1", (b_slug,))
                        b_found = cur.fetchone()
                        if b_found:
                            b_id = b_found['bouquet_id']
                            if not b_title:
                                b_title = b_found['name']
                            if u_price <= 0:
                                u_price = float(b_found['price'])

                    if not b_id:
                        cur.execute("SELECT bouquet_id, name, price FROM bouquets ORDER BY bouquet_id ASC LIMIT 1")
                        b_found = cur.fetchone()
                        b_id = b_found['bouquet_id']
                        b_title = b_title or b_found['name']
                        if u_price <= 0:
                            u_price = float(b_found['price'])

                    cur.execute("SELECT name, stock_qty, is_active FROM bouquets WHERE bouquet_id = %s", (b_id,))
                    b_stock = cur.fetchone() or {}
                    st_before = int(b_stock.get('stock_qty') or 0)
                    if not b_title:
                        b_title = str(b_stock.get('name') or 'Букет')
                    if not b_stock or int(b_stock.get('is_active') or 0) != 1:
                        conn.rollback()
                        cur.close()
                        conn.close()
                        self.send_json({'ok': False, 'error': f'Букет «{b_title}» сейчас недоступен для заказа.'}, status=409)
                        return
                    if st_before < qty:
                        conn.rollback()
                        cur.close()
                        conn.close()
                        self.send_json({
                            'ok': False,
                            'error': f'Недостаточно букетов «{b_title}» на складе: осталось {st_before} шт., а в заказе {qty} шт.',
                        }, status=409)
                        return

                    # Цена с учётом размера: та же функция, что и на витрине.
                    cur.execute("SELECT fn_price_by_size(%s, %s) AS size_price", (b_id, size_code))
                    size_price = float((cur.fetchone() or {}).get('size_price') or 0)
                    if size_price > 0:
                        u_price = size_price

                    line_total = round(u_price * qty, 2)
                    cur.execute(
                        """INSERT INTO order_items
                           (order_id, bouquet_id, size_code, bouquet_title, unit_price, qty, line_total)
                           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                        (order_id, b_id, size_code, b_title, u_price, qty, line_total),
                    )
                    cur.execute("SELECT stock_qty FROM bouquets WHERE bouquet_id = %s", (b_id,))
                    st_after = int((cur.fetchone() or {}).get('stock_qty') or 0)
                    inserted_items.append({
                        'bouquet_id': b_id,
                        'name': b_title,
                        'title': b_title,
                        'size': size_code,
                        'qty': qty,
                        'line_total': line_total,
                        'stock_before': st_before,
                        'stock_after': st_after,
                    })

                cur.execute("SELECT * FROM v_order_details WHERE order_id = %s", (order_id,))
                order_summary = cur.fetchone()
                cur.execute("SELECT bonus_points FROM clients WHERE client_id = %s", (client_id,))
                bonus_after = float((cur.fetchone() or {}).get('bonus_points') or 0)

                cur.close()
                conn.commit()
                conn.close()
                bump_sync('new_order')
                self.send_json({
                    'ok': True,
                    'order_id': order_id,
                    'order_no': order_number,
                    'order_number': order_number,
                    'client_id': client_id,
                    'client': {
                        'client_id': client_id,
                        'bonus_before': round(bonus_before, 2),
                        'bonus_after': round(bonus_after, 2),
                    },
                    'order': order_summary,
                    'items': inserted_items,
                    'sync': get_sync_state(),
                })
            except Exception as e:
                try:
                    conn.rollback()
                    conn.close()
                except Exception:
                    pass
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        # 3. Авторизация в панели управления (admin / manager) с защитой от подбора
        if path == '/api/admin/login':
            username = (data.get('username') or '').strip()
            password = (data.get('password') or '').strip()
            pwd_hash = sha256_hex(password)
            try:
                conn = get_db()
                status = login_status_payload(conn, username, STAFF_LOGIN_SCOPE)
                if status['locked']:
                    conn.close()
                    self.send_json({
                        'ok': False,
                        'error': f"Слишком много неверных попыток. Повторите через {status['seconds_left']} с.",
                        'cooldown': True,
                        **status,
                    }, status=429)
                    return

                cur = conn.cursor()
                cur.execute(
                    """SELECT user_id, username, full_name, role
                       FROM admin_users
                       WHERE username = %s AND password_hash = %s AND is_active = 1
                       LIMIT 1""",
                    (username, pwd_hash),
                )
                user = cur.fetchone()
                if not user:
                    register_failed_login(conn, username, STAFF_LOGIN_SCOPE)
                    status = login_status_payload(conn, username, STAFF_LOGIN_SCOPE)
                    cur.close()
                    conn.close()
                    if status['locked']:
                        self.send_json({
                            'ok': False,
                            'error': f"Три неверные попытки. Вход заблокирован на {status['seconds_left']} с.",
                            'cooldown': True,
                            **status,
                        }, status=429)
                    else:
                        self.send_json({
                            'ok': False,
                            'error': f"Неверный логин или пароль. Осталось попыток: {status['attempts_left']}.",
                            'cooldown': False,
                            **status,
                        }, status=401)
                    return

                clear_login_attempts(conn, username, STAFF_LOGIN_SCOPE)
                cur.execute("UPDATE admin_users SET last_login_at = NOW() WHERE user_id = %s", (user['user_id'],))
                token = sha256_hex(f"{username}:{time.time()}:{random.random()}")
                SESSIONS[token] = user
                log_admin_action(conn, user, 'login', 'admin_users', user['user_id'], f"Вход в панель ({user['role']})")
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({
                    'ok': True,
                    'token': token,
                    'user': user,
                    'engine': DB_ENGINE,
                    'login_status': {'locked': False, 'seconds_left': 0, 'failed_count': 0, 'attempts_left': LOCK_AFTER_ATTEMPTS},
                })
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path == '/api/client/register':
            full_name = (data.get('full_name') or data.get('name') or '').strip()
            phone = normalize_by_phone(data.get('phone'))
            if not phone:
                self.send_json({'ok': False, 'error': BY_PHONE_ERROR}, status=400)
                return
            email = (data.get('email') or '').strip() or None
            login_name = (data.get('login') or data.get('username') or '').strip()
            password = (data.get('password') or '').strip()

            if len(full_name) < 2 or len(full_name) > 140:
                self.send_json({'ok': False, 'error': 'Укажите имя и фамилию (от 2 до 140 символов).'}, status=400)
                return
            if email and not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', email):
                self.send_json({'ok': False, 'error': 'Проверьте адрес электронной почты.'}, status=400)
                return
            if not re.match(r'^[A-Za-z0-9_.\-]{3,50}$', login_name):
                self.send_json({'ok': False, 'error': 'Логин — от 3 до 50 символов: латиница, цифры, точка, дефис или подчёркивание.'}, status=400)
                return
            if len(password) < 6:
                self.send_json({'ok': False, 'error': 'Пароль должен быть не короче 6 символов.'}, status=400)
                return

            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("SELECT client_id FROM clients WHERE phone = %s LIMIT 1", (phone,))
                if cur.fetchone():
                    cur.close()
                    conn.close()
                    self.send_json({'ok': False, 'error': 'Клиент с таким телефоном уже зарегистрирован. Войдите в личный кабинет.'}, status=409)
                    return
                cur.execute("SELECT client_id FROM clients WHERE LOWER(login) = LOWER(%s) LIMIT 1", (login_name,))
                if cur.fetchone():
                    cur.close()
                    conn.close()
                    self.send_json({'ok': False, 'error': 'Такой логин уже занят — придумайте другой.'}, status=409)
                    return

                pwd_hash = sha256_hex(password)
                cur.execute(
                    """INSERT INTO clients (full_name, phone, email, login, password_hash, is_active)
                       VALUES (%s, %s, %s, %s, %s, 1)""",
                    (full_name, phone, email, login_name, pwd_hash),
                )
                client_id = cur.lastrowid
                session_user = {
                    'username': login_name,
                    'role': 'client',
                    'client_id': client_id,
                    'full_name': full_name,
                }
                token = sha256_hex(f"client:{login_name}:{time.time()}:{random.random()}")
                SESSIONS[token] = session_user
                log_admin_action(
                    conn,
                    session_user,
                    'register',
                    'clients',
                    client_id,
                    f"Регистрация клиента «{full_name}» на сайте",
                )
                profile = get_client_profile(conn, client_id)
                cur.close()
                conn.commit()
                conn.close()
                bump_sync('new_client')
                self.send_json({
                    'ok': True,
                    'token': token,
                    'client': profile,
                    'engine': DB_ENGINE,
                    'login_status': {'locked': False, 'seconds_left': 0, 'failed_count': 0, 'attempts_left': LOCK_AFTER_ATTEMPTS},
                })
            except Exception as e:
                self.send_json({'ok': False, 'error': f'Не удалось зарегистрироваться: {e}'}, status=500)
            return

        if path == '/api/client/login':
            username = (data.get('username') or data.get('login') or '').strip()
            password = (data.get('password') or '').strip()
            pwd_hash = sha256_hex(password)
            try:
                conn = get_db()
                status = login_status_payload(conn, username, CLIENT_LOGIN_SCOPE)
                if status['locked']:
                    conn.close()
                    self.send_json({
                        'ok': False,
                        'error': f"Слишком много неверных попыток. Повторите через {status['seconds_left']} с.",
                        'cooldown': True,
                        **status,
                    }, status=429)
                    return

                cur = conn.cursor()
                cur.execute(
                    """SELECT client_id, full_name, phone, email, city, address,
                              bonus_points, discount_pct, login, is_active
                         FROM clients
                        WHERE LOWER(login) = LOWER(%s) AND password_hash = %s AND is_active = 1
                        LIMIT 1""",
                    (username, pwd_hash),
                )
                client = cur.fetchone()
                if not client:
                    register_failed_login(conn, username, CLIENT_LOGIN_SCOPE)
                    status = login_status_payload(conn, username, CLIENT_LOGIN_SCOPE)
                    cur.close()
                    conn.close()
                    if status['locked']:
                        self.send_json({
                            'ok': False,
                            'error': f"Три неверные попытки. Вход заблокирован на {status['seconds_left']} с.",
                            'cooldown': True,
                            **status,
                        }, status=429)
                    else:
                        self.send_json({
                            'ok': False,
                            'error': f"Неверный логин или пароль. Осталось попыток: {status['attempts_left']}.",
                            'cooldown': False,
                            **status,
                        }, status=401)
                    return

                clear_login_attempts(conn, username, CLIENT_LOGIN_SCOPE)
                cur.execute("UPDATE clients SET last_login_at = NOW() WHERE client_id = %s", (client['client_id'],))
                session_user = {
                    'username': client['login'] or username,
                    'role': 'client',
                    'client_id': client['client_id'],
                    'full_name': client['full_name'],
                }
                token = sha256_hex(f"client:{username}:{time.time()}:{random.random()}")
                SESSIONS[token] = session_user
                log_admin_action(
                    conn,
                    session_user,
                    'login',
                    'clients',
                    client['client_id'],
                    f"Вход клиента «{client['full_name']}» в личный кабинет",
                )
                profile = get_client_profile(conn, client['client_id'])
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({
                    'ok': True,
                    'token': token,
                    'client': profile,
                    'engine': DB_ENGINE,
                    'login_status': {'locked': False, 'seconds_left': 0, 'failed_count': 0, 'attempts_left': LOCK_AFTER_ATTEMPTS},
                })
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        if path in ('/api/client/logout', '/api/admin/logout'):
            token = self.extract_token()
            SESSIONS.pop(token, None)
            self.send_json({'ok': True})
            return

        # 4. Создание нового заказа из панели админа или менеджера
        if path == '/api/admin/orders':
            user = self.require_auth(roles=('admin', 'manager'))
            if not user:
                return
            c_phone = normalize_by_phone(data.get('phone') or data.get('client_phone'))
            if not c_phone:
                self.send_json({'ok': False, 'error': BY_PHONE_ERROR}, status=400)
                return
            rec_phone = c_phone
            if data.get('recipient_phone'):
                rec_phone = normalize_by_phone(data.get('recipient_phone'))
                if not rec_phone:
                    self.send_json({'ok': False, 'error': BY_PHONE_ERROR}, status=400)
                    return
            try:
                conn = get_db()
                cur = conn.cursor()
                c_name = (data.get('name') or data.get('client_name') or 'Клиент').strip()
                c_email = (data.get('email') or data.get('client_email') or '').strip() or None
                rec_name = (data.get('recipient_name') or c_name).strip()
                del_method = data.get('delivery_method') or 'courier'
                del_address = (data.get('address') or data.get('delivery_address') or 'Самовывоз (ул. Зыбицкая, 12)').strip()
                del_date = data.get('date') or data.get('delivery_date') or date.today().isoformat()
                del_slot = data.get('time') or data.get('delivery_slot') or '12:00–14:00'
                pay_method = data.get('payment') or data.get('payment_method') or 'card'
                card_text = (data.get('comment') or data.get('card_text') or '').strip() or None
                discount_val = float(data.get('discount') or data.get('discount_amount') or 0)
                zone_id = 10 if del_method == 'pickup' else 1

                cur.execute("SELECT client_id FROM clients WHERE phone = %s LIMIT 1", (c_phone,))
                c_row = cur.fetchone()
                if c_row:
                    client_id = c_row['client_id']
                else:
                    cur.execute(
                        "INSERT INTO clients (full_name, phone, email, address) VALUES (%s, %s, %s, %s)",
                        (c_name, c_phone, c_email, del_address),
                    )
                    client_id = cur.lastrowid

                order_number = f"KC-{datetime.now().strftime('%Y-%m%d')}-{random.randint(100, 999)}"
                cur.execute(
                    """INSERT INTO orders
                       (order_number, client_id, zone_id, recipient_name, recipient_phone,
                        delivery_method, delivery_address, delivery_date, delivery_slot,
                        card_text, payment_method, discount_amount, status, source)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'new', 'admin_panel')""",
                    (
                        order_number, client_id, zone_id, rec_name, rec_phone,
                        del_method, del_address, del_date, del_slot,
                        card_text, pay_method, discount_val,
                    ),
                )
                order_id = cur.lastrowid

                cur.execute(
                    """INSERT INTO order_status_history (order_id, old_status, new_status, changed_by, note)
                       VALUES (%s, NULL, 'new', %s, 'Создан в панели управления')""",
                    (order_id, user['username']),
                )

                size_map = {'compact': 'S', 'classic': 'M', 'grand': 'L', 'S': 'S', 'M': 'M', 'L': 'L'}
                items_payload = data.get('items') or []
                if not items_payload:
                    items_payload = [{
                        'bouquet_id': data.get('bouquet_id'),
                        'code': data.get('code'),
                        'size': data.get('size_code') or data.get('size') or 'M',
                        'qty': data.get('qty') or 1,
                    }]

                for it in items_payload:
                    b_row = None
                    if it.get('code'):
                        cur.execute("SELECT bouquet_id, name, price, stock_qty, is_active FROM bouquets WHERE slug = %s LIMIT 1", (it['code'],))
                        b_row = cur.fetchone()
                    if not b_row and it.get('bouquet_id'):
                        cur.execute("SELECT bouquet_id, name, price, stock_qty, is_active FROM bouquets WHERE bouquet_id = %s LIMIT 1", (int(it['bouquet_id']),))
                        b_row = cur.fetchone()
                    if not b_row:
                        cur.execute("SELECT bouquet_id, name, price, stock_qty, is_active FROM bouquets ORDER BY bouquet_id ASC LIMIT 1")
                        b_row = cur.fetchone()

                    sc = size_map.get(str(it.get('size') or 'M'), 'M')
                    qty = max(1, int(it.get('qty') or 1))
                    available = int((b_row or {}).get('stock_qty') or 0)
                    if not b_row or int(b_row.get('is_active') or 0) != 1 or available < qty:
                        conn.rollback()
                        cur.close()
                        conn.close()
                        self.send_json({
                            'ok': False,
                            'error': f"Недостаточно букетов «{(b_row or {}).get('name') or 'Букет'}» на складе: осталось {available} шт.",
                        }, status=409)
                        return
                    mult = 0.80 if sc == 'S' else (1.35 if sc == 'L' else 1.00)
                    cur.execute("SELECT fn_price_by_size(%s, %s) AS size_price", (b_row['bouquet_id'], sc))
                    u_price = float((cur.fetchone() or {}).get('size_price') or 0)
                    if u_price <= 0:
                        u_price = round(float(b_row['price']) * mult, 2)
                    line_total = round(u_price * qty, 2)
                    cur.execute(
                        """INSERT INTO order_items
                           (order_id, bouquet_id, size_code, bouquet_title, unit_price, qty, line_total)
                           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                        (order_id, b_row['bouquet_id'], sc, b_row['name'], u_price, qty, line_total),
                    )

                log_admin_action(conn, user, 'create_order', 'orders', order_id, f"Создан заказ {order_number}")
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({'ok': True, 'order_id': order_id, 'order_no': order_number, 'order_number': order_number, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        # 5. Добавление позиции в существующий заказ: POST /api/admin/orders/<id>/items
        if path.startswith('/api/admin/orders/') and path.endswith('/items'):
            user = self.require_auth(roles=('admin', 'manager'))
            if not user:
                return
            parts = path.strip('/').split('/')
            order_id = int(parts[3])
            size_map = {'compact': 'S', 'classic': 'M', 'grand': 'L', 'S': 'S', 'M': 'M', 'L': 'L'}
            raw_size = str(data.get('size') or data.get('size_code') or 'M')
            size_code = size_map.get(raw_size, 'M')
            qty = max(1, int(data.get('qty') or 1))
            try:
                conn = get_db()
                cur = conn.cursor()
                b_row = None
                if data.get('code'):
                    cur.execute("SELECT bouquet_id, name, price, stock_qty, is_active FROM bouquets WHERE slug = %s LIMIT 1", (data['code'],))
                    b_row = cur.fetchone()
                if not b_row and data.get('bouquet_id'):
                    cur.execute("SELECT bouquet_id, name, price, stock_qty, is_active FROM bouquets WHERE bouquet_id = %s LIMIT 1", (int(data['bouquet_id']),))
                    b_row = cur.fetchone()
                if not b_row:
                    cur.execute("SELECT bouquet_id, name, price, stock_qty, is_active FROM bouquets ORDER BY bouquet_id ASC LIMIT 1")
                    b_row = cur.fetchone()

                bouquet_id = b_row['bouquet_id']
                available = int(b_row.get('stock_qty') or 0)
                if int(b_row.get('is_active') or 0) != 1 or available < qty:
                    conn.rollback()
                    cur.close()
                    conn.close()
                    self.send_json({
                        'ok': False,
                        'error': f"Недостаточно букетов «{b_row['name']}» на складе: осталось {available} шт.",
                    }, status=409)
                    return
                mult = 0.80 if size_code == 'S' else (1.35 if size_code == 'L' else 1.00)
                cur.execute("SELECT fn_price_by_size(%s, %s) AS size_price", (bouquet_id, size_code))
                u_price = float((cur.fetchone() or {}).get('size_price') or 0)
                if u_price <= 0:
                    u_price = round(float(b_row['price']) * mult, 2)
                line_total = round(u_price * qty, 2)
                cur.execute(
                    """INSERT INTO order_items
                       (order_id, bouquet_id, size_code, bouquet_title, unit_price, qty, line_total)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    (order_id, bouquet_id, size_code, b_row['name'], u_price, qty, line_total),
                )
                log_admin_action(conn, user, 'add_order_item', 'order_items', order_id, f"Добавлен букет «{b_row['name']}» ({size_code}) × {qty}")
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({'ok': True, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        # 6. Создание букета: POST /api/admin/bouquets (или /api/admin/bouquet-save)
        if path in ('/api/admin/bouquets', '/api/admin/bouquet-save'):
            user = self.require_auth(roles=('admin', 'manager'))
            if not user:
                return
            bouquet_id = data.get('bouquet_id')
            if user['role'] == 'manager' and not bouquet_id:
                self.send_json({'ok': False, 'error': 'Создание новых букетов доступно только Администратору'}, status=403)
                return
            try:
                conn = get_db()
                cur = conn.cursor()
                name = (data.get('name') or 'Авторский букет').strip()
                slug = (data.get('slug') or data.get('code') or '').strip() or f"bouquet-{int(time.time())}"
                tagline = (data.get('short_description') or data.get('short_desc') or data.get('tagline') or '').strip()

                category_id = data.get('category_id')
                if not category_id and data.get('category_code'):
                    cur.execute("SELECT category_id FROM categories WHERE slug = %s LIMIT 1", (data['category_code'],))
                    cr = cur.fetchone()
                    category_id = cr['category_id'] if cr else 1
                category_id = int(category_id or 1)

                flower_type_id = data.get('flower_type_id')
                if not flower_type_id and data.get('flower_type_code'):
                    cur.execute("SELECT flower_type_id FROM flower_types WHERE slug = %s LIMIT 1", (data['flower_type_code'],))
                    fr = cur.fetchone()
                    flower_type_id = fr['flower_type_id'] if fr else 1
                flower_type_id = int(flower_type_id or 1)

                price = float(data.get('price') or 150)
                old_price = float(data['old_price']) if data.get('old_price') else None
                stems = int(data.get('stems') or 15)
                size_label = (data.get('height') or data.get('height_cm') or data.get('size_label') or '45 см').strip()
                vase_life = (data.get('vase_life') or '7–10 дней').strip()
                palette_values = _relation_values(data.get('palette'))
                aroma = (data.get('mood') or data.get('aroma') or 'Лёгкий').strip()
                featured = 1 if (data.get('is_featured') or data.get('featured')) else 0
                badge = 'Хит' if featured else None
                stock_qty = max(0, int(data.get('stock') if data.get('stock') is not None else (data.get('stock_qty') or 0)))
                image_url = (data.get('image') or data.get('image_url') or 'assets/img/pastel-roses.jpg').strip()
                description = (data.get('description') or '').strip()
                care_text = (data.get('care') or data.get('care_text') or 'Подрежьте стебли под углом 45° и меняйте воду каждые 2 дня.').strip()
                is_active = 1 if data.get('is_active', 1) else 0

                cur.execute(
                    """INSERT INTO bouquets
                       (slug, name, tagline, category_id, flower_type_id, price, old_price,
                        stems, size_label, vase_life, aroma, badge, featured, stock_qty,
                        image_url, image_alt, description, care_text, is_active)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (
                        slug, name, tagline, category_id, flower_type_id, price, old_price,
                        stems, size_label, vase_life, aroma, badge, featured, stock_qty,
                        image_url, name, description, care_text, is_active,
                    ),
                )
                new_id = cur.lastrowid
                for sc, st_t, dm, pm, sm in [
                    ('S', 'Камерный', '28–32 см', 0.80, 0.75),
                    ('M', 'Классический', '35–40 см', 1.00, 1.00),
                    ('L', 'Большой', '45–52 см', 1.35, 1.40),
                ]:
                    cur.execute(
                        """INSERT INTO bouquet_sizes (bouquet_id, size_code, size_title, diameter_cm, price_mult, stems_mult)
                           VALUES (%s,%s,%s,%s,%s,%s)""",
                        (new_id, sc, st_t, dm, pm, sm),
                    )
                _replace_bouquet_palette(
                    cur,
                    new_id,
                    palette_values or ['#e9b7b6', '#f3dcd0', '#9aab8c'],
                )
                _replace_bouquet_components(
                    cur,
                    new_id,
                    data.get('composition', data.get('components', data.get('composition_json'))),
                )
                _replace_bouquet_occasions(
                    cur,
                    new_id,
                    category_id,
                    data.get('occasions', data.get('occasion_codes', [])),
                )
                log_admin_action(conn, user, 'create_bouquet', 'bouquets', new_id, f"Добавлен букет «{name}» ({price} BYN)")
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({'ok': True, 'bouquet_id': new_id, 'sync': get_sync_state()})
            except Exception as e:
                try:
                    conn.rollback()
                    conn.close()
                except Exception:
                    pass
                message = describe_db_error(e)
                friendly = message.startswith('Цена букета') or message.startswith('Остаток') or message.startswith('Букет с таким')
                self.send_json({'ok': False, 'error': message}, status=400 if friendly else 500)
            return

        # 7. Создание клиента: POST /api/admin/clients
        if path == '/api/admin/clients':
            user = self.require_auth(roles=('admin', 'manager'))
            if not user:
                return
            phone = normalize_by_phone(data.get('phone'))
            if not phone:
                self.send_json({'ok': False, 'error': BY_PHONE_ERROR}, status=400)
                return
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute(
                    """INSERT INTO clients (full_name, phone, email, city, address, discount_pct, bonus_points, notes)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                    (
                        (data.get('full_name') or 'Новый клиент').strip(),
                        phone,
                        (data.get('email') or '').strip() or None,
                        (data.get('city') or 'Минск').strip(),
                        (data.get('address') or '').strip() or None,
                        int(float(data.get('discount_pct') or 0)),
                        float(data.get('bonus_points') or 0),
                        (data.get('notes') or '').strip() or None,
                    ),
                )
                cid = cur.lastrowid
                log_admin_action(conn, user, 'create_client', 'clients', cid, f"Добавлен клиент #{cid}")
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({'ok': True, 'client_id': cid, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        # 8. Проверка триггеров: реальный SQL в транзакции с откатом
        if path == '/api/admin/db-demo/trigger':
            user = self.require_auth(roles=('admin',))
            if not user:
                return
            trigger = (data.get('trigger') or 'order_item_insert').strip()
            conn = get_db()
            cur = conn.cursor()
            try:
                if DB_ENGINE == 'mysql':
                    conn.autocommit(False)

                def order_totals(order_id):
                    cur.execute("SELECT subtotal, delivery_fee, total FROM orders WHERE order_id = %s", (order_id,))
                    row = cur.fetchone() or {}
                    return {
                        'subtotal': round(float(row.get('subtotal') or 0), 2),
                        'delivery_fee': round(float(row.get('delivery_fee') or 0), 2),
                        'total': round(float(row.get('total') or 0), 2),
                    }

                def client_bonus(client_id):
                    cur.execute("SELECT bonus_points FROM clients WHERE client_id = %s", (client_id,))
                    return round(float((cur.fetchone() or {}).get('bonus_points') or 0), 2)

                def bouquet_stock(bouquet_id):
                    cur.execute("SELECT stock_qty FROM bouquets WHERE bouquet_id = %s", (bouquet_id,))
                    return int((cur.fetchone() or {}).get('stock_qty') or 0)

                if trigger == 'order_item_insert':
                    cur.execute(
                        """SELECT order_id, client_id, delivery_method, subtotal, delivery_fee, total
                             FROM orders ORDER BY order_id DESC LIMIT 1"""
                    )
                    order = cur.fetchone()
                    cur.execute(
                        """SELECT bouquet_id, name, price, stock_qty
                             FROM bouquets WHERE is_active = 1 AND stock_qty > 0
                            ORDER BY stock_qty DESC, bouquet_id ASC LIMIT 1"""
                    )
                    bouquet = cur.fetchone()
                    if not order or not bouquet:
                        conn.rollback()
                        self.send_json({'ok': False, 'error': 'Нет заказа или букета с остатком для проверки'}, status=400)
                        return
                    before = {
                        'order': {'order_id': order['order_id'], **order_totals(order['order_id'])},
                        'stock_qty': int(bouquet.get('stock_qty') or 0),
                        'bonus_points': client_bonus(order['client_id']),
                        'qty': 1,
                    }
                    price = float(bouquet.get('price') or 0)
                    cur.execute(
                        """INSERT INTO order_items
                           (order_id, bouquet_id, size_code, bouquet_title, unit_price, qty, line_total)
                           VALUES (%s, %s, 'M', %s, %s, 1, %s)""",
                        (order['order_id'], bouquet['bouquet_id'], bouquet['name'], price, price),
                    )
                    after = {
                        'order': {'order_id': order['order_id'], **order_totals(order['order_id'])},
                        'stock_qty': bouquet_stock(bouquet['bouquet_id']),
                        'bonus_points': client_bonus(order['client_id']),
                        'qty': 1,
                    }
                    conn.rollback()
                    self.send_json({
                        'ok': True,
                        'trigger': 'trg_order_items_ai',
                        'title': 'Добавление позиции заказа',
                        'before': before,
                        'after': after,
                        'message': (
                            f"В заказ #{order['order_id']} добавлена позиция «{bouquet['name']}» (1 шт.). "
                            f"Триггер пересчитал сумму заказа ({before['order']['total']:.2f} → {after['order']['total']:.2f} BYN), "
                            f"списал остаток ({before['stock_qty']} → {after['stock_qty']}) и начислил бонусы "
                            f"({before['bonus_points']:.2f} → {after['bonus_points']:.2f}). Изменения отменены."
                        ),
                        'sql': (
                            "INSERT INTO order_items (order_id, bouquet_id, size_code, bouquet_title, unit_price, qty, line_total)\n"
                            f"VALUES ({order['order_id']}, {bouquet['bouquet_id']}, 'M', '{bouquet['name']}', {price:.2f}, 1, {price:.2f});\n-- затем ROLLBACK;"
                        ),
                    })
                    return

                if trigger == 'order_item_update':
                    cur.execute(
                        """SELECT oi.order_item_id, oi.order_id, oi.bouquet_id, oi.unit_price, oi.qty, oi.line_total,
                                  b.name, b.stock_qty, o.client_id
                             FROM order_items oi
                             JOIN bouquets b ON b.bouquet_id = oi.bouquet_id
                             JOIN orders o ON o.order_id = oi.order_id
                            WHERE b.stock_qty > 0
                            ORDER BY oi.order_item_id DESC LIMIT 1"""
                    )
                    item = cur.fetchone()
                    if not item:
                        conn.rollback()
                        self.send_json({'ok': False, 'error': 'Нет позиции заказа с доступным остатком'}, status=400)
                        return
                    old_qty = int(item['qty'] or 1)
                    new_qty = old_qty + 1
                    new_line = round(float(item['unit_price'] or 0) * new_qty, 2)
                    before = {
                        'qty': old_qty,
                        'order': {'order_id': item['order_id'], **order_totals(item['order_id'])},
                        'stock_qty': int(item['stock_qty'] or 0),
                        'bonus_points': client_bonus(item['client_id']),
                    }
                    cur.execute(
                        "UPDATE order_items SET qty = %s, line_total = %s WHERE order_item_id = %s",
                        (new_qty, new_line, item['order_item_id']),
                    )
                    after = {
                        'qty': new_qty,
                        'order': {'order_id': item['order_id'], **order_totals(item['order_id'])},
                        'stock_qty': bouquet_stock(item['bouquet_id']),
                        'bonus_points': client_bonus(item['client_id']),
                    }
                    conn.rollback()
                    self.send_json({
                        'ok': True,
                        'trigger': 'trg_order_items_au',
                        'title': 'Изменение позиции заказа',
                        'before': before,
                        'after': after,
                        'message': (
                            f"В заказе #{item['order_id']} количество букета «{item['name']}» изменено "
                            f"({old_qty} → {new_qty} шт.). Триггер пересчитал заказ "
                            f"({before['order']['total']:.2f} → {after['order']['total']:.2f} BYN), "
                            f"скорректировал остаток ({before['stock_qty']} → {after['stock_qty']}) и бонусы "
                            f"({before['bonus_points']:.2f} → {after['bonus_points']:.2f}). Изменения отменены."
                        ),
                        'sql': (
                            f"UPDATE order_items SET qty = {new_qty}, line_total = {new_line:.2f}\n"
                            f" WHERE order_item_id = {item['order_item_id']};\n-- затем ROLLBACK;"
                        ),
                    })
                    return

                if trigger == 'order_item_delete':
                    cur.execute(
                        """SELECT oi.order_item_id, oi.order_id, oi.bouquet_id, oi.qty, oi.line_total,
                                  b.name, b.stock_qty, o.client_id
                             FROM order_items oi
                             JOIN bouquets b ON b.bouquet_id = oi.bouquet_id
                             JOIN orders o ON o.order_id = oi.order_id
                            ORDER BY oi.order_item_id DESC LIMIT 1"""
                    )
                    item = cur.fetchone()
                    if not item:
                        conn.rollback()
                        self.send_json({'ok': False, 'error': 'Нет позиции заказа для проверки'}, status=400)
                        return
                    before = {
                        'qty': int(item['qty'] or 1),
                        'order': {'order_id': item['order_id'], **order_totals(item['order_id'])},
                        'stock_qty': int(item['stock_qty'] or 0),
                        'bonus_points': client_bonus(item['client_id']),
                    }
                    cur.execute("DELETE FROM order_items WHERE order_item_id = %s", (item['order_item_id'],))
                    after = {
                        'qty': 0,
                        'order': {'order_id': item['order_id'], **order_totals(item['order_id'])},
                        'stock_qty': bouquet_stock(item['bouquet_id']),
                        'bonus_points': client_bonus(item['client_id']),
                    }
                    conn.rollback()
                    self.send_json({
                        'ok': True,
                        'trigger': 'trg_order_items_ad',
                        'title': 'Удаление позиции заказа',
                        'before': before,
                        'after': after,
                        'message': (
                            f"Из заказа #{item['order_id']} удалена позиция «{item['name']}» "
                            f"({item['qty']} шт.). Триггер вернул букет на склад "
                            f"({before['stock_qty']} → {after['stock_qty']}), пересчитал заказ "
                            f"({before['order']['total']:.2f} → {after['order']['total']:.2f} BYN) и списал бонусы "
                            f"({before['bonus_points']:.2f} → {after['bonus_points']:.2f}). Изменения отменены."
                        ),
                        'sql': f"DELETE FROM order_items WHERE order_item_id = {item['order_item_id']};\n-- затем ROLLBACK;",
                    })
                    return

                if trigger == 'order_status':
                    cur.execute(
                        """SELECT order_id, order_number, status FROM orders
                            WHERE status <> 'completed' ORDER BY order_id DESC LIMIT 1"""
                    )
                    order = cur.fetchone()
                    if not order:
                        conn.rollback()
                        self.send_json({'ok': False, 'error': 'Нет заказа для смены статуса'}, status=400)
                        return
                    next_status = {
                        'new': 'confirmed', 'confirmed': 'assembling', 'assembling': 'delivering',
                        'delivering': 'completed', 'cancelled': 'new',
                    }.get(order['status'], 'confirmed')
                    cur.execute("SELECT COUNT(*) AS cnt FROM order_status_history WHERE order_id = %s", (order['order_id'],))
                    history_before = int((cur.fetchone() or {}).get('cnt') or 0)
                    cur.execute("UPDATE orders SET status = %s WHERE order_id = %s", (next_status, order['order_id']))
                    cur.execute("SELECT COUNT(*) AS cnt FROM order_status_history WHERE order_id = %s", (order['order_id'],))
                    history_after = int((cur.fetchone() or {}).get('cnt') or 0)
                    cur.execute(
                        """SELECT old_status, new_status, changed_by, note, changed_at
                             FROM order_status_history WHERE order_id = %s
                            ORDER BY history_id DESC LIMIT 1""",
                        (order['order_id'],),
                    )
                    last_history = cur.fetchone()
                    conn.rollback()
                    self.send_json({
                        'ok': True,
                        'trigger': 'trg_orders_status_au',
                        'title': 'Смена статуса заказа',
                        'before': {'status': order['status'], 'history_rows': history_before},
                        'after': {'status': next_status, 'history_rows': history_after, 'last_history': last_history},
                        'message': (
                            f"Статус заказа {order['order_number']} изменён с «{order['status']}» на «{next_status}». "
                            f"Триггер автоматически добавил запись в историю ({history_before} → {history_after}). Изменения отменены."
                        ),
                        'sql': f"UPDATE orders SET status = '{next_status}' WHERE order_id = {order['order_id']};\n-- затем ROLLBACK;",
                    })
                    return

                if trigger == 'price_guard':
                    cur.execute(
                        "SELECT bouquet_id, name, price FROM bouquets ORDER BY bouquet_id ASC LIMIT 1"
                    )
                    bouquet = cur.fetchone()
                    if not bouquet:
                        conn.rollback()
                        self.send_json({'ok': False, 'error': 'Нет букета для проверки'}, status=400)
                        return
                    blocked = False
                    error_text = ''
                    try:
                        cur.execute("UPDATE bouquets SET price = 0 WHERE bouquet_id = %s", (bouquet['bouquet_id'],))
                        cur.execute("SELECT price FROM bouquets WHERE bouquet_id = %s", (bouquet['bouquet_id'],))
                        price_after = float((cur.fetchone() or {}).get('price') or 0)
                    except Exception as trigger_error:
                        blocked = True
                        raw_error = str(trigger_error)
                        quoted = re.search(r"\(\d+,\s*['\"](.+?)['\"]\)", raw_error, re.S)
                        error_text = quoted.group(1) if quoted else raw_error
                        price_after = float(bouquet.get('price') or 0)
                    conn.rollback()
                    self.send_json({
                        'ok': True,
                        'trigger': 'trg_bouquets_bu',
                        'title': 'Защита от нулевой цены',
                        'before': {'bouquet_id': bouquet['bouquet_id'], 'name': bouquet['name'], 'price': float(bouquet.get('price') or 0)},
                        'after': {'price': price_after, 'blocked': blocked},
                        'message': (
                            f"Попытка установить цену букета «{bouquet['name']}» в 0. "
                            + (f"Триггер запретил изменение: {error_text}. Изменения отменены." if blocked else 'Триггер не сработал.')
                        ),
                        'sql': f"UPDATE bouquets SET price = 0 WHERE bouquet_id = {bouquet['bouquet_id']};\n-- затем ROLLBACK;",
                    })
                    return

                conn.rollback()
                self.send_json({'ok': False, 'error': 'Неизвестный триггер'}, status=400)
            except Exception as e:
                try:
                    conn.rollback()
                except Exception:
                    pass
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            finally:
                try:
                    cur.close()
                except Exception:
                    pass
                try:
                    conn.close()
                except Exception:
                    pass
            return

        # 9. Демонстрация хранимых процедур (транзакция + откат)
        if path == '/api/admin/db-demo/procedure':
            user = self.require_auth(roles=('admin',))
            if not user:
                return
            procedure = (data.get('procedure') or 'sp_monthly_revenue').strip()
            conn = get_db()
            cur = conn.cursor()
            try:
                if DB_ENGINE == 'mysql':
                    conn.autocommit(False)

                if procedure == 'sp_add_order':
                    cur.execute(
                        "SELECT bouquet_id, name, price, stock_qty FROM bouquets WHERE is_active = 1 ORDER BY bouquet_id ASC LIMIT 1"
                    )
                    bouquet = cur.fetchone()
                    if not bouquet:
                        conn.rollback()
                        self.send_json({'ok': False, 'error': 'В каталоге нет букетов'}, status=400)
                        return
                    full_name = (data.get('full_name') or 'Клиент для проверки').strip()
                    phone = (data.get('phone') or '+375 29 777-00-11').strip()
                    address = (data.get('address') or 'Минск, ул. Проверочная, 1').strip()
                    size_code = normalize_size_code(data.get('size'))
                    qty = max(1, int(data.get('qty') or 1))
                    stock_before = int(bouquet.get('stock_qty') or 0)
                    if stock_before < qty:
                        conn.rollback()
                        self.send_json({
                            'ok': False,
                            'error': f"Недостаточно букетов «{bouquet['name']}» для процедуры: осталось {stock_before} шт.",
                        }, status=409)
                        return
                    if DB_ENGINE == 'mysql':
                        cur.execute(
                            "CALL sp_add_order(%s, %s, %s, 'courier', 'card', %s, %s, %s, %s)",
                            (full_name, phone, address, 'Проверка процедуры', bouquet['bouquet_id'], size_code, qty),
                        )
                        rows = cur.fetchall()
                    else:
                        cur.execute("SELECT client_id FROM clients WHERE phone = %s LIMIT 1", (phone,))
                        client_row = cur.fetchone()
                        if client_row:
                            client_id = client_row['client_id']
                        else:
                            cur.execute(
                                "INSERT INTO clients (full_name, phone, address) VALUES (%s, %s, %s)",
                                (full_name, phone, address),
                            )
                            client_id = cur.lastrowid
                        order_number = f"KC-{datetime.now().strftime('%Y-%m%d')}-{random.randint(100, 999)}"
                        cur.execute(
                            """INSERT INTO orders
                               (order_number, client_id, zone_id, recipient_name, recipient_phone,
                                delivery_method, delivery_address, delivery_date, delivery_slot,
                                card_text, payment_method, status, source)
                               VALUES (%s, %s, 1, %s, %s, 'courier', %s, %s, 'Ближайшее (2 часа)',
                                       %s, 'card', 'new', 'site')""",
                            (order_number, client_id, full_name, phone, address, date.today().isoformat(), 'Проверка процедуры'),
                        )
                        order_id = cur.lastrowid
                        cur.execute(
                            "SELECT fn_price_by_size(%s, %s) AS unit_price",
                            (bouquet['bouquet_id'], size_code),
                        )
                        price_row = cur.fetchone() or {}
                        unit_price = round(float(price_row.get('unit_price') or bouquet['price'] or 0), 2)
                        cur.execute(
                            """INSERT INTO order_items
                               (order_id, bouquet_id, size_code, bouquet_title, unit_price, qty, line_total)
                               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                            (order_id, bouquet['bouquet_id'], size_code, bouquet['name'], unit_price, qty, round(unit_price * qty, 2)),
                        )
                        cur.execute("SELECT * FROM v_order_details WHERE order_id = %s", (order_id,))
                        rows = cur.fetchall()
                        cur.execute("SELECT stock_qty FROM bouquets WHERE bouquet_id = %s", (bouquet['bouquet_id'],))
                        stock_after = int((cur.fetchone() or {}).get('stock_qty') or 0)
                    if DB_ENGINE == 'mysql':
                        cur.execute("SELECT stock_qty FROM bouquets WHERE bouquet_id = %s", (bouquet['bouquet_id'],))
                        stock_after = int((cur.fetchone() or {}).get('stock_qty') or 0)
                    conn.rollback()
                    self.send_json({
                        'ok': True,
                        'procedure': 'sp_add_order',
                        'title': 'Быстрое создание заказа',
                        'rows': rows,
                        'message': (
                            f'Процедура создала клиента, заказ и позицию, рассчитала цену функцией fn_price_by_size, '
                            f'а триггеры пересчитали итог и списали остаток ({stock_before} → {stock_after}). Изменения отменены.'
                        ),
                        'sql': (
                            f"CALL sp_add_order('{full_name}', '{phone}', '{address}', 'courier', 'card', "
                            f"'Проверка процедуры', {bouquet['bouquet_id']}, '{size_code}', {qty});\n-- затем ROLLBACK;"
                        ),
                    })
                    return

                if procedure == 'sp_monthly_revenue':
                    year = int(data.get('year') or date.today().year)
                    if DB_ENGINE == 'mysql':
                        cur.execute("CALL sp_monthly_revenue(%s)", (year,))
                        rows = cur.fetchall()
                    else:
                        cur.execute(
                            """SELECT strftime('%Y-%m', o.created_at) AS month_period,
                                      COUNT(o.order_id) AS total_orders,
                                      COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN o.total ELSE 0 END), 0) AS revenue_byn,
                                      COALESCE(ROUND(AVG(CASE WHEN o.status <> 'cancelled' THEN o.total END), 2), 0) AS avg_check_byn
                                 FROM orders o
                                WHERE strftime('%Y', o.created_at) = %s
                                GROUP BY strftime('%Y-%m', o.created_at)
                                ORDER BY month_period""",
                            (str(year),),
                        )
                        rows = cur.fetchall()
                    conn.rollback()
                    self.send_json({
                        'ok': True,
                        'procedure': 'sp_monthly_revenue',
                        'title': 'Выручка по месяцам',
                        'year': year,
                        'rows': rows,
                        'message': f'Процедура вернула выручку по месяцам за {year} год. Данные не изменялись.',
                        'sql': f'CALL sp_monthly_revenue({year});',
                    })
                    return

                if procedure == 'sp_client_orders':
                    phone = (data.get('phone') or '').strip()
                    if not phone:
                        cur.execute("SELECT phone FROM clients ORDER BY client_id ASC LIMIT 1")
                        phone = str((cur.fetchone() or {}).get('phone') or '')
                    if DB_ENGINE == 'mysql':
                        cur.execute("CALL sp_client_orders(%s)", (phone,))
                        rows = cur.fetchall()
                    else:
                        like = f"%{phone}%"
                        cur.execute(
                            """SELECT o.order_number, o.created_at, o.status, o.delivery_method, o.total,
                                      GROUP_CONCAT(oi.bouquet_title || ' (' || oi.size_code || ' ×' || oi.qty || ')', ', ') AS bouquets
                                 FROM orders o
                                 JOIN clients c ON c.client_id = o.client_id
                                 LEFT JOIN order_items oi ON oi.order_id = o.order_id
                                WHERE c.phone LIKE %s
                                GROUP BY o.order_id
                                ORDER BY o.created_at DESC""",
                            (like,),
                        )
                        rows = cur.fetchall()
                    conn.rollback()
                    self.send_json({
                        'ok': True,
                        'procedure': 'sp_client_orders',
                        'title': 'История заказов клиента',
                        'phone': phone,
                        'rows': rows,
                        'message': f'Процедура вернула историю заказов по телефону {phone}. Данные не изменялись.',
                        'sql': f"CALL sp_client_orders('{phone}');",
                    })
                    return

                conn.rollback()
                self.send_json({'ok': False, 'error': 'Неизвестная процедура'}, status=400)
            except Exception as e:
                try:
                    conn.rollback()
                except Exception:
                    pass
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            finally:
                try:
                    cur.close()
                except Exception:
                    pass
                try:
                    conn.close()
                except Exception:
                    pass
            return

        # 10. Демонстрация CRUD (INSERT / UPDATE / DELETE) с откатом
        if path == '/api/admin/db-demo/crud':
            user = self.require_auth(roles=('admin',))
            if not user:
                return
            action = (data.get('action') or 'insert').strip().lower()
            conn = get_db()
            cur = conn.cursor()
            try:
                if DB_ENGINE == 'mysql':
                    conn.autocommit(False)
                stamp = datetime.now().strftime('%H%M%S')
                demo_phone = f"+375 00 {random.randint(100, 999)}-{stamp[:2]}-{stamp[2:4]}"
                demo_name = f"Клиент для проверки {stamp}"

                if action == 'insert':
                    cur.execute(
                        "INSERT INTO clients (full_name, phone, city, notes) VALUES (%s, %s, %s, %s)",
                        (demo_name, demo_phone, 'Минск', 'Проверка добавления из панели'),
                    )
                    new_id = cur.lastrowid
                    cur.execute("SELECT * FROM clients WHERE client_id = %s", (new_id,))
                    row = cur.fetchone()
                    conn.rollback()
                    self.send_json({
                        'ok': True,
                        'action': 'insert',
                        'title': 'Добавление клиента',
                        'message': f'Добавлен клиент #{new_id}. Запись показана до отката транзакции.',
                        'row': row,
                        'sql': "INSERT INTO clients (full_name, phone, city, notes) VALUES ('...', '+375...', 'Минск', '...');",
                    })
                    return

                if action == 'update':
                    cur.execute(
                        "INSERT INTO clients (full_name, phone, city, notes) VALUES (%s, %s, %s, %s)",
                        (demo_name, demo_phone, 'Минск', 'До изменения'),
                    )
                    new_id = cur.lastrowid
                    cur.execute("SELECT * FROM clients WHERE client_id = %s", (new_id,))
                    before = cur.fetchone()
                    cur.execute(
                        "UPDATE clients SET city = %s, notes = %s WHERE client_id = %s",
                        ('Гомель', 'После изменения из панели', new_id),
                    )
                    cur.execute("SELECT * FROM clients WHERE client_id = %s", (new_id,))
                    after = cur.fetchone()
                    conn.rollback()
                    self.send_json({
                        'ok': True,
                        'action': 'update',
                        'title': 'Изменение клиента',
                        'message': f'Клиент #{new_id} обновлён: город и примечание изменены. Затем выполнен откат.',
                        'before': before,
                        'after': after,
                        'sql': "UPDATE clients SET city = 'Гомель', notes = '...' WHERE client_id = ...;",
                    })
                    return

                if action == 'delete':
                    cur.execute(
                        "INSERT INTO clients (full_name, phone, city, notes) VALUES (%s, %s, %s, %s)",
                        (demo_name, demo_phone, 'Минск', 'Будет удалён'),
                    )
                    new_id = cur.lastrowid
                    cur.execute("SELECT * FROM clients WHERE client_id = %s", (new_id,))
                    before = cur.fetchone()
                    cur.execute("DELETE FROM clients WHERE client_id = %s", (new_id,))
                    cur.execute("SELECT COUNT(*) AS cnt FROM clients WHERE client_id = %s", (new_id,))
                    left = int((cur.fetchone() or {}).get('cnt') or 0)
                    conn.rollback()
                    self.send_json({
                        'ok': True,
                        'action': 'delete',
                        'title': 'Удаление клиента',
                        'message': f'Клиент #{new_id} удалён (осталось строк: {left}). Затем выполнен откат.',
                        'row': before,
                        'sql': "DELETE FROM clients WHERE client_id = ...;",
                    })
                    return

                conn.rollback()
                self.send_json({'ok': False, 'error': 'Неизвестная операция'}, status=400)
            except Exception as e:
                try:
                    conn.rollback()
                except Exception:
                    pass
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            finally:
                try:
                    cur.close()
                except Exception:
                    pass
                try:
                    conn.close()
                except Exception:
                    pass
            return

        self.send_json({'ok': False, 'error': 'Неизвестный маршрут POST API'}, status=404)

    # -----------------------------------------------------------------
    # HTTP PATCH
    # -----------------------------------------------------------------
    def do_PATCH(self):
        parsed = urlparse(self.path)
        path = parsed.path
        data = self.read_json_body()

        # 1. Изменение количества позиции заказа: PATCH /api/admin/orders/<id>/items/<itemId>
        if path.startswith('/api/admin/orders/') and '/items/' in path:
            user = self.require_auth(roles=('admin', 'manager'))
            if not user:
                return
            parts = path.strip('/').split('/')
            order_id = int(parts[3])
            item_id = int(parts[5])
            qty = max(1, int(data.get('qty') or 1))
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("SELECT unit_price, qty, bouquet_id FROM order_items WHERE order_item_id = %s AND order_id = %s", (item_id, order_id))
                row = cur.fetchone()
                if not row:
                    cur.close()
                    conn.close()
                    self.send_json({'ok': False, 'error': 'Позиция не найдена'}, status=404)
                    return
                if qty > int(row['qty'] or 1):
                    extra = qty - int(row['qty'] or 1)
                    cur.execute(
                        """SELECT b.name, b.stock_qty, b.is_active
                             FROM bouquets b WHERE b.bouquet_id = %s""",
                        (row['bouquet_id'],),
                    )
                    b_row = cur.fetchone() or {}
                    available = int(b_row.get('stock_qty') or 0)
                    if int(b_row.get('is_active') or 0) != 1 or available < extra:
                        conn.rollback()
                        cur.close()
                        conn.close()
                        self.send_json({
                            'ok': False,
                            'error': f"Недостаточно букетов «{b_row.get('name') or 'Букет'}» на складе для увеличения количества: осталось {available} шт.",
                        }, status=409)
                        return
                line_total = round(float(row['unit_price']) * qty, 2)
                cur.execute(
                    "UPDATE order_items SET qty = %s, line_total = %s WHERE order_item_id = %s",
                    (qty, line_total, item_id),
                )
                log_admin_action(conn, user, 'update_order_item', 'order_items', item_id, f"Заказ #{order_id}: позиция #{item_id} qty={qty}")
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({'ok': True, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        # 2. Обновление заказа или смена его статуса: PATCH /api/admin/orders/<id>
        if path.startswith('/api/admin/orders/') and path.count('/') == 4:
            user = self.require_auth(roles=('admin', 'manager'))
            if not user:
                return
            order_id = int(path.rsplit('/', 1)[1])
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("SELECT * FROM orders WHERE order_id = %s", (order_id,))
                order = cur.fetchone()
                if not order:
                    cur.close()
                    conn.close()
                    self.send_json({'ok': False, 'error': 'Заказ не найден'}, status=404)
                    return

                if data.get('status') == 'done':
                    data['status'] = 'completed'
                if 'discount' in data and 'discount_amount' not in data:
                    data['discount_amount'] = float(data['discount'] or 0)
                if 'recipient_phone' in data and data['recipient_phone'] is not None:
                    normalized_recipient = normalize_by_phone(data['recipient_phone'])
                    if not normalized_recipient:
                        cur.close()
                        conn.close()
                        self.send_json({'ok': False, 'error': BY_PHONE_ERROR}, status=400)
                        return
                    data['recipient_phone'] = normalized_recipient

                fields = []
                params = []
                allowed_statuses = ('new', 'confirmed', 'assembling', 'delivering', 'completed', 'cancelled')
                allowed_payments = ('pending', 'paid', 'refunded')
                for col in (
                    'status', 'payment_status', 'delivery_date', 'delivery_slot',
                    'delivery_address', 'recipient_name', 'recipient_phone',
                    'card_text', 'discount_amount'
                ):
                    if col in data and data[col] is not None:
                        if col == 'status' and data[col] not in allowed_statuses:
                            continue
                        if col == 'payment_status' and data[col] not in allowed_payments:
                            continue
                        fields.append(f"{col} = %s")
                        params.append(data[col])

                if fields:
                    params.append(order_id)
                    cur.execute(f"UPDATE orders SET {', '.join(fields)} WHERE order_id = %s", params)

                if 'discount_amount' in data:
                    cur.execute(
                        """UPDATE orders
                              SET total = (CASE WHEN subtotal - discount_amount < 0
                                                THEN 0 ELSE subtotal - discount_amount END) + delivery_fee
                            WHERE order_id = %s""",
                        (order_id,),
                    )

                if 'status' in data and data['status'] != order['status']:
                    note = (data.get('note') or '').strip() or f"Статус изменён ({user['username']})"
                    if DB_ENGINE == 'mysql':
                        cur.execute(
                            """UPDATE order_status_history
                               SET changed_by = %s, note = %s
                               WHERE order_id = %s
                               ORDER BY history_id DESC LIMIT 1""",
                            (user['username'], note, order_id),
                        )
                    else:
                        cur.execute(
                            """UPDATE order_status_history
                               SET changed_by = %s, note = %s
                               WHERE history_id = (
                                 SELECT history_id FROM order_status_history WHERE order_id = %s ORDER BY history_id DESC LIMIT 1
                               )""",
                            (user['username'], note, order_id),
                        )

                log_admin_action(conn, user, 'update_order', 'orders', order_id, f"Обновлён заказ {order['order_number']}")
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({'ok': True, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        # 3. Обновление букета (цена, остаток, хит, активность): PATCH /api/admin/bouquets/<id>
        if path.startswith('/api/admin/bouquets/') and path.count('/') == 4:
            user = self.require_auth(roles=('admin', 'manager'))
            if not user:
                return
            bouquet_id = int(path.rsplit('/', 1)[1])
            try:
                conn = get_db()
                cur = conn.cursor()
                if data.get('category_code') and not data.get('category_id'):
                    cur.execute("SELECT category_id FROM categories WHERE slug = %s LIMIT 1", (data['category_code'],))
                    cr = cur.fetchone()
                    if cr:
                        data['category_id'] = cr['category_id']
                if data.get('flower_type_code') and not data.get('flower_type_id'):
                    cur.execute("SELECT flower_type_id FROM flower_types WHERE slug = %s LIMIT 1", (data['flower_type_code'],))
                    fr = cur.fetchone()
                    if fr:
                        data['flower_type_id'] = fr['flower_type_id']

                mapping = {
                    'name': 'name',
                    'slug': 'slug',
                    'code': 'slug',
                    'category_id': 'category_id',
                    'flower_type_id': 'flower_type_id',
                    'price': 'price',
                    'old_price': 'old_price',
                    'stems': 'stems',
                    'height': 'size_label',
                    'height_cm': 'size_label',
                    'size_label': 'size_label',
                    'vase_life': 'vase_life',
                    'mood': 'aroma',
                    'aroma': 'aroma',
                    'image': 'image_url',
                    'image_url': 'image_url',
                    'short_description': 'tagline',
                    'short_desc': 'tagline',
                    'tagline': 'tagline',
                    'description': 'description',
                    'care': 'care_text',
                    'care_text': 'care_text',
                    'stock': 'stock_qty',
                    'stock_qty': 'stock_qty',
                    'is_featured': 'featured',
                    'featured': 'featured',
                    'is_active': 'is_active',
                }
                fields = []
                params = []
                seen_cols = set()
                for k, col in mapping.items():
                    if k in data and col not in seen_cols:
                        seen_cols.add(col)
                        val = data[k]
                        if col in ('featured', 'is_active'):
                            val = 1 if val else 0
                        fields.append(f"{col} = %s")
                        params.append(val)

                if fields:
                    params.append(bouquet_id)
                    cur.execute(f"UPDATE bouquets SET {', '.join(fields)} WHERE bouquet_id = %s", params)

                if 'palette' in data:
                    _replace_bouquet_palette(cur, bouquet_id, data.get('palette'))
                component_key = next(
                    (key for key in ('composition', 'components', 'composition_json') if key in data),
                    None,
                )
                if component_key is not None:
                    _replace_bouquet_components(cur, bouquet_id, data[component_key])
                occasion_key = next(
                    (key for key in ('occasions', 'occasion_codes') if key in data),
                    None,
                )
                if occasion_key is not None:
                    cur.execute("SELECT category_id FROM bouquets WHERE bouquet_id = %s", (bouquet_id,))
                    bouquet_row = cur.fetchone()
                    if bouquet_row:
                        _replace_bouquet_occasions(
                            cur,
                            bouquet_id,
                            bouquet_row['category_id'],
                            data[occasion_key],
                        )
                log_admin_action(conn, user, 'update_bouquet', 'bouquets', bouquet_id, f"Обновлён букет #{bouquet_id}")
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({'ok': True, 'sync': get_sync_state()})
            except Exception as e:
                try:
                    conn.rollback()
                    conn.close()
                except Exception:
                    pass
                message = describe_db_error(e)
                friendly = message.startswith('Цена букета') or message.startswith('Остаток') or message.startswith('Букет с таким')
                self.send_json({'ok': False, 'error': message}, status=400 if friendly else 500)
            return

        # 4. Обновление клиента: PATCH /api/admin/clients/<id>
        if path.startswith('/api/admin/clients/') and path.count('/') == 4:
            user = self.require_auth(roles=('admin', 'manager'))
            if not user:
                return
            client_id = int(path.rsplit('/', 1)[1])
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("SELECT * FROM clients WHERE client_id = %s", (client_id,))
                existing = cur.fetchone()
                if not existing:
                    cur.close()
                    conn.close()
                    self.send_json({'ok': False, 'error': 'Клиент не найден'}, status=404)
                    return
                new_phone = existing['phone']
                if 'phone' in data and str(data.get('phone') or '').strip():
                    new_phone = normalize_by_phone(data.get('phone'))
                    if not new_phone:
                        cur.close()
                        conn.close()
                        self.send_json({'ok': False, 'error': BY_PHONE_ERROR}, status=400)
                        return
                cur.execute(
                    """UPDATE clients
                       SET full_name=%s, phone=%s, email=%s, city=%s, address=%s,
                           discount_pct=%s, bonus_points=%s, notes=%s
                       WHERE client_id=%s""",
                    (
                        (data.get('full_name') or existing['full_name']).strip(),
                        new_phone,
                        (data.get('email') if 'email' in data else existing.get('email')),
                        (data.get('city') or existing.get('city') or 'Минск').strip(),
                        (data.get('address') if 'address' in data else existing.get('address')),
                        int(float(data.get('discount_pct') if data.get('discount_pct') is not None else (existing.get('discount_pct') or 0))),
                        float(data.get('bonus_points') if data.get('bonus_points') is not None else (existing.get('bonus_points') or 0)),
                        (data.get('notes') if 'notes' in data else existing.get('notes')),
                        client_id,
                    ),
                )
                log_admin_action(conn, user, 'update_client', 'clients', client_id, f"Обновлён клиент #{client_id}")
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({'ok': True, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        # 5. Модерация отзыва: PATCH /api/admin/reviews/<id>
        if path.startswith('/api/admin/reviews/') and path.count('/') == 4:
            user = self.require_auth(roles=('admin', 'manager'))
            if not user:
                return
            review_id = int(path.rsplit('/', 1)[1])
            is_pub = 1 if data.get('is_published') else 0
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("UPDATE reviews SET is_published = %s WHERE review_id = %s", (is_pub, review_id))
                log_admin_action(conn, user, 'moderate_review', 'reviews', review_id, f"Отзыв #{review_id}: is_published={is_pub}")
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({'ok': True, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        # 6. Сохранение настроек магазина: PATCH /api/admin/settings (только admin)
        if path == '/api/admin/settings':
            user = self.require_auth(roles=('admin',))
            if not user:
                return
            items = data.get('settings') if isinstance(data.get('settings'), dict) else data
            key_aliases = {
                'delivery_price': 'default_delivery_fee',
                'delivery_free_from': 'free_delivery_from',
                'bonus_percent': 'bonus_cashback_pct',
            }
            try:
                conn = get_db()
                cur = conn.cursor()
                for k, v in (items or {}).items():
                    cur.execute("SELECT setting_key FROM settings WHERE setting_key = %s", (k,))
                    if cur.fetchone():
                        cur.execute("UPDATE settings SET setting_value = %s WHERE setting_key = %s", (str(v), k))
                    else:
                        cur.execute(
                            "INSERT INTO settings (setting_key, setting_value, description) VALUES (%s, %s, %s)",
                            (k, str(v), f"Настройка {k}"),
                        )
                    if k in key_aliases:
                        cur.execute("UPDATE settings SET setting_value = %s WHERE setting_key = %s", (str(v), key_aliases[k]))
                log_admin_action(conn, user, 'update_settings', 'settings', 'all', 'Обновлены настройки магазина')
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({'ok': True, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        self.send_json({'ok': False, 'error': 'Неизвестный маршрут PATCH API'}, status=404)

    # -----------------------------------------------------------------
    # HTTP DELETE
    # -----------------------------------------------------------------
    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path

        # 1. Удаление позиции из заказа: DELETE /api/admin/orders/<id>/items/<itemId>
        if path.startswith('/api/admin/orders/') and '/items/' in path:
            user = self.require_auth(roles=('admin', 'manager'))
            if not user:
                return
            parts = path.strip('/').split('/')
            order_id = int(parts[3])
            item_id = int(parts[5])
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("DELETE FROM order_items WHERE order_item_id = %s AND order_id = %s", (item_id, order_id))
                log_admin_action(conn, user, 'delete_order_item', 'order_items', item_id, f"Удалена позиция #{item_id} из заказа #{order_id}")
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({'ok': True, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        # 2. Удаление букета: DELETE /api/admin/bouquets/<id> (только admin)
        if path.startswith('/api/admin/bouquets/') and path.count('/') == 4:
            user = self.require_auth(roles=('admin',))
            if not user:
                return
            bouquet_id = int(path.rsplit('/', 1)[1])
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("SELECT name FROM bouquets WHERE bouquet_id = %s", (bouquet_id,))
                row = cur.fetchone()
                try:
                    cur.execute("DELETE FROM bouquets WHERE bouquet_id = %s", (bouquet_id,))
                    msg = f"Удалён букет «{(row or {}).get('name')}»"
                except Exception:
                    cur.execute("UPDATE bouquets SET is_active = 0 WHERE bouquet_id = %s", (bouquet_id,))
                    msg = f"Букет «{(row or {}).get('name')}» скрыт в архив (используется в заказах)"
                log_admin_action(conn, user, 'delete_bouquet', 'bouquets', bouquet_id, msg)
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({'ok': True, 'message': msg, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        # 3. Удаление отзыва: DELETE /api/admin/reviews/<id> (только admin)
        if path.startswith('/api/admin/reviews/') and path.count('/') == 4:
            user = self.require_auth(roles=('admin',))
            if not user:
                return
            review_id = int(path.rsplit('/', 1)[1])
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("DELETE FROM reviews WHERE review_id = %s", (review_id,))
                log_admin_action(conn, user, 'delete_review', 'reviews', review_id, f"Удалён отзыв #{review_id}")
                cur.close()
                conn.commit()
                conn.close()
                self.send_json({'ok': True, 'sync': get_sync_state()})
            except Exception as e:
                self.send_json({'ok': False, 'error': str(e)}, status=500)
            return

        self.send_json({'ok': False, 'error': 'Неизвестный маршрут DELETE API'}, status=404)


class PublicSiteHandler(BaseAppHandler):
    is_admin_app = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT_DIR, **kwargs)


class AdminAppHandler(BaseAppHandler):
    is_admin_app = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ADMIN_DIR, **kwargs)

    def translate_path(self, path):
        parsed = urlparse(path).path
        if parsed.startswith('/assets/'):
            return os.path.join(ROOT_DIR, parsed.lstrip('/').replace('/', os.sep))
        return super().translate_path(path)


class UnifiedCloudHandler(PublicSiteHandler):
    """Режим единого порта для облачного хостинга: сайт в /, панель в /admin/."""

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == '/admin':
            location = '/admin/'
            if parsed.query:
                location += '?' + parsed.query
            self.send_response(301)
            self.send_header('Location', location)
            self.end_headers()
            return
        return super().do_GET()

    def translate_path(self, path):
        parsed = urlparse(path).path
        if parsed == '/admin' or parsed.startswith('/admin/'):
            rel = parsed[len('/admin'):].lstrip('/')
            admin_root = os.path.normpath(ADMIN_DIR)
            if not rel:
                return os.path.join(admin_root, 'index.html')
            target = os.path.normpath(os.path.join(admin_root, rel.replace('/', os.sep)))
            if target != admin_root and not target.startswith(admin_root + os.sep):
                return os.path.join(admin_root, 'index.html')
            if os.path.isdir(target):
                target = os.path.join(target, 'index.html')
            return target
        return super().translate_path(path)


def run():
    mimetypes.add_type('application/javascript', '.js')
    mimetypes.add_type('text/css', '.css')
    mimetypes.add_type('image/svg+xml', '.svg')
    mimetypes.add_type('font/woff2', '.woff2')

    init_database(force_refresh='--force-refresh' in sys.argv)
    if '--init-only' in sys.argv:
        return

    if SINGLE_PORT_MODE:
        cloud_server = ThreadingHTTPServer((SERVER_HOST, SITE_PORT), UnifiedCloudHandler)
        t_cloud = threading.Thread(target=cloud_server.serve_forever, daemon=True)
        t_cloud.start()
        print('=' * 78)
        print('КУЛЬТ ЦВЕТОВ — СЕРВЕР И БАЗА ДАННЫХ ЗАПУЩЕНЫ (ОБЛАЧНЫЙ РЕЖИМ)')
        print(f'Движок БД          : {DB_ENGINE.upper()} (база: {DB_CONFIG["database"]})')
        print(f'Порт               : {SERVER_HOST}:{SITE_PORT}')
        print(f'Публичный сайт     : /')
        print(f'Панель управления  : /admin/')
        print('Аккаунт Админа     : admin / admin123')
        print('Аккаунт Менеджера  : manager / manager123')
        print('=' * 78)
        sys.stdout.flush()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print('\nОстановка сервера...')
            cloud_server.shutdown()
        return

    site_server = ThreadingHTTPServer((SERVER_HOST, SITE_PORT), PublicSiteHandler)
    admin_server = ThreadingHTTPServer((SERVER_HOST, ADMIN_PORT), AdminAppHandler)

    t_site = threading.Thread(target=site_server.serve_forever, daemon=True)
    t_admin = threading.Thread(target=admin_server.serve_forever, daemon=True)
    t_site.start()
    t_admin.start()

    site_url = f'http://127.0.0.1:{SITE_PORT}/'
    admin_url = f'http://127.0.0.1:{ADMIN_PORT}/'
    print('=' * 78)
    print('КУЛЬТ ЦВЕТОВ — СЕРВЕР И БАЗА ДАННЫХ ЗАПУЩЕНЫ')
    print(f'Движок БД          : {DB_ENGINE.upper()} (база: {DB_CONFIG["database"]})')
    print(f'Публичный сайт     : {site_url}')
    print(f'Панель управления  : {admin_url}')
    print('Аккаунт Админа     : admin / admin123')
    print('Аккаунт Менеджера  : manager / manager123')
    print('=' * 78)
    sys.stdout.flush()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print('\nОстановка серверов...')
        site_server.shutdown()
        admin_server.shutdown()


if __name__ == '__main__':
    run()
