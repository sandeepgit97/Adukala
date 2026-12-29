# Adukala AI · അടുക്കള

Tell it what's in your kitchen. It tells you what you can cook, Kerala style.
A subscription web app built with **Python and Django**: 7 days free, then ₹100 a month. Final year BCA project.

## What it does

The modules below match the project abstract.

**User modules**
- **Registration / Login**: username and password. The free trial starts right away.
- **My Kitchen**: a saved list of what's at home, each with an optional expiry date.
- **Ingredient Entry**: type items in English, Malayalam or Hindi (about 400 names are understood), or load them from My Kitchen in one tap.
- **Kitchen Check**: flags spelling mistakes (with a one-tap fix), foreign ingredients, things that aren't food, duplicates and quantities that are too small.
- **Recipe Recommendations**: two groups. *Only with what you have* comes first, then *Add one or two things*, which shows exactly what's missing.
- **AI Chef**: Google Gemini (free tier) suggests more dishes. Every AI dish is checked again by the engine before it's shown.
- **Recipe Details**: time, servings, difficulty, ingredients in Malayalam (with Manglish and English underneath) and step by step method.
- **Recipe Customization**: change the servings (quantities scale), skip ingredients and keep notes. The saved version opens next time.
- **Favourites** and **Recipe History** (what was opened and how many times it was cooked).
- **Feedback**: rating and message from *My account*. The admin's reply shows there too.

**Additional services**
- **Smart Shopping List**: add the missing items of any recipe or of the whole week's plan. Same items are merged. Ticked items move into My Kitchen.
- **Expiry Management**: items expiring in 3 days are shown on top, and recipes that use them come first.
- **Meal Planner**: breakfast, lunch and dinner for each day of the week.
- **Ingredient Substitution**: onion for shallots is accepted automatically. For other missing items the recipe suggests a swap, for example potato for raw banana or tamarind for kudampuli.

**Admin modules** (`/admin-panel/`)
- **Login**: a separate admin login at `/admin-panel/`. There is exactly one admin account, set by `ADMIN_USERNAME` and `ADMIN_PASSWORD`.
- **Dashboard**: users, paying subscribers, revenue, searches, AI requests, new feedback, a sign-up chart and the most searched items.
- **User Management**: search and filter. Add 30 days, cancel a plan, restart or end a trial, block or delete.
- **Subscription Management**: change the monthly price and trial length, see active subscribers, trials ending soon, plans due for renewal and all payments.
- **Recipe Management**: add, edit, hide or delete recipes. Unknown ingredients are flagged. Changes reach users straight away.
- **Ingredient Management**: add or edit ingredients with Malayalam and Manglish names, other names people type, and swap ideas.
- **AI Monitoring**: requests per day, success rate, response time, how many AI dishes passed the engine's check, and a log of each request.
- **Feedback Management**: filter by status, reply and mark as resolved.
- **Reports**: totals for any date range, revenue by day, and CSV downloads (users, payments, searches, AI usage, feedback) that open in Excel.

`/django-admin/` is Django's built-in admin site, with every table. It opens only for the admin after logging in at `/admin-panel/`.

**Payments are in test mode.** "Pay ₹100" succeeds, "Simulate a failed payment" fails, and no real money moves. To take real money later, replace `checkout()` and `confirm()` in `kitchen/views.py` with Razorpay.

## Run it in PyCharm

You need Python 3.10 or newer.

1. Open the `adukala-ai` folder in PyCharm (*File > Open*).
2. When PyCharm offers to create a virtual environment from `requirements.txt`, click **OK**. If it doesn't, go to *Settings > Project > Python Interpreter > Add Interpreter > Virtualenv*.
3. Open PyCharm's **Terminal** and run:
   ```
   pip install -r requirements.txt
   python manage.py migrate
   python manage.py runserver
   ```
4. Open http://127.0.0.1:8000 to use the app. The admin panel has its own login at http://127.0.0.1:8000/admin-panel/ (on your laptop: username `adukala`, password `adukala-local`, unless you set others in `.env`).

