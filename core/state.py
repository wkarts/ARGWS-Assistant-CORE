"""Optional durable host replay protection/audit for one SQLite deployment."""
from contextlib import contextmanager
import sqlite3
import sys


class State:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS nonce(app TEXT, jti TEXT, expires INTEGER, PRIMARY KEY(app,jti))")
            db.execute("CREATE TABLE IF NOT EXISTS revoked(app TEXT, tenant TEXT, subject TEXT, PRIMARY KEY(app,tenant,subject))")
            db.execute("""CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, occurred INTEGER,
                          app TEXT, tenant TEXT, subject TEXT, scope TEXT, result TEXT)""")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=2)
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def record(db, now, app, tenant, subject, scope, result):
        db.execute("INSERT INTO audit(occurred,app,tenant,subject,scope,result) VALUES(?,?,?,?,?,?)",
                   (now, app, tenant, subject, scope, result))
        db.execute("DELETE FROM audit WHERE id < (SELECT MAX(id) - 9999 FROM audit)")

    def accept(self, claims, now, allowed=True):
        app, tenant, subject = (claims[field] for field in ("iss", "tenant", "sub"))
        nonce = (claims.get("installation", "") + ":" if claims.get("installation") else "") + claims["jti"]
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM nonce WHERE expires <= ?", (now,))
            revoked = db.execute("SELECT 1 FROM revoked WHERE app=? AND tenant=? AND subject=?",
                                 (app, tenant, subject)).fetchone()
            result = "denied"
            if allowed and not revoked:
                exists = db.execute("SELECT 1 FROM nonce WHERE app=? AND jti=?", (app, nonce)).fetchone()
                if exists:
                    result = "replay"
                elif db.execute("SELECT COUNT(*) FROM nonce").fetchone()[0] >= 10000:
                    result = "limit"
                else:
                    db.execute("INSERT INTO nonce VALUES(?,?,?)", (app, nonce, claims["exp"]))
                    result = "accepted"
            self.record(db, now, app, tenant, subject, claims["scope"], result)
        return result

    def revoke(self, now, app, tenant, subject):
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO revoked VALUES(?,?,?)", (app, tenant, subject))
            self.record(db, now, app, tenant, subject, "revoke", "revoked")


if __name__ == "__main__":
    import re
    import time

    if len(sys.argv) != 6 or sys.argv[2] != "revoke" or not all(
        re.fullmatch(r"[A-Za-z0-9_:.@-]{1,128}", field) for field in sys.argv[3:]
    ):
        raise SystemExit("Uso: python -m core.state DB revoke APP TENANT SUB")
    State(sys.argv[1]).revoke(int(time.time()), *sys.argv[3:])
