# Bài tập lớn Điện toán đám mây – Nhóm 1

**Triển khai hệ thống điện toán đám mây trên nền IaaS OpenNebula, tích hợp giám sát tự động (Prometheus, Grafana) và tự động co giãn máy ảo (Auto Scaling)**

Môn học: Điện toán đám mây – Thạc sĩ CNTT, Đại học Bách khoa Hà Nội.
Nhóm 1: Cao Tiến Khải (nhóm trưởng), Nguyễn Quang Tiến, Hoàng Đức Tư, Nguyễn Văn Nam.

> Mã nguồn và tài liệu phục vụ học tập. Vai trò từng thành viên trong báo cáo là đề xuất, chưa phải phân công chính thức.

## 1. Bài toán

Một dịch vụ web bất kỳ (thi trực tuyến, tra cứu, đăng ký…) có lúc tải tăng vọt, có lúc rất vắng. Số máy ảo cố định thì tải vọt làm CPU bão hòa, phản hồi chậm hoặc sập; lúc vắng thì máy chạy rỗng, lãng phí. Đề tài trả lời bốn câu hỏi bằng thực nghiệm trên IaaS mã nguồn mở chạy ngay trên laptop:

1. Hệ thống có tự thêm máy ảo khi CPU ≥ 80%?
2. Có tự bớt máy ảo khi CPU ≤ 20%?
3. Dịch vụ có giữ không lỗi trong lúc co giãn?
4. Máy ảo mới có tự được giám sát, không cấu hình tay?

## 2. Kiến trúc và luồng dữ liệu

```
JMeter ──HTTP──▶ Nginx :80 ──▶ VM quiz-web (Flask :8080, Node Exporter :9100)
                    ▲                         │ CPU
                    │ cập nhật upstream       ▼
              autoscaler ◀──PromQL── Prometheus ◀── discovery.py ◀── API OpenNebula
                    │                         │
                    └── API XML-RPC ──▶ OpenNebula (tạo/xoá VM)     Grafana (biểu đồ)
```

Vòng điều khiển: Prometheus đo CPU mỗi 5 s → autoscaler (chu kỳ 15 s) so với ngưỡng → gọi API OpenNebula tạo hoặc xoá VM → Nginx chia tải cho các VM sẵn sàng → VM mới tự được giám sát.

## 3. Đối chiếu yêu cầu của đề

| Mã | Yêu cầu | Cách đáp ứng | Thư mục chính |
|---|---|---|---|
| 1a | Tạo máy ảo bằng IaaS mã nguồn mở | OpenNebula 7.2 (miniONE), VM KVM | `04_Ma_nguon/cloudlab/opennebula/` |
| 1b | VM ra Internet | Mạng ảo NAT | tài liệu cài đặt |
| 1c | Có giao diện và API | Sunstone :8081, XML-RPC :2633 | `autoscaler/backends.py` |
| 2a | Agent giám sát tự triển khai khi tạo VM | `START_SCRIPT` trong CONTEXT | `opennebula/start_script.sh` |
| 2b | Số liệu tự được thu, không cấu hình tay | discovery + Prometheus `file_sd` | `discovery/`, `prometheus/` |
| 3a | Tạo tải, thấy trên giám sát | JMeter, Grafana | `jmeter/`, `grafana/` |
| 3b | Tự scale out/in theo ngưỡng qua API | autoscaler | `autoscaler/` |

## 4. Cấu trúc kho

| Thư mục | Nội dung |
|---|---|
| `01_Bao_cao/` | Báo cáo PowerPoint (có video thuyết minh ở slide 7), báo cáo Word, video mp4 dự phòng |
| `02_Huong_dan_cai_dat/` | Hướng dẫn cài đặt và chạy từng bước, có ảnh minh chứng (Word) |
| `03_Mo_ta_bo_ma_nguon/` | Mô tả từng thư mục, từng file mã nguồn (Word) |
| `04_Ma_nguon/cloudlab/` | Mã nguồn: `app/`, `autoscaler/`, `discovery/`, `opennebula/`, `prometheus/`, `grafana/`, `jmeter/`, `scripts/`, `simulation/`, `cloud-init/`, `docs/` |
| `06_Dang_ky_de_tai/` | Đề xuất đề tài (Word) |
| `07_Chay_lai_demo/` | Hướng dẫn chạy lại demo và trả lời câu hỏi (Word) |

