import copy
import csv
import io
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from ticketdesk.calendar import price_phase, eligible_seat, utc_to_venue_date
from ticketdesk.pipeline import workbench, practice_fixture
from ticketdesk.server import initialize_db, make_handler, parse_quotes, safe_csv, database


class CalendarTests(unittest.TestCase):
    def test_price_boundaries(self):
        for day,phase,price in [('2026-12-13','advance',3200),('2026-12-14','game_week',3600),('2026-12-18','game_week',3600),('2026-12-19','game_day',3900),('2026-12-20','closed',None)]:
            result=price_phase('2026-12-19',day)
            self.assertEqual((result['phase'],result['published_base_cents']),(phase,price))

    def test_monday_game_day_precedence(self):
        self.assertEqual(price_phase('2026-12-14','2026-12-14')['phase'],'game_day')

    def test_explicit_local_timezone(self):
        self.assertEqual(utc_to_venue_date('2026-12-20T02:00:00Z'),'2026-12-19')
        self.assertEqual(utc_to_venue_date('2027-04-04T01:00:00Z'),'2027-04-03')

    def test_official_seat_scope(self):
        self.assertTrue(eligible_seat('219','9'))
        self.assertFalse(eligible_seat('219','8'))
        self.assertFalse(eligible_seat('201','12'))

    def test_source_reconciliation(self):
        data=workbench()
        self.assertEqual(data['all_events_count'],18)
        self.assertEqual(len(data['events']),9)
        self.assertEqual(len({e['event_id'] for e in data['events']}),9)
        self.assertTrue(all(e['home_team']=='Calgary Roughnecks' for e in data['events']))
        self.assertTrue(all(e['published_base_cents']==3200 for e in data['events']))
        self.assertEqual(data['events'][0]['next_change_date'],'2026-12-14')

    def test_source_prices_drive_calendar(self):
        self.assertEqual(price_phase('2026-12-19','2026-11-25',{'advance':3400,'game_week':3800,'game_day':4100})['published_base_cents'],3400)


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.db=Path(cls.temp.name)/'audit.sqlite'
        initialize_db(cls.db)
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(cls.db))
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.base=f'http://127.0.0.1:{cls.server.server_port}'
        cls.case=practice_fixture(workbench()['events'])['cases'][0]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.temp.cleanup()

    def request(self,path,payload=None,headers=None):
        request=Request(self.base+path,data=json.dumps(payload).encode() if payload is not None else None,headers=headers or {'Content-Type':'application/json'})
        try:
            with urlopen(request,timeout=5) as res:return res.status,res.read()
        except HTTPError as exc:return exc.code,exc.read()

    def test_review_and_durable_audit(self):
        status,body=self.request('/api/review',self.case)
        review=json.loads(body);self.assertEqual(status,200)
        self.assertEqual(review['suggested_price_cents'],5150)
        decision={**self.case,'note':'Matched all-in quotes; retain the documented cost floor.','disposition':'accept'}
        status,body=self.request('/api/decisions',decision);saved=json.loads(body)
        self.assertEqual(status,200);self.assertEqual(saved['input_hash'],review['input_hash'])
        with database(self.db) as db:
            row=db.execute('SELECT input_hash FROM review_outcomes WHERE id=?',(saved['decision_id'],)).fetchone()
            self.assertEqual(row[0],review['input_hash'])
            with self.assertRaises(sqlite3.IntegrityError):db.execute('DELETE FROM review_log WHERE id=?',(saved['decision_id'],))
            with self.assertRaises(sqlite3.IntegrityError):db.execute("UPDATE review_log SET note='rewritten' WHERE id=?",(saved['decision_id'],))

    def test_unqualified_case_cannot_be_accepted(self):
        value=copy.deepcopy(self.case);value['quotes']=[];value.update(note='No fresh comparable market quotes available.',disposition='accept')
        self.assertEqual(self.request('/api/decisions',value)[0],400)
        value['disposition']='escalate';self.assertEqual(self.request('/api/decisions',value)[0],200)

    def test_validation_and_origin(self):
        self.assertEqual(self.request('/api/review',{})[0],400)
        self.assertEqual(self.request('/api/workbench?as_of=invalid')[0],400)
        self.assertEqual(self.request('/api/review',self.case,{'Content-Type':'application/json','Origin':'https://example.com'})[0],403)
        self.assertEqual(self.request('/api/review',self.case,{'Content-Type':'text/plain'})[0],415)
        for note in [None,17,[]]:
            self.assertEqual(self.request('/api/decisions',{**self.case,'note':note,'disposition':'accept'})[0],400)

    def test_quote_import_and_csv_guard(self):
        fields=['quote_id','event_id','section','row','currency','quantity','price_cents','channel','fee_basis','comparable','observed_at']
        out=io.StringIO();writer=csv.DictWriter(out,fieldnames=fields,extrasaction='ignore');writer.writeheader();writer.writerow(self.case['quotes'][0])
        status,body=self.request('/api/import-quotes',{'csv':out.getvalue()})
        self.assertEqual(status,200);self.assertEqual(json.loads(body)['quotes'][0]['price_cents'],5100)
        self.assertEqual(self.request('/api/import-quotes',{'csv':'bad,headers\nx,y'})[0],400)
        self.assertEqual(self.request('/api/import-quotes',{'csv':'price_cents,price_cents\n10000,1'})[0],400)
        self.assertEqual(safe_csv('=1+1'),"'=1+1")
        self.assertEqual(safe_csv(' @SUM(A1)'),"' @SUM(A1)")


if __name__=='__main__':unittest.main()
