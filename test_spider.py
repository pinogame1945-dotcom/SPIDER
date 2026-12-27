import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from spider import database, collect, report

def user(uid, handle, protected=False):
    return dict(id_str=str(uid), screen_name=handle, protected=protected,
                name=handle, friends_count=3, followers_count=20)

class Tests(unittest.TestCase):
    def test_pages_dedup_public_and_report(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            db = database(Path(tmp)/"test.db")
            def fake(path,key,cursor=None):
                if path.endswith("/seed"):
                    return user(1,"seed")
                if cursor is None:
                    return {"users":[user(2,"two"),user(3,"hidden",True)],"next_cursor":"next"}
                return {"users":[user(2,"two"),user(4,"four")],"next_cursor":None}
            collect(db,"seed","fake",2,fake)
            self.assertEqual(db.execute("SELECT returned,public_count,pages,status FROM scans").fetchone(),(4,2,2,"end_of_list"))
            self.assertEqual(db.execute("SELECT count(*) FROM profiles").fetchone()[0],3)
            report(db,Path(tmp)/"out")
            self.assertIn("@two",(Path(tmp)/"out/network.html").read_text())
            self.assertNotIn("hidden",(Path(tmp)/"out/network.html").read_text())
            db.close()
    def test_cap_and_protected(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            db=database(Path(tmp)/"test.db")
            def fake(path,key,cursor=None):
                return user(1,"seed") if path.endswith("/seed") else {"users":[],"next_cursor":"next"}
            collect(db,"seed","fake",1,fake)
            self.assertEqual(db.execute("SELECT status FROM scans").fetchone()[0],"page_limit")
            with self.assertRaises(ValueError):
                collect(db,"secret","fake",1,lambda *args: user(2,"secret",True))
            db.close()
if __name__=="__main__":
    unittest.main()
