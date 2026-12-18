"""Pure, deterministic paired-run analytics and evidence-based diagnosis."""
from __future__ import annotations

from collections import defaultdict
from statistics import median
from typing import Any


def pct(n, d):
    return round(n * 100 / d, 2) if d else None


def stats(cases):
    total=len(cases)
    passed=sum(c["passed"] for c in cases)
    return {"total":total,"passed":passed,"failed":total-passed,"pass_rate":pct(passed,total),
            "p50_ms":round(median(c["latency_ms"] for c in cases),2) if cases else None}


def summary(run):
    return {k:run[k] for k in ("id","project_id","project_name","suite_id","version","source","created_at","description")} | {
        "stats":stats(run["cases"]), "manifest":run.get("manifest",{}),
    }


def validate_pair(baseline, candidate):
    if baseline["id"] == candidate["id"]:
        raise ValueError("Choose two different runs.")
    if (baseline["project_id"],baseline["suite_id"]) != (candidate["project_id"],candidate["suite_id"]):
        raise ValueError("Runs must belong to the same project and suite.")


def fixture_matches(a,b):
    return (a["input"], a["expected"], a.get("matcher","exact")) == (b["input"], b["expected"], b.get("matcher","exact"))


def paired_cases(baseline,candidate):
    validate_pair(baseline,candidate)
    a={c["case_id"]:c for c in baseline["cases"]}
    b={c["case_id"]:c for c in candidate["cases"]}
    shared=a.keys() & b.keys()
    changed=sorted(k for k in shared if not fixture_matches(a[k],b[k]))
    matched=sorted(shared-set(changed))
    return [(a[k],b[k]) for k in matched], {
        "baseline_only":sorted(a.keys()-b.keys()),
        "candidate_only":sorted(b.keys()-a.keys()),
        "changed_fixtures":changed,
    }


def outcome(a,b):
    if a["passed"] and b["passed"]: return "stable"
    if a["passed"] and not b["passed"]: return "regressed"
    if not a["passed"] and b["passed"]: return "improved"
    return "persistent"


def failure(case):
    return case.get("error") or {
        "category":"ASSERTION_FAILED","component":"evaluation","message":"Recorded evaluation failed without a categorized terminal error."
    }


def compare(baseline,candidate):
    pairs, excluded=paired_cases(baseline,candidate)
    a_stats,b_stats=stats([a for a,b in pairs]),stats([b for a,b in pairs])
    cohorts={k:0 for k in ("stable","regressed","improved","persistent")}
    rows=[]
    patterns=defaultdict(lambda:{"regressed":0,"persistent":0,"case_ids":[],"examples":[]})
    for a,b in pairs:
        status=outcome(a,b)
        cohorts[status]+=1
        err=failure(b) if not b["passed"] else None
        rows.append({"case_id":b["case_id"],"cohort":status,"baseline_passed":a["passed"],"candidate_passed":b["passed"],
                     "baseline_latency_ms":a["latency_ms"],"candidate_latency_ms":b["latency_ms"],"error":err})
        if err:
            key=(err["category"],err["component"])
            p=patterns[key]
            p[status]+=1
            p["case_ids"].append(b["case_id"])
            if len(p["examples"])<3 and err["message"] not in p["examples"]:
                p["examples"].append(err["message"])
    groups=[{"category":cat,"component":comp,"affected":p["regressed"]+p["persistent"],**p} for (cat,comp),p in patterns.items()]
    groups.sort(key=lambda x:(-x["regressed"],-x["affected"],x["category"],x["component"]))
    am,bm=baseline.get("manifest",{}),candidate.get("manifest",{})
    changes=[{"component":key,"before":am.get(key),"after":bm.get(key),"kind":"added" if key not in am else "removed" if key not in bm else "modified"}
             for key in sorted(am.keys()|bm.keys()) if am.get(key)!=bm.get(key)]
    suspects=[]
    total=cohorts["regressed"]
    for change in changes:
        component=change["component"]
        # Direct evidence = a terminal error or a failure event explicitly naming the changed component.
        evidence_ids=[]
        for a,b in pairs:
            if outcome(a,b)!="regressed": continue
            if failure(b)["component"]==component or any(e["component"]==component and e["status"]=="failure" for e in b.get("events",[])):
                evidence_ids.append(b["case_id"])
        if evidence_ids:
            suspects.append({"component":component,"evidence_count":len(evidence_ids),"coverage_pct":pct(len(evidence_ids),total),
                             "case_ids":evidence_ids,"observed":f"{len(evidence_ids)} newly regressed cases name this changed component in a failure.",
                             "hypothesis":"Inspect the component diff and replay the affected cases to test the relationship."})
    suspects.sort(key=lambda s:(-s["evidence_count"],s["component"]))
    return {
        "baseline":summary(baseline),"candidate":summary(candidate),"matched_count":len(pairs),"excluded":excluded,
        "baseline_matched":a_stats,"candidate_matched":b_stats,"cohorts":cohorts,
        "pass_rate_delta_pp":round(b_stats["pass_rate"]-a_stats["pass_rate"],2) if pairs else None,
        "p50_delta_ms":round(b_stats["p50_ms"]-a_stats["p50_ms"],2) if pairs else None,
        "patterns":groups,"cases":rows,"changes":changes,"suspects":suspects,
        "diagnosis_note":"Coverage counts direct recorded evidence only; rankings are hypotheses, not causal probabilities.",
    }


