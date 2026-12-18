import hashlib
import json
import re
from pathlib import Path

import numpy as np
import onnxruntime as ort
from psycopg.types.json import Jsonb
from tokenizers import Tokenizer

from privacy import clean, unsafe
from storage import PUBLIC
from storage import connect as db

opts = ort.SessionOptions()
opts.intra_op_num_threads = 1 if PUBLIC else 2
if PUBLIC:
    opts.enable_cpu_mem_arena = False
    opts.enable_mem_pattern = False
model = ort.InferenceSession("model.onnx", opts)
tok = Tokenizer.from_file("tokenizer.json")
tok = tok.compile()


def encode(texts):
    batch = tok.encode_batch(texts)
    width = min(256, max(len(x.ids) for x in batch))
    ids = np.array([(list(x.ids) + [0] * width)[:width] for x in batch], dtype=np.int64)
    mask = (ids != 0).astype(np.int64)
    result = model.run(
        None,
        {
            "input_ids": ids,
            "attention_mask": mask,
            "token_type_ids": np.zeros_like(ids),
        },
    )[0]
    return ((result * mask[:, :, None]).sum(1) / mask.sum(1)[:, None]).tolist()


def documents():
    for f in sorted(Path("policies").glob("*.md")):
        header, *sections = f.read_text().split("\n## ")
        doc = json.loads(header.splitlines()[0])
        for section in sections:
            num, body = section.strip().split("\n", 1)
            meta = {**doc, "section": num, "anchor": f"{f.name}#{num}"}
            key = doc["id"] + "-" + num
            digest = hashlib.sha256(
                (json.dumps(meta) + body + "minilm-v1").encode()
            ).hexdigest()
            yield key, (meta, body, digest)


catalog = dict(documents())


def ingest(c):
    with c.transaction():
        old = dict(c.execute("select id,digest from chunks"))
        changed = [k for k, v in catalog.items() if v[2] != old.get(k)]
        if not changed:
            return
        vectors = encode(
            [catalog[k][0]["title"] + " " + catalog[k][1] for k in changed]
        )
        for k, v in zip(changed, vectors):
            m, b, d = catalog[k]
            c.execute(
                "insert into chunks values(%s,%s,%s,%s,%s::vector) on conflict(id) do update set (meta,body,digest,embedding)=(excluded.meta,excluded.body,excluded.digest,excluded.embedding)",
                (k, Jsonb(m), b, d, str(v)),
            )


def retrieve(q, target, standalone=None):
    # The policy hint can amplify an incorrect model guess. Require independent
    # semantic support from a standalone policy question before using the hint.
    vectors = encode([q, standalone] if standalone else [q])
    with db() as c:
        rows = c.execute(
            "select id,meta,body,digest,1-(embedding <=> %s::vector) as similarity from chunks where id=%s and (1-(embedding <=> %s::vector) >= %s OR to_tsvector('english',body) @@ plainto_tsquery('english',%s)) order by similarity desc limit 1",
            (
                str(vectors[0]),
                target,
                str(vectors[-1]),
                0.30 if standalone else 0.23,
                standalone or q,
            ),
        ).fetchall()
    for k, m, b, d, s in rows:
        if (
            k == target
            and catalog.get(k) == (m, b, d)
            and s >= 0.23
            and not unsafe(b + " " + m["title"])
        ):
            return {
                "id": k,
                "label": clean(m["title"]) + " §" + m["section"],
                "detail": clean(b),
                "version": m["version"],
                "effective": m["effective"],
                "anchor": m["anchor"],
                "cap": m.get("cap") if m.get("rule") == m["section"] else None,
            }
    return None


def calculate(balance, policy):
    left = balance["granted"] - balance["taken"]
    cap = policy["cap"]
    if (
        not balance["eligible"]
        or balance["year"] != 2026
        or not 0 <= left <= balance["granted"] <= 366
        or policy["id"] != "HR01-4.2"
        or policy["version"] != 1
        or type(cap) != int
        or cap < 0
        or not re.search(rf"up to {cap} unused annual leave days", policy["detail"])
        or "expire on 31 December" not in policy["detail"]
    ):
        raise ValueError()
    carry = min(left, cap)
    return {
        "year": balance["year"],
        "left": left,
        "carry": carry,
        "expire": left - carry,
    }
