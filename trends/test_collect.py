import json
import tempfile
import unittest
from pathlib import Path

from trends.collect import annotate, collect, parse_google, parse_yahoo


GOOGLE = '''<rss xmlns:ht="https://trends.google.com/trending/rss"><channel>
<item><title>Topic A</title><ht:approx_traffic>5000+</ht:approx_traffic><pubDate>Mon, 28 Dec 2026 00:00:00 UTC</pubDate></item>
<item><title>Topic B</title><ht:approx_traffic>1000+</ht:approx_traffic></item>
<item><title>Ｔｏｐｉｃ Ａ</title></item>
</channel></rss>'''.encode('utf-8')

YAHOO = '''<html><article id="boost"><a data-cl-params="_cl_link:bzword;_cl_position:1"
href="https://search.yahoo.co.jp/realtime/search?p=Topic+B&amp;ei=UTF-8">Topic B</a></article>
<article id="atkey"><a data-cl-params="_cl_link:atk;_cl_position:2"
href="/realtime/search?p=Topic+B&amp;rkf=1"><span>2</span><h1>Topic B</h1></a>
<a data-cl-params="_cl_link:atk;_cl_position:1"
href="/realtime/search?p=Topic+A&amp;rkf=1"><span>1</span><h1>Topic A</h1></a>
<a data-cl-params="_cl_link:atk;_cl_position:3"
href="https://elsewhere.example/realtime/search?p=ignored">ignored</a></article>
<a data-cl-params="_cl_link:poptl;_cl_position:1" href="/realtime/search/tweet/123">Ignored post</a></html>'''.encode('utf-8')


class TrendTests(unittest.TestCase):
    def test_google(self):
        items = parse_google(GOOGLE)
        self.assertEqual([i["keyword"] for i in items], ["Topic A", "Topic B"])
        self.assertEqual(items[0]["approx_traffic"], "5000+")
        self.assertEqual(items[1]["position"], 2)

    def test_yahoo(self):
        items = parse_yahoo(YAHOO)
        self.assertEqual([(i["list"], i["position"], i["keyword"]) for i in items],
                         [("ranking", 1, "Topic A"), ("ranking", 2, "Topic B"),
                          ("rising", 1, "Topic B")])

    def test_reject_empty_responses(self):
        for parser, bad in [(parse_google, b"<rss><channel/></rss>"), (parse_yahoo, b"<html/>")]:
            with self.assertRaises(ValueError):
                parser(bad)

    def test_reject_dtd(self):
        with self.assertRaises(ValueError):
            parse_google(b'<!DOCTYPE rss [<!ENTITY test "test">]><rss/>')

    def test_rank_delta(self):
        prior = {"topics": [{"keyword":"Topic A","list":"ranking","position":4}]}
        current = [{"keyword":"Topic A","list":"ranking","position":1},
                   {"keyword":"Topic B","list":"ranking","position":2}]
        self.assertEqual(annotate(current, prior)[0]["position_delta"], 3)
        self.assertEqual(annotate(current, prior)[1]["status"], "new")
        self.assertEqual(annotate(current, None)[0]["status"], "baseline")

    def test_history_and_last_good(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            collect("google", out, data=GOOGLE, at="2026-12-28T00:00:00Z")
            later = collect("google", out, data=GOOGLE, at="2026-12-28T00:10:00Z")
            self.assertEqual(later["topics"][0]["position_delta"], 0)
            self.assertEqual(later["previous_observed_at"], "2026-12-28T00:00:00Z")
            with self.assertRaises(ValueError):
                collect("google", out, data=b"<rss/>")
            history = out / "history/google/2026-12-28.jsonl"
            self.assertEqual(len(history.read_text().splitlines()), 2)
            self.assertEqual(json.loads((out / "latest/google.json").read_text()), later)


if __name__ == "__main__":
    unittest.main()
