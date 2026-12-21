"""Offline corpus-trained latent semantic embeddings, SQLite vector store and BM25 fusion.

No remote model or downloads. This is LSA (not a neural embedding model).
SQLite stores float32 vectors; retrieval is exact cosine over this small corpus.
"""
from __future__ import annotations

import json
import math
import hashlib
import sqlite3
import struct
from collections import Counter
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from .case_store import runtime_dir
from .campus import ROOT
from .service_catalog import POLICIES
from .routing import tokens
from .knowledge import STOP_WORDS, REVISION, searchable_text, lexical_search, question_intent

DIMENSIONS = 64
INDEX_VERSION = "lsa-bm25-v1-" + REVISION
IDS = tuple(sorted(POLICIES))


def words(text):
    return [w for w in tokens(text) if w not in STOP_WORDS and len(w) > 1]

def features(text):
    ts = words(text)
    counts = Counter(ts)
    for a,b in zip(ts,ts[1:]):
        counts[a+" "+b] += .55
    return counts

DOC_COUNTS = {ident: Counter(words(searchable_text(POLICIES[ident]))) for ident in IDS}
DOC_DF = Counter(word for c in DOC_COUNTS.values() for word in c)
DOC_LENGTH = {ident: sum(c.values()) for ident,c in DOC_COUNTS.items()}
AVG_LENGTH = sum(DOC_LENGTH.values()) / len(IDS)

def bm25(query, ident):
    count = DOC_COUNTS[ident]
    normalizer = 1.5 * (.25 + .75 * DOC_LENGTH[ident]/AVG_LENGTH)
    return sum(math.log(1 + (len(IDS) - DOC_DF[w] + .5)/(DOC_DF[w]+.5))
               * count[w]*2.5/(count[w]+normalizer) for w in set(query) if count[w])


def _normalized(a):
    import numpy as np
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)


def train_embeddings():
    # NumPy is needed only when an index must actually be trained/rebuilt.
    import numpy as np
    counts = [features(searchable_text(POLICIES[ident])) for ident in IDS]
    df = Counter(w for row in counts for w in row)
    # Rare unigrams are retained for precise lookups; rare bigrams are omitted.
    vocab = sorted(w for w in df if " " not in w or df[w] >= 2)
    positions = {w:i for i,w in enumerate(vocab)}
    idf = np.array([math.log((1+len(IDS))/(1+df[w]))+1 for w in vocab], dtype=np.float32)
    matrix = np.zeros((len(IDS),len(vocab)), dtype=np.float32)
    for i,row in enumerate(counts):
        for word, amount in row.items():
            if word in positions:
                j = positions[word]
                matrix[i,j] = (1+math.log(amount) if amount >= 1 else amount)*idf[j]
    matrix = _normalized(matrix)
    # SVD via the document Gram matrix (small n x n); avoid a giant full SVD.
    values, left = np.linalg.eigh(matrix @ matrix.T)
    inds = np.argsort(values)[::-1]
    inds = [i for i in inds[:DIMENSIONS] if values[i]>1e-6]
    components = (matrix.T @ left[:,inds]) / np.sqrt(values[inds])
    # Anchor each eigenvector's sign for stable presentation/rebuild.
    for j in range(components.shape[1]):
        anchor = np.argmax(np.abs(components[:,j]))
        if components[anchor,j] < 0:
            components[:,j] *= -1
    components = components.astype("<f4")
    vectors = _normalized(matrix @ components).astype("<f4")
    return vocab,idf,components,vectors


def connect(path):
    conn = sqlite3.connect(path, timeout=35)
    conn.execute("PRAGMA busy_timeout=35000")
    return conn


def _decode_floats(blob, count):
    """Read the SQLite little-endian float32 format without a native DLL."""
    if not isinstance(blob, bytes) or len(blob) != count * 4:
        raise ValueError("Invalid vector byte length")
    values = struct.unpack(f"<{count}f", blob)
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Non-finite vector value")
    return values


