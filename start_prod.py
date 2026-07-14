from __future__ import annotations

import os

os.environ.setdefault("ENV_FILE", ".env.production")

import app as automarket_app
import uvicorn


if __name__ == "__main__":
    uvicorn.run(
        "app:app",
        host=automarket_app.APP_HOST,
        port=automarket_app.APP_PORT,
        reload=False,
    )
