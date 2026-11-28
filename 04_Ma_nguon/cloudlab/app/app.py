"""Ứng dụng thi trắc nghiệm trực tuyến (không lưu trạng thái).

Mục đích trong đồ án: là "nội dung" nhận tải từ JMeter để kích hoạt co giãn.
- Không lưu trạng thái trong máy ảo => thêm/bớt máy ảo phía sau cân bằng tải an toàn.
- /api/burn mô phỏng xử lý tốn CPU (chấm bài phức tạp) để dễ tạo tải thấy rõ trên giám sát.
"""
import hashlib
import json
import os
import socket
import time

from flask import Flask, jsonify, request

app = Flask(__name__)

QUESTIONS = [
    {"id": 1, "q": "IaaS cung cấp gì cho người dùng?",
     "options": ["Phần mềm hoàn chỉnh", "Máy ảo, mạng, lưu trữ", "Nền tảng chạy mã"], "answer": 1},
    {"id": 2, "q": "Co giãn (elasticity) nghĩa là gì?",
     "options": ["Tự tăng/giảm tài nguyên theo tải", "Mua thêm máy thật", "Sao lưu dữ liệu"], "answer": 0},
    {"id": 3, "q": "Scale out là gì?",
     "options": ["Tăng cấu hình một máy", "Thêm máy mới", "Giảm số máy"], "answer": 1},
    {"id": 4, "q": "Định lý CAP gồm?",
     "options": ["Consistency, Availability, Partition tolerance", "Cost, Access, Performance", "Cache, API, Proxy"], "answer": 0},
    {"id": 5, "q": "MapReduce chia việc thành hai pha nào?",
     "options": ["Map và Reduce", "Read và Write", "Build và Deploy"], "answer": 0},
]


@app.get("/health")
def health():
    return jsonify(status="ok", host=socket.gethostname())


@app.get("/api/quiz")
def quiz():
    # Không trả đáp án
    public = [{k: v for k, v in item.items() if k != "answer"} for item in QUESTIONS]
    return jsonify(host=socket.gethostname(), questions=public)


@app.post("/api/submit")
def submit():
    body = request.get_json(silent=True) or {}
    answers = body.get("answers", {})
    score = sum(1 for item in QUESTIONS if answers.get(str(item["id"])) == item["answer"])
    return jsonify(host=socket.gethostname(), score=score, total=len(QUESTIONS))


@app.get("/api/burn")
def burn():
    """Tốn CPU có kiểm soát: ?ms=50 => ~50ms tính toán băm."""
    ms = max(0, min(int(request.args.get("ms", "50")), 2000))
    end = time.perf_counter() + ms / 1000.0
    h = b"seed"
    n = 0
    while time.perf_counter() < end:
        h = hashlib.sha256(h).digest()
        n += 1
    return jsonify(host=socket.gethostname(), iterations=n, ms=ms)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
