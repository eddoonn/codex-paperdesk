"""Sequential replay for a Codex-in-chat evaluation. Expose the next candidate only."""
from datetime import datetime, timezone
import json
from market import DATA, STEP, save
from engine import replay, metrics

START = int(datetime(2026, 12, 16, tzinfo=timezone.utc).timestamp())
END = START + 36*3600
DECISIONS = DATA / "pilot_votes.json"


class NeedVote(Exception):
    pass


def reviewed(rows, votes):
    def review(pick):
        key = f"{pick['t']}-{pick['symbol']}"
        if key not in votes:
            raise NeedVote(key, pick)
        decision, note = votes[key]
        if decision not in ("Accept", "Reject") or not note.strip():
            raise ValueError("A reason and decision are required")
        return decision, note
    return replay(rows, START, END, review)


if __name__ == "__main__":
    import sys
    rows = json.loads((DATA/"history.json").read_text())
    votes = json.loads(DECISIONS.read_text()) if DECISIONS.exists() else {}
    while True:
        try:
            result = reviewed(rows, votes)
            print("Review complete", metrics(result))
            break
        except NeedVote as err:
            key, pick = err.args
            if len(sys.argv) == 4:
                _, expected, decision, note = sys.argv
                if key != expected or decision not in ("Accept","Reject") or not note.strip():
                    raise ValueError("Wrong setup or decision")
                votes[key] = [decision, note]
                save(DECISIONS, votes)
                sys.argv = sys.argv[:1]
                continue
            print("Next", key, pick)
            break
