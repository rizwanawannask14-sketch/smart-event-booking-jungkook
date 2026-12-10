import sqlite3, hashlib, uuid, time, os, json
from fastapi import FastAPI, Header
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from typing import Optional

app = FastAPI()
DB = "trustvault.db"

def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, email TEXT UNIQUE, pw TEXT, created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS docs(id TEXT PRIMARY KEY, owner TEXT, title TEXT, content TEXT, created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS shares(id TEXT PRIMARY KEY, doc_id TEXT, user_id TEXT, perm TEXT, created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id TEXT, created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT, action TEXT, doc_id TEXT, ts REAL, prev_hash TEXT, hash TEXT)")
    c.commit()
    c.close()
init()

def audit(actor, action, doc_id):
    c = db()
    last = c.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
    prev = last["hash"] if last else "GENESIS"
    ts = time.time()
    raw = prev + str(actor) + action + str(doc_id) + str(ts)
    h = hashlib.sha256(raw.encode()).hexdigest()
    c.execute("INSERT INTO audit(actor,action,doc_id,ts,prev_hash,hash) VALUES(?,?,?,?,?,?)", (actor, action, doc_id, ts, prev, h))
    c.commit()
    c.close()

def get_user(token: Optional[str]):
    if not token:
        return None
    c = db()
    r = c.execute("SELECT * FROM sessions WHERE token=?", (token,)).fetchone()
    c.close()
    return r["user_id"] if r else None

def hash_pw(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

class Signup(BaseModel):
    email: str
    password: str
class Login(BaseModel):
    email: str
    password: str
class DocIn(BaseModel):
    title: str
    content: str
class ShareIn(BaseModel):
    email: str
    permission: str
class RevokeIn(BaseModel):
    email: str

@app.get("/health")
def health():
    return {"status": "ok", "db": "sqlite"}

@app.post("/signup")
def signup(b: Signup):
    c = db()
    uid = str(uuid.uuid4())
    try:
        c.execute("INSERT INTO users VALUES(?,?,?,?)", (uid, b.email, hash_pw(b.password), time.time()))
        c.commit()
    except:
        c.close()
        return JSONResponse({"error": "email exists"}, status_code=400)
    c.close()
    audit(uid, "signup", "")
    return {"user_id": uid, "email": b.email}

@app.post("/login")
def login(b: Login):
    c = db()
    u = c.execute("SELECT * FROM users WHERE email=? AND pw=?", (b.email, hash_pw(b.password))).fetchone()
    c.close()
    if not u:
        return JSONResponse({"error": "invalid login"}, status_code=401)
    token = str(uuid.uuid4())
    c = db()
    c.execute("INSERT INTO sessions VALUES(?,?,?)", (token, u["id"], time.time()))
    c.commit()
    c.close()
    audit(u["id"], "login", "")
    return {"token": token, "user_id": u["id"], "email": u["email"]}

@app.post("/documents")
def upload(b: DocIn, x_token: Optional[str] = Header(None, alias="X-Token")):
    uid = get_user(x_token)
    if not uid:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    did = str(uuid.uuid4())
    c = db()
    c.execute("INSERT INTO docs VALUES(?,?,?,?,?)", (did, uid, b.title, b.content, time.time()))
    c.commit()
    c.close()
    audit(uid, "upload", did)
    return {"doc_id": did, "title": b.title}

@app.get("/documents")
def my_docs(x_token: Optional[str] = Header(None, alias="X-Token")):
    uid = get_user(x_token)
    if not uid:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    c = db()
    owned = c.execute("SELECT * FROM docs WHERE owner=?", (uid,)).fetchall()
    shared = c.execute("SELECT…docs.*, shares.perm as perm FROM docs JOIN shares ON shares.doc_id=docs.id WHERE shares.user_id=?", (uid,)).fetchall()
    c.close()
    return {"owned": [{"id": r["id"], "title": r["title"]} for r in owned], "shared": [{"id": r["id"], "title": r["title"], "permission": r["perm"]} for r in shared]}

def can_access(uid, did):
    c = db()
    d = c.execute("SELECT * FROM docs WHERE id=?", (did,)).fetchone()
    if not d:
        c.close()
        return None, None
    if d["owner"] == uid:
        c.close()
        return d, "owner"
    s = c.execute("SELECT * FROM shares WHERE doc_id=? AND user_id=?", (did, uid)).fetchone()
    c.close()
    if s:
        return d, s["perm"]
    return d, None

@app.get("/documents/{did}")
def view_doc(did: str, x_token: Optional[str] = Header(None, alias="X-Token")):
    uid = get_user(x_token)
    if not uid:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    d, perm = can_access(uid, did)
    if not d:
        return JSONResponse({"error": "not found"}, status_code=404)
    if not perm:
        audit(uid, "view_denied", did)
        return JSONResponse({"error": "forbidden - not shared with you"}, status_code=403)
    audit(uid, "view", did)
    return {"id": d["id"], "title": d["title"], "preview": d["content"][:200], "permission": perm}

@app.get("/documents/{did}/download")
def download_doc(did: str, x_token: Optional[str] = Header(None, alias="X-Token")):
    uid = get_user(x_token)
    if not uid:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    d, perm = can_access(uid, did)
    if not d:
        return JSONResponse({"error": "not found"}, status_code=404)
    if perm not in ["owner", "download"]:
        audit(uid, "download_denied", did)
        return JSONResponse({"error": "forbidden - view only, cannot download"}, status_code=403)
    audit(uid, "download", did)
    return {"id": d["id"], "title": d["title"], "content": d["content"]}

@app.post("/documents/{did}/share")
def share_doc(did: str, b: ShareIn, x_token: Optional[str] = Header(None, alias="X-Token")):
    uid = get_user(x_token)
    if not uid:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    c = db()
    d = c.execute("SELECT * FROM docs WHERE id=?", (did,)).fetchone()
    if not d:
        c.close()
        return JSONResponse({"error": "not found"}, status_code=404)
    if d["owner"] != uid:
        c.close()
        audit(uid, "share_denied_not_owner", did)
        return JSONResponse({"error": "forbidden - only owner can share"}, status_code=403)
    if b.permission not in ["view", "download"]:
        c.close()
        return JSONResponse({"error": "permission must be view or download"}, status_code=400)
    target = c.execute("SELECT * FROM users WHERE email=?", (b.email,)).fetchone()
    if not target:
        c.close()
        return JSONResponse({"error": "user not found"}, status_code=404)
    c.execute("DELETE FROM shares WHERE doc_id=? AND user_id=?", (did, target["id"]))
    c.execute("INSERT INTO shares VALUES(?,?,?,?,?)", (str(uuid.uuid4()), did, target["id"], b.permission, time.time()))
    c.commit()
    c.close()
    audit(uid, "share_" + b.permission + "to" + b.email, did)
    return {"ok": True, "shared_with": b.email, "permission": b.permission}

@app.post("/documents/{did}/revoke")
def revoke_doc(did: str, b: RevokeIn, x_token: Optional[str] = Header(None, alias="X-Token")):
    uid = get_user(x_token)
    if not uid:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    c = db()
    d = c.execute("SELECT * FROM docs WHERE id=?", (did,)).fetchone()
    if not d:
        c.close()
        return JSONResponse({"error": "not found"}, status_code=404)
    if d["owner"] != uid:
        c.close()
        audit(uid, "revoke_denied_not_owner", did)
        return JSONResponse({"error": "forbidden - only owner can revoke"}, status_code=403)
    target = c.execute("SELECT * FROM users WHERE email=?", (b.email,)).fetchone()
    if not target:
        c.close()
        return JSONResponse({"error": "user not found"}, status_code=404)
    c.execute("DELETE FROM shares WHERE doc_id=? AND user_id=?", (did, target["id"]))
    c.commit()
    c.close()
    audit(uid, "revoke_from_" + b.email, did)
    return {"ok": True, "revoked": b.email}

@app.delete("/documents/{did}")
def delete_doc(did: str, x_token: Optional[str] = Header(None, alias="X-Token")):
    uid = get_user(x_token)
    if not uid:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    c = db()
    d = c.execute("SELECT * FROM docs WHERE id=?", (did,)).fetchone()
    if not d:
        c.close()
        return JSONResponse({"error": "not found"}, status_code=404)
    if d["owner"] != uid:
        c.close()
        audit(uid, "delete_denied_not_owner", did)
        return JSONResponse({"error": "forbidden - only owner can delete"}, status_code=403)
    c.execute("DELETE FROM shares WHERE doc_id=?", (did,))
    c.execute("DELETE FROM docs WHERE id=?", (did,))
    c.commit()
    c.close()
    audit(uid, "delete", did)
    return {"ok": True, "deleted": did}

@app.get("/documents/{did}/audit")
def doc_audit(did: str, x_token: Optional[str] = Header(None, alias="X-Token")):
    uid = get_user(x_token)
    if not uid:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    c = db()
    d = c.execute("SELECT * FROM docs WHERE id=?", (did,)).fetchone()
    if not d:
        c.close()
        return JSONResponse({"error": "not found"}, status_code=404)
    if d["owner"] != uid:
        c.close()
        return JSONResponse({"error": "forbidden - only owner can view audit"}, status_code=403)
    rows = c.execute("SELECT * FROM audit WHERE doc_id=? ORDER BY id", (did,)).fetchall()
    c.close()
    audit(uid, "view_audit", did)
    return {"audit": [{"actor": r["actor"], "action": r["action"], "doc_id": r["doc_id"], "ts": r["ts"], "hash": r["hash"]} for r in rows]}

@app.get("/audit/verify")
def verify_audit(x_token: Optional[str] = Header(None, alias="X-Token")):
    uid = get_user(x_token)
    if not uid:
        return JSONResponse({"error": "forbidden - only owner can view audit"}, status_code=403)
    rows = c.execute("SELECT * FROM audit WHERE doc_id=? ORDER BY id", (did,)).fetchall()
    c.close()
    audit(uid, "view_audit", did)
    return {"audit": [{"actor": r["actor"], "action": r["action"], "doc_id": r["doc_id"], "ts": r["ts"], "hash": r["hash"]} for r in rows]}

@app.get("/audit/verify")
def verify_audit(x_token: Optional[str] = Header(None, alias="X-Token")):
    uid = get_user(x_token)
    if not uid:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    c = db()
    rows = c.execute("SELECT * FROM audit ORDER BY id").fetchall()
    c.close()
    prev = "GENESIS"
    for r in rows:
        raw = prev + str(r["actor"]) + r["action"] + str(r["doc_id"]) + str(r["ts"])
        h = hashlib.sha256(raw.encode()).hexdigest()
        if h != r["hash"]:
            return {"tampered": True, "at_id": r["id"]}
        prev = r["hash"]
    return {"tampered": False, "entries": len(rows)}

@app.get("/", response_class=HTMLResponse)
def home():
    return "<h1>TrustVault API Running</h1><p>Use /docs for API. Endpoints: signup, login, documents, share, revoke, audit</p>"