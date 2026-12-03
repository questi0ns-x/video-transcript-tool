"""Arranca el Worker con CPython normal para desarrollo local.

`pywrangler dev` no funciona en Windows (no puede crear el entorno
Pyodide), asi que aqui se simula el runtime: modulo `workers` falso, KV en
memoria y variables leidas de `.dev.vars`. El runtime real de Cloudflare
se prueba al desplegar.

    uv run python dev_server.py            # http://localhost:8788
"""

import os
import sys
import types
from pathlib import Path

import uvicorn

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "src"))

fake_workers = types.ModuleType("workers")
fake_workers.asgi = types.SimpleNamespace(entrypoint=lambda app: None)
sys.modules["workers"] = fake_workers

for line in (HERE / ".dev.vars").read_text(encoding="utf-8").splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


class MemoryKV:
    def __init__(self):
        self.data = {}

    async def get(self, key):
        return self.data.get(key)

    async def put(self, key, value, **_):
        self.data[key] = value


class DevEnv:
    TRANSCRIPT_CACHE = MemoryKV()


import main  # noqa: E402


async def app(scope, receive, send):
    scope["env"] = DevEnv
    await main.app(scope, receive, send)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8788")))
