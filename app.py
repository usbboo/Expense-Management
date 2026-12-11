



from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort
)

from datetime import datetime
import math
import sqlite3

from database import (
    initialize_database,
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
    delete_budget
)

from expense_analyzer import get_dashboard_data


# =========================================
# Flask Configuration
# =========================================

app = Flask(__name__)

app.secret_key = "personal_expense_manager_2026"

# Initialize database
initialize_database()


# =========================================
# Available Categories
# =========================================

TRANSACTION_CATEGORIES = [
    "Food",
    "Transportation",
    "Shopping",
    "Bills",
    "Entertainment",
    "Healthcare",
    "Education",
    "Salary",
    "Freelance",
    "Other"
]


# =========================================
# Transaction Form Validation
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

    if not category or len(category) > 50:
        return None, "Please select a valid category."

    if len(description) > 200:
        return None, "Description cannot exceed 200 characters."

    try:
        datetime.strptime(transaction_date, "%Y-%m-%d")

    except ValueError:
        return None, "Please enter a valid transaction date."

    return {
        "type": transaction_type,
        "amount": amount,
        "category": category,
        "description": description,
        "transaction_date": transaction_date
    }, None


# =========================================
# Dashboard
# =========================================

@app.route("/")
def dashboard():

    dashboard_data = get_dashboard_data()

    return render_template(
        "dashboard.html",
        dashboard=dashboard_data
    )


# =========================================
# Transactions - View and Search
# =========================================

@app.route("/transactions", methods=["GET"])
def transactions():

    search = request.args.get("search", "").strip()

    transaction_type = request.args.get(
        "type", ""
    ).strip()

    category = request.args.get(
        "category", ""
    ).strip()

    sort = request.args.get(
        "sort", "newest"
    ).strip()

    transaction_list = get_transactions(
        search=search,
        transaction_type=transaction_type,
        category=category,
        sort=sort
    )

    categories = get_categories()

    return render_template(
        "transactions.html",
        transactions=transaction_list,
        categories=categories,
        filters={
            "search": search,
            "type": transaction_type,
            "category": category,
            "sort": sort
        }
    )


# =========================================
# Transactions - Add
# =========================================

@app.route("/transactions/add", methods=["GET", "POST"])
def transaction_add():

    if request.method == "POST":

        data, error = validate_transaction_form(request.form)

        if error:
            flash(error, "danger")

            return render_template(
                "transaction_form.html",
                page_title="Add Transaction",
                transaction=None,
                form_data=request.form,
                category_options=TRANSACTION_CATEGORIES
            )

        add_transaction(
            transaction_type=data["type"],
            amount=data["amount"],
            category=data["category"],
            description=data["description"],
            transaction_date=data["transaction_date"]
        )

        flash("Transaction added successfully!", "success")

        return redirect(url_for("transactions"))

    return render_template(
        "transaction_form.html",
        page_title="Add Transaction",
        transaction=None,
        form_data={},
        category_options=TRANSACTION_CATEGORIES
    )


# =========================================
# Transactions - Edit
# =========================================

@app.route(
    "/transactions/<int:transaction_id>/edit",
    methods=["GET", "POST"]
)
def transaction_edit(transaction_id):

    transaction = get_transaction(transaction_id)

    if transaction is None:
        abort(404)

    if request.method == "POST":

        data, error = validate_transaction_form(request.form)

        if error:
            flash(error, "danger")

            return render_template(
                "transaction_form.html",
                page_title="Edit Transaction",
                transaction=transaction,
                form_data=request.form,
                category_options=TRANSACTION_CATEGORIES
            )

        update_transaction(
            transaction_id=transaction_id,
            transaction_type=data["type"],
            amount=data["amount"],
            category=data["category"],
            description=data["description"],
            transaction_date=data["transaction_date"]
        )

        flash("Transaction updated successfully!", "success")

        return redirect(url_for("transactions"))

    return render_template(
        "transaction_form.html",
        page_title="Edit Transaction",
        transaction=transaction,
        form_data=transaction,
        category_options=TRANSACTION_CATEGORIES
    )


# =========================================
# Transactions - Delete
# =========================================

