# Beauty Matters

A university System Security project: a skincare community web application
built with Python, Flask and MySQL. It includes password-based login, emailed
one-time codes, a personal keyword, password recovery, account lockout,
role-based admin access and activity logging.

## Local setup

1. Start MySQL in XAMPP (or use a local MySQL server).
2. Open PowerShell in this project folder and create the environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   Copy-Item .env.example .env
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

3. Open `.env` locally. Set `FLASK_SECRET_KEY` to the generated value, configure
   your database connection and provide your own SMTP email and app password.
   The SMTP account is required for emailed login and recovery codes. For Gmail,
   use an app password if supported by your account rather than your normal password.
   Never commit your populated `.env`.
4. To create an admin, optionally fill `ADMIN_EMAIL`, `ADMIN_PASSWORD` (at least
   eight characters) and `ADMIN_KEYWORD` with your own private values before
   running setup. There is no built-in admin account. Setup does not overwrite
   passwords or promote an existing user. After creation, you can clear the three
   admin variables from `.env`.
5. Initialize the database and run the application:

   ```powershell
   python database.py
   python app.py
   ```

6. Open http://127.0.0.1:5000. The optional Windows launcher `run_project.bat`
   can be used after local configuration.

## Security and publishing

All credentials and the session signing key must be supplied locally.
Only the empty `.env.example` template belongs in version control. The
`.gitignore` excludes populated environment files, caches, virtual environments
and database dumps. If you reuse an old database, remove old demo accounts
or rotate their passwords and keywords separately; changing the source does
not change existing database records. Rotate any credentials exposed in an
older project copy, especially SMTP app passwords.

This is a local educational project, not a production security audit.
Debug mode is disabled by default. For HTTPS deployments, set
`SESSION_COOKIE_SECURE=true` and review security and deployment configuration.
