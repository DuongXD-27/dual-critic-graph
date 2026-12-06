"""Cấu hình server, đọc từ biến môi trường (có giá trị mặc định chạy được ngay trong repo).

  DCG_DATA_DIR      thư mục data/ (mặc định: data/ của repo)
  DCG_APP_DIR       nơi lưu SQLite và đồ thị sống (mặc định: <data>/app)
  DCG_DEFAULT_RUN   lượt chạy dùng làm mặc định cho trace/đồ thị sau ghi (mặc định: shared-v2)
  DCG_WEB_DIST      thư mục giao diện đã build (mặc định: web/dist)
  DCG_SHARED_DIR    thư mục đồ thị gốc + corpus.json + questions.json (mặc định: <data>/interim/shared)
  DCG_GRAPH_DB      CSDL đồ thị, vd. neo4j://localhost:7687 (kèm NEO4J_USER, NEO4J_PASSWORD). Không đặt → đọc file JSON.
"""
from __future__ import annotations

import os
from pathlib import Path

from dcg.common import DATA, ROOT


class Settings:
    def __init__(self):
        self.data_dir = Path(os.environ.get("DCG_DATA_DIR") or DATA)
        self.app_dir = Path(os.environ.get("DCG_APP_DIR") or self.data_dir / "app")
        self.default_run = os.environ.get("DCG_DEFAULT_RUN", "shared-v2")
        self.web_dist = Path(os.environ.get("DCG_WEB_DIST") or ROOT / "web" / "dist")
        self._shared_dir = os.environ.get("DCG_SHARED_DIR")

    @property
    def graph_db(self) -> str | None:
        """Đọc mỗi lần (có nạp .env) để kiểm thử đặt được biến môi trường sau khi import."""
        from dcg.graphdb import configured_url
        return configured_url()

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def bench_dir(self) -> Path:
        return self.data_dir / "benchmarks"

    @property
    def label_dir(self) -> Path:
        return self.bench_dir / "label"

    @property
    def eval_dir(self) -> Path:
        return self.bench_dir / "eval"

    @property
    def shared_dir(self) -> Path:
        return Path(self._shared_dir) if self._shared_dir else self.data_dir / "interim" / "shared"

    @property
    def db_path(self) -> Path:
        return self.app_dir / "dcg.sqlite"

    @property
    def live_graph_path(self) -> Path:
        return self.app_dir / "live_graph.json"


settings = Settings()
