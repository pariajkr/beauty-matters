from flask import Flask, request, redirect, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
from functools import wraps
from html import escape
import pymysql
import secrets
import smtplib
from email.message import EmailMessage

from email_config import SMTP_SERVER, SMTP_PORT, SMTP_EMAIL, SMTP_PASSWORD
from config import DB_HOST, DB_USER, DB_PASSWORD, DB_NAME, DB_PORT, SESSION_SECRET, COOKIE_SECURE

app = Flask(__name__, static_folder="css", static_url_path="/static")
if len(SESSION_SECRET) < 32:
    raise RuntimeError("Set FLASK_SECRET_KEY to a randomly generated secret of at least 32 characters.")
app.secret_key = SESSION_SECRET
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = COOKIE_SECURE
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(minutes=20)



def get_db():
    return pymysql.connect(
        host=DB_HOST,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        port=DB_PORT,
        cursorclass=pymysql.cursors.DictCursor
    )


def fetch_one(sql, data=()):
    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute(sql, data)
            return cursor.fetchone()
    finally:
        db.close()


def fetch_all(sql, data=()):
    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute(sql, data)
            return cursor.fetchall()
    finally:
        db.close()


def save(sql, data=()):
    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute(sql, data)
        db.commit()
    finally:
        db.close()


def add_log(user_id, action):
    try:
        save("INSERT INTO logs(user_id, action) VALUES(%s, %s)", (user_id, action))
    except Exception:
        pass


def current_user():
    if "user_id" not in session:
        return None
    return fetch_one("SELECT * FROM users WHERE id=%s", (session["user_id"],))


def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please login first.", "error")
            return redirect("/login")
        return function(*args, **kwargs)
    return wrapper


def admin_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if session.get("role") != "admin":
            flash("Admin access only.", "error")
            return redirect("/home")
        return function(*args, **kwargs)
    return wrapper


def message_html():
    messages = session.pop("_flashes", [])
    html = ""
    for category, text in messages:
        html += f'<div class="message {escape(category)}">{escape(text)}</div>'
    return html


def layout(title, content):
    if session.get("user_id"):
        nav = '<a href="/home">Home</a><a href="/feed">Feed</a>'
        if session.get("role") == "admin":
            nav += '<a href="/admin">Admin</a>'
        nav += '<a href="/logout">Logout</a>'
    else:
        nav = '<a href="/login">Login</a><a href="/register">Register</a>'

    with open("frontend/base.html", "r", encoding="utf-8") as file:
        html = file.read()

    html = html.replace("__TITLE__", escape(title))
    html = html.replace("__NAV__", nav)
    html = html.replace("__MESSAGES__", message_html())
    html = html.replace("__CONTENT__", content)
    return html


def text_input(label, name, input_type="text", value=""):
    return f'''
    <label for="{escape(name)}">{escape(label)}</label>
    <input id="{escape(name)}" type="{escape(input_type)}" name="{escape(name)}" value="{escape(value)}" required>
    '''


def category_options():
    return [
        ("routine", "Routine"),
        ("product review", "Product Review"),
        ("acne care", "Acne Care"),
        ("sun protection", "Sun Protection"),
        ("sensitive skin", "Sensitive Skin"),
        ("general tip", "General Tip")
    ]


def category_select(selected="routine"):
    selected = selected or "routine"
    html = '<label for="category">Category</label><select id="category" name="category">'
    for value, label in category_options():
        selected_text = " selected" if value == selected else ""
        html += f'<option value="{escape(value)}"{selected_text}>{escape(label)}</option>'
    html += '</select>'
    return html


def category_filter_select(selected="all"):
    html = '<label for="category">Category Filter</label><select id="category" name="category">'
    selected_text = " selected" if selected == "all" else ""
    html += f'<option value="all"{selected_text}>All Categories</option>'

    for value, label in category_options():
        selected_text = " selected" if value == selected else ""
        html += f'<option value="{escape(value)}"{selected_text}>{escape(label)}</option>'

    html += '</select>'
    return html


def valid_category(value):
    values = [item[0] for item in category_options()]
    if value in values:
        return value
    return "routine"


def simple_keyword(keyword):
    clean = keyword.strip().lower()
    weak_words = ["1234", "12345", "123456", "password", "admin", "keyword", "birthday", "name", "test", "qwerty"]
    return len(clean) < 4 or clean in weak_words or clean.isdigit()


