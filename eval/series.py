"""Resumable 100 x 10,000-hand matches. Run one writer for each mode."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import io
from itertools import islice
import json
import math
import os
from pathlib import Path
import random
import sqlite3
from statistics import mean, stdev
import sys
import time

from importlib.metadata import version
import requests

from eval.external_matches import PROFILES, REVISION, players, play
from eval.matches import validation_deals
from eval.slumbot_match import ServiceError, SingleRequest, play_one
from learning.portable import WEIGHTS
from oracle.precompute import sha256, writer_lock

BASE = Path(__file__).resolve().parents[1]
OUTPUT = BASE / "data" / "validation" / "million01"
RUNS = 100
HANDS = 10000
SEED = 18473001
STEP = 8
PERIOD = .5


def fingerprint(mode):
    files = [WEIGHTS, BASE/"riverlab.py", BASE/"oracle/preflop_tree.py",
             BASE/"oracle/clean_data.py", BASE/"eval/series.py",
             BASE/"eval/matches.py", BASE/"eval/external_matches.py", BASE/"eval/slumbot_match.py"]
    for pattern in ("engine/*.py", "learning/portable.py", "learning/strategy.py", "oracle/preflop/*tree.json"):
        files.extend(BASE.glob(pattern))
    return dict(mode=mode, runs=RUNS, hands=HANDS, seed=SEED, revision=REVISION,
                python=sys.version, pokerkit=version("pokerkit"),
                files={str(f.relative_to(BASE)):sha256(f) for f in files})


def database(folder, config):
    db = sqlite3.connect(folder/"results.sqlite", timeout=30)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS setup(id INTEGER PRIMARY KEY CHECK(id=1), data TEXT);
        CREATE TABLE IF NOT EXISTS hands(
            run INTEGER, idx INTEGER, rival TEXT, seat INTEGER CHECK(seat IN (0,1)),
            chips INTEGER CHECK(chips BETWEEN -20000 AND 20000),
            deal TEXT, flop TEXT, actions TEXT, sources TEXT, adjusted TEXT,
            PRIMARY KEY(run,idx,rival)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS issues(stamp TEXT, run INTEGER, idx INTEGER, reason TEXT);
    """)
    encoded = json.dumps(config, sort_keys=True)
    with db:
        db.execute("INSERT OR IGNORE INTO setup VALUES(1,?)", (encoded,))
    if db.execute("SELECT data FROM setup").fetchone()[0] != encoded:
        db.close()
        raise RuntimeError("Series settings or code changed. Refusing to mix versions.")
    return db


def validate(row):
    if (type(row["chips"]) is not int or abs(row["chips"]) > 20000
            or row["seat"] not in (0,1) or not isinstance(row["actions"],str)):
        raise ValueError("Invalid result")


def store_rows(db, run, rows):
    with db:
        db.executemany("INSERT INTO hands VALUES(?,?,?,?,?,?,?,?,?,?)", [
            (run, index, row["opponent"], row["seat"], row["chips"], row.get("deal"),
             row.get("group"), row["actions"], json.dumps(row["sources"]),
             json.dumps(row.get("adjusted", {}))) for index, row in rows])


def local_rows(index, deal, legs):
    if (index % 2 or len(legs)!=6 or
            {(x["opponent"],x["seat"]) for x in legs} != {(k,s) for k in PROFILES for s in (0,1)}):
        raise ValueError("Incomplete duplicate deal")
    for leg in legs:
        validate(leg)
        if leg["deal"] != deal.deal_key:
            raise ValueError("Wrong deal")
    return [(index+x["seat"],x) for x in legs]


def standings(db, rivals):
    results = {}
    for run, rival, n, last, chips, bb_seats, won, tied in db.execute("""
        SELECT run, rival, COUNT(*), MAX(idx), SUM(chips), SUM(seat=0), SUM(chips>0), SUM(chips=0)
        FROM hands GROUP BY run,rival"""):
        if (not 1<=run<=RUNS or rival not in rivals or n!=last+1 or n>HANDS
                or (rival in PROFILES and n!=bb_seats*2)):
            raise ValueError("Damaged checkpoint")
        results[run,rival] = dict(n=n, chips=chips, bb_seats=bb_seats, won=won, tied=tied)
    return results


