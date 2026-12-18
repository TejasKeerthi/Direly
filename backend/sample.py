"""A reproducible, deterministic *executed* sample agent with a tool-contract regression.

Latencies here are modeled fixture latencies, not real network measurements.
No external calls are made. Imported agent runs can supply measured latencies.
"""
from datetime import datetime, timezone
from .models import RunUpload

PROJECT_ID = "order_support_agent"
SUITE_ID = "order-support-golden-v1"
BASELINE = "sample-baseline-v1"
CANDIDATE = "sample-candidate-v1"
SAMPLE_VERSIONS = ("v1.4.0", "v1.5.0", "v1.5.1")


def fixtures():
    for i in range(1, 61):
        if i <= 18:
            yield {"case_id":f"order-{i:03d}","input":f"Check order ORD-{1000+i}","expected":f"Order ORD-{1000+i} is processing","kind":"order"}
        elif i <= 54:
            yield {"case_id":f"faq-{i:03d}","input":f"What is the return window? (case {i})","expected":"30 days","kind":"faq"}
        elif i <= 57:
            yield {"case_id":f"archive-{i:03d}","input":f"Find archived policy {i}","expected":"Archived policy found","kind":"archive"}
        else:
            yield {"case_id":f"crm-{i:03d}","input":f"Review CRM ticket {i}","expected":"Ticket available","kind":"crm"}


def manifest(version):
    schema = "order_id" if version == "v1.4.0" else "id"
    prompt = "id" if version == "v1.5.1" else "order_id"
    return {
        "tools/order_service.json":f"get_order requires {schema}",
        "prompts/order_support.jinja2":f"Send the order reference as {prompt}",
        "model/agent":"deterministic-fixture-v1",
        "retrieval/policies":"current-document-fixture-v1",
        "connectors/crm":"offline-fixture-v1",
    }


def execute_case(fixture, version):
    schema = "order_id" if version == "v1.4.0" else "id"
    prompt = "id" if version == "v1.5.1" else "order_id"
    c = {k:fixture[k] for k in ("case_id","input","expected")}
    events = []
    def event(timestamp, typ, component, message, status="info", data=None):
        events.append({"timestamp_ms":timestamp,"type":typ,"component":component,"message":message,"status":status,"data":data or {}})
    event(0,"agent_init","model/agent","Started deterministic agent execution")
    event(90,"prompt","prompts/order_support.jinja2","Selected the prompt instruction",data={"parameter":prompt})
    error = None
    output = ""
    kind = fixture["kind"]
    if kind == "order":
        order_id=fixture["input"].split()[-1]
        payload={prompt:order_id}
        event(350,"tool_call","tools/order_service.json","Calling get_order",data={"arguments":payload,"required":[schema]})
        if schema not in payload:
            error={"category":"TOOL_SCHEMA_VALIDATION","component":"tools/order_service.json","message":f"Missing required field {schema}; received {prompt}"}
            event(430,"tool_validation","tools/order_service.json",error["message"],"failure",{"arguments":payload,"required":[schema],"http_status":422})
            output="Unable to retrieve order"
            latency=1120
        else:
            # Execute the fixture tool with the validated parameter.
            output=f"Order {payload[schema]} is processing"
            event(510,"tool_result","tools/order_service.json","Order retrieved","success",{"order_reference":payload[schema],"status":"processing"})
            latency=840
    elif kind == "faq":
        output="30 days"
        event(420,"retrieval_result","retrieval/policies","Current return policy retrieved","success")
        latency=700
    elif kind == "archive":
        error={"category":"RETRIEVAL_EMPTY","component":"retrieval/policies","message":"Archived policy absent from fixture index"}
        event(440,"retrieval","retrieval/policies",error["message"],"failure")
        output="No policy found"
        latency=850
    else:
        error={"category":"UPSTREAM_UNAVAILABLE","component":"connectors/crm","message":"CRM fixture is intentionally unavailable"}
        event(500,"dependency","connectors/crm",error["message"],"failure")
        output="Service unavailable"
        latency=1200
    passed=output==fixture["expected"]
    event(latency,"assertion","evaluation",f"Exact output comparison: {'PASS' if passed else 'FAIL'}","success" if passed else "failure",{"expected":fixture["expected"],"actual":output})
    return {**c,"output":output,"passed":passed,"latency_ms":latency,"error":error,"events":events,"tags":[kind]}


def execute_suite(version, case_ids=None):
    if version not in SAMPLE_VERSIONS:
        raise ValueError("Unknown sample version")
    cases=[execute_case(f,version) for f in fixtures() if case_ids is None or f["case_id"] in case_ids]
    return RunUpload.model_validate({
        "project_id":PROJECT_ID, "project_name":"Order Support Agent", "suite_id":SUITE_ID,
        "version":version, "description":"Executed deterministic sample agent; modeled latency, no external network.",
        "manifest":manifest(version), "cases":cases,
    }).model_dump(mode="json")


def seed(store):
    for run_id, version in [(BASELINE,"v1.4.0"),(CANDIDATE,"v1.5.0")]:
        if store.get_run(run_id) is None:
            run={**execute_suite(version),"id":run_id,"created_at":datetime.now(timezone.utc).isoformat(),"source":"sample"}
            store.save_run(run,seed=True)
