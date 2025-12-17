import os
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.utils import secure_filename
from math import radians, cos, sin, asin, sqrt
from datetime import datetime

# --- Config ---
BASE_DIR = "/home/DurgadeviKonagantla/farmer_marketplace"
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
DB_PATH = os.path.join(BASE_DIR, "farmer_marketplace.db")

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app = Flask(__name__)
app.secret_key = "supersecretkey"
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

# --- DB helper ---
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# --- Allowed images ---
def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in {"png", "jpg", "jpeg", "gif"}

# --- Distance ---
def haversine(lat1, lon1, lat2, lon2):
    R = 6371
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    c = 2 * asin(sqrt(a))
    return R * c

# --- Session helpers ---
def logged_in_farmer_id():
    return session.get("farmer_id")

def logged_in_admin():
    return session.get("admin")

# --- DB init ---
def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS farmers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE,
        password TEXT,
        status TEXT DEFAULT 'pending'
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        farmer_id INTEGER,
        name TEXT,
        price REAL,
        quantity INTEGER,
        contact TEXT,
        image TEXT,
        lat REAL,
        lng REAL,
        created_at TEXT
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS cart (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER,
        quantity INTEGER,
        session_id TEXT
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER,
        quantity INTEGER,
        total_price REAL,
        session_id TEXT,
        created_at TEXT
    )""")
    conn.commit()
    conn.close()

# --- Routes ---

@app.route("/")
def nearby_products():
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""SELECT p.*, f.username
                   FROM products p
                   JOIN farmers f ON p.farmer_id = f.id
                   WHERE p.quantity > 0""")
    rows = cur.fetchall()
    conn.close()

    products = []
    for r in rows:
        product = dict(r)
        if lat is not None and lng is not None and r["lat"] is not None and r["lng"] is not None:
            distance = haversine(lat, lng, r["lat"], r["lng"])
            if distance <= 10:  # 10 km range
                product["distance"] = round(distance, 2)
                products.append(product)
        else:
            product["distance"] = None
            products.append(product)

    return render_template("home.html", products=products)

# --- Farmer Auth ---
@app.route("/farmer_register", methods=["GET", "POST"])
def farmer_register():
    if request.method == "POST":
        u = request.form.get("username", "").strip()
        p = request.form.get("password", "").strip()
        if not u or not p:
            flash("All fields required.", "error")
            return redirect(url_for("farmer_register"))
        try:
            conn = get_db()
            conn.execute("INSERT INTO farmers(username,password) VALUES(?,?)", (u,p))
            conn.commit()
            conn.close()
            flash("Registered. Wait for admin approval.", "success")
            return redirect(url_for("farmer_login"))
        except sqlite3.IntegrityError:
            flash("Username already exists.", "error")
            return redirect(url_for("farmer_register"))
    return render_template("farmer_register.html")

@app.route("/farmer_login", methods=["GET","POST"])
def farmer_login():
    if request.method == "POST":
        u = request.form.get("username")
        p = request.form.get("password")
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT * FROM farmers WHERE username=? AND password=?", (u,p))
        f = cur.fetchone()
        conn.close()
        if f:
            if f["status"] != "approved":
                flash("Not approved yet.", "error")
            else:
                session["farmer_id"] = f["id"]
                session["farmer_username"] = f["username"]
                flash("Login success.", "success")
                return redirect(url_for("add_product"))
        else:
            flash("Invalid credentials.", "error")
    return render_template("farmer_login.html")

@app.route("/farmer_logout")
def farmer_logout():
    session.pop("farmer_id", None)
    session.pop("farmer_username", None)
    flash("Farmer logged out.", "success")
    return redirect(url_for("nearby_products"))

# --- Admin ---
@app.route("/admin_login", methods=["GET","POST"])
def admin_login():
    if request.method == "POST":
        u = request.form.get("username")
        p = request.form.get("password")
        if u=="Durgadevi" and p=="Dhana@316":
            session["admin"] = u
            flash("Admin logged in.", "success")
            return redirect(url_for("admin_dashboard"))
        else:
            flash("Invalid.", "error")
    return render_template("admin_login.html")

@app.route("/admin_dashboard")
def admin_dashboard():
    if not logged_in_admin():
        return redirect(url_for("admin_login"))
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM farmers WHERE status='pending'")
    pending = cur.fetchall()
    cur.execute("SELECT * FROM farmers WHERE status='approved'")
    approved = cur.fetchall()
    conn.close()
    return render_template("admin_dashboard.html", pending=pending, approved=approved)

@app.route("/approve_farmer/<int:fid>")
def approve_farmer(fid):
    if not logged_in_admin():
        return redirect(url_for("admin_login"))
    conn = get_db()
    conn.execute("UPDATE farmers SET status='approved' WHERE id=?", (fid,))
    conn.commit()
    conn.close()
    flash("Farmer approved.", "success")
    return redirect(url_for("admin_dashboard"))