def send_email(to_email, code, subject):
    if not SMTP_EMAIL or not SMTP_PASSWORD:
        print("SMTP is not configured. Set SMTP_EMAIL and SMTP_PASSWORD locally.")
        return False
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = SMTP_EMAIL
    message["To"] = to_email
    message.set_content(f"Your Beauty Matters security code is: {code}\n\nThis code is valid for 1 minute.")

    try:
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=15)
        server.starttls()
        server.login(SMTP_EMAIL, SMTP_PASSWORD)
        server.send_message(message)
        server.quit()
        return True
    except Exception as error:
        print("Email delivery failed. Check local SMTP configuration.")
        return False


def active_code(user_id, purpose):
    code = fetch_one(
        """
        SELECT * FROM codes
        WHERE user_id=%s AND purpose=%s AND used=FALSE AND expires_at > NOW()
        ORDER BY id DESC
        LIMIT 1
        """,
        (user_id, purpose)
    )
    return code is not None


def create_and_send_code(user, purpose, subject):
    if active_code(user["id"], purpose):
        return "active"

    code = str(secrets.randbelow(900000) + 100000)

    if not send_email(user["email"], code, subject):
        return "failed"

    save("UPDATE codes SET used=TRUE WHERE user_id=%s AND purpose=%s AND used=FALSE", (user["id"], purpose))
    save(
        """
        INSERT INTO codes(user_id, code_hash, purpose, expires_at, used)
        VALUES(%s, %s, %s, %s, FALSE)
        """,
        (user["id"], generate_password_hash(code), purpose, datetime.now() + timedelta(minutes=1))
    )
    return "sent"


def verify_saved_code(user_id, purpose, entered_code):
    saved_code = fetch_one(
        """
        SELECT * FROM codes
        WHERE user_id=%s AND purpose=%s AND used=FALSE
        ORDER BY id DESC
        LIMIT 1
        """,
        (user_id, purpose)
    )

    if not saved_code:
        return False, "No active code found."

    if datetime.now() > saved_code["expires_at"]:
        return False, "Code expired."

    if not check_password_hash(saved_code["code_hash"], entered_code):
        return False, "Wrong code."

    save("UPDATE codes SET used=TRUE WHERE id=%s", (saved_code["id"],))
    return True, "Code accepted."


@app.route("/")
def index():
    if session.get("user_id"):
        return redirect("/home")

    content = '''
    <section class="hero">
        <h1>Share. Learn. <span>Glow Together.</span></h1>
        <p>A gentle skincare community where people share real routines, product experiences, and useful tips.</p>
        <div class="hero-actions">
            <a class="button" href="/register">Join the Community</a>
            <a class="button secondary" href="/login">Login</a>
        </div>
    </section>
    '''
    return layout("Beauty Matters", content)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not name or not email or not password:
            flash("Please fill all fields.", "error")
            return redirect("/register")

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return redirect("/register")

        if len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
            return redirect("/register")

        existing_user = fetch_one("SELECT id FROM users WHERE email=%s", (email,))
        if existing_user:
            flash("This email is already registered.", "error")
            return redirect("/register")

        session["pending_register"] = {
            "name": name,
            "email": email,
            "password_hash": generate_password_hash(password)
        }
        return redirect("/register-keyword")

    content = f'''
    <section class="card narrow">
        <h2>Register</h2>
        <form method="post">
            {text_input("Name", "name")}
            {text_input("Email", "email", "email")}
            {text_input("Password", "password", "password")}
            {text_input("Confirm Password", "confirm_password", "password")}
            <button type="submit">Continue</button>
        </form>
    </section>
    '''
    return layout("Register", content)


