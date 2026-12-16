"""Safe, in-place migration helpers for normalized bouquet data."""

import json
import re
import sqlite3
from pathlib import Path


LEGACY_BOUQUET_COLUMNS = {"palette", "composition_json", "occasions_csv"}
NORMALIZED_TABLES = {
    "palette_colors",
    "bouquet_palette",
    "bouquet_components",
    "bouquet_occasions",
}

SQLITE_NORMALIZED_DDL = """
CREATE TABLE IF NOT EXISTS palette_colors (
    color_id INTEGER PRIMARY KEY AUTOINCREMENT,
    color_name TEXT NOT NULL COLLATE BINARY UNIQUE,
    color_hex TEXT NOT NULL DEFAULT '#e9b7b6'
        CHECK (length(color_hex) = 7 AND substr(color_hex, 1, 1) = '#')
);
CREATE TABLE IF NOT EXISTS bouquet_palette (
    bouquet_id INTEGER NOT NULL,
    palette_order INTEGER NOT NULL DEFAULT 1 CHECK (palette_order > 0),
    color_id INTEGER NOT NULL,
    PRIMARY KEY (bouquet_id, palette_order),
    UNIQUE (bouquet_id, color_id),
    FOREIGN KEY (bouquet_id) REFERENCES bouquets(bouquet_id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (color_id) REFERENCES palette_colors(color_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
);
CREATE TABLE IF NOT EXISTS bouquet_components (
    component_id INTEGER PRIMARY KEY AUTOINCREMENT,
    bouquet_id INTEGER NOT NULL,
    component_order INTEGER NOT NULL CHECK (component_order > 0),
    component_name TEXT NOT NULL CHECK (length(component_name) > 0),
    quantity_text TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    UNIQUE (bouquet_id, component_order),
    FOREIGN KEY (bouquet_id) REFERENCES bouquets(bouquet_id)
        ON DELETE CASCADE ON UPDATE CASCADE
);
CREATE TABLE IF NOT EXISTS bouquet_occasions (
    bouquet_id INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    PRIMARY KEY (bouquet_id, category_id),
    FOREIGN KEY (bouquet_id) REFERENCES bouquets(bouquet_id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (category_id) REFERENCES categories(category_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
);
"""

SQLITE_CATALOG_VIEW = """
CREATE VIEW v_catalog AS
SELECT
    b.bouquet_id, b.slug, b.name, b.tagline, b.category_id,
    c.slug AS category_slug, c.name AS category_name,
    b.flower_type_id, ft.slug AS flower_type_slug,
    ft.name AS flower_type_name, ft.season AS flower_season,
    b.price, b.old_price, b.stems, b.size_label, b.vase_life,
    COALESCE((
        SELECT GROUP_CONCAT(color_name, ', ')
        FROM (
            SELECT pc.color_name
            FROM bouquet_palette bp
            JOIN palette_colors pc ON pc.color_id = bp.color_id
            WHERE bp.bouquet_id = b.bouquet_id
            ORDER BY bp.palette_order
        )
    ), '') AS palette,
    COALESCE((
        SELECT json_group_array(color_hex)
        FROM (
            SELECT pc.color_hex
            FROM bouquet_palette bp
            JOIN palette_colors pc ON pc.color_id = bp.color_id
            WHERE bp.bouquet_id = b.bouquet_id
            ORDER BY bp.palette_order
        )
    ), '[]') AS palette_hex_json,
    b.aroma, b.badge, b.featured, b.popularity, b.stock_qty,
    b.image_url, b.image_alt, b.description,
    COALESCE((
        SELECT '[' || GROUP_CONCAT(
            json_object(
                'name', component_name,
                'count', quantity_text,
                'note', note
            ),
            ','
        ) || ']'
        FROM (
            SELECT bc.component_name, bc.quantity_text, bc.note
            FROM bouquet_components bc
            WHERE bc.bouquet_id = b.bouquet_id
            ORDER BY bc.component_order
        )
    ), '[]') AS composition_json,
    b.care_text,
    c.slug || COALESCE((
        SELECT ',' || GROUP_CONCAT(slug, ',')
        FROM (
            SELECT c2.slug
            FROM bouquet_occasions bo
            JOIN categories c2 ON c2.category_id = bo.category_id
            WHERE bo.bouquet_id = b.bouquet_id
              AND bo.category_id <> b.category_id
            ORDER BY c2.sort_order, c2.category_id
        )
    ), '') AS occasions_csv,
    b.is_active,
    COALESCE(ROUND(AVG(r.rating), 2), 5.00) AS avg_rating,
    COUNT(DISTINCT r.review_id) AS reviews_count,
    COALESCE((
        SELECT SUM(oi.qty)
        FROM order_items oi
        WHERE oi.bouquet_id = b.bouquet_id
    ), 0) AS times_ordered
FROM bouquets b
JOIN categories c ON c.category_id = b.category_id
JOIN flower_types ft ON ft.flower_type_id = b.flower_type_id
LEFT JOIN reviews r ON r.bouquet_id = b.bouquet_id AND r.is_published = 1
GROUP BY b.bouquet_id;
"""


