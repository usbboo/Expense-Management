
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

    return conn


# =========================================
# Initialize Database
# =========================================

def initialize_database():
    """Create the required database tables."""

    conn = get_connection()

    try:
        cursor = conn.cursor()

        # Transactions table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL
                    CHECK (type IN ('income', 'expense')),
                amount REAL NOT NULL CHECK (amount > 0),
                category TEXT NOT NULL,
                description TEXT DEFAULT '',
                transaction_date TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Budgets table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                month TEXT NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL CHECK (amount > 0),
                UNIQUE (month, category)
            )
        """)

        # Database indexes
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_transaction_date
            ON transactions(transaction_date)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_transaction_category
            ON transactions(category)
        """)

        conn.commit()

        print("Database initialized successfully!")

    except sqlite3.Error as error:
        conn.rollback()
        print(f"Database initialization failed: {error}")
        raise

    finally:
        conn.close()


# =========================================
# Get Transactions
# =========================================

def get_transactions(
    search="",
    transaction_type="",
    category="",
    sort="newest"
):
    """Retrieve transactions with optional filters."""

    conn = get_connection()

    try:
        cursor = conn.cursor()

        query = "SELECT * FROM transactions WHERE 1=1"
        params = []

        # Search by description or category
        if search:
            query += """
                AND (
                    description LIKE ?
                    OR category LIKE ?
                )
            """

            keyword = f"%{search}%"
            params.extend([keyword, keyword])

        # Filter by transaction type
        if transaction_type in ("income", "expense"):
            query += " AND type = ?"
            params.append(transaction_type)

        # Filter by category
        if category:
            query += " AND category = ?"
            params.append(category)

        # Sorting
        sort_options = {
            "newest": "transaction_date DESC, id DESC",
            "oldest": "transaction_date ASC, id ASC",
            "highest": "amount DESC, id DESC",
            "lowest": "amount ASC, id ASC"
        }

        order_by = sort_options.get(
            sort,
            "transaction_date DESC, id DESC"
        )

        query += f" ORDER BY {order_by}"

        cursor.execute(query, params)

        return [dict(row) for row in cursor.fetchall()]

    finally:
        conn.close()


# =========================================
# Get Single Transaction
# =========================================

def get_transaction(transaction_id):
    """Retrieve one transaction by ID."""

    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute(
            "SELECT * FROM transactions WHERE id = ?",
            (transaction_id,)
        )

        row = cursor.fetchone()

        return dict(row) if row else None

    finally:
        conn.close()


# =========================================
# Add Transaction
# =========================================

def add_transaction(
    transaction_type,
    amount,
    category,
    description,
    transaction_date
):
    """Insert a new transaction."""

    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO transactions (
                type,
                amount,
                category,
                description,
                transaction_date
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            transaction_type,
            amount,
            category,
            description,
            transaction_date
        ))

        conn.commit()

        return cursor.lastrowid

    except sqlite3.Error:
        conn.rollback()
        raise

    finally:
        conn.close()


# =========================================
# Update Transaction
# =========================================

def update_transaction(
    transaction_id,
    transaction_type,
    amount,
    category,
    description,
    transaction_date
):
    """Update an existing transaction."""

    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE transactions
            SET
                type = ?,
                amount = ?,
                category = ?,
                description = ?,
                transaction_date = ?
            WHERE id = ?
        """, (
            transaction_type,
            amount,
            category,
            description,
            transaction_date,
            transaction_id
        ))

        conn.commit()

        return cursor.rowcount > 0

    except sqlite3.Error:
        conn.rollback()
        raise

    finally:
        conn.close()


# =========================================
# Delete Transaction
# =========================================

def delete_transaction(transaction_id):
    """Delete a transaction by ID."""

    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute(
            "DELETE FROM transactions WHERE id = ?",
            (transaction_id,)
        )

        conn.commit()

        return cursor.rowcount > 0

    except sqlite3.Error:
        conn.rollback()
        raise

    finally:
        conn.close()


# =========================================
# Get Transaction Categories
# =========================================

def get_categories():
    """Retrieve all existing transaction categories."""

    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT DISTINCT category
            FROM transactions
            ORDER BY category ASC
        """)

        return [row["category"] for row in cursor.fetchall()]

    finally:
        conn.close()


# =========================================
# Budget Management
# =========================================

def get_budgets(month):
    """Retrieve all budgets and actual expenses for a month."""

    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                b.id,
                b.month,
                b.category,
                b.amount AS budget_amount,
                COALESCE(SUM(t.amount), 0) AS actual_expense
            FROM budgets b
            LEFT JOIN transactions t
                ON b.category = t.category
                AND substr(t.transaction_date, 1, 7) = b.month
                AND t.type = 'expense'
            WHERE b.month = ?
            GROUP BY b.id, b.month, b.category, b.amount
            ORDER BY b.category ASC
        """, (month,))

        return [dict(row) for row in cursor.fetchall()]

    finally:
        conn.close()


def get_budget(budget_id):
    """Retrieve one budget by ID."""

    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT *
            FROM budgets
            WHERE id = ?
        """, (budget_id,))

        row = cursor.fetchone()

        return dict(row) if row else None

    finally:
        conn.close()


def add_budget(month, category, amount):
    """Add a new monthly category budget."""

    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO budgets (month, category, amount)
            VALUES (?, ?, ?)
        """, (month, category, amount))

        conn.commit()

        return cursor.lastrowid

    except sqlite3.Error:
        conn.rollback()
        raise

    finally:
        conn.close()


def update_budget(budget_id, month, category, amount):
    """Update an existing budget."""

    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE budgets
            SET
                month = ?,
                category = ?,
                amount = ?
            WHERE id = ?
        """, (month, category, amount, budget_id))

        conn.commit()

        return cursor.rowcount > 0

    except sqlite3.Error:
        conn.rollback()
        raise

    finally:
        conn.close()


def delete_budget(budget_id):
    """Delete a budget by ID."""

    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("""
            DELETE FROM budgets
            WHERE id = ?
        """, (budget_id,))

        conn.commit()

        return cursor.rowcount > 0

    except sqlite3.Error:
        conn.rollback()
        raise

    finally:
        conn.close()

# =========================================
# Main
# =========================================

if __name__ == "__main__":
    initialize_database()
