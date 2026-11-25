"""Offline reproducible review pack built from attributed source facts."""
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
from .calendar import price_phase

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_DATE = '2026-11-25'


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def records(value, key):
    return value if isinstance(value, list) else value.get(key, [])


def workbench(as_of=SNAPSHOT_DATE):
    events = records(read_json(ROOT/'data/processed/events.json'), 'events')
    prices = records(read_json(ROOT/'data/processed/primary_prices.json'), 'prices')
    price_map = {r['phase']:r['price_cents'] for r in prices}
    if set(price_map) != {'advance','game_week','game_day'}:
        raise ValueError('Source price phases are incomplete')
    home = []
    for event in events:
        if 'Calgary' not in event['home_team']:
            continue
        item = dict(event)
        item['start_time'] = event.get('start_utc')
        item.update(price_phase(event['local_date'], as_of, price_map))
        home.append(item)
    home.sort(key=lambda e:e['local_date'])
    historical = ROOT/'data/processed/historical_context.json'
    return {'as_of': as_of, 'currency':'CAD', 'events':home,
            'all_events_count': len(events), 'primary_prices': prices,
            'historical_context': read_json(historical) if historical.exists() else None,
            'source_url':'https://calgaryroughnecks.com/endzone-plus/',
            'schedule_url':'https://calgaryroughnecks.com/events/',
            'data_note':'Published base prices exclude fees and taxes. Availability and resale transactions are not observed.'}


def practice_fixture(events):
    """Explicit invented paper positions; never presented as observed holdings."""
    cases=[]
    for idx, event in enumerate(events[:3]):
        lot={'lot_id':f'PAPER-{idx+1:03d}', 'event_id':event['event_id'],
             'section':'205', 'row':'12', 'quantity':2,
             'unit_cost_cents':[3600,4200,2800][idx],
             'asking_price_cents':[5500,5000,4400][idx],
             'seller_fee_bps':1000, 'floor_margin_bps':500,
             'currency':'CAD','acquired_at':'2026-11-01T18:00:00Z'}
        quotes=[]
        if idx != 2:
            for j, price in enumerate(([5100,5400] if idx==0 else [4100,4300])):
                quotes.append({'quote_id':f'PAPER-COMP-{idx+1}-{j+1}',
                    'event_id':event['event_id'],'section':'205','row':'12',
                    'currency':'CAD','quantity':2,'price_cents':price,
                    'channel':'secondary','fee_basis':'all_in','comparable':True,
                    'observed_at':'2026-11-25T17:00:00Z','data_kind':'practice_assumption'})
        cases.append({'label':['Competitive reprice','Cost-floor conflict','Missing market evidence'][idx],
                      'data_kind':'practice_assumption','lot':lot,'quotes':quotes,
                      'event':{'event_id':event['event_id'],'start_time':event['start_time']},
                      'as_of':'2026-11-25T18:00:00Z'})
    return {'disclosure':'Invented practice holdings and quotes attached to real scheduled events. No actual purchases, listings, sales, or revenue lift.', 'cases':cases}


def build():
    data=workbench()
    (ROOT/'reports').mkdir(exist_ok=True)
    (ROOT/'runtime').mkdir(exist_ok=True)
    (ROOT/'data/scenarios').mkdir(parents=True,exist_ok=True)
    (ROOT/'reports/workbench.json').write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
    fixture=practice_fixture(data['events'])
    (ROOT/'data/scenarios/practice.json').write_text(json.dumps(fixture,indent=2)+'\n',encoding='utf-8')
    fields=['event_id','local_date','away_team','game_week_monday','phase','published_base_cents','next_change_date','next_base_cents','days_to_event','fees_included','source_url']
    with (ROOT/'reports/price-calendar.csv').open('w',newline='',encoding='utf-8') as out:
        writer=csv.DictWriter(out,fieldnames=fields,extrasaction='ignore'); writer.writeheader();writer.writerows(data['events'])
    db=sqlite3.connect(ROOT/'runtime/analysis.sqlite')
    db.execute('CREATE TABLE IF NOT EXISTS price_calendar (event_id TEXT PRIMARY KEY, local_date TEXT, opponent TEXT, monday TEXT, base_cents INTEGER, next_cents INTEGER, days_left INTEGER)')
    with db:
        db.execute('DELETE FROM price_calendar')
        db.executemany('INSERT INTO price_calendar VALUES (?,?,?,?,?,?,?)',[(e['event_id'],e['local_date'],e['away_team'],e['game_week_monday'],e['published_base_cents'],e['next_base_cents'],e['days_to_event']) for e in data['events']])
    rows=db.execute('SELECT COUNT(*), MIN(base_cents), MAX(base_cents) FROM price_calendar').fetchone();db.close()
    digest=hashlib.sha256((ROOT/'data/processed/events.json').read_text(encoding='utf-8').encode('utf-8')).hexdigest()
    evidence={'as_of':data['as_of'],'schedule_rows':data['all_events_count'],'home_events':rows[0],
              'current_min_base_cents':rows[1],'current_max_base_cents':rows[2],
              'source_events_lf_normalized_sha256':digest,'practice_cases':len(fixture['cases'])}
    (ROOT/'reports/build-evidence.json').write_text(json.dumps(evidence,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(evidence))
    return evidence