## 5. Chạy kiểm thử nhanh

Chỉ cần Python 3.10+; không cần OpenNebula.

```bash
# [Máy bất kỳ có Python] Cài thư viện kiểm thử.
cd 04_Ma_nguon/cloudlab
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

# [Cùng máy] Chạy toàn bộ kiểm thử tự động (kỳ vọng: 37 đạt, 1 bỏ qua vì cần Prometheus thật).
bash scripts/check_all.sh
```

## 6. Triển khai đầy đủ

Môi trường nhóm đã chạy: laptop Windows 11 (Core i5-1340P, RAM 16 GB), VMware Workstation, máy ảo `controller` Ubuntu 22.04 (6 vCPU, 8 GB RAM, 60 GB) bật ảo hóa lồng, OpenNebula 7.2 cài bằng miniONE. Các bước chi tiết có kèm ảnh nằm trong:

- `02_Huong_dan_cai_dat/Huong_dan_cai_dat_va_chay.docx`
- `07_Chay_lai_demo/Chay_lai_demo.docx` (khởi động lại demo sau khi tắt máy)
- `04_Ma_nguon/cloudlab/docs/HUONG_DAN_TRIEN_KHAI.md`, `RUNBOOK.md`

Tóm tắt thứ tự: cài VMware và máy ảo controller → cài OpenNebula 7.2 (`--version 7.2`, bản 7.4 không hỗ trợ Ubuntu 22.04) → nạp image Ubuntu 22.04 và tạo template VM bằng `opennebula/make_template.py` → bật `discovery.py` và Prometheus → cấu hình Nginx → chạy `autoscaler.py` → cài Grafana, JMeter và chạy tải.

> Lưu ý: mật khẩu và thông tin đăng nhập **không** nằm trong kho này. Cấu hình thông tin đăng nhập OpenNebula bằng biến môi trường trên máy của bạn.

## 7. Kết quả đã đo trên môi trường của nhóm

| Chỉ tiêu | Kết quả |
|---|---|
| Số chu trình co giãn quan sát được | 3 lần scale out và 3 lần scale in |
| VM mới nhận tải sau lệnh tạo | khoảng 80 s |
| JMeter (40 luồng, tăng dần 30 s, giữ 180 s, 100 ms/yêu cầu) | 8.125 yêu cầu, 0 lỗi, phản hồi trung bình 614 ms |
| Scale in sau khi tải dừng | từ 75 s đến khoảng 4,5 phút |
| Kiểm thử tự động | 37 đạt, 1 bỏ qua |

## 8. Hạn chế, chưa kiểm chứng

- Tối đa 2 VM (do RAM laptop); ngưỡng 80/20% theo ví dụ của đề, còn số mẫu liên tiếp (2), cooldown (120 s) và tối đa 2 VM là **giả định của nhóm**.
- **Chưa kiểm chứng:** dựng lại từ máy sạch theo tài liệu; chu trình co giãn sạch sau khi khởi động lại; so sánh độ trễ trước/sau scale out; lặp đủ nhiều lần để có thống kê.
- Tiến trình `nohup` không tự chạy lại sau khởi động; dữ liệu Prometheus lưu ở thư mục tạm; chỉ một nút OpenNebula.
- Video minh họa là hoạt hình mô tả cơ chế; giá trị CPU trong video chỉ để minh họa, số đo thật nằm trong báo cáo.

## 9. Nguồn tham khảo và giấy phép thành phần dùng lại

OpenNebula 7.2 và miniONE (docs.opennebula.io, github.com/OpenNebula/minione); Prometheus và Node Exporter 1.8.1 (prometheus.io); Grafana 13.3.2 (grafana.com/docs); Nginx (nginx.org); Apache JMeter 5.6.3 (jmeter.apache.org); Flask, Gunicorn, requests, pytest; thư viện chuẩn `xmlrpc.client` của Python.

Giọng đọc AI trong video: mô hình Piper `vi_VN-vais1000` (dữ liệu VAIS-1000, giấy phép CC BY 4.0) chạy bằng sherpa-onnx, chuyển sang giọng nam bằng pyworld (WORLD vocoder). Công cụ AI (Claude) hỗ trợ viết mã và tài liệu *(nhóm cần xác nhận cách ghi)*; nhóm tự chạy, kiểm thử và sửa.
