"""Isolated loopback app. Uploaded bytes and results stay in memory."""
import base64
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .engines import LIMIT, OUT
from .pipeline import analyze

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1","localhost","testserver"])
HERE = Path(__file__).parent


def render():
    payload=(OUT/"results.json").read_text(encoding="utf8").replace("<",r"\u003c") if (OUT/"results.json").exists() else '{"stats":{},"items":[]}'
    return (HERE/"screen.html").read_text(encoding="utf8").replace("/*DATA*/",payload)


@app.middleware("http")
async def local(request, call_next):
    from fastapi.responses import JSONResponse
    if request.method=="POST":
        if request.headers.get("x-ocr-lab")!="1":
            return JSONResponse({"detail":"Use the local test screen."},403)
        if not request.headers.get("content-length","").isdigit() or int(request.headers["content-length"])>LIMIT+65536:
            return JSONResponse({"detail":"Choose a file up to 12 MB."},413)
    response=await call_next(request)
    response.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
        "Content-Security-Policy":"default-src 'self'; img-src 'self' data:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"})
    return response


@app.get("/")
def home():
    return HTMLResponse(render())


@app.get("/images/{name}")
def example(name:str):
    if not re.fullmatch(r"[a-f0-9]{64}\.png",name) or not (OUT/"images"/name).is_file():
        raise HTTPException(404)
    return FileResponse(OUT/"images"/name)


@app.post("/read")
def read(file:UploadFile):
    data=file.file.read(LIMIT+1)
    try:
        im,item=analyze(data)
    except (ValueError, OSError) as exc:
        raise HTTPException(422,str(exc)) from exc
    png=BytesIO()
    im.save(png,"PNG")
    return dict(item,group="Upload",file=file.filename or "Upload",label=file.filename or "Upload",
                id=sha256(data).hexdigest(),checks=[],preview="data:image/png;base64,"+base64.b64encode(png.getvalue()).decode())


if __name__=="__main__":
    import uvicorn
    uvicorn.run(app,host="127.0.0.1",port=8764)
