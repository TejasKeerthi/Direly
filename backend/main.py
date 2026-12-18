"""Direly REST API, optional single-service frontend, and protected run ingestion."""
from __future__ import annotations

import hmac
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .analysis import compare, verify_patch, summary
from .models import ReplayRequest, RunUpload, redact
from .sample import PROJECT_ID, execute_suite, seed
from .storage import open_store

MAX_BODY=2_000_000
ROOT=Path(__file__).resolve().parents[1]


def now():
    return datetime.now(timezone.utc).isoformat()


def create_app(store_factory=open_store, *, public_demo=None, api_key=None, frontend_dir=None):
    configured_key=api_key if api_key is not None else os.getenv("DIRELY_API_KEY","")
    demo_mode=public_demo if public_demo is not None else os.getenv("DIRELY_PUBLIC_DEMO","false").lower() in {"1","true","yes"}

    @asynccontextmanager
    async def lifespan(app):
        app.state.store=store_factory()
        try:
            seed(app.state.store)
            yield
        finally:
            app.state.store.close()

    app=FastAPI(title="Direly",version="2.0.0",description="Paired agent evaluation, evidence analysis, and verification replay.",lifespan=lifespan)
    origins=[s.strip() for s in os.getenv("DIRELY_CORS_ORIGINS","http://localhost:5173,http://127.0.0.1:5173").split(",") if s.strip()]
    app.add_middleware(CORSMiddleware,allow_origins=origins,allow_methods=["GET","POST"],allow_headers=["Content-Type","X-API-Key"])

    @app.middleware("http")
    async def limits(request:Request,call_next):
        if request.method=="POST":
            try:
                declared=int(request.headers.get("content-length","0"))
            except ValueError:
                return JSONResponse({"detail":"Invalid Content-Length"},status_code=400)
            if declared>MAX_BODY:
                return JSONResponse({"detail":"Request body exceeds 2 MB limit."},status_code=413)
            # Count streamed bytes too, including requests without Content-Length.
            chunks=[]
            length=0
            async for chunk in request.stream():
                length+=len(chunk)
                if length>MAX_BODY:
                    return JSONResponse({"detail":"Request body exceeds 2 MB limit."},status_code=413)
                chunks.append(chunk)
            request._body=b"".join(chunks)
        response=await call_next(request)
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["Referrer-Policy"]="no-referrer"
        response.headers["X-Frame-Options"]="DENY"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"]="no-store"
        return response

    def authenticated(key):
        return bool(configured_key) and bool(key) and hmac.compare_digest(configured_key.encode(),key.encode())

    def can_private(key):
        return authenticated(key) or (not demo_mode and not configured_key)

    def require_private(key):
        if not can_private(key):
            raise HTTPException(401,"A valid workspace API key is required. Public demo mode is read-only.")

    def store(request):
        return request.app.state.store

    def allowed_run(request, run_id, key):
        run=store(request).get_run(run_id)
        if run is None or (run["project_id"]!=PROJECT_ID and not can_private(key)):
            raise HTTPException(404,"Run not found or not accessible.")
        return run

    def get_comparison(request, baseline, candidate, key):
        a=allowed_run(request,baseline,key)
        b=allowed_run(request,candidate,key)
        try:
            return a,b,compare(a,b)
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc

    @app.get("/api/health")
    def health(request:Request, x_api_key:str|None=Header(default=None)):
        db=store(request)
        try:
            db.ping()
        except Exception:
            return JSONResponse({"status":"unavailable","storage":db.kind},status_code=503)
        return {"status":"ok","storage":db.kind,"public_demo":demo_mode,"requires_key":bool(configured_key) or demo_mode,
                "can_import":can_private(x_api_key),"version":"2.0.0"}

    @app.get("/api/projects")
    def projects(request:Request,x_api_key:str|None=Header(default=None)):
        db=store(request)
        runs=db.list_runs(limit=200) if can_private(x_api_key) else db.list_runs(PROJECT_ID,limit=200)
        grouped={}
        # A public sample may never disappear even if more private runs exist.
        for r in runs+db.list_runs(PROJECT_ID,limit=20):
            g=grouped.setdefault(r["project_id"],{"id":r["project_id"],"name":r["project_name"],"source":r["source"],"runs":[]})
            if r["id"] not in g["runs"]: g["runs"].append(r["id"])
        return [{"id":g["id"],"name":g["name"],"source":g["source"],"recent_runs":len(g["runs"])} for g in grouped.values()]

    @app.get("/api/projects/{project_id}/runs")
    def runs(request:Request,project_id:str,x_api_key:str|None=Header(default=None)):
        if project_id!=PROJECT_ID and not can_private(x_api_key):
            raise HTTPException(404,"Project not found or not accessible.")
        return [summary(r) for r in store(request).list_runs(project_id,limit=200)]

    @app.get("/api/projects/{project_id}/replays")
    def replays(request:Request,project_id:str,x_api_key:str|None=Header(default=None)):
        if project_id!=PROJECT_ID and not can_private(x_api_key):
            raise HTTPException(404,"Project not found or not accessible.")
        return store(request).list_replays(project_id,limit=50)

    @app.post("/api/runs",status_code=201)
    def ingest(request:Request,payload:RunUpload,x_api_key:str|None=Header(default=None)):
        require_private(x_api_key)
        if payload.project_id==PROJECT_ID:
            raise HTTPException(422,"This project ID is reserved for the built-in sample. Choose another project_id.")
        run={**redact(payload.model_dump(mode="json")),"id":uuid.uuid4().hex,"created_at":now(),"source":"imported"}
        store(request).save_run(run)
        return summary(run)

    @app.get("/api/runs/{run_id}")
    def run_detail(request:Request,run_id:str,x_api_key:str|None=Header(default=None)):
        return allowed_run(request,run_id,x_api_key)

    @app.get("/api/runs/{run_id}/cases/{case_id}")
    def case_detail(request:Request,run_id:str,case_id:str,x_api_key:str|None=Header(default=None)):
        run=allowed_run(request,run_id,x_api_key)
        for case in run["cases"]:
            if case["case_id"]==case_id: return case
        raise HTTPException(404,"Case not found in run.")

    @app.get("/api/compare")
    def comparison(request:Request,baseline:str,candidate:str,x_api_key:str|None=Header(default=None)):
        return get_comparison(request,baseline,candidate,x_api_key)[2]

    @app.get("/api/findings")
    def findings(request:Request,baseline:str,candidate:str,x_api_key:str|None=Header(default=None)):
        comp=get_comparison(request,baseline,candidate,x_api_key)[2]
        return {key:comp[key] for key in ("patterns","changes","suspects","diagnosis_note")}

    @app.post("/api/replay")
    def replay(request:Request,payload:ReplayRequest,x_api_key:str|None=Header(default=None)):
        a,b,comparison=get_comparison(request,payload.baseline_id,payload.candidate_id,x_api_key)
        if not comparison["matched_count"]:
            raise HTTPException(422,"No comparable cases to replay.")
        if payload.scope=="regressions" and not comparison["cohorts"]["regressed"]:
            raise HTTPException(422,"There are no newly regressed cases.")
        if payload.patch_id:
            patch=allowed_run(request,payload.patch_id,x_api_key)
            mode="imported_patch_verification"
        elif a["source"]==b["source"]=="sample":
            selected={c["case_id"] for c in comparison["cases"] if payload.scope=="full" or c["cohort"]=="regressed"}
            patch={**execute_suite("v1.5.1",selected),"id":uuid.uuid4().hex,"created_at":now(),"source":"sample"}
            mode="executed_fixture_replay"
        else:
            raise HTTPException(422,"For imported agents, rerun your agent with the CLI, import the patch run, and select it for verification.")
        try:
            result=verify_patch(a,b,patch,payload.scope)
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc
        # Public demo replays compute real fixture results but are not stored without authorization.
        persisted=can_private(x_api_key)
        if persisted and mode=="executed_fixture_replay":
            store(request).save_run(patch)
        report={**result,"id":uuid.uuid4().hex,"project_id":a["project_id"],"created_at":now(),
                "baseline_id":a["id"],"candidate_id":b["id"],"mode":mode,"persisted":persisted}
        if not persisted and mode=="executed_fixture_replay":
            report["patch_run_id"]=None
        if persisted:
            store(request).save_replay(report)
        return report

    dist=Path(frontend_dir) if frontend_dir is not None else ROOT/"frontend"/"dist"
    if dist.is_dir():
        app.mount("/",StaticFiles(directory=dist,html=True),name="frontend")
    else:
        @app.get("/")
        def home():
            return {"name":"Direly","api":"/docs","health":"/api/health","frontend":"Build frontend with npm run build or run Vite separately."}

    return app

app=create_app()