@app.route(
    "/transactions/<int:transaction_id>/delete",
    methods=["POST"]
)
def transaction_delete(transaction_id):

    transaction = get_transaction(transaction_id)

    if transaction is None:
        abort(404)

    delete_transaction(transaction_id)

    flash("Transaction deleted successfully!", "success")

    return redirect(url_for("transactions"))


# =========================================
# Budget Management - Data Preparation
# =========================================

def render_budget_page(selected_month=None, edit_budget=None):

    if not selected_month:
        selected_month = datetime.now().strftime("%Y-%m")

    budgets = get_budgets(selected_month)

    total_budget = sum(
        item["budget_amount"] for item in budgets
    )

    total_spent = sum(
        item["actual_expense"] for item in budgets
    )

    remaining_budget = total_budget - total_spent

    usage_rate = (
        total_spent / total_budget * 100
        if total_budget > 0 else 0
    )

    return render_template(
        "budget.html",
        budgets=budgets,
        selected_month=selected_month,
        total_budget=total_budget,
        total_spent=total_spent,
        remaining_budget=remaining_budget,
        usage_rate=usage_rate,
        category_options=[
            category
            for category in TRANSACTION_CATEGORIES
            if category not in ("Salary", "Freelance")
        ],
        edit_budget=edit_budget
    )


# =========================================
# Budget Management - View and Add
# =========================================

@app.route("/budget", methods=["GET", "POST"])
def budget():

    if request.method == "POST":

        month = request.form.get("month", "").strip()
        category = request.form.get("category", "").strip()
        amount_text = request.form.get("amount", "").strip()

        try:
            datetime.strptime(month, "%Y-%m")

            amount = float(amount_text)

            if not math.isfinite(amount) or amount <= 0:
                raise ValueError

            if category not in [
                item for item in TRANSACTION_CATEGORIES
                if item not in ("Salary", "Freelance")
            ]:
                raise ValueError

        except (ValueError, TypeError):
            flash("Please enter valid budget information.", "danger")
            return redirect(url_for("budget"))

        try:
            add_budget(month, category, amount)

            flash("Budget added successfully!", "success")

        except sqlite3.IntegrityError:
            flash(
                "A budget for this category and month already exists.",
                "danger"
            )

        return redirect(url_for("budget", month=month))

    selected_month = request.args.get("month", "")

    return render_budget_page(selected_month)


# =========================================
# Budget Management - Edit
# =========================================

@app.route(
    "/budget/<int:budget_id>/edit",
    methods=["GET", "POST"]
)
def budget_edit(budget_id):

    budget_item = get_budget(budget_id)

    if budget_item is None:
        abort(404)

    if request.method == "POST":

        month = request.form.get("month", "").strip()
        category = request.form.get("category", "").strip()
        amount_text = request.form.get("amount", "").strip()

        try:
            datetime.strptime(month, "%Y-%m")

            amount = float(amount_text)

            if not math.isfinite(amount) or amount <= 0:
                raise ValueError

            if category not in [
                item for item in TRANSACTION_CATEGORIES
                if item not in ("Salary", "Freelance")
            ]:
                raise ValueError

        except (ValueError, TypeError):
            flash("Please enter valid budget information.", "danger")

            return redirect(
                url_for("budget_edit", budget_id=budget_id)
            )

        try:
            update_budget(
                budget_id,
                month,
                category,
                amount
            )

            flash("Budget updated successfully!", "success")

        except sqlite3.IntegrityError:
            flash(
                "A budget for this category and month already exists.",
                "danger"
            )

            return redirect(
                url_for("budget_edit", budget_id=budget_id)
            )

        return redirect(url_for("budget", month=month))

    return render_budget_page(
        budget_item["month"],
        edit_budget=budget_item
    )


# =========================================
# Budget Management - Delete
# =========================================

@app.route(
    "/budget/<int:budget_id>/delete",
    methods=["POST"]
)
def budget_delete(budget_id):

    budget_item = get_budget(budget_id)

    if budget_item is None:
        abort(404)

    month = budget_item["month"]

    delete_budget(budget_id)

    flash("Budget deleted successfully!", "success")

    return redirect(url_for("budget", month=month))


# =========================================
# AI Insights
# =========================================

@app.route("/insights")
def insights():

    return render_template("insights.html")


# =========================================
# Run Application
# =========================================

if __name__ == "__main__":

    print("Starting Personal Expense Manager...")

    app.run(debug=True)
