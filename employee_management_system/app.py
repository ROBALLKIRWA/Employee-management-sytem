
import os, sqlite3, csv, io, threading, webbrowser, secrets
from datetime import datetime, date
from functools import wraps
from flask import Flask, request, redirect, url_for, session, flash, render_template_string, send_from_directory, Response
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

APP_DIR = (os.path.dirname(os.path.abspath(__import__("sys").executable)) if getattr(__import__("sys"), "frozen", False) else os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(APP_DIR, "employee_records.db")
UPLOAD_DIR = os.path.join(APP_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("EMS_SECRET_KEY", "CHANGE-THIS-SECRET-KEY-BEFORE-DEPLOYMENT")
app.config["MAX_CONTENT_LENGTH"] = 15 * 1024 * 1024
ALLOWED_EXT = {"pdf","png","jpg","jpeg","doc","docx","xls","xlsx","txt"}

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS admins(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS employees(
          id INTEGER PRIMARY KEY, employee_no TEXT UNIQUE NOT NULL, first_name TEXT NOT NULL, last_name TEXT NOT NULL,
          email TEXT, phone TEXT, department TEXT, job_title TEXT, date_joined TEXT, employment_status TEXT DEFAULT 'Active',
          assigned_duty TEXT, notes TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS courses(
          id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, description TEXT, validity_months INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS employee_courses(
          id INTEGER PRIMARY KEY, employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
          course_id INTEGER NOT NULL REFERENCES courses(id), date_started TEXT, date_completed TEXT,
          expiry_date TEXT, status TEXT NOT NULL DEFAULT 'Pending', certificate_ref TEXT, notes TEXT);
        CREATE TABLE IF NOT EXISTS equipment(
          id INTEGER PRIMARY KEY, name TEXT NOT NULL, serial_no TEXT UNIQUE, category TEXT, condition_status TEXT DEFAULT 'Serviceable', notes TEXT);
        CREATE TABLE IF NOT EXISTS equipment_issues(
          id INTEGER PRIMARY KEY, employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
          equipment_id INTEGER NOT NULL REFERENCES equipment(id), date_issued TEXT NOT NULL, date_returned TEXT,
          issue_condition TEXT, return_condition TEXT, issued_by TEXT, notes TEXT);
        CREATE TABLE IF NOT EXISTS duties(
          id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, description TEXT);
        CREATE TABLE IF NOT EXISTS duty_courses(
          duty_id INTEGER REFERENCES duties(id) ON DELETE CASCADE, course_id INTEGER REFERENCES courses(id) ON DELETE CASCADE,
          PRIMARY KEY(duty_id, course_id));
        CREATE TABLE IF NOT EXISTS duty_equipment(
          duty_id INTEGER REFERENCES duties(id) ON DELETE CASCADE, category TEXT NOT NULL,
          PRIMARY KEY(duty_id, category));
        CREATE TABLE IF NOT EXISTS leave_records(
          id INTEGER PRIMARY KEY, employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
          leave_type TEXT, start_date TEXT, end_date TEXT, days INTEGER, status TEXT DEFAULT 'Pending',
          approved_by TEXT, reason TEXT);
        CREATE TABLE IF NOT EXISTS disciplinary_records(
          id INTEGER PRIMARY KEY, employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
          incident_date TEXT, category TEXT, description TEXT, action_taken TEXT, review_date TEXT, status TEXT DEFAULT 'Open');
        CREATE TABLE IF NOT EXISTS movements(
          id INTEGER PRIMARY KEY, employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
          movement_type TEXT, from_value TEXT, to_value TEXT, effective_date TEXT, authorized_by TEXT, notes TEXT);
        CREATE TABLE IF NOT EXISTS documents(
          id INTEGER PRIMARY KEY, employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
          title TEXT, filename TEXT, stored_name TEXT, document_type TEXT, uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS audit_log(
          id INTEGER PRIMARY KEY, admin_username TEXT, employee_id INTEGER, action TEXT, details TEXT,
          created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        """)
        if not c.execute("SELECT id FROM admins LIMIT 1").fetchone():
            c.execute("INSERT INTO admins(username,password_hash) VALUES(?,?)",
                      ("admin", generate_password_hash("ChangeMe123!")))
        # useful starter configuration, only inserted once
        if not c.execute("SELECT id FROM duties LIMIT 1").fetchone():
            c.execute("INSERT INTO duties(name,description) VALUES(?,?)",
                      ("General Duty", "Example duty; edit its required courses and equipment to match your organization."))
        if not c.execute("SELECT id FROM courses LIMIT 1").fetchone():
            c.execute("INSERT INTO courses(name,description,validity_months) VALUES(?,?,?)",
                      ("Basic Safety Training", "Example course — replace or supplement with approved training.", 24))
        if not c.execute("SELECT id FROM equipment LIMIT 1").fetchone():
            c.execute("INSERT INTO equipment(name,serial_no,category,condition_status) VALUES(?,?,?,?)",
                      ("Example safety kit", "DEMO-001", "Safety", "Serviceable"))

def login_required(f):
    @wraps(f)
    def wrapped(*a, **kw):
        if not session.get("admin"):
            return redirect(url_for("login"))
        return f(*a, **kw)
    return wrapped

def audit(employee_id, action, details):
    with db() as c:
        c.execute("INSERT INTO audit_log(admin_username,employee_id,action,details) VALUES(?,?,?,?)",
                  (session.get("admin","system"), employee_id, action, details))

def eligibility(employee_id):
    with db() as c:
        emp = c.execute("SELECT * FROM employees WHERE id=?", (employee_id,)).fetchone()
        if not emp: return {"eligible":False,"reasons":["Employee not found"],"checks":[]}
        duty = c.execute("SELECT * FROM duties WHERE name=?", (emp["assigned_duty"],)).fetchone() if emp["assigned_duty"] else None
        if not duty:
            return {"eligible":False,"reasons":["No assigned duty or matching duty requirements configured."],"checks":[]}
        checks, reasons = [], []
        required = c.execute("""SELECT co.id,co.name FROM duty_courses dc JOIN courses co ON co.id=dc.course_id WHERE dc.duty_id=?""",(duty["id"],)).fetchall()
        for course in required:
            record = c.execute("""SELECT * FROM employee_courses WHERE employee_id=? AND course_id=?
                ORDER BY id DESC LIMIT 1""",(employee_id,course["id"])).fetchone()
            ok = bool(record and record["status"]=="Completed" and
                      (not record["expiry_date"] or record["expiry_date"] >= date.today().isoformat()))
            msg = "Completed and current" if ok else "Missing, incomplete or expired"
            checks.append(("Course: "+course["name"],ok,msg))
            if not ok: reasons.append("Required course not current: "+course["name"])
        cats = c.execute("SELECT category FROM duty_equipment WHERE duty_id=?",(duty["id"],)).fetchall()
        for item in cats:
            issue = c.execute("""SELECT ei.id,e.name,e.condition_status,ei.date_returned FROM equipment_issues ei
                JOIN equipment e ON e.id=ei.equipment_id WHERE ei.employee_id=? AND e.category=?
                AND ei.date_returned IS NULL ORDER BY ei.id DESC LIMIT 1""",(employee_id,item["category"])).fetchone()
            ok = bool(issue and issue["condition_status"]=="Serviceable")
            checks.append(("Equipment category: "+item["category"],ok,"Issued and serviceable" if ok else "Not issued or not serviceable"))
            if not ok: reasons.append("Required equipment unavailable or unserviceable: "+item["category"])
        if emp["employment_status"] != "Active":
            reasons.append("Employment status is "+emp["employment_status"])
        return {"eligible":len(reasons)==0,"reasons":reasons,"checks":checks,"duty":duty["name"]}

BASE = r"""
<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Employee Management System</title>
<style>
:root{--navy:#14263d;--blue:#2463a6;--bg:#f3f6fa;--ink:#1c2b3a;--muted:#66778a;--line:#dfe6ee}
*{box-sizing:border-box}body{margin:0;font:15px Arial,sans-serif;background:var(--bg);color:var(--ink)}
header{background:var(--navy);color:white;padding:16px 24px;display:flex;justify-content:space-between;align-items:center}
header a{color:white;text-decoration:none;margin-left:14px}.layout{display:flex;min-height:calc(100vh - 58px)}
nav{width:220px;background:#fff;border-right:1px solid var(--line);padding:18px 12px}
nav a{display:block;padding:10px 12px;color:#29435f;text-decoration:none;border-radius:7px;margin:2px 0}
nav a:hover{background:#edf3fa}.main{padding:24px;flex:1;min-width:0;max-width:1400px;margin:auto}
h1{font-size:25px;margin:0 0 18px}h2{font-size:18px;margin:0 0 12px}
.card{background:#fff;border:1px solid var(--line);border-radius:11px;padding:18px;margin-bottom:16px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px}
.metric{font-size:27px;font-weight:bold;margin-top:8px}.muted{color:var(--muted);font-size:13px}
.btn{display:inline-block;background:var(--blue);color:#fff;border:0;border-radius:7px;padding:9px 13px;text-decoration:none;cursor:pointer;font-size:14px}
.btn.secondary{background:#eaf0f7;color:#29435f}.btn.danger{background:#b43a3a}.btn.small{padding:6px 9px}
input,select,textarea{width:100%;padding:10px;border:1px solid #cbd5e1;border-radius:7px;margin:5px 0 12px;background:white}
label{font-weight:600;font-size:13px}textarea{min-height:75px}
table{width:100%;border-collapse:collapse;background:#fff}th,td{text-align:left;padding:10px;border-bottom:1px solid var(--line);vertical-align:top}th{background:#f7f9fc;font-size:13px}
.table-wrap{overflow-x:auto}.pill{display:inline-block;padding:4px 8px;border-radius:20px;background:#edf1f5;font-size:12px}
.good{background:#dff5e8;color:#17653a}.bad{background:#fde6e6;color:#9c2424}.warn{background:#fff1d6;color:#845500}
.flash{padding:10px;border-radius:7px;background:#e7f1ff;margin-bottom:10px}.formgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:10px}
.actions{display:flex;gap:7px;flex-wrap:wrap}.right{float:right}
@media(max-width:760px){.layout{display:block}nav{width:100%;display:flex;overflow:auto;border-right:0;border-bottom:1px solid var(--line)}nav a{white-space:nowrap}.main{padding:14px}header{padding:13px}}
</style></head><body>
<header><strong>◈ Employee Management System</strong><span>{% if session.get('admin') %}Administrator: {{session.get('admin')}} <a href="{{url_for('logout')}}">Sign out</a>{% endif %}</span></header>
{% if session.get('admin') %}<div class="layout"><nav>
<a href="{{url_for('dashboard')}}">Dashboard</a><a href="{{url_for('employees')}}">Employees</a>
<a href="{{url_for('courses')}}">Courses</a><a href="{{url_for('equipment')}}">Equipment</a>
<a href="{{url_for('duties')}}">Duties & requirements</a><a href="{{url_for('leave_list')}}">Leave</a>
<a href="{{url_for('discipline_list')}}">Disciplinary records</a><a href="{{url_for('reports')}}">Reports & audit</a>
<a href="{{url_for('change_password')}}">Change password</a>
</nav><main class="main">{% for m in get_flashed_messages() %}<div class="flash">{{m}}</div>{% endfor %}{% block content %}{% endblock %}</main></div>
{% else %}<main class="main">{% for m in get_flashed_messages() %}<div class="flash">{{m}}</div>{% endfor %}{% block public %}{% endblock %}</main>{% endif %}
</body></html>
"""

def page(body, **ctx):
    return render_template_string(BASE.replace("{% block content %}{% endblock %}", body), **ctx)

@app.route("/")
def home(): return redirect(url_for("dashboard") if session.get("admin") else url_for("login"))

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        with db() as c: a=c.execute("SELECT * FROM admins WHERE username=?",(request.form.get("username",""),)).fetchone()
        if a and check_password_hash(a["password_hash"],request.form.get("password","")):
            session.clear(); session["admin"]=a["username"]; return redirect(url_for("dashboard"))
        flash("Incorrect username or password.")
    body="""{% block public %}<div class="card" style="max-width:420px;margin:8vh auto"><h1>Administrator sign in</h1><form method="post"><label>Username</label><input name="username" required autofocus><label>Password</label><input type="password" name="password" required><button class="btn">Sign in</button></form><p class="muted">First-run login: admin / ChangeMe123! — change this immediately.</p></div>{% endblock %}"""
    return render_template_string(BASE.replace("{% block public %}{% endblock %}",body))

@app.route("/logout")
def logout(): session.clear(); return redirect(url_for("login"))

@app.route("/dashboard")
@login_required
def dashboard():
    with db() as c:
        counts={t:c.execute("SELECT COUNT(*) n FROM "+t).fetchone()["n"] for t in ["employees","courses","equipment","leave_records"]}
        rows=c.execute("SELECT * FROM employees ORDER BY last_name,first_name LIMIT 8").fetchall()
    body="""<h1>Dashboard</h1><div class="grid">
    {% for label,n in counts.items() %}<div class="card"><div class="muted">{{label.replace('_',' ').title()}}</div><div class="metric">{{n}}</div></div>{% endfor %}</div>
    <div class="card"><h2>Recently listed employees</h2><div class="table-wrap"><table><tr><th>Employee no.</th><th>Name</th><th>Department</th><th>Duty</th><th>Profile</th></tr>
    {% for e in rows %}<tr><td>{{e.employee_no}}</td><td>{{e.first_name}} {{e.last_name}}</td><td>{{e.department or '—'}}</td><td>{{e.assigned_duty or 'Not assigned'}}</td><td><a class="btn small" href="{{url_for('employee_detail',eid=e.id)}}">Open</a></td></tr>{% else %}<tr><td colspan="5">No employees yet.</td></tr>{% endfor %}</table></div></div>
    <p class="muted">Eligibility is assessed against the duty requirements configured by the administrator.</p>"""
    return page(body,counts=counts,rows=rows)

@app.route("/employees",methods=["GET","POST"])
@login_required
def employees():
    if request.method=="POST":
        f=request.form
        try:
            with db() as c:
                c.execute("""INSERT INTO employees(employee_no,first_name,last_name,email,phone,department,job_title,date_joined,employment_status,assigned_duty,notes)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(f["employee_no"],f["first_name"],f["last_name"],f.get("email"),f.get("phone"),f.get("department"),f.get("job_title"),f.get("date_joined"),f.get("employment_status","Active"),f.get("assigned_duty"),f.get("notes")))
                eid=c.execute("SELECT last_insert_rowid()").fetchone()[0]
            audit(eid,"Employee created",f["employee_no"]); flash("Employee created.")
        except sqlite3.IntegrityError: flash("Employee number already exists.")
        return redirect(url_for("employees"))
    with db() as c:
        rows=c.execute("SELECT * FROM employees ORDER BY last_name,first_name").fetchall()
        duties=c.execute("SELECT name FROM duties ORDER BY name").fetchall()
    body="""<h1>Employees</h1><div class="card"><h2>Add employee</h2><form method="post"><div class="formgrid">
    <div><label>Employee number *</label><input name="employee_no" required></div><div><label>First name *</label><input name="first_name" required></div><div><label>Last name *</label><input name="last_name" required></div>
    <div><label>Email</label><input type="email" name="email"></div><div><label>Phone</label><input name="phone"></div><div><label>Department</label><input name="department"></div>
    <div><label>Job title</label><input name="job_title"></div><div><label>Date joined</label><input type="date" name="date_joined"></div>
    <div><label>Employment status</label><select name="employment_status"><option>Active</option><option>On leave</option><option>Suspended</option><option>Inactive</option><option>Retired</option></select></div>
    <div><label>Assigned duty</label><select name="assigned_duty"><option value="">-- Select --</option>{% for d in duties %}<option>{{d.name}}</option>{% endfor %}</select></div></div><label>Notes</label><textarea name="notes"></textarea><button class="btn">Save employee</button></form></div>
    <div class="card"><h2>Employee register ({{rows|length}})</h2><div class="table-wrap"><table><tr><th>Number</th><th>Name</th><th>Department</th><th>Employment</th><th>Duty</th><th></th></tr>
    {% for e in rows %}<tr><td>{{e.employee_no}}</td><td>{{e.first_name}} {{e.last_name}}</td><td>{{e.department or '—'}}</td><td>{{e.employment_status}}</td><td>{{e.assigned_duty or '—'}}</td><td><a class="btn small" href="{{url_for('employee_detail',eid=e.id)}}">Open record</a></td></tr>{% else %}<tr><td colspan="6">No employee records.</td></tr>{% endfor %}</table></div></div>"""
    return page(body,rows=rows,duties=duties)

@app.route("/employee/<int:eid>",methods=["GET","POST"])
@login_required
def employee_detail(eid):
    with db() as c:
        e=c.execute("SELECT * FROM employees WHERE id=?",(eid,)).fetchone()
        if not e: return "Employee not found",404
        if request.method=="POST":
            f=request.form
            c.execute("""UPDATE employees SET first_name=?,last_name=?,email=?,phone=?,department=?,job_title=?,date_joined=?,employment_status=?,assigned_duty=?,notes=? WHERE id=?""",
              (f["first_name"],f["last_name"],f.get("email"),f.get("phone"),f.get("department"),f.get("job_title"),f.get("date_joined"),f["employment_status"],f.get("assigned_duty"),f.get("notes"),eid))
            c.execute("INSERT INTO movements(employee_id,movement_type,from_value,to_value,effective_date,authorized_by,notes) VALUES(?,?,?,?,?,?,?)",
              (eid,"Profile update",e["employment_status"],f["employment_status"],date.today().isoformat(),session["admin"],"Profile details updated"))
            flash("Employee details updated.")
            return redirect(url_for("employee_detail",eid=eid))
        e=c.execute("SELECT * FROM employees WHERE id=?",(eid,)).fetchone()
        ec=c.execute("""SELECT ec.*,co.name course_name FROM employee_courses ec JOIN courses co ON co.id=ec.course_id WHERE employee_id=? ORDER BY ec.id DESC""",(eid,)).fetchall()
        issues=c.execute("""SELECT ei.*,eq.name,eq.serial_no,eq.category,eq.condition_status FROM equipment_issues ei JOIN equipment eq ON eq.id=ei.equipment_id WHERE ei.employee_id=? ORDER BY ei.id DESC""",(eid,)).fetchall()
        leaves=c.execute("SELECT * FROM leave_records WHERE employee_id=? ORDER BY id DESC",(eid,)).fetchall()
        disc=c.execute("SELECT * FROM disciplinary_records WHERE employee_id=? ORDER BY id DESC",(eid,)).fetchall()
        moves=c.execute("SELECT * FROM movements WHERE employee_id=? ORDER BY id DESC",(eid,)).fetchall()
        docs=c.execute("SELECT * FROM documents WHERE employee_id=? ORDER BY id DESC",(eid,)).fetchall()
        courses=c.execute("SELECT * FROM courses ORDER BY name").fetchall()
        equipment=c.execute("SELECT * FROM equipment ORDER BY name").fetchall()
        duties=c.execute("SELECT * FROM duties ORDER BY name").fetchall()
    status=eligibility(eid)
    body="""<h1>{{e.first_name}} {{e.last_name}} <span class="muted">· {{e.employee_no}}</span></h1>
    <div class="card"><h2>Duty eligibility</h2><p><span class="pill {{'good' if result.eligible else 'bad'}}">{{'ELIGIBLE' if result.eligible else 'NOT ELIGIBLE'}}</span> &nbsp; Assigned duty: {{result.duty or e.assigned_duty or 'Not configured'}}</p>
    {% for label,ok,msg in result.checks %}<p>{{'✓' if ok else '✕'}} {{label}} — <span class="muted">{{msg}}</span></p>{% endfor %}
    {% for r in result.reasons %}<p class="pill bad">{{r}}</p>{% endfor %}<p class="muted">This is a duty eligibility flag, not an automatic employment termination decision.</p></div>
    <div class="card"><h2>Employee details</h2><form method="post"><div class="formgrid">
    {% for key,label in [('first_name','First name'),('last_name','Last name'),('email','Email'),('phone','Phone'),('department','Department'),('job_title','Job title'),('date_joined','Date joined')] %}
    <div><label>{{label}}</label><input name="{{key}}" value="{{e[key] or ''}}" {% if key=='date_joined' %}type="date"{% endif %}></div>{% endfor %}
    <div><label>Employment status</label><select name="employment_status">{% for s in ['Active','On leave','Suspended','Inactive','Retired'] %}<option {{'selected' if e.employment_status==s else ''}}>{{s}}</option>{% endfor %}</select></div>
    <div><label>Assigned duty</label><select name="assigned_duty"><option value="">-- None --</option>{% for d in duties %}<option {{'selected' if e.assigned_duty==d.name else ''}}>{{d.name}}</option>{% endfor %}</select></div></div>
    <label>Notes</label><textarea name="notes">{{e.notes or ''}}</textarea><button class="btn">Update profile</button></form></div>
    <div class="card"><h2>Training records</h2><form method="post" action="{{url_for('add_course_record',eid=e.id)}}"><div class="formgrid"><div><label>Course</label><select name="course_id">{% for x in courses %}<option value="{{x.id}}">{{x.name}}</option>{% endfor %}</select></div><div><label>Status</label><select name="status"><option>Pending</option><option>In progress</option><option>Completed</option><option>Failed</option></select></div><div><label>Date started</label><input type="date" name="date_started"></div><div><label>Date completed</label><input type="date" name="date_completed"></div><div><label>Expiry date (optional)</label><input type="date" name="expiry_date"></div><div><label>Certificate reference</label><input name="certificate_ref"></div></div><button class="btn">Add training record</button></form>
    <div class="table-wrap"><table><tr><th>Course</th><th>Status</th><th>Completed</th><th>Expires</th></tr>{% for x in ec %}<tr><td>{{x.course_name}}</td><td>{{x.status}}</td><td>{{x.date_completed or '—'}}</td><td>{{x.expiry_date or '—'}}</td></tr>{% else %}<tr><td colspan="4">No training records.</td></tr>{% endfor %}</table></div></div>
    <div class="card"><h2>Equipment allocation</h2><form method="post" action="{{url_for('issue_equipment',eid=e.id)}}"><div class="formgrid"><div><label>Equipment</label><select name="equipment_id">{% for x in equipment %}<option value="{{x.id}}">{{x.name}} — {{x.serial_no or 'no serial'}}</option>{% endfor %}</select></div><div><label>Date issued</label><input type="date" name="date_issued" value="{{today}}"></div><div><label>Issued by</label><input name="issued_by" value="{{session.get('admin')}}"></div><div><label>Condition at issue</label><input name="issue_condition"></div></div><button class="btn">Issue equipment</button></form>
    <div class="table-wrap"><table><tr><th>Equipment</th><th>Serial</th><th>Issued</th><th>Returned</th><th>Condition</th><th>Action</th></tr>{% for x in issues %}<tr><td>{{x.name}}</td><td>{{x.serial_no or '—'}}</td><td>{{x.date_issued}}</td><td>{{x.date_returned or 'Outstanding'}}</td><td>{{x.condition_status}}</td><td>{% if not x.date_returned %}<form method="post" action="{{url_for('return_equipment',iid=x.id,eid=e.id)}}"><input type="hidden" name="return_condition" value="Returned"><button class="btn small secondary">Mark returned</button></form>{% endif %}</td></tr>{% else %}<tr><td colspan="6">No equipment issued.</td></tr>{% endfor %}</table></div></div>
    <div class="card"><h2>Leave management</h2><form method="post" action="{{url_for('add_leave',eid=e.id)}}"><div class="formgrid"><div><label>Leave type</label><input name="leave_type" required placeholder="Annual / Sick / Other"></div><div><label>Start</label><input type="date" name="start_date"></div><div><label>End</label><input type="date" name="end_date"></div><div><label>Status</label><select name="status"><option>Pending</option><option>Approved</option><option>Rejected</option></select></div></div><label>Reason</label><input name="reason"><button class="btn">Add leave record</button></form>
    <table><tr><th>Type</th><th>Dates</th><th>Status</th><th>Reason</th></tr>{% for x in leaves %}<tr><td>{{x.leave_type}}</td><td>{{x.start_date}} – {{x.end_date}}</td><td>{{x.status}}</td><td>{{x.reason}}</td></tr>{% else %}<tr><td colspan="4">No leave records.</td></tr>{% endfor %}</table></div>
    <div class="card"><h2>Disciplinary records</h2><form method="post" action="{{url_for('add_discipline',eid=e.id)}}"><div class="formgrid"><div><label>Incident date</label><input type="date" name="incident_date"></div><div><label>Category</label><input name="category"></div><div><label>Review date</label><input type="date" name="review_date"></div><div><label>Status</label><select name="status"><option>Open</option><option>Under review</option><option>Closed</option></select></div></div><label>Description</label><textarea name="description"></textarea><label>Action taken</label><textarea name="action_taken"></textarea><button class="btn">Add record</button></form>
    {% for x in disc %}<p><b>{{x.incident_date}} · {{x.category}}</b> — {{x.status}}<br>{{x.description}}<br><span class="muted">{{x.action_taken}}</span></p>{% else %}<p class="muted">No disciplinary records.</p>{% endfor %}</div>
    <div class="card"><h2>Promotions, transfers and employee history</h2><form method="post" action="{{url_for('add_movement',eid=e.id)}}"><div class="formgrid"><div><label>Change type</label><select name="movement_type"><option>Promotion</option><option>Transfer</option><option>Appointment</option><option>Other</option></select></div><div><label>From</label><input name="from_value"></div><div><label>To</label><input name="to_value"></div><div><label>Effective date</label><input type="date" name="effective_date"></div><div><label>Authorized by</label><input name="authorized_by"></div></div><label>Notes</label><input name="notes"><button class="btn">Record change</button></form>
    <table><tr><th>Type</th><th>From → To</th><th>Date</th><th>Authorized by</th></tr>{% for x in moves %}<tr><td>{{x.movement_type}}</td><td>{{x.from_value}} → {{x.to_value}}</td><td>{{x.effective_date}}</td><td>{{x.authorized_by}}</td></tr>{% else %}<tr><td colspan="4">No history recorded.</td></tr>{% endfor %}</table></div>
    <div class="card"><h2>Document uploads</h2><form method="post" enctype="multipart/form-data" action="{{url_for('upload_document',eid=e.id)}}"><div class="formgrid"><div><label>Document title</label><input name="title" required></div><div><label>Document type</label><input name="document_type" placeholder="Certificate / ID / Letter"></div><div><label>File</label><input type="file" name="file" required></div></div><button class="btn">Upload document</button></form>
    {% for x in docs %}<p><a href="{{url_for('download_document',docid=x.id)}}">{{x.title}}</a> <span class="muted">· {{x.document_type}} · {{x.uploaded_at}}</span></p>{% else %}<p class="muted">No documents uploaded.</p>{% endfor %}</div>"""
    return page(body,e=e,result=status,ec=ec,issues=issues,leaves=leaves,disc=disc,moves=moves,docs=docs,courses=courses,equipment=equipment,duties=duties,today=date.today().isoformat())

@app.route("/employee/<int:eid>/course",methods=["POST"])
@login_required
def add_course_record(eid):
    f=request.form
    with db() as c: c.execute("""INSERT INTO employee_courses(employee_id,course_id,date_started,date_completed,expiry_date,status,certificate_ref)
      VALUES(?,?,?,?,?,?,?)""",(eid,f["course_id"],f.get("date_started"),f.get("date_completed"),f.get("expiry_date"),f["status"],f.get("certificate_ref")))
    audit(eid,"Training record added",f"Course ID {f['course_id']} status {f['status']}")
    flash("Training record saved."); return redirect(url_for("employee_detail",eid=eid))

@app.route("/employee/<int:eid>/issue",methods=["POST"])
@login_required
def issue_equipment(eid):
    f=request.form
    with db() as c: c.execute("""INSERT INTO equipment_issues(employee_id,equipment_id,date_issued,issue_condition,issued_by)
      VALUES(?,?,?,?,?)""",(eid,f["equipment_id"],f["date_issued"],f.get("issue_condition"),f.get("issued_by")))
    audit(eid,"Equipment issued",f"Equipment ID {f['equipment_id']}")
    flash("Equipment issued."); return redirect(url_for("employee_detail",eid=eid))

@app.route("/employee/<int:eid>/return/<int:iid>",methods=["POST"])
@login_required
def return_equipment(eid,iid):
    with db() as c: c.execute("UPDATE equipment_issues SET date_returned=?,return_condition=? WHERE id=? AND employee_id=?",
      (date.today().isoformat(),request.form.get("return_condition"),iid,eid))
    audit(eid,"Equipment returned",f"Issue record {iid}")
    flash("Equipment marked returned."); return redirect(url_for("employee_detail",eid=eid))

@app.route("/employee/<int:eid>/leave",methods=["POST"])
@login_required
def add_leave(eid):
    f=request.form
    days=None
    try: days=(date.fromisoformat(f["end_date"])-date.fromisoformat(f["start_date"])).days+1
    except: pass
    with db() as c: c.execute("""INSERT INTO leave_records(employee_id,leave_type,start_date,end_date,days,status,approved_by,reason)
      VALUES(?,?,?,?,?,?,?,?)""",(eid,f.get("leave_type"),f.get("start_date"),f.get("end_date"),days,f.get("status"),session["admin"],f.get("reason")))
    audit(eid,"Leave record added",f.get("leave_type",""))
    flash("Leave record saved."); return redirect(url_for("employee_detail",eid=eid))

@app.route("/employee/<int:eid>/discipline",methods=["POST"])
@login_required
def add_discipline(eid):
    f=request.form
    with db() as c: c.execute("""INSERT INTO disciplinary_records(employee_id,incident_date,category,description,action_taken,review_date,status)
      VALUES(?,?,?,?,?,?,?)""",(eid,f.get("incident_date"),f.get("category"),f.get("description"),f.get("action_taken"),f.get("review_date"),f.get("status")))
    audit(eid,"Disciplinary record added",f.get("category",""))
    flash("Disciplinary record saved."); return redirect(url_for("employee_detail",eid=eid))

@app.route("/employee/<int:eid>/movement",methods=["POST"])
@login_required
def add_movement(eid):
    f=request.form
    with db() as c: c.execute("""INSERT INTO movements(employee_id,movement_type,from_value,to_value,effective_date,authorized_by,notes)
      VALUES(?,?,?,?,?,?,?)""",(eid,f.get("movement_type"),f.get("from_value"),f.get("to_value"),f.get("effective_date"),f.get("authorized_by"),f.get("notes")))
    audit(eid,"Employee history updated",f.get("movement_type",""))
    flash("Employee history updated."); return redirect(url_for("employee_detail",eid=eid))

@app.route("/employee/<int:eid>/upload",methods=["POST"])
@login_required
def upload_document(eid):
    f=request.files.get("file")
    if not f or not f.filename: flash("Choose a file."); return redirect(url_for("employee_detail",eid=eid))
    original=secure_filename(f.filename); ext=original.rsplit(".",1)[-1].lower() if "." in original else ""
    if ext not in ALLOWED_EXT: flash("File type not allowed."); return redirect(url_for("employee_detail",eid=eid))
    stored=secrets.token_hex(12)+"_"+original
    f.save(os.path.join(UPLOAD_DIR,stored))
    with db() as c: c.execute("INSERT INTO documents(employee_id,title,filename,stored_name,document_type) VALUES(?,?,?,?,?)",
       (eid,request.form.get("title"),original,stored,request.form.get("document_type")))
    audit(eid,"Document uploaded",original)
    flash("Document uploaded."); return redirect(url_for("employee_detail",eid=eid))

@app.route("/document/<int:docid>")
@login_required
def download_document(docid):
    with db() as c: d=c.execute("SELECT * FROM documents WHERE id=?",(docid,)).fetchone()
    if not d: return "Document not found",404
    return send_from_directory(UPLOAD_DIR,d["stored_name"],as_attachment=True,download_name=d["filename"])

@app.route("/courses",methods=["GET","POST"])
@login_required
def courses():
    if request.method=="POST":
        f=request.form
        try:
            with db() as c: c.execute("INSERT INTO courses(name,description,validity_months) VALUES(?,?,?)",(f["name"],f.get("description"),int(f.get("validity_months") or 0)))
            flash("Course added.")
        except sqlite3.IntegrityError: flash("That course already exists.")
        return redirect(url_for("courses"))
    with db() as c: rows=c.execute("SELECT * FROM courses ORDER BY name").fetchall()
    body="""<h1>Courses and training catalogue</h1><div class="card"><form method="post"><div class="formgrid"><div><label>Course name</label><input name="name" required></div><div><label>Validity in months (0 = no expiry)</label><input type="number" min="0" name="validity_months" value="0"></div></div><label>Description</label><input name="description"><button class="btn">Add course</button></form></div><div class="card"><table><tr><th>Course</th><th>Description</th><th>Validity months</th></tr>{% for x in rows %}<tr><td>{{x.name}}</td><td>{{x.description}}</td><td>{{x.validity_months}}</td></tr>{% endfor %}</table></div>"""
    return page(body,rows=rows)

@app.route("/equipment",methods=["GET","POST"])
@login_required
def equipment():
    if request.method=="POST":
        f=request.form
        try:
            with db() as c: c.execute("INSERT INTO equipment(name,serial_no,category,condition_status,notes) VALUES(?,?,?,?,?)",
              (f["name"],f.get("serial_no") or None,f.get("category"),f.get("condition_status"),f.get("notes")))
            flash("Equipment added.")
        except sqlite3.IntegrityError: flash("Serial number already exists.")
        return redirect(url_for("equipment"))
    with db() as c: rows=c.execute("SELECT * FROM equipment ORDER BY name").fetchall()
    body="""<h1>Equipment register</h1><div class="card"><form method="post"><div class="formgrid"><div><label>Equipment name</label><input name="name" required></div><div><label>Serial number</label><input name="serial_no"></div><div><label>Category</label><input name="category" required placeholder="Safety / Electrical / Mechanical"></div><div><label>Condition</label><select name="condition_status"><option>Serviceable</option><option>Unserviceable</option><option>Under repair</option></select></div></div><label>Notes</label><input name="notes"><button class="btn">Add equipment</button></form></div><div class="card"><table><tr><th>Name</th><th>Serial</th><th>Category</th><th>Condition</th></tr>{% for x in rows %}<tr><td>{{x.name}}</td><td>{{x.serial_no or '—'}}</td><td>{{x.category}}</td><td>{{x.condition_status}}</td></tr>{% endfor %}</table></div>"""
    return page(body,rows=rows)

@app.route("/duties",methods=["GET","POST"])
@login_required
def duties():
    if request.method=="POST":
        f=request.form
        with db() as c:
            if f.get("action")=="duty":
                try: c.execute("INSERT INTO duties(name,description) VALUES(?,?)",(f["name"],f.get("description")))
                except sqlite3.IntegrityError: flash("Duty already exists.")
            elif f.get("action")=="course":
                c.execute("INSERT OR IGNORE INTO duty_courses(duty_id,course_id) VALUES(?,?)",(f["duty_id"],f["course_id"]))
            elif f.get("action")=="equipment":
                c.execute("INSERT OR IGNORE INTO duty_equipment(duty_id,category) VALUES(?,?)",(f["duty_id"],f["category"]))
        flash("Duty requirements saved."); return redirect(url_for("duties"))
    with db() as c:
        ds=c.execute("SELECT * FROM duties ORDER BY name").fetchall()
        cs=c.execute("SELECT * FROM courses ORDER BY name").fetchall()
        cats=c.execute("SELECT DISTINCT category FROM equipment WHERE category IS NOT NULL ORDER BY category").fetchall()
        reqs=c.execute("""SELECT d.name duty,c.name course FROM duty_courses x JOIN duties d ON d.id=x.duty_id JOIN courses c ON c.id=x.course_id ORDER BY d.name""").fetchall()
        eqs=c.execute("SELECT d.name duty,x.category FROM duty_equipment x JOIN duties d ON d.id=x.duty_id ORDER BY d.name").fetchall()
    body="""<h1>Duties and eligibility requirements</h1><div class="card"><h2>Create duty</h2><form method="post"><input type="hidden" name="action" value="duty"><label>Duty name</label><input name="name" required><label>Description</label><input name="description"><button class="btn">Create duty</button></form></div>
    <div class="card"><h2>Require a course for a duty</h2><form method="post"><input type="hidden" name="action" value="course"><div class="formgrid"><div><label>Duty</label><select name="duty_id">{% for d in ds %}<option value="{{d.id}}">{{d.name}}</option>{% endfor %}</select></div><div><label>Required course</label><select name="course_id">{% for c in cs %}<option value="{{c.id}}">{{c.name}}</option>{% endfor %}</select></div></div><button class="btn">Add course requirement</button></form><p class="muted">{% for r in reqs %}{{r.duty}} requires {{r.course}} · {% endfor %}</p></div>
    <div class="card"><h2>Require an equipment category</h2><form method="post"><input type="hidden" name="action" value="equipment"><div class="formgrid"><div><label>Duty</label><select name="duty_id">{% for d in ds %}<option value="{{d.id}}">{{d.name}}</option>{% endfor %}</select></div><div><label>Equipment category</label><input name="category" list="cats" required><datalist id="cats">{% for x in cats %}<option value="{{x.category}}">{% endfor %}</datalist></div></div><button class="btn">Add equipment requirement</button></form><p class="muted">{% for x in eqs %}{{x.duty}} requires {{x.category}} · {% endfor %}</p></div>"""
    return page(body,ds=ds,cs=cs,cats=cats,reqs=reqs,eqs=eqs)

@app.route("/leave")
@login_required
def leave_list():
    with db() as c: rows=c.execute("""SELECT l.*,e.employee_no,e.first_name,e.last_name FROM leave_records l JOIN employees e ON e.id=l.employee_id ORDER BY l.id DESC""").fetchall()
    body="""<h1>Leave register</h1><div class="card"><table><tr><th>Employee</th><th>Leave</th><th>Dates</th><th>Days</th><th>Status</th><th>Reason</th></tr>{% for x in rows %}<tr><td>{{x.employee_no}} — {{x.first_name}} {{x.last_name}}</td><td>{{x.leave_type}}</td><td>{{x.start_date}} to {{x.end_date}}</td><td>{{x.days or '—'}}</td><td>{{x.status}}</td><td>{{x.reason}}</td></tr>{% else %}<tr><td colspan="6">No leave records.</td></tr>{% endfor %}</table></div>"""
    return page(body,rows=rows)

@app.route("/discipline")
@login_required
def discipline_list():
    with db() as c: rows=c.execute("""SELECT d.*,e.employee_no,e.first_name,e.last_name FROM disciplinary_records d JOIN employees e ON e.id=d.employee_id ORDER BY d.id DESC""").fetchall()
    body="""<h1>Disciplinary register</h1><div class="card"><table><tr><th>Employee</th><th>Date</th><th>Category</th><th>Description</th><th>Action</th><th>Status</th></tr>{% for x in rows %}<tr><td>{{x.employee_no}} — {{x.first_name}} {{x.last_name}}</td><td>{{x.incident_date}}</td><td>{{x.category}}</td><td>{{x.description}}</td><td>{{x.action_taken}}</td><td>{{x.status}}</td></tr>{% else %}<tr><td colspan="6">No records.</td></tr>{% endfor %}</table></div>"""
    return page(body,rows=rows)

@app.route("/reports")
@login_required
def reports():
    with db() as c:
        emps=c.execute("SELECT id,employee_no,first_name,last_name,assigned_duty,employment_status FROM employees ORDER BY employee_no").fetchall()
        logs=c.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 100").fetchall()
    results=[(e,eligibility(e["id"])) for e in emps]
    body="""<h1>Eligibility report and audit log</h1><div class="card"><a class="btn" href="{{url_for('export_csv')}}">Export employee eligibility CSV</a><div class="table-wrap"><table><tr><th>Employee</th><th>Duty</th><th>Eligibility</th><th>Reasons</th></tr>{% for e,r in results %}<tr><td>{{e.employee_no}} — {{e.first_name}} {{e.last_name}}</td><td>{{e.assigned_duty or '—'}}</td><td><span class="pill {{'good' if r.eligible else 'bad'}}">{{'ELIGIBLE' if r.eligible else 'NOT ELIGIBLE'}}</span></td><td>{{r.reasons|join('; ')}}</td></tr>{% endfor %}</table></div></div>
    <div class="card"><h2>Recent administrator activity</h2><table><tr><th>Date</th><th>Admin</th><th>Employee ID</th><th>Action</th><th>Details</th></tr>{% for x in logs %}<tr><td>{{x.created_at}}</td><td>{{x.admin_username}}</td><td>{{x.employee_id or '—'}}</td><td>{{x.action}}</td><td>{{x.details}}</td></tr>{% else %}<tr><td colspan="5">No audit entries.</td></tr>{% endfor %}</table></div>"""
    return page(body,results=results,logs=logs)

@app.route("/export.csv")
@login_required
def export_csv():
    with db() as c: emps=c.execute("SELECT * FROM employees ORDER BY employee_no").fetchall()
    out=io.StringIO(); w=csv.writer(out)
    w.writerow(["Employee number","Name","Department","Assigned duty","Employment status","Duty eligibility","Reasons"])
    for e in emps:
        r=eligibility(e["id"])
        w.writerow([e["employee_no"],e["first_name"]+" "+e["last_name"],e["department"],e["assigned_duty"],e["employment_status"],"ELIGIBLE" if r["eligible"] else "NOT ELIGIBLE","; ".join(r["reasons"])])
    return Response("\ufeff"+out.getvalue(),mimetype="text/csv",headers={"Content-Disposition":"attachment; filename=employee_eligibility_report.csv"})

@app.route("/change-password",methods=["GET","POST"])
@login_required
def change_password():
    if request.method=="POST":
        old=request.form.get("old"); new=request.form.get("new")
        with db() as c: a=c.execute("SELECT * FROM admins WHERE username=?",(session["admin"],)).fetchone()
        if not check_password_hash(a["password_hash"],old or ""): flash("Current password is incorrect.")
        elif len(new or "")<10: flash("New password must be at least 10 characters.")
        else:
            with db() as c: c.execute("UPDATE admins SET password_hash=? WHERE id=?",(generate_password_hash(new),a["id"]))
            flash("Password changed successfully."); return redirect(url_for("dashboard"))
    body="""<h1>Change administrator password</h1><div class="card" style="max-width:500px"><form method="post"><label>Current password</label><input type="password" name="old" required><label>New password (minimum 10 characters)</label><input type="password" name="new" required minlength="10"><button class="btn">Change password</button></form></div>"""
    return page(body)

@app.errorhandler(413)
def too_large(e): return "Upload too large. Maximum file size is 15 MB.",413

init_db()

if __name__ == "__main__":
    import sys
    if "--desktop" in sys.argv:
        try:
            import webview
            def run_server(): app.run(host="127.0.0.1",port=5055,debug=False,use_reloader=False)
            threading.Thread(target=run_server,daemon=True).start()
            webview.create_window("Employee Management System","http://127.0.0.1:5055",width=1360,height=900)
            webview.start()
        except ImportError:
            print("PyWebView not installed. Install requirements and try again.")
    else:
        app.run(host="127.0.0.1",port=5000,debug=False)
