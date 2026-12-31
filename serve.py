"""Local-only Riverlab server. Run with .venv/Scripts/python serve.py --open."""
import argparse
import math
import json
import secrets
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from collections import OrderedDict
import traceback
import sys
import webbrowser
from urllib.request import urlopen

from learning import drills, river_review, strategy
from learning.display import frequency
from riverlab import Table
from learning.ranges import charts

ROOT = Path(__file__).resolve().parent
ASSETS = {"/":("index.html","text/html"),"/style.css":("style.css","text/css"),
          "/app.js":("app.js","text/javascript"),"/pots.js":("pots.js","text/javascript"),
          "/pots.json":("pots.json","application/json"),
          "/checkbacks.json":("checkbacks.json","application/json")}
TABLE = Table()
APP_COPY = Path(sys.executable).name if getattr(sys, "frozen", False) else "Source copy"


def practice_estimate(prediction, actions):
    """Only display an estimate when every option matches the exercise."""
    if not isinstance(prediction, dict) or prediction.get("actions") != actions:
        return None
    mix = prediction.get("mix")
    if (not isinstance(mix, list) or len(mix) != len(actions)
            or any(type(p) not in (float, int) or not 0 <= p <= 1 for p in mix)
            or not math.isclose(sum(mix), 1., abs_tol=1e-5)):
        return None
    return mix


def optional_prediction(filename, key):
    """Keep the solver grade available while optional files are missing or incomplete."""
    try:
        bank = json.loads((ROOT / "data/models" / filename).read_text(encoding="utf8"))
    except (OSError, ValueError, RecursionError):
        return None
    return bank.get(key) if isinstance(bank, dict) else None


def fold_estimates(row):
    fields = ("acpc", "trace")
    if not isinstance(row, dict) or not all(
        type(row.get(field)) in (int, float) and 0 <= row[field] <= 1 for field in fields
    ):
        return None
    return {field: row[field] for field in fields}


_CALL_PRICE = re.compile(
    r"(Calling costs ([1-9][0-9]{0,4}) into ([1-9][0-9]{0,4})\. "
    r"Break-even equity without future bets is )[0-9]{1,2}\.[0-9]%\."
)


def _review_price(match):
    call, pot = map(int, match.group(2, 3))
    if call >= pot or call + pot > 40000:
        return match[0]
    points = 100 * call / (call + pot)
    # One chip into 39,999 needs 0.0025%. Keep prices below 20% in their filter band.
    places = 4 if points < .1 or 19.995 <= points < 20 else 2
    return f"{match[1]}{points:.{places}f}%."


def review_frequency(note):
    """Format public review notes without changing the frozen match controller."""
    mix = note.get("mix") or {}
    p = mix.get(note.get("action"))
    reason = _CALL_PRICE.sub(_review_price, note["reason"])
    if p is not None:
        old = f"uses this action {p:.1%} of the time."
        if reason.endswith(old):
            reason = reason[:-len(old)] + f"uses this action {frequency(p)} of the time."
    return note if reason == note["reason"] else dict(note, reason=reason)


def resume_hand(hand_id):
    # Read under the same lock as play. Never resend the user's move.
    if not isinstance(hand_id,str) or not hand_id:
        raise ValueError("Invalid hand identifier")
    with TABLE.lock:
        game = TABLE.matches.get(hand_id)
        if game is None:
            raise ValueError("Hand expired. Deal a new hand.")
        return game.view()


class DealRequests:
    """Remember identifiers only. Concurrent retries must share one deal."""
    def __init__(self):
        self.issued = OrderedDict()
        self.lock = Lock()

    def get(self, body):
        ticket = body["deal"]
        if (not isinstance(ticket,str) or len(ticket)!=32 or
                any(c not in "0123456789abcdef" for c in ticket)):
            raise ValueError("Invalid deal request")
        seat = body.get("seat")
        if "seat" in body and (type(seat) is not int or seat not in (0,1)):
            raise ValueError("Invalid seat")
        with self.lock:
            if ticket in self.issued:
                original, hand_id = self.issued[ticket]
                if seat != original:
                    raise ValueError("The seat changed during a retry")
                return resume_hand(hand_id)
            view = TABLE.play({} if seat is None else {"seat":seat})
            self.issued[ticket] = (seat, view["id"])
            if len(self.issued)>128:
                self.issued.popitem(last=False)
            return view


DEALS = DealRequests()


