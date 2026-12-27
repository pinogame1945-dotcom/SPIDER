"""One bounded, encrypted research snapshot. No public output of timelines or balances."""
import os,sys,time,sqlite3,urllib.error
import spider,posts_collect as pc
db=spider.database(sys.argv[1])
db.executescript(pc.SCHEMA+'CREATE TABLE budget(stage TEXT,usd REAL,items INTEGER);')
key=os.environ['SOCIALDATA_API_KEY']
def balance(stage):
    value=float(spider.get('/user/balance',key)['balance_usd'])
    db.execute('insert into budget values(?,?,?)',(stage,value,items));db.commit()
    return value
items=0
start=balance('start')
limit=min(28000,int(start*5000)-400)
last=0
stop=False
def request(path,k,cursor=None):
    global items,last,stop
    if stop or items+250>limit:raise RuntimeError('budget')
    time.sleep(max(0,last+.58-time.monotonic()))
    last=time.monotonic()
    try:r=spider.get(path,k,cursor)
    except urllib.error.HTTPError as e:
        if e.code in (401,402,403,429):stop=True
        raise
    items+=len(r['users']) if path.endswith('/following') else len(r['tweets']) if path.endswith('/tweets') else 1
    return r
handles=open('requests/matched.txt').read().split()
assert len(set(handles))==len(handles)==40 and all(spider.HANDLE.fullmatch(h) for h in handles)
for i,h in enumerate(handles):
    if stop:break
    try:spider.collect(db,h,key,20,request)
    except Exception as e:print(type(e).__name__,flush=True)
    if i%10==9 and start-balance('network')>5.50:stop=True
for i,h in enumerate(handles):
    if stop:break
    scan,rows=pc.collect(h,key,limit=200,max_pages=12,request=request)
    with db:
        db.executemany('insert or ignore into posts values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',rows)
        db.execute('insert into post_scans values(?,?,?,?,?,?,?,?)',scan)
    if i%10==9 and start-balance('posts')>5.50:stop=True
balance('end')
db.close()
