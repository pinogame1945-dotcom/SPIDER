"""Bounded public professional timelines; no third-party quoted bodies."""
import argparse, concurrent.futures, json, os, re, sqlite3, threading, time, urllib.error
from spider import get, HANDLE, now

SCHEMA="""CREATE TABLE IF NOT EXISTS posts(
 id TEXT PRIMARY KEY, source_id TEXT NOT NULL, handle TEXT NOT NULL,
 created_at TEXT, text TEXT, is_repost INTEGER NOT NULL, is_reply INTEGER NOT NULL,
 is_quote INTEGER NOT NULL, likes INTEGER, reposts INTEGER, replies INTEGER,
 quotes INTEGER, views INTEGER, bookmarks INTEGER, urls_json TEXT, observed_at TEXT);
CREATE TABLE IF NOT EXISTS post_scans(
 handle TEXT PRIMARY KEY, source_id TEXT, returned INTEGER NOT NULL,
 stored INTEGER NOT NULL, pages INTEGER NOT NULL, status TEXT NOT NULL,
 http_code INTEGER, observed_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS post_interactions(post_id TEXT NOT NULL, kind TEXT NOT NULL, target_handle TEXT NOT NULL, PRIMARY KEY(post_id,kind,target_handle));"""
def number(v):
    return v if isinstance(v,int) and not isinstance(v,bool) and v>=0 else None
def post_row(t,uid,handle):
    u=t.get('user')
    if not isinstance(u,dict) or u.get('id_str')!=uid or u.get('protected') is not False: return None
    tid=t.get('id_str')
    if not isinstance(tid,str) or not tid.isdigit(): return None
    body=t.get('full_text') or t.get('text')
    if not isinstance(body,str): body=None
    repost=bool(t.get('retweeted_status')) or bool(body and body.startswith('RT @'))
    entities=t.get('entities') or {}
    urls=[]
    if not repost and isinstance(entities,dict):
        for item in entities.get('urls') or []:
            if isinstance(item,dict):
                v=item.get('expanded_url') or item.get('url')
                if isinstance(v,str) and v.startswith(('https://','http://')) and len(v)<=2048: urls.append(v)
    created=t.get('tweet_created_at') or t.get('created_at')
    return (tid,uid,handle,created if isinstance(created,str) else None,None if repost else body,
        int(repost),int(bool(t.get('in_reply_to_status_id_str'))),int(bool(t.get('is_quote_status'))),
        *[number(t.get(k)) for k in ('favorite_count','retweet_count','reply_count','quote_count','views_count','bookmark_count')],
        json.dumps(urls,ensure_ascii=False),now())
def interaction_rows(t,row):
    # Metadata only; never retain third-party quoted/reposted bodies.
    out=[]
    def add(kind,target):
        if isinstance(target,str) and HANDLE.fullmatch(target) and target.lower()!=row[2].lower():
            out.append((row[0],kind,target.lower()))
    def nested(key):
        obj=t.get(key)
        user=obj.get('user') if isinstance(obj,dict) else None
        return user.get('screen_name') if isinstance(user,dict) and user.get('protected') is False else None
    if row[5]:
        target=nested('retweeted_status')
        if not target:
            body=t.get('full_text') or t.get('text') or ''
            m=re.match(r'^RT @([A-Za-z0-9_]+):',body) if isinstance(body,str) else None
            target=m.group(1) if m else None
        add('repost',target)
    if row[7]:add('quote',nested('quoted_status'))
    if row[6]:add('reply',t.get('in_reply_to_screen_name'))
    return out
def collect(handle,key,limit=100,max_pages=8,request=get,interactions=None):
    uid=None;returned=pages=0;rows={};cursor=None;seen=set();status='page_limit';code=None
    try:
        p=request('/twitter/user/'+handle,key)
        uid=p.get('id_str')
        if p.get('protected') is not False or str(p.get('screen_name','')).lower()!=handle.lower() or not isinstance(uid,str) or not uid.isdigit():
            status='profile_unavailable';return (handle,uid,returned,len(rows),pages,status,code,now()),list(rows.values())
        for _ in range(max_pages):
            res=request('/twitter/user/'+uid+'/tweets',key,cursor)
            ts=res.get('tweets')
            if not isinstance(ts,list) or any(not isinstance(t,dict) for t in ts): raise ValueError('Unexpected response')
            pages+=1;returned+=len(ts)
            for t in ts:
                row=post_row(t,uid,handle)
                if row and len(rows)<limit and row[0] not in rows:
                    rows[row[0]]=row
                    if interactions is not None:interactions.extend(interaction_rows(t,row))
            nxt=res.get('next_cursor')
            if not nxt:status='end_of_list';break
            if not isinstance(nxt,str):raise ValueError('Invalid cursor')
            if nxt in seen:status='repeated_cursor';break
            if returned>=limit:status='sample_limit';break
            cursor=nxt;seen.add(nxt)
    except urllib.error.HTTPError as e:status='http_error';code=e.code
    except (OSError,ValueError,RuntimeError):status='error'
    return (handle,uid,returned,len(rows),pages,status,code,now()),list(rows.values())
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--db',required=True);ap.add_argument('--handles',required=True)
    args=ap.parse_args();key=os.environ.get('SOCIALDATA_API_KEY')
    if not key:ap.error('API key required')
    handles=list(dict.fromkeys(x.strip() for x in open(args.handles,encoding='utf-8') if x.strip()))
    if not 1<=len(handles)<=20 or any(not HANDLE.fullmatch(h) for h in handles):ap.error('Invalid handle list')
    lock=threading.Lock();stop=threading.Event();next_time=0.0
    def request(path,k,cursor=None):
        nonlocal next_time
        if stop.is_set():raise RuntimeError('Batch stopped')
        with lock:
            wait=max(0,next_time-time.monotonic())
            if wait:time.sleep(wait)
            if stop.is_set():raise RuntimeError('Batch stopped')
            next_time=time.monotonic()+0.65
        try:return get(path,k,cursor)
        except urllib.error.HTTPError as e:
            if e.code in (401,402,403,429):stop.set()
            raise
    db=sqlite3.connect(args.db);db.executescript(SCHEMA)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        metadata={h:[] for h in handles}
        futures=[pool.submit(collect,h,key,100,8,request,metadata[h]) for h in handles]
        for f in concurrent.futures.as_completed(futures):
            scan,rows=f.result()
            with db:
                db.executemany('INSERT OR IGNORE INTO posts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',rows)
                db.execute('INSERT OR REPLACE INTO post_scans VALUES (?,?,?,?,?,?,?,?)',scan)
                db.executemany('INSERT OR IGNORE INTO post_interactions VALUES (?,?,?)',metadata[scan[0]])
            print(json.dumps(dict(zip(['handle','returned','stored','pages','status','http_code','observed_at'],(scan[0],*scan[2:]))),ensure_ascii=False),flush=True)
    db.close()
if __name__=='__main__':main()