@app.route("/register-keyword", methods=["GET", "POST"])
def register_keyword():
    if "pending_register" not in session:
        return redirect("/register")

    if request.method == "POST":
        keyword = request.form.get("keyword", "").strip().lower()

        if simple_keyword(keyword):
            flash("Choose a stronger personal keyword.", "error")
            return redirect("/register-keyword")

        data = session["pending_register"]
        save(
            """
            INSERT INTO users(name, email, password_hash, keyword_hash, role)
            VALUES(%s, %s, %s, %s, 'user')
            """,
            (data["name"], data["email"], data["password_hash"], generate_password_hash(keyword))
        )
        session.pop("pending_register", None)
        flash("Account created. You can login now.", "success")
        return redirect("/login")

    content = '''
    <section class="card narrow">
        <h2>Personal Keyword</h2>
        <p class="small">Choose a private keyword that you can remember. It will be used as the final login step. Do not use simple or predictable information such as your name, birthday, phone number, or 1234.</p>
        <form method="post">
            <label for="keyword">Personal Keyword</label>
            <input id="keyword" type="password" name="keyword" required>
            <button type="submit">Create Account</button>
        </form>
    </section>
    '''
    return layout("Personal Keyword", content)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = fetch_one("SELECT * FROM users WHERE email=%s", (email,))

        if user and user.get("locked_until"):
            if datetime.now() < user["locked_until"]:
                flash("Your account is locked for 10 minutes because of too many wrong login attempts.", "error")
                return redirect("/login")
            else:
                save(
                    "UPDATE users SET failed_login_count=0, locked_until=NULL WHERE id=%s",
                    (user["id"],)
                )
                user["failed_login_count"] = 0
                user["locked_until"] = None

        if not user or not check_password_hash(user["password_hash"], password):
            if user:
                failed_count = (user.get("failed_login_count") or 0) + 1

                if failed_count >= 3:
                    locked_until = datetime.now() + timedelta(minutes=10)
                    save(
                        """
                        UPDATE users
                        SET failed_login_count=%s, locked_until=%s
                        WHERE id=%s
                        """,
                        (failed_count, locked_until, user["id"])
                    )
                    flash("Too many wrong login attempts. Your account is locked for 10 minutes.", "error")
                    return redirect("/login")

                save(
                    "UPDATE users SET failed_login_count=%s WHERE id=%s",
                    (failed_count, user["id"])
                )

                attempts_left = 3 - failed_count
                flash(f"Wrong email or password. {attempts_left} attempt(s) left.", "error")
                return redirect("/login")

            flash("Wrong email or password.", "error")
            return redirect("/login")

        save(
            "UPDATE users SET failed_login_count=0, locked_until=NULL WHERE id=%s",
            (user["id"],)
        )

        result = create_and_send_code(user, "login", "Beauty Matters login code")

        if result == "failed":
            flash("Code was not sent. Check your local SMTP settings.", "error")
            return redirect("/login")

        if result == "active":
            flash("A valid code was already sent. Please check your email.", "success")
        else:
            flash("Security code sent to your email.", "success")

        session["login_user_id"] = user["id"]
        session["login_step"] = "code"
        return redirect("/verify-code")

    content = f'''
    <section class="card narrow">
        <h2>Login</h2>
        <form method="post">
            {text_input("Email", "email", "email")}
            {text_input("Password", "password", "password")}
            <button type="submit">Login</button>
        </form>
        <p><a href="/forgot-password">Forgot password?</a></p>
    </section>
    '''
    return layout("Login", content)


@app.route("/verify-code", methods=["GET", "POST"])
def verify_code():
    if session.get("login_step") != "code":
        return redirect("/login")

    if request.method == "POST":
        entered_code = request.form.get("code", "").strip()
        ok, message = verify_saved_code(session["login_user_id"], "login", entered_code)

        if not ok:
            flash(message, "error")
            return redirect("/verify-code")

        session["login_step"] = "keyword"
        return redirect("/verify-keyword")

    content = '''
    <section class="card narrow">
        <h2>Security Code</h2>
        <p class="small">Enter the 6-digit code sent to your email. It is valid for 1 minute.</p>
        <form method="post">
            <label for="code">Code</label>
            <input id="code" type="text" name="code" maxlength="6" required>
            <button type="submit">Verify code</button>
        </form>
        <form method="post" action="/resend-code">
            <button class="secondary" type="submit">Resend code</button>
        </form>
    </section>
    '''
    return layout("Security Code", content)


@app.route("/resend-code", methods=["POST"])
def resend_code():
    if session.get("login_step") != "code":
        return redirect("/login")

    user = fetch_one("SELECT * FROM users WHERE id=%s", (session["login_user_id"],))
    if not user:
        return redirect("/login")

    result = create_and_send_code(user, "login", "Beauty Matters login code")

    if result == "active":
        flash("A valid code was already sent. Please wait until it expires.", "success")
    elif result == "sent":
        flash("New code sent to your email.", "success")
    else:
        flash("Code was not sent. Check your local SMTP settings.", "error")

    return redirect("/verify-code")


