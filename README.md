# dual-critic-graph

Đồ án IT5024E – Graduation Research II: kiểm chứng hai giai đoạn (Traversal Critic, Construction Critic) cho Agentic GraphRAG tự cập nhật.

Nguồn chuẩn: đề xuất đề tài + báo cáo [`report/main.tex`](report/main.tex) (mọi quyết định thiết kế, lý do và kết quả).

## Hệ thống web (dịch vụ kiểm chứng + công cụ nghiên cứu)
```
docker compose up --build                         # → http://localhost:8000  (API: /docs)
# hoặc, không dùng Docker:
pip install -r requirements.txt
python -m uvicorn server.app:app --port 8000
```
Trace của agent, khám phá đồ thị, gán nhãn trên web, bảng xếp hạng critic, duyệt phép ghi, thử dịch vụ kiểm chứng,
chạy agent online. Chi tiết: [`docs/SYSTEM.md`](docs/SYSTEM.md).

## Cấu trúc
```
dcg/        lõi: đồ thị (graph.py trong bộ nhớ, graphdb.py trong Neo4j), trích xuất, agent, hai cổng critic, client LLM
server/     dịch vụ FastAPI + SQLite (data/app/)
web/        giao diện React + Vite + cytoscape.js
scripts/    build_graphs.py, run_agent.py, build_benchmarks.py, eval_critics.py, ...
tests/      test_offline.py, test_server.py (chạy không cần mạng, dùng LLM giả)
data/       manual/ (relations.json), interim/ (câu hỏi + đồ thị), runs/ (log từng lần chạy)
            raw/ và cache/ không đưa lên git
```

## Chạy
Đồ thị nằm trong **Neo4j** (chi tiết: [`docs/SYSTEM.md`](docs/SYSTEM.md#đồ-thị-nằm-ở-đâu)). Bật Neo4j bằng
`docker compose up -d neo4j` hoặc Neo4j Desktop (bản 5.x), rồi điền `DCG_GRAPH_DB`, `NEO4J_PASSWORD` trong `.env`.
Không đặt `DCG_GRAPH_DB` thì mọi script chạy trên file JSON như trước.
```
pip install -r requirements.txt
# sao chép .env.example thành .env rồi điền OPENCODE_API_KEY (DeepSeek V4.1 Flash qua OpenCode Go) và NEO4J_PASSWORD
python scripts/graphdb.py status                  # kiểm tra kết nối Neo4j
python scripts/graphdb.py check                   # Neo4j cho cùng kết quả với file JSON
python tests/test_offline.py
python scripts/smoke_llm.py
python scripts/build_graphs.py                    # cần data/raw/hotpotqa/hotpot_dev_distractor_v1.json
python scripts/run_agent.py --run-name <tên>    # bản thử: mỗi câu một đồ thị

# đồ thị chung: một đồ thị cho 200 câu, agent chạy lần lượt, phép ghi được giữ
python scripts/build_shared_kg.py --select-only    # chọn câu + gộp kho, chưa gọi LLM
python scripts/build_shared_kg.py --out data/interim/main --workers 8
python scripts/run_agent.py --run-name main --graph data/interim/main/graph.json   # agent đọc/ghi trên Neo4j (đồ thị run/main)
# data/interim/shared + data/runs/shared-v2 = lượt chạy thử nghiệm (giữ nguyên để tái lập kết quả cũ)

# benchmark + critic cho lượt chạy chính (thư mục riêng, không đụng nhãn của lượt thử nghiệm)
python scripts/build_benchmarks.py build --run data/runs/main --shared data/interim/main --out data/benchmarks/main
python scripts/eval_critics.py --gates rule --bench data/benchmarks/main --corpus data/interim/main/corpus.json
python scripts/eval_critics.py --gates llm --bench data/benchmarks/main --corpus data/interim/main/corpus.json --workers 4
```
