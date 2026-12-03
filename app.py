import hashlib, hmac, json, math, os, re, secrets, sqlite3, time
from http.cookies import SimpleCookie, CookieError
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from functools import partial

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "parking.db")
RATES = {"car": 40, "bike": 20}          # rupees per started hour
SLOTS = {"car": ("C", 20), "bike": ("B", 10)}

class ApiError(Exception):
    code = 400

class AuthError(ApiError):
    code = 401

def db():
    con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = db()
    with con:
        con.execute("CREATE TABLE IF NOT EXISTS slots(id TEXT PRIMARY KEY, type TEXT)")
        con.execute("""CREATE TABLE IF NOT EXISTS tickets(
            id INTEGER PRIMARY KEY, slot TEXT, plate TEXT,
            entry REAL, exit REAL, fee INTEGER)""")
        # database itself blocks double booking
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_slot ON tickets(slot) WHERE exit IS NULL")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_plate ON tickets(plate) WHERE exit IS NULL")
        con.execute("""CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY, name TEXT UNIQUE, salt BLOB, hash BLOB, admin INTEGER)""")
        con.execute("CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user INTEGER, expires REAL)")
        if "owner" not in [c["name"] for c in con.execute("PRAGMA table_info(tickets)")]:
            con.execute("ALTER TABLE tickets ADD COLUMN owner INTEGER")
        for kind, (prefix, count) in SLOTS.items():
            for n in range(1, count + 1):
                con.execute("INSERT OR IGNORE INTO slots VALUES(?,?)", (f"{prefix}{n:02}", kind))
    con.close()

def status(con, user):
    uid, admin = user["id"], user["admin"]
    slots = []
    for r in con.execute("""SELECT s.id, s.type, t.plate, t.owner FROM slots s
            LEFT JOIN tickets t ON t.slot=s.id AND t.exit IS NULL ORDER BY s.type DESC, s.id"""):
        mine = r["owner"] == uid
        slots.append({"id": r["id"], "type": r["type"], "busy": r["plate"] is not None, "mine": mine,
                      "plate": r["plate"] if (mine or admin) else None})
    where = "exit IS NOT NULL AND (? OR owner=?)"
    history = [dict(r) for r in con.execute(
        f"SELECT slot, plate, exit, fee FROM tickets WHERE {where} ORDER BY exit DESC LIMIT 10", (admin, uid))]
    total = con.execute(f"SELECT COALESCE(SUM(fee),0) FROM tickets WHERE {where}", (admin, uid)).fetchone()[0]
    return {"slots": slots, "history": history, "total": total, "rates": RATES,
            "user": {"name": user["name"], "admin": bool(admin)}}

def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)

def credentials(data):
    name, password = str(data.get("name", "")).strip().lower(), str(data.get("password", ""))
    if not re.fullmatch(r"[a-z0-9_]{3,20}", name):
        raise ApiError("Username: 3-20 letters, numbers or _")
    if not 6 <= len(password) <= 100:
        raise ApiError("Password must be at least 6 characters")
    return name, password

def start_session(con, uid):
    token = secrets.token_urlsafe(32)
    con.execute("INSERT INTO sessions VALUES(?,?,?)", (token, uid, time.time() + 86400))
    return token

def signup(con, data):
    name, password = credentials(data)
    if con.execute("SELECT 1 FROM users WHERE name=?", (name,)).fetchone():
        raise ApiError("Username already taken")
    salt = os.urandom(16)
    # the very first account becomes the admin
    cur = con.execute("""INSERT INTO users(name,salt,hash,admin)
        VALUES(?,?,?,(SELECT COUNT(*)=0 FROM users))""", (name, salt, hash_password(password, salt)))
    return start_session(con, cur.lastrowid)

def login(con, data):
    name, password = credentials(data)
    u = con.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()
    if not u or not hmac.compare_digest(u["hash"], hash_password(password, u["salt"])):
        raise AuthError("Wrong username or password")
    return start_session(con, u["id"])

