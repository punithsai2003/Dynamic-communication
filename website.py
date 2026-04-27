import os, sqlite3, secrets, json, smtplib, html as html_module

# ── Load .env file into environment variables ──────────────────────────────────
_env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
if os.path.exists(_env_path):
    with open(_env_path) as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith('#') and '=' in _line:
                _k, _v = _line.split('=', 1)
                os.environ.setdefault(_k.strip(), _v.strip())
from datetime import datetime, timedelta
from functools import wraps
from io import BytesIO
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask import (Flask, render_template_string, render_template, request,
                   redirect, url_for, session, send_from_directory, send_file,
                   jsonify, flash, get_flashed_messages)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

# ── Email config (set these as environment variables on your server) 
SMTP_HOST     = os.environ.get('SMTP_HOST',     'smtp.gmail.com')
SMTP_PORT     = int(os.environ.get('SMTP_PORT', '587'))
SMTP_USER     = os.environ.get('SMTP_USER',     '')
SMTP_PASS     = os.environ.get('SMTP_PASS',     '')
EMAIL_FROM    = os.environ.get('EMAIL_FROM',    SMTP_USER)
SITE_URL      = os.environ.get('SITE_URL',      'http://localhost:5001')

# ── Host (admin) email — always gets role='host' and auto-approved ──
HOST_EMAIL    = os.environ.get('HOST_EMAIL',    '')

try:
    from app import build_pdf, build_excel
    PDF_ENABLED = True
except Exception as _pdf_err:
    import sys
    print(f'[WARNING] PDF/Excel disabled — app.py import failed: {_pdf_err}', file=sys.stderr)
    PDF_ENABLED = False

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', secrets.token_hex(32))

# ── Company Logo SVG (WiFi-in-circle with crosshairs, dark navy) 
LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="72" height="72">
  <circle cx="50" cy="50" r="47" fill="none" stroke="#1a1464" stroke-width="4"/>
  <line x1="50" y1="3" x2="50" y2="19" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
  <line x1="50" y1="81" x2="50" y2="97" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
  <line x1="3" y1="50" x2="19" y2="50" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
  <line x1="81" y1="50" x2="97" y2="50" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
  <circle cx="50" cy="64" r="4" fill="#1a1464"/>
  <path d="M38 56 Q50 44 62 56" fill="none" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
  <path d="M28 47 Q50 29 72 47" fill="none" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
  <path d="M18 38 Q50 14 82 38" fill="none" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
</svg>"""

LOGO_SVG_SMALL = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="38" height="38" style="flex-shrink:0">
  <circle cx="50" cy="50" r="47" fill="none" stroke="#0e1f5e" stroke-width="4"/>
  <line x1="50" y1="3" x2="50" y2="19" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
  <line x1="50" y1="81" x2="50" y2="97" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
  <line x1="3" y1="50" x2="19" y2="50" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
  <line x1="81" y1="50" x2="97" y2="50" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
  <circle cx="50" cy="64" r="4" fill="#0e1f5e"/>
  <path d="M38 56 Q50 44 62 56" fill="none" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
  <path d="M28 47 Q50 29 72 47" fill="none" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
  <path d="M18 38 Q50 14 82 38" fill="none" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
</svg>"""
DB = 'dcpltd.db'
UPLOAD_DIR = 'project_files'
ALLOWED = {'pdf', 'xlsx', 'xls'}
os.makedirs(UPLOAD_DIR, exist_ok=True)
app.config.update(UPLOAD_FOLDER=UPLOAD_DIR, MAX_CONTENT_LENGTH=100*1024*1024)

# DATABASE
def get_db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

