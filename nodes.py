"""Multi-node support and account registration for NVM Panel."""
import json, re, sqlite3, time
from concurrent.futures import ThreadPoolExecutor
from flask import abort, flash, g, jsonify, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

NODE_RE = re.compile(r"^[a-z][a-z0-9-]{1,20}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9+/=_-]{40,4000}$")
HOST_RE = re.compile(r"^[A-Za-z0-9.-]{1,100}$")
m = None            # the main nvm module
run = None          # original lxc() function
pending = {}        # VPS name -> node chosen on the create form
signups = {}        # IP -> registration times
status_cache = {"at": 0, "data": []}


def names():
    return ["local"] + [r["name"] for r in m.q("SELECT name FROM nodes ORDER BY name")]


def node_of(instance):
    base = instance.split("/")[0]
    if base.endswith("-rebuild"):
        base = base[:-8]
    row = m.q("SELECT node FROM vps WHERE name=?", (base,), one=True)
    return row["node"] if row else "local"


def ref(instance):
    return f"{node_of(instance)}:{instance}"


def list_node(node):
    try:
        return json.loads(run("list", f"{node}:", "--format", "json", timeout=10))
    except (m.LXCError, ValueError):
        # Node offline: keep its VPS listed so they are never treated as deleted
        return [{"name": r["name"], "status": "Unknown"}
                for r in m.q("SELECT name FROM vps WHERE node=?", (node,))]


def routed_lxc(*args, **kwargs):
    """Send each command to the node that holds the instance."""
    a = list(args)
    if a[0] == "list":
        with ThreadPoolExecutor(8) as pool:
            return json.dumps([c for part in pool.map(list_node, names()) for c in part])
    if a[0] == "query" and a[1].startswith("/1.0/instances/"):
        name = a[1].split("/")[3].split("?")[0]
        a[1] = f"{node_of(name)}:{a[1]}"
        return run(*a, **kwargs)
    positions = []
    if a[0] in ("start", "stop", "restart", "delete", "exec"):
        positions = [1]
    elif a[0] == "init":
        positions = [2]
    elif a[0] == "move":
        positions = [1, 2]
    elif a[0] == "config":
        positions = [3] if a[1] == "device" else [2]
    elif a[0] in ("snapshot", "restore"):
        positions = [2] if m.IS_INCUS else [1]
    for i in positions:
        a[i] = ref(a[i])
    return run(*a, **kwargs)


def check_node(node):
    info = {"name": node, "online": False, "vps": 0, "running": 0}
    start = time.time()
    try:
        res = json.loads(run("query", f"{node}:/1.0/resources", timeout=8))
        items = json.loads(run("list", f"{node}:", "--format", "json", timeout=8))
        info.update(online=True, ping=int((time.time() - start) * 1000),
                    cores=res["cpu"]["total"],
                    mem_used=res["memory"]["used"], mem_total=res["memory"]["total"],
                    vps=len(items), running=sum(c["status"] == "Running" for c in items))
        space = json.loads(run("query", f"{node}:/1.0/storage-pools/default/resources",
                               timeout=8))["space"]
        info.update(disk_used=space["used"], disk_total=space["total"])
    except (m.LXCError, ValueError, KeyError):
        pass
    return info