MYSQL_NORMALIZED_TABLES = (
    "palette_colors",
    "bouquet_palette",
    "bouquet_components",
    "bouquet_occasions",
)


def _read_color_seed(sql_path):
    sql_text = Path(sql_path).read_text(encoding="utf-8")
    match = re.search(
        r"INSERT\s+INTO\s+`?palette_colors`?\s*\([^)]*\)\s*VALUES\b.*?;",
        sql_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not match:
        raise RuntimeError("Normalized SQL does not contain the palette color seed.")

    temp = sqlite3.connect(":memory:")
    try:
        temp.execute(
            "CREATE TABLE palette_colors ("
            "color_id INTEGER PRIMARY KEY, color_name TEXT, color_hex TEXT)"
        )
        temp.executescript(match.group(0))
        rows = temp.execute(
            "SELECT color_id, color_name, color_hex FROM palette_colors "
            "ORDER BY color_id"
        ).fetchall()
    finally:
        temp.close()

    if len(rows) < 10 or any(
        not re.fullmatch(r"#[0-9A-Fa-f]{6}", row[2] or "") for row in rows
    ):
        raise RuntimeError("Palette color seed is incomplete or contains an invalid hex value.")
    return rows


def _color_id_map(rows):
    return {name: color_id for color_id, name, _ in rows}


def _ensure_sqlite_color(conn, color_name, color_ids):
    color_id = color_ids.get(color_name)
    if color_id is not None:
        return color_id
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color_name):
        raise RuntimeError(f"Unknown legacy palette label: {color_name!r}")
    conn.execute(
        "INSERT OR IGNORE INTO palette_colors (color_name, color_hex) VALUES (?, ?)",
        (color_name, color_name.lower()),
    )
    row = conn.execute(
        "SELECT color_id FROM palette_colors WHERE color_name = ?",
        (color_name,),
    ).fetchone()
    color_ids[color_name] = row[0]
    return row[0]


