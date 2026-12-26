# Khảo sát dữ liệu cho benchmark Construction (RQ0b)

> **RQ0b.** Dữ liệu cho Construction có đủ thông tin để dựng benchmark đúng cách không?

Khảo sát ngày 08/11/2026. Số liệu tái lập bằng `python scripts/survey_rq0b.py` → `data/interim/survey/rq0b_stats.json`.
Mẫu để xem tay: `data/interim/survey/samples_redocred.md`, `data/interim/survey/samples_codex.md`.

## Dữ liệu đã tải (trong `data/raw/`, không đưa lên git)

| Bộ | Nguồn | Nội dung |
|---|---|---|
| Re-DocRED | github.com/tonytan48/Re-DocRED (Tan và cs., EMNLP 2022) | 4.053 tài liệu Wikipedia, bộ ba có câu bằng chứng |
| Re²-DocRED | github.com/klassessg/re2-docred (EACL 2026) | Cùng tài liệu, bổ sung bộ ba bị sót; giấy phép CC BY-SA 4.0 |
| CoDEx | github.com/tsafavi/codex (Safavi & Koutra, EMNLP 2020) | Chỉ phần tiếng Anh: bộ ba S/M/L, mẫu âm khó, mô tả thực thể, đoạn trích Wikipedia |

## Ba điều kiện một bộ dữ liệu cần có

Cổng ghi hỏi *"bằng chứng có nói rõ bộ ba này không?"*. Muốn dựng benchmark đúng cho câu hỏi đó, bộ dữ liệu cần:
1. **Bộ ba đúng kèm câu bằng chứng nói thẳng ra nó** (mẫu dương).
2. **Cách sinh bộ ba sai mà biết chắc là sai**, theo từng loại lỗi và mức khó (mẫu âm).
3. **Cùng bộ quan hệ** với đồ thị và critic.

## Re-DocRED và Re²-DocRED

**Quy mô.** Mỗi tài liệu trung bình 7,9 câu, 19,4 thực thể.

| Phần | Tài liệu | Bộ ba (Re-DocRED) | Có câu bằng chứng | Bộ ba (Re²-DocRED) |
|---|---|---|---|---|
| train | 3.053 | 85.932 | 47.260 (55%) | 110.742 |
| dev | 500 | 17.284 | 7.473 (43%) | 22.054 |
| test | 500 | 17.448 | 7.547 (43%) | 22.292 |

**Phát hiện 1: chỉ khoảng một nửa bộ ba có câu bằng chứng.** Phần còn lại được người gán suy ra từ cả tài liệu.
Re²-DocRED bổ sung khoảng 24.800 / 4.770 / 4.844 bộ ba, và **không bộ ba bổ sung nào có câu bằng chứng**.
→ Re²-DocRED không cho thêm mẫu dương, nhưng rất có ích để **kiểm tra một bộ ba sinh ra có thật sự sai không**
(nó đầy đủ hơn, nên ít bỏ sót bộ ba đúng hơn).

**Phát hiện 2: bộ quan hệ trùng khít.** Re²-DocRED dùng đúng 96 quan hệ của đồ thị (`same_set = true`).

**Phát hiện 3: "có câu bằng chứng" chưa chắc là "nói thẳng".** Ví dụ trong mẫu xem tay:
- *Gaozu —child→ Li Shimin*: phải ghép 3 câu và suy luận ("con trưởng của Gaozu", "bị em trai Li Shimin giết").
- *Brewarrina Shire —located in→ New South Wales*: câu bằng chứng không nhắc "New South Wales" (tên nằm ở tiêu đề).
- *Tuzantla —country→ Mexican*: đuôi là tính từ. Theo quy ước của đề tài thì đây là lỗi NOT_ENTITY.

DocRED gán cả quan hệ *suy ra được*, còn cổng ghi của đề tài chỉ chấp nhận điều *nói thẳng*. Vì vậy phải lọc.
Lấy bộ ba có **đúng một câu bằng chứng và câu đó nhắc cả đầu lẫn đuôi**: dev + test còn **6.572 bộ ba**,
thuộc **38 quan hệ có từ 30 mẫu trở lên**.

**Phát hiện 4: phân bố lệch.** Trong 15.020 bộ ba có câu bằng chứng (dev + test), "located in the administrative
territorial entity" và "country" chiếm khoảng 40%. 25 quan hệ có dưới 30 mẫu. Cần lấy mẫu phân tầng theo quan hệ.

**Khả năng sinh lỗi có kiểm soát** (trên 15.020 bộ ba có bằng chứng; bộ ba sinh ra phải không có trong Re²-DocRED):

| Loại lỗi | Số bộ ba gốc sinh được | Ghi chú |
|---|---|---|
| Đảo chiều | 14.744 | Trừ quan hệ đối xứng (P26 vợ/chồng, P3373 anh chị em). Nhiều mẫu dễ, vì sai kiểu thực thể |
| Sai quan hệ | 15.011 (14.166 có quan hệ "gần nghĩa") | Chọn ngẫu nhiên thì dễ quá (vd. *Emily Maitlis —educated at→ BBC*). Nên dùng các cặp gần nghĩa: P131/P17/P276, P577/P585/P571, P161/P175, P1344/P607, P463/P54… |
| Sai thực thể | 13.754 (9.481 lấy thực thể ngay trong câu bằng chứng) | Mẫu khó và tự nhiên, vd. *James Paul Maher —date of death→ November 3, 1865* (ngày sinh) |
| Văn bản không nói, câu có nhắc cả hai | 351 | Hiếm nhưng rất khó |
| Văn bản không nói, câu chỉ nhắc đầu | 4.559 | Dễ |

