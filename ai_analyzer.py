"""AI-assisted personal finance analysis using the DeepSeek chat API.

The module always provides local rule-based insights when the API key is missing
or the remote service is temporarily unavailable.
"""
import json
import os
import sqlite3
from datetime import date, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "database" / "expenses.db"
load_dotenv(BASE_DIR / ".env")


def collect_financial_data(user_id):
    """Collect only the signed-in user's financial aggregates; no credentials or email."""
    today = date.today()
    month_start = today.replace(day=1).strftime("%Y-%m-%d")
    next_month = date(today.year + (today.month == 12),
                      1 if today.month == 12 else today.month + 1, 1)
    next_month_text = next_month.strftime("%Y-%m-%d")

    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    try:
        monthly = conn.execute("""
            SELECT
                COALESCE(SUM(CASE WHEN type='income' THEN amount ELSE 0 END), 0) AS income,
                COALESCE(SUM(CASE WHEN type='expense' THEN amount ELSE 0 END), 0) AS expenses,
                COUNT(*) AS transaction_count
            FROM transactions
            WHERE user_id = ? AND transaction_date >= ? AND transaction_date < ?
        """, (user_id, month_start, next_month_text)).fetchone()

        categories = conn.execute("""
            SELECT category, ROUND(SUM(amount), 2) AS total
            FROM transactions
            WHERE user_id = ? AND type='expense'
              AND transaction_date >= ? AND transaction_date < ?
            GROUP BY category ORDER BY total DESC
        """, (user_id, month_start, next_month_text)).fetchall()

        recent_months = conn.execute("""
            SELECT substr(transaction_date, 1, 7) AS month,
                   ROUND(SUM(CASE WHEN type='income' THEN amount ELSE 0 END), 2) AS income,
                   ROUND(SUM(CASE WHEN type='expense' THEN amount ELSE 0 END), 2) AS expenses
            FROM transactions
            WHERE user_id = ? AND transaction_date >= date(?, '-5 months')
              AND transaction_date < ?
            GROUP BY substr(transaction_date, 1, 7)
            ORDER BY month
        """, (user_id, month_start, next_month_text)).fetchall()

        budgets = conn.execute("""
            SELECT b.category, b.amount AS budget,
                   COALESCE(SUM(t.amount), 0) AS spent
            FROM budgets b
            LEFT JOIN transactions t
              ON t.user_id = b.user_id
             AND t.category = b.category
             AND substr(t.transaction_date, 1, 7) = b.month
             AND t.type = 'expense'
            WHERE b.user_id = ? AND b.month = ?
            GROUP BY b.id, b.category, b.amount
            ORDER BY b.category
        """, (user_id, today.strftime("%Y-%m"))).fetchall()

        return {
            "month": today.strftime("%Y-%m"),
            "income": round(float(monthly["income"]), 2),
            "expenses": round(float(monthly["expenses"]), 2),
            "balance": round(float(monthly["income"] - monthly["expenses"]), 2),
            "transaction_count": int(monthly["transaction_count"]),
            "expenses_by_category": [
                {"category": row["category"], "amount": float(row["total"])}
                for row in categories
            ],
            "six_month_trend": [dict(row) for row in recent_months],
            "budgets": [
                {"category": row["category"], "budget": float(row["budget"]),
                 "spent": round(float(row["spent"]), 2)}
                for row in budgets
            ],
        }
    finally:
        conn.close()


def _money(value):
    return f"{value:,.2f}"


def generate_local_insights(data):
    """Generate useful deterministic feedback without sending data to an API."""
    month = data["month"]
    income, expenses = data["income"], data["expenses"]
    balance = data["balance"]
    lines = [
        f"Financial overview for {month}",
        f"Income this month: {_money(income)}",
        f"Expenses this month: {_money(expenses)}",
        f"Monthly difference: {_money(balance)}",
        f"Recorded transactions: {data['transaction_count']}",
        "",
        "Spending analysis",
    ]

    categories = data["expenses_by_category"]
    if categories:
        top = categories[0]
        lines.append(
            f"The largest spending category is {top['category']} "
            f"({_money(top['amount'])})."
        )
        if expenses > 0:
            share = top["amount"] / expenses * 100
            lines.append(f"It represents {share:.1f}% of this month's expenses.")
        lines.append("Review this category first if you want to reduce spending.")
    else:
        lines.append("No expense records have been entered for this month yet.")

    lines.extend(["", "Budget check"])
    budgets = data["budgets"]
    if budgets:
        for item in budgets:
            pct = item["spent"] / item["budget"] * 100 if item["budget"] else 0
            if pct >= 100:
                status = "over budget"
            elif pct >= 80:
                status = "close to the limit"
            else:
                status = "within the planned limit"
            lines.append(
                f"{item['category']}: {_money(item['spent'])} of "
                f"{_money(item['budget'])} ({pct:.1f}%) — {status}."
            )
    else:
        lines.append("No budget has been set for this month. Add budgets to compare planned and actual spending.")

    lines.extend(["", "Practical suggestions"])
    if income > 0 and expenses > income:
        lines.append("Expenses are higher than income this month. Review non-essential purchases and check upcoming bills.")
    elif income > 0 and expenses <= income:
        lines.append("Expenses are currently within this month's recorded income. Keep monitoring the trend.")
    else:
        lines.append("Add income records as well as expenses to get a more complete cash-flow picture.")
    if not budgets:
        lines.append("Set a realistic monthly limit for your largest spending category.")
    elif any((b["spent"] / b["budget"]) >= 0.8 for b in budgets if b["budget"] > 0):
        lines.append("Check categories approaching their limits before making additional discretionary purchases.")
    else:
        lines.append("Continue recording transactions regularly so the analysis remains useful.")
    lines.extend([
        "",
        "Note: These observations are based only on the transactions and budgets recorded in this app."
    ])
    return "\n".join(lines)


def generate_ai_insights(data):
    """Call DeepSeek when configured; otherwise return a local analysis."""
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        return generate_local_insights(data), "local", (
            "DeepSeek API key is not configured. Showing local analysis."
        )

    base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    model = os.getenv("DEEPSEEK_MODEL", "deepseek-flash").strip() or "deepseek-chat"
    payload = {
        "model": model,
        "temperature": 0.4,
        "max_tokens": 900,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a careful personal finance assistant. Analyze only the "
                    "provided aggregated data. Do not invent missing information or "
                    "assume the user's currency. Give a concise report with headings: "
                    "Financial Overview, Spending Patterns, Budget Review, and "
                    "Actionable Suggestions. Use clear, practical language. Do not "
                    "present yourself as a certified financial adviser."
                ),
            },
            {
                "role": "user",
                "content": (
                    "Analyze the following personal finance aggregates. Amounts are "
                    "in the currency entered by the user; currency symbol is unknown. "
                    "Do not request or infer personal identifying information.\n\n"
                    + json.dumps(data, ensure_ascii=False)
                ),
            },
        ],
    }
    request = Request(
        base_url + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + api_key,
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=25) as response:
            result = json.loads(response.read().decode("utf-8"))
        content = result["choices"][0]["message"]["content"].strip()
        if not content:
            raise ValueError("Empty response")
        return content, "deepseek", "Analysis generated by DeepSeek."
    except (HTTPError, URLError, TimeoutError, ValueError, KeyError, IndexError, OSError):
        return generate_local_insights(data), "local", (
            "DeepSeek could not be reached. Showing local analysis instead."
        )
