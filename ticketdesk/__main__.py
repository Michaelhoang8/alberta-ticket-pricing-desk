import argparse
from .pipeline import build

parser = argparse.ArgumentParser(description="Calgary ticket-pricing review workbench")
parser.add_argument("command", choices=["build", "serve"])
parser.add_argument("--port", type=int, default=8765)
parser.add_argument("--db", help="Optional isolated audit database")
parser.add_argument(
    "--clock",
    choices=["fixed", "server"],
    default="fixed",
    help="fixed: use each case's stated review time (reproducible practice); "
    "server: ignore client timestamps and review at the server's current UTC time",
)
args = parser.parse_args()
if args.command == "build":
    build()
else:
    from .server import serve

    serve(args.port, args.db, args.clock)
