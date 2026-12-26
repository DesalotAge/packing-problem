import argparse
import json
from pathlib import Path
from . import budget


def main():
    p=argparse.ArgumentParser(description='Packing Discovery Engine')
    p.add_argument('command',choices=['ingest','gate','campaign','status','report'])
    p.add_argument('--root',default=str(Path(__file__).resolve().parents[1]))
    p.add_argument('--workers',type=int)
    args=p.parse_args();root=Path(args.root)
    if args.command=='ingest':
        import sys
        from .catalogue import main as ingest
        sys.argv=[sys.argv[0]];ingest()
    elif args.command in ('gate','campaign'):
        from .campaign import gate,run
        (gate if args.command=='gate' else run)(root,workers=args.workers or (2 if args.command=='gate' else None))
    else:
        db=budget.connect(root/'results/queue.sqlite3')
        if args.command=='status':print(json.dumps(budget.status(db),indent=2))
        else:
            from .reporting import export
            export(db,root,'manual status report')
        db.close()


if __name__=='__main__':main()
