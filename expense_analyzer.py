
import sqlite3
from datetime import date
from pathlib import Path

# Database location
BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "database" / "expenses.db"


def get_dashboard_data(user_id):
    """Collect and calculate financial data for the dashboard."""

    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row

    cursor = conn.cursor()

    try:
        today = date.today()

        # Current month
        current_month = today.strftime("%Y-%m")
        next_month_date = (
            date(today.year + (today.month == 12),
                 1 if today.month == 12 else today.month + 1, 1)
        )
        next_month = next_month_date.strftime("%Y-%m-%d")

        # Calculate all-time balance
        cursor.execute("""
            SELECT
                COALESCE(SUM(
                    CASE WHEN type = 'income' THEN amount ELSE 0 END
                ), 0) AS total_income,

                COALESCE(SUM(
                    CASE WHEN type = 'expense' THEN amount ELSE 0 END
                ), 0) AS total_expenses

            FROM transactions
            WHERE user_id = ?
        """, (user_id,))

        overall = cursor.fetchone()

        total_balance = (
            overall["total_income"] - overall["total_expenses"]
        )

        # Calculate current month income and expenses
        cursor.execute("""
            SELECT
                COALESCE(SUM(
                    CASE WHEN type = 'income' THEN amount ELSE 0 END
                ), 0) AS monthly_income,

                COALESCE(SUM(
                    CASE WHEN type = 'expense' THEN amount ELSE 0 END
                ), 0) AS monthly_expenses

            FROM transactions

            WHERE user_id = ?
            AND transaction_date >= ?
            AND transaction_date < ?
        """, (user_id, current_month + "-01", next_month))

        monthly = cursor.fetchone()

        # Calculate expenses by category
        cursor.execute("""
            SELECT
                category,
                SUM(amount) AS total

            FROM transactions

            WHERE user_id = ?
            AND type = 'expense'
            AND transaction_date >= ?
            AND transaction_date < ?

            GROUP BY category
            ORDER BY total DESC
        """, (user_id, current_month + "-01", next_month))

        category_rows = cursor.fetchall()

        categories = {
            "labels": [row["category"] for row in category_rows],
            "values": [round(row["total"], 2) for row in category_rows]
        }

        # Calculate spending trend for the last six months
        month_dates = []

        for i in range(5, -1, -1):
            year = today.year
            month = today.month - i

            while month <= 0:
                month += 12
                year -= 1

            month_dates.append(date(year, month, 1))

        trend_start = month_dates[0].strftime("%Y-%m-%d")
        trend_end = next_month

        cursor.execute("""
            SELECT
                substr(transaction_date, 1, 7) AS month,
                SUM(amount) AS total

            FROM transactions

            WHERE user_id = ?
            AND type = 'expense'
            AND transaction_date >= ?
            AND transaction_date < ?

            GROUP BY substr(transaction_date, 1, 7)
        """, (user_id, trend_start, trend_end))

        trend_rows = cursor.fetchall()

        trend_data = {
            row["month"]: round(row["total"], 2)
            for row in trend_rows
        }

        monthly_trend = {
            "labels": [
                item.strftime("%b %Y")
                for item in month_dates
            ],
            "values": [
                trend_data.get(item.strftime("%Y-%m"), 0)
                for item in month_dates
            ]
        }

        # Get the five most recent transactions
        cursor.execute("""
            SELECT *
            FROM transactions
            WHERE user_id = ?
            ORDER BY transaction_date DESC, id DESC
            LIMIT 5
        """, (user_id,))

        recent_rows = cursor.fetchall()

        recent_transactions = [
            dict(row) for row in recent_rows
        ]

        return {
            "balance": round(total_balance, 2),
            "monthly_income": round(monthly["monthly_income"], 2),
            "monthly_expenses": round(monthly["monthly_expenses"], 2),
            "categories": categories,
            "monthly_trend": monthly_trend,
            "recent_transactions": recent_transactions,
            "current_month": today.strftime("%B %Y")
        }

    finally:
        conn.close()