@app.route("/verify-keyword", methods=["GET", "POST"])
def verify_keyword():
    if session.get("login_step") != "keyword":
        return redirect("/login")

    user = fetch_one("SELECT * FROM users WHERE id=%s", (session["login_user_id"],))
    if not user:
        return redirect("/login")

    if request.method == "POST":
        keyword = request.form.get("keyword", "").strip().lower()

        if not check_password_hash(user["keyword_hash"], keyword):
            flash("Wrong personal keyword.", "error")
            return redirect("/verify-keyword")

        session.clear()
        session.permanent = True
        session["user_id"] = user["id"]
        session["role"] = user["role"]
        add_log(user["id"], "login")
        return redirect("/home")

    content = '''
    <section class="card narrow">
        <h2>Personal Keyword</h2>
        <p class="small">Enter the private keyword you created during registration. If you forgot it, you can reset it after confirming your password.</p>
        <form method="post">
            <label for="keyword">Personal Keyword</label>
            <input id="keyword" type="password" name="keyword" required>
            <button type="submit">Continue</button>
        </form>
        <p><a href="/forgot-keyword">Forgot personal keyword?</a></p>
    </section>
    '''
    return layout("Personal Keyword", content)


@app.route("/forgot-keyword", methods=["GET", "POST"])
def forgot_keyword():
    if session.get("login_step") != "keyword" or "login_user_id" not in session:
        return redirect("/login")

    user = fetch_one("SELECT * FROM users WHERE id=%s", (session["login_user_id"],))
    if not user:
        return redirect("/login")

    if request.method == "POST":
        password = request.form.get("password", "")

        if not check_password_hash(user["password_hash"], password):
            flash("Wrong password.", "error")
            return redirect("/forgot-keyword")

        session["keyword_reset_allowed"] = True
        return redirect("/new-keyword")

    content = f'''
    <section class="card narrow">
        <h2>Reset Personal Keyword</h2>
        <p class="small">First confirm your account password. After that, you can create a new personal keyword.</p>
        <form method="post">
            {text_input("Password", "password", "password")}
            <button type="submit">Continue</button>
        </form>
    </section>
    '''
    return layout("Reset Personal Keyword", content)


@app.route("/new-keyword", methods=["GET", "POST"])
def new_keyword():
    if not session.get("keyword_reset_allowed") or "login_user_id" not in session:
        return redirect("/login")

    if request.method == "POST":
        keyword = request.form.get("keyword", "").strip().lower()

        if simple_keyword(keyword):
            flash("Do not use simple words, birthday, phone number, or 1234.", "error")
            return redirect("/new-keyword")

        save(
            "UPDATE users SET keyword_hash=%s WHERE id=%s",
            (generate_password_hash(keyword), session["login_user_id"])
        )
        session.pop("keyword_reset_allowed", None)
        flash("Personal keyword updated. Continue login with your new keyword.", "success")
        return redirect("/verify-keyword")

    content = '''
    <section class="card narrow">
        <h2>New Personal Keyword</h2>
        <p class="small">Choose a new private keyword. Do not use simple or predictable information such as your name, birthday, phone number, or 1234.</p>
        <form method="post">
            <label for="keyword">New Personal Keyword</label>
            <input id="keyword" type="password" name="keyword" required>
            <button type="submit">Save Keyword</button>
        </form>
    </section>
    '''
    return layout("New Personal Keyword", content)


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = fetch_one("SELECT * FROM users WHERE email=%s", (email,))

        if not user:
            flash("If the email exists, a recovery code will be sent.", "success")
            return redirect("/forgot-password")

        result = create_and_send_code(user, "recovery", "Beauty Matters password recovery code")

        if result == "failed":
            flash("Recovery code was not sent. Check your local SMTP settings.", "error")
            return redirect("/forgot-password")

        session["reset_user_id"] = user["id"]
        session["reset_step"] = "code"
        flash("Recovery code sent to your email.", "success")
        return redirect("/reset-code")

    content = f'''
    <section class="card narrow">
        <h2>Forgot Password</h2>
        <form method="post">
            {text_input("Email", "email", "email")}
            <button type="submit">Send Code</button>
        </form>
    </section>
    '''
    return layout("Forgot Password", content)


