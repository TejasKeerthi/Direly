import copy
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.sample import BASELINE, CANDIDATE, PROJECT_ID, execute_suite
from backend.storage import SQLiteStore, MongoStore
from backend.runner import Suite, execute


@pytest.fixture
def factory(tmp_path):
    return lambda: SQLiteStore(str(tmp_path/"test.sqlite3"))


@pytest.fixture
def client(factory):
    with TestClient(create_app(factory,public_demo=False,api_key="")) as c:
        yield c


def sample_compare(c):
    response=c.get("/api/compare",params={"baseline":BASELINE,"candidate":CANDIDATE})
    assert response.status_code==200,response.text
    return response.json()


def test_sample_calculated(client):
    c=sample_compare(client)
    assert c["baseline_matched"]["pass_rate"]==90
    assert c["candidate_matched"]["pass_rate"]==60
    assert c["pass_rate_delta_pp"]==-30
    assert c["cohorts"]=={"stable":36,"regressed":18,"improved":0,"persistent":6}
    assert c["suspects"][0]["component"]=="tools/order_service.json"
    assert c["suspects"][0]["evidence_count"]==18
    assert c["suspects"][0]["coverage_pct"]==100
    assert sum(p["affected"] for p in c["patterns"])==24
    trace=client.get(f"/api/runs/{CANDIDATE}/cases/order-001").json()
    assert trace["passed"] is False
    assert any(e["status"]=="failure" for e in trace["events"])


@pytest.mark.parametrize("scope,requested,passed,result",[
    ("regressions",18,18,"targeted_recovery"),("full",60,54,"full_suite_recovery")
])
def test_sample_replay(client,scope,requested,passed,result):
    response=client.post("/api/replay",json={"baseline_id":BASELINE,"candidate_id":CANDIDATE,"scope":scope})
    assert response.status_code==200,response.text
    r=response.json()
    assert r["requested"]==r["tested"]==requested
    assert r["patch_stats"]["passed"]==passed
    assert r["counts"]["recovered"]==18
    assert r["counts"]["collateral"]==0
    assert r["result"]==result
    assert client.get(f"/api/runs/{r['patch_run_id']}").status_code==200
    assert client.get(f"/api/projects/{PROJECT_ID}/replays").json()[0]["id"]==r["id"]


def upload(client,version,cases=None,headers=None,project="private-agent"):
    payload=execute_suite(version)
    payload.update(project_id=project,project_name="Private Agent")
    if cases is not None:
        payload["cases"]=cases
    response=client.post("/api/runs",json=payload,headers=headers)
    assert response.status_code==201,response.text
    return response.json()["id"]


def test_import_and_verify(client):
    a=upload(client,"v1.4.0")
    b_cases=execute_suite("v1.5.0")["cases"]
    b_cases[0]["input"]="changed fixture"
    b_cases.pop()
    b=upload(client,"v1.5.0",b_cases)
    comp=client.get("/api/compare",params={"baseline":a,"candidate":b}).json()
    assert comp["matched_count"]==58
    assert comp["excluded"]["changed_fixtures"]==["order-001"]
    assert comp["excluded"]["baseline_only"]==["crm-060"]
    assert comp["cohorts"]["regressed"]==17
    assert client.post("/api/replay",json={"baseline_id":a,"candidate_id":b}).status_code==422
    patch_id=upload(client,"v1.5.1")
    r=client.post("/api/replay",json={"baseline_id":a,"candidate_id":b,"patch_id":patch_id,"scope":"full"}).json()
    assert r["result"]=="matched_suite_recovery"
    assert r["counts"]["recovered"]==17
    assert r["tested"]==58


def test_partial_patch(client):
    a=upload(client,"v1.4.0")
    b=upload(client,"v1.5.0")
    p=upload(client,"v1.5.1",execute_suite("v1.5.1")["cases"][:1])
    r=client.post("/api/replay",json={"baseline_id":a,"candidate_id":b,"patch_id":p}).json()
    assert r["result"]=="incomplete"
    assert r["counts"]["missing"]==17
    assert r["tested"]==1


