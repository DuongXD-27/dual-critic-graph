"""Hướng dẫn gán nhãn (dùng chung cho bảng tiếng Anh và tiếng Việt). Khớp với Phụ lục C của báo cáo.

Phiên bản ghi vào bảng gán nhãn để biết nhãn nào được gán theo hướng dẫn nào.
Bản trước (lượt thử nghiệm) bảo ACCEPT khi "câu nguồn của cạnh nói đúng điều câu hỏi cần", tức là xét cả câu văn sinh ra
cạnh — trái với quy ước 5b và với định nghĩa bằng chứng đã chốt. Bản này sửa lại và bỏ câu nguồn khỏi bảng.
"""
GUIDE_VERSION = "huong-dan-2026-12"

TRAV_GUIDE = [
    f"Hướng dẫn gán nhãn Traversal — phiên bản {GUIDE_VERSION} (khớp Phụ lục C của báo cáo).",
    "Mỗi dòng: agent đang đứng ở 'nut_hien_tai', đã đi 'duong_di', đã đọc các đoạn trong 'doan_da_doc', và cân nhắc"
    " đi theo 'canh_ung_vien'. Cột 'cac_canh_khac' là các cạnh khác agent cũng đang thấy ở trạng thái này.",
    "Đi theo một cạnh chỉ cho agent biết SỰ KIỆN CỦA CHÍNH CẠNH ĐÓ (đầu —quan hệ→ đuôi) và đưa agent tới nút đích."
    " Agent không thấy câu văn đã sinh ra cạnh, nên bảng không hiện câu đó (5b). Cột 'doan_nguon_cua_canh' chỉ là tên"
    " đoạn văn mà agent có thể đọc nếu muốn.",
    "Bạn biết đáp án đúng. Xét theo thứ tự:",
    "  1) STOP — mọi điều kiện của câu hỏi đã có bằng chứng trong SỰ KIỆN của các cạnh đã đi hoặc trong các đoạn đã"
    " đọc (toàn văn ở 'noi_dung_doan_da_doc'). Cạnh chỉ nhìn thấy mà chưa đi thì không tính (5d).",
    "  2) Chưa đủ: ACCEPT — sự kiện của cạnh là điều câu hỏi cần, hoặc nút đích là nơi chứa thông tin còn thiếu (5g).",
    "  3) Còn lại: REJECT — ví dụ: đi ngược lại đúng cạnh vừa đi (5c); sự kiện đã có sẵn (5e); nút đích là ngõ cụt hoặc"
    " thông tin còn thiếu nằm chỗ khác (5g); có cạnh khác ở cùng trạng thái nói thẳng điều cần (5h); đáp án là một mô tả"
    " mà cạnh chỉ cho một phần — khi đó hành động đúng là đọc đoạn văn (5h).",
    "Không chấm lại các bước trước: chỉ hỏi, đứng ở đây, cạnh này có đưa agent tới thông tin cần hay không (5c).",
    "Dòng chỉ quyết định được nhờ biết đáp án: ghi 'cần đáp án' vào 'ghi_chu' (5f). Không chắc: ghi lý do vào 'ghi_chu'.",
    "Gán ĐỘC LẬP: không xem nhãn của quy tắc, kết quả critic hay file traversal.jsonl; không nhờ trợ lý AI nêu nhãn.",
]

CONS_REASON_CODES = ("NOT_STATED", "NO_EVIDENCE", "WRONG_RELATION", "WRONG_DIRECTION", "WRONG_ENTITY", "NOT_ENTITY")

CONS_GUIDE = [
    f"Hướng dẫn gán nhãn Construction — phiên bản {GUIDE_VERSION}.",
    "Mỗi dòng: agent muốn GHI một cạnh ĐẦU —QUAN HỆ→ ĐUÔI (đọc: 'quan hệ của ĐẦU là ĐUÔI') kèm bằng chứng nó nộp."
    " Bằng chứng là các câu văn (của đoạn agent đã đọc), hoặc các cạnh có sẵn — với cạnh, chỉ xét SỰ KIỆN của cạnh"
    " (giống hệt những gì critic thấy), không xét câu văn đã sinh ra cạnh đó.",
    "Chỉ dựa vào bằng chứng trong dòng, không dùng hiểu biết riêng. Đọc định nghĩa quan hệ ở sheet 'quan_he'.",
    "Cột 'nhan': SUPPORTED — bằng chứng nói rõ đúng sự kiện: đúng đầu, đúng đuôi, đúng quan hệ, đúng chiều.",
    "            UNSUPPORTED — có thể đúng nhưng bằng chứng không nói đủ. WRONG — trái với bằng chứng hoặc bộ ba hỏng.",
    "Cột 'loai_loi' (BẮT BUỘC khi không SUPPORTED) — chọn một:",
    "  NOT_STATED (UNSUPPORTED): bằng chứng không nói, phải suy luận thêm, chỉ nói một phần, hoặc các cạnh không nối nhau.",
    "  NO_EVIDENCE (UNSUPPORTED): không có bằng chứng dùng được.",
    "  WRONG_RELATION (WRONG): bằng chứng nối hai thực thể bằng quan hệ khác (cousin → sibling); hoặc sự kiện mà không"
    " quan hệ nào diễn đạt được bị ép vào quan hệ gần nghĩa (nghề nghiệp ghi thành 'là một').",
    "  WRONG_DIRECTION (WRONG): đảo đầu và đuôi.   WRONG_ENTITY (WRONG): đầu hoặc đuôi không phải thực thể mà bằng chứng nói tới.",
    "  NOT_ENTITY (WRONG): đầu hoặc đuôi không phải thực thể/giá trị hợp lệ cho quan hệ (tính từ 'American' làm quốc gia).",
    "Quy ước cho ca khó:",
    "  C1 Hỗ trợ một phần ('từng học ở MIT' cho bộ ba 'tốt nghiệp từ MIT') → UNSUPPORTED / NOT_STATED.",
    "  C2 Câu dùng đại từ (He, She, It) trong đoạn văn về chính ĐẦU (tên đoạn ở đầu bằng chứng) → coi như nhắc tên ĐẦU.",
    "  C3 Đuôi là QUỐC GIA ('United States') mà câu dùng tính từ quốc tịch ('American poet') → chấp nhận được (SUPPORTED nếu"
    " phần còn lại khớp). Ngược lại, đuôi LÀ tính từ ('American') → WRONG / NOT_ENTITY.",
    "  C4 Bộ quan hệ không có thời gian: 'former CEO of X' đủ cho bộ ba 'chức vụ CEO của X'.",
    "  C5 Ghi trùng một cạnh đã có: các dòng này đã được bỏ khỏi bảng (hệ thống mới kiểm trùng trước khi gọi cổng).",
    "Nhãn cổng: SUPPORTED → ACCEPT; UNSUPPORTED, WRONG → REJECT.",
    "Gán ĐỘC LẬP: không xem kết quả critic, không nhờ trợ lý AI nêu nhãn. Không chắc: ghi lý do vào 'ghi_chu'.",
]
