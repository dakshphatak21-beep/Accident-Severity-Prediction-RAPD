# Severity AI: login + MySQL setup

What you get
- `frontend/`  the same site, now with a login/signup screen, a Log out button, a "Save to my history" button and a History section.
- `backend/`   `auth.py` (signup, login, session check, history), `requirements-additions.txt`, `schema.sql`.

What gets stored in MySQL
- `users`: name, email, password (stored only as a bcrypt hash, never in plain text), created date.
- `predictions`: the predictions a user chooses to save (city, date, hour, severity, probabilities, weather, road features).

## 1. Get a MySQL database
Render does not host MySQL, so use an outside MySQL provider (several offer a free tier, for example Aiven, TiDB Cloud or Railway; check their current terms). Create a database and copy its connection details. Build one URL from them:

    mysql+pymysql://USER:PASSWORD@HOST:PORT/DATABASE

If the provider requires SSL (most cloud ones do), also set `DB_SSL=1`.
A MySQL on your own computer (XAMPP etc.) works for local testing only, because Render cannot reach it.

## 2. Add the backend code
1. Copy `backend/auth.py` next to your `main.py`.
2. Add the lines from `backend/requirements-additions.txt` to your `requirements.txt`.
3. In `main.py` add:

       from auth import router as auth_router
       app.include_router(auth_router)

4. Make sure CORS allows the Authorization header (needed for login):

       from fastapi.middleware.cors import CORSMiddleware
       app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

   For production, replace `"*"` in allow_origins with your website's address.

## 3. Set environment variables on Render
Service > Environment:
- `DATABASE_URL`  the URL from step 1
- `JWT_SECRET`    a long random string. Generate one with: `python -c "import secrets; print(secrets.token_hex(32))"`
- `DB_SSL`        `1` (only if your provider needs SSL)

Then redeploy. The tables are created automatically on the first signup/login. (`schema.sql` is only there if you prefer to create them by hand.)

Check: open `https://YOUR-API.onrender.com/docs`. You should now see `/auth/signup`, `/auth/login`, `/auth/me` and `/history`.

## 4. Frontend
`frontend/script.js` already points at `https://accident-severity-prediction-rapd.onrender.com`. Host the three files in `frontend/` anywhere (or just open `index.html`).

## Optional: require login for /predict too
In the file that defines `/predict`:

    from fastapi import Depends
    from auth import current_user

    @app.post("/predict")
    def predict(data: AccidentData, user = Depends(current_user)):
        ...

The page already sends the login token with its requests to /history; you would also need to send it with the /predict request in `script.js` (add `Authorization: "Bearer "+TOKEN` to its headers).

## Notes
- Login lasts 7 days and is kept in the browser (localStorage). Log out clears it.
- Not included: email verification, password reset, rate limiting on login attempts. Worth adding before real public use.
