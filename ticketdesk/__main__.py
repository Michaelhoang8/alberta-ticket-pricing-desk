import argparse
from .pipeline import build

parser=argparse.ArgumentParser(description='Calgary ticket-pricing review workbench')
parser.add_argument('command',choices=['build','serve'])
parser.add_argument('--port',type=int,default=8765)
parser.add_argument('--db',help='Optional isolated audit database')
args=parser.parse_args()
if args.command=='build':build()
else:
    from .server import serve
    serve(args.port,args.db)
