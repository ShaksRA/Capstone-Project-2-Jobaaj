"""10-case test set for the AI feature. Writes ai_test_set.csv.

The EXPECTED column was written by hand before the stand-in was run on these inputs.
The stand-in is a keyword classifier, so some hard cases are expected to be wrong.
"""
import csv
from pathlib import Path

import ai

CASES = [  # (input, expected category)
    ("Needs a receipt.", "receipt"),
    ("Asked about opening hours.", "opening_hours"),
    ("Wants a price list.", "price_list"),
    ("Complained about waiting time.", "complaint"),
    ("Asked to move the appointment.", "reschedule"),
    ("Wants to cancel next week.", "cancel"),
    ("Can you send the invoice for last month's lessons?", "receipt"),
    ("What time do you close on Saturdays?", "opening_hours"),
    ("Please push my 4pm lesson to Friday.", "reschedule"),
    ("Unhappy about how long the queue took.", "complaint"),
]

rows = []
for i, (text, expected) in enumerate(CASES, 1):
    out = ai.assist(text)
    rows.append({"id": i, "input": text, "expected_answer": expected,
                 "actual_answer": out["category"],
                 "match": "yes" if out["category"] == expected else "NO",
                 "actual_draft_reply": out["draft_reply"], "source": out["source"]})

path = Path(__file__).parent / "ai_test_set.csv"
with path.open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
hit = sum(r["match"] == "yes" for r in rows)
print(f"{hit}/10 correct (source: {rows[0]['source']})")
for r in rows:
    print(r["id"], r["match"], "|", r["input"], "|", r["expected_answer"], "->", r["actual_answer"])
