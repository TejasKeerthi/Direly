"""Execute a fixed suite against an HTTP agent and optionally upload the results."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlparse

from pydantic import Field
from .models import CaseResult, Failure, RunUpload, StrictModel, Slug, Text, TraceEvent, redact


class Fixture(StrictModel):
    case_id: Slug
    input: Text
    expected: Text
    matcher: Literal["exact", "contains"] = "exact"
    tags: list[Slug] = Field(default_factory=list, max_length=12)


class Suite(StrictModel):
    suite_id: Slug
    cases: list[Fixture] = Field(min_length=1, max_length=500)


class NoRedirect(HTTPRedirectHandler):
    """Do not forward credentials or alter POST semantics on redirects."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def post(url, payload, timeout, headers=None):
    if urlparse(url).scheme not in {"http", "https"}:
        raise ValueError("Only HTTP(S) endpoints are supported.")
    req = Request(url, data=json.dumps(payload).encode(), headers={
        "Content-Type": "application/json", "Accept": "application/json", **(headers or {})
    }, method="POST")
    with build_opener(NoRedirect()).open(req, timeout=timeout) as response:
        raw=response.read(2_000_001)
        if len(raw)>2_000_000:
            raise ValueError("Response exceeds 2 MB")
        return json.loads(raw)


def execute(suite, url, version, timeout=30, token=""):
    if len({c.case_id for c in suite.cases}) != len(suite.cases):
        raise ValueError("Duplicate case IDs in suite")
    for fixture in suite.cases:
        started=time.perf_counter()
        err=None
        events=[]
        output=""
        try:
            result=post(url, {"input": fixture.input, "case_id": fixture.case_id, "version": version},
                        timeout, {"Authorization": f"Bearer {token}"} if token else {})
            if not isinstance(result, dict) or "output" not in result:
                raise ValueError("Agent must return a JSON object with an output field")
            raw=result["output"]
            output=raw if isinstance(raw,str) else json.dumps(raw, sort_keys=True, ensure_ascii=False)
            if len(output)>10000:
                raise ValueError("Output exceeds 10,000 characters")
            events=[TraceEvent.model_validate(x) for x in result.get("events",[])]
            if len(events)>60 or any(a.timestamp_ms>b.timestamp_ms for a,b in zip(events,events[1:])):
                raise ValueError("Trace exceeds limit or is out of order")
            err=Failure.model_validate(result["error"]) if result.get("error") else None
            passed=err is None and (output==fixture.expected if fixture.matcher=="exact" else fixture.expected in output)
            if not passed and err is None:
                err=Failure(category="ASSERTION_FAILED",component="evaluation",message=f"{fixture.matcher} assertion did not match expected output.")
        except (HTTPError, URLError, TimeoutError, OSError, ValueError, TypeError) as exc:
            passed=False
            # Never log URL credentials, headers, or response bodies.
            err=Failure(category="AGENT_REQUEST_FAILED",component="agent",message=f"Request failed: {type(exc).__name__}")
            events=[]
            output=""
        elapsed=round((time.perf_counter()-started)*1000,2)
        if not events:
            events=[TraceEvent(timestamp_ms=elapsed,type="evaluation",component=err.component if err else "agent",
                               message=err.message if err else "Output matched expectation",status="failure" if err else "success")]
        yield CaseResult(case_id=fixture.case_id,input=fixture.input,expected=fixture.expected,matcher=fixture.matcher,output=output,
                         passed=passed,latency_ms=elapsed,error=err,events=events,tags=fixture.tags)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--suite",required=True,type=Path)
    p.add_argument("--agent-url",required=True)
    p.add_argument("--project-id",required=True)
    p.add_argument("--project-name",required=True)
    p.add_argument("--version",required=True)
    p.add_argument("--manifest",type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--direly-url",help="Optionally upload to a running Direly instance")
    p.add_argument("--timeout",type=float,default=30)
    a=p.parse_args()
    try:
        if not 0<a.timeout<=600:
            raise ValueError("Timeout must be between 0 and 600 seconds")
        suite=Suite.model_validate_json(a.suite.read_text())
        manifest=json.loads(a.manifest.read_text()) if a.manifest else {}
        run=RunUpload(project_id=a.project_id,project_name=a.project_name,suite_id=suite.suite_id,
                      version=a.version,manifest=manifest,
                      cases=list(execute(suite,a.agent_url,a.version,a.timeout,os.getenv("DIRELY_AGENT_TOKEN",""))))
        payload=redact(run.model_dump(mode="json"))
        a.output.parent.mkdir(parents=True,exist_ok=True)
        a.output.write_text(json.dumps(payload,indent=2,ensure_ascii=False)+"\n")
        print(f"{sum(c.passed for c in run.cases)}/{len(run.cases)} passed. Saved {a.output}")
        if a.direly_url:
            key=os.getenv("DIRELY_API_KEY","")
            reply=post(a.direly_url.rstrip("/")+"/api/runs",payload,a.timeout,{"X-API-Key":key} if key else {})
            print(f"Uploaded run {reply['id']}")
    except (ValueError,OSError,URLError,KeyError) as exc:
        print(f"Runner failed: {type(exc).__name__}. Check suite, URLs, credentials and file paths.",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
