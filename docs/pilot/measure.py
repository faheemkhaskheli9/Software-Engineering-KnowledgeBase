"""Rank the pilot questions with plain whole-file search and with `kb.py search`: python docs/pilot/measure.py

Baseline: BM25 over each whole Markdown file, no section, tag or use-case weighting.
"""
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import kb  # noqa: E402


def main():
    questions = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    recs = kb.records()
    paths = sorted({r["path"] for r in recs})
    files = {p: (kb.ROOT / p).read_text(encoding="utf-8") for p in paths}
    docs = [Counter(kb.words(files[p])) for p in paths]

    def baseline(q):
        scores = zip(paths, kb.bm25(docs, set(kb.words(q))))
        return [(p, len(files[p])) for p, (s, _) in sorted(scores, key=lambda x: (-x[1][0], x[0]))[:5] if s > 0]

    def section(q):
        return [(r["path"], len(r["text"])) for _, _, r in kb.search(q, recs)]

    known = [q for q in questions if q["expect"]]
    print(f"{len(known)} answerable questions, top 5 results")
    for name, find in (("whole files", baseline), ("sections", section)):
        first = recall = precision = chars = 0
        for q in known:
            hits = find(q["q"])
            got = [Path(p).stem for p, _ in hits]
            right = set(got) & set(q["expect"])
            first += got[:1] != [] and got[0] in q["expect"]
            recall += len(right) / len(q["expect"])
            precision += len(right) / 5
            chars += sum(n for _, n in hits)
        n = len(known)
        found = sum(bool({Path(p).stem for p, _ in find(q["q"])} & set(q["expect"])) for q in known)
        print(f"{name:12} right first {first}/{n}, any right topic {found}/{n}, recall@5 {recall / n:.2f}, "
              f"precision@5 {precision / n:.2f}, text of the 5 results about {chars / n / 4:.0f} tokens")
    refused = [q for q in questions if not q["expect"]]
    strong = sum(any(c >= kb.STRONG_COVERAGE for _, c, _ in kb.search(q["q"], recs)) for q in refused)
    print(f"{len(refused)} uncovered questions: sections search gave a strong match for {strong}")


if __name__ == "__main__":
    main()
