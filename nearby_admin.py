"""Operator-only dashboard for Nearby engagement data."""

import hmac
import secrets
import time
from datetime import datetime, timezone
from html import escape
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlsplit


SCHEMA = """
CREATE TABLE IF NOT EXISTS operator_password (
 id INTEGER PRIMARY KEY CHECK(id=1), salt TEXT NOT NULL, password TEXT NOT NULL,
 temporary INTEGER NOT NULL, failures INTEGER NOT NULL DEFAULT 0, retry_after INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS operator_sessions (token TEXT PRIMARY KEY, expires INTEGER NOT NULL);
"""

PAGE_SIZE = 30


def store_password(db, password, digest, temporary=False):
    salt = secrets.token_hex(16)
    db.execute("INSERT OR REPLACE INTO operator_password VALUES(1,?,?,?,0,0)",
               (salt, digest(password, salt), int(temporary)))
    db.execute("DELETE FROM operator_sessions")


def render(handler, content, status=200, cookie=None):
    page = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BuyGet Nearby Admin</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#fff5e6;color:#301831;font:16px system-ui}}
main{{max-width:1140px;margin:auto;padding:clamp(16px,4vw,45px)}} h1{{margin-top:0}}
section,form{{background:#fff;border:1px solid #ecd7e8;border-radius:14px;padding:1rem;margin:1rem 0}}
label{{display:block;margin-bottom:.7rem}} input,button{{font:inherit;padding:.6rem;border-radius:8px;border:1px solid #8b527e}}
button{{background:#682553;color:white;cursor:pointer}} a{{color:#682553}} .metrics{{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:.6rem}}
.metric{{padding:.85rem;background:#f5e4f4;border-radius:9px}} .metric strong{{display:block;font-size:1.5rem}}
.scroll{{overflow:auto}} table{{border-collapse:collapse;width:100%;white-space:nowrap}}
th,td{{padding:.55rem;text-align:left;border-bottom:1px solid #ecd7e8}} nav{{margin:.75rem 0}}
</style><main><h1>BuyGet Nearby Admin</h1>{content}</main></html>"""
    return handler.respond(status, page.encode(), "text/html; charset=utf-8", cookie=cookie,
                           referrer_policy="same-origin")


def form(title, fields, action, button):
    inputs = "".join(f'<label>{label}<br><input type="password" name="{name}" '
                     f'autocomplete="{autocomplete}" maxlength="128" required></label>'
                     for label, name, autocomplete in fields)
    return (f'<form method="post"><h2>{title}</h2>{inputs}'
            f'<button name="action" value="{action}">{button}</button></form>')


def date(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d %H:%M") if timestamp else "—"


def normalized_origin(value):
    """Return a canonical HTTP(S) origin, accepting a full Referer URL too."""
    try:
        parsed = urlsplit(value)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
            return None
        scheme = parsed.scheme.lower()
        host = parsed.hostname.rstrip(".").lower()
        port = parsed.port
        if port and not ((scheme == "https" and port == 443) or (scheme == "http" and port == 80)):
            host = f"{host}:{port}"
        return f"{scheme}://{host}"
    except (TypeError, ValueError):
        return None


def same_site_submission(headers, expected_origin):
    """Validate form submissions against Origin, falling back to Referer."""
    supplied = headers.get("Origin", "").strip()
    if not supplied:
        supplied = headers.get("Referer", "").strip()
    expected = normalized_origin(expected_origin)
    return bool(expected and supplied and normalized_origin(supplied) == expected)


def table(title, headers, rows, total, page, tab):
    columns = "".join(f"<th scope='col'>{escape(header)}</th>" for header in headers)
    entries = "".join("<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in row) + "</tr>"
                      for row in rows)
    links = []
    if page > 1:
        links.append(f'<a href="?view={tab}&amp;page={page-1}">Previous</a>')
    if page * PAGE_SIZE < total:
        links.append(f'<a href="?view={tab}&amp;page={page+1}">Next</a>')
    result = f'<div class="scroll"><table><thead><tr>{columns}</tr></thead><tbody>{entries}</tbody></table></div>'
    return f"<section><h2>{title} ({total})</h2>{result if entries else '<p>No activity yet.</p>'}<nav>{' · '.join(links)}</nav></section>"


def dashboard(db, now, bots, query):
    metrics = db.execute("""
        SELECT (SELECT COUNT(*) FROM profiles) AS "Registered people",
               (SELECT COUNT(*) FROM profiles WHERE seen>=?) AS "Activity selected in last 15 min",
               (SELECT COUNT(DISTINCT profile) FROM sessions WHERE expires>?) AS "People with a valid session",
               (SELECT COUNT(*) FROM (SELECT profile FROM photos GROUP BY profile HAVING COUNT(*)>=10)) AS "Complete profiles",
               (SELECT COUNT(*) FROM messages m JOIN profiles p ON p.id=m.sender JOIN profiles r ON r.id=m.recipient) AS "Messages between people",
               (SELECT COUNT(*) FROM messages m JOIN profiles p ON p.id=m.sender WHERE NOT EXISTS
                   (SELECT 1 FROM profiles WHERE id=m.recipient)) AS "Messages sent to companions",
               (SELECT COUNT(*) FROM gifts) AS "Gifts recorded",
               (SELECT COUNT(*) FROM gifts WHERE accepted=1) AS "Gifts confirmed by recipients",
               (SELECT COUNT(*) FROM gift_photos) AS "Gift photos shared",
               (SELECT COUNT(*) FROM bot_reveals) AS "Companion photos revealed",
               (SELECT COUNT(*) FROM dream_entries) AS "Dream entries",
               (SELECT COUNT(*) FROM dream_entries WHERE shared=1) AS "Shared dreams",
               (SELECT COUNT(*) FROM gift_preferences WHERE role IN ('give','receive','both')) AS "People open to gifts"
    """, (now-900, now)).fetchone()
    cards = "".join(f'<div class="metric"><strong>{metrics[label]}</strong>{escape(label)}</div>'
                    for label in metrics.keys())
    view = query.get("view", ["people"])[0]
    page_text = query.get("page", ["1"])[0]
    page = max(1, int(page_text)) if page_text.isdecimal() and len(page_text) <= 8 else 1
    offset = (page-1)*PAGE_SIZE
    if view == "support":
        raw_thread = query.get("thread", [""])[0]
        selected = int(raw_thread) if raw_thread.isdecimal() and len(raw_thread) <= 12 else 0
        if selected:
            thread = db.execute("SELECT t.*,p.name,p.id AS member FROM support_threads t JOIN profiles p ON p.id=t.profile WHERE t.id=?",
                                (selected,)).fetchone()
            if not thread:
                details = '<section><p>Support conversation not found.</p><a href="?view=support">Back to inbox</a></section>'
            else:
                messages = db.execute("SELECT sender,body,sent FROM support_messages WHERE thread_id=? ORDER BY id",
                                      (selected,)).fetchall()
                history = "".join(f'<article class="support-message {"operator" if r["sender"]=="operator" else ""}"><small>{"Support" if r["sender"]=="operator" else escape(thread["name"])} · {date(r["sent"])} UTC</small>{escape(r["body"]).replace(chr(10), "<br>")}</article>' for r in messages)
                reply = f'''<form method="post"><h3>Reply to {escape(thread["name"])} · {escape(thread["member"])}</h3>
                    <input type="hidden" name="thread_id" value="{selected}">
                    <label>Message<br><textarea name="message" maxlength="4000" rows="5" required></textarea></label>
                    <button name="action" value="support_reply">Send reply</button></form>'''
                details = (f'<section><a href="?view=support">← Support inbox</a><h2>{escape(thread["subject"])}</h2>'
                           f'<p>{escape(thread["name"])} · {escape(thread["member"])} · {escape(thread["status"])}</p>'
                           f'{history or "<p>No messages yet.</p>"}{reply}</section>')
        else:
            records = db.execute("""SELECT t.id,t.subject,t.status,t.updated,p.name,p.id AS member,
                (SELECT body FROM support_messages WHERE thread_id=t.id ORDER BY id DESC LIMIT 1) AS latest,
                (SELECT COUNT(*) FROM support_messages WHERE thread_id=t.id) AS messages
                FROM support_threads t JOIN profiles p ON p.id=t.profile
                ORDER BY CASE t.status WHEN 'open' THEN 0 ELSE 1 END,t.updated DESC LIMIT ? OFFSET ?""",
                (PAGE_SIZE, offset)).fetchall()
            total = db.execute("SELECT COUNT(*) FROM support_threads").fetchone()[0]
            rows = "".join(f'<tr><td><a href="?view=support&amp;thread={r["id"]}">{escape(r["subject"])}</a></td>'
                f'<td>{escape(r["name"])}</td><td>{escape(r["member"])}</td><td>{escape(r["status"])}</td>'
                f'<td>{r["messages"]}</td><td>{date(r["updated"])} UTC</td><td>{escape((r["latest"] or "")[:160])}</td></tr>' for r in records)
            columns = "".join(f"<th>{h}</th>" for h in ("Subject", "User", "Member code", "Status", "Messages", "Updated (UTC)", "Latest message"))
            page_links = []
            if page > 1: page_links.append(f'<a href="?view=support&amp;page={page-1}">Previous</a>')
            if page * PAGE_SIZE < total: page_links.append(f'<a href="?view=support&amp;page={page+1}">Next</a>')
            details = f'<section><h2>Support inbox ({total})</h2><div class="scroll"><table><thead><tr>{columns}</tr></thead><tbody>{rows}</tbody></table></div><nav>{" · ".join(page_links)}</nav></section>'
    elif view == "gifts":
        totals = db.execute("""SELECT
            SUM(CASE WHEN opened_at IS NOT NULL THEN 1 ELSE 0 END) AS clicks,
            SUM(CASE WHEN rakuten_is_event='N' AND CAST(COALESCE(rakuten_sale_amount,'0') AS REAL)>0 THEN 1 ELSE 0 END) AS orders,
            SUM(CASE WHEN rakuten_is_event='Y' THEN 1 ELSE 0 END) AS preliminary,
            SUM(CASE WHEN opened_at IS NOT NULL AND NOT (rakuten_is_event='N' AND CAST(COALESCE(rakuten_sale_amount,'0') AS REAL)>0) THEN 1 ELSE 0 END) AS pending,
            MAX(rakuten_reported_at) AS latest_event FROM gifts""").fetchone()
        by_currency = db.execute("""SELECT rakuten_currency, SUM(CAST(rakuten_commission AS REAL)) AS total
            FROM gifts WHERE rakuten_is_event='N' AND CAST(COALESCE(rakuten_sale_amount,'0') AS REAL)>0
              AND rakuten_commission IS NOT NULL AND rakuten_currency IS NOT NULL
            GROUP BY rakuten_currency ORDER BY rakuten_currency""").fetchall()
        commission_text = " · ".join(f"{row['total']:.2f} {row['rakuten_currency']}" for row in by_currency) or "—"
        cards = "".join(f'<div class="metric"><strong>{escape(str(value))}</strong>{escape(label)}</div>'
            for label, value in (("Partner clicks", totals["clicks"] or 0),
                ("Finalized positive orders", totals["orders"] or 0), ("Waiting for final report", totals["pending"] or 0),
                ("Preliminary events", totals["preliminary"] or 0), ("Reported commissions", commission_text),
                ("Latest partner event (UTC)", date(totals["latest_event"]))))
        records = db.execute("""SELECT g.created,g.opened_at,s.name AS sender,r.name AS recipient,g.title,g.merchant,
            g.rakuten_is_event,g.rakuten_sale_amount,g.rakuten_commission,g.rakuten_currency,g.rakuten_order_id
            FROM gifts g LEFT JOIN profiles s ON s.id=g.sender LEFT JOIN profiles r ON r.id=g.recipient
            ORDER BY COALESCE(g.rakuten_reported_at,g.opened_at,g.created) DESC,g.id DESC LIMIT ? OFFSET ?""",
            (PAGE_SIZE, offset))
        def event_status(row):
            if row["rakuten_is_event"] == "N" and float(row["rakuten_sale_amount"] or 0) > 0:
                return "Finalized positive order"
            if row["rakuten_is_event"] == "Y": return "Preliminary event"
            if row["rakuten_is_event"] == "N": return "Zero / cancelled / adjusted"
            return "Awaiting partner report" if row["opened_at"] else "Created; not opened"
        rows = ((date(r["created"]), r["sender"] or "—", r["recipient"] or "—", r["title"], r["merchant"] or "—",
                 date(r["opened_at"]), event_status(r), r["rakuten_sale_amount"] or "—",
                 f"{r['rakuten_commission']} {r['rakuten_currency']}" if r["rakuten_commission"] else "—",
                 r["rakuten_order_id"] or "—") for r in records)
        total = db.execute("SELECT COUNT(*) FROM gifts").fetchone()[0]
        details = table("Gift purchase tracking", ("Created (UTC)", "From", "To", "Product", "Merchant", "Click recorded (UTC)",
                        "Partner status", "Reported sale", "Reported commission", "Partner order ID"), rows, total, page, "gifts")
    elif view == "connections":
        pairs = """
            WITH activity AS (
                SELECT sender,recipient,1 AS messages,0 AS gifts,0 AS confirmed,sent AS happened FROM messages
                UNION ALL SELECT sender,recipient,0,1,accepted,created FROM gifts
            ), pairs AS (
                SELECT min(sender,recipient) AS a,max(sender,recipient) AS b,SUM(messages) AS messages,
                       SUM(gifts) AS gifts,SUM(confirmed) AS confirmed,MAX(happened) AS last
                FROM activity GROUP BY 1,2
            )
        """
        total = db.execute(pairs + "SELECT COUNT(*) FROM pairs").fetchone()[0]
        records = db.execute(pairs + """SELECT pairs.*, pa.name AS name_a,pb.name AS name_b
            FROM pairs LEFT JOIN profiles pa ON pa.id=a LEFT JOIN profiles pb ON pb.id=b
            ORDER BY last DESC,a,b LIMIT ? OFFSET ?""", (PAGE_SIZE, offset))
        rows = ((r["name_a"] or bots.get(r["a"], {}).get("name", "Unknown"),
                 r["name_b"] or bots.get(r["b"], {}).get("name", "Unknown"),
                 "People" if r["name_a"] and r["name_b"] else "Companion chat",
                 r["messages"], r["gifts"], r["confirmed"], date(r["last"])) for r in records)
        details = table("Connections", ("Participant", "Participant", "Type", "Messages", "Gifts", "Confirmed", "Latest activity (UTC)"),
                        rows, total, page, "connections")
    else:
        records = db.execute("""SELECT p.id,p.name,p.choice,p.occasion,p.seen,p.terms_version,p.terms_accepted_at,p.adult_confirmed_at,COALESCE(g.role,'—') AS role,
            COALESCE(ip.address,'—') AS address,ip.recorded,
            (SELECT COUNT(*) FROM photos WHERE profile=p.id) AS photos,
            (SELECT COUNT(*) FROM dream_entries WHERE owner=p.id) AS dreams
            FROM profiles p LEFT JOIN gift_preferences g ON p.id=g.profile
            LEFT JOIN profile_login_ips ip ON ip.profile=p.id
            ORDER BY p.seen DESC,p.name COLLATE NOCASE,p.id LIMIT ? OFFSET ?""", (PAGE_SIZE, offset))
        rows = ((r["name"], r["id"], r["choice"], r["occasion"] or "—", r["photos"],
                 r["dreams"], r["role"], date(r["terms_accepted_at"]), r["terms_version"] or "—",
                 date(r["adult_confirmed_at"]), date(r["seen"]), r["address"], date(r["recorded"])) for r in records)
        details = table("People", ("Nickname", "Member code", "Profile", "Selected activity", "Photos", "Dreams", "Gift role", "Terms accepted (UTC)", "Terms version", "18+ confirmed (UTC)", "Activity selected (UTC)", "Latest sign-in IP", "Sign-in (UTC)"),
                        rows, metrics["Registered people"], page, "people")
    return (f'<div class="metrics">{cards}</div><nav><a href="?view=people">People</a> · '
            f'<a href="?view=connections">Connections</a> · <a href="?view=gifts">Gift tracking</a> · '
            f'<a href="?view=support">Support inbox</a></nav>{details}')


def handle(handler, db, query, origin, public_root, secure, digest, token_hash, bots):
    now = int(time.time())
    path = public_root + "/admin/"
    cookies = SimpleCookie(handler.headers.get("Cookie", ""))
    token = cookies.get("nearby_operator")
    session = token_hash(token.value) if token else ""
    logged_in = bool(db.execute("SELECT 1 FROM operator_sessions WHERE token=? AND expires>?",
                                (session, now)).fetchone())
    credentials = db.execute("SELECT * FROM operator_password WHERE id=1").fetchone()
    password_field = ("Password", "password", "current-password")
    login = form("Operator sign-in", [password_field], "login", "Sign in")
    change = form("Change operator password", [password_field, ("New password (at least 14 characters)", "new", "new-password")],
                  "change", "Save password")
    logout = '<form method="post"><button name="action" value="logout">Sign out</button></form>'
    if not credentials:
        return render(handler, "<p>Operator sign-in is being set up.</p>", 503)
    if handler.command == "GET":
        if not logged_in:
            return render(handler, login)
        if credentials["temporary"]:
            return render(handler, "<p>Set a new password to open the dashboard.</p>" + change + logout)
        return render(handler, dashboard(db, now, bots, query) + change + logout)
    if not same_site_submission(handler.headers, origin):
        return render(handler, '<p>The security check could not confirm this page. Reload the admin page and try again.</p><p><a href="">Return to Nearby Admin</a></p>', 403)
    length = int(handler.headers.get("Content-Length", "0"))
    if not 0 < length <= 20000:
        return render(handler, "<p>Invalid form.</p>", 400)
    fields = parse_qs(handler.rfile.read(length).decode())
    action = fields.get("action", [""])[0]
    password = fields.get("password", [""])[0]
    cookie_flags = f"; Path={path}; HttpOnly; SameSite=Strict" + ("; Secure" if secure else "")
    if action == "logout":
        db.execute("DELETE FROM operator_sessions WHERE token=?", (session,))
        return render(handler, login, cookie="nearby_operator=; Max-Age=0" + cookie_flags)
    if action == "support_reply":
        if not logged_in:
            return render(handler, login, 403)
        raw_id = fields.get("thread_id", [""])[0]
        message = fields.get("message", [""])[0].strip()
        if not raw_id.isdecimal() or len(raw_id) > 12 or not 1 <= len(message) <= 4000:
            return render(handler, '<p>Enter a reply of up to 4,000 characters.</p><p><a href="?view=support">Return to inbox</a></p>', 400)
        thread_id = int(raw_id)
        thread = db.execute("SELECT id FROM support_threads WHERE id=?", (thread_id,)).fetchone()
        if not thread:
            return render(handler, '<p>Support conversation not found.</p><p><a href="?view=support">Return to inbox</a></p>', 404)
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO support_messages(thread_id,sender,body,sent) VALUES(?,'operator',?,?)",
                   (thread_id, message, now))
        db.execute("UPDATE support_threads SET updated=?,status='replied' WHERE id=?", (now, thread_id))
        db.commit()
        handler.send_response(303)
        handler.send_header("Location", f"{path}?view=support&thread={thread_id}")
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        return
    if action != "login" and (action != "change" or not logged_in):
        return render(handler, login, 403)
    db.execute("BEGIN IMMEDIATE")
    credentials = db.execute("SELECT * FROM operator_password WHERE id=1").fetchone()
    if credentials["retry_after"] > now:
        return render(handler, "<p>Too many attempts. Try again in five minutes.</p>" + login, 429)
    if len(password) > 128 or not hmac.compare_digest(digest(password, credentials["salt"]), credentials["password"]):
        failures = credentials["failures"] + 1
        db.execute("UPDATE operator_password SET failures=?,retry_after=?",
                   (0 if failures >= 8 else failures, now+300 if failures >= 8 else 0))
        return render(handler, "<p>Password incorrect.</p>" + (change if action == "change" else login), 403)
    if action == "change":
        new = fields.get("new", [""])[0]
        if not 14 <= len(new) <= 128 or new == password:
            return render(handler, "<p>Enter a different password with 14–128 characters.</p>" + change, 400)
        store_password(db, new, digest)
    db.execute("UPDATE operator_password SET failures=0,retry_after=0")
    db.execute("DELETE FROM operator_sessions WHERE expires<=?", (now,))
    new_token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO operator_sessions VALUES(?,?)", (token_hash(new_token), now+28800))
    db.commit()
    handler.send_response(303)
    handler.send_header("Location", path)
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Set-Cookie", f"nearby_operator={new_token}; Max-Age=28800" + cookie_flags)
    handler.end_headers()