def clean_plate(value):
    plate = re.sub(r"[^A-Z0-9]", "", str(value).upper())
    if not 4 <= len(plate) <= 12:
        raise ApiError("Enter a valid vehicle number")
    return plate

def park(con, data, user):
    plate = clean_plate(data.get("plate", ""))
    kind = data.get("type")
    if kind not in ("car", "bike"):
        raise ApiError("Vehicle type must be car or bike")
    if con.execute("SELECT 1 FROM tickets WHERE plate=? AND exit IS NULL", (plate,)).fetchone():
        raise ApiError("This vehicle is already parked")
    row = con.execute("""SELECT id FROM slots WHERE type=? AND id NOT IN
        (SELECT slot FROM tickets WHERE exit IS NULL) ORDER BY id LIMIT 1""", (kind,)).fetchone()
    if not row:
        raise ApiError("Parking is full for this vehicle type")
    con.execute("INSERT INTO tickets(slot,plate,entry,owner) VALUES(?,?,?,?)",
                (row["id"], plate, time.time(), user["id"]))
    return {"message": f"{plate} parked in slot {row['id']}"}

def checkout(con, data, user):
    plate = clean_plate(data.get("plate", ""))
    row = con.execute("""SELECT t.id, t.entry, s.type FROM tickets t JOIN slots s ON s.id=t.slot
        WHERE t.plate=? AND t.exit IS NULL AND (? OR t.owner=?)""",
        (plate, user["admin"], user["id"])).fetchone()
    if not row:
        raise ApiError("Vehicle not found")
    now = time.time()
    fee = max(1, math.ceil((now - row["entry"]) / 3600)) * RATES[row["type"]]
    done = con.execute("UPDATE tickets SET exit=?, fee=? WHERE id=? AND exit IS NULL", (now, fee, row["id"]))
    if not done.rowcount:
        raise ApiError("Vehicle already checked out")
    return {"message": f"{plate} checked out. Fee: ₹{fee}"}

class Handler(SimpleHTTPRequestHandler):
    def reply(self, code, body, token=None):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        if token is not None:
            age = 86400 if token else 0
            self.send_header("Set-Cookie", f"session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={age}")
        self.end_headers()
        self.wfile.write(raw)

    def token(self):
        try:
            c = SimpleCookie(self.headers.get("Cookie", "")).get("session")
        except CookieError:
            return ""
        return c.value if c else ""

    def user(self, con):
        u = con.execute("""SELECT u.* FROM sessions s JOIN users u ON u.id=s.user
            WHERE s.token=? AND s.expires>?""", (self.token(), time.time())).fetchone()
        if not u:
            raise AuthError("Please log in")
        return u

    def do_GET(self):
        if self.path != "/api/status":
            return super().do_GET()
        con = db()
        try:
            self.reply(200, status(con, self.user(con)))
        except ApiError as e:
            self.reply(e.code, {"error": str(e)})
        finally:
            con.close()

    def do_POST(self):
        con = db()
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 1000 or self.headers.get("Content-Type") != "application/json":
                raise ApiError("Bad request")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ApiError("Bad request")
            token = None
            with con:
                if self.path in ("/api/signup", "/api/login"):
                    token = (signup if self.path == "/api/signup" else login)(con, data)
                    result = {"message": "Welcome!"}
                elif self.path == "/api/logout":
                    con.execute("DELETE FROM sessions WHERE token=?", (self.token(),))
                    token, result = "", {"message": "Logged out"}
                elif self.path in ("/api/park", "/api/checkout"):
                    action = park if self.path == "/api/park" else checkout
                    result = action(con, data, self.user(con))
                else:
                    return self.reply(404, {"error": "Not found"})
            self.reply(200, result, token)
        except ApiError as e:
            self.reply(e.code, {"error": str(e)})
        except ValueError:
            self.reply(400, {"error": "Bad request"})
        except sqlite3.IntegrityError:
            self.reply(409, {"error": "Already taken, try again"})
        finally:
            con.close()

if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 8000))
    print(f"Smart Parking running on port {port}")
    ThreadingHTTPServer(("0.0.0.0", port), partial(Handler, directory=os.path.join(BASE, "static"))).serve_forever()
