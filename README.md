# Personal Expense Manager

A Flask and SQLite web application for tracking personal income, expenses, and monthly budgets.

## Features
- User registration, login, and account-specific records
- Add, edit, delete, and filter transactions
- Dashboard summaries and spending charts
- Monthly category budgets with usage alerts
- AI Spending Insights powered by DeepSeek, with a local rule-based fallback

## Setup
1. Install Python 3.10 or later.
2. Open a terminal in the project folder.
3. Create and activate a virtual environment (recommended).
4. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

5. Create a `.env` file in the **same folder as `app.py`**. Add:

   ```env
   SECRET_KEY=replace_with_a_long_random_secret
   DEEPSEEK_API_KEY=your_deepseek_api_key
   DEEPSEEK_BASE_URL=https://api.deepseek.com
   DEEPSEEK_MODEL=deepseek-flash
   ```

6. Start the app:

   ```bash
   python app.py
   ```

7. Open http://127.0.0.1:5000 in your browser.

## AI Insights
Open **AI Insights** and select **Generate Insights**. When `DEEPSEEK_API_KEY` is configured, the app sends aggregated financial figures (monthly totals, category totals, recent monthly totals, and budget usage) to DeepSeek. It does not send the user's username, email, password, or individual transaction descriptions. If the API key is missing or the service fails, local analysis is displayed instead.

Keep `.env` private. Do not upload it, share it, or commit it to version control.
