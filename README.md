# dual-critic-graph

**Kiểm chứng hai giai đoạn cho Agentic GraphRAG tự cập nhật: xây dựng benchmark và đánh giá độc lập các critic**

Đồ án IT5024E – Graduation Research 2, Trường Công nghệ Thông tin và Truyền thông, Đại học Bách khoa Hà Nội.
Sinh viên: Nguyễn Tuấn Dương (20235924). Giảng viên hướng dẫn: TS. Nguyễn Đức Anh.

> *English summary.* A self-updating Agentic GraphRAG agent both walks a shared knowledge graph and writes new edges into it. This project places two gates in front of those actions — a **Traversal gate** before each edge follow and a **Construction gate** before each edge write — and evaluates rule-based, schema-based and LLM critics at each gate offline, on situations recorded from a real agent run over 200 HotpotQA questions. It includes the benchmarks, hand labels, pre-registered predictions and all code. The full report is in [`report/main_en.tex`](report/main_en.tex).

---

## Nội dung

- [Đề tài làm gì](#đề-tài-làm-gì)
- [Kết quả chính](#kết-quả-chính)
- [Cấu trúc thư mục](#cấu-trúc-thư-mục)
- [Cài đặt](#cài-đặt)
- [Dữ liệu](#dữ-liệu)
- [Tái lập kết quả](#tái-lập-kết-quả)
- [Hệ thống web](#hệ-thống-web)
- [Kiểm thử](#kiểm-thử)
- [Báo cáo](#báo-cáo)

## Đề tài làm gì

Agent trong Agentic GraphRAG tự cập nhật làm hai việc: **đi** trên đồ thị tri thức và **ghi** cạnh mới vào đồ thị. Một bước đi sai chỉ hỏng câu hỏi hiện tại, còn một phép ghi sai ở lại trong bộ nhớ dùng chung và ảnh hưởng mọi câu hỏi về sau. Đề tài đặt hai cổng kiểm tra:

| Cổng | Đứng trước | Quyết định của critic |
|---|---|---|
| Traversal | mỗi lần agent đi theo một cạnh | `ACCEPT` / `REJECT` / `STOP` (đã đủ bằng chứng) |
| Construction | mỗi lần agent ghi một cạnh | cho ghi khi và chỉ khi bằng chứng nói ra sự kiện (`SUPPORTED`), ngược lại chặn kèm mã lỗi |

Ở mỗi cổng có ba critic, từ rẻ tới đắt: **luật** (điều kiện cần: câu phải nhắc cả hai thực thể), **schema** (điều kiện cần: loại thực thể hợp với quan hệ), **LLM** (điều kiện đủ: câu thật sự nói ra bộ ba). Critic được đánh giá **offline**: agent chạy một lần với cổng luôn cho qua, mọi lần gọi cổng được lưu đúng định dạng đầu vào của critic, rồi các critic chấm lại trên những tình huống đó.

Bốn câu hỏi nghiên cứu:
1. Có tạo tự động được đáp án đáng tin cho từng bước đi không?
2. Có tạo tự động được đáp án đáng tin cho từng phép ghi không?
3. Ở cổng đi, critic LLM có phân biệt bước tốt và xấu tốt hơn critic luật không?
4. Ở cổng ghi, critic LLM có lọc phép ghi thiếu căn cứ tốt hơn critic luật và schema không?

## Kết quả chính

Số liệu của lần chạy cuối (200 câu HotpotQA, một đồ thị chung 9.599 nút / 11.514 cạnh, agent và critic chính dùng `deepseek-v4.1-flash`). Có 11 dự đoán được viết trước khi đo ([`data/manual/predictions.json`](data/manual/predictions.json)): **7 đạt, 4 không đạt**.

**Cổng đi** (100 tình huống gán tay mù):

| Critic | Macro-F1 | Chặn bước sai | Chặn nhầm bước đúng |
|---|---|---|---|
| Luật | 0,39 | 44/54 | 21/36 |
| LLM (DeepSeek) | 0,68 | 50/54 | 14/36 |
| LLM (Qwen3.7 Plus) | 0,72 | 48/54 | 16/36 |
| LLM (GPT-6 Luna) | 0,73 | 47/54 | 12/36 |

Critic LLM tốt hơn rõ critic luật (McNemar p = 0,016). Nhưng ước lượng bằng rollout cho thấy nếu dùng để chặn, tỉ lệ trả lời đúng vẫn giảm (−6,2 điểm với critic luật, −4,6 điểm với critic LLM).

**Cổng ghi** (32 phép ghi thật, gán tay):

| Critic | Cho ghi | Có căn cứ trong số được ghi | Chặn nhầm phép ghi đúng |
|---|---|---|---|
| Không có cổng | 32 | 18/32 (56%) | – |
| Luật / Schema | 8 | 5/8 | 13/18 |
| LLM (DeepSeek) | 9 | 8/9 (89%) | 10/18 |
| LLM (Qwen3.7 Plus) | 20 | 15/20 | 3/18 |
| LLM (GPT-6 Luna) | 7 | 6/7 | 12/18 |

Trên 300 phép ghi dựng từ Re-DocRED, critic luật và schema đúng 0–1/25 ở mọi ô lỗi khó, critic LLM đúng 21–25/25. Đáp án tự động thì chưa đạt: quy tắc gán nhãn bước đi chỉ khớp người ở mức vừa phải (κ = 0,568), và mục "đúng" của Re-DocRED nhiều khi không được câu văn nói ra (người chỉ đồng ý 3/8 mục được kiểm tra).

Phân tích đầy đủ ở Chương 5 và 6 của báo cáo.

## Cấu trúc thư mục

```
dcg/                 lõi
  graph.py           đồ thị trong bộ nhớ (JSON)
  graphdb.py         đồ thị trong Neo4j
  extract.py         trích bộ ba từ đoạn văn bằng LLM
  agent.py           agent và bộ công cụ
  gates.py           hai cổng và các critic (luật, schema, LLM)
  llm.py             client LLM (OpenAI-compatible, có cache)
  metrics.py stats.py  độ đo, khoảng tin cậy bootstrap, Wilson, McNemar, κ, AC1, PABAK
scripts/             các bước của thực nghiệm (xem phần Tái lập)
server/  web/        dịch vụ FastAPI và giao diện React để xem nhật ký, đồ thị, gán nhãn, so sánh critic
tests/               kiểm thử chạy không cần mạng (LLM giả)
data/
  manual/            relations.json (96 quan hệ kèm định nghĩa), predictions.json (dự đoán đặt trước)
  interim/main/      câu hỏi, kho đoạn văn và đồ thị chung của lần chạy cuối
  runs/main/         nhật ký agent (episodes.jsonl) và các lần gọi cổng (gates.jsonl)
  benchmarks/main/   dữ liệu chấm cổng đi và cổng ghi, nhãn người, kết quả critic (eval/)
  benchmarks/redocred/  300 phép ghi dựng từ Re-DocRED, bảng kiểm tra 50 mục, kết quả critic
  raw/  cache/       dữ liệu gốc và cache phản hồi LLM (không đưa lên git)
docs/                SYSTEM.md (hệ thống web, Neo4j), SURVEY_RQ0b.md (khảo sát dữ liệu cho cổng ghi)
report/              báo cáo LaTeX tiếng Việt (main.tex) và tiếng Anh (main_en.tex)
```

Các thư mục `data/interim/shared`, `data/runs/shared-v2` và `data/benchmarks/label` thuộc lượt chạy thăm dò trước khi chốt thiết kế; chúng được giữ để tái lập, nhưng mọi số liệu trong báo cáo lấy từ `main`.

## Cài đặt

Yêu cầu: Python 3.11 trở lên; Neo4j 5.x (tuỳ chọn); Node.js nếu muốn tự build giao diện web; XeLaTeX nếu muốn biên dịch báo cáo.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                    # rồi điền các biến bên dưới
```

Các biến trong `.env` (không commit file này):

| Biến | Ý nghĩa |
|---|---|
| `OPENCODE_API_KEY` | khoá API cho LLM (mặc định gọi qua OpenCode Go, endpoint tương thích OpenAI) |
| `DCG_MODEL` | mô hình dùng cho agent và critic, mặc định `deepseek-v4.1-flash` |
| `DCG_CRITIC_MODEL` | mô hình riêng cho critic LLM (nếu khác agent) |
| `DCG_GRAPH_DB`, `NEO4J_USER`, `NEO4J_PASSWORD` | kết nối Neo4j; để trống `DCG_GRAPH_DB` thì đồ thị đọc/ghi file JSON |

Bật Neo4j bằng `docker compose up -d neo4j` hoặc Neo4j Desktop, rồi kiểm tra:

```bash
python scripts/graphdb.py status        # kết nối được chưa
python scripts/graphdb.py check         # Neo4j cho cùng kết quả với file JSON
```

Mọi phản hồi LLM được lưu trong `data/cache/`, nên chạy lại cùng một lệnh với cùng tham số sẽ không gọi API lần nữa.

## Dữ liệu

Dữ liệu gốc không nằm trong repository. Tải về và đặt vào `data/raw/`:

| Bộ dữ liệu | Đường dẫn | Nguồn |
|---|---|---|
| HotpotQA (dev, distractor) | `data/raw/hotpotqa/hotpot_dev_distractor_v1.json` | https://hotpotqa.github.io |
| Re-DocRED | `data/raw/re-docred/data/{train,dev,test}_revised.json` | https://github.com/tonytan48/Re-DocRED |
| Re²-DocRED | `data/raw/re2-docred-main/dataset/re2docred_*_re.json` | https://github.com/klassessg/re2-docred |
| CoDEx (chỉ để khảo sát) | `data/raw/codex/data/...` | https://github.com/tsafavi/codex |

Những gì đã dựng sẵn (đồ thị chung, nhật ký agent, dữ liệu chấm, nhãn người, kết quả critic) đều có trong `data/` nên có thể tái lập các bảng của báo cáo mà không cần dữ liệu gốc.

## Tái lập kết quả

### Chỉ tính lại bảng kết quả (không gọi LLM)

Dùng các dự đoán của critic và nhãn người đã lưu trong `data/benchmarks/`:

```bash
python scripts/finalize_results.py      # chấm lại critic bằng nhãn người, tính κ, đối chiếu 11 dự đoán
python scripts/report_results.py        # sinh report/results_auto.tex và results_auto_en.tex
```

`finalize_results.py` gồm các bước: xuất nhãn từ trang gán nhãn, nhập nhãn vào dữ liệu chấm, chấm bảng kiểm tra Re-DocRED, chấm lại các critic (`eval_critics.py --score-only`), tính κ (`kappa_report.py`), đối chiếu dự đoán (`check_predictions.py`) và sinh bảng.

### Chạy lại toàn bộ (có gọi LLM)

```bash
# 1. Chọn 200 câu theo cụm và dựng đồ thị chung (1.839 lời gọi trích xuất)
python scripts/build_shared_kg.py --select-only
python scripts/build_shared_kg.py --out data/interim/main --workers 8

# 2. Chạy agent, hai cổng luôn cho qua, ghi nhật ký (khoảng 1.700 lời gọi)
python scripts/run_agent.py --run-name main --graph data/interim/main/graph.json

# 3. Dựng dữ liệu chấm từ nhật ký (không gọi LLM)
python scripts/build_benchmarks.py build --run data/runs/main --shared data/interim/main --out data/benchmarks/main
python scripts/build_redocred_bench.py build

# 4. Chạy các critic
python scripts/eval_critics.py --gates rule   --bench data/benchmarks/main --corpus data/interim/main/corpus.json
python scripts/eval_critics.py --gates llm    --bench data/benchmarks/main --corpus data/interim/main/corpus.json --workers 4
python scripts/eval_critics.py --gates rule   --bench data/benchmarks/redocred --only construction
python scripts/eval_critics.py --gates schema --bench data/benchmarks/redocred --only construction
python scripts/eval_critics.py --gates llm    --bench data/benchmarks/redocred --only construction
python scripts/run_other_critics.py     # hai critic khác họ (Qwen3.7 Plus, GPT-6 Luna), cùng prompt và định nghĩa

# 5. Nhãn theo kết quả (2.016 lượt chạy lại)
python scripts/rollout_labels.py run    --bench data/benchmarks/main --k 4
python scripts/rollout_labels.py report --bench data/benchmarks/main

# 6. Gán nhãn tay trên trang web chạy trên máy, rồi tính kết quả
python scripts/label_web.py             # http://127.0.0.1:8765
python scripts/finalize_results.py
python scripts/report_results.py
```

Lưu ý:
- Quy tắc gán nhãn tự động cho bước đi được khoá ở phiên bản `trav-rule-2026-12`, hướng dẫn gán nhãn ở `huong-dan-2026-12`. Sửa chúng sẽ làm kết quả không còn khớp với các dự đoán đã đặt.
- Không sửa `data/manual/predictions.json` sau khi có kết quả; script đối chiếu đọc ngưỡng từ file này.
- `scripts/critic_cost.py` đếm số lời gọi và lượng token của các critic từ cache, không cần khoá API.

## Hệ thống web

```bash
docker compose up --build               # http://localhost:8000 (API: /docs)
# hoặc không dùng Docker:
python -m uvicorn server.app:app --port 8000
```

Trang web cho xem nhật ký từng bước của agent, khám phá đồ thị, gán nhãn, so sánh các critic, duyệt phép ghi và chạy agent trực tuyến. Chi tiết ở [`docs/SYSTEM.md`](docs/SYSTEM.md).

## Kiểm thử

```bash
python tests/test_offline.py            # agent, cổng, critic, độ đo với LLM giả, không cần mạng
python tests/test_server.py             # API của hệ thống web
python tests/test_graphdb.py            # đồ thị trên Neo4j (hoặc falkordblite khi không có Neo4j)
python scripts/smoke_llm.py             # kiểm tra kết nối LLM thật (tốn vài lời gọi)
```

## Báo cáo

- Tiếng Việt: [`report/main.tex`](report/main.tex)
- Tiếng Anh: [`report/main_en.tex`](report/main_en.tex)

Biên dịch bằng XeLaTeX:

```bash
cd report
latexmk -xelatex main.tex
latexmk -xelatex main_en.tex
```

Các bảng ở Chương 5 được đọc từ `report/results_auto.tex` và `report/results_auto_en.tex`; chạy lại `scripts/report_results.py` khi kết quả thay đổi.
