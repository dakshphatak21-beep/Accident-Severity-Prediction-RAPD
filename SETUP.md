# RAPD: Accident Severity Prediction. Setup guide

RAPD predicts how severe an accident would be (levels 1 to 4) from the weather, road features, location and time of day. It also gives a 0 to 100 risk score and a weekday by hour heatmap. Users can log in, save predictions, add notes to them and delete them. Admins get a usage dashboard.

**Stack:** FastAPI (backend), MySQL (database), LightGBM (model), plain HTML, CSS and JavaScript (website), Render (hosting).

## 1. Project files

Keep all of these in the same folder of the repository:

| File | What it does |
|---|---|
| `main.py` | FastAPI app: `/predict`, `/heatmap`, `/health`, and it also serves the website |
| `auth.py` | Signup, login, saved history (create, read, update note, delete) and admin routes (MySQL) |
| `severity_model.pkl` | Trained LightGBM model and its feature list |
| `index.html`, `style.css`, `script.js` | The website |
| `requirements.txt` | Python packages |

The website is served by FastAPI itself, so one link opens everything:

- `/` is the website
- `/docs` is the interactive API documentation
- `/api` returns a small JSON message that the API is running

## 2. Run it on your own computer

    pip install -r requirements.txt
    uvicorn main:app --reload

Open http://127.0.0.1:8000. Without a database the prediction and heatmap still work, but login and history return "Database is not configured".

## 3. MySQL database

Render does not host MySQL, so use an outside MySQL provider (several offer a free tier, for example Aiven, TiDB Cloud or Railway; check their current terms). Create a database and copy its connection details.

A MySQL on your own computer (XAMPP etc.) works for local testing only, because Render cannot reach it.

The tables are created automatically on first use:

- `users`: name, email, password (stored only as a bcrypt hash, never in plain text), role (`user` or `admin`), created date.
- `predictions`: city, date, hour, severity, probabilities, weather and road details, an optional note, created date. Each row belongs to one user.

If you already had tables from an older version, the new `role` and `note` columns are added automatically. Nothing is deleted.

## 4. Environment variables

Set these on Render under Service, then Environment. Never put them in the code.

| Variable | Required | Meaning |
|---|---|---|
| `DATABASE_URL` | yes* | `mysql+pymysql://USER:PASSWORD@HOST:PORT/DATABASE` |
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | yes* | Use these instead of `DATABASE_URL` if the password has special characters |
| `JWT_SECRET` | yes | A long random string. Generate one with `python -c "import secrets; print(secrets.token_hex(32))"` |
| `ADMIN_EMAIL` | no | The email address that becomes an admin when it signs up |
| `DB_SSL` | no | Set to `1` if your provider needs an encrypted connection |
| `DB_SSL_CA` | no | Path to the provider's CA certificate, to also verify the server |

*Use either `DATABASE_URL` or the separate `DB_*` settings.

## 5. Deploy on Render

1. Push the repository to GitHub.
2. In Render, create a **Web Service** from the repository.
3. Build command: `pip install -r requirements.txt`
4. Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
5. Add the environment variables from section 4, then deploy.
6. Render redeploys automatically on every push to GitHub.

Check it:

- Open your Render link. The website should load.
- Open `/docs`. You should see the routes listed in section 7.
- The free tier sleeps when idle, so the first request can take up to a minute.

## 6. Roles: user and admin

| Role | Can do |
|---|---|
| User | Sign up, log in, make predictions, save them to history, add or edit a note, delete their own saved predictions |
| Admin | Everything a user can do, plus the Admin section (total users, total saved predictions, severity breakdown, recent predictions) and editing or deleting any saved prediction |

Who the app is for: drivers checking a place and time, traffic police and emergency services planning around risky conditions, and admins who monitor usage.

**Making an admin:** set `ADMIN_EMAIL` on Render to your email, redeploy, then sign up with that email. The account is created as an admin.

If that account already exists, change its role once in MySQL:

    UPDATE users SET role = 'admin' WHERE email = 'you@example.com';

## 7. API routes

| Route | Who | Purpose |
|---|---|---|
| `POST /predict` | anyone | Severity level, probabilities, risk score |
| `POST /heatmap` | anyone | Risk scores for all 7 days by 24 hours |
| `GET /health` | anyone | Server and model status |
| `POST /auth/signup` | anyone | Create an account |
| `POST /auth/login` | anyone | Log in and receive a token |
| `GET /auth/me` | logged in | Current user and role |
| `POST /history` | logged in | Save a prediction |
| `GET /history` | logged in | List your saved predictions |
| `PUT /history/{id}` | owner or admin | Update the note on a saved prediction |
| `DELETE /history/{id}` | owner or admin | Delete a saved prediction |
| `GET /admin/stats` | admin | Usage statistics |

Login lasts 7 days and is kept in the browser (localStorage). Log out clears it.

## 8. About the model

- Trained on a large sample of the US Accidents dataset with LightGBM, after comparing XGBoost and Random Forest.
- Inputs: latitude and longitude, weather (temperature, humidity, pressure, visibility, wind, precipitation), 12 road features, hour, day of week, month, night and adverse weather.
- Fields that are only known after an accident, such as how much road it affected, are not used, so the model only sees information available beforehand.
- Most accidents in the data are level 2, so the model is strongest there and weaker on the rare levels 1 and 4.
- It was trained on US accidents, so results for other countries are only a rough guide.

## 9. Known limits

- Not included: email verification, password reset, rate limiting on login attempts.
- CORS currently allows all origins. For stricter use, replace `"*"` in `allow_origins` in `main.py` with your site's address.
- `/predict` and `/heatmap` are open to everyone, so the site works without logging in.
