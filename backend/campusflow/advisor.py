"""Multi-objective, paired counterfactual simulation with held-out confirmation."""
from __future__ import annotations
from dataclasses import replace,asdict
from statistics import mean
import random
from .experiments import measure, STRATEGIES
from .simulation import RunConfig
from .qlearning import load_policy

WEIGHTS={
    "balanced": {"on_time":.45,"completion":.25,"wait":.20,"walk":.10},
    "deadline": {"on_time":.70,"completion":.20,"wait":.08,"walk":.02},
    "congestion": {"on_time":.25,"completion":.20,"wait":.45,"walk":.10},
    "walking": {"on_time":.25,"completion":.25,"wait":.10,"walk":.40},
}

def scenarios(base, samples, offset, mixed):
    rng=random.Random(base.seed+offset)
    result=[]
    for i in range(samples):
        # Separate seed bands; never use shipped Q-learning training seeds.
        seed=430000+((base.seed*11+i+offset)%90000)
        incident=rng.choice(("none","finance_closure","library_closure","registrar_closure")) if mixed else base.incident
        # First sample remains nominal on each split; rest use the same
        # perturbations for all strategies, never reroll per strategy.
        result.append(replace(base,seed=seed,students=base.students if i==0 else max(4,min(36,base.students+rng.choice([-4,-2,2,4]))),
            service_scale=base.service_scale if i==0 else round(max(.5,min(2.,base.service_scale*rng.uniform(.8,1.25))),3),
            pace_scale=base.pace_scale if i==0 else round(max(.5,min(2.,base.pace_scale*rng.uniform(.85,1.15))),3),
            incident=base.incident if i==0 else incident,temporary_counter=False))
    return result

def sample_score(run,weights):
    # Normalize penalties against documented fixed reference scales. Failed
    # completions remain penalized even when no students reach long queues.
    n=run["students"]
    return 100*(weights["on_time"]*run["on_time"]/n+weights["completion"]*run["completed"]/n+
                run["completed"]/n*(weights["wait"]*(1-min(run["mean_wait"]/60,1))+weights["walk"]*(1-min(run["mean_walk"]/1500,1))))

def aggregate(runs,weights,risk):
    scored=[sample_score(r,weights) for r in runs]
    avg=mean(scored);worst=min(scored)
    return {"mean_utility":round(avg,3),"worst_utility":round(worst,3),"utility":round((1-risk)*avg+risk*worst,3),
            "on_time_pct":round(mean(100*r["on_time"]/r["students"] for r in runs),2),
            "completion_pct":round(mean(100*r["completed"]/r["students"] for r in runs),2),
            "mean_wait":round(mean(r["mean_wait"] for r in runs),3),
            "mean_walk":round(mean(r["mean_walk"] for r in runs),3),
            "worst_on_time_pct":round(min(100*r["on_time"]/r["students"] for r in runs),2),
            "verified":all(r["verified"] for r in runs),
            "scores":[round(s,3) for s in scored]}

def frontier(rows):
    def metric(r):return (r["on_time_pct"],r["completion_pct"],-r["mean_wait"],-r["mean_walk"])
    out=[]
    for candidate in rows:
        x=metric(candidate)
        if not any(all(a>=b for a,b in zip(metric(other),x)) and any(a>b for a,b in zip(metric(other),x)) for other in rows if other is not candidate):
            out.append(candidate["strategy"])
    return out

def recommend(base: RunConfig, strategies=STRATEGIES, samples=6, objective="balanced", risk=.35, mixed=False):
    weights=WEIGHTS[objective]
    policy=load_policy() if "qlearning" in strategies else None
    selection=scenarios(base,samples,0,mixed)
    holdout=scenarios(base,4,40000,mixed)
    # Guard against any wrap/seed overlap. Seed bands differ by 40k, each <12 samples.
    assert not ({c.seed for c in selection}&{c.seed for c in holdout})
    def evaluate(configs):
        return [{**measure(replace(config,strategy=strategy),policy), "sample":i,
                 "incident":config.incident,"service_scale":config.service_scale,"pace_scale":config.pace_scale}
                for i,config in enumerate(configs) for strategy in strategies]
    train=evaluate(selection)
    ranking=[{"strategy":s,**aggregate([r for r in train if r["strategy"]==s],weights,risk)} for s in strategies]
    ranking.sort(key=lambda r:(not r["verified"],-r["utility"],r["strategy"]))
    winner=next((r["strategy"] for r in ranking if r["verified"]),None)
    # Holdout never influences the recommendation. Evaluate winner + Adaptive
    # if selected; otherwise compare the highest-ranked competing strategy.
    baseline="adaptive" if "adaptive" in strategies and winner!="adaptive" else next((r["strategy"] for r in ranking if r["strategy"]!=winner),None)
    hold_strategies=tuple(s for s in (winner,baseline) if s)
    confirm=[{**measure(replace(c,strategy=s),policy),"sample":i,"incident":c.incident,"service_scale":c.service_scale,"pace_scale":c.pace_scale}
             for i,c in enumerate(holdout) for s in hold_strategies]
    confirmed=[{"strategy":s,**aggregate([r for r in confirm if r["strategy"]==s],weights,risk)} for s in hold_strategies]
    return {"scenario":asdict(base),"objective":objective,"weights":weights,"risk":risk,"mixed":mixed,
            "winner":winner,"ranking":ranking,"pareto":frontier([r for r in ranking if r["verified"]]),
            "samples":[asdict(c) for c in selection],"holdout_samples":[asdict(c) for c in holdout],
            "runs":train,"holdout_runs":confirm,"holdout":confirmed,"policy_id":policy["id"] if policy else None,
            "training_overlap":any(r["training_seed_overlap"] for r in train+confirm),
            "recommendation":asdict(replace(base,strategy=winner,temporary_counter=False)) if winner else None,
            "verification":{"passed":sum(r["verified"] for r in train+confirm),"total":len(train+confirm)},
            "note":"Utilities use stated weights, a 60-minute wait scale and 1500-unit walk scale; comfort benefits are multiplied by completion rate. Risk blends mean and worst sampled utility. Equal-weight scenario samples are stress tests, not estimated campus probabilities. Holdout is confirmatory, not used to select the winner."}
