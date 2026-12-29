"""Local research workstation API and static interface."""
import csv
from contextlib import contextmanager, closing
import io
import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .engine import LinkConfig, simulate, ber
from . import __version__

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="LumiLink FSO Lab", version=__version__)
WEB = ROOT / "web"


@contextmanager
def db():
    path = Path(os.environ.get("LUMILINK_DB", ROOT / "data" / "experiments.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("CREATE TABLE IF NOT EXISTS experiments (id TEXT PRIMARY KEY, created TEXT NOT NULL, source TEXT NOT NULL, result TEXT NOT NULL)")
        yield con


def save(result):
    result["id"] = uuid.uuid4().hex
    result["created"] = datetime.now(timezone.utc).isoformat()
    with db() as con:
        con.execute("INSERT INTO experiments VALUES (?,?,?,?)", (result["id"],result["created"],result["source"],json.dumps(result, allow_nan=False)))
    return result


def get_run(run_id):
    with db() as con:
        row = con.execute("SELECT result FROM experiments WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Experiment not found")
    return json.loads(row[0])


@app.get("/api/health")
def health():
    return {"status":"ready","version":__version__,"engine":"numerical IM/DD","hardware":"not connected"}


@app.post("/api/simulate")
def run(c: LinkConfig):
    return save(simulate(c))


class Sweep(BaseModel):
    config: LinkConfig
    axis: Literal["distance_m","attenuation_db_km","cn2","noise_nw"] = "distance_m"
    values: list[float] = Field(min_length=2,max_length=20)


@app.post("/api/sweep")
def sweep(request: Sweep):
    rows = []
    for value in request.values:
        try:
            c = LinkConfig.model_validate({**request.config.model_dump(),request.axis:value})
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        result = simulate(c)
        rows.append({"value":value, **result["metrics"], "warnings": result["warnings"]})
    return {"source":"simulation","axis":request.axis,"rows":rows,"seed":request.config.seed,"config":request.config.model_dump()}


@app.get("/api/experiments")
def experiments():
    with db() as con:
        rows = con.execute("SELECT result FROM experiments ORDER BY created DESC LIMIT 100").fetchall()
    return [{k:r[k] for k in ("id","created","source","metrics")} for (s,) in rows for r in [json.loads(s)]]


@app.get("/api/experiments/{run_id}")
def experiment(run_id: str):
    return get_run(run_id)


@app.delete("/api/experiments/{run_id}",status_code=204)
def delete(run_id: str):
    with db() as con:
        if not con.execute("DELETE FROM experiments WHERE id=?", (run_id,)).rowcount:
            raise HTTPException(404,"Experiment not found")
    return Response(status_code=204)


@app.get("/api/experiments/{run_id}/export")
def export(run_id: str, format: Literal["json","csv"]="json"):
    result = get_run(run_id)
    if format == "json":
        content = json.dumps(result, indent=2, allow_nan=False)
        media = "application/json"
    else:
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["field","value"])
        writer.writerow(["id",result["id"]])
        writer.writerow(["source",result["source"]])
        writer.writerow(["created",result["created"]])
        for section in ("config","metrics"):
            for k,v in result.get(section,{}).items():
                # Prevent spreadsheet formula evaluation on arbitrary payload text.
                if isinstance(v,str) and v.startswith(("=","+","-","@","\t","\r")):
                    v = "'" + v
                writer.writerow([f"{section}.{k}",v])
        content = output.getvalue()
        media = "text/csv"
    return Response(content,media_type=media,headers={"Content-Disposition":f'attachment; filename="lumilink-{run_id}.{format}"'})


@app.get("/api/hardware/ports")
def ports():
    try:
        from serial.tools import list_ports
    except ImportError:
        return {"available":False,"ports":[],"message":"Install pyserial to enumerate local serial ports."}
    return {"available":True,"ports":[{"device":p.device,"description":p.description} for p in list_ports.comports()],
            "message":"Enumeration only. No optical hardware has been activated."}


class Capture(BaseModel):
    csv_text: str = Field(min_length=1,max_length=2_000_000)
    calibration_bits: int = Field(16,ge=8,le=1000)


@app.post("/api/hardware/analyze")
def analyze(capture: Capture):
    """Analyze user-supplied aligned symbol samples, never simulate a connection."""
    try:
        reader = csv.DictReader(io.StringIO(capture.csv_text))
        if not reader.fieldnames or not {"tx_bit","rx_voltage"}.issubset(reader.fieldnames):
            raise ValueError("Required columns: tx_bit,rx_voltage")
        bits, volts = [], []
        for row in reader:
            bit = int(row["tx_bit"])
            voltage = float(row["rx_voltage"])
            if bit not in (0,1) or not np.isfinite(voltage) or abs(voltage)>100:
                raise ValueError("Bits must be 0 or 1; voltages finite and within ±100 V.")
            bits.append(bit)
            volts.append(voltage)
            if len(bits)>100000:
                raise ValueError("Maximum 100000 symbols.")
        tx, rx = np.array(bits,dtype=np.uint8), np.array(volts)
        n = capture.calibration_bits
        if len(tx)<=n or not (np.any(tx[:n]==0) and np.any(tx[:n]==1)):
            raise ValueError("Calibration must include both bit values and be followed by data.")
        off, on = rx[:n][tx[:n]==0],rx[:n][tx[:n]==1]
        threshold = float((off.mean()+on.mean())/2)
        polarity = 1 if on.mean() > off.mean() else -1
        if on.mean() == off.mean():
            raise ValueError("Calibration levels are indistinguishable.")
        received = ((rx[n:]-threshold)*polarity>=0).astype(np.uint8)
        rate, errors = ber(received,tx[n:])
        m = min(128,len(received))
        return save({"source":"imported-capture","config":{"calibration_bits":n},"metrics":{
            "payload_ber":rate,"payload_errors":errors,"payload_bits":len(received),"threshold_v":threshold,
            "calibration_off_v":float(off.mean()),"calibration_on_v":float(on.mean()),"payload_match":errors==0,
        }, "waveform":{"tx":tx[n:n+m].tolist(),"rx_voltage":rx[n:n+m].tolist(),"detected":received[:m].tolist()},
        "warnings":["Source is a user-imported capture. Hardware provenance and symbol synchronization are not independently verified."]})
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(422,str(exc)) from exc


@app.get("/")
def home():
    return FileResponse(WEB / "index.html")


app.mount("/assets",StaticFiles(directory=WEB),name="assets")
