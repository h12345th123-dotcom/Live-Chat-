import sqlite3
import threading

class DB:
    def __init__(self, path):
        self.path=path; self.lock=threading.RLock()
        with self.con() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS config(k TEXT PRIMARY KEY,v TEXT);
            CREATE TABLE IF NOT EXISTS users(uid INTEGER PRIMARY KEY,username TEXT,first_name TEXT);
            CREATE TABLE IF NOT EXISTS chats(cid INTEGER PRIMARY KEY,title TEXT,type TEXT,added_by INTEGER);
            CREATE TABLE IF NOT EXISTS settings(cid INTEGER,k TEXT,v INTEGER,PRIMARY KEY(cid,k));
            CREATE TABLE IF NOT EXISTS members(cid INTEGER,uid INTEGER,username TEXT,first_name TEXT,last_name TEXT,PRIMARY KEY(cid,uid));
            CREATE TABLE IF NOT EXISTS strikes(cid INTEGER,uid INTEGER,n INTEGER,PRIMARY KEY(cid,uid));
            CREATE TABLE IF NOT EXISTS phrases(id INTEGER PRIMARY KEY AUTOINCREMENT,cid INTEGER,phrase TEXT);
            CREATE TABLE IF NOT EXISTS banned_users(uid INTEGER PRIMARY KEY, by_uid INTEGER, reason TEXT DEFAULT '');
            """)
    def con(self):
        c=sqlite3.connect(self.path,timeout=30); c.row_factory=sqlite3.Row; return c
    def get_config(self,k,d=""):
        with self.lock,self.con() as c:
            r=c.execute("SELECT v FROM config WHERE k=?",(k,)).fetchone()
            return r["v"] if r else d
    def set_config(self,k,v):
        with self.lock,self.con() as c:
            c.execute("INSERT INTO config(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",(k,str(v)))
    def save_user(self,uid,username,name):
        with self.lock,self.con() as c: c.execute("INSERT INTO users VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE SET username=excluded.username,first_name=excluded.first_name",(uid,username,name))
    def users(self):
        with self.lock,self.con() as c: return [r[0] for r in c.execute("SELECT uid FROM users")]
    def save_chat(self,cid,title,typ,added_by):
        with self.lock,self.con() as c: c.execute("INSERT INTO chats VALUES(?,?,?,?) ON CONFLICT(cid) DO UPDATE SET title=excluded.title,type=excluded.type,added_by=excluded.added_by",(cid,title,typ,added_by))
    def remove_chat(self,cid):
        with self.lock,self.con() as c: c.execute("DELETE FROM chats WHERE cid=?",(cid,))
    def list_chats(self,typ=None):
        with self.lock,self.con() as c:
            if typ: rows=c.execute("SELECT cid,title,type,added_by FROM chats WHERE type IN (?,?) ORDER BY title",(typ,"supergroup" if typ=="group" else typ))
            else: rows=c.execute("SELECT cid,title,type,added_by FROM chats ORDER BY title")
            return [(r["cid"],r["title"],r["type"],r["added_by"]) for r in rows]
    def set_setting(self,cid,k,v):
        with self.lock,self.con() as c: c.execute("INSERT INTO settings VALUES(?,?,?) ON CONFLICT(cid,k) DO UPDATE SET v=excluded.v",(cid,k,int(v)))
    def get_setting(self,cid,k,d=0):
        with self.lock,self.con() as c:
            r=c.execute("SELECT v FROM settings WHERE cid=? AND k=?",(cid,k)).fetchone()
            return int(r["v"]) if r else d
    def track(self,cid,uid,username,first,last):
        with self.lock,self.con() as c: c.execute("INSERT INTO members VALUES(?,?,?,?,?) ON CONFLICT(cid,uid) DO UPDATE SET username=excluded.username,first_name=excluded.first_name,last_name=excluded.last_name",(cid,uid,username,first,last))
    def members(self,cid):
        with self.lock,self.con() as c: return [(r["uid"],r["username"],r["first_name"],r["last_name"]) for r in c.execute("SELECT * FROM members WHERE cid=? ORDER BY uid",(cid,))]
    def count_members(self,cid):
        with self.lock,self.con() as c: return c.execute("SELECT COUNT(*) FROM members WHERE cid=?",(cid,)).fetchone()[0]
    def strike(self,cid,uid):
        with self.lock,self.con() as c:
            c.execute("INSERT INTO strikes VALUES(?,?,1) ON CONFLICT(cid,uid) DO UPDATE SET n=n+1",(cid,uid))
            return c.execute("SELECT n FROM strikes WHERE cid=? AND uid=?",(cid,uid)).fetchone()[0]
    def clear_strike(self,cid,uid):
        with self.lock,self.con() as c: c.execute("DELETE FROM strikes WHERE cid=? AND uid=?",(cid,uid))
    def add_phrase(self,cid,p):
        with self.lock,self.con() as c: c.execute("INSERT INTO phrases(cid,phrase) VALUES(?,?)",(cid,p))
    def phrases(self,cid):
        with self.lock,self.con() as c: return [(r["id"],r["phrase"]) for r in c.execute("SELECT id,phrase FROM phrases WHERE cid=? ORDER BY id",(cid,))]
    def match_phrase(self,cid,text):
        t=text.casefold()
        return any(p.casefold() in t for _,p in self.phrases(cid))
    def delete_phrase(self,pid):
        with self.lock,self.con() as c: c.execute("DELETE FROM phrases WHERE id=?",(pid,))

    def is_banned(self, uid):
        with self.lock,self.con() as c:
            return c.execute("SELECT 1 FROM banned_users WHERE uid=?",(uid,)).fetchone() is not None
    def ban_user(self, uid, by_uid, reason=""):
        with self.lock,self.con() as c:
            c.execute("INSERT INTO banned_users(uid,by_uid,reason) VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE SET by_uid=excluded.by_uid,reason=excluded.reason",(uid,by_uid,reason))
    def unban_user(self, uid):
        with self.lock,self.con() as c: c.execute("DELETE FROM banned_users WHERE uid=?",(uid,))
    def banned_users(self):
        with self.lock,self.con() as c:
            return [(r["uid"],r["by_uid"],r["reason"]) for r in c.execute("SELECT uid,by_uid,reason FROM banned_users ORDER BY uid")]