def init(module):
    global m, run
    m, run = module, module.lxc
    app = m.app
    m.DEFAULT_SETTINGS["allow_register"] = "0"
    original_init_db, original_provision = m.init_db, m.provision

    def init_db():
        original_init_db()
        with m.db() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS nodes(
                           name TEXT PRIMARY KEY, address TEXT, created TEXT)""")
            if "node" not in [r["name"] for r in con.execute("PRAGMA table_info(vps)")]:
                con.execute("ALTER TABLE vps ADD COLUMN node TEXT NOT NULL DEFAULT 'local'")

    def provision(vid, reinstall=False):
        row = m.q("SELECT name FROM vps WHERE id=?", (vid,), one=True)
        if not reinstall:
            node = pending.pop(row["name"], "local")
            m.ex("UPDATE vps SET node=? WHERE id=?", (node, vid))
        original_provision(vid, reinstall)

    m.lxc, m.init_db, m.provision = routed_lxc, init_db, provision

    @app.before_request
    def remember_node():
        if request.endpoint == "create_vps" and g.user and g.user["role"] == "admin":
            node = request.form.get("node", "local")
            if node not in names():
                abort(400, "Unknown node")
            pending[request.form.get("name", "").strip().lower()] = node

    @app.context_processor
    def helpers():
        def node_host(vid):
            row = m.q("""SELECT nodes.address FROM vps JOIN nodes ON nodes.name=vps.node
                         WHERE vps.id=?""", (vid,), one=True)
            return row["address"] if row else ""
        return dict(node_list=names, node_host=node_host)

    @app.route("/admin/nodes")
    @m.admin_required
    def nodes_page():
        return render_template("nodes.html", nodes=m.q("SELECT * FROM nodes ORDER BY name"))

    @app.route("/api/nodes")
    @m.admin_required
    def api_nodes():
        if time.time() - status_cache["at"] > 4:
            with ThreadPoolExecutor(8) as pool:
                status_cache.update(data=list(pool.map(check_node, names())), at=time.time())
        return jsonify(status_cache["data"])

    @app.post("/admin/nodes/add")
    @m.admin_required
    def add_node():
        name = request.form.get("name", "").strip().lower()
        token = request.form.get("token", "").strip()
        address = request.form.get("address", "").strip()
        if (not NODE_RE.match(name) or name in ("local", "images")
                or not TOKEN_RE.match(token) or not HOST_RE.match(address)):
            flash("Check the node name, address and token.", "danger")
        elif name in names():
            flash("That node already exists.", "danger")
        else:
            run("remote", "add", name, token, timeout=40)
            m.ex("INSERT INTO nodes VALUES(?,?,?)", (name, address, m.now()))
            status_cache["at"] = 0
            m.log(f"Added node {name}")
            flash("Node added.", "success")
        return redirect(url_for("nodes_page"))

    @app.post("/admin/nodes/<name>/delete")
    @m.admin_required
    def delete_node(name):
        if name == "local" or name not in names():
            abort(404)
        if m.q("SELECT 1 FROM vps WHERE node=?", (name,), one=True):
            flash("Delete this node's VPS first.", "warning")
        else:
            run("remote", "remove", name)
            m.ex("DELETE FROM nodes WHERE name=?", (name,))
            status_cache["at"] = 0
            m.log(f"Removed node {name}")
            flash("Node removed.", "success")
        return redirect(url_for("nodes_page"))

    @app.post("/admin/registration")
    @m.admin_required
    def registration_toggle():
        value = "1" if request.form.get("allow_register") else "0"
        m.ex("UPDATE settings SET value=? WHERE key='allow_register'", (value,))
        m.log(f"Registration {'enabled' if value == '1' else 'disabled'}")
        flash("Registration setting saved.", "success")
        return redirect(url_for("admin_settings"))

    @app.route("/register", methods=["GET", "POST"])
    def register():
        cfg = m.settings()
        if cfg["allow_register"] != "1" or cfg["maintenance"] == "1":
            abort(404)
        if g.user:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            name = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            recent = [t for t in signups.get(request.remote_addr, []) if time.time() - t < 3600]
            if len(recent) >= 5:
                flash("Too many attempts. Try again later.", "danger")
            elif (not m.USER_RE.match(name) or len(password) < 8
                    or password != request.form.get("confirm")):
                flash("Use a 3-32 character username and matching passwords of 8+ characters.", "danger")
            else:
                signups[request.remote_addr] = recent + [time.time()]
                try:
                    m.ex("INSERT INTO users(username,password,role,created) VALUES(?,?,'user',?)",
                         (name, generate_password_hash(password), m.now()))
                    flash("Account created. You can sign in now.", "success")
                    return redirect(url_for("login"))
                except sqlite3.IntegrityError:
                    flash("That username is taken.", "danger")
        return render_template("register.html")