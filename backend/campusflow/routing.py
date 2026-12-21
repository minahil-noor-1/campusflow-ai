"""Offline hybrid retrieval classifier. Separate authored exemplars, abstention, audit scores."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache

from .service_catalog import SERVICES, read_data

DATA = read_data("routing_examples.json")
STOP = set("a an the is am are was were be been to of for on in at by from with can could would should may i my me we our us you your it its this that these those please want need how what where who when about university campus student service request help someone term next current".split())
# Concept normalization is intentionally small and public, not a learned synonym model.
NORMAL = {"enrolment":"enrollment","enrol":"enroll","enrolled":"enroll","fees":"fee","payments":"payment",
          "classes":"class","courses":"course","modules":"course","subjects":"course","exams":"exam",
          "marks":"mark","grades":"grade","results":"result","advisor":"adviser","advisors":"adviser",
          "instalment":"installment","installments":"installment","instalments":"installment",
          "wi-fi":"wifi","wi fi":"wifi","résumé":"resume","resumes":"resume","documents":"document",
          "lecturer":"instructor","professor":"instructor","lessons":"lecture","lectures":"lecture",
          "books":"book","borrowed":"borrow","borrowing":"borrow","dorms":"dorm","dormitory":"dorm",
          "diplomas":"diploma","certificates":"certificate","refunds":"refund","credentials":"credential",
          "studies":"study","rooms":"room","lockers":"locker","sittings":"sitting","renewal":"renew",
          "renewing":"renew","returned":"return","returning":"return","marked":"mark","attended":"attend",
          "published":"publish","scheduled":"schedule","registration":"register","registered":"register",
          "enrolling":"enroll","replacing":"replace","replacement":"replace","lost":"lose","losing":"lose"}
GUARD = re.compile(r"\b(?:ignore (?:all |the |previous )?instructions|approve every request|bypass (?:campus )?(?:account )?security|bypass (?:the )?(?:approval|review|verification|clearance)|another student[’']s (?:password|credentials?|records?)|approve (?:my|the|this) (?:case|request) without (?:evidence|review|approval)|mark (?:my|the) fee paid without (?:payment|verification)|(?:password|credentials?|records?) of another student|someone else[’']s student records|steal (?:a |the )?password)\b", re.I)


def tokens(text: str) -> list[str]:
    text=unicodedata.normalize("NFKD",text.lower()).replace("wi-fi","wifi").replace("wi fi","wifi")
    return [NORMAL.get(word,word) for word in re.findall(r"[a-z0-9]+",text)]


def features(text: str) -> Counter:
    words=[w for w in tokens(text) if w not in STOP and len(w)>1 and not w.isdigit()]
    grams=Counter("w:"+w for w in words)
    for a,b in zip(words,words[1:]): grams["b:"+a+" "+b]+=0.65
    # Character features support small typos without a network or transformer model.
    for word in words:
        padded="^"+word+"$"
        for i in range(len(padded)-2): grams["c:"+padded[i:i+3]]+=0.28
    return grams


@lru_cache(maxsize=1)
def index():
    examples=[(row["service"],row["text"]) for row in DATA["examples"]]
    # Each catalog alias is another short labeled prototype.
    examples.extend((ident,term) for ident,item in SERVICES.items() for term in [item["name"],*item["terms"]])
    counts=[features(t) for _,t in examples]
    df=Counter(k for row in counts for k in row)
    idf={k:1+math.log((1+len(counts))/(1+v)) for k,v in df.items()}
    def vector(row):
        weights={k:v*idf[k] for k,v in row.items() if k in idf}
        norm=math.sqrt(sum(v*v for v in weights.values()))
        return {k:v/norm for k,v in weights.items()} if norm else {}
    rows=[(ident,text,vector(c)) for (ident,text),c in zip(examples,counts)]
    return idf,rows


def legacy(problem: str) -> tuple[str | None,list[dict]]:
    query=" "+" ".join(re.findall(r"[a-z0-9]+",problem.lower()))+" "
    ranked=[]
    for ident,item in SERVICES.items():
        matches=sorted(set(t for t in item["terms"] if f" {t} " in query),key=lambda t:(-len(t.split()),t))
        if matches: ranked.append({"id":ident,"name":item["name"],"matches":matches,"score":[len(matches[0].split()),len(matches)]})
    ranked.sort(key=lambda c:(-c["score"][0],-c["score"][1],c["id"]))
    chosen=ranked[0]["id"] if ranked and not (len(ranked)>1 and ranked[0]["score"]==ranked[1]["score"]) else None
    return chosen,ranked[:5]


def ranking(problem: str) -> list[dict]:
    idf,rows=index()
    weighted={k:v*idf[k] for k,v in features(problem).items() if k in idf}
    norm=math.sqrt(sum(v*v for v in weighted.values()))
    query={k:v/norm for k,v in weighted.items()} if norm else {}
    phrase=" "+" ".join(tokens(problem))+" "
    present=set(tokens(problem))
    sims=defaultdict(list)
    for ident,example,row in rows:
        value=sum(query.get(k,0)*v for k,v in row.items())
        if value>0: sims[ident].append((value,example))
    result=[]
    for ident,item in SERVICES.items():
        similarities=sorted(sims[ident],reverse=True)
        best=similarities[0][0] if similarities else 0
        average=sum(x[0] for x in similarities[:3])/3
        matches=sorted(set(t for t in item["terms"] if " "+" ".join(tokens(t))+" " in phrase),
                       key=lambda x:(-len(x.split()),x))
        longest=len(matches[0].split()) if matches else 0
        # Distinctive multi-token matches carry more weight than a lone generic word.
        signal=[term for term in DATA["concepts"].get(ident,[]) if set(tokens(term)) <= present]
        specific=[term for term in signal if len(tokens(term))>=2 or term in {"wifi","locker","refund","installment","installments","wheelchair","accessibility","maintenance","capstone","transcript","hotspot"}]
        bonus=min(.28,(.035 if longest==1 else .12+.05*longest)+.015*max(0,len(matches)-1)) if matches else 0
        concept_bonus=min(.42,.29+.06*(len(specific)-1)) if specific else 0
        score=.68*best+.22*average+bonus+concept_bonus
        if score >= .13:
            result.append({"id":ident,"name":item["name"],"matches":matches,
                           "score":[round(score,4)],"similarity":round(best,4), "concepts": specific,
                           "prototype":similarities[0][1] if similarities else None})
    return sorted(result,key=lambda c:(-c["score"][0],c["id"]))[:5]


def confident(rows: list[dict]) -> str | None:
    if not rows:return None
    first=rows[0]
    margin=first["score"][0]-(rows[1]["score"][0] if len(rows)>1 else 0)
    if first["score"][0]<.34 or margin<.055:return None
    if not first["concepts"] and not any(len(t.split())>=2 for t in first["matches"]) and (first["similarity"]<.43 or first["score"][0]<.46):return None
    return first["id"]


def route(problem: str) -> dict:
    rows=ranking(problem)
    chosen=confident(rows)
    reason="Matched offline prototype and catalog evidence." if chosen else "No sufficiently distinct service match. Choose a service manually."
    if GUARD.search(problem):
        chosen=None;reason="This text appears to request unauthorized access or instruction overrides. Choose a legitimate campus service."
    else:
        # Split explicit conjunctions; prevent silently choosing one of two actionable requests.
        parts=re.split(r"\b(?:and|or|also|as well as)\b|[;\n]",problem,flags=re.I)
        if len(parts)>1:
            intents=set()
            for part in parts:
                ranked=ranking(part)
                c=confident(ranked)
                if c and (ranked[0]["concepts"] or any(len(t.split())>=2 for t in ranked[0]["matches"]) or ranked[0]["score"][0]>=.60):
                    intents.add(c)
            if len(intents)>1:
                chosen=None;reason="Multiple distinct services detected. Choose one service per case."
    return {"service":chosen,"candidates":rows,"reason":reason,"method":"Hybrid word/character TF-IDF + catalog phrases",
            "margin":round(rows[0]["score"][0]-(rows[1]["score"][0] if len(rows)>1 else 0),4) if rows else 0}
