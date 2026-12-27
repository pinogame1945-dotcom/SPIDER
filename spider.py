#!/usr/bin/env python3
"""SPIDER: deliberate, bounded collection of public professional accounts."""
import argparse
import csv
import datetime as dt
import html
import json
import math
import os
import re
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://api.socialdata.tools"
HANDLE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    id TEXT PRIMARY KEY, handle TEXT NOT NULL, name TEXT, bio TEXT,
    public_url TEXT, follower_count INTEGER, following_count INTEGER,
    post_count INTEGER, observed_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY, source_id TEXT NOT NULL, observed_at TEXT NOT NULL,
    expected INTEGER, returned INTEGER NOT NULL DEFAULT 0,
    public_count INTEGER NOT NULL DEFAULT 0, pages INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL, next_cursor TEXT);
CREATE TABLE IF NOT EXISTS follows (
    scan_id INTEGER NOT NULL REFERENCES scans(id), source_id TEXT NOT NULL,
    target_id TEXT NOT NULL, PRIMARY KEY(scan_id, target_id));
"""
def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def database(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db

def get(path, key, cursor=None):
    if cursor is not None:
        path += "?" + urllib.parse.urlencode({"cursor": cursor})
    req = urllib.request.Request(BASE + path, headers={
        "Authorization": "Bearer " + key, "Accept": "application/json",
        "User-Agent": "SPIDER-research/0.1"})
    with urllib.request.urlopen(req, timeout=30) as response:
        data = json.load(response)
    if not isinstance(data, dict) or data.get("status") == "error":
        raise ValueError("Unexpected API response")
    return data

def profile(db, obj):
    if obj.get("protected") is not False:
        return None
    uid = obj.get("id_str")
    handle = obj.get("screen_name")
    if not isinstance(uid, str) or not uid.isdigit() or not isinstance(handle, str) or not HANDLE.fullmatch(handle):
        return None
    db.execute("""INSERT INTO profiles VALUES (?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET handle=excluded.handle, name=excluded.name,
        bio=excluded.bio, public_url=excluded.public_url,
        follower_count=excluded.follower_count, following_count=excluded.following_count,
        post_count=excluded.post_count, observed_at=excluded.observed_at""",
        (uid, handle, obj.get("name"), obj.get("description"), obj.get("url"),
         obj.get("followers_count"), obj.get("friends_count"), obj.get("statuses_count"), now()))
    return uid

def collect(db, handle, key, pages=1, request=get):
    handle = handle.removeprefix("@")
    if not HANDLE.fullmatch(handle) or not 1 <= pages <= 10:
        raise ValueError("Invalid handle or page cap (1-10)")
    target = request("/twitter/user/" + handle, key)
    if str(target.get("screen_name", "")).lower() != handle.lower():
        raise ValueError("Profile identity mismatch")
    source = profile(db, target)
    if source is None:
        raise ValueError("Public profile unavailable")
    expected = target.get("friends_count")
    scan = db.execute("INSERT INTO scans(source_id,observed_at,expected,status) VALUES(?,?,?,?)",
                      (source, now(), expected, "running")).lastrowid
    db.commit()
    cursor = None
    seen = set()
    returned = 0
    public = 0
    count = 0
    status = "page_limit"
    try:
        for _ in range(pages):
            result = request("/twitter/user/" + source + "/following", key, cursor)
            users = result.get("users")
            if not isinstance(users, list) or any(not isinstance(u, dict) for u in users):
                raise ValueError("Unexpected following response")
            count += 1
            returned += len(users)
            for user in users:
                uid = profile(db, user)
                if uid and uid != source:
                    row = db.execute("INSERT OR IGNORE INTO follows VALUES(?,?,?)", (scan, source, uid))
                    public += row.rowcount
            nxt = result.get("next_cursor")
            if nxt is not None and not isinstance(nxt, str):
                raise ValueError("Unexpected cursor")
            cursor = nxt or None
            if not cursor:
                status = "end_of_list"
                break
            if cursor in seen:
                status = "repeated_cursor"
                break
            seen.add(cursor)
            db.execute("UPDATE scans SET returned=?,public_count=?,pages=?,next_cursor=? WHERE id=?",
                       (returned, public, count, cursor, scan))
            db.commit()
    except Exception:
        status = "error"
        raise
    finally:
        db.execute("UPDATE scans SET returned=?,public_count=?,pages=?,status=?,next_cursor=? WHERE id=?",
                   (returned, public, count, status, cursor, scan))
        db.commit()
        print(json.dumps({"scan":scan,"expected":expected,"returned_rows":returned,
            "unique_public_edges":public,"pages":count,"status":status,
            "estimated_following_cost_usd":round(returned*0.0002,6)}, ensure_ascii=False))
    return scan

def report(db, out):
    # latest snapshot per explicitly collected source; absent edges are unknown
    scans = db.execute("""SELECT s.id,s.source_id,s.expected,s.returned,s.public_count,s.status
        FROM scans s JOIN (SELECT source_id,MAX(id) id FROM scans GROUP BY source_id) x ON x.id=s.id
        ORDER BY s.id""").fetchall()
    latest = [r[0] for r in scans]
    pairs = []
    for scan in latest:
        pairs += db.execute("SELECT source_id,target_id FROM follows WHERE scan_id=?", (scan,)).fetchall()
    sources = {r[1] for r in scans}
    counts = {}
    for a,b in pairs: counts[b] = counts.get(b,0)+1
    ranked = sorted((b for b,c in counts.items() if c>=2 or len(sources)==1), key=lambda b: (-counts[b],b))
    chosen = sources | set(ranked[:max(0,150-len(sources))])
    edges = [(a,b) for a,b in pairs if a in chosen and b in chosen]
    handles = dict(db.execute("SELECT id,handle FROM profiles"))
    out = Path(out)
    out.mkdir(parents=True,exist_ok=True)
    with (out/"edges.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f); w.writerow(["source_id","target_id"]); w.writerows(pairs)
    with (out/"coverage.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f); w.writerow(["scan_id","source_id","expected_following","returned_rows","unique_public_edges","status"]); w.writerows(scans)
    nodes=sorted(chosen)
    positions={u:(450+340*math.cos(2*math.pi*i/max(1,len(nodes))),450+340*math.sin(2*math.pi*i/max(1,len(nodes)))) for i,u in enumerate(nodes)}
    svg=['<svg viewBox="0 0 900 900" role="img" aria-label="Observed public follow network"><defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M0 0L10 5L0 10Z" fill="#64748b"/></marker></defs>']
    for a,b in edges:
        x,y=positions[a]; X,Y=positions[b]; dx=X-x;dy=Y-y;d=math.hypot(dx,dy) or 1
        svg.append(f'<line x1="{x+13*dx/d:.1f}" y1="{y+13*dy/d:.1f}" x2="{X-13*dx/d:.1f}" y2="{Y-13*dy/d:.1f}" stroke="#64748b" stroke-opacity=".6" marker-end="url(#arrow)"/>')
    for u,(x,y) in positions.items():
        label=html.escape("@"+handles.get(u,u))
        color="#8266ed" if u in sources else "#58a6a6"
        svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="11" fill="{color}"/><text x="{x:.1f}" y="{y+25:.1f}" text-anchor="middle" font-size="11" fill="#e2e8f0">{label}</text>')
    svg.append("</svg>")
    summary=f"{len(scans)} collected accounts · {len(pairs)} observed public edges · {len(nodes)} displayed nodes"
    doc='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>SPIDER — private report</title><style>body{background:#111827;color:#e2e8f0;font:16px system-ui;margin:24px auto;max-width:950px;padding:0 16px}svg{width:100%;background:#172033;border-radius:12px}small{color:#9ca3af}</style><h1>SPIDER</h1><p>'+html.escape(summary)+'</p><small>Observed links only. Purple: collected accounts. Teal: follow targets (shared by 2+ sources when multiple sources are collected). Up to 150 nodes when possible. Missing links are unknown. No inference of coordination.</small>'+''.join(svg)+'</html>'
    (out/"network.html").write_text(doc,encoding="utf-8")
    print(summary)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--db",default="private/spider.sqlite3")
    sub=ap.add_subparsers(dest="cmd",required=True)
    c=sub.add_parser("collect")
    c.add_argument("handle")
    c.add_argument("--pages",type=int,default=1,choices=range(1,11))
    r=sub.add_parser("report")
    r.add_argument("--out",default="private/report")
    a=ap.parse_args()
    db=database(a.db)
    if a.cmd=="collect":
        key=os.environ.get("SOCIALDATA_API_KEY")
        if not key: ap.error("Set SOCIALDATA_API_KEY")
        try: collect(db,a.handle,key,a.pages)
        except urllib.error.HTTPError as exc:
            print(f"Collection stopped: HTTP {exc.code}",file=sys.stderr);return 1
        except (ValueError,OSError) as exc:
            print("Collection stopped: "+type(exc).__name__,file=sys.stderr);return 1
    else: report(db,a.out)
    db.close()
    return 0

if __name__=="__main__":
    raise SystemExit(main())