def api(path, body):
    if not isinstance(body,dict):
        raise ValueError("Expected an object")
    if path == "/api/river-review" and set(body)=={"hole","board"}:
        return river_review.compare(body["hole"], body["board"])
    if path == "/api/play":
        if set(body)=={"resume"}:
            view = resume_hand(body["resume"])
        elif set(body) in ({"deal"},{"deal","seat"}):
            view = DEALS.get(body)
        else:
            view = TABLE.play(body)
        if view.get("review"):
            view = dict(view, review=[review_frequency(note) for note in view["review"]])
        return view
    if path == "/api/drill" and set(body) == {"related"}:
        return drills.related_drill(body["related"])
    if path == "/api/drill" and set(body) <= {"key"}:
        question = drills.drill(body.get("key"))
        keys, choices = drills.practice_pool({"situation": "", "minimum": ""})
        return dict(question, pool=len(keys), choices=choices)
    if path == "/api/drill" and set(body) in ({"filters","previous"}, {"filters","previous","cursor"}):
        keys, choices = drills.practice_pool(body["filters"])
        if not keys:
            raise ValueError("No matching drills. Choose another filter.")
        cursor = body.get("cursor", dict(seed=secrets.randbits(32), index=0, offset=0))
        key, following = drills.round_pick(keys, body["previous"], cursor)
        return dict(drills.drill(key), pool=len(keys), choices=choices,
                    position=cursor["index"]+1, cursor=following)
    if path == "/api/grade" and set(body) in ({"key","index"}, {"key","index","question"}):
        question = body.get("question")
        if "question" in body and not isinstance(question, dict):
            raise ValueError("Invalid practice question")
        answer = drills.grade(body["key"], body["index"], question=question)
        answer.update(key=body["key"], index=body["index"])
        answer["revisit"] = answer["gap_bb"] > .05 + 1e-10 and answer["mix"][body["index"]] < .05
        key = body["key"]
        prediction = optional_prediction("drill_predictions.json", key)
        if prediction is not None:
            actions = question["actions"] if question is not None else drills.drill(key)["actions"]
            mix = practice_estimate(prediction, actions)
            if mix is not None:
                answer["lm_mix"] = mix
        folds = fold_estimates(optional_prediction("fold_predictions.json", key))
        if folds is not None:
            answer["folds"] = folds
        return answer
    raise ValueError("Invalid request")


class Handler(BaseHTTPRequestHandler):
    def send_bytes(self, data, mime, status=200):
        self.send_response(status)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        self.wfile.write(data)

    def reply(self, data, status=200):
        self.send_bytes(json.dumps(data,allow_nan=False).encode(),"application/json",status)

    def local(self):
        valid = {f"{host}:{self.server.server_port}" for host in ("127.0.0.1","localhost")}
        return self.headers.get("Host") in valid and self.headers.get("Origin") in {None,*("http://"+v for v in valid)}

    def do_GET(self):
        if not self.local():
            return self.reply({"error":"Local requests only"},403)
        path = self.path.split("?")[0]
        if path == "/api/ranges":
            return self.reply(charts())
        if path == "/api/status":
            keys = drills.practice_keys()
            return self.reply(dict(app='Riverlab', trained=strategy.ready(), drills=len(keys), practiceKeys=keys,
                                   relatedChoices=drills.related_choices(), appCopy=APP_COPY))
        if path not in ASSETS:
            return self.reply({"error":"Missing file"},404)
        filename, mime = ASSETS[path]
        self.send_bytes((ROOT/"web"/filename).read_bytes(),mime)

    def do_POST(self):
        if not self.local():
            return self.reply({"error":"Local requests only"},403)
        try:
            length = int(self.headers.get("Content-Length",0))
            if not 1 <= length <= 2048 or self.headers.get_content_type()!="application/json":
                raise ValueError("Expected a small JSON request")
            data = json.loads(self.rfile.read(length))
            self.reply(api(self.path,data))
        except ValueError as exc:
            self.reply({"error":str(exc)},400)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            return
        except Exception:
            traceback.print_exc()
            self.reply({"error":"Riverlab could not finish that step. Nothing changed. Try again."},500)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8741)
    parser.add_argument("--open",action="store_true")
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--test-session",action="store_true",help="Stop this temporary test server on input EOF")
    args = parser.parse_args()
    if args.test_session and (args.port != 0 or not args.no_browser):
        parser.error("--test-session requires --port 0 --no-browser")
    strategy.BACKUP_ON_DAMAGE = True  # A player can finish the hand. Research code stops instead.
    launch = not args.no_browser and (args.open or getattr(sys,"frozen",False))
    if launch:
        url = f"http://127.0.0.1:{args.port}/"
        try:
            with urlopen(url+"api/status", timeout=2) as response:
                active = json.load(response)
                if active.get("app") == "Riverlab":
                    if active.get("appCopy") != APP_COPY:
                        print("Riverlab is already running from another copy. Finish your hand before switching.", flush=True)
                    webbrowser.open(url)
                    return
        except (OSError, ValueError):
            pass
    with ThreadingHTTPServer(("127.0.0.1",args.port),Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print("Riverlab",url,flush=True)
        if launch:
            webbrowser.open(url)
        if args.test_session:
            def wait_for_parent():
                try:
                    sys.stdin.read()
                finally:
                    server.shutdown()
            Thread(target=wait_for_parent, daemon=True).start()
        server.serve_forever()


if __name__ == "__main__":
    main()