On your laptop the data is kept in `db.sqlite3`. Delete that file and run `python manage.py migrate` again to start fresh.

To switch on the AI Chef, copy `.env.example` to `.env` and paste your Gemini key from https://aistudio.google.com/apikey

Live version: https://adukala-chi.vercel.app

Run the tests with:
```
python manage.py test
```

## Put it online (Vercel + Neon, both free)

1. **Upload to GitHub.** Create a repository and upload everything in this folder, except `db.sqlite3`, `.env` and any `venv` folder.
2. **Import into Vercel.** On https://vercel.com click *Add New > Project*, pick the repository and click *Deploy*. Vercel reads `requirements.txt` and `vercel.json` on its own.
3. **Add the database.** In the Vercel project open *Storage > Create Database > Neon* (free) and connect it. Vercel adds `DATABASE_URL` for you. The tables are created automatically the first time the site starts.
4. **Add settings.** Under *Settings > Environment Variables* add:
   - `DJANGO_SECRET_KEY`: any long random text, e.g. 50 random letters and numbers
   - `ADMIN_USERNAME`: the admin's username, e.g. `adukala`
   - `ADMIN_PASSWORD`: the admin's password (choose *Secret*). The admin signs in only at `/admin-panel/`. Nobody can sign up with that username, and no other account can be made admin.
   - `GEMINI_API_KEY`: your free Gemini key
   - The price and trial length can be changed later in *Admin panel > Subscription Management*.
5. **Redeploy.** Open *Deployments*, click the three dots on the latest one and choose *Redeploy*.
6. Open your `.vercel.app` link. The admin panel is at `/admin-panel/`.

## Project structure

```
adukala-ai/
├── manage.py                Django's command tool
├── requirements.txt         Python packages
├── adukala/                 Django project settings
│   ├── settings.py          Database, security and plan settings
│   ├── urls.py              Top-level URLs
│   └── wsgi.py              Entry point for the server
├── kitchen/                 The main Django app
│   ├── models.py            Database tables (see below)
│   ├── views.py             Pages and API: login, check, search, AI, payments
│   ├── views_user.py        My Kitchen, favourites, history, customization, shopping list, planner, feedback
│   ├── views_admin.py       Admin panel API: dashboard, users, subscriptions, recipes, ingredients, AI, feedback, reports
│   ├── urls.py              API URLs
│   ├── engine.py            The recommendation engine (the main logic)
│   ├── gemini.py            Google Gemini AI Chef
│   ├── admin.py             Tables shown in Django's built-in admin
│   ├── tests.py             28 tests
│   ├── data/ingredients.json   Ingredient dictionary with Malayalam, Manglish and Hindi names
│   ├── data/recipes.json       50 Kerala and Indian recipes (loaded into the database on first migrate)
│   ├── data/swaps.json         Ingredient swap ideas
│   └── migrations/          Database migrations
├── templates/               index.html (app) and admin_panel.html
├── static/                  CSS and JavaScript for the pages
├── api/index.py             Vercel runs this, it hands requests to Django
└── vercel.json              Vercel settings
```

## Database tables

| Table | What it stores |
|---|---|
| auth_user (Django) | username, name, hashed password, admin flag, joined date, last login |
| kitchen_profile | trial end date, plan end date, blocked flag, number of searches (one per user) |
| kitchen_payment | order id, user, amount, status (created, paid or failed), method, dates |
| kitchen_search | which ingredients each user searched for, and how many dishes were found |
| kitchen_sitesetting | plan price and trial length, changed from the admin panel |
| kitchen_recipe | recipes: names, region, time, ingredients, steps, shown or hidden |
| kitchen_ingredient | ingredients: English, Malayalam and Manglish names, other names, swaps |
| kitchen_kitchenitem | My Kitchen items with expiry dates |
| kitchen_favourite | saved recipes |
| kitchen_recipehistory | recipes opened and cooked, with counts |
| kitchen_recipecustomization | each user's servings, skipped items and notes for a recipe |
| kitchen_shoppingitem | shopping list items, which recipes need them, ticked or not |
| kitchen_mealplan | planned recipe for each day and meal |
| kitchen_feedback | rating, type, message, status and admin reply |
| kitchen_ailog | each AI Chef request: items, model, success, time taken, dishes kept |
| django_session (Django) | logged-in sessions |