Mẫu sinh thử: `samples_redocred.md`. Có một hiện tượng đáng chú ý: *George S. Patton —conflict→ Tunisian Campaign*
**đúng ngoài đời** nhưng câu bằng chứng không nói, nên theo nguyên lý của cổng vẫn là REJECT. Loại này đo đúng rủi ro
"critic dùng hiểu biết riêng".

**Trùng với đồ thị của đề tài:** chỉ 4 tiêu đề trùng với 1.839 đoạn HotpotQA. Cùng nguồn Wikipedia nhưng khác tài liệu,
nên không bị rò rỉ dữ liệu giữa hai benchmark.

## CoDEx

**Quy mô** (đúng như README): S 42 quan hệ / 2.034 thực thể; M 51 / 17.050; L 69 / 77.951.
S và M có mẫu âm khó do người xác nhận (M: 10.310 + 10.311).

**Phát hiện 5: bộ quan hệ khác hẳn.** CoDEx dùng 71 quan hệ, chỉ **40 trùng** với 96 quan hệ của DocRED.
31 quan hệ chỉ có ở CoDEx, trong đó **P106 occupation chiếm 35% bộ ba train của CoDEx-M** (64.345 / 185.584).

**Phát hiện 6: gần như không có văn bản bằng chứng.** Văn bản đi kèm chỉ là đoạn trích đầu bài Wikipedia của mỗi thực
thể, trung vị khoảng 480 ký tự (2–3 câu). Không có liên kết bộ ba ↔ câu. Đo thô bằng so khớp tên (cận dưới):

| CoDEx-M test | Đoạn trích của ĐẦU có câu nhắc tên ĐUÔI |
|---|---|
| Bộ ba đúng | 2.531 / 10.045 (25%) |
| Mẫu âm khó | 97 / 10.146 (1%) |

**Phát hiện 7: mẫu âm khó của CoDEx đo việc khác.** Chúng là bộ ba *nghe hợp lý nhưng sai ngoài đời*
(vd. *Henri Barbusse —country of citizenship→ Italy*, *Be Kind Rewind —cast member→ Will Smith*), tức kiểm tra sự thật.
Với một cổng dựa trên bằng chứng, các mẫu này gần như luôn **"văn bản không nói"**, nên là mẫu dễ.

**Một chỗ CoDEx vẫn có ích:** 75% bộ ba đúng mà văn bản không nhắc tới là **mẫu "đúng ngoài đời nhưng không có bằng
chứng"**. Theo nguyên lý của cổng, đáp án là REJECT. Một tập nhỏ loại này đo trực tiếp việc critic có lén dùng kiến thức
nền hay không, đúng rủi ro đã thấy ở agent (câu Bob Johnson, chi tiết "1928").

## Trả lời RQ0b

**Có, với Re-DocRED. Không, với CoDEx, nếu dùng làm benchmark chính.**

| Điều kiện | Re-DocRED + Re²-DocRED | CoDEx |
|---|---|---|
| 1. Mẫu dương có câu nói thẳng | Có, sau khi lọc: 6.572 bộ ba, 38 quan hệ | Không có liên kết câu; khoảng 25% có nhắc tên |
| 2. Sinh lỗi biết chắc là sai | Có, đủ cả 4 loại lỗi, kiểm tra bằng Re²-DocRED | Có mẫu âm khó, nhưng là lỗi sự thật, không phải lỗi bằng chứng |
| 3. Cùng bộ quan hệ | Trùng khít 96 | 40/71 |

## Đề xuất

1. **Benchmark Construction có kiểm soát lấy từ Re-DocRED** (dev + test):
   - Mẫu dương: bộ ba "nói thẳng" (1 câu, nhắc cả hai thực thể), **phân tầng theo quan hệ** (giới hạn số mẫu mỗi quan
     hệ), loại các đuôi là tính từ.
   - Mẫu âm: bốn loại lỗi, mỗi loại hai mức **dễ / khó** (khó = quan hệ gần nghĩa, thực thể cùng loại trong cùng câu,
     câu nhắc cả hai thực thể).
   - Bộ ba sinh ra chỉ được dùng khi **không có trong Re²-DocRED**.
   - **Kiểm tra tay** một mẫu nhỏ (khoảng 50) để ước lượng tỉ lệ đáp án sinh tự động bị sai.
   - Quy mô gợi ý: khoảng 500–1.000 mẫu.
2. **CoDEx: không dùng làm benchmark chính.** Tuỳ chọn: một tập nhỏ (khoảng 100–200 mẫu) "đúng ngoài đời nhưng không có
   bằng chứng" để đo việc critic dùng kiến thức nền.
3. **Bộ quan hệ: giữ 96 quan hệ**, vì trùng khít với Re-DocRED. Kèm định nghĩa từng quan hệ, và quy tắc "không có quan hệ
   diễn đạt đúng thì không ghi". Không cần hợp với bộ quan hệ của CoDEx nữa.
4. **Hai tập cho Construction:** tập tự nhiên từ agent (đo trong điều kiện thật) + tập có kiểm soát từ Re-DocRED (đo
   theo từng loại lỗi). Kết luận vững khi hai tập cho cùng xu hướng.

## Giới hạn của khảo sát

- Phép đo "đoạn trích có nhắc tên đuôi" của CoDEx là so khớp chuỗi thô, nên là **cận dưới** (bỏ sót cách gọi khác).
- Lọc "nói thẳng" của Re-DocRED dựa trên vị trí nhắc tên thực thể. Vẫn còn lọt bộ ba cần suy luận hoặc đuôi là tính từ,
  nên cần kiểm tra tay.
- Chưa đo độ khó thực tế của từng loại lỗi. Việc đó cần chạy critic trên tập sinh ra.
