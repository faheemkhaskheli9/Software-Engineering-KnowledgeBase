"""Self-test for kb.py: search quality, abstention and export.

Run:  python test_kb.py [-v]   (stdlib only, also in CI)
search_eval.json holds questions in a user's words with the topics that answer
them; an empty list means out of scope, so search must return no strong match.
Ranking has been tuned on these questions: use the score to catch regressions,
not as a claim about quality. To measure quality, have someone who has not seen
this file write new questions.
"""
import json
import subprocess
import sys
from datetime import date, timedelta

from build_index import ROOT
from kb import STRONG_COVERAGE, records, search

MIN_RECALL_AT_5, MIN_MRR = 0.9, 0.7

if __name__ == "__main__":
    recs = records()
    cases = json.loads((ROOT / "search_eval.json").read_text(encoding="utf-8"))
    topics = {r["topic"] for r in recs}
    reciprocal, abstained, out_of_scope = [], 0, 0
    for case in cases:
        assert set(case["expect"]) <= topics, f"unknown topic in {case}"
        hits = search(case["q"], recs)
        got = [r["topic"] for _, _, r in hits]
        if not case["expect"]:
            out_of_scope += 1
            abstained += all(coverage < STRONG_COVERAGE for _, coverage, _ in hits)
        else:
            reciprocal.append(next((1 / i for i, t in enumerate(got, 1) if t in case["expect"]), 0))
        if "-v" in sys.argv:
            print(f"{case['q']}\n    want {case['expect']}\n    got  {got}")
    recall, mrr = sum(r > 0 for r in reciprocal) / len(reciprocal), sum(reciprocal) / len(reciprocal)
    print(f"kb self-test: {len(cases)} questions, recall@5 {recall:.2f}, MRR {mrr:.2f}, "
          f"no strong match for {abstained}/{out_of_scope} out of scope")
    assert recall >= MIN_RECALL_AT_5 and mrr >= MIN_MRR and abstained == out_of_scope

    assert records() == recs, "export is not deterministic"
    assert len({r["id"] for r in recs}) == len(recs), "record ids are not unique"
    assert all(r["text"] and r["sources"] for r in recs)
    future = records(date.today() + timedelta(days=3650))
    assert all(r["stale"] for r in future), "old records must be reported stale"
    limited = next(r for r in recs if r["applies_to"])
    shown = subprocess.run([sys.executable, str(ROOT / "kb.py"), "read", limited["topic"], limited["anchor"]],
                           capture_output=True, text=True, encoding="utf-8", check=True).stdout.splitlines()[0]
    assert all(a in shown for a in limited["applies_to"]), "read must show the versions a topic is for"
    # A reader that stops early (`kb.py export | head`) must not cause a traceback.
    with subprocess.Popen([sys.executable, str(ROOT / "kb.py"), "export"], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as p:
        p.stdout.readline()
        p.stdout.close()
        assert p.stderr.read() == b"", "kb.py export printed an error when its reader stopped"
    print(f"kb self-test: {len(recs)} records, unique ids, stale records flagged")