def migrate_sqlite_connection(conn, sql_path):
    """Normalize an existing SQLite connection without rebuilding its database."""
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(bouquets)")
    } if "bouquets" in tables else set()
    missing_tables = NORMALIZED_TABLES - tables
    legacy_columns = LEGACY_BOUQUET_COLUMNS & columns

    if not legacy_columns and not missing_tables:
        conn.execute("DROP VIEW IF EXISTS v_catalog")
        conn.executescript(SQLITE_CATALOG_VIEW)
        conn.commit()
        return False
    if "bouquets" not in tables or "categories" not in tables:
        raise RuntimeError("Cannot normalize a database without bouquets and categories.")
    if not legacy_columns:
        raise RuntimeError(
            f"Normalized tables are missing but legacy bouquet fields are absent: {missing_tables}"
        )

    color_rows = _read_color_seed(sql_path)
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("DROP VIEW IF EXISTS v_catalog")
    conn.executescript(SQLITE_NORMALIZED_DDL)
    conn.executemany(
        "INSERT OR IGNORE INTO palette_colors (color_id, color_name, color_hex) "
        "VALUES (?, ?, ?)",
        color_rows,
    )
    color_ids = _color_id_map(
        conn.execute("SELECT color_id, color_name, color_hex FROM palette_colors").fetchall()
    )
    category_ids = {
        slug: category_id
        for category_id, slug in conn.execute(
            "SELECT category_id, slug FROM categories"
        ).fetchall()
    }

    selected_columns = ["bouquet_id", "category_id", *sorted(legacy_columns)]
    bouquet_rows = conn.execute(
        f"SELECT {', '.join(selected_columns)} FROM bouquets"
    ).fetchall()
    for row in bouquet_rows:
        bouquet = dict(zip(selected_columns, row))
        bouquet_id = bouquet["bouquet_id"]
        primary_category_id = bouquet["category_id"]
        palette = bouquet.get("palette", "")
        composition_json = bouquet.get("composition_json", "[]")
        occasions_csv = bouquet.get("occasions_csv", "")
        for order, raw_name in enumerate(str(palette or "").split(","), start=1):
            color_name = raw_name.strip()
            if not color_name:
                continue
            color_id = _ensure_sqlite_color(conn, color_name, color_ids)
            conn.execute(
                "INSERT OR IGNORE INTO bouquet_palette "
                "(bouquet_id, palette_order, color_id) VALUES (?, ?, ?)",
                (bouquet_id, order, color_id),
            )

        try:
            components = json.loads(composition_json or "[]")
        except (TypeError, ValueError) as exc:
            raise RuntimeError(
                f"Invalid composition JSON for bouquet {bouquet_id}"
            ) from exc
        if not isinstance(components, list):
            raise RuntimeError(f"Composition for bouquet {bouquet_id} is not a list.")
        for order, component in enumerate(components, start=1):
            if isinstance(component, dict):
                name = component.get("name") or component.get("kind") or "Состав букета"
                quantity = component.get(
                    "count",
                    component.get("quantity_text", component.get("qty", "")),
                )
                note = component.get("note") or ""
            else:
                name, quantity, note = str(component), "", ""
            conn.execute(
                "INSERT OR IGNORE INTO bouquet_components "
                "(bouquet_id, component_order, component_name, quantity_text, note) "
                "VALUES (?, ?, ?, ?, ?)",
                (bouquet_id, order, str(name), str(quantity or ""), str(note)),
            )

        seen_categories = {primary_category_id}
        for raw_slug in str(occasions_csv or "").split(","):
            slug = raw_slug.strip()
            if not slug:
                continue
            category_id = category_ids.get(slug)
            if category_id is None:
                raise RuntimeError(
                    f"Unknown occasion category {slug!r} for bouquet {bouquet_id}"
                )
            if category_id in seen_categories:
                continue
            seen_categories.add(category_id)
            conn.execute(
                "INSERT OR IGNORE INTO bouquet_occasions (bouquet_id, category_id) "
                "VALUES (?, ?)",
                (bouquet_id, category_id),
            )

    for column in sorted(legacy_columns):
        conn.execute(f"ALTER TABLE bouquets DROP COLUMN {column}")
    conn.executescript(SQLITE_CATALOG_VIEW)
    conn.commit()
    conn.execute("PRAGMA foreign_keys = ON")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise RuntimeError(f"SQLite normalization produced foreign-key violations: {violations[:10]}")
    return True


