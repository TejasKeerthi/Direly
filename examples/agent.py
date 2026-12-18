"""Local, deterministic HTTP agent for exercising the external evaluation workflow."""
from fastapi import FastAPI

app = FastAPI(title="Example order agent")


@app.post("/evaluate")
def evaluate(payload: dict):
    text=payload["input"]
    version=payload["version"]
    is_order=text.startswith("order ")
    if is_order and version=="v2":
        return {"output":"Tool error","error":{"category":"SCHEMA_MISMATCH","component":"order_tool","message":"Missing order_id"}}
    output = f"Order {text.split()[-1]} found" if is_order else "Hello" if text=="hello" else "Unknown"
    return {"output":output}