def init_db():
    db = get_db()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            name     TEXT NOT NULL,
            email    TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role     TEXT DEFAULT 'user',
            status   TEXT DEFAULT 'pending',
            created  TEXT DEFAULT(datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS user_whitelist(
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            email    TEXT UNIQUE NOT NULL,
            note     TEXT DEFAULT '',
            added_at TEXT DEFAULT(datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS reset_tokens(
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL,
            token      TEXT UNIQUE NOT NULL,
            expires_at TEXT NOT NULL,
            used       INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS projects(
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            enodeb_id    TEXT NOT NULL,
            site_code    TEXT,
            site_name    TEXT,
            site_address TEXT,
            status       TEXT DEFAULT 'On-going',
            notes        TEXT,
            pdf_file     TEXT,
            excel_file   TEXT,
            added_by     INTEGER,
            created      TEXT DEFAULT(datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS asbuilt_saves(
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id   TEXT NOT NULL DEFAULT 'default',
            form_data    TEXT NOT NULL,
            img_data     TEXT DEFAULT '',
            collab_comments TEXT DEFAULT '',
            saved_by     INTEGER,
            saved_by_name TEXT,
            saved_at     TEXT DEFAULT(datetime('now','localtime'))
        );
    """)
    # Migrations: add new columns to existing databases
    migrations = [
        "ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'user'",
        "ALTER TABLE users ADD COLUMN status TEXT DEFAULT 'pending'",
        "ALTER TABLE asbuilt_saves ADD COLUMN img_data TEXT DEFAULT ''",
        "ALTER TABLE asbuilt_saves ADD COLUMN site_label TEXT DEFAULT ''",
        "ALTER TABLE asbuilt_saves ADD COLUMN deleted INTEGER DEFAULT 0",
    ]
    for m in migrations:
        try: db.execute(m); db.commit()
        except Exception: pass
    # Ensure host account is always active
    if HOST_EMAIL:
        db.execute("UPDATE users SET role='host', status='active' WHERE email=?", (HOST_EMAIL,))
    # Auto-activate any existing users who were created before status column existed
    db.execute("UPDATE users SET status='active' WHERE status='pending' AND role='host'")
    db.commit(); db.close()

def get_stats():
    db = get_db()
    s = dict(
        completed =db.execute("SELECT COUNT(*) FROM projects WHERE status='Completed'").fetchone()[0],
        ongoing   =db.execute("SELECT COUNT(*) FROM projects WHERE status='On-going'").fetchone()[0],
        upcoming  =db.execute("SELECT COUNT(*) FROM projects WHERE status='Up-coming'").fetchone()[0],
    )
    s['total'] = sum(s.values())
    db.close(); return s

# AUTH HELPERS
def login_required(f):
    @wraps(f)
    def d(*a, **k):
        if 'uid' not in session: return redirect(url_for('login'))
        return f(*a, **k)
    return d

def me():
    if 'uid' not in session: return None
    db = get_db(); u = db.execute('SELECT * FROM users WHERE id=?',(session['uid'],)).fetchone(); db.close(); return u

def allowed(fn):
    return '.' in fn and fn.rsplit('.',1)[1].lower() in ALLOWED

def host_required(f):
    @wraps(f)
    def d(*a, **k):
        if 'uid' not in session: return redirect(url_for('login'))
        u = me()
        if not u or u['role'] != 'host':
            flash('Admin access required.', 'error')
            return redirect('/dashboard')
        return f(*a, **k)
    return d

def send_email(to_addr, subject, body_html, body_text=''):
    """Send email via SMTP. Returns True on success, False on failure."""
    if not SMTP_USER or not SMTP_PASS:
        return False  # Email not configured
    try:
        msg = MIMEMultipart('alternative')
        msg['Subject'] = subject
        msg['From']    = EMAIL_FROM
        msg['To']      = to_addr
        if body_text:
            msg.attach(MIMEText(body_text, 'plain'))
        msg.attach(MIMEText(body_html, 'html'))
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as s:
            s.ehlo(); s.starttls(); s.ehlo()
            s.login(SMTP_USER, SMTP_PASS)
            s.sendmail(EMAIL_FROM, to_addr, msg.as_string())
        return True
    except Exception as e:
        print(f'[EMAIL ERROR] {e}')
        return False

def notify_host_new_registration(name, email):
    """Email host when a new user registers and is awaiting approval."""
    if not HOST_EMAIL: return
    subject = f'New Registration Request — {name}'
    html = f"""
    <div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:32px;background:#f3f6fb;border-radius:12px">
      <h2 style="color:#0e1f5e;margin-bottom:8px">New Registration Request</h2>
      <p style="color:#637897;font-size:15px;margin-bottom:24px">A new user has registered and is awaiting your approval.</p>
      <table style="width:100%;border-collapse:collapse;background:#fff;border-radius:8px;overflow:hidden">
        <tr><td style="padding:12px 16px;font-weight:700;color:#0e1f5e;background:#f7faff;width:120px">Name</td><td style="padding:12px 16px;color:#374151">{name}</td></tr>
        <tr><td style="padding:12px 16px;font-weight:700;color:#0e1f5e;background:#f7faff">Email</td><td style="padding:12px 16px;color:#374151">{email}</td></tr>
      </table>
      <a href="{SITE_URL}/admin/users" style="display:inline-block;margin-top:24px;padding:12px 28px;background:#1555c8;color:#fff;border-radius:8px;text-decoration:none;font-weight:700">Review in Admin Panel →</a>
    </div>"""
    send_email(HOST_EMAIL, subject, html, f'New registration: {name} ({email}). Approve at {SITE_URL}/admin/users')

# SHARED CSS
CSS = """
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,300;0,9..40,400;0,9..40,500;0,9..40,600;0,9..40,700;0,9..40,800;1,9..40,400&family=DM+Serif+Display:ital@0;1&display=swap');
:root{
  --navy:#0e1f5e;--blue:#1555c8;--blue2:#1d72e8;--blue3:#4a9eff;
  --light:#deeeff;--bg:#f3f6fb;--white:#fff;--text:#0e1f5e;
  --muted:#637897;--border:#d8e4f0;--shadow:0 4px 28px rgba(14,31,94,.11);
  --radius:14px;--footer-bg:#08112e;
}
*,::before,::after{box-sizing:border-box;margin:0;padding:0}
html{scroll-behavior:smooth}
body{font-family:'DM Sans',system-ui,sans-serif;background:var(--bg);color:var(--text);line-height:1.6}
a{text-decoration:none;color:inherit}
img{max-width:100%}

/* Buttons */
.btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;padding:10px 22px;border-radius:9px;border:none;cursor:pointer;font-size:14px;font-weight:600;font-family:inherit;transition:all .18s;white-space:nowrap}
.btn:hover{transform:translateY(-2px)}
.btn-primary{background:var(--blue);color:#fff;box-shadow:0 4px 14px rgba(21,85,200,.3)}
.btn-primary:hover{background:var(--navy);box-shadow:0 6px 20px rgba(14,31,94,.35)}
.btn-outline{background:transparent;border:2px solid var(--blue);color:var(--blue)}
.btn-outline:hover{background:var(--blue);color:#fff}
.btn-white{background:#fff;color:var(--navy);box-shadow:var(--shadow)}
.btn-white:hover{background:var(--light)}
.btn-ghost{background:rgba(255,255,255,.15);color:#fff;border:1px solid rgba(255,255,255,.3)}
.btn-ghost:hover{background:rgba(255,255,255,.25)}
.btn-danger{background:#e53e3e;color:#fff}
.btn-danger:hover{background:#c53030}
.btn-success{background:#276749;color:#fff}
.btn-sm{padding:6px 14px;font-size:12px;border-radius:7px}
.btn-lg{padding:14px 36px;font-size:16px}

/* Forms */
.form-group{margin-bottom:20px}
.form-group label{display:block;font-size:13px;font-weight:600;color:var(--navy);margin-bottom:7px;letter-spacing:.2px}
.form-control{width:100%;padding:11px 15px;border:1.5px solid var(--border);border-radius:9px;font-size:14px;font-family:inherit;background:#fff;color:var(--text);transition:border-color .15s,box-shadow .15s}
.form-control:focus{outline:none;border-color:var(--blue);box-shadow:0 0 0 3.5px rgba(21,85,200,.11)}
.form-control::placeholder{color:#b0bec9}
select.form-control{cursor:pointer;appearance:none;background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 12 12'%3E%3Cpath fill='%23637897' d='M6 8L1 3h10z'/%3E%3C/svg%3E");background-repeat:no-repeat;background-position:right 14px center}
textarea.form-control{resize:vertical;min-height:90px}
.form-hint{font-size:12px;color:var(--muted);margin-top:5px}

/* Alerts */
.alert{padding:13px 18px;border-radius:9px;margin-bottom:18px;font-size:13px;font-weight:500;display:flex;align-items:flex-start;gap:10px}
.alert-success{background:#f0fdf4;color:#166534;border:1px solid #bbf7d0}
.alert-error{background:#fef2f2;color:#991b1b;border:1px solid #fecaca}
.alert-info{background:#eff6ff;color:#1e40af;border:1px solid #bfdbfe}

/* Cards */
.card{background:#fff;border-radius:var(--radius);box-shadow:var(--shadow);overflow:hidden}
.card-header{padding:20px 24px;border-bottom:1px solid var(--border)}
.card-body{padding:24px}

/* Badges */
.badge{display:inline-block;padding:4px 12px;border-radius:20px;font-size:11px;font-weight:700;letter-spacing:.4px;text-transform:uppercase}
.badge-Completed{background:#dcfce7;color:#166534}
.badge-On-going{background:#dbeafe;color:#1e40af}
.badge-Up-coming{background:#fef9c3;color:#854d0e}

/* Tables */
.data-table{width:100%;border-collapse:collapse;background:#fff;border-radius:var(--radius);overflow:hidden;box-shadow:var(--shadow)}
.data-table th{background:var(--navy);color:#fff;padding:13px 16px;font-size:11px;letter-spacing:.6px;text-align:left;font-weight:600;text-transform:uppercase}
.data-table td{padding:12px 16px;font-size:13px;border-bottom:1px solid var(--border);vertical-align:middle}
.data-table tr:last-child td{border-bottom:none}
.data-table tr:hover td{background:#f7faff}
.data-table a{color:var(--blue);font-weight:600}
.data-table a:hover{text-decoration:underline}

/* Layout */
.container{max-width:1240px;margin:0 auto;padding:0 28px}
.section{padding:72px 0}
.section-sm{padding:44px 0}
.page-wrap{min-height:100vh;display:flex;flex-direction:column}
.page-content{flex:1}

/* ── NAVIGATION */
.main-nav{position:sticky;top:0;z-index:1000;background:#fff;border-bottom:1px solid var(--border);box-shadow:0 2px 16px rgba(14,31,94,.07)}
.nav-inner{width:100%;padding:0 16px;height:70px;display:flex;align-items:center;gap:0}
.nav-logo{display:flex;flex-direction:row;align-items:center;gap:10px;flex-shrink:0;cursor:pointer;text-decoration:none}
.nav-logo .lg-main{font-size:15px;font-weight:800;color:var(--navy);letter-spacing:-.3px;line-height:1.2}
.nav-logo .lg-sub{font-size:10px;font-weight:500;color:var(--blue);letter-spacing:.5px}
.nav-links{display:flex;list-style:none;gap:2px;flex:1;justify-content:center;align-items:center}
.nav-links a{padding:8px 15px;border-radius:8px;font-size:14px;font-weight:500;color:var(--muted);transition:all .15s}
.nav-links a:hover,.nav-links a.active{background:var(--light);color:var(--navy)}
.nav-auth{display:flex;align-items:center;gap:8px;flex-shrink:0}
.user-chip{display:flex;align-items:center;gap:9px;padding:6px 14px 6px 6px;border-radius:24px;background:var(--light);cursor:pointer}
.user-av{width:30px;height:30px;border-radius:50%;background:var(--blue);color:#fff;display:flex;align-items:center;justify-content:center;font-size:13px;font-weight:800}
.user-nm{font-size:13px;font-weight:600;color:var(--navy)}
/* ── SIMBA DROPDOWN */
.nav-dropdown{position:relative;list-style:none}
.nav-dd-btn{display:flex;align-items:center;gap:5px;padding:8px 15px;border-radius:8px;font-size:14px;font-weight:500;color:var(--muted);transition:all .15s;cursor:pointer;background:none;border:none;font-family:inherit}
.nav-dd-btn:hover,.nav-dd-btn.active{background:var(--light);color:var(--navy)}
.nav-dd-btn .dd-arrow{font-size:10px;transition:transform .2s;display:inline-block}
.nav-dd-btn.open .dd-arrow{transform:rotate(180deg)}
.dd-menu{display:none;position:absolute;top:calc(100% + 4px);left:50%;transform:translateX(-50%);background:#fff;border:1px solid var(--border);border-radius:12px;box-shadow:0 8px 30px rgba(14,31,94,.15);min-width:200px;overflow:hidden;z-index:9999}
.dd-menu.open{display:block}
.dd-menu a{display:block;padding:12px 20px;font-size:13.5px;font-weight:500;color:var(--navy);text-decoration:none;transition:background .12s;border-bottom:1px solid var(--border)}
.dd-menu a:last-child{border-bottom:none}
.dd-menu a:hover{background:var(--light);color:var(--blue)}

/* ── FOOTER */
.main-footer{background:var(--footer-bg);color:#7a8fb5;padding:60px 0 0}
.footer-inner{max-width:1240px;margin:0 auto;padding:0 28px;display:grid;grid-template-columns:1.3fr 1fr 1.4fr;gap:56px}
.f-logo{font-family:'DM Serif Display',serif;font-size:20px;color:#fff;line-height:1.3}
.f-logo span{font-size:13px;font-family:'DM Sans',sans-serif;font-weight:400;color:var(--blue3);display:block;margin-top:2px}
.f-desc{font-size:13px;margin-top:12px;line-height:1.75;max-width:220px}
.f-socials{display:flex;gap:10px;margin-top:20px}
.f-socials a{width:38px;height:38px;border-radius:50%;background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.1);color:#7a8fb5;display:flex;align-items:center;justify-content:center;font-size:15px;transition:all .2s}
.f-socials a:hover{background:var(--blue);color:#fff;border-color:var(--blue)}
.f-col h4{color:#fff;font-size:15px;font-weight:700;margin-bottom:18px;padding-bottom:9px;border-bottom:2px solid var(--blue);display:inline-block}
.f-col ul{list-style:none}
.f-col ul li{margin-bottom:11px}
.f-col ul a{font-size:14px;color:#7a8fb5;transition:color .15s}
.f-col ul a:hover{color:var(--blue3)}
.f-contact-row{display:flex;gap:12px;margin-bottom:16px;align-items:flex-start}
.f-contact-icon{width:36px;height:36px;border-radius:50%;border:1px solid rgba(255,255,255,.12);display:flex;align-items:center;justify-content:center;flex-shrink:0;font-size:15px}
.f-contact-text{font-size:13px;line-height:1.6}
.footer-bottom{text-align:center;padding:20px 28px;border-top:1px solid rgba(255,255,255,.07);font-size:12px;margin-top:52px}

/* ── HERO */
.hero{background:linear-gradient(130deg,#071540 0%,#0d2777 40%,#1555c8 100%);color:#fff;padding:90px 0;position:relative;overflow:hidden}
.hero::after{content:'';position:absolute;inset:0;background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='80' height='80'%3E%3Ccircle cx='40' cy='40' r='1.5' fill='rgba(255,255,255,0.06)'/%3E%3C/svg%3E") repeat;pointer-events:none}
.hero-inner{max-width:1240px;margin:0 auto;padding:0 28px;display:grid;grid-template-columns:1fr 420px;gap:60px;align-items:center;position:relative;z-index:1}
.hero-badge{display:inline-flex;align-items:center;gap:8px;background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.2);border-radius:20px;padding:6px 14px;font-size:12px;font-weight:600;letter-spacing:.5px;text-transform:uppercase;margin-bottom:22px;color:#7dd3fc}
.hero-title{font-family:'DM Serif Display',serif;font-size:52px;font-weight:400;line-height:1.12;letter-spacing:-.5px}
.hero-title em{font-style:italic;color:#7dd3fc}
.hero-sub{font-size:16px;opacity:.78;margin-top:18px;max-width:500px;line-height:1.75}
.hero-actions{display:flex;gap:14px;margin-top:32px;flex-wrap:wrap}
.hero-card{background:rgba(255,255,255,.1);backdrop-filter:blur(16px);border:1px solid rgba(255,255,255,.18);border-radius:18px;padding:32px 28px}
.hero-card-title{font-size:13px;text-transform:uppercase;letter-spacing:.8px;opacity:.6;margin-bottom:18px}
.hero-stat-row{display:flex;align-items:center;gap:14px;padding:12px 0;border-bottom:1px solid rgba(255,255,255,.08)}
.hero-stat-row:last-child{border-bottom:none}
.hero-stat-num{font-size:28px;font-weight:800;line-height:1}
.hero-stat-lbl{font-size:12px;opacity:.65;margin-top:2px}

/* ── ABOUT PAGE */
.vm-grid{display:grid;grid-template-columns:1fr 1fr;gap:32px;max-width:960px;margin:0 auto}
.vm-card{border:1px solid var(--border);border-radius:18px;padding:44px 36px;text-align:center;transition:box-shadow .2s}
.vm-card:hover{box-shadow:var(--shadow)}
.vm-icon{width:84px;height:84px;border-radius:50%;background:var(--blue);margin:0 auto 22px;display:flex;align-items:center;justify-content:center;font-size:34px;box-shadow:0 10px 28px rgba(21,85,200,.28)}
.vm-title{font-size:17px;font-weight:800;color:var(--navy);letter-spacing:1.5px;margin-bottom:14px}
.vm-text{font-size:14px;color:var(--muted);line-height:1.8}
.section-eyebrow{display:flex;align-items:center;justify-content:center;gap:14px;margin-bottom:10px}
.section-eyebrow::before,.section-eyebrow::after{content:'';height:2px;width:50px;background:var(--blue);display:block}
.section-eyebrow span{color:var(--blue);font-size:13px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase}
.section-heading{text-align:center;font-family:'DM Serif Display',serif;font-size:36px;color:var(--navy);margin-bottom:52px}
.stats-row{display:grid;grid-template-columns:repeat(4,1fr);max-width:960px;margin:0 auto}
.stat-col{text-align:center;padding:40px 24px;border-left:3px solid var(--border)}
.stat-col:first-child{border-left:none}
.stat-big{font-size:56px;font-weight:900;color:var(--navy);line-height:1;font-family:'DM Serif Display',serif}
.stat-plus{font-size:30px;color:var(--blue);vertical-align:super;font-family:'DM Sans',sans-serif;font-weight:800}
.stat-lbl{font-size:14px;color:var(--muted);margin-top:8px;font-weight:500}

/* ── DASHBOARD */
.dash-header{background:linear-gradient(130deg,var(--navy) 0%,var(--blue) 100%);color:#fff;padding:40px 0 90px}
.dash-title{font-family:'DM Serif Display',serif;font-size:36px;margin-bottom:6px}
.dash-sub{opacity:.7;font-size:15px}
.dash-cards{display:grid;grid-template-columns:repeat(4,1fr);gap:22px;margin-top:-56px;position:relative;z-index:2}
.dash-card{background:#fff;border-radius:var(--radius);padding:26px 22px;box-shadow:var(--shadow);cursor:pointer;transition:transform .18s,box-shadow .18s;border-top:4px solid var(--blue);position:relative;overflow:hidden}
.dash-card:nth-child(1){border-top-color:#22c55e}
.dash-card:nth-child(2){border-top-color:#3b82f6}
.dash-card:nth-child(3){border-top-color:#f59e0b}
.dash-card:nth-child(4){border-top-color:#a855f7}
.dash-card:hover{transform:translateY(-5px);box-shadow:0 16px 40px rgba(14,31,94,.15)}
.dash-card::after{content:'';position:absolute;right:-10px;bottom:-10px;width:70px;height:70px;border-radius:50%;opacity:.07;background:var(--blue)}
.dc-icon{font-size:26px;margin-bottom:10px}
.dc-num{font-size:44px;font-weight:900;color:var(--navy);line-height:1}
.dc-lbl{font-size:12px;color:var(--muted);font-weight:600;text-transform:uppercase;letter-spacing:.5px;margin-top:6px}
.dc-action{font-size:11px;color:var(--blue);margin-top:10px;font-weight:600}

/* ── PROJECT FORM */
.proj-form-wrap{max-width:820px;margin:0 auto}

/* Responsive */
@media(max-width:900px){
  .hero-inner{grid-template-columns:1fr;}.hero-card{display:none}
  .footer-inner{grid-template-columns:1fr;gap:36px}
  .dash-cards{grid-template-columns:repeat(2,1fr)}
  .stats-row{grid-template-columns:repeat(2,1fr)}
  .vm-grid{grid-template-columns:1fr}
  .nav-links{display:none}
}
"""

# SHARED COMPONENTS

def _nav(active=''):
    u = me()
    if u:
        auth_html = f"""
        <div class="user-chip">
          <div class="user-av">{u['name'][0].upper()}</div>
          <span class="user-nm">{u['name'].split()[0]}</span>
        </div>
        <a href="/logout" class="btn btn-sm btn-outline">Sign Out</a>"""
    else:
        auth_html = """
        <a href="/login" class="btn btn-sm btn-outline">Sign In</a>
        <a href="/register" class="btn btn-sm btn-primary">Register</a>"""
    admin_lnk = f'<li><a href="/admin/users" class="{"active" if active == "admin" else ""}">⚙ Admin</a></li>' if u and u['role'] == 'host' else ''
    def lnk(href, label, key):
        cls = ' active' if active == key else ''
        return f'<li><a href="{href}" class="{cls}">{label}</a></li>'
    # Use custom logo image — search project_files/ and root folder, any common extension
    _logo_search = (
        [os.path.join(UPLOAD_DIR, f'logo.{e}') for e in ['png','jpg','jpeg','PNG','JPG','JPEG']] +
        [f'logo.{e}' for e in ['png','jpg','jpeg','PNG','JPG','JPEG']]
    )
    has_logo = any(os.path.exists(p) for p in _logo_search)
    logo_img = (f'<img src="/logo" style="width:36px;height:36px;object-fit:contain;flex-shrink:0" alt="Logo">'
                if has_logo else
                '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="36" height="36" style="flex-shrink:0">
        <circle cx="50" cy="50" r="47" fill="none" stroke="#0e1f5e" stroke-width="4"/>
        <line x1="50" y1="3" x2="50" y2="19" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
        <line x1="50" y1="81" x2="50" y2="97" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
        <line x1="3" y1="50" x2="19" y2="50" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
        <line x1="81" y1="50" x2="97" y2="50" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
        <circle cx="50" cy="64" r="4" fill="#0e1f5e"/>
        <path d="M38 56 Q50 44 62 56" fill="none" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
        <path d="M28 47 Q50 29 72 47" fill="none" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
        <path d="M18 38 Q50 14 82 38" fill="none" stroke="#0e1f5e" stroke-width="4" stroke-linecap="round"/>
      </svg>''')
    return f"""
<nav class="main-nav">
  <div class="nav-inner">
    <a href="/dashboard" class="nav-logo" style="flex-direction:row;align-items:center;gap:10px">
      {logo_img}
      <div>
        <span class="lg-main">Dynamic Communication Pte Ltd</span>
      </div>
    </a>
    <ul class="nav-links">
      {lnk('/dashboard','Home','dash')}
      <li class="nav-dropdown" id="simba-dd">
        <button class="nav-dd-btn {'active' if active in ('asbuilt','filedrive','recycledrive') else ''}" onclick="toggleSimbaDD(event)">
          Simba Telecom <span class="dd-arrow">▾</span>
        </button>
        <div class="dd-menu" id="simba-dd-menu">
          <a href="/asbuilt">Create As-Built Report</a>
          <a href="/file-drive">File Drive</a>
          <a href="/recycle-drive">Recycle Drive</a>
        </div>
      </li>
      {admin_lnk}
    </ul>
    <div class="nav-auth" style="margin-left:auto">{auth_html}</div>
  </div>
</nav>
<script>
function toggleSimbaDD(e) {{
  e.stopPropagation();
  var btn  = document.querySelector('.nav-dd-btn');
  var menu = document.getElementById('simba-dd-menu');
  btn.classList.toggle('open');
  menu.classList.toggle('open');
}}
document.addEventListener('click', function() {{
  var btn  = document.querySelector('.nav-dd-btn');
  var menu = document.getElementById('simba-dd-menu');
  if (btn)  btn.classList.remove('open');
  if (menu) menu.classList.remove('open');
}});
</script>"""

FOOTER = """
<footer class="main-footer">
  <div class="footer-inner">
    <div>
      <div class="f-logo">Dynamic Communication<span>Pte Ltd · Telecom Services</span></div>
      <p class="f-desc">Professional inbuilding coverage solutions. Delivering quality, precision and reliability for every project.</p>
      <div class="f-socials">
        <a href="#" title="Facebook">&#xfb;</a>
        <a href="#" title="Twitter">&#x1d54f;</a>
        <a href="#" title="Instagram">📸</a>
        <a href="#" title="LinkedIn">in</a>
      </div>
    </div>
    <div class="f-col">
      <h4>Quick Links</h4>
      <ul>
        <li><a href="/dashboard">Home</a></li>
        <li><a href="/asbuilt">Create AS-Built Report</a></li>
        <li><a href="/file-drive">File Drive</a></li>
        <li><a href="/recycle-drive">Recycle Drive</a></li>
      </ul>
    </div>
    <div class="f-col">
      <h4>Get In Touch</h4>
      <div class="f-contact-row">
        <div class="f-contact-icon">🏠</div>
        <div class="f-contact-text">No 51, Bukit Batok Crescent Unity Centre,<br>Singapore 658077</div>
      </div>
      <div class="f-contact-row">
        <div class="f-contact-icon">📞</div>
        <div class="f-contact-text">+65-97431000</div>
      </div>
      <div class="f-contact-row">
        <div class="f-contact-icon">✉️</div>
        <div class="f-contact-text">dymaniccommunication@gmail.com</div>
      </div>
    </div>
  </div>
  <div class="footer-bottom">
    © 2025 Dynamic Communication Pte Ltd. All Rights Reserved.
  </div>
</footer>"""

def _flash_html():
    msgs = get_flashed_messages(with_categories=True)
    if not msgs: return ''
    html = ''
    for cat, msg in msgs:
        cat_class = 'alert-success' if cat == 'success' else 'alert-error' if cat == 'error' else 'alert-info'
        icon = '✓' if cat == 'success' else '✕' if cat == 'error' else 'ℹ'
        html += f'<div class="alert {cat_class}"><span>{icon}</span>{msg}</div>'
    return html

def _page(title, body, active='', full_width=False):
    wrap_class = '' if full_width else 'container'
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>{title} — Dynamic Communication Pte Ltd</title>
<style>{CSS}</style>
</head>
<body class="page-wrap">
{_nav(active)}
<main class="page-content">
{body}
</main>
{FOOTER}
</body>
</html>"""

# LOGIN PAGE
LOGIN_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Sign In — Dynamic Communication Pte Ltd</title>
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&family=DM+Serif+Display:ital@0;1&display=swap');
*,::before,::after{box-sizing:border-box;margin:0;padding:0}
body{font-family:'DM Sans',sans-serif;background:#f3f6fb;min-height:100vh;display:flex;align-items:center;justify-content:center}
.login-page{width:100%;min-height:100vh;display:flex;align-items:center;justify-content:center;padding:40px 20px}
.login-card{background:#fff;border-radius:20px;box-shadow:0 8px 40px rgba(14,31,94,.13);padding:52px 48px;width:100%;max-width:460px}
.login-logo{display:flex;justify-content:center;margin-bottom:16px}
.company-name{text-align:center;font-family:'DM Serif Display',serif;font-size:22px;color:#0e1f5e;font-weight:400;line-height:1.3;margin-bottom:6px}
.lr-title{font-family:'DM Serif Display',serif;font-size:26px;color:#0e1f5e;margin-bottom:4px;margin-top:36px}
.lr-sub{font-size:14px;color:#637897;margin-bottom:28px}
.form-group{margin-bottom:18px}
.form-group label{display:block;font-size:13px;font-weight:600;color:#0e1f5e;margin-bottom:7px}
.form-control{width:100%;padding:12px 16px;border:1.5px solid #d8e4f0;border-radius:9px;font-size:14px;font-family:inherit;background:#f8fafc;color:#0e1f5e;transition:all .15s}
.form-control:focus{outline:none;border-color:#1555c8;box-shadow:0 0 0 3.5px rgba(21,85,200,.1);background:#fff}
.form-control::placeholder{color:#b0bec9}
.btn-full{width:100%;padding:13px;border-radius:9px;background:#1555c8;color:#fff;border:none;font-size:15px;font-weight:700;font-family:inherit;cursor:pointer;transition:all .18s;margin-top:4px;box-shadow:0 4px 14px rgba(21,85,200,.3)}
.btn-full:hover{background:#0e1f5e;transform:translateY(-1px);box-shadow:0 6px 20px rgba(14,31,94,.3)}
.forgot-link{text-align:right;margin-top:-12px;margin-bottom:18px}
.forgot-link a{font-size:13px;color:#1555c8;font-weight:600}
.divider{display:flex;align-items:center;gap:14px;margin:22px 0;font-size:12px;color:#b0bec9;font-weight:500}
.divider::before,.divider::after{content:'';flex:1;height:1px;background:#e8eef5}
.register-link{text-align:center;font-size:14px;color:#637897;margin-top:16px}
.register-link a{color:#1555c8;font-weight:700}
.alert{padding:12px 16px;border-radius:9px;margin-bottom:16px;font-size:13px;font-weight:500;display:flex;align-items:center;gap:8px}
.alert-error{background:#fef2f2;color:#991b1b;border:1px solid #fecaca}
.alert-success{background:#f0fdf4;color:#166534;border:1px solid #bbf7d0}
@media(max-width:500px){.login-card{padding:36px 24px}}
</style>
</head>
<body>
<div class="login-page">
  <div class="login-card">
    <div class="login-logo">
      <img src="/logo" width="80" height="80" style="object-fit:contain"
           onerror="this.style.display='none';document.getElementById('fb-svg').style.display='block'" alt="Logo">
      <svg id="fb-svg" style="display:none" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="68" height="68">
        <circle cx="50" cy="50" r="47" fill="none" stroke="#1a1464" stroke-width="4"/>
        <line x1="50" y1="3" x2="50" y2="19" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
        <line x1="50" y1="81" x2="50" y2="97" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
        <line x1="3" y1="50" x2="19" y2="50" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
        <line x1="81" y1="50" x2="97" y2="50" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
        <circle cx="50" cy="64" r="4" fill="#1a1464"/>
        <path d="M38 56 Q50 44 62 56" fill="none" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
        <path d="M28 47 Q50 29 72 47" fill="none" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
        <path d="M18 38 Q50 14 82 38" fill="none" stroke="#1a1464" stroke-width="4" stroke-linecap="round"/>
      </svg>
    </div>
    <div class="company-name">Dynamic Communication Pte Ltd</div>
    <div class="lr-title">Welcome Back</div>
    <div class="lr-sub">Sign in to access your workspace</div>
    {FLASH}
    <form method="POST" action="/login">
      <div class="form-group">
        <label>Email Address</label>
        <input class="form-control" type="email" name="email" placeholder="you@company.sg" required autofocus>
      </div>
      <div class="form-group">
        <label>Password</label>
        <input class="form-control" type="password" name="password" placeholder="••••••••" required>
      </div>
      <div class="forgot-link"><a href="/forgot-password">Forgot password?</a></div>
      <button type="submit" class="btn-full">Sign In →</button>
    </form>
    <div class="divider">or</div>
    <div class="register-link">New user? <a href="/register">Register here</a></div>
  </div>
</div>
</body>
</html>"""


# REGISTER PAGE
REGISTER_HTML = LOGIN_HTML.replace(
    '<div class="lr-title">Welcome Back</div>\n    <div class="lr-sub">Sign in to access your workspace</div>',
    '<div class="lr-title">Create Account</div>\n    <div class="lr-sub">Register to access the platform</div>'
).replace(
    '''    {FLASH}
    <form method="POST" action="/login">
      <div class="form-group">
        <label>Email Address</label>
        <input class="form-control" type="email" name="email" placeholder="you@company.sg" required autofocus>
      </div>
      <div class="form-group">
        <label>Password</label>
        <input class="form-control" type="password" name="password" placeholder="••••••••" required>
      </div>
      <div class="forgot-link"><a href="/forgot-password">Forgot password?</a></div>
      <button type="submit" class="btn-full">Sign In →</button>
    </form>
    <div class="divider">or</div>
    <div class="register-link">New user? <a href="/register">Register here</a></div>''',
    '''    {FLASH}
    <form method="POST" action="/register">
      <div class="form-group">
        <label>Full Name</label>
        <input class="form-control" type="text" name="name" placeholder="Your full name" required autofocus>
      </div>
      <div class="form-group">
        <label>Email Address</label>
        <input class="form-control" type="email" name="email" placeholder="you@company.sg" required>
      </div>
      <div class="form-group">
        <label>Password</label>
        <input class="form-control" type="password" name="password" placeholder="Min. 6 characters" required minlength="6">
      </div>
      <div class="form-group">
        <label>Confirm Password</label>
        <input class="form-control" type="password" name="confirm" placeholder="Repeat password" required>
      </div>
      <button type="submit" class="btn-full">Create Account →</button>
    </form>
    <div class="divider">or</div>
    <div class="register-link">Already registered? <a href="/login">Sign In</a></div>'''
)

def _forgot_html(msg=''):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Reset Password — Dynamic Communication Pte Ltd</title>
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&family=DM+Serif+Display:ital@0;1&display=swap');
*,::before,::after{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:'DM Sans',sans-serif;background:#f3f6fb;min-height:100vh;display:flex;align-items:center;justify-content:center}}
.login-page{{width:100%;min-height:100vh;display:flex;align-items:center;justify-content:center;padding:40px 20px}}
.login-card{{background:#fff;border-radius:20px;box-shadow:0 8px 40px rgba(14,31,94,.13);padding:52px 48px;width:100%;max-width:460px}}
.login-logo{{display:flex;justify-content:center;margin-bottom:16px}}
.company-name{{text-align:center;font-family:'DM Serif Display',serif;font-size:22px;color:#0e1f5e;font-weight:400;line-height:1.3;margin-bottom:6px}}
.lr-title{{font-family:'DM Serif Display',serif;font-size:26px;color:#0e1f5e;margin-bottom:4px;margin-top:36px}}
.lr-sub{{font-size:14px;color:#637897;margin-bottom:28px}}
.form-group{{margin-bottom:18px}}
.form-group label{{display:block;font-size:13px;font-weight:600;color:#0e1f5e;margin-bottom:7px}}
.form-control{{width:100%;padding:12px 16px;border:1.5px solid #d8e4f0;border-radius:9px;font-size:14px;font-family:inherit;background:#f8fafc;color:#0e1f5e;transition:all .15s}}
.form-control:focus{{outline:none;border-color:#1555c8;box-shadow:0 0 0 3.5px rgba(21,85,200,.1);background:#fff}}
.form-control::placeholder{{color:#b0bec9}}
.btn-full{{width:100%;padding:13px;border-radius:9px;background:#1555c8;color:#fff;border:none;font-size:15px;font-weight:700;font-family:inherit;cursor:pointer;transition:all .18s;margin-top:4px;box-shadow:0 4px 14px rgba(21,85,200,.3)}}
.btn-full:hover{{background:#0e1f5e}}
.divider{{display:flex;align-items:center;gap:14px;margin:22px 0;font-size:12px;color:#b0bec9;font-weight:500}}
.divider::before,.divider::after{{content:'';flex:1;height:1px;background:#e8eef5}}
.back-link{{text-align:center;font-size:14px;color:#637897;margin-top:16px}}
.back-link a{{color:#1555c8;font-weight:700}}
.alert{{padding:12px 16px;border-radius:9px;margin-bottom:16px;font-size:13px;font-weight:500}}
.alert-error{{background:#fef2f2;color:#991b1b;border:1px solid #fecaca}}
.alert-success{{background:#f0fdf4;color:#166534;border:1px solid #bbf7d0}}
@media(max-width:500px){{.login-card{{padding:36px 24px}}}}
</style>
</head>
<body>
<div class="login-page">
  <div class="login-card">
    <div class="login-logo">
      <img src="/logo" width="80" height="80" style="object-fit:contain"
           onerror="this.style.display='none'" alt="Logo">
    </div>
    <div class="company-name">Dynamic Communication Pte Ltd</div>
    <div class="lr-title">Reset Password</div>
    <div class="lr-sub">Enter your registered email address</div>
    {msg}
    <form method="POST" action="/forgot-password">
      <div class="form-group">
        <label>Email Address</label>
        <input class="form-control" type="email" name="email" placeholder="you@gmail.com" required autofocus>
      </div>
      <button type="submit" class="btn-full">Send Reset Link →</button>
    </form>
    <div class="divider">or</div>
    <div class="back-link"><a href="/login">← Back to Sign In</a></div>
  </div>
</div>
</body>
</html>"""


# DASHBOARD
def dashboard_page(filter_status=None, search_q=''):
    u = me(); s = get_stats()
    db = get_db()
    if filter_status:
        projects = db.execute(
            "SELECT p.*,u.name as uname FROM projects p LEFT JOIN users u ON p.added_by=u.id WHERE p.status=? ORDER BY p.created DESC",
            (filter_status,)).fetchall()
    elif search_q:
        projects = db.execute(
            "SELECT p.*,u.name as uname FROM projects p LEFT JOIN users u ON p.added_by=u.id WHERE p.enodeb_id LIKE ? OR p.site_name LIKE ? OR p.site_code LIKE ? ORDER BY p.created DESC",
            (f'%{search_q}%',f'%{search_q}%',f'%{search_q}%')).fetchall()
    else:
        projects = db.execute(
            "SELECT p.*,u.name as uname FROM projects p LEFT JOIN users u ON p.added_by=u.id ORDER BY p.created DESC LIMIT 50"
        ).fetchall()
    db.close()

    rows = ''
    for p in projects:
        st = p['status']
        pid = p['id']
        eid = p['enodeb_id']
        badge = f'<span class="badge badge-{st}">{st}</span>'
        pdf_btn = (f'<a href="/download/{p["pdf_file"]}" class="btn btn-sm" style="background:#fee2e2;color:#991b1b">PDF</a>') if p['pdf_file'] else ''
        xl_btn  = (f'<a href="/download/{p["excel_file"]}" class="btn btn-sm" style="background:#dcfce7;color:#166534">Excel</a>') if p['excel_file'] else ''
        edit_btn = f'<a href="/project/edit/{pid}" class="btn btn-sm btn-outline">Edit</a>'
        del_btn  = f'<a href="/project/delete/{pid}" class="btn btn-sm btn-danger" onclick="return confirm(\'Delete project {eid}? This cannot be undone.\')">Delete</a>'
        sc = p['site_code'] or '—'
        sn = p['site_name'] or '—'
        sa = p['site_address'] or '—'
        un = p['uname'] or 'N/A'
        cr = p['created'][:10] if p['created'] else '—'
        rows += (f'<tr><td><a href="/project/{pid}">{eid}</a></td>'
                 f'<td>{sc}</td><td>{sn}</td><td>{sa}</td><td>{badge}</td>'
                 f'<td>{un}</td><td>{cr}</td>'
                 f'<td style="display:flex;gap:6px;flex-wrap:wrap">{pdf_btn}{xl_btn}{edit_btn}{del_btn}</td></tr>\n')
    if not rows:
        rows = '<tr><td colspan="8" style="text-align:center;padding:40px;color:var(--muted)">No projects found. <a href="/project/add">Add the first project →</a></td></tr>'

    filter_title = f' — {filter_status}' if filter_status else (' — Search: '+search_q if search_q else '')

    body = f"""
<div class="dash-header">
  <div class="container">
    <div style="display:flex;justify-content:space-between;align-items:flex-start">
      <div>
        <div class="dash-title">Overall Project Status</div>
        <div class="dash-sub">Welcome back, {u['name'] if u else 'Guest'} · {datetime.now().strftime('%d %B %Y')}</div>
      </div>
      <a href="/project/add" class="btn btn-white">+ Add New Project</a>
    </div>
  </div>
</div>
<div class="container" style="padding-top:0;padding-bottom:48px">
  <div class="dash-cards">
    <div class="dash-card" onclick="location.href='/projects/Completed'">
      <div class="dc-num"><span class="counter-num" data-target="{s['completed']}">0</span></div>
      <div class="dc-lbl">Projects Completed</div>
      <div class="dc-action">View all →</div>
    </div>
    <div class="dash-card" onclick="location.href='/projects/On-going'">
      <div class="dc-num"><span class="counter-num" data-target="{s['ongoing']}">0</span></div>
      <div class="dc-lbl">Projects On-going</div>
      <div class="dc-action">View all →</div>
    </div>
    <div class="dash-card" onclick="location.href='/projects/Up-coming'">
      <div class="dc-num"><span class="counter-num" data-target="{s['upcoming']}">0</span></div>
      <div class="dc-lbl">Upcoming Projects</div>
      <div class="dc-action">View all →</div>
    </div>
    <div class="dash-card">
      <div class="dc-num"><span class="counter-num" data-target="{s['total']}">0</span></div>
      <div class="dc-lbl">Total Projects</div>
      <div class="dc-action" style="color:var(--muted)">All time</div>
    </div>
  </div>
  <script>
  (function(){{
    var els = document.querySelectorAll('.counter-num');
    els.forEach(function(el){{
      var target = parseInt(el.getAttribute('data-target'));
      var duration = 1400;
      var startTime = null;
      function easeOut(t){{ return 1 - Math.pow(1 - t, 3); }}
      function step(ts){{
        if(!startTime) startTime = ts;
        var progress = Math.min((ts - startTime) / duration, 1);
        el.textContent = Math.floor(easeOut(progress) * target);
        if(progress < 1) requestAnimationFrame(step);
        else el.textContent = target;
      }}
      requestAnimationFrame(step);
    }});
  }})();
  </script>

  <div style="margin-top:36px">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:18px;flex-wrap:wrap;gap:12px">
      <h2 style="font-size:20px;font-weight:700;color:var(--navy)">All Projects{filter_title}</h2>
      <form method="GET" action="/dashboard" style="display:flex;gap:8px">
        <input class="form-control" name="q" value="{search_q}" placeholder="Search eNodeB ID, Site..." style="width:260px;padding:9px 14px">
        <button class="btn btn-primary btn-sm" type="submit">Search</button>
        <a href="/dashboard" class="btn btn-outline btn-sm">Clear</a>
      </form>
    </div>
    <div style="overflow-x:auto">
      <table class="data-table">
        <thead><tr>
          <th>eNodeB ID</th><th>Site Code</th><th>Site Name</th>
          <th>Site Address</th><th>Status</th><th>Added By</th>
          <th>Date</th><th>Actions</th>
        </tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
  </div>
</div>"""
    return _page("Home", body, active='dash', full_width=True)


# ADD / EDIT PROJECT
def project_form_page(project=None, title="Add New Project"):
    vals = dict(enodeb_id='', site_code='', site_name='', site_address='', status='On-going', notes='')
    if project:
        for k in vals: vals[k] = project[k] or ''
    action = f"/project/edit/{project['id']}" if project else "/project/add"
    status_opts = ''
    for s in ['On-going','Completed','Up-coming']:
        sel = 'selected' if vals['status'] == s else ''
        status_opts += f'<option value="{s}" {sel}>{s}</option>'

    body = f"""
<div style="background:linear-gradient(130deg,var(--navy),var(--blue));padding:40px 0;color:#fff">
  <div class="container">
    <a href="/dashboard" style="color:rgba(255,255,255,.6);font-size:13px;font-weight:600">← Back to Dashboard</a>
    <h1 style="font-family:'DM Serif Display',serif;font-size:36px;margin-top:10px">{title}</h1>
  </div>
</div>
<div class="container section-sm">
  <div class="proj-form-wrap">
    {_flash_html()}
    <div class="card"><div class="card-body" style="padding:36px 40px">
      <form method="POST" action="{action}" enctype="multipart/form-data">

        <h3 style="font-size:16px;font-weight:700;color:var(--navy);border-bottom:2px solid var(--light);padding-bottom:12px;margin-bottom:22px">Site Information</h3>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:20px">
          <div class="form-group">
            <label>eNodeB ID <span style="color:red">*</span></label>
            <input class="form-control" name="enodeb_id" value="{vals['enodeb_id']}" placeholder="e.g. 7017" required>
          </div>
          <div class="form-group">
            <label>Site Code</label>
            <input class="form-control" name="site_code" value="{vals['site_code']}" placeholder="e.g. IB-CTL0072">
          </div>
          <div class="form-group" style="grid-column:1/-1">
            <label>Site Name</label>
            <input class="form-control" name="site_name" value="{vals['site_name']}" placeholder="e.g. Esplanade - Theatres on the Bay - EXT">
          </div>
          <div class="form-group" style="grid-column:1/-1">
            <label>Site Address</label>
            <input class="form-control" name="site_address" value="{vals['site_address']}" placeholder="e.g. 1 Esplanade Dr S038981">
          </div>
        </div>

        <h3 style="font-size:16px;font-weight:700;color:var(--navy);border-bottom:2px solid var(--light);padding-bottom:12px;margin-bottom:22px;margin-top:8px">Project Status & Notes</h3>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:20px">
          <div class="form-group">
            <label>Status</label>
            <select class="form-control" name="status">{status_opts}</select>
          </div>
        </div>
        <div class="form-group">
          <label>Notes / Remarks</label>
          <textarea class="form-control" name="notes" placeholder="Any additional notes about this project...">{vals['notes']}</textarea>
        </div>

        <h3 style="font-size:16px;font-weight:700;color:var(--navy);border-bottom:2px solid var(--light);padding-bottom:12px;margin-bottom:22px;margin-top:8px">📎 Attach Files</h3>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:20px">
          <div class="form-group">
            <label>As-Built PDF Report</label>
            <input class="form-control" type="file" name="pdf_file" accept=".pdf">
            <div class="form-hint">{'Current: '+project['pdf_file'] if project and project['pdf_file'] else 'Upload the completed As-Built PDF'}</div>
          </div>
          <div class="form-group">
            <label>Excel / Data File</label>
            <input class="form-control" type="file" name="excel_file" accept=".xlsx,.xls">
            <div class="form-hint">{'Current: '+project['excel_file'] if project and project['excel_file'] else 'Upload the Excel data file'}</div>
          </div>
        </div>

        <div style="display:flex;gap:12px;justify-content:flex-end;margin-top:10px;padding-top:20px;border-top:1px solid var(--border)">
          <a href="/dashboard" class="btn btn-outline">Cancel</a>
          <button type="submit" class="btn btn-primary btn-lg">{'Save Changes' if project else 'Add Project'}</button>
        </div>
      </form>
    </div></div>
  </div>
</div>"""
    return _page(title, body, active='dash', full_width=True)

# VIEW PROJECT
def view_project_page(project, added_by_name):
    pf = project['pdf_file']; ef = project['excel_file']
    pid = project['id']
    pdf_btn = (f'<a href="/download/{pf}" class="btn btn-danger">Download PDF</a>'
               if pf else '<span style="color:var(--muted);font-size:13px">No PDF uploaded</span>')
    xl_btn  = (f'<a href="/download/{ef}" class="btn btn-success">Download Excel</a>'
               if ef else '<span style="color:var(--muted);font-size:13px">No Excel uploaded</span>')
    u = me()
    edit_btn = f'<a href="/project/edit/{pid}" class="btn btn-outline">Edit Project</a>' if u else ''
    del_btn  = f'<a href="/project/delete/{pid}" class="btn btn-danger" onclick="return confirm(\'Delete this project?\')">🗑 Delete</a>' if u else ''

    def row(label, value):
        return f'<tr><td style="font-weight:700;color:var(--navy);padding:14px 20px;width:200px;background:#f7faff;border-right:1px solid var(--border)">{label}</td><td style="padding:14px 20px;font-size:14px;color:var(--muted)">{value or "—"}</td></tr>'

    badge = f'<span class="badge badge-{st}">{st}</span>'
    body = f"""
<div style="background:linear-gradient(130deg,var(--navy),var(--blue));padding:40px 0;color:#fff">
  <div class="container">
    <a href="/dashboard" style="color:rgba(255,255,255,.6);font-size:13px;font-weight:600">← Back to Dashboard</a>
    <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-top:10px;flex-wrap:wrap;gap:14px">
      <div>
        <h1 style="font-family:'DM Serif Display',serif;font-size:36px;margin-bottom:6px">{project['site_name'] or 'Project Details'}</h1>
        <p style="opacity:.7;font-size:15px">eNodeB ID: {project['enodeb_id']} · Added {project['created'][:10] if project['created'] else ''} by {added_by_name or 'N/A'}</p>
      </div>
      <div style="display:flex;gap:10px;flex-wrap:wrap">{edit_btn}{del_btn}</div>
    </div>
  </div>
</div>
<div class="container section-sm">
  {_flash_html()}
  <div style="display:grid;grid-template-columns:2fr 1fr;gap:28px;align-items:start">
    <div>
      <div class="card" style="margin-bottom:24px">
        <div class="card-header"><h3 style="font-size:15px;font-weight:700;color:var(--navy)">Project Information</h3></div>
        <table style="width:100%;border-collapse:collapse">
          {row('eNodeB ID', f'<strong style="font-size:15px;color:var(--navy)">{project["enodeb_id"]}</strong>')}
          {row('Site Code', project['site_code'])}
          {row('Site Name', project['site_name'])}
          {row('Site Address', project['site_address'])}
          {row('Status', badge)}
          {row('Added By', added_by_name)}
          {row('Date Added', project['created'][:16] if project['created'] else None)}
        </table>
      </div>
      {'<div class="card"><div class="card-header"><h3 style="font-size:15px;font-weight:700;color:var(--navy)">Notes</h3></div><div class="card-body"><p style="font-size:14px;color:var(--muted);line-height:1.75">' + project["notes"] + '</p></div></div>' if project['notes'] else ''}
    </div>
    <div>
      <div class="card">
        <div class="card-header"><h3 style="font-size:15px;font-weight:700;color:var(--navy)">📎 Documents</h3></div>
        <div class="card-body" style="display:flex;flex-direction:column;gap:14px">
          <div>
            <div style="font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);margin-bottom:8px">As-Built PDF</div>
            {pdf_btn}
          </div>
          <div>
            <div style="font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);margin-bottom:8px">Excel / Data</div>
            {xl_btn}
          </div>
          <hr style="border:none;border-top:1px solid var(--border)">
          <a href="/asbuilt" class="btn btn-primary" style="justify-content:center">Generate New As-Built</a>
        </div>
      </div>
    </div>
  </div>
</div>"""
    return _page(project['site_name'] or 'Project', body, active='dash', full_width=True)

# ROUTES

@app.route('/')
def index():
    if 'uid' in session:
        return redirect('/dashboard')
    return redirect('/login')

# ── AUTH 
@app.route('/login', methods=['GET','POST'])
def login():
    flash_html = _flash_html()
    if request.method == 'POST':
        email = request.form.get('email','').strip().lower()
        password = request.form.get('password','')
        db = get_db()
        user = db.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
        db.close()
        if user and check_password_hash(user['password'], password):
            if user['status'] == 'pending':
                flash('Your account is pending administrator approval. Please check back later.', 'error')
            elif user['status'] == 'removed':
                flash('Your account has been deactivated. Please contact the administrator.', 'error')
            else:
                session['uid'] = user['id']
                session['uname'] = user['name']
                session['urole'] = user['role']
                return redirect('/dashboard')
        else:
            flash('Invalid email or password.', 'error')
        flash_html = _flash_html()
    html = LOGIN_HTML.replace('{FLASH}', flash_html)
    return html

@app.route('/register', methods=['GET','POST'])
def register():
    flash_html = _flash_html()
    if request.method == 'POST':
        name    = request.form.get('name','').strip()
        email   = request.form.get('email','').strip().lower()
        pw      = request.form.get('password','')
        confirm = request.form.get('confirm','')
        if pw != confirm:
            flash('Passwords do not match.', 'error')
        elif len(pw) < 6:
            flash('Password must be at least 6 characters.', 'error')
        else:
            db = get_db()
            # Check whitelist — host email is always allowed; others must be in whitelist
            is_host = (email == HOST_EMAIL)
            in_whitelist = is_host or db.execute(
                'SELECT 1 FROM user_whitelist WHERE email=?', (email,)).fetchone()
            if not in_whitelist:
                db.close()
                flash('This email is not authorised to register. Please contact the administrator.', 'error')
                flash_html = _flash_html()
                html = REGISTER_HTML.replace('{FLASH}', flash_html)
                return html
            try:
                role   = 'host' if is_host else 'user'
                status = 'active' if is_host else 'pending'
                db.execute('INSERT INTO users(name,email,password,role,status) VALUES(?,?,?,?,?)',
                           (name, email, generate_password_hash(pw), role, status))
                db.commit()
                db.close()
                if is_host:
                    flash('Host account created! You can now sign in.', 'success')
                else:
                    notify_host_new_registration(name, email)
                    flash('Registration received! Your account is pending approval by the administrator. You will be notified once approved.', 'success')
                return redirect('/login')
            except sqlite3.IntegrityError:
                db.close()
                flash('This email is already registered.', 'error')
        flash_html = _flash_html()
    html = REGISTER_HTML.replace('{FLASH}', flash_html)
    return html

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')

@app.route('/forgot-password', methods=['GET','POST'])
def forgot_password():
    msg = ''
    if request.method == 'POST':
        email = request.form.get('email','').strip().lower()
        db = get_db()
        user = db.execute('SELECT * FROM users WHERE email=? AND status=?',(email,'active')).fetchone()
        if user:
            # Invalidate old tokens
            db.execute('UPDATE reset_tokens SET used=1 WHERE user_id=?',(user['id'],))
            token  = secrets.token_urlsafe(32)
            expiry = (datetime.now() + timedelta(hours=2)).strftime('%Y-%m-%d %H:%M:%S')
            db.execute('INSERT INTO reset_tokens(user_id,token,expires_at) VALUES(?,?,?)',
                       (user['id'], token, expiry))
            db.commit()
            reset_url = f'{SITE_URL}/reset-password/{token}'
            html_body = f"""
            <div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:32px;background:#f3f6fb;border-radius:12px">
              <h2 style="color:#0e1f5e;margin-bottom:8px">Password Reset Request</h2>
              <p style="color:#637897;font-size:15px;margin-bottom:24px">Click the button below to reset your password. This link expires in <strong>2 hours</strong>.</p>
              <a href="{reset_url}" style="display:inline-block;padding:13px 32px;background:#1555c8;color:#fff;border-radius:8px;text-decoration:none;font-weight:700;font-size:15px">Reset My Password →</a>
              <p style="color:#9ca3af;font-size:12px;margin-top:24px">If you didn't request this, you can ignore this email. Your password will remain unchanged.</p>
            </div>"""
            ok = send_email(email, 'Reset Your Password — Dynamic Communication', html_body,
                           f'Reset your password: {reset_url}  (Link expires in 2 hours)')
            if ok:
                msg = '<div class="alert alert-success">✓ A password reset link has been sent to your email address. Please check your inbox.</div>'
            else:
                # Email not configured — show clickable reset link directly on screen
                reset_url = f'{SITE_URL}/reset-password/{token}'
                msg = f'''<div style="background:#eff6ff;border:1px solid #bfdbfe;border-radius:9px;padding:16px 18px;margin-bottom:18px">
                  <div style="font-size:13px;font-weight:700;color:#1e40af;margin-bottom:8px">📧 Email not configured yet</div>
                  <div style="font-size:13px;color:#1e3a8a;margin-bottom:12px">Click the link below to reset your password. This link expires in 2 hours.</div>
                  <a href="{reset_url}" style="display:inline-block;padding:10px 22px;background:#1555c8;color:#fff;border-radius:8px;font-size:13px;font-weight:700;text-decoration:none">👉 Reset My Password</a>
                </div>'''
        else:
            # Don't reveal whether email exists — same message either way
            msg = '<div class="alert alert-success">✓ If that email is registered, a reset link has been sent. Please check your inbox.</div>'
        db.close()
    return _forgot_html(msg)

@app.route('/reset-password/<token>', methods=['GET','POST'])
def reset_password(token):
    db = get_db()
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    row = db.execute(
        'SELECT * FROM reset_tokens WHERE token=? AND used=0 AND expires_at>?',
        (token, now)).fetchone()
    if not row:
        db.close()
        return _forgot_html('<div class="alert alert-error">✕ This reset link is invalid or has expired. Please request a new one.</div>')

    msg = ''
    if request.method == 'POST':
        pw      = request.form.get('password','')
        confirm = request.form.get('confirm','')
        if pw != confirm:
            msg = '<div class="alert alert-error">✕ Passwords do not match.</div>'
        elif len(pw) < 6:
            msg = '<div class="alert alert-error">✕ Password must be at least 6 characters.</div>'
        else:
            db.execute('UPDATE users SET password=? WHERE id=?',
                       (generate_password_hash(pw), row['user_id']))
            db.execute('UPDATE reset_tokens SET used=1 WHERE id=?', (row['id'],))
            db.commit(); db.close()
            flash('Password reset successfully! You can now sign in.', 'success')
            return redirect('/login')

    db.close()
    # Reuse _forgot_html structure with a new password form
    return LOGIN_HTML.replace('{FLASH}', msg).replace(
        '<div class="lr-title">Welcome Back</div>\n    <div class="lr-sub">Sign in to access your workspace</div>',
        '<div class="lr-title">Set New Password</div>\n    <div class="lr-sub">Choose a strong password for your account</div>'
    ).replace(
        f'''    {{FLASH}}
    <form method="POST" action="/login">
      <div class="form-group">
        <label>Email Address</label>
        <input class="form-control" type="email" name="email" placeholder="you@company.sg" required autofocus>
      </div>
      <div class="form-group">
        <label>Password</label>
        <input class="form-control" type="password" name="password" placeholder="••••••••" required>
      </div>
      <div class="forgot-link"><a href="/forgot-password">Forgot password?</a></div>
      <button type="submit" class="btn-full">Sign In →</button>
    </form>
    <div class="divider">or</div>
    <div class="register-link">New user? <a href="/register">Register here</a></div>''',
        f'''    {msg}
    <form method="POST" action="/reset-password/{token}">
      <div class="form-group">
        <label>New Password</label>
        <input class="form-control" type="password" name="password" placeholder="Min. 6 characters" required minlength="6" autofocus>
      </div>
      <div class="form-group">
        <label>Confirm New Password</label>
        <input class="form-control" type="password" name="confirm" placeholder="Repeat password" required>
      </div>
      <button type="submit" class="btn-full">Set New Password →</button>
    </form>
    <div class="divider">or</div>
    <div class="register-link"><a href="/login">← Back to Sign In</a></div>'''
    )

# ── ADMIN 
@app.route('/admin/users')
@host_required
def admin_users():
    db = get_db()
    users      = db.execute("SELECT * FROM users ORDER BY created DESC").fetchall()
    whitelist  = db.execute("SELECT * FROM user_whitelist ORDER BY added_at DESC").fetchall()
    pending_ct = db.execute("SELECT COUNT(*) FROM users WHERE status='pending'").fetchone()[0]
    db.close()

    rows = ''
    for u in users:
        st = u['status']; role = u['role']
        badge_col = {'active':'#dcfce7;color:#166534','pending':'#fef9c3;color:#854d0e','removed':'#fee2e2;color:#991b1b'}.get(st,'#f3f4f6;color:#374151')
        role_badge = f'<span style="background:#dbeafe;color:#1e40af;padding:2px 10px;border-radius:12px;font-size:11px;font-weight:700;text-transform:uppercase">{role}</span>'
        status_badge = f'<span style="background:{badge_col};padding:2px 10px;border-radius:12px;font-size:11px;font-weight:700;text-transform:uppercase">{st}</span>'
        uid_  = u['id']; uname_ = u['name']
        approve_btn = (f'<a href="/admin/approve/{uid_}" style="display:inline-block;padding:5px 14px;border-radius:7px;font-size:12px;font-weight:700;background:#fff;color:#166534;border:2px solid #166534;text-decoration:none">Approve</a>') if st == 'pending' else ''
        remove_btn  = (f'<a href="/admin/remove/{uid_}" style="display:inline-block;padding:5px 14px;border-radius:7px;font-size:12px;font-weight:700;background:#fff;color:#991b1b;border:2px solid #991b1b;text-decoration:none" '
                       f'onclick="return confirm(\'Permanently delete {uname_}? This cannot be undone.\')">Remove</a>') if role != 'host' else ''
        restore_btn = ''
        rows += f'''<tr>
          <td style="font-weight:600">{u['name']}</td>
          <td style="font-size:13px;color:#637897">{u['email']}</td>
          <td>{role_badge}</td>
          <td>{status_badge}</td>
          <td style="font-size:12px;color:#9ca3af">{(u['created'] or '')[:16]}</td>
          <td style="display:flex;gap:6px;flex-wrap:wrap">{approve_btn}{restore_btn}{remove_btn}</td>
        </tr>\n'''

    wl_rows = ''
    for w in whitelist:
        wl_rows += f'''<tr>
          <td style="font-size:14px">{w['email']}</td>
          <td style="font-size:12px;color:#9ca3af">{(w['note'] or '')}</td>
          <td style="font-size:12px;color:#9ca3af">{(w['added_at'] or '')[:10]}</td>
          <td><a href="/admin/whitelist/remove/{w['id']}" style="display:inline-block;padding:5px 14px;border-radius:7px;font-size:12px;font-weight:700;background:#fff;color:#991b1b;border:2px solid #991b1b;text-decoration:none" onclick="return confirm('Remove this email from whitelist?')">Remove</a></td>
        </tr>\n'''
    if not wl_rows:
        wl_rows = '<tr><td colspan="4" style="text-align:center;padding:20px;color:var(--muted)">No emails in whitelist yet.</td></tr>'

    pending_banner = f'<div class="alert alert-info" style="margin-bottom:24px">⏳ <strong>{pending_ct} user(s)</strong> are awaiting approval.</div>' if pending_ct else ''

    body = f"""
<div style="background:linear-gradient(130deg,var(--navy),var(--blue));padding:40px 0;color:#fff">
  <div class="container">
    <h1 style="font-family:'DM Serif Display',serif;font-size:36px;margin-bottom:6px">⚙ Admin Panel</h1>
    <p style="opacity:.7;font-size:15px">Manage users and access control</p>
  </div>
</div>
<div class="container section-sm">
  {_flash_html()}
  {pending_banner}

  <div class="card" style="margin-bottom:32px">
    <div class="card-header" style="display:flex;justify-content:space-between;align-items:center">
      <h3 style="font-size:16px;font-weight:700;color:var(--navy)">👥 Registered Users</h3>
      <span style="font-size:13px;color:var(--muted)">{len(users)} total</span>
    </div>
    <div style="overflow-x:auto">
      <table class="data-table">
        <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Registered</th><th>Actions</th></tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
  </div>

  <div class="card">
    <div class="card-header">
      <h3 style="font-size:16px;font-weight:700;color:var(--navy)">📋 Allowed Email Whitelist</h3>
      <p style="font-size:13px;color:var(--muted);margin-top:4px">Only emails on this list (or the host email) can register.</p>
    </div>
    <div class="card-body">
      <form method="POST" action="/admin/whitelist/add" style="display:flex;gap:12px;margin-bottom:20px;align-items:flex-end;flex-wrap:wrap">
        <div class="form-group" style="margin:0;flex:1;min-width:220px">
          <label>Email Address to Allow</label>
          <input class="form-control" type="email" name="email" placeholder="user@gmail.com" required>
        </div>
        <div class="form-group" style="margin:0;flex:1;min-width:180px">
          <label>Note (optional)</label>
          <input class="form-control" type="text" name="note" placeholder="e.g. Site Engineer">
        </div>
        <button type="submit" class="btn btn-primary" style="align-self:flex-end">Add to Whitelist</button>
      </form>
      <div style="overflow-x:auto">
        <table class="data-table">
          <thead><tr><th>Email</th><th>Note</th><th>Added</th><th>Action</th></tr></thead>
          <tbody>{wl_rows}</tbody>
        </table>
      </div>
    </div>
  </div>
</div>"""
    return _page('Admin Panel', body, active='admin', full_width=True)

@app.route('/admin/approve/<int:uid>')
@host_required
def admin_approve(uid):
    db = get_db()
    u = db.execute('SELECT name,email FROM users WHERE id=?',(uid,)).fetchone()
    db.execute("UPDATE users SET status='active' WHERE id=?", (uid,))
    db.commit(); db.close()
    if u:
        # Notify the user they've been approved
        html_body = f"""
        <div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:32px;background:#f3f6fb;border-radius:12px">
          <h2 style="color:#0e1f5e;margin-bottom:8px">Access Approved! ✓</h2>
          <p style="color:#637897;font-size:15px;margin-bottom:24px">Hi {u['name']}, your account has been approved. You can now sign in.</p>
          <a href="{SITE_URL}/login" style="display:inline-block;padding:12px 28px;background:#1555c8;color:#fff;border-radius:8px;text-decoration:none;font-weight:700">Sign In Now →</a>
        </div>"""
        send_email(u['email'], 'Your Account Has Been Approved — Dynamic Communication',
                   html_body, f'Hi {u["name"]}, your account is approved. Sign in: {SITE_URL}/login')
        flash(f'✓ {u["name"]} approved and notified by email.', 'success')
    return redirect('/admin/users')

@app.route('/admin/remove/<int:uid>')
@host_required
def admin_remove(uid):
    db = get_db()
    u = db.execute('SELECT name FROM users WHERE id=? AND role!=?',(uid,'host')).fetchone()
    if u:
        db.execute('DELETE FROM users WHERE id=?', (uid,))
        db.commit()
        flash(f'User "{u["name"]}" permanently deleted.', 'success')
    else:
        flash('Cannot remove host account.', 'error')
    db.close()
    return redirect('/admin/users')

@app.route('/admin/restore/<int:uid>')
@host_required
def admin_restore(uid):
    db = get_db()
    u = db.execute('SELECT name FROM users WHERE id=?',(uid,)).fetchone()
    if u:
        db.execute("UPDATE users SET status='active' WHERE id=?", (uid,))
        db.commit()
        flash(f'User "{u["name"]}" restored.', 'success')
    db.close()
    return redirect('/admin/users')

@app.route('/admin/whitelist/add', methods=['POST'])
@host_required
def admin_whitelist_add():
    email = request.form.get('email','').strip().lower()
    note  = request.form.get('note','').strip()
    if email:
        db = get_db()
        try:
            db.execute('INSERT INTO user_whitelist(email,note) VALUES(?,?)', (email, note))
            db.commit()
            flash(f'✓ {email} added to whitelist.', 'success')
        except sqlite3.IntegrityError:
            flash(f'{email} is already in the whitelist.', 'error')
        db.close()
    return redirect('/admin/users')

@app.route('/admin/whitelist/remove/<int:wid>')
@host_required
def admin_whitelist_remove(wid):
    db = get_db()
    db.execute('DELETE FROM user_whitelist WHERE id=?', (wid,))
    db.commit(); db.close()
    flash('Email removed from whitelist.', 'success')
    return redirect('/admin/users')

# ── PAGES 
@app.route('/dashboard')
@login_required
def dashboard():
    q = request.args.get('q','').strip()
    return dashboard_page(search_q=q)

@app.route('/projects/<status>')
@login_required
def projects_by_status(status):
    if status not in ['Completed','On-going','Up-coming']:
        return redirect('/dashboard')
    return dashboard_page(filter_status=status)

# ── PROJECT MANAGEMENT 
@app.route('/project/<int:pid>')
def view_project(pid):
    db = get_db()
    p = db.execute('SELECT * FROM projects WHERE id=?',(pid,)).fetchone()
    if not p: db.close(); return redirect('/dashboard')
    u = db.execute('SELECT name FROM users WHERE id=?',(p['added_by'],)).fetchone() if p['added_by'] else None
    db.close()
    return view_project_page(p, u['name'] if u else 'Unknown')

@app.route('/project/add', methods=['GET','POST'])
@login_required
def add_project():
    if request.method == 'POST':
        enodeb_id    = request.form.get('enodeb_id','').strip()
        site_code    = request.form.get('site_code','').strip()
        site_name    = request.form.get('site_name','').strip()
        site_address = request.form.get('site_address','').strip()
        status       = request.form.get('status','On-going')
        notes        = request.form.get('notes','').strip()
        if not enodeb_id:
            flash('eNodeB ID is required.', 'error')
            return project_form_page()
        pdf_fn = xl_fn = None
        for field, key in [('pdf_file','pdf_fn'),('excel_file','xl_fn')]:
            f = request.files.get(field)
            if f and f.filename and allowed(f.filename):
                fn = secure_filename(f.filename)
                ts = datetime.now().strftime('%Y%m%d%H%M%S_')
                fn = ts + fn
                f.save(os.path.join(UPLOAD_DIR, fn))
                if field == 'pdf_file': pdf_fn = fn
                else: xl_fn = fn
        db = get_db()
        db.execute('INSERT INTO projects(enodeb_id,site_code,site_name,site_address,status,notes,pdf_file,excel_file,added_by) VALUES(?,?,?,?,?,?,?,?,?)',
                   (enodeb_id,site_code,site_name,site_address,status,notes,pdf_fn,xl_fn,session['uid']))
        db.commit(); db.close()
        flash(f'Project "{site_name or enodeb_id}" added successfully!', 'success')
        return redirect('/dashboard')
    return project_form_page()

@app.route('/project/edit/<int:pid>', methods=['GET','POST'])
@login_required
def edit_project(pid):
    db = get_db()
    p = db.execute('SELECT * FROM projects WHERE id=?',(pid,)).fetchone()
    if not p: db.close(); return redirect('/dashboard')
    if request.method == 'POST':
        enodeb_id    = request.form.get('enodeb_id','').strip()
        site_code    = request.form.get('site_code','').strip()
        site_name    = request.form.get('site_name','').strip()
        site_address = request.form.get('site_address','').strip()
        status       = request.form.get('status','On-going')
        notes        = request.form.get('notes','').strip()
        pdf_fn = p['pdf_file']; xl_fn = p['excel_file']
        for field, cur in [('pdf_file', p['pdf_file']),('excel_file', p['excel_file'])]:
            f = request.files.get(field)
            if f and f.filename and allowed(f.filename):
                fn = secure_filename(f.filename)
                ts = datetime.now().strftime('%Y%m%d%H%M%S_')
                fn = ts + fn
                f.save(os.path.join(UPLOAD_DIR, fn))
                if field == 'pdf_file': pdf_fn = fn
                else: xl_fn = fn
        db.execute('UPDATE projects SET enodeb_id=?,site_code=?,site_name=?,site_address=?,status=?,notes=?,pdf_file=?,excel_file=? WHERE id=?',
                   (enodeb_id,site_code,site_name,site_address,status,notes,pdf_fn,xl_fn,pid))
        db.commit(); db.close()
        flash('Project updated successfully!', 'success')
        return redirect(f'/project/{pid}')
    db.close()
    return project_form_page(p, 'Edit Project')

@app.route('/project/delete/<int:pid>')
@login_required
def delete_project(pid):
    db = get_db()
    db.execute('DELETE FROM projects WHERE id=?',(pid,))
    db.commit(); db.close()
    flash('Project deleted.', 'success')
    return redirect('/dashboard')

@app.route('/download/<path:filename>')
def download_file(filename):
    return send_from_directory(UPLOAD_DIR, filename, as_attachment=True)

@app.route('/logo')
def serve_logo():
    """Serve custom company logo — checks project_files/ then root folder."""
    for ext in ['png', 'jpg', 'jpeg', 'PNG', 'JPG', 'JPEG']:
        # Check project_files/ first
        fp = os.path.join(UPLOAD_DIR, f'logo.{ext}')
        if os.path.exists(fp):
            return send_from_directory(os.path.abspath(UPLOAD_DIR), f'logo.{ext}')
        # Then check root folder
        fp2 = f'logo.{ext}'
        if os.path.exists(fp2):
            return send_from_directory(os.path.abspath('.'), f'logo.{ext}')
    return '', 404

# ── As-BUILT REPORT 
@app.route('/asbuilt')
@login_required
def asbuilt():
    load_save_id = request.args.get('load_save', '')
    try:
        return render_template('index.html', load_save_id=load_save_id)
    except Exception:
        return f"""<html><body style="font-family:sans-serif;text-align:center;padding:60px">
        <h2>As-Built Report Tool</h2>
        <p>Ensure <code>templates/index.html</code> exists and run <code>app.py</code> on port 5000.</p>
        <p>Or open <a href="http://localhost:5000/asbuilt">localhost:5000/asbuilt</a> directly.</p>
        <a href="/">← Home</a></body></html>"""

@app.route('/generate_pdf', methods=['POST'])
@login_required
def generate_pdf():
    if not PDF_ENABLED:
        return 'PDF generation requires app.py', 500
    data = request.get_json(force=True)
    buf = build_pdf(data)
    return send_file(buf, as_attachment=True, download_name='AsBuilt_Report.pdf', mimetype='application/pdf')

@app.route('/generate_excel', methods=['POST'])
@login_required
def generate_excel():
    if not PDF_ENABLED:
        return 'Excel generation requires app.py', 500
    data = request.get_json(force=True)
    buf = build_excel(data)
    if buf is None: return 'openpyxl not installed', 500
    return send_file(buf, as_attachment=True, download_name='AsBuilt_Report.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

# ── AS-BUILT COLLABORATIVE SAVE / LOAD 
@app.route('/api/asbuilt/save', methods=['POST'])
@login_required
def asbuilt_save():
    """Save As-Built form data (text fields + images) shared across all users."""
    payload = request.get_json(force=True)
    project_id       = payload.get('project_id', 'default') or 'default'
    form_data_dict   = payload.get('form_data', {})
    form_data        = json.dumps(form_data_dict)
    img_data         = json.dumps(payload.get('img_store', {}))
    collab_comments  = payload.get('collab_comments', '')
    # Extract site label for File Drive — use eNodeB/project ID first, fallback to site name
    site_label = (project_id if project_id and project_id != 'default' else None) or \
                 form_data_dict.get('site_name') or \
                 form_data_dict.get('siteName') or \
                 form_data_dict.get('site-name') or \
                 'Untitled'
    u = me()
    db = get_db()
    db.execute(
        'INSERT INTO asbuilt_saves(project_id,form_data,img_data,collab_comments,saved_by,saved_by_name,site_label) VALUES(?,?,?,?,?,?,?)',
        (project_id, form_data, img_data, collab_comments, session['uid'], u['name'] if u else 'Unknown', site_label)
    )
    db.commit(); db.close()
    return jsonify({'success': True, 'message': 'Saved successfully'})

@app.route('/api/asbuilt/load-by-id/<int:save_id>')
@login_required
def asbuilt_load_by_id(save_id):
    """Load a specific As-Built save by its database ID (used by File Drive Open & Edit)."""
    db = get_db()
    row = db.execute('SELECT * FROM asbuilt_saves WHERE id=? AND deleted=0', (save_id,)).fetchone()
    db.close()
    if not row:
        return jsonify({'success': False, 'data': None})
    img_store = {}
    try:
        raw_img = row['img_data'] if row['img_data'] else '{}'
        img_store = json.loads(raw_img)
    except Exception:
        pass
    return jsonify({
        'success': True,
        'form_data': json.loads(row['form_data']),
        'img_store': img_store,
        'collab_comments': row['collab_comments'] or '',
        'saved_by': row['saved_by_name'],
        'saved_at': row['saved_at'],
        'project_id': row['project_id'],
        'site_label': row['site_label'] or '',
    })

@app.route('/api/asbuilt/load/<project_id>')
@login_required
def asbuilt_load(project_id):
    """Load the latest As-Built save for a given project_id."""
    db = get_db()
    row = db.execute(
        'SELECT * FROM asbuilt_saves WHERE project_id=? ORDER BY id DESC LIMIT 1',
        (project_id,)
    ).fetchone()
    db.close()
    if not row:
        return jsonify({'success': False, 'data': None})
    img_store = {}
    try:
        raw_img = row['img_data'] if row['img_data'] else '{}'
        img_store = json.loads(raw_img)
    except Exception:
        pass
    return jsonify({
        'success': True,
        'form_data': json.loads(row['form_data']),
        'img_store': img_store,
        'collab_comments': row['collab_comments'] or '',
        'saved_by': row['saved_by_name'],
        'saved_at': row['saved_at'],
    })

@app.route('/api/asbuilt/history/<project_id>')
@login_required
def asbuilt_history(project_id):
    """Return save history for a project (last 10 saves)."""
    db = get_db()
    rows = db.execute(
        'SELECT id,saved_by_name,saved_at,collab_comments FROM asbuilt_saves WHERE project_id=? ORDER BY id DESC LIMIT 10',
        (project_id,)
    ).fetchall()
    db.close()
    return jsonify([dict(r) for r in rows])

# FILE DRIVE
@app.route('/file-drive')
@login_required
def file_drive():
    db = get_db()
    rows = db.execute(
        "SELECT id, project_id, site_label, saved_by_name, saved_at FROM asbuilt_saves WHERE deleted=0 ORDER BY id DESC"
    ).fetchall()
    db.close()

    cards = ''
    for r in rows:
        label     = r['site_label'] or r['project_id'] or 'Untitled'
        label_esc = html_module.escape(label)
        label_js  = label.replace('\\', '\\\\').replace("'", "\\'").replace('"', '\\"')
        cards += f"""
        <div class="fd-card" id="fd-card-{r['id']}">
          <div class="fd-icon"></div>
          <div class="fd-info">
            <div class="fd-name" id="fd-name-{r['id']}">{label_esc}</div>
            <div class="fd-meta">Saved by {html_module.escape(r['saved_by_name'] or '—')} &nbsp;·&nbsp; {r['saved_at']}</div>
          </div>
          <div class="fd-actions">
            <button class="btn btn-sm fd-btn-rename" onclick="startRename({r['id']}, '{label_js}')">Rename</button>
            <a href="/asbuilt?load_save={r['id']}" class="btn btn-sm fd-btn-open">Open &amp; Edit</a>
            <button class="btn btn-sm fd-btn-delete" onclick="confirmDelete({r['id']}, '{label_js}')">Delete</button>
          </div>
        </div>"""

    empty = '<div style="text-align:center;padding:60px 20px;color:var(--muted);font-size:15px">No saved As-Built reports yet. <a href="/asbuilt" style="color:var(--blue)">Create one →</a></div>' if not rows else ''

    body = f"""
<div class="dash-header" style="padding:32px 0 60px">
  <div class="container">
    <div style="display:flex;justify-content:space-between;align-items:center">
      <div>
        <div class="dash-title">File Drive</div>
        <div class="dash-sub">All your saved As-Built reports — open, rename, or delete</div>
      </div>
      <a href="/asbuilt" class="btn btn-white">+ New AS-Built Report</a>
    </div>
  </div>
</div>
<div class="container" style="padding-top:0;padding-bottom:60px">
  <style>
    .fd-card{{display:flex;align-items:center;gap:16px;background:#fff;border:1px solid var(--border);border-radius:14px;padding:18px 22px;margin-bottom:14px;box-shadow:0 2px 10px rgba(14,31,94,.06);transition:box-shadow .2s}}
    .fd-card:hover{{box-shadow:0 6px 24px rgba(14,31,94,.12)}}
    .fd-icon{{font-size:32px;flex-shrink:0}}
    .fd-info{{flex:1;min-width:0}}
    .fd-name{{font-size:15px;font-weight:700;color:var(--navy);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
    .fd-meta{{font-size:12px;color:var(--muted);margin-top:3px}}
    .fd-actions{{display:flex;gap:8px;flex-shrink:0;flex-wrap:wrap}}
    .fd-btn-rename{{background:#eef2ff;color:#3730a3;border:none}}
    .fd-btn-open{{background:#ecfdf5;color:#065f46;border:none;text-decoration:none;display:inline-flex;align-items:center}}
    .fd-btn-delete{{background:#fee2e2;color:#991b1b;border:none}}
    .fd-btn-rename:hover{{background:#e0e7ff}}.fd-btn-open:hover{{background:#d1fae5}}.fd-btn-delete:hover{{background:#fecaca}}
    .rename-input{{font-size:15px;font-weight:700;color:var(--navy);border:2px solid var(--blue);border-radius:7px;padding:4px 10px;outline:none;width:260px}}
  </style>
  {empty}
  <div id="fd-list">{cards}</div>
</div>

<!-- Rename modal -->
<div id="rename-modal" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:9000;display:none;align-items:center;justify-content:center">
  <div style="background:#fff;border-radius:16px;padding:32px 36px;max-width:440px;width:90%;box-shadow:0 20px 60px rgba(0,0,0,.2)">
    <div style="font-size:18px;font-weight:800;color:var(--navy);margin-bottom:6px">✏ Rename File</div>
    <div style="font-size:13px;color:var(--muted);margin-bottom:18px">Enter a new site name for this saved report</div>
    <input type="text" id="rename-input" class="form-control" style="margin-bottom:20px" placeholder="Enter site name...">
    <input type="hidden" id="rename-id">
    <div style="display:flex;gap:10px;justify-content:flex-end">
      <button class="btn btn-outline" onclick="closeRenameModal()">Cancel</button>
      <button class="btn btn-primary" onclick="submitRename()">Save Name</button>
    </div>
  </div>
</div>

<!-- Delete confirm modal -->
<div id="delete-modal" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:9000;align-items:center;justify-content:center">
  <div style="background:#fff;border-radius:16px;padding:32px 36px;max-width:420px;width:90%;box-shadow:0 20px 60px rgba(0,0,0,.2)">
    <div style="font-size:18px;font-weight:800;color:#991b1b;margin-bottom:6px">🗑 Move to Recycle Drive?</div>
    <div style="font-size:13px;color:var(--muted);margin-bottom:6px">You are about to delete:</div>
    <div id="delete-name" style="font-size:15px;font-weight:700;color:var(--navy);background:var(--light);padding:10px 14px;border-radius:8px;margin-bottom:18px"></div>
    <div style="font-size:12px;color:var(--muted);margin-bottom:18px">This file will be moved to Recycle Drive. You can restore it from there.</div>
    <div style="display:flex;gap:10px;justify-content:flex-end">
      <button class="btn btn-outline" onclick="closeDeleteModal()">Cancel</button>
      <button class="btn" style="background:#fee2e2;color:#991b1b;font-weight:700" onclick="submitDelete()">Yes, Delete</button>
    </div>
  </div>
</div>

<script>
var _deleteId = null;
function startRename(id, currentName){{
  document.getElementById('rename-id').value = id;
  document.getElementById('rename-input').value = currentName;
  document.getElementById('rename-modal').style.display = 'flex';
  setTimeout(()=>document.getElementById('rename-input').focus(),100);
}}
function closeRenameModal(){{ document.getElementById('rename-modal').style.display = 'none'; }}
function submitRename(){{
  var id = document.getElementById('rename-id').value;
  var name = document.getElementById('rename-input').value.trim();
  if(!name) return;
  fetch('/file-drive/rename/' + id, {{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{name:name}})}})
  .then(r=>r.json()).then(d=>{{
    if(d.success){{
      document.getElementById('fd-name-'+id).textContent = name;
      closeRenameModal();
    }}
  }});
}}
function confirmDelete(id, name){{
  _deleteId = id;
  document.getElementById('delete-name').textContent = name;
  document.getElementById('delete-modal').style.display = 'flex';
}}
function closeDeleteModal(){{ document.getElementById('delete-modal').style.display = 'none'; _deleteId=null; }}
function submitDelete(){{
  if(!_deleteId) return;
  fetch('/file-drive/delete/' + _deleteId, {{method:'POST'}})
  .then(r=>r.json()).then(d=>{{
    if(d.success){{
      var card = document.getElementById('fd-card-' + _deleteId);
      card.style.opacity='0'; card.style.transform='translateX(40px)'; card.style.transition='all .3s';
      setTimeout(()=>card.remove(), 300);
      closeDeleteModal();
    }}
  }});
}}
document.getElementById('rename-modal').addEventListener('click',function(e){{if(e.target===this)closeRenameModal();}});
document.getElementById('delete-modal').addEventListener('click',function(e){{if(e.target===this)closeDeleteModal();}});
</script>
"""
    return _page('File Drive', body, active='filedrive')


@app.route('/file-drive/rename/<int:save_id>', methods=['POST'])
@login_required
def file_drive_rename(save_id):
    data = request.get_json(force=True)
    new_name = (data.get('name') or '').strip()
    if not new_name:
        return jsonify({'success': False, 'error': 'Name cannot be empty'})
    db = get_db()
    db.execute('UPDATE asbuilt_saves SET site_label=? WHERE id=? AND deleted=0', (new_name, save_id))
    db.commit(); db.close()
    return jsonify({'success': True})


@app.route('/file-drive/delete/<int:save_id>', methods=['POST'])
@login_required
def file_drive_delete(save_id):
    db = get_db()
    db.execute('UPDATE asbuilt_saves SET deleted=1 WHERE id=?', (save_id,))
    db.commit(); db.close()
    return jsonify({'success': True})


# RECYCLE DRIVE
@app.route('/recycle-drive')
@login_required
def recycle_drive():
    db = get_db()
    rows = db.execute(
        "SELECT id, project_id, site_label, saved_by_name, saved_at FROM asbuilt_saves WHERE deleted=1 ORDER BY id DESC"
    ).fetchall()
    db.close()

    cards = ''
    for r in rows:
        label     = r['site_label'] or r['project_id'] or 'Untitled'
        label_esc = html_module.escape(label)
        label_js  = label.replace('\\', '\\\\').replace("'", "\\'").replace('"', '\\"')
        cards += f"""
        <div class="rd-card" id="rd-card-{r['id']}">
          <div class="rd-icon"></div>
          <div class="rd-info">
            <div class="rd-name">{label_esc}</div>
            <div class="rd-meta">Saved by {html_module.escape(r['saved_by_name'] or '—')} &nbsp;·&nbsp; {r['saved_at']}</div>
          </div>
          <div class="rd-actions">
            <button class="btn btn-sm rd-btn-restore" onclick="restoreFile({r['id']}, '{label_js}')">Restore</button>
            <button class="btn btn-sm rd-btn-perm" onclick="permDelete({r['id']}, '{label_js}')">✕ Delete Forever</button>
          </div>
        </div>"""

    empty = '<div style="text-align:center;padding:60px 20px;color:var(--muted);font-size:15px">🎉 Recycle Drive is empty. No deleted files.</div>' if not rows else ''

    body = f"""
<div class="dash-header" style="padding:32px 0 60px;background:linear-gradient(130deg,#7f1d1d 0%,#991b1b 100%)">
  <div class="container">
    <div style="display:flex;justify-content:space-between;align-items:center">
      <div>
        <div class="dash-title">Recycle Drive</div>
        <div class="dash-sub">Deleted As-Built reports — restore or permanently delete</div>
      </div>
      <a href="/file-drive" class="btn btn-white">← Back to File Drive</a>
    </div>
  </div>
</div>
<div class="container" style="padding-top:0;padding-bottom:60px">
  <style>
    .rd-card{{display:flex;align-items:center;gap:16px;background:#fff;border:1px solid #fecaca;border-radius:14px;padding:18px 22px;margin-bottom:14px;box-shadow:0 2px 10px rgba(153,27,27,.06);transition:box-shadow .2s}}
    .rd-card:hover{{box-shadow:0 6px 24px rgba(153,27,27,.12)}}
    .rd-icon{{font-size:32px;flex-shrink:0;opacity:.6}}
    .rd-info{{flex:1;min-width:0}}
    .rd-name{{font-size:15px;font-weight:700;color:#7f1d1d;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
    .rd-meta{{font-size:12px;color:var(--muted);margin-top:3px}}
    .rd-actions{{display:flex;gap:8px;flex-shrink:0;flex-wrap:wrap}}
    .rd-btn-restore{{background:#ecfdf5;color:#065f46;border:none}}
    .rd-btn-perm{{background:#fee2e2;color:#991b1b;border:none}}
    .rd-btn-restore:hover{{background:#d1fae5}}.rd-btn-perm:hover{{background:#fecaca}}
  </style>
  {empty}
  <div id="rd-list">{cards}</div>
</div>

<!-- Perm delete confirm modal -->
<div id="perm-modal" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:9000;align-items:center;justify-content:center">
  <div style="background:#fff;border-radius:16px;padding:32px 36px;max-width:420px;width:90%;box-shadow:0 20px 60px rgba(0,0,0,.2)">
    <div style="font-size:18px;font-weight:800;color:#991b1b;margin-bottom:6px">⚠ Delete Forever?</div>
    <div style="font-size:13px;color:var(--muted);margin-bottom:6px">You are about to permanently delete:</div>
    <div id="perm-name" style="font-size:15px;font-weight:700;color:var(--navy);background:#fee2e2;padding:10px 14px;border-radius:8px;margin-bottom:18px"></div>
    <div style="font-size:12px;color:#991b1b;font-weight:600;margin-bottom:18px">⚠ This action cannot be undone. The file will be gone forever.</div>
    <div style="display:flex;gap:10px;justify-content:flex-end">
      <button class="btn btn-outline" onclick="closePermModal()">Cancel</button>
      <button class="btn" style="background:#991b1b;color:#fff;font-weight:700" onclick="submitPerm()">Delete Forever</button>
    </div>
  </div>
</div>

<script>
var _permId = null;
function restoreFile(id, name){{
  fetch('/recycle-drive/restore/' + id, {{method:'POST'}})
  .then(r=>r.json()).then(d=>{{
    if(d.success){{
      var card = document.getElementById('rd-card-' + id);
      card.style.background='#ecfdf5'; card.style.borderColor='#6ee7b7';
      card.querySelector('.rd-name').textContent = name + ' ✓ Restored!';
      card.querySelector('.rd-actions').innerHTML = '<span style="color:#065f46;font-size:13px;font-weight:600">Moved to File Drive</span>';
      setTimeout(()=>{{card.style.opacity='0';card.style.transition='opacity .4s';setTimeout(()=>card.remove(),400);}},1800);
    }}
  }});
}}
function permDelete(id, name){{
  _permId = id;
  document.getElementById('perm-name').textContent = name;
  document.getElementById('perm-modal').style.display = 'flex';
}}
function closePermModal(){{ document.getElementById('perm-modal').style.display = 'none'; _permId=null; }}
function submitPerm(){{
  if(!_permId) return;
  fetch('/recycle-drive/delete/' + _permId, {{method:'POST'}})
  .then(r=>r.json()).then(d=>{{
    if(d.success){{
      var card = document.getElementById('rd-card-' + _permId);
      card.style.opacity='0'; card.style.transform='scale(.95)'; card.style.transition='all .3s';
      setTimeout(()=>card.remove(),300);
      closePermModal();
    }}
  }});
}}
document.getElementById('perm-modal').addEventListener('click',function(e){{if(e.target===this)closePermModal();}});
</script>
"""
    return _page('Recycle Drive', body, active='recycledrive')


@app.route('/recycle-drive/restore/<int:save_id>', methods=['POST'])
@login_required
def recycle_restore(save_id):
    db = get_db()
    db.execute('UPDATE asbuilt_saves SET deleted=0 WHERE id=?', (save_id,))
    db.commit(); db.close()
    return jsonify({'success': True})


@app.route('/recycle-drive/delete/<int:save_id>', methods=['POST'])
@login_required
def recycle_perm_delete(save_id):
    db = get_db()
    db.execute('DELETE FROM asbuilt_saves WHERE id=? AND deleted=1 AND saved_by=?', (save_id, session['uid']))
    db.commit(); db.close()
    return jsonify({'success': True})


# ── API 
@app.route('/api/search')
@login_required
def api_search():
    q = request.args.get('q','').strip()
    if not q: return jsonify([])
    db = get_db()
    rows = db.execute(
        "SELECT id,enodeb_id,site_code,site_name,site_address,status FROM projects WHERE enodeb_id LIKE ? OR site_name LIKE ? OR site_code LIKE ? LIMIT 10",
        (f'%{q}%',f'%{q}%',f'%{q}%')).fetchall()
    db.close()
    return jsonify([dict(r) for r in rows])

# MAIN
if __name__ == '__main__':
    init_db()
    print("\n" + "="*60)
    print("  Dynamic Communication Pte Ltd — Website")
    print("="*60)
    print(f"  🌐  http://localhost:5001")
    print(f"  🗄️   Database: {DB}")
    print(f"  📁  Uploads:  {UPLOAD_DIR}/")
    print(f"  📄  PDF Tool: {'✓ Integrated' if PDF_ENABLED else '✗ Run app.py separately on port 5000'}")
    print("="*60 + "\n")
    app.run(debug=False, port=5001)