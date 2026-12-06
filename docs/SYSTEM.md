# Hệ thống: dịch vụ kiểm chứng + công cụ nghiên cứu

Phần này biến các script của đề tài thành một hệ thống chạy được trên web. Ý chính: **hai cổng (Traversal,
Construction) là một dịch vụ độc lập** mà agent nào cũng gọi được trước khi đi hoặc trước khi ghi. Các công cụ
xung quanh (trace, gán nhãn, đánh giá, duyệt phép ghi) dùng để đo xem dịch vụ đó quyết định đúng bao nhiêu.

```
   Agent (dcg.agent, hoặc agent bất kỳ dùng dcg.remote.RemoteGates)
        │  "có nên đi cạnh này?"          "có nên ghi bộ ba này?"
        ▼                                  ▼
  ┌──────────── Dịch vụ kiểm chứng (FastAPI, server/) ────────────┐
  │  POST /api/verify/traversal      POST /api/verify/write        │
  │  critic: accept_all | rule | llm | llm:<model>                 │
  └────────────────────────────────────────────────────────────────┘
        │ mọi lời gọi → SQLite (data/app/dcg.sqlite)
        │ phép ghi bị chặn → hàng đợi duyệt; được cho qua → đồ thị sống (Neo4j, gid "live")
        ▼
  CSDL đồ thị Neo4j (dcg/graphdb.py): đồ thị gốc "base", đồ thị từng lượt chạy "run/<tên>", đồ thị sống "live",
  kho văn bản (Paragraph → Sentence). Agent đọc/ghi đồ thị bằng Cypher; file JSON chỉ để nhập/xuất và lưu trữ.
        ▼
  Benchmark (data/benchmarks/) · Nhãn người (Excel + web) · Kết quả critic (data/benchmarks/eval/)
        ▲
  Giao diện web (React + cytoscape, web/): tổng quan · trace · đồ thị · gán nhãn · đánh giá ·
                                           duyệt phép ghi · thử kiểm chứng · chạy agent
```

## Đồ thị nằm ở đâu

Đồ thị được lưu trong **Neo4j** khi `.env` có `DCG_GRAPH_DB` (xem `.env.example`). Mô hình dữ liệu:

```
(:Graph {gid, qid, next_node, next_edge, created_at, source})
(:Entity {gid, id, name, type, is_title, origin, norm, ...})
   -[:RELATES_TO {gid, id, relation, name, fact, prov_titles, prov_sids, origin, created_by, created_at}]->(:Entity)
(:Paragraph {title})-[:HAS_SENTENCE]->(:Sentence {title, sid, text})
```
- Mỗi cạnh mang `fact` (câu sự kiện của chính cạnh, như Graphiti/Zep) và nguồn gốc `(prov_titles[i], prov_sids[i])`
  trỏ tới đúng một `(:Sentence)`.
- Nhiều đồ thị trong một CSDL, tách bằng `gid`: `base` (đồ thị gốc của trang web), `run/<tên>` (do `run_agent.py`
  tạo, agent ghi trực tiếp vào đây), `live` (đồ thị sống). Neo4j Community chỉ có một database nên dùng `gid`.
- `DBGraph` (dcg/graphdb.py) có đúng giao diện của `KG` (dcg/graph.py). `tests/test_graphdb.py` kiểm rằng cùng một
  đồ thị, hai bên cho cùng cạnh kề, cùng kết quả tìm kiếm, cùng mã id khi ghi, và cùng nhật ký của agent.
- Không đặt `DCG_GRAPH_DB` thì mọi thứ chạy trên file JSON như trước (dùng để tái lập lượt chạy thử nghiệm).

Xem đồ thị trực tiếp: http://localhost:7474 (Neo4j Browser), ví dụ các cạnh agent đã ghi trong lượt chạy chính:
```
MATCH (h:Entity {gid: 'run/main'})-[r:RELATES_TO]->(t) WHERE r.origin <> 'EXTRACTED' RETURN h, r, t
```
Quản lý: `python scripts/graphdb.py status | load | export | drop | check`.

## Chạy

