"""Loopback-only workbench with authoritative Python reviews and an audit log."""
import csv
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import sqlite3
from urllib.parse import urlparse, parse_qs
from .pipeline import ROOT, workbench, read_json
from .engine import review_lot, expected_profit_cents


@contextmanager
def database(path):
    db=sqlite3.connect(path)
    try:
        with db: yield db
    finally: db.close()


def initialize_db(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    with database(path) as db:
        db.executescript((ROOT/'sql/schema.sql').read_text(encoding='utf-8'))


def safe_csv(value):
    text=str(value if value is not None else '')
    return "'"+text if text.lstrip().startswith(('=','+','-','@')) else text


def parse_quotes(text):
    reader=csv.DictReader(io.StringIO(text))
    headers=reader.fieldnames or []
    if len(headers)!=len(set(headers)) or any(not header.strip() for header in headers):
        raise ValueError('CSV headers must be unique and nonempty')
    required={'quote_id','event_id','section','row','currency','quantity','price_cents','channel','fee_basis','comparable','observed_at'}
    if not required.issubset(reader.fieldnames or []):
        raise ValueError('Missing quote columns: '+', '.join(sorted(required-set(reader.fieldnames or []))))
    rows=[]
    for line,row in enumerate(reader,2):
        if len(rows)>=500: raise ValueError('Maximum 500 quotes per import')
        try:
            if None in row: raise ValueError('Extra fields')
            row={k:(v or '').strip() for k,v in row.items()}
            row['quantity']=int(row['quantity']);row['price_cents']=int(row['price_cents'])
            if row['comparable'].lower() not in {'true','false'}: raise ValueError('comparable must be true or false')
            row['comparable']=row['comparable'].lower()=='true'
        except (ValueError,TypeError) as exc: raise ValueError(f'CSV line {line}: {exc}') from exc
        rows.append(row)
    if not rows: raise ValueError('CSV contains no quotes')
    if len({r['quote_id'] for r in rows})!=len(rows): raise ValueError('Duplicate quote IDs')
    return rows


def make_handler(db_path):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,directory=str(ROOT/'web'),**kwargs)

        def respond(self,value,status=200):
            data=json.dumps(value,ensure_ascii=False).encode()
            self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)

        def do_GET(self):
            route=urlparse(self.path)
            try:
                if route.path=='/api/workbench':
                    day=parse_qs(route.query).get('as_of',['2026-11-25'])[0]
                    return self.respond(workbench(day))
                if route.path=='/api/practice': return self.respond(read_json(ROOT/'data/scenarios/practice.json'))
                if route.path in {'/api/decisions','/api/decisions.csv'}:
                    with database(db_path) as db:
                        rows=db.execute('SELECT id,recorded_at,lot_id,disposition,note,result_json FROM review_log ORDER BY id DESC').fetchall()
                    items=[dict(zip(['id','recorded_at','lot_id','disposition','note','result'],r)) for r in rows]
                    for item in items:item['result']=json.loads(item['result'])
                    if route.path.endswith('.csv'):
                        out=io.StringIO(newline='');w=csv.writer(out);w.writerow(['id','recorded_at','lot_id','disposition','note','status','suggested_cents','input_hash'])
                        for item in items:w.writerow([safe_csv(v) for v in [item['id'],item['recorded_at'],item['lot_id'],item['disposition'],item['note'],item['result']['status'],item['result']['suggested_price_cents'],item['result']['input_hash']]])
                        content=out.getvalue().encode('utf-8-sig');self.send_response(200);self.send_header('Content-Type','text/csv');self.send_header('Content-Disposition','attachment; filename="decision-log.csv"');self.end_headers();self.wfile.write(content);return
                    return self.respond(items)
                if route.path.startswith('/api/'): return self.respond({'error':'Not found'},404)
                return super().do_GET()
            except (ValueError,KeyError) as exc:return self.respond({'error':str(exc)},400)

        def do_POST(self):
            origin=self.headers.get('Origin')
            allowed={f'http://127.0.0.1:{self.server.server_port}',f'http://localhost:{self.server.server_port}'}
            if origin and origin not in allowed:return self.respond({'error':'Origin not allowed'},403)
            if self.headers.get('Content-Type','').split(';')[0]!='application/json':return self.respond({'error':'JSON required'},415)
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=65536:return self.respond({'error':'Body must be between 1 and 65536 bytes'},413)
                payload=json.loads(self.rfile.read(length))
                if not isinstance(payload,dict):raise ValueError('JSON object required')
                if self.path=='/api/import-quotes':return self.respond({'quotes':parse_quotes(payload['csv'])})
                if self.path not in {'/api/review','/api/decisions'}:return self.respond({'error':'Not found'},404)
                result=review_lot(payload['lot'],payload['quotes'],payload['event'],payload['as_of'])
                lot=payload['lot']
                result['sensitivity']=[{'sale_probability':p,'expected_net_profit_cents':expected_profit_cents(lot['quantity'],lot['unit_cost_cents'],result['suggested_price_cents'] or lot['asking_price_cents'],lot['seller_fee_bps'],p)} for p in ['0.25','0.50','0.75','1.00']]
                if self.path=='/api/decisions':
                    note=payload.get('note','');disposition=payload.get('disposition')
                    if not isinstance(note,str):raise ValueError('Decision note must be text')
                    note=note.strip()
                    if len(note)<10 or len(note)>2000:raise ValueError('Decision note must be 10–2000 characters')
                    if disposition not in {'accept','hold','escalate'}:raise ValueError('Invalid disposition')
                    if disposition=='accept' and result['status'] not in {'PRICE_CHANGE','HOLD'}:raise ValueError('Cannot accept a blocked recommendation; hold or escalate')
                    with database(db_path) as db:
                        cursor=db.execute('INSERT INTO review_log(recorded_at,lot_id,disposition,note,inputs_json,result_json) VALUES (?,?,?,?,?,?)',(datetime.now(timezone.utc).isoformat(),lot['lot_id'],disposition,note,json.dumps(payload,sort_keys=True),json.dumps(result,sort_keys=True)))
                        result['decision_id']=cursor.lastrowid
                return self.respond(result)
            except (ValueError,KeyError,TypeError,OverflowError) as exc:return self.respond({'error':str(exc)},400)

    return Handler


def serve(port=8765, db_path=None):
    db_path=Path(db_path or ROOT/'runtime/decisions.sqlite')
    initialize_db(db_path)
    httpd=ThreadingHTTPServer(('127.0.0.1',port),make_handler(db_path))
    print(f'Ticket desk: http://127.0.0.1:{httpd.server_port}',flush=True)
    try:httpd.serve_forever()
    except KeyboardInterrupt:pass
    finally:httpd.server_close()