@app.route("/reset-code", methods=["GET", "POST"])
def reset_code():
    if session.get("reset_step") != "code":
        return redirect("/forgot-password")

    if request.method == "POST":
        entered_code = request.form.get("code", "").strip()
        ok, message = verify_saved_code(session["reset_user_id"], "recovery", entered_code)

        if not ok:
            flash(message, "error")
            return redirect("/reset-code")

        session["reset_step"] = "password"
        return redirect("/reset-password")

    content = '''
    <section class="card narrow">
        <h2>Recovery Code</h2>
        <form method="post">
            <label for="code">Code</label>
            <input id="code" type="text" name="code" maxlength="6" required>
            <button type="submit">Verify Code</button>
        </form>
    </section>
    '''
    return layout("Recovery Code", content)


@app.route("/reset-password", methods=["GET", "POST"])
def reset_password():
    if session.get("reset_step") != "password":
        return redirect("/forgot-password")

    user = fetch_one("SELECT * FROM users WHERE id=%s", (session["reset_user_id"],))
    if not user:
        return redirect("/forgot-password")

    if request.method == "POST":
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return redirect("/reset-password")

        if len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
            return redirect("/reset-password")

        if check_password_hash(user["password_hash"], password):
            flash("You cannot use your old password again.", "error")
            return redirect("/reset-password")

        save("UPDATE users SET password_hash=%s WHERE id=%s", (generate_password_hash(password), user["id"]))
        session.pop("reset_user_id", None)
        session.pop("reset_step", None)
        flash("Password updated. You can login now.", "success")
        return redirect("/login")

    content = f'''
    <section class="card narrow">
        <h2>New Password</h2>
        <form method="post">
            {text_input("New Password", "password", "password")}
            {text_input("Confirm New Password", "confirm_password", "password")}
            <button type="submit">Update Password</button>
        </form>
    </section>
    '''
    return layout("New Password", content)


@app.route("/home")
@login_required
def home():
    user = current_user()
    search = request.args.get("search", "").strip()
    category_filter = request.args.get("category", "all").strip().lower()

    if category_filter != "all":
        category_filter = valid_category(category_filter)

    results_html = ""
    posts = []

    if search or category_filter != "all":
        query = "%" + search + "%"

        if category_filter == "all":
            posts = fetch_all(
                """
                SELECT posts.id, posts.user_id, posts.text, posts.category, posts.admin_note, posts.created_at, users.name
                FROM posts
                JOIN users ON posts.user_id = users.id
                WHERE posts.text LIKE %s OR users.name LIKE %s OR posts.category LIKE %s
                ORDER BY posts.id DESC
                """,
                (query, query, query)
            )
        else:
            posts = fetch_all(
                """
                SELECT posts.id, posts.user_id, posts.text, posts.category, posts.admin_note, posts.created_at, users.name
                FROM posts
                JOIN users ON posts.user_id = users.id
                WHERE posts.category=%s
                AND (posts.text LIKE %s OR users.name LIKE %s OR posts.category LIKE %s)
                ORDER BY posts.id DESC
                """,
                (category_filter, query, query, query)
            )

        if posts:
            for post in posts:
                actions = ""
                note_html = ""

                if post["user_id"] == user["id"]:
                    actions = f"""
                    <div class="post-actions">
                        <a class="button small-button secondary" href="/edit-post/{post["id"]}">Edit</a>
                    </div>
                    """

                if post.get("admin_note"):
                    note_html = f"""
                    <div class="admin-note">
                        <strong>Admin note:</strong>
                        <p>{escape(post["admin_note"])}</p>
                    </div>
                    """

                results_html += f"""
                <article class="post">
                    <header>
                        <strong>{escape(post["name"])}</strong>
                        <span>{post["created_at"]}</span>
                    </header>

                    <div class="post-tags">
                        <span>{escape(post["category"] or "routine")}</span>
                    </div>

                    <p>{escape(post["text"])}</p>
                    {note_html}
                    {actions}
                </article>
                """
        else:
            results_html = '<p class="small">No result found.</p>'
    else:
        results_html = '<p class="small">Type a word or choose a category to search skincare stories and community posts.</p>'

    community_posts = fetch_all(
        """
        SELECT posts.id, posts.user_id, posts.text, posts.category, posts.admin_note, posts.created_at, users.name
        FROM posts
        JOIN users ON posts.user_id = users.id
        ORDER BY posts.id DESC
        """
    )

    community_items = ""

    for post in community_posts:
        actions = ""
        note_html = ""

        if post.get("admin_note"):
            note_html = f"""
            <div class="admin-note">
                <strong>Admin note:</strong>
                <p>{escape(post["admin_note"])}</p>
            </div>
            """

        if post["user_id"] == user["id"]:
            actions = f"""
            <div class="post-actions">
                <a class="button small-button secondary" href="/edit-post/{post["id"]}">Edit</a>

                <form method="post" action="/delete-my-post/{post["id"]}">
                    <button class="danger small-button" type="submit">Delete</button>
                </form>
            </div>
            """

        community_items += f"""
        <article class="post">
            <header>
                <strong>{escape(post["name"])}</strong>
                <span>{post["created_at"]}</span>
            </header>

            <div class="post-tags">
                <span>{escape(post["category"] or "routine")}</span>
            </div>

            <p>{escape(post["text"])}</p>
            {note_html}
            {actions}
        </article>
        """

    if not community_items:
        community_items = '<p class="small">No community posts yet.</p>'

    content = f"""
    <section class="card">
        <h2>Home</h2>
        <p class="small">Welcome {escape(user["name"])}. Search skincare routines, product experiences, and community notes.</p>

        <form class="search-form" method="get" action="/home">
            <input type="text" name="search" placeholder="Search here..." value="{escape(search)}">
            {category_filter_select(category_filter)}
            <button type="submit">Search</button>
        </form>
    </section>

    <section class="card">
        <h2>Search Results</h2>
        {results_html}
    </section>

    <section class="card community-home-card">
        <h2>Community Posts</h2>
        {community_items}
    </section>
    """
    return layout("Home", content)



