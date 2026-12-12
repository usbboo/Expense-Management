from datetime import datetime
from functools import wraps
import math
import os
import re
import sqlite3

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, session, abort
)
from werkzeug.security import generate_password_hash, check_password_hash

from database import (
    initialize_database,
    create_user,
    get_user_by_username,
    get_user_by_email,
    get_user_by_id,
    get_transactions,
    get_transaction,
    add_transaction,
    update_transaction,
    delete_transaction,
    get_categories,
    get_budgets,
    get_budget,
    add_budget,
    update_budget,
    delete_budget,
)
from expense_analyzer import get_dashboard_data
from ai_analyzer import collect_financial_data, generate_ai_insights


# =========================================
# Flask Configuration
# =========================================

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-before-production")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("RENDER", "") != "",
)

initialize_database()

TRANSACTION_CATEGORIES = [
    "Food", "Transportation", "Shopping", "Bills", "Entertainment",
    "Healthcare", "Education", "Salary", "Freelance", "Other"
]


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        user_id = session.get("user_id")
        if not user_id or not get_user_by_id(user_id):
            session.clear()
            flash("Please log in to access your account.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped_view


def current_user_id():
    return session["user_id"]


@app.context_processor
def inject_current_user():
    user = None
    if session.get("user_id"):
        user = get_user_by_id(session["user_id"])
    return {"current_user": user}


# =========================================
# Authentication
# =========================================

@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not re.fullmatch(r"[A-Za-z0-9_]{3,30}", username):
            flash("Username must be 3–30 characters and contain only letters, numbers, or underscores.", "danger")
            return render_template("register.html")
        if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            flash("Please enter a valid email address.", "danger")
            return render_template("register.html")
        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "danger")
            return render_template("register.html")
        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("register.html")
        if get_user_by_username(username):
            flash("This username is already registered.", "danger")
            return render_template("register.html")
        if get_user_by_email(email):
            flash("This email address is already registered.", "danger")
            return render_template("register.html")

        try:
            user_id = create_user(username, email, generate_password_hash(password))
        except sqlite3.IntegrityError:
            flash("Username or email is already in use. Please try another.", "danger")
            return render_template("register.html")

        session.clear()
        session["user_id"] = user_id
        flash("Account created successfully! Your account is ready.", "success")
        return redirect(url_for("dashboard"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        identity = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        user = get_user_by_username(identity) or get_user_by_email(identity)

        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid username/email or password.", "danger")
            return render_template("login.html")

        session.clear()
        session["user_id"] = user["id"]
        flash("Welcome back, " + user["username"] + "!", "success")
        return redirect(url_for("dashboard"))

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


# =========================================
# Transaction Validation
# =========================================

def validate_transaction_form(form):
    transaction_type = form.get("type", "").strip()
    amount_text = form.get("amount", "").strip()
    category = form.get("category", "").strip()
    description = form.get("description", "").strip()
    transaction_date = form.get("transaction_date", "").strip()

    if transaction_type not in ("income", "expense"):
        return None, "Please select a valid transaction type."
    try:
        amount = float(amount_text)
        if not math.isfinite(amount) or amount <= 0:
            return None, "Amount must be a positive number."
    except (ValueError, TypeError):
        return None, "Please enter a valid amount."
    if category not in TRANSACTION_CATEGORIES:
        return None, "Please select a category from the available options."
    if len(description) > 200:
        return None, "Description cannot exceed 200 characters."
    try:
        parsed_date = datetime.strptime(transaction_date, "%Y-%m-%d")
        if parsed_date.strftime("%Y-%m-%d") != transaction_date:
            raise ValueError
    except (ValueError, TypeError):
        return None, "Please enter a valid transaction date."

    return {
        "type": transaction_type,
        "amount": amount,
        "category": category,
        "description": description,
        "transaction_date": transaction_date,
    }, None


# =========================================
# Dashboard
# =========================================

@app.route("/")
@login_required
def dashboard():
    dashboard_data = get_dashboard_data(current_user_id())
    return render_template("dashboard.html", dashboard=dashboard_data)


# =========================================
# Transactions
# =========================================

@app.route("/transactions", methods=["GET"])
@login_required
def transactions():
    user_id = current_user_id()
    search = request.args.get("search", "").strip()[:100]
    transaction_type = request.args.get("type", "").strip()
    category = request.args.get("category", "").strip()
    sort = request.args.get("sort", "newest").strip()
    date_from = request.args.get("date_from", "").strip()
    date_to = request.args.get("date_to", "").strip()

    # Validate optional date filters before passing them to the database.
    date_error = None
    for label, value in (("start", date_from), ("end", date_to)):
        if value:
            try:
                parsed = datetime.strptime(value, "%Y-%m-%d")
                if parsed.strftime("%Y-%m-%d") != value:
                    raise ValueError
            except (ValueError, TypeError):
                date_error = f"Please enter a valid {label} date."
                break

    if not date_error and date_from and date_to and date_from > date_to:
        date_error = "Start date cannot be later than end date."

    if date_error:
        flash(date_error, "warning")
        date_from = ""
        date_to = ""

    # Ignore unexpected query-string values rather than using them as filters.
    if transaction_type not in ("", "income", "expense"):
        transaction_type = ""
    if category and category not in TRANSACTION_CATEGORIES:
        category = ""
    if sort not in ("newest", "oldest", "highest", "lowest"):
        sort = "newest"

    transaction_list = get_transactions(
        user_id=user_id, search=search, transaction_type=transaction_type,
        category=category, sort=sort, date_from=date_from, date_to=date_to
    )
    categories = get_categories(user_id)
    return render_template(
        "transactions.html", transactions=transaction_list, categories=categories,
        filters={"search": search, "type": transaction_type,
                 "category": category, "sort": sort,
                 "date_from": date_from, "date_to": date_to}
    )


@app.route("/transactions/add", methods=["GET", "POST"])
@login_required
def transaction_add():
    if request.method == "POST":
        data, error = validate_transaction_form(request.form)
        if error:
            flash(error, "danger")
            return render_template(
                "transaction_form.html", page_title="Add Transaction",
                transaction=None, form_data=request.form,
                category_options=TRANSACTION_CATEGORIES
            )
        add_transaction(
            current_user_id(), data["type"], data["amount"], data["category"],
            data["description"], data["transaction_date"]
        )
        flash("Transaction added successfully!", "success")
        return redirect(url_for("transactions"))

    return render_template(
        "transaction_form.html", page_title="Add Transaction", transaction=None,
        form_data={}, category_options=TRANSACTION_CATEGORIES
    )


@app.route("/transactions/<int:transaction_id>/edit", methods=["GET", "POST"])
@login_required
def transaction_edit(transaction_id):
    user_id = current_user_id()
    transaction = get_transaction(user_id, transaction_id)
    if transaction is None:
        abort(404)

    if request.method == "POST":
        data, error = validate_transaction_form(request.form)
        if error:
            flash(error, "danger")
            return render_template(
                "transaction_form.html", page_title="Edit Transaction",
                transaction=transaction, form_data=request.form,
                category_options=TRANSACTION_CATEGORIES
            )
        update_transaction(
            user_id, transaction_id, data["type"], data["amount"],
            data["category"], data["description"], data["transaction_date"]
        )
        flash("Transaction updated successfully!", "success")
        return redirect(url_for("transactions"))

    return render_template(
        "transaction_form.html", page_title="Edit Transaction",
        transaction=transaction, form_data=transaction,
        category_options=TRANSACTION_CATEGORIES
    )


@app.route("/transactions/<int:transaction_id>/delete", methods=["POST"])
@login_required
def transaction_delete(transaction_id):
    deleted = delete_transaction(current_user_id(), transaction_id)
    if not deleted:
        abort(404)
    flash("Transaction deleted successfully!", "success")
    return redirect(url_for("transactions"))


# =========================================
# Budget Management
# =========================================

def is_valid_month(month):
    """Return True only for an exact YYYY-MM month value."""
    try:
        parsed = datetime.strptime(month, "%Y-%m")
        return parsed.strftime("%Y-%m") == month
    except (ValueError, TypeError):
        return False


def validate_budget_form(month, category, amount_text):
    """Validate budget input and return (amount, error_message)."""
    allowed_categories = [
        c for c in TRANSACTION_CATEGORIES if c not in ("Salary", "Freelance")
    ]

    if not is_valid_month(month):
        return None, "Please select a valid budget month."

    if category not in allowed_categories:
        return None, "Please select a valid expense category."

    try:
        amount = float(amount_text)
        if not math.isfinite(amount) or amount <= 0:
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        return None, "Budget amount must be a valid positive number."

    return amount, None


def render_budget_page(selected_month=None, edit_budget=None):
    if not selected_month:
        selected_month = datetime.now().strftime("%Y-%m")

    budgets = get_budgets(current_user_id(), selected_month)
    total_budget = sum(item["budget_amount"] for item in budgets)
    total_spent = sum(item["actual_expense"] for item in budgets)
    remaining_budget = total_budget - total_spent
    usage_rate = total_spent / total_budget * 100 if total_budget > 0 else 0
    budget_alerts = []
    for item in budgets:
        if item["budget_amount"] > 0:
            category_rate = item["actual_expense"] / item["budget_amount"] * 100
            if category_rate >= 100:
                budget_alerts.append({
                    "category": item["category"],
                    "percentage": category_rate,
                    "level": "danger",
                    "message": "Budget exceeded"
                })
            elif category_rate >= 80:
                budget_alerts.append({
                    "category": item["category"],
                    "percentage": category_rate,
                    "level": "warning",
                    "message": "Approaching budget limit"
                })

    return render_template(
        "budget.html", budgets=budgets, selected_month=selected_month,
        total_budget=total_budget, total_spent=total_spent,
        remaining_budget=remaining_budget, usage_rate=usage_rate,
        budget_alerts=budget_alerts,
        category_options=[c for c in TRANSACTION_CATEGORIES if c not in ("Salary", "Freelance")],
        edit_budget=edit_budget
    )


@app.route("/budget", methods=["GET", "POST"])
@login_required
def budget():
    user_id = current_user_id()
    if request.method == "POST":
        month = request.form.get("month", "").strip()
        category = request.form.get("category", "").strip()
        amount_text = request.form.get("amount", "").strip()
        amount, error = validate_budget_form(month, category, amount_text)
        if error:
            flash(error, "danger")
            return redirect(url_for("budget", month=month if is_valid_month(month) else None))
        try:
            add_budget(user_id, month, category, amount)
            flash("Budget added successfully!", "success")
        except sqlite3.IntegrityError:
            flash("A budget for this category and month already exists.", "danger")
        return redirect(url_for("budget", month=month))

    selected_month = request.args.get("month", "").strip()
    if selected_month and not is_valid_month(selected_month):
        flash("Invalid month selected. Showing the current month instead.", "warning")
        selected_month = ""
    return render_budget_page(selected_month)


@app.route("/budget/<int:budget_id>/edit", methods=["GET", "POST"])
@login_required
def budget_edit(budget_id):
    user_id = current_user_id()
    budget_item = get_budget(user_id, budget_id)
    if budget_item is None:
        abort(404)

    if request.method == "POST":
        month = request.form.get("month", "").strip()
        category = request.form.get("category", "").strip()
        amount_text = request.form.get("amount", "").strip()
        amount, error = validate_budget_form(month, category, amount_text)
        if error:
            flash(error, "danger")
            return redirect(url_for("budget_edit", budget_id=budget_id))
        try:
            update_budget(user_id, budget_id, month, category, amount)
            flash("Budget updated successfully!", "success")
        except sqlite3.IntegrityError:
            flash("A budget for this category and month already exists.", "danger")
            return redirect(url_for("budget_edit", budget_id=budget_id))
        return redirect(url_for("budget", month=month))

    return render_budget_page(budget_item["month"], edit_budget=budget_item)


@app.route("/budget/<int:budget_id>/delete", methods=["POST"])
@login_required
def budget_delete(budget_id):
    budget_item = get_budget(current_user_id(), budget_id)
    if budget_item is None:
        abort(404)
    month = budget_item["month"]
    delete_budget(current_user_id(), budget_id)
    flash("Budget deleted successfully!", "success")
    return redirect(url_for("budget", month=month))


@app.route("/insights", methods=["GET", "POST"])
@login_required
def insights():
    analysis = None
    analysis_source = None
    analysis_message = None

    if request.method == "POST":
        try:
            financial_data = collect_financial_data(current_user_id())
            analysis, analysis_source, analysis_message = generate_ai_insights(financial_data)
        except (sqlite3.Error, OSError, ValueError):
            flash("The financial data could not be analyzed. Please try again.", "danger")

    return render_template(
        "insights.html",
        analysis=analysis,
        analysis_source=analysis_source,
        analysis_message=analysis_message,
    )


if __name__ == "__main__":
    app.run(debug=True)
