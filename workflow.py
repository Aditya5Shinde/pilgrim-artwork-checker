"""Approval state is computed by replaying a signed, append-only event log."""
import hashlib
import hmac
import json
import time
from database import transaction as transaction

STEPS = ["Design lead", "Brand manager", "Regulatory", "Quality", "Print vendor"]
USERS = {"designer": "Designer", "design": STEPS[0], "brand": STEPS[1],
         "regulatory": STEPS[2], "quality": STEPS[3], "vendor": STEPS[4]}


class Conflict(Exception):
    pass


class IntegrityError(Exception):
    pass


def schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY, body TEXT NOT NULL, signature TEXT NOT NULL UNIQUE);
        CREATE TABLE IF NOT EXISTS images(
            digest TEXT PRIMARY KEY, content BLOB NOT NULL);
        CREATE TRIGGER IF NOT EXISTS no_edit BEFORE UPDATE ON events BEGIN
            SELECT RAISE(ABORT,'Events are permanent');
        END;
        CREATE TRIGGER IF NOT EXISTS no_delete BEFORE DELETE ON events BEGIN
            SELECT RAISE(ABORT,'Events are permanent');
        END;
    """)


def sign(key, previous, body):
    return hmac.new(key, (previous + body).encode(), hashlib.sha256).hexdigest()


def history(db, key):
    rows = db.execute("SELECT body,signature FROM events ORDER BY id")
    return verified_history(rows, key, previous="")


def verified_history(rows, key, previous):
    """Check every link in a signature chain before returning its records."""
    result = []
    for body, signature in rows:
        if not hmac.compare_digest(signature, sign(key, previous, body)):
            raise IntegrityError("History integrity check failed.")
        result.append(json.loads(body))
        previous = signature
    return result


def append(db, key, event):
    last = db.execute("SELECT signature FROM events ORDER BY id DESC LIMIT 1").fetchone()
    body = json.dumps(event, sort_keys=True)
    db.execute("INSERT INTO events(body,signature) VALUES (?,?)",
               (body, sign(key, last[0] if last else "", body)))


def replay(events):
    packs = {}
    for event in events:
        versions = packs.setdefault(event["pack"], [])
        if event["action"] == "Uploaded":
            if versions and versions[-1]["status"] != "Rejected":
                versions[-1]["status"] = "Superseded"
                versions[-1]["waiting"] = None
            versions.append({**event, "status": "In review", "waiting": STEPS[0], "decisions": []})
        elif event["action"] in ("Deleted", "Restored"):
            # Keep approvals and timing intact. A deleted ID remains reserved.
            versions[-1].setdefault("changes", []).append(event)
            versions[-1]["deleted"] = event["action"] == "Deleted"
        else:
            version = versions[-1]
            version["decisions"].append(event)
            completed = len(version["decisions"])
            if event["action"] == "Rejected":
                version.update(status="Rejected", waiting=None)
            elif completed == len(STEPS):
                version.update(status="Ready to print", waiting=None)
            else:
                version["waiting"] = STEPS[completed]
    return packs


def check_revision(versions, base, code):
    if versions and versions[-1].get("deleted"):
        raise Conflict("Restore this upload before adding a version.")
    if len(versions) != base:
        raise Conflict("Another version has arrived. Refresh before uploading.")
    if versions and versions[-1]["report"]["code"] not in ("_unmatched", code):
        raise Conflict("A revision must use the same product.")


def upload(db, key, actor, data, report, pack=None, base=0):
    packs = replay(history(db, key))
    if pack is None:
        pack = f"P-{1 + sum(k.startswith('P-') for k in packs):03}"
    versions = packs.get(pack, [])
    check_revision(versions, base, report["code"])
    digest = hashlib.sha256(data).hexdigest()
    db.execute("INSERT INTO images VALUES (?,?) ON CONFLICT(digest) DO NOTHING", (digest, data))
    event = dict(pack=pack, version=base + 1, actor=actor, action="Uploaded",
                 at=time.time(), digest=digest, report=report)
    append(db, key, event)
    return event


def decide(db, key, pack, number, actor, action, comment):
    versions = replay(history(db, key)).get(pack, [])
    if not versions or number != len(versions) or versions[-1].get("deleted") or not versions[-1]["waiting"]:
        raise Conflict("This version is closed or no longer current.")
    version = versions[-1]
    if USERS.get(actor) != version["waiting"]:
        raise Conflict("This is another reviewer's turn.")
    if action not in {"Approved", "Rejected"}:
        raise Conflict("Unknown decision.")
    if action == "Approved" and actor == version["actor"]:
        raise Conflict("You cannot approve a version you uploaded.")
    if action == "Rejected" and not comment.strip():
        raise Conflict("Describe what the designer needs to change.")
    start = (version["decisions"] or [version])[-1]["at"]
    now = time.time()
    event = dict(pack=pack, version=number, actor=actor, action=action, role=USERS[actor],
                 comment=comment.strip(), at=now, seconds=max(0, now-start))
    append(db, key, event)
    return event


def change_visibility(db, key, pack, actor, action, version, decisions, changes):
    versions = replay(history(db, key)).get(pack)
    if not versions or not pack.startswith("P-") or versions[0]["actor"] != actor:
        raise PermissionError("Only the original uploader can manage a test upload.")
    last = versions[-1]
    if (version != len(versions) or decisions != len(last["decisions"])
            or changes != len(last.get("changes", []))
            or action != ("Restored" if last.get("deleted") else "Deleted")):
        raise Conflict("The upload changed. Refresh and try again.")
    event = dict(pack=pack, version=version, actor=actor, action=action, at=time.time())
    append(db, key, event)
    return event
