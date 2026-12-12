import sqlite3
from pathlib import Path

# =========================================
# Database Configuration
# =========================================

BASE_DIR = Path(__file__).resolve().parent
DATABASE_DIR = BASE_DIR / "database"
DATABASE_PATH = DATABASE_DIR / "expenses.db"


def get_connection():
    """Create a connection to the SQLite database."""
    DATABASE_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# =========================================
# Database Initialization and Migration
# =========================================

def initialize_database():
    """Create tables and safely migrate the single-user database."""
    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL CHECK (type IN ('income', 'expense')),
                amount REAL NOT NULL CHECK (amount > 0),
                category TEXT NOT NULL,
                description TEXT DEFAULT '',
                transaction_date TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                month TEXT NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL CHECK (amount > 0),
                UNIQUE (month, category)
            )
        """)

        # Add user_id to older transaction tables without deleting records.
        transaction_columns = {
            row["name"] for row in cursor.execute(
                "PRAGMA table_info(transactions)"
            ).fetchall()
        }
        if "user_id" not in transaction_columns:
            cursor.execute("ALTER TABLE transactions ADD COLUMN user_id INTEGER REFERENCES users(id)")

        # Rebuild budgets because the old UNIQUE(month, category) constraint
        # must become UNIQUE(user_id, month, category) for multi-user accounts.
        budget_columns = {
            row["name"] for row in cursor.execute(
                "PRAGMA table_info(budgets)"
            ).fetchall()
        }
        if "user_id" not in budget_columns:
            cursor.execute("ALTER TABLE budgets RENAME TO budgets_legacy_migration")
            cursor.execute("""
                CREATE TABLE budgets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER REFERENCES users(id),
                    month TEXT NOT NULL,
                    category TEXT NOT NULL,
                    amount REAL NOT NULL CHECK (amount > 0),
                    UNIQUE (user_id, month, category)
                )
            """)
            cursor.execute("""
                INSERT INTO budgets (id, month, category, amount)
                SELECT id, month, category, amount
                FROM budgets_legacy_migration
            """)
            cursor.execute("DROP TABLE budgets_legacy_migration")

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_transaction_date
            ON transactions(transaction_date)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_transaction_category
            ON transactions(category)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_transactions_user_date
            ON transactions(user_id, transaction_date)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_budgets_user_month
            ON budgets(user_id, month)
        """)

        conn.commit()
        print("Database initialized and multi-user schema is ready.")

    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def create_user(username, email, password_hash):
    """Create a user and assign legacy unowned records to the first account."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO users (username, email, password_hash)
            VALUES (?, ?, ?)
        """, (username.strip(), email.strip().lower(), password_hash))
        user_id = cursor.lastrowid

        # The first registered account becomes the owner of existing records
        # from the original single-user database. Later users receive none.
        cursor.execute("SELECT COUNT(*) FROM users")
        user_count = cursor.fetchone()[0]
        if user_count == 1:
            cursor.execute(
                "UPDATE transactions SET user_id = ? WHERE user_id IS NULL",
                (user_id,)
            )
            cursor.execute(
                "UPDATE budgets SET user_id = ? WHERE user_id IS NULL",
                (user_id,)
            )

        conn.commit()
        return user_id
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_user_by_username(username):
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ? COLLATE NOCASE",
            (username.strip(),)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_user_by_email(email):
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE email = ? COLLATE NOCASE",
            (email.strip().lower(),)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_user_by_id(user_id):
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, username, email, created_at FROM users WHERE id = ?",
            (user_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


# =========================================
# Transactions
# =========================================

def get_transactions(user_id, search="", transaction_type="", category="", sort="newest", date_from="", date_to=""):
    conn = get_connection()
    try:
        query = "SELECT * FROM transactions WHERE user_id = ?"
        params = [user_id]

        if search:
            query += " AND (description LIKE ? OR category LIKE ?)"
            keyword = f"%{search}%"
            params.extend([keyword, keyword])

        if transaction_type in ("income", "expense"):
            query += " AND type = ?"
            params.append(transaction_type)

        if category:
            query += " AND category = ?"
            params.append(category)

        # Date filters are inclusive. Dates use the ISO YYYY-MM-DD format.
        if date_from:
            query += " AND transaction_date >= ?"
            params.append(date_from)

        if date_to:
            query += " AND transaction_date <= ?"
            params.append(date_to)

        sort_options = {
            "newest": "transaction_date DESC, id DESC",
            "oldest": "transaction_date ASC, id ASC",
            "highest": "amount DESC, id DESC",
            "lowest": "amount ASC, id ASC"
        }
        query += " ORDER BY " + sort_options.get(sort, "transaction_date DESC, id DESC")
        rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_transaction(user_id, transaction_id):
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM transactions WHERE id = ? AND user_id = ?",
            (transaction_id, user_id)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def add_transaction(user_id, transaction_type, amount, category, description, transaction_date):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO transactions (
                user_id, type, amount, category, description, transaction_date
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (user_id, transaction_type, amount, category, description, transaction_date))
        conn.commit()
        return cursor.lastrowid
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_transaction(user_id, transaction_id, transaction_type, amount, category, description, transaction_date):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE transactions
            SET type = ?, amount = ?, category = ?, description = ?, transaction_date = ?
            WHERE id = ? AND user_id = ?
        """, (transaction_type, amount, category, description, transaction_date, transaction_id, user_id))
        conn.commit()
        return cursor.rowcount > 0
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_transaction(user_id, transaction_id):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM transactions WHERE id = ? AND user_id = ?",
            (transaction_id, user_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_categories(user_id):
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT DISTINCT category FROM transactions WHERE user_id = ? ORDER BY category ASC",
            (user_id,)
        ).fetchall()
        return [row["category"] for row in rows]
    finally:
        conn.close()


# =========================================
# Budgets
# =========================================

def get_budgets(user_id, month):
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT
                b.id, b.month, b.category, b.amount AS budget_amount,
                COALESCE(SUM(t.amount), 0) AS actual_expense
            FROM budgets b
            LEFT JOIN transactions t
                ON t.user_id = b.user_id
                AND t.category = b.category
                AND substr(t.transaction_date, 1, 7) = b.month
                AND t.type = 'expense'
            WHERE b.user_id = ? AND b.month = ?
            GROUP BY b.id, b.month, b.category, b.amount
            ORDER BY b.category ASC
        """, (user_id, month)).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_budget(user_id, budget_id):
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM budgets WHERE id = ? AND user_id = ?",
            (budget_id, user_id)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def add_budget(user_id, month, category, amount):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO budgets (user_id, month, category, amount) VALUES (?, ?, ?, ?)",
            (user_id, month, category, amount)
        )
        conn.commit()
        return cursor.lastrowid
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_budget(user_id, budget_id, month, category, amount):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE budgets
            SET month = ?, category = ?, amount = ?
            WHERE id = ? AND user_id = ?
        """, (month, category, amount, budget_id, user_id))
        conn.commit()
        return cursor.rowcount > 0
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_budget(user_id, budget_id):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM budgets WHERE id = ? AND user_id = ?",
            (budget_id, user_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    initialize_database()
