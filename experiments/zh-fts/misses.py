import json
R = json.load(open("results.json"))
for m, rows in R.items():
    miss = ["%s->%s" % (r["q"], r["got"]) for r in rows if not set(r["rel"]) & set(r["got"] or [])]
    print(m, "|", "; ".join(miss))