def _read_model(conn):
    row = conn.execute("SELECT vocabulary,idf,basis,dimension FROM model WHERE version=?", (INDEX_VERSION,)).fetchone()
    saved = conn.execute("SELECT id,embedding FROM vectors ORDER BY id").fetchall()
    if row is None or tuple(r[0] for r in saved) != IDS:
        raise ValueError("Vector catalog revision differs")
    vocab = json.loads(row[0])
    dimension = row[3]
    if (not isinstance(vocab, list) or not vocab or
            not all(isinstance(word, str) for word in vocab) or len(set(vocab)) != len(vocab) or
            not isinstance(dimension, int) or not 1 <= dimension <= DIMENSIONS):
        raise ValueError("Invalid vector model metadata")
    idf = _decode_floats(row[1], len(vocab))
    flat_basis = _decode_floats(row[2], len(vocab) * dimension)
    basis = tuple(flat_basis[i:i+dimension] for i in range(0, len(flat_basis), dimension))
    embeddings = tuple(_decode_floats(r[1], dimension) for r in saved)
    return tuple(vocab), idf, basis, embeddings


@lru_cache(maxsize=4)
def _load(path: str):
    # The shipped public vector database is read-only. If its catalog revision
    # differs or it is damaged, rebuild a private local cache from catalog data.
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    with closing(connect(path)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS model(version TEXT PRIMARY KEY, vocabulary TEXT, idf BLOB, basis BLOB, dimension INTEGER)")
        conn.execute("CREATE TABLE IF NOT EXISTS vectors(id TEXT PRIMARY KEY, embedding BLOB)")
        conn.execute("BEGIN IMMEDIATE")
        try:
            return _read_model(conn)
        except (ValueError, TypeError):
            pass
        vocab,idf,basis,embeddings=train_embeddings()
        conn.execute("DELETE FROM model"); conn.execute("DELETE FROM vectors")
        conn.execute("INSERT INTO model VALUES(?,?,?,?,?)",(INDEX_VERSION,json.dumps(vocab),idf.astype("<f4").tobytes(),basis.tobytes(),basis.shape[1]))
        conn.executemany("INSERT INTO vectors VALUES(?,?)",[(ident,v.tobytes()) for ident,v in zip(IDS,embeddings)])
        return _read_model(conn)


@lru_cache(maxsize=4)
def _bundle():
    path=ROOT/"data"/"policy-vectors.sqlite3"
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as conn:
        return _read_model(conn)


def load_query_index():
    """Standard-library read path for both the MCP and API processes."""
    try:
        return _bundle(), ROOT/"data"/"policy-vectors.sqlite3"
    except (ValueError, TypeError, sqlite3.Error, OSError):
        return _load(str(store_path())), store_path()


def load_index():
    """Preserve the original numerical inspection API (NumPy arrays)."""
    import numpy as np
    (vocab, idf, basis, embeddings), path = load_query_index()
    return (list(vocab), np.asarray(idf, dtype=np.float32),
            np.asarray(basis, dtype=np.float32), np.asarray(embeddings, dtype=np.float32)), path


def _cosines(counts, vocab, idf, basis, embeddings):
    # Project only the nonzero TF-IDF features, then compute exact cosine
    # against the normalized stored vectors. Same model, no BLAS initialization.
    active = [
        ((1 + math.log(count) if count >= 1 else count) * idf[i], basis[i])
        for i, word in enumerate(vocab) if (count := counts[word])
    ]
    dimension = len(basis[0])
    projected = [math.fsum(weight * row[j] for weight, row in active)
                 for j in range(dimension)]
    norm = math.sqrt(math.fsum(value * value for value in projected))
    if norm <= 1e-12:
        return [0.0] * len(embeddings)
    dense = [value / norm for value in projected]
    return [max(-1.0, min(1.0, math.fsum(a*b for a, b in zip(vector, dense))))
            for vector in embeddings]


def store_path():
    return runtime_dir()/"policy-vectors.sqlite3"


def index_info():
    (vocab,_,basis,embeddings),path=load_query_index()
    return {"model":"Corpus-trained latent semantic analysis (LSA)","storage":"SQLite · exact cosine","version":INDEX_VERSION,
            "dimensions":len(basis[0]),"vocabulary":len(vocab),"vectors":len(embeddings),"size_bytes":path.stat().st_size,
            "index_id":hashlib.sha256(INDEX_VERSION.encode()).hexdigest()[:12]}


def hybrid_search(query: str, service: str | None, limit=3, mode="hybrid"):
    (vocab,idf,basis,embeddings),_=load_query_index()
    # Narrow, disclosed query expansion for catalog-specific paraphrases.
    # Scope is already resolved or explicitly chosen; expansions are never
    # applied to unrelated services or used as authorization.
    expansion=[]
    qwords=set(words(query))
    if service=="equipment_loan" and qwords & {"projector","camera","microphone","tripod"}:
        expansion.append("equipment checkout")
    if service=="career_appointment" and qwords & {"careers","career"}:
        expansion.append("career appointment")
    expanded_query=" ".join([query,*expansion])
    counts=features(expanded_query)
    cosine = _cosines(counts, vocab, idf, basis, embeddings)
    topical=set(words(expanded_query))
    baseline=lexical_search(expanded_query,limit=len(IDS),service=service)
    allowed={p["id"] for p in baseline}
    intent=question_intent(query)
    if intent=="submission" and service and not any(p["service"]==service and p["intent"]=="submission" for p in POLICIES.values()):
        intent="deadline"
    eligible=[]
    for i,ident in enumerate(IDS):
        item=POLICIES[ident]
        if service and item["service"]!=service:
            continue
        overlap=topical & DOC_COUNTS[ident].keys()
        rare={w for w in overlap if DOC_DF[w] <= len(IDS)//6}
        # Newly expanded candidates need strong independent lexical support.
        # Vector similarity alone cannot establish factual relevance.
        if ident not in allowed and not (len(rare)>=2 and len(overlap)/max(1,len(topical))>=.5):
            continue
        sparse=bm25(topical,ident)
        if sparse<=0 and not (ident in allowed and item["intent"]==intent):
            continue
        eligible.append({"id":ident,"bm25":sparse,"cosine":float(cosine[i]),"overlap":sorted(overlap),
                         "intent_match":bool(intent and item["intent"]==intent)})
    sparse_rank={x["id"]:i+1 for i,x in enumerate(sorted(eligible,key=lambda x:(-x["bm25"],x["id"])))}
    dense_rank={x["id"]:i+1 for i,x in enumerate(sorted(eligible,key=lambda x:(-x["cosine"],x["id"])))}
    base_rank={x["id"]:i+1 for i,x in enumerate(baseline)}
    for row in eligible:
        ident=row["id"]
        row["bm25_rank"]=sparse_rank[ident];row["vector_rank"]=dense_rank[ident];row["baseline_rank"]=base_rank.get(ident)
        # Weighted reciprocal rank fusion. Preserve explicit metadata intent as
        # a reranking prior; users can inspect each separate signal.
        prior=.045 if row["intent_match"] else 0
        if mode=="bm25":
            score=1/(10+row["bm25_rank"])+prior
        elif mode=="vector":
            score=1/(10+row["vector_rank"])+prior
        else:
            score=.4/(10+row["bm25_rank"])+.35/(10+row["vector_rank"])+.25/(10+base_rank.get(ident, len(eligible)+1))+prior
        row["fusion"]=round(score,6)
        row["cosine"]=round(row["cosine"],4);row["bm25"]=round(row["bm25"],4)
    ranked=sorted(eligible,key=lambda x:(-x["fusion"],x["id"]))[:limit]
    return [{**POLICIES[row["id"]],"score":row["fusion"]} for row in ranked], {
        "index":index_info(),"scope":service,"query_intent":intent,"candidates":len(eligible),
        "ranked":ranked,"method":mode,"expansion":expansion,"evidence_gate":"Catalog scope + lexical evidence; exact cosine cannot admit unsupported passages on its own.",
    }