@app.route("/feed", methods=["GET", "POST"])
@login_required
def feed():
    user = current_user()

    if request.method == "POST":
        text = request.form.get("text", "").strip()
        category = request.form.get("category", "routine").strip().lower()
        category = valid_category(category)

        if text:
            save(
                """
                INSERT INTO posts(user_id, text, category)
                VALUES(%s, %s, %s)
                """,
                (user["id"], text[:500], category)
            )
            add_log(user["id"], "post created")

        return redirect("/feed")

    my_posts = fetch_all(
        """
        SELECT posts.id, posts.user_id, posts.text, posts.category, posts.admin_note, posts.created_at, users.name
        FROM posts
        JOIN users ON posts.user_id = users.id
        WHERE posts.user_id=%s
        ORDER BY posts.id DESC
        """,
        (user["id"],)
    )

    my_post_items = ""

    for post in my_posts:
        note_html = ""

        if post.get("admin_note"):
            note_html = f"""
            <div class="admin-note">
                <strong>Admin note:</strong>
                <p>{escape(post["admin_note"])}</p>
            </div>
            """

        my_post_items += f"""
        <article class="post my-post">
            <header>
                <strong>{escape(post["name"])}</strong>
                <span>{post["created_at"]}</span>
            </header>

            <div class="post-tags">
                <span>{escape(post["category"] or "routine")}</span>
            </div>

            <p>{escape(post["text"])}</p>
            {note_html}

            <div class="post-actions">
                <a class="button small-button secondary" href="/edit-post/{post["id"]}">Edit</a>

                <form method="post" action="/delete-my-post/{post["id"]}">
                    <button class="danger small-button" type="submit">Delete</button>
                </form>
            </div>
        </article>
        """

    if not my_post_items:
        my_post_items = '<p class="small">You have not written any messages yet.</p>'

    content = f"""
    <section class="feed-layout">
        <section class="card feed-left">
            <h2>Hello {escape(user["name"])}</h2>

            <form method="post">
                {category_select("routine")}

                <label for="text">Your message</label>
                <textarea id="text" name="text" required></textarea>

                <button type="submit">Post</button>
            </form>
        </section>

        <section class="card feed-right">
            <h2>My Messages</h2>
            <p class="small">This section shows only the messages created by your account.</p>
            {my_post_items}
        </section>
    </section>
    """
    return layout("Feed", content)