def verify_patch(baseline,candidate,patch,scope):
    """Check matched cases against a patch; only the requested cases count toward verification."""
    if (patch["project_id"],patch["suite_id"]) != (candidate["project_id"],candidate["suite_id"]):
        raise ValueError("Patch must belong to the same project and suite.")
    if patch["id"] in {baseline["id"],candidate["id"]}:
        raise ValueError("Choose a separate patch run.")
    pairs,excluded=paired_cases(baseline,candidate)
    if not pairs:
        raise ValueError("No comparable cases to verify.")
    regressions={b["case_id"] for a,b in pairs if outcome(a,b)=="regressed"}
    if scope=="regressions" and not regressions:
        raise ValueError("The comparison has no newly regressed cases to replay.")
    selected=[(a,b) for a,b in pairs if scope=="full" or b["case_id"] in regressions]
    patch_cases={c["case_id"]:c for c in patch["cases"]}
    counts={"recovered":0,"still_failing":0,"collateral":0,"persistent":0,"stable":0,"improved":0,"missing":0}
    verified=[]
    processed=[]
    for a,b in selected:
        key=b["case_id"]
        c=patch_cases.get(key)
        status=outcome(a,b)
        if c is None or not fixture_matches(b,c):
            counts["missing"]+=1
            verified.append({"case_id":key,"status":"missing","cohort":status,"patch_passed":None})
            continue
        processed.append(c)
        if status=="regressed":
            result="recovered" if c["passed"] else "still_failing"
        elif b["passed"]:
            result="stable" if c["passed"] else "collateral"
        else:
            result="improved" if c["passed"] else "persistent"
        counts[result]+=1
        verified.append({"case_id":key,"status":result,"cohort":status,"patch_passed":c["passed"]})
    requested=len(selected)
    tested=len(processed)
    # A targeted replay cannot prove absence of collateral regressions beyond its scope.
    if counts["missing"]:
        result="incomplete"
    elif counts["still_failing"] or counts["collateral"]:
        result="not_resolved"
    elif not regressions:
        result="no_regressions"
    elif scope=="regressions":
        result="targeted_recovery"
    elif any(excluded.values()):
        result="matched_suite_recovery"
    else:
        result="full_suite_recovery"
    return {"scope":scope,"result":result,"requested":requested,"tested":tested,
            "original_regressions":len(regressions),"counts":counts,"patch_stats":stats(processed),
            "patch_version":patch["version"],"patch_run_id":patch["id"],"cases":verified,
            "note":"Targeted replay only checks selected regressions; run the full matched suite to assess collateral failures." if scope=="regressions" else
            "Full replay covers comparable cases only. Missing or modified fixtures are excluded from the original comparison.",
            "excluded":excluded}
