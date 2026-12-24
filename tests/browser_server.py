"""Disposable loopback API and signing fixture for Playwright. No real provider keys."""
import logging
from pathlib import Path
import sys
import tempfile
import time

import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from twiggy.api import build
from twiggy.db import Settings, initialize

BASE = "http://127.0.0.1:8107"
ISSUER = "https://fixture.invalid"


def server(folder):
    settings = Settings(_env_file=None,database_url="sqlite:///"+(folder/"browser.db").as_posix(),
                        mcp_url=BASE+"/mcp",neon_auth_base_url=ISSUER+"/auth",
                        neon_auth_jwks_url=BASE+"/keys",production=False,enable_eval=True,
                        gemini_api_key="",elevenlabs_api_key="")
    app = build(settings)
    initialize(app.state.engine)
    key = Ed25519PrivateKey.generate()
    fixture = FastAPI(lifespan=app.router.lifespan_context)

    @fixture.get("/keys")
    def keys():
        public = jwt.algorithms.OKPAlgorithm.to_jwk(key.public_key(),as_dict=True)
        return {"keys":[dict(public,kid="fixture",use="sig",alg="EdDSA")]}

    @fixture.get("/test-identity")
    def identity():
        now = int(time.time())
        claims = dict(iss=ISSUER,aud=ISSUER,sub="playwright",iat=now,exp=now+120)
        return {"token":jwt.encode(claims,key,algorithm="EdDSA",headers={"kid":"fixture"})}

    fixture.mount("/",app)
    return fixture


if __name__=="__main__":
    logging.disable(logging.INFO)
    with tempfile.TemporaryDirectory() as tmp:
        uvicorn.run(server(Path(tmp)),host="127.0.0.1",port=8107,access_log=False)