### Cách 1: Docker (một lệnh)
```
docker compose up --build
```
Mở http://localhost:8000 (giao diện), http://localhost:8000/docs (tài liệu API) và http://localhost:7474 (Neo4j).
Cần `NEO4J_PASSWORD` (ít nhất 8 ký tự) trong `.env`. Thư mục `data/` của repo được gắn vào container.
Chỉ cần CSDL (để chạy script từ máy): `docker compose up -d neo4j`.

### Cách 2: không dùng Docker (Windows, trong `.venv` của repo)
Cài Neo4j Desktop (bản 5.x), tạo một DBMS, đặt mật khẩu, bấm Start; điền mật khẩu vào `.env`. Rồi:
```
pip install -r requirements.txt
python scripts/graphdb.py status
python -m uvicorn server.app:app --port 8000
```
Giao diện được phục vụ từ `web/dist/`. Nếu chưa có thư mục này (vd. vừa clone repo), build một lần:
```
cd web
npm install
npm run build
```

### Phát triển giao diện
```
python -m uvicorn server.app:app --port 8000 --reload     # cửa sổ 1
cd web && npm run dev                                       # cửa sổ 2 → http://localhost:5173
```

## Các màn hình

| Màn hình | Dùng để |
|---|---|
| Tổng quan | Số liệu đồ thị, các lượt chạy, kích thước benchmark, tiến độ gán nhãn, hàng đợi duyệt |
| Trace của agent | Xem lại từng lượt trả lời: đồ thị quanh lượt đó, mỗi trạng thái với mọi cạnh ứng viên (agent chọn cạnh nào, quy tắc gán gì, critic nói gì, người gán gì), các phép ghi, nhật ký công cụ |
| Đồ thị | Tìm nút, mở rộng vùng lân cận, xem câu văn sinh ra mỗi cạnh; chọn đồ thị gốc / sau lượt chạy / đồ thị sống |
| Gán nhãn | Gán trên web thay cho Excel, ở chế độ mù; hiện cả các cạnh anh em và vị trí trên đồ thị; phím tắt 1–3; lưu theo tên người gán (người gán thứ hai chỉ cần mở trang và nhập tên) |
| Đánh giá critic | Bảng xếp hạng: mỗi critic × mỗi bộ đáp án (quy tắc, Excel, từng người gán web) với macro-F1 và κ; bấm ô để xem mẫu lệch; độ đồng thuận giữa người gán; chạy critic trên benchmark |
| Duyệt phép ghi | Phép ghi bị critic chặn (offline hoặc qua dịch vụ) chờ người quyết định cho ghi hay giữ chặn; mỗi quyết định trên mẫu benchmark thành một nhãn Construction |
| Thử kiểm chứng | Gửi một bước đi / một phép ghi tới dịch vụ, lấy mẫu từ benchmark, xem lịch sử và thống kê lời gọi |
| Chạy agent | Cho agent trả lời một câu (HotpotQA hoặc tuỳ ý) trên đồ thị sống, với critic chặn thật ở cả hai cổng (chế độ online); kết quả xem trong Trace, lượt chạy `live` |

## API chính

Xem đầy đủ tại `/docs`.

| Nhóm | Endpoint |
|---|---|
| Kiểm chứng | `POST /api/verify/traversal`, `POST /api/verify/write`, `GET /api/verify/calls`, `GET /api/verify/stats`, `GET /api/verify/example?item_id=` |
| Duyệt | `GET /api/review`, `POST /api/review/seed`, `POST /api/review/{id}` |
| Đồ thị sống | `GET /api/live`, `POST /api/live/reset` |
| Agent | `POST /api/agent/run`, `GET /api/questions` |
| Dữ liệu | `GET /api/overview`, `/api/runs`, `/api/runs/{run}/episodes[/{id}]`, `/api/graph/{name}/...`, `/api/bench/...` |
| Nhãn | `GET /api/labels/sets`, `/api/labels/task`, `/api/labels/item/{kind}/{id}`, `POST /api/labels`, `GET /api/labels/export` |
| Đánh giá | `GET /api/eval/leaderboard`, `/api/eval/agreement`, `/api/eval/disagreements`, `POST /api/eval/run`, `GET /api/jobs[/{id}]` |

