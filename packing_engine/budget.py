"""Transactional queue and conservative aggregate CPU ledger (SQLite/WAL).

A reservation is debited before a process starts. Missing final measurements are
charged in full, never refunded from a heartbeat. This deliberately overcounts
crashes to keep the campaign below its budget even after controller failure.
"""
import contextlib
import hashlib
import json
import sqlite3
import time
import uuid
from pathlib import Path


def connect(path):
    db = sqlite3.connect(path, timeout=60, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    db.execute("PRAGMA busy_timeout=60000")
    return db


@contextlib.contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def initialize(path, search_limit=189*3600, certification_limit=10*3600,
               admin_limit=3600):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = connect(path)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS pools(
      name TEXT PRIMARY KEY, limit_cpu REAL NOT NULL, charged REAL NOT NULL DEFAULT 0,
      reserved REAL NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS instances(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS jobs(
      id TEXT PRIMARY KEY, instance_id TEXT NOT NULL, round INTEGER NOT NULL,
      seed INTEGER NOT NULL, allocation REAL NOT NULL, pool TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'queued', kind TEXT NOT NULL DEFAULT 'search',
      retries INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, instance_payload TEXT);
    CREATE TABLE IF NOT EXISTS attempts(
      id TEXT PRIMARY KEY, job_id TEXT NOT NULL, status TEXT NOT NULL,
      reservation REAL NOT NULL, measured_cpu REAL NOT NULL DEFAULT 0,
      charged_cpu REAL NOT NULL DEFAULT 0, started REAL NOT NULL,
      heartbeat REAL NOT NULL, pid INTEGER, process_created REAL,
      finished REAL, result TEXT, error TEXT);
    CREATE TABLE IF NOT EXISTS events(time REAL, type TEXT, payload TEXT);
    CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status,round);
    """)
    # A legacy migration may have stopped after adding the column. Backfill on
    # every initialization, before any enqueue can replace canonical metadata.
    with transaction(db):
        if 'instance_payload' not in {r[1] for r in db.execute('PRAGMA table_info(jobs)')}:
            db.execute('ALTER TABLE jobs ADD COLUMN instance_payload TEXT')
        db.execute('UPDATE jobs SET instance_payload=(SELECT payload FROM instances WHERE instances.id=jobs.instance_id) WHERE instance_payload IS NULL')
    for name, limit in [('search',search_limit),('certification',certification_limit),('admin',admin_limit)]:
        db.execute("INSERT OR IGNORE INTO pools(name,limit_cpu) VALUES (?,?)",(name,limit))
    return db


def enqueue(db, instance, round_number, allocation, replica=0, kind='search', pool='search'):
    return enqueue_many(db,[{'instance':instance,'round_number':round_number,'allocation':allocation,
                             'replica':replica,'kind':kind,'pool':pool}])[0]


def enqueue_many(db, specifications):
    """Commit a complete round plan atomically; interruptions cannot drop its tail."""
    import math
    prepared=[]
    for spec in specifications:
        instance=spec['instance'];round_number=spec['round_number'];allocation=spec['allocation']
        replica=spec.get('replica',0);kind=spec.get('kind','search');pool=spec.get('pool','search')
        if not math.isfinite(allocation) or allocation < 5:
            raise ValueError('CPU allocation must be finite and at least 5 seconds')
        key = f"{instance['id']}:{round_number}:{replica}:{kind}"
        ident = hashlib.sha256(key.encode()).hexdigest()[:24]
        seed = int(hashlib.sha256((key+':seed').encode()).hexdigest()[:8],16)
        payload=json.dumps(instance)
        prepared.append((ident,instance['id'],round_number,seed,allocation,pool,kind,time.time(),payload))
    with transaction(db):
        for row in prepared:
            db.execute("INSERT OR REPLACE INTO instances VALUES (?,?)",(row[1],row[-1]))
            db.execute("INSERT OR IGNORE INTO jobs(id,instance_id,round,seed,allocation,pool,kind,created,instance_payload) VALUES(?,?,?,?,?,?,?,?,?)",row)
    return [row[0] for row in prepared]


def claim(db):
    with transaction(db):
        row = db.execute("""SELECT j.*,coalesce(j.instance_payload,i.payload) AS payload FROM jobs j JOIN instances i ON i.id=j.instance_id
          JOIN pools p ON p.name=j.pool WHERE j.status='queued'
          AND p.charged+p.reserved+j.allocation<=p.limit_cpu ORDER BY j.round,j.created LIMIT 1""").fetchone()
        if row is None:
            return None
        aid = uuid.uuid4().hex
        now = time.time()
        db.execute("UPDATE pools SET reserved=reserved+? WHERE name=?",(row['allocation'],row['pool']))
        db.execute("UPDATE jobs SET status='running' WHERE id=?",(row['id'],))
        db.execute("INSERT INTO attempts(id,job_id,status,reservation,started,heartbeat) VALUES(?,?,'running',?,?,?)",
                   (aid,row['id'],row['allocation'],now,now))
        result = dict(row)
        result['attempt_id'] = aid
        result['instance'] = json.loads(row['payload'])
        return result


def heartbeat(db, aid, cpu, pid=None, process_created=None):
    db.execute("UPDATE attempts SET measured_cpu=max(measured_cpu,?),heartbeat=?,pid=coalesce(?,pid),process_created=coalesce(?,process_created) WHERE id=? AND status='running'",
               (cpu,time.time(),pid,process_created,aid))


def settle(db, aid, measured, result=None, error=None, crashed=False, retry=False, stopped=False):
    with transaction(db):
        a = db.execute("SELECT a.*,j.pool,j.retries FROM attempts a JOIN jobs j ON j.id=a.job_id WHERE a.id=?",(aid,)).fetchone()
        if a is None or a['status'] != 'running':
            return
        measured = max(float(measured),a['measured_cpu'])
        # Every attempt pays its whole hard-capped reservation. This is a proved
        # upper bound even when final shutdown CPU cannot be sampled per process.
        # Actual reaped aggregate worker CPU is recorded separately by controller.
        charge = a['reservation']
        if measured > a['reservation']:
            raise RuntimeError('CPU reservation exceeded; refusing to hide accounting error')
        status = 'failed' if error else 'completed'
        db.execute("UPDATE pools SET reserved=reserved-?,charged=charged+? WHERE name=?",(a['reservation'],charge,a['pool']))
        db.execute("UPDATE attempts SET status=?,measured_cpu=?,charged_cpu=?,finished=?,result=?,error=? WHERE id=?",
                   (status,measured,charge,time.time(),json.dumps(result) if result is not None else None,error,aid))
        job_status = 'queued' if stopped or (retry and a['retries'] < 2) else status
        db.execute("UPDATE jobs SET status=?,retries=retries+? WHERE id=?",(job_status,int(job_status=='queued' and not stopped),a['job_id']))


def status(db):
    return {'pools':[dict(r) for r in db.execute('SELECT * FROM pools')],
            'jobs':{r['status']:r['n'] for r in db.execute('SELECT status,count(*) n FROM jobs GROUP BY status')},
            'attempts':db.execute('SELECT count(*) FROM attempts').fetchone()[0]}