def resume_point(results, rivals):
    for run in range(1,RUNS+1):
        counts = {results.get((run,k),{}).get("n",0) for k in rivals}
        if len(counts)!=1:
            raise ValueError("Mismatched opponent progress")
        n = counts.pop()
        if n < HANDS:
            if any(r > run for r,k in results):
                raise ValueError("Noncontiguous runs")
            return run, n
    return RUNS+1, 0


def update(results, run, batch):
    for _,row in batch:
        t = results.setdefault((run,row["opponent"]),dict(n=0,chips=0,bb_seats=0,won=0,tied=0))
        t["n"] += 1
        t["chips"] += row["chips"]
        t["bb_seats"] += row["seat"] == 0
        t["won"] += row["chips"] > 0
        t["tied"] += row["chips"] == 0


def publish(path, data):
    temp = path.with_suffix(path.suffix+".tmp")
    temp.write_text(data, encoding="utf8", newline="")
    try:
        temp.replace(path)
    except PermissionError:
        # A spreadsheet viewer can lock a report. The database stays authoritative.
        if not path.exists():
            raise


def report(folder, results, rivals, status, errors, initial, start):
    elapsed = max(.001,time.monotonic()-start)
    total = sum(v["n"] for v in results.values())
    rate = (total-initial)/elapsed
    remaining = RUNS*HANDS*len(rivals)-total
    summary = dict(status=status, pid=os.getpid(), updated=datetime.now().astimezone().isoformat(),
                   errors=errors, hands=total, target=total+remaining, hands_per_second=round(rate,4),
                   eta_hours=round(remaining/rate/3600,2) if rate>0 else None, opponents={})
    table = io.StringIO()
    writer = csv.writer(table)
    writer.writerow(["Run","Opponent","Hands","Big blind seats","Wins","Ties","Losses","Net BB","BB/100","Complete"])
    for rival in rivals:
        rows = []
        for run in range(1,RUNS+1):
            item = results.get((run,rival))
            if item:
                rows.append(item)
                n = item["n"]
                writer.writerow([run,rival,n,item["bb_seats"],item["won"],item["tied"],
                    n-item["won"]-item["tied"],item["chips"]/100,round(item["chips"]/n,5),n==HANDS])
        rates = [t["chips"]/HANDS for t in rows if t["n"]==HANDS]
        chips = sum(t["chips"] for t in rows)
        n = sum(t["n"] for t in rows)
        interval = None
        if len(rates)==RUNS:
            # Two-sided 95% t interval for 100 independent block means.
            span = 1.984217 * stdev(rates)/math.sqrt(RUNS)
            interval = [round(mean(rates)+sign*span,4) for sign in (-1,1)]
        summary["opponents"][rival] = dict(hands=n, complete_runs=len(rates), net_bb=chips/100,
            bb100=round(chips/n,4) if n else None, profitable_runs=sum(x>0 for x in rates), interval95=interval)
    publish(folder/"runs.csv",table.getvalue())
    publish(folder/"status.json",json.dumps(summary,indent=2,allow_nan=False))


class PacedSession(SingleRequest):
    def __init__(self):
        super().__init__(timeout=60)
        self.next_request = 0.

    def _post(self, path, body):
        time.sleep(max(0.,self.next_request-time.monotonic()))
        try:
            return super()._post(path,body)
        finally:
            self.next_request = time.monotonic()+PERIOD


def backoff(error, failures):
    delay = 60*2**(failures-1)
    if isinstance(error, ServiceError):
        if error.status != 429 and not 500 <= error.status <= 599:
            raise error
        value = error.retry_after
        if value:
            try:
                delay = max(delay,int(value))
            except ValueError:
                when = parsedate_to_datetime(value)
                delay = max(delay,math.ceil((when-datetime.now(timezone.utc)).total_seconds()))
    return delay