def _mysql_table_ddl(sql_text, table_name):
    match = re.search(
        rf"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?`?{re.escape(table_name)}`?\s*"
        rf"\(.*?\)\s*ENGINE=InnoDB[^;]*;",
        sql_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not match:
        raise RuntimeError(f"Normalized SQL has no DDL for {table_name}.")
    return match.group(0)


def _mysql_catalog_view(sql_text):
    match = re.search(
        r"CREATE\s+(?:OR\s+REPLACE\s+)?VIEW\s+`?v_catalog`?\s+AS\b.*?;",
        sql_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not match:
        raise RuntimeError("Normalized SQL has no v_catalog definition.")
    statement = match.group(0)
    if not re.match(r"CREATE\s+OR\s+REPLACE\s+VIEW", statement, re.IGNORECASE):
        statement = re.sub(
            r"^CREATE\s+VIEW",
            "CREATE OR REPLACE VIEW",
            statement,
            count=1,
            flags=re.IGNORECASE,
        )
    return statement


def migrate_mysql_connection(conn, sql_path):
    """Normalize an existing MySQL database while retaining all bouquet data."""
    sql_text = Path(sql_path).read_text(encoding="utf-8")
    color_rows = _read_color_seed(sql_path)
    view_sql = _mysql_catalog_view(sql_text)
    cursor = conn.cursor()
    try:
        cursor.execute("SHOW TABLES LIKE 'bouquets'")
        if not cursor.fetchone():
            raise RuntimeError("Existing MySQL database has no bouquets table.")
        cursor.execute("SHOW COLUMNS FROM bouquets")
        column_rows = cursor.fetchall()
        columns = {
            row["Field"] if isinstance(row, dict) else row[0]
            for row in column_rows
        }
        cursor.execute("SHOW TABLES")
        table_rows = cursor.fetchall()
        table_names = {
            next(iter(row.values())) if isinstance(row, dict) else row[0]
            for row in table_rows
        }
        legacy_columns = LEGACY_BOUQUET_COLUMNS & columns
        missing_tables = NORMALIZED_TABLES - table_names

        if not legacy_columns and not missing_tables:
            cursor.execute(view_sql)
            return False
        if not legacy_columns:
            raise RuntimeError(
                f"MySQL normalized tables are missing but legacy fields are absent: {missing_tables}"
            )

        for table_name in MYSQL_NORMALIZED_TABLES:
            cursor.execute(_mysql_table_ddl(sql_text, table_name))
        cursor.executemany(
            "INSERT IGNORE INTO palette_colors (color_id, color_name, color_hex) "
            "VALUES (%s, %s, %s)",
            color_rows,
        )
        cursor.execute("SELECT color_id, color_name FROM palette_colors")
        color_ids = {row["color_name"]: row["color_id"] for row in cursor.fetchall()}
        cursor.execute("SELECT category_id, slug FROM categories")
        category_ids = {row["slug"]: row["category_id"] for row in cursor.fetchall()}

        selected = ["bouquet_id", "category_id"]
        selected.extend(sorted(legacy_columns))
        cursor.execute(f"SELECT {', '.join(selected)} FROM bouquets")
        for row in cursor.fetchall():
            bouquet_id = row["bouquet_id"]
            primary_category_id = row["category_id"]
            for order, raw_name in enumerate(str(row.get("palette") or "").split(","), start=1):
                color_name = raw_name.strip()
                if not color_name:
                    continue
                color_id = color_ids.get(color_name)
                if color_id is None:
                    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color_name):
                        raise RuntimeError(f"Unknown legacy palette label: {color_name!r}")
                    cursor.execute(
                        "INSERT IGNORE INTO palette_colors (color_name, color_hex) VALUES (%s, %s)",
                        (color_name, color_name.lower()),
                    )
                    cursor.execute(
                        "SELECT color_id FROM palette_colors WHERE color_name = %s",
                        (color_name,),
                    )
                    color_id = cursor.fetchone()["color_id"]
                    color_ids[color_name] = color_id
                cursor.execute(
                    "INSERT IGNORE INTO bouquet_palette "
                    "(bouquet_id, palette_order, color_id) VALUES (%s, %s, %s)",
                    (bouquet_id, order, color_id),
                )

            raw_composition = row.get("composition_json") or "[]"
            try:
                components = json.loads(raw_composition)
            except (TypeError, ValueError) as exc:
                raise RuntimeError(
                    f"Invalid composition JSON for bouquet {bouquet_id}"
                ) from exc
            if not isinstance(components, list):
                raise RuntimeError(f"Composition for bouquet {bouquet_id} is not a list.")
            for order, component in enumerate(components, start=1):
                if isinstance(component, dict):
                    name = component.get("name") or component.get("kind") or "Состав букета"
                    quantity = component.get(
                        "count",
                        component.get("quantity_text", component.get("qty", "")),
                    )
                    note = component.get("note") or ""
                else:
                    name, quantity, note = str(component), "", ""
                cursor.execute(
                    "INSERT IGNORE INTO bouquet_components "
                    "(bouquet_id, component_order, component_name, quantity_text, note) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (bouquet_id, order, str(name), str(quantity or ""), str(note)),
                )

            seen_categories = {primary_category_id}
            for raw_slug in str(row.get("occasions_csv") or "").split(","):
                slug = raw_slug.strip()
                if not slug:
                    continue
                category_id = category_ids.get(slug)
                if category_id is None:
                    raise RuntimeError(
                        f"Unknown occasion category {slug!r} for bouquet {bouquet_id}"
                    )
                if category_id in seen_categories:
                    continue
                seen_categories.add(category_id)
                cursor.execute(
                    "INSERT IGNORE INTO bouquet_occasions (bouquet_id, category_id) "
                    "VALUES (%s, %s)",
                    (bouquet_id, category_id),
                )

        cursor.execute("DROP VIEW IF EXISTS v_catalog")
        if legacy_columns:
            drops = ", ".join(f"DROP COLUMN `{column}`" for column in sorted(legacy_columns))
            cursor.execute(f"ALTER TABLE bouquets {drops}")
        cursor.execute(view_sql)
        return True
    finally:
        cursor.close()