def test_persistence_and_public_protection(factory):
    headers={"X-API-Key":"test-key"}
    with TestClient(create_app(factory,public_demo=True,api_key="test-key")) as c:
        assert c.get("/api/health").json()["can_import"] is False
        payload=execute_suite("v1.4.0")
        payload["project_id"]="private-agent"
        assert c.post("/api/runs",json=payload).status_code==401
        rid=upload(c,"v1.4.0",headers=headers)
        assert c.get(f"/api/runs/{rid}").status_code==404
        assert c.get(f"/api/projects/private-agent/runs").status_code==404
        assert all(p["id"]==PROJECT_ID for p in c.get("/api/projects").json())
        assert c.get(f"/api/runs/{rid}",headers=headers).status_code==200
        r=c.post("/api/replay",json={"baseline_id":BASELINE,"candidate_id":CANDIDATE}).json()
        assert r["persisted"] is False and r["patch_run_id"] is None
        assert c.get(f"/api/projects/{PROJECT_ID}/replays").json()==[]
    with TestClient(create_app(factory,public_demo=True,api_key="test-key")) as c:
        assert c.get(f"/api/runs/{rid}",headers=headers).status_code==200
        assert len(c.get(f"/api/projects/{PROJECT_ID}/runs").json())==2


def test_validation_and_redaction(client):
    payload=execute_suite("v1.4.0")
    payload["project_id"]="private-agent"
    payload["cases"]=[payload["cases"][0],payload["cases"][0]]
    assert client.post("/api/runs",json=payload).status_code==422
    payload["cases"]=payload["cases"][:1]
    payload["manifest"]["api_key"]="SECRET123"
    payload["cases"][0]["events"][0]["data"]={"password":"SECRET123","note":"Bearer abc123456"}
    r=client.post("/api/runs",json=payload)
    assert r.status_code==201
    saved=client.get("/api/runs/"+r.json()["id"]).text
    assert "SECRET123" not in saved and "abc123456" not in saved
    assert client.post("/api/runs",content=b"x"*2_000_001).status_code==413
    assert client.get("/api/compare",params={"baseline":BASELINE,"candidate":BASELINE}).status_code==422
    assert client.get("/api/compare",params={"baseline":BASELINE,"candidate":r.json()["id"]}).status_code==422


def test_no_matched_fixtures(client):
    a_cases=[copy.deepcopy(execute_suite("v1.4.0")["cases"][0])]
    b_cases=copy.deepcopy(a_cases)
    b_cases[0]["matcher"]="contains"
    a=upload(client,"v1.4.0",a_cases)
    b=upload(client,"v1.5.0",b_cases)
    comp=client.get("/api/compare",params={"baseline":a,"candidate":b}).json()
    assert comp["matched_count"]==0
    assert comp["pass_rate_delta_pp"] is None
    assert client.post("/api/replay",json={"baseline_id":a,"candidate_id":b}).status_code==422


def test_mongodb_adapter():
    import mongomock
    with patch("pymongo.MongoClient",mongomock.MongoClient):
        db=MongoStore("mongodb://localhost","direly_test")
        with TestClient(create_app(lambda:db,public_demo=False,api_key="")) as c:
            assert c.get("/api/health").json()["storage"]=="MongoDB"
            assert sample_compare(c)["cohorts"]["regressed"]==18
            r=c.post("/api/replay",json={"baseline_id":BASELINE,"candidate_id":CANDIDATE}).json()
            assert r["persisted"]
            assert db.get_run(r["patch_run_id"])["version"]=="v1.5.1"
            assert len(db.list_replays(PROJECT_ID))==1


def test_runner():
    from examples.agent import app
    suite=Suite.model_validate_json(Path("examples/suite.json").read_text())
    with TestClient(app) as agent,patch("backend.runner.post",side_effect=lambda url,payload,timeout,headers:agent.post("/evaluate",json=payload).json()):
        a=list(execute(suite,"http://local/evaluate","v1"))
        b=list(execute(suite,"http://local/evaluate","v2"))
        p=list(execute(suite,"http://local/evaluate","v3"))
    assert [sum(c.passed for c in run) for run in [a,b,p]]==[3,1,3]
    assert b[0].error.category=="SCHEMA_MISMATCH"
    assert all(c.latency_ms>=0 for c in a)


def test_failed_agent():
    suite=Suite.model_validate_json(Path("examples/suite.json").read_text())
    with patch("backend.runner.post",side_effect=TimeoutError):
        cases=list(execute(suite,"http://local/evaluate","v1"))
    assert len(cases)==4 and all(not c.passed and c.error.category=="AGENT_REQUEST_FAILED" for c in cases)
