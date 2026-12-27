import unittest
from posts_collect import collect
class TestPosts(unittest.TestCase):
 def test_limit_and_author(self):
  u={'id_str':'12','screen_name':'test','protected':False}
  def fake(path,key,cursor=None):
   if path.endswith('test'):return u
   return {'tweets':[{'id_str':'123','user':u,'full_text':'sample','favorite_count':2},
    {'id_str':'124','user':{'id_str':'56','protected':False},'full_text':'other'}],'next_cursor':'next'}
  scan,rows=collect('test','fake',2,2,fake)
  self.assertEqual(scan[2:6],(2,1,1,'sample_limit'))
  self.assertEqual(rows[0][4],'sample')
 def test_repost_no_body(self):
  u={'id_str':'12','screen_name':'test','protected':False}
  def fake(path,key,cursor=None):
   if path.endswith('test'):return u
   return {'tweets':[{'id_str':'12','user':u,'full_text':'RT @example: other','retweeted_status':{}}],'next_cursor':None}
  scan,rows=collect('test','fake',10,2,fake)
  self.assertEqual(scan[5],'end_of_list');self.assertIsNone(rows[0][4]);self.assertEqual(rows[0][5],1)
if __name__=='__main__':unittest.main()