## API

| Method | URL | What it does |
|---|---|---|
| GET | /api/auth/me | Who is logged in |
| POST | /api/auth/signup, /api/auth/login, /api/auth/logout, /api/auth/password | Accounts |
| POST | /api/check | Checks the typed items (spelling, not food, foreign, small quantity) |
| GET | /api/recipes | All recipes (trial or paid users only) |
| POST | /api/search | Recommended recipes for the typed items (trial or paid users only) |
| POST | /api/ai | AI Chef dishes, checked by the engine (trial or paid users only) |
| POST | /api/pay/checkout, /api/pay/confirm | Test payment |
| GET | /api/pay/history | The user's payments |
| GET, POST | /api/kitchen, /api/kitchen/add, /update, /delete | My Kitchen and expiry dates |
| GET, POST | /api/favourites, /api/favourites/toggle | Favourites |
| GET, POST | /api/history, /api/history/view, /api/history/cooked | Recipe history |
| POST | /api/custom/save | Recipe customization |
| GET, POST | /api/shopping, /add, /from-recipe, /toggle, /delete, /clear-done | Smart shopping list |
| GET, POST | /api/plan, /api/plan/set, /clear, /shopping | Meal planner |
| GET, POST | /api/feedback, /api/feedback/add | Feedback |
| GET | /api/admin/stats, /users, /subscriptions, /recipes, /ingredients, /ai, /feedback, /report | Admin panel data (admins only) |
| POST | /api/admin/update, /settings, /recipes/save, /recipes/action, /ingredients/save, /ingredients/delete, /feedback/reply | Admin actions (admins only) |
| GET | /api/admin/export/users (or payments, searches, ai, feedback) | CSV download (admins only) |

## How it works (for the viva)

1. **Accounts.** Django's built-in authentication stores passwords as salted PBKDF2 hashes, never as plain text. Sessions are kept in the database and sent as an HttpOnly cookie, which page scripts can't read.
2. **Plans.** Every user has a Profile with `trial_ends_at` and `plan_ends_at`. Status is worked out from them: *active* (paid), *trial*, *expired* or *blocked*. A payment adds 30 days on top of any time still left.
3. **Paywall on the server.** Recipes and matching live in Django, not in the browser. An expired user gets `402 Payment Required` from the API and the page shows the subscribe screen.
4. **Security basics.** Django's CSRF protection is on for every POST, the ORM protects against SQL injection, and admin URLs check `is_staff` on the server.
5. **Understanding the input** (`engine.py`). Each item is cleaned (lowercase, quantity removed, plural to singular) and looked up in the ingredient dictionary. The longest matching name wins.
6. **Kitchen check.** Unknown words go through the Levenshtein edit distance to catch spelling mistakes. Separate lists catch foreign items, non-food items and blocked words. The AI confirms words the dictionary doesn't know.
7. **Matching and ranking.** For each recipe the engine finds what you have, what is a kitchen basic, what is optional and what is missing. Some items can stand in for others, for example onion for shallots. Recipes with nothing missing come first, then those missing one or two items. Inside each group, dishes that use items about to expire come first, then dishes that use more of your items.
8. **Recipes in the database.** Recipes and ingredients are tables, so the admin can change them. The engine keeps a copy in memory and reloads it when a `data_version` number changes, which happens every time a recipe or ingredient is saved.
9. **Generative AI** (`gemini.py`). Gemini gets strict rules: Kerala first, Indian only, no foreign ingredients, Malayalam names, JSON output, strict safety filters. Its dishes go through the same matching engine before they're shown. Every request is logged for AI Monitoring.

## Ideas to extend it

- Real payments with Razorpay (UPI, cards) and automatic monthly renewal
- Email or WhatsApp reminder a day before the trial ends or before an item expires
- Steps in Malayalam as well as English
- Voice input for ingredients in Malayalam