def online(run, offset, failed):
    session = PacedSession()
    failures = 0
    try:
        for i in range(offset,HANDS):
            while True:
                try:
                    seed = f"slumbot-series-{SEED}-{run}-{i}-{failures}"
                    result = play_one(session,random.Random(seed))
                    row = dict(opponent="Slumbot", actions=result["action"], seat=result["seat"],
                               sources=result["sources"], chips=result["chips"])
                    validate(row)
                    break
                except (requests.RequestException, ServiceError) as exc:
                    failures += 1
                    delay = backoff(exc,failures)
                    failed(run,i,str(exc) if isinstance(exc, ServiceError) else type(exc).__name__,delay)
                    if failures>=5 or isinstance(exc, requests.exceptions.SSLError):
                        raise RuntimeError("Slumbot unavailable. Paused after service errors.") from None
                    # Never resend an uncertain game action. Start a new anonymous
                    # hand only after waiting. No private session data goes to disk.
                    session.s.close()
                    time.sleep(delay)
                    session = PacedSession()
            failures = 0
            yield [(i,row)]
    finally:
        session.s.close()


def local(run, offset, pool):
    pending = iter(islice(validation_deals(SEED+run,HANDS//2),offset//2,None))
    index = offset
    while index < HANDS:
        # Bound the number of pending deals so interruption loses little work.
        deals = list(islice(pending,128))
        if not deals:
            raise ValueError("Missing deals")
        block = []
        for deal, legs in zip(deals,pool.map(play,deals),strict=True):
            block.extend(local_rows(index,deal,legs))
            index += 2
            if len(block)>=STEP*6:
                yield block
                block = []
        if block:
            yield block


def run_series(mode, workers, root=OUTPUT):
    folder = root / mode
    folder.mkdir(parents=True,exist_ok=True)
    rivals = PROFILES if mode=="local" else ("Slumbot",)
    with writer_lock(folder):
        config = fingerprint(mode)
        if mode=="local":
            players()
        db = database(folder,config)
        results = standings(db,rivals)
        first,offset = resume_point(results,rivals)
        initial = sum(t["n"] for t in results.values())
        errors = db.execute("SELECT COUNT(*) FROM issues").fetchone()[0]
        start = time.monotonic()
        last = start - 10
        def progress(state):
            report(folder,results,rivals,state,errors,initial,start)
        def failed(run,index,reason,delay):
            nonlocal errors
            with db:
                db.execute("INSERT INTO issues VALUES(?,?,?,?)",(datetime.now().isoformat(),run,index,reason))
            errors += 1
            progress(f"Waiting {delay}s after {reason}")
        pool = None
        try:
            if (folder/"PAUSE").exists():
                progress("Paused")
                return
            progress("Running")
            if mode=="local":
                pool = ProcessPoolExecutor(max_workers=workers)
            for run in range(first,RUNS+1):
                if fingerprint(mode)!=config:
                    raise RuntimeError("Source or weights changed")
                batches = local(run,offset,pool) if pool else online(run,offset,failed)
                for batch in batches:
                    store_rows(db,run,batch)
                    update(results,run,batch)
                    if time.monotonic()-last >= 10:
                        progress("Running")
                        last = time.monotonic()
                    if (folder/"PAUSE").exists():
                        progress("Paused")
                        return
                if any(results[run,k]["n"]!=HANDS for k in rivals):
                    raise ValueError("Incomplete run")
                progress("Running")
                offset = 0
            if standings(db,rivals)!=results:
                raise ValueError("Reconciliation failed")
            progress("Complete")
        except BaseException as error:
            progress("Stopped: "+type(error).__name__)
            raise
        finally:
            db.close()
            if pool:
                pool.shutdown(cancel_futures=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["local","slumbot"])
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    run_series(args.mode, args.workers)
