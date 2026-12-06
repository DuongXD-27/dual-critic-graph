"""Ứng dụng FastAPI: API tại /api/*, tài liệu API tại /docs, giao diện web (web/dist) tại /.

Chạy:
  python -m uvicorn server.app:app --port 8000          (từ gốc repo)
  docker compose up                                      (xem docs/SYSTEM.md)
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import api_data, api_eval, api_labels, api_verify
from .config import settings

app = FastAPI(
    title="dual-critic-graph",
    description="Dịch vụ kiểm chứng hai giai đoạn (Traversal, Construction) cho Agentic GraphRAG tự cập nhật, "
                "kèm công cụ xem trace, gán nhãn, đánh giá critic và duyệt phép ghi.",
    version="0.1.0",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for r in (api_data.router, api_labels.router, api_eval.router, api_verify.router):
    app.include_router(r)


dist = settings.web_dist
if (dist / "index.html").exists():
    if (dist / "assets").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        f = dist / full_path
        if full_path and f.is_file():
            return FileResponse(f)
        return FileResponse(dist / "index.html")
else:
    @app.get("/", include_in_schema=False)
    def root():
        return JSONResponse({"message": "API đang chạy. Chưa có giao diện đã build (web/dist): "
                                        "chạy `npm install && npm run build` trong thư mục web/, hoặc dùng Docker. "
                                        "Tài liệu API: /docs"})
