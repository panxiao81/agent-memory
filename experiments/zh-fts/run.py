import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE / "dataset.json").read_text())
K = 5


def lit(s):
    return "'" + s.replace("'", "''") + "'"


def psql(container, sql, check=True):
    r = subprocess.run(
        ["docker", "exec", "-i", container, "psql", "-U", "postgres", "-At", "-v", "ON_ERROR_STOP=1"],
        input=sql, capture_output=True, text=True, timeout=120,
    )
    if check and r.returncode != 0:
        raise RuntimeError(f"{container}: {r.stderr.strip()}\nSQL: {sql[:300]}")
    return r


def load_table(container):
    rows = ",".join(f"({m['id']},{lit(m['content'])})" for m in DATA["memories"])
    psql(container, f"DROP TABLE IF EXISTS mem; CREATE TABLE mem(id int PRIMARY KEY, content text NOT NULL); INSERT INTO mem VALUES {rows};")


SETUP_A = """
CREATE EXTENSION IF NOT EXISTS pg_bigm;
CREATE EXTENSION IF NOT EXISTS zhparser;
CREATE EXTENSION IF NOT EXISTS pg_jieba;
CREATE EXTENSION IF NOT EXISTS pgroonga;
DROP TEXT SEARCH CONFIGURATION IF EXISTS zhcfg;
CREATE TEXT SEARCH CONFIGURATION zhcfg (PARSER = zhparser);
ALTER TEXT SEARCH CONFIGURATION zhcfg ADD MAPPING FOR a,b,c,d,e,f,g,h,i,j,k,l,m,n,o,p,q,r,s,t,u,v,w,x,y,z WITH simple;
"""

INDEX_A = {
    "simple": "CREATE INDEX ix_simple ON mem USING gin (to_tsvector('simple', content));",
    "zhparser": "CREATE INDEX ix_zhparser ON mem USING gin (to_tsvector('zhcfg', content));",
    "jieba": "CREATE INDEX ix_jieba ON mem USING gin (to_tsvector('jiebacfg', content));",
    "jieba_qry": "CREATE INDEX ix_jieba_qry ON mem USING gin (to_tsvector('jiebaqry', content));",
    "pg_bigm": "CREATE INDEX ix_pg_bigm ON mem USING gin (content gin_bigm_ops);",
    "pgroonga": "CREATE INDEX ix_pgroonga ON mem USING pgroonga (content);",
}


def ts_query(cfg, q):
    return f"""
WITH t AS (SELECT (SELECT string_agg(quote_literal(l), ' | ')
                   FROM unnest(tsvector_to_array(to_tsvector('{cfg}', {lit(q)}))) l) AS s)
SELECT m.id FROM mem m, t
WHERE t.s IS NOT NULL AND to_tsvector('{cfg}', m.content) @@ t.s::tsquery
ORDER BY ts_rank(to_tsvector('{cfg}', m.content), t.s::tsquery) DESC, m.id LIMIT {K};"""


QUERIES_A = {
    "simple": lambda q: ts_query("simple", q),
    "zhparser": lambda q: ts_query("zhcfg", q),
    "jieba": lambda q: ts_query("jiebacfg", q),
    "jieba_qry": lambda q: ts_query("jiebaqry", q),
    "pg_bigm": lambda q: f"SELECT id FROM mem WHERE bigm_similarity(content, {lit(q)}) > 0 ORDER BY bigm_similarity(content, {lit(q)}) DESC, id LIMIT {K};",
    "pgroonga": lambda q: f"SET enable_seqscan = off; SELECT id FROM mem WHERE content &@* {lit(q)} ORDER BY pgroonga_score(tableoid, ctid) DESC, id LIMIT {K};",
}

PARADEDB_INDEX = [
    ("new", "CREATE INDEX ix_bm25 ON mem USING bm25 (id, (content::pdb.jieba)) WITH (key_field='id');",
     lambda q: f"SELECT id FROM mem WHERE content ||| {lit(q)} ORDER BY pdb.score(id) DESC, id LIMIT {K};"),
    ("legacy", """CREATE INDEX ix_bm25 ON mem USING bm25 (id, content) WITH (key_field='id', text_fields='{"content": {"tokenizer": {"type": "jieba"}}}');""",
     lambda q: f"SELECT id FROM mem WHERE content @@@ {lit(q)} ORDER BY paradedb.score(id) DESC, id LIMIT {K};"),
]


def run_method(container, name, make_sql, results):
    for item in DATA["queries"]:
        r = psql(container, make_sql(item["q"]), check=False)
        if r.returncode != 0:
            results[name].append({**item, "got": None, "error": r.stderr.strip().splitlines()[-1]})
            continue
        got = [int(x) for x in r.stdout.split() if x.strip().lstrip("-").isdigit()]
        results[name].append({**item, "got": got})


def score(rows):
    hit = rec = mrr = 0.0
    for row in rows:
        got = row["got"] or []
        rel = set(row["rel"])
        hit += any(g in rel for g in got)
        rec += len(rel & set(got)) / len(rel)
        mrr += next((1 / (i + 1) for i, g in enumerate(got) if g in rel), 0)
    n = len(rows) or 1
    return hit / n, rec / n, mrr / n


def index_size(container, ix):
    r = psql(container, f"SELECT pg_relation_size('{ix}');", check=False)
    return int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip().isdigit() else None


def main(a, b):
    results = defaultdict(list)
    sizes = {}
    psql(a, SETUP_A)
    load_table(a)
    for name, ddl in INDEX_A.items():
        psql(a, ddl)
        sizes[name] = index_size(a, f"ix_{name}")
    for name, make_sql in QUERIES_A.items():
        run_method(a, name, make_sql, results)

    psql(b, "CREATE EXTENSION IF NOT EXISTS pg_search;")
    load_table(b)
    for variant, ddl, make_sql in PARADEDB_INDEX:
        r = psql(b, "DROP INDEX IF EXISTS ix_bm25;" + ddl, check=False)
        if r.returncode == 0:
            run_method(b, "paradedb_jieba", make_sql, results)
            sizes["paradedb_jieba"] = f"({variant} syntax)"
            break
        print(f"paradedb {variant} syntax failed: {r.stderr.strip().splitlines()[-1]}", file=sys.stderr)

    cats = sorted({q["cat"] for q in DATA["queries"]})
    print(f"{'method':<16}{'hit@5':>7}{'rec@5':>7}{'MRR':>7}  " + "  ".join(f"{c}" for c in cats) + "   index_bytes")
    for name, rows in results.items():
        h, r, m = score(rows)
        per = []
        for c in cats:
            ch, _, _ = score([x for x in rows if x["cat"] == c])
            per.append(f"{c}={ch:.2f}")
        errs = sum(1 for x in rows if x["got"] is None)
        print(f"{name:<16}{h:>7.2f}{r:>7.2f}{m:>7.2f}  " + "  ".join(per) + f"   {sizes.get(name)}" + (f"  errors={errs}" if errs else ""))
    (HERE / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