Ví dụ gọi cổng ghi:
```
curl -X POST http://localhost:8000/api/verify/write -H "Content-Type: application/json" -d "{\"write\": {\"head\": \"Damon Stoudamire\", \"relation\": \"P3373\", \"tail\": \"Terrence Jones\"}, \"evidence\": [{\"type\": \"sentence\", \"title\": \"Damon Stoudamire\", \"sid\": 3}], \"critic\": \"rule\"}"
```
Câu bằng chứng chỉ cần `title` + `sid`; dịch vụ tự điền nội dung câu từ kho văn bản.

Dùng từ Python (agent bất kỳ):
```python
from dcg.remote import RemoteGates
gates = RemoteGates("http://localhost:8000", critic="llm")
episode = Episode(kg, example, question, llm, gates, rels, run_id, episode_id, paragraphs=corpus)
```

## Cấu trúc mã

```
dcg/interfaces.py  giao diện Critic / GraphStore (hợp đồng chung, code cũ đã khớp)
dcg/graph.py       KG: đồ thị trong bộ nhớ (dựng đồ thị, kiểm thử, tái lập lượt chạy thử nghiệm)
dcg/graphdb.py     DBGraph: cùng giao diện, đồ thị trong Neo4j (Cypher); nạp/xuất JSON; kho văn bản
dcg/store.py       GraphStore: đồ thị (KG hoặc DBGraph) + tìm kiếm, vùng lân cận, đồ thị con, thống kê, ghi an toàn luồng
dcg/evaluate.py    so hai nguồn nhãn: macro-F1, κ, ma trận nhầm lẫn, danh sách mẫu lệch
dcg/critics.py     tạo critic theo tên (accept_all, rule, llm, llm:<model>, remote:<url>)
dcg/remote.py      RemoteGates: dùng dịch vụ làm cổng (chỉ thư viện chuẩn)
server/config.py   cấu hình qua biến môi trường (DCG_DATA_DIR, DCG_APP_DIR, DCG_DEFAULT_RUN, DCG_WEB_DIST,
                   DCG_SHARED_DIR, DCG_GRAPH_DB)
scripts/graphdb.py quản lý đồ thị trong CSDL (status, load, export, drop, check)
server/repo.py     đọc dữ liệu có sẵn của repo (chỉ đọc; cache theo thời điểm sửa file)
server/db.py       SQLite: nhãn web, lịch sử kiểm chứng, hàng đợi duyệt, tác vụ nền
server/services.py dịch vụ kiểm chứng, đồ thị sống, hàng đợi duyệt, tác vụ nền (đánh giá critic, chạy agent)
server/api_*.py    các nhóm API
web/               giao diện React + Vite + cytoscape.js
tests/test_server.py kiểm thử toàn hệ thống trên bản sao dữ liệu, LLM giả
tests/test_graphdb.py kiểm CSDL đồ thị cho cùng kết quả với file JSON
```

## An toàn dữ liệu

- Server **chỉ đọc** các file benchmark, nhãn và Excel. Nhãn Excel được thấy qua file benchmark sau khi chạy
  `python scripts\build_benchmarks.py import`; server không bao giờ mở hay ghi file `.xlsx`.
- Dữ liệu mới của hệ thống nằm riêng trong `data/app/` (đã gitignore): `dcg.sqlite` (và `live_graph.json` khi không
  dùng CSDL).
- Đồ thị sống là **bản sao** (gid `live`); đồ thị gốc và đồ thị của các lượt chạy không bị sửa. Khởi tạo lại bằng
  trang Chạy agent. Lần đầu trang web cần một đồ thị chưa có trong CSDL, nó tự nạp từ file JSON tương ứng.
- Ngoại lệ có chủ đích: chạy critic từ trang Đánh giá ghi kết quả vào `data/benchmarks/eval/<tên>/` (giống
  `scripts/eval_critics.py`), và chạy agent từ giao diện ghi log vào `data/runs/live/`.
- Nhãn web lưu theo tên người gán; tên `excel` được dành cho nhãn từ Excel.

## Kiểm thử
```
python tests/test_offline.py     # pipeline gốc
python tests/test_server.py      # toàn hệ thống trên bản sao dữ liệu, LLM giả, không ghi vào data/ của repo
python scripts/graphdb.py check  # Neo4j của bạn cho cùng kết quả với file JSON (chỉ dùng đồ thị test/..., xoá sau khi chạy)
# không cần máy chủ (Linux/macOS, pip install falkordblite):
python tests/test_graphdb.py ; python tests/test_server.py --db
```