@app.route("/edit-post/<int:post_id>", methods=["GET", "POST"])
@login_required
def edit_post(post_id):
    user = current_user()

    post = fetch_one(
        "SELECT * FROM posts WHERE id=%s AND user_id=%s",
        (post_id, user["id"])
    )

    if not post:
        flash("Post not found.", "error")
        return redirect("/feed")

    if request.method == "POST":
        text = request.form.get("text", "").strip()
        category = request.form.get("category", "routine").strip().lower()
        category = valid_category(category)

        if not text:
            flash("Post text cannot be empty.", "error")
            return redirect(f"/edit-post/{post_id}")

        save(
            "UPDATE posts SET text=%s, category=%s WHERE id=%s AND user_id=%s",
            (text[:500], category, post_id, user["id"])
        )

        add_log(user["id"], "post updated")
        flash("Post updated.", "success")
        return redirect("/feed")

    content = f'''
    <section class="card narrow">
        <h2>Edit Post</h2>

        <form method="post">
            {category_select(post["category"] or "routine")}

            <label for="text">Edit your message</label>
            <textarea id="text" name="text" required>{escape(post["text"])}</textarea>

            <button type="submit">Save Changes</button>
        </form>

        <p><a href="/feed">Back to feed</a></p>
    </section>
    '''
    return layout("Edit Post", content)


@app.route("/delete-my-post/<int:post_id>", methods=["POST"])
@login_required
def delete_my_post(post_id):
    user = current_user()
    save("DELETE FROM posts WHERE id=%s AND user_id=%s", (post_id, user["id"]))
    add_log(user["id"], "user deleted own post")
    return redirect("/feed")


@app.route("/admin")
@login_required
@admin_required
def admin():
    users = fetch_all("SELECT id, name, email, role, created_at FROM users ORDER BY id DESC")
    posts = fetch_all(
        """
        SELECT posts.id, posts.text, posts.category, posts.admin_note, posts.created_at, users.name
        FROM posts JOIN users ON posts.user_id = users.id
        ORDER BY posts.id DESC
        """
    )

    user_rows = ""
    for user in users:
        user_rows += f'''
        <tr>
            <td>{user["id"]}</td>
            <td>{escape(user["name"])}</td>
            <td>{escape(user["email"])}</td>
            <td>{escape(user["role"])}</td>
            <td>{user["created_at"]}</td>
        </tr>
        '''

    post_rows = ""
    for post in posts:
        current_note = post["admin_note"] or ""

        post_rows += f'''
        <tr>
            <td>{post["id"]}</td>
            <td>{escape(post["name"])}</td>
            <td><span class="table-category">{escape(post["category"] or "routine")}</span><br>{escape(post["text"])}</td>
            <td>{post["created_at"]}</td>
            <td>
                <form method="post" action="/admin/note-post/{post["id"]}" class="admin-note-form">
                    <label for="note-{post["id"]}">Admin note</label>
                    <textarea id="note-{post["id"]}" name="admin_note">{escape(current_note)}</textarea>
                    <button class="small-button green-button" type="submit">Save Note</button>
                </form>

                <form method="post" action="/admin/delete-post/{post["id"]}">
                    <button class="danger small-button" type="submit">Delete</button>
                </form>
            </td>
        </tr>
        '''

    content = f'''
    <section class="card">
        <h2>Admin Panel</h2>
        <h3>Users</h3>
        <table>
            <tr><th>ID</th><th>Name</th><th>Email</th><th>Role</th><th>Created</th></tr>
            {user_rows}
        </table>
        <h3 style="margin-top:32px;">Posts</h3>
        <table>
            <tr><th>ID</th><th>User</th><th>Category / Post</th><th>Created</th><th>Admin Actions</th></tr>
            {post_rows}
        </table>
    </section>
    '''
    return layout("Admin", content)


@app.route("/admin/note-post/<int:post_id>", methods=["POST"])
@login_required
@admin_required
def admin_note_post(post_id):
    user = current_user()
    note = request.form.get("admin_note", "").strip()

    save(
        "UPDATE posts SET admin_note=%s WHERE id=%s",
        (note[:300], post_id)
    )

    add_log(user["id"], "admin added note")
    flash("Admin note saved.", "success")
    return redirect("/admin")


@app.route("/admin/delete-post/<int:post_id>", methods=["POST"])
@login_required
@admin_required
def admin_delete_post(post_id):
    user = current_user()
    save("DELETE FROM posts WHERE id=%s", (post_id,))
    add_log(user["id"], "admin deleted post")
    return redirect("/admin")


@app.route("/logout")
def logout():
    user_id = session.get("user_id")
    if user_id:
        add_log(user_id, "logout")
    session.clear()
    flash("Logged out.", "success")
    return redirect("/")


if __name__ == "__main__":
    app.run(host="127.0.0.1", debug=False)