@app.route("/admin_logout")
def admin_logout():
    session.pop("admin", None)
    flash("Admin logged out.", "success")
    return redirect(url_for("nearby_products"))

# --- Add product ---
@app.route("/add_product", methods=["GET","POST"])
def add_product():
    fid = logged_in_farmer_id()
    if not fid:
        flash("Farmer login required.", "error")
        return redirect(url_for("farmer_login"))

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT status FROM farmers WHERE id=?", (fid,))
    st = cur.fetchone()
    if not st or st["status"] != "approved":
        conn.close()
        session.pop("farmer_id", None)
        session.pop("farmer_username", None)
        flash("Not approved.", "error")
        return redirect(url_for("farmer_login"))

    if request.method=="POST":
        name = request.form.get("name", "").strip()
        contact = request.form.get("contact", "").strip()
        lat = request.form.get("lat")
        lng = request.form.get("lng")

        try:
            price = float(request.form.get("price", "").strip())
        except:
            flash("Enter valid price.", "error")
            return redirect(url_for("add_product"))

        try:
            quantity = int(request.form.get("quantity", "").strip())
        except:
            flash("Enter valid quantity.", "error")
            return redirect(url_for("add_product"))

        if not all([name, contact, lat, lng]):
            flash("All fields required.", "error")
            return redirect(url_for("add_product"))

        image_filename = None
        file = request.files.get("image")
        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            unique = datetime.now().strftime("%Y%m%d%H%M%S%f")
            filename = f"{unique}_{filename}"
            path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
            file.save(path)
            image_filename = filename

        cur.execute("""INSERT INTO products(farmer_id,name,price,quantity,contact,image,lat,lng,created_at)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
                    (fid,name,price,quantity,contact,image_filename,float(lat),float(lng),
                     datetime.now().isoformat(timespec="seconds")))
        conn.commit()
        conn.close()
        flash("Product added.", "success")
        return redirect(url_for("add_product"))

    conn.close()
    return render_template("add_product.html")

# --- Cart ---
@app.route("/add_to_cart/<int:pid>", methods=["POST"])
def add_to_cart(pid):
    qty = request.form.get("quantity", type=int)
    if not qty or qty <= 0:
        flash("Quantity required.", "error")
        return redirect(url_for("nearby_products"))
    sid = session.get("sid")
    if not sid:
        sid = os.urandom(8).hex()
        session["sid"] = sid
    conn = get_db()
    conn.execute("INSERT INTO cart(product_id,quantity,session_id) VALUES(?,?,?)", (pid,qty,sid))
    conn.commit()
    conn.close()
    flash("Added to cart.", "success")
    return redirect(url_for("view_cart"))

@app.route("/view_cart")
def view_cart():
    sid = session.get("sid")
    if not sid:
        return render_template("view_cart.html", items=[], total=0)
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""SELECT c.id cid,p.name,p.price,c.quantity,(p.price*c.quantity) total
                   FROM cart c JOIN products p ON c.product_id=p.id
                   WHERE c.session_id=?""",(sid,))
    items = cur.fetchall()
    total = sum([r["total"] for r in items])
    conn.close()
    return render_template("view_cart.html", items=items, total=total)

@app.route("/remove_from_cart/<int:cid>")
def remove_from_cart(cid):
    conn = get_db()
    conn.execute("DELETE FROM cart WHERE id=?", (cid,))
    conn.commit()
    conn.close()
    flash("Removed.", "success")
    return redirect(url_for("view_cart"))

@app.route("/place_order")
def place_order():
    sid = session.get("sid")
    if not sid:
        flash("Cart empty.", "error")
        return redirect(url_for("nearby_products"))
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""SELECT c.product_id,p.price,c.quantity
                   FROM cart c JOIN products p ON c.product_id=p.id
                   WHERE c.session_id=?""",(sid,))
    items = cur.fetchall()
    for r in items:
        total = r["price"] * r["quantity"]
        cur.execute("""INSERT INTO orders(product_id,quantity,total_price,session_id,created_at)
                       VALUES(?,?,?,?,?)""",
                    (r["product_id"], r["quantity"], total, sid,
                     datetime.now().isoformat(timespec="seconds")))
        cur.execute("UPDATE products SET quantity=quantity-? WHERE id=?", (r["quantity"], r["product_id"]))
    cur.execute("DELETE FROM cart WHERE session_id=?", (sid,))
    conn.commit()
    conn.close()
    flash("Order placed.", "success")
    return redirect(url_for("order_history"))

@app.route("/order_history")
def order_history():
    sid = session.get("sid")
    if not sid:
        return render_template("orders.html", orders=[])
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""SELECT o.*,p.name FROM orders o JOIN products p ON o.product_id=p.id
                   WHERE o.session_id=? ORDER BY o.created_at DESC""",(sid,))
    orders = cur.fetchall()
    conn.close()
    return render_template("orders.html", orders=orders)

if __name__=="__main__":
    init_db()
    app.run(debug=True)
