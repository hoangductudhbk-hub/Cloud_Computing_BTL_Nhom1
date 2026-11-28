# Hướng dẫn triển khai từng bước (OpenNebula, chạy trên laptop)

Cách dùng: làm lần lượt từng BƯỚC. Mỗi bước có **Lệnh**, **Kết quả đúng** và **Nếu sai**. Bản này cập nhật ngày 27/11/2026 theo những gì đã chạy thật trên laptop tác giả. Lệnh đầy đủ, gọn hơn nằm ở `docs/RUNBOOK.md`.

Nhãn: **[ĐÃ CHẠY]** = đã chạy thật và có bằng chứng; **[CHƯA KIỂM CHỨNG]** = chưa chạy lại, cần xác nhận khi làm lại.
Mỗi khối lệnh ghi rõ chạy ở đâu: **[Windows]**, **[controller]** (SSH vào máy ảo Ubuntu), **[Trình duyệt]**, **[VMware]**.

## Mô hình [ĐÃ CHẠY]
Laptop Windows 11 (16 GB RAM) -> VMware Workstation -> **1 VM Ubuntu 22.04 ("controller", 8 GB RAM)** chạy OpenNebula 7.2, Nginx, Prometheus, Grafana, discovery, autoscaler. OpenNebula tạo các **VM con Ubuntu** (web quiz, 1 GB RAM, 1 vCPU) BÊN TRONG controller bằng KVM lồng. Tối đa 2 VM web (giả định theo RAM).

---
## GIAI ĐOẠN A. Kiểm tra máy

### A1. Bật ảo hóa lồng cho VM controller [ĐÃ CHẠY]
1. **[Windows]** Windows chiếm VT-x sẽ làm KVM lồng không chạy: tắt Core isolation > Memory integrity, tắt Hyper-V/Virtual Machine Platform, khởi động lại. `msinfo32` phải thấy "Virtualization-based security: Not enabled".
2. **[VMware]** tạo máy Ubuntu Server 22.04: nhiều vCPU, **8 GB RAM**, 60 GB đĩa, mạng **NAT**, **không để thư mục máy ảo trong OneDrive**. Trước khi bật máy: Settings > Processors > tích **Virtualize Intel VT-x/EPT or AMD-V/RVI**. Cài OpenSSH server.

### A2. Kiểm tra KVM (CỔNG QUYẾT ĐỊNH) [ĐÃ CHẠY]
**[controller]** mục đích: kiểm tra CPU ảo có hỗ trợ ảo hóa lồng.
```
sudo apt update && sudo apt install -y cpu-checker && sudo kvm-ok
```
Đúng: in `KVM acceleration can be used`. Sai: quay lại A1 bước 1; nếu vẫn sai thì dừng, dùng máy khác.

### A3. Snapshot [VMware] `A-xong-KVM-ok`.

---
## GIAI ĐOẠN B. Cài IaaS (yêu cầu 1a, 1b, 1c)

### B1. Cài OpenNebula bằng miniONE [ĐÃ CHẠY]
**[controller]** mục đích: cài OpenNebula 7.2 một nút, Sunstone ở cổng 8081 để nhường cổng 80 cho Nginx.
```
sudo bash minione --version 7.2 --sunstone-port 8081
```
- Tải file `minione` từ trang phát hành của OpenNebula (đường dẫn tải cụ thể: [CHƯA KIỂM CHỨNG] trong tài liệu này).
- **Phải dùng `--version 7.2`:** bản mặc định 7.4 báo `Checking distribution and version FAILED` trên Ubuntu 22.04. Không dùng `--force`.
- Cuối quá trình in địa chỉ Sunstone và mật khẩu `oneadmin`: **chép lại**, không đưa vào mã nguồn.

### B2. Đăng nhập GUI (1c) [ĐÃ CHẠY]
**[Trình duyệt]** `http://IP_controller:8081`, tài khoản `oneadmin`. Chụp màn hình.

### B3. Xem tài nguyên miniONE đã tạo [ĐÃ CHẠY]
**[controller]** mục đích: ghi lại tên mạng ảo và tên image để dùng ở bước C3.
```
onehost list; onevnet list; oneimage list
```
Mạng ảo tên `vnet`, dải 172.16.100.x. Host phải ở trạng thái `on`.

### B4. Image Ubuntu 22.04 [ĐÃ CHẠY]
**[controller]** mục đích: tìm ID image Ubuntu 22.04 trong marketplace rồi nạp về datastore.
```
onemarketapp list | grep -i "ubuntu 22.04"
onemarketapp export ID_ANH ubuntu2204 --datastore default
oneimage list
```
ID_ANH lấy ở cột đầu (máy tác giả là 58; máy khác có thể khác). Chờ `oneimage list` báo `rdy`.

### B5. Tạo VM bằng tay (1a) [ĐÃ CHẠY]
**[Trình duyệt]** Sunstone > Instantiate từ image/template, chờ RUNNING. Chụp màn hình.

### B6. VM ra Internet (1b) [ĐÃ CHẠY]
Từ VM (SSH hoặc console): `ping -c 3 8.8.8.8`; `curl -sI https://example.com | head -1`. Sai: kiểm tra NAT trên controller, `sudo iptables -t nat -S | grep -i masq`, và cầu `minionebr`.

### B7. API (1c) [ĐÃ CHẠY]
API là XML-RPC `http://localhost:2633/RPC2`. Mã dự án dùng `one.vmpool.info`, `one.template.instantiate`, `one.vm.info`, `one.vm.action`.

**Hai cách đặt `ONE_AUTH` khác nhau (hay nhầm):**
- Công cụ dòng lệnh (`onevm`...): `ONE_AUTH` là **đường dẫn file**. Tạo file: `echo 'oneadmin:MAT_KHAU' > ~/.one_auth && chmod 600 ~/.one_auth`, rồi `export ONE_AUTH=$HOME/.one_auth`. Không để dấu `<` `>` quanh mật khẩu.
- Mã Python của dự án: `ONE_AUTH` là **chuỗi** `user:password`. Chạy bằng `ONE_AUTH="$(cat ~/.one_auth)" python3 ...`.

Snapshot [VMware] `B-xong-IaaS`.

---
## GIAI ĐOẠN C. Mã nguồn và VM web tự có giám sát (2a)

### C1. Đưa mã lên controller [ĐÃ CHẠY]
1. **[Windows]** `scp "$env:USERPROFILE\Downloads\TEN_FILE.zip" ductu@IP_controller:/home/ductu/`
2. **[controller]**
```
sudo apt install -y unzip python3-venv python3-pip nginx
sudo mkdir -p /opt/cloudlab/run && sudo chown -R $USER:$USER /opt/cloudlab
unzip -o ~/TEN_FILE.zip -d /opt/
cd /opt/cloudlab && python3 -m venv .venv && . .venv/bin/activate
pip install PyYAML && pip install -r requirements.txt --default-timeout=200 --retries 10
bash scripts/check_all.sh
```
Đúng: `37 passed, 1 skipped` (1 test bỏ qua vì cần Prometheus).
Nếu `pip` báo `ReadTimeout` dù ping thông: **[controller]** `sudo sysctl -w net.ipv6.conf.all.disable_ipv6=1` và `sudo ip link set dev ens33 mtu 1400` (tên card xem bằng `ip -br link`), rồi cài lại. Mất khi khởi động lại.

### C2. Phát file app.py cho VM con [ĐÃ CHẠY]
**[controller]** mục đích: mở máy chủ web tạm ở cổng 8000 để VM con tải `app.py`.
```
cd /opt/cloudlab/app && nohup python3 -m http.server 8000 --bind 0.0.0.0 > /tmp/appserver.log 2>&1 &
curl -sI http://172.16.100.1:8000/app.py | head -1
```
Đúng: `HTTP/1.0 200 OK`. (172.16.100.1 là IP cầu `minionebr`: `ip -4 addr show minionebr`.)

### C3. Tạo template VM web [ĐÃ CHẠY]
**[controller]** mục đích: sinh file template có kèm script khởi động, rồi đăng ký vào OpenNebula.
```
cd /opt/cloudlab
python3 opennebula/make_template.py --image ubuntu2204 --network vnet --controller-ip 172.16.100.1 --memory 1024 > /tmp/quiz.tpl
onetemplate create /tmp/quiz.tpl
```
In ra `ID: 2`: ghi lại làm `ONE_TEMPLATE_ID`.

### C4. Tạo thử 1 VM web bằng API [ĐÃ CHẠY]
**[controller]** mục đích: tạo VM bằng mã Python (đúng cách autoscaler sẽ tạo).
```
cd /opt/cloudlab && ONE_AUTH="$(cat ~/.one_auth)" ONE_TEMPLATE_ID=2 python3 -c "import sys; sys.path.insert(0,'autoscaler'); from backends import opennebula_from_env as f; print(f().create_instance())"
onevm list
```
Chờ `runn`, rồi **chờ thêm 1 đến 6 phút** (lần đầu 3 đến 6 phút, các lần sau khoảng 80 giây vì VM tự cài gói). Kiểm tra: `curl -s -m 5 http://IP_VM:8080/health` và `curl -s -m 5 http://IP_VM:9100/metrics | head -3`. Đúng: cả hai trả kết quả => **2a đạt**.

**Lỗi đã gặp:** VM chuyển `fail` ngay, log `/var/log/one/ID.log` ghi `Failed to find an available port: Address already in use`: cổng VNC (5900 + ID VM) bị đường hầm console của Sunstone chiếm. Cách xử lý: `sudo ss -ltnp | grep 59`, tắt tiến trình `ssh -N -L` đó, `onevm recover --delete ID`, tạo lại. **Đừng mở Console Sunstone khi đang tạo VM.**

---
## GIAI ĐOẠN D. Giám sát tự động (2b)

### D1. Cài Prometheus [ĐÃ CHẠY]
**[controller]** mục đích: cài Prometheus rồi chạy bằng cấu hình của dự án (tự đọc danh sách máy từ `targets.json`).
```
sudo apt install -y prometheus && sudo systemctl disable --now prometheus
nohup prometheus --config.file=/opt/cloudlab/prometheus/prometheus.yml --storage.tsdb.path=/tmp/prom-data --web.listen-address=0.0.0.0:9090 > /tmp/prometheus.log 2>&1 &
```

### D2. Chạy discovery [ĐÃ CHẠY]
**[controller]** mục đích: cứ 5 giây ghi danh sách VM đang chạy ra `targets.json` cho Prometheus.
```
cd /opt/cloudlab && nohup env ONE_AUTH="$(cat ~/.one_auth)" ONE_TEMPLATE_ID=2 python3 discovery/discovery.py --backend opennebula --out /opt/cloudlab/run/targets.json --interval 5 > /tmp/discovery.log 2>&1 &
sleep 8; cat /opt/cloudlab/run/targets.json
```
Đúng: thấy IP VM web. Mở `http://IP_controller:9090/targets`: target `quiz-vms` ở trạng thái **UP**, không sửa cấu hình tay. Tạo thêm VM thì tự xuất hiện; xóa VM thì tự biến mất sau khoảng 20 giây => **2b đạt**. Snapshot [VMware] `D-xong-giam-sat`.

### D3. Grafana [ĐÃ CHẠY]
Cài theo kho APT chính thức của Grafana, `sudo systemctl enable --now grafana-server`. Dùng cấu hình sẵn trong dự án (không tạo tay): chép `grafana/provisioning/datasources/prometheus.yml` và `grafana/provisioning/dashboards/quiz.yml` vào `/etc/grafana/provisioning/datasources/` và `/etc/grafana/provisioning/dashboards/`; chép `grafana/dashboards/quiz-autoscale.json` vào `/var/lib/grafana/dashboards/` (chủ sở hữu `grafana`); `sudo systemctl restart grafana-server`. Mở `http://IP_controller:3000/d/quiz-autoscale` (tài khoản `admin`).

---
## GIAI ĐOẠN E. Nginx, tải và co giãn tự động (3a, 3b)

### E1. Nginx cân bằng tải [ĐÃ CHẠY]
**[controller]** mục đích: Nginx chia tải sang các VM web, danh sách máy nằm trong file mà autoscaler tự ghi.
```
echo "include /opt/cloudlab/run/quiz_upstream.conf;" | sudo tee /etc/nginx/conf.d/00-include.conf
printf 'upstream quiz_backend {\n    server IP_VM_DAU:8080;\n}\n' > /opt/cloudlab/run/quiz_upstream.conf
printf 'server {\n    listen 80 default_server;\n    location / {\n        proxy_pass http://quiz_backend;\n        proxy_set_header Host $host;\n    }\n}\n' | sudo tee /etc/nginx/conf.d/quiz.conf
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl restart nginx
curl -s http://localhost/health
```
Thay `IP_VM_DAU` bằng IP VM web đầu tiên. **Dùng `restart` chứ không dùng `start`**, vì Nginx đã chạy sẵn sau `apt install` (đã gặp lỗi trả 404).

### E2. Chạy autoscaler [ĐÃ CHẠY]
**[controller]** mục đích: cho phép autoscaler gọi `nginx` không cần gõ mật khẩu.
```
echo "ductu ALL=(root) NOPASSWD: /usr/sbin/nginx" | sudo tee /etc/sudoers.d/ductu-nginx && sudo chmod 440 /etc/sudoers.d/ductu-nginx
```
**[controller]** mục đích: chạy autoscaler nền (ngưỡng 80/20, tối thiểu 1, tối đa 2 VM, chờ 120 giây giữa hai lần co giãn). `--max 2` là giả định theo RAM.
```
cd /opt/cloudlab && nohup env ONE_AUTH="$(cat ~/.one_auth)" ONE_TEMPLATE_ID=2 python3 autoscaler/autoscaler.py --backend opennebula --prometheus http://localhost:9090 --out 80 --in-threshold 20 --min 1 --max 2 --cooldown 120 --interval 15 --ready-timeout 600 --lb-conf /opt/cloudlab/run/quiz_upstream.conf --lb-test "sudo -n nginx -t" --lb-reload "sudo -n nginx -s reload" > /tmp/autoscaler.log 2>&1 &
```

### E3. Tạo tải (3a) [ĐÃ CHẠY]
**[controller]** mục đích: tạo tải CPU bằng JMeter 5.6.3 chạy không giao diện (3 phút, 40 luồng). Chạy **một lần duy nhất**, thư mục `-o` phải chưa tồn tại.
```
nohup ~/apache-jmeter-5.6.3/bin/jmeter -n -t /opt/cloudlab/jmeter/quiz-load.jmx -Jhost=localhost -Jport=80 -Jthreads=40 -Jramp=30 -Jduration=180 -Jburn_ms=100 -l /tmp/jm_run2.jtl -e -o ~/jm_report2 > /tmp/jm_run2.log 2>&1 &
```
Cài JMeter: `sudo apt install -y default-jre-headless`, tải JMeter 5.6.3 từ `archive.apache.org/dist/jmeter/binaries/`. Phương án nhẹ hơn: `python3 scripts/loadgen.py --url http://localhost --threads 16 --duration 600 --burn-ms 100`.

### E4. Quan sát scale out/in (3b) [ĐÃ CHẠY]
- **[controller]** `tail -f /tmp/autoscaler.log` thấy `SCALE OUT cpu=...` khi CPU >= 80% trong 2 chu kỳ liên tiếp; `onevm list` có thêm VM; Prometheus có 2 target UP; upstream Nginx có 2 server.
- Dừng tải: thấy `SCALE IN`, VM bị xóa, còn 1 server.
- Số đo thật (27/11/2026): VM mới sẵn sàng sau khoảng 73 đến 80 giây kể từ lúc tạo; scale in sau khi dừng tải lần lượt khoảng 4,5 phút, 2 phút và 75 giây (chưa giải thích được sự khác nhau). Lần JMeter 3 phút: 8125 yêu cầu, 0 lỗi, trung bình 614 ms, 45 yêu cầu/giây.
- Quan sát cần nói thật trong báo cáo: khi tải cao cả hai VM đều chạm 100% CPU với max 2 VM; chưa có số đo so sánh độ trễ trước và sau scale out.
- Snapshot [VMware] `E-xong-scale-in-out`.

---
## GIAI ĐOẠN F. Lưu ý vận hành
- **[ĐÃ CHẠY 28/11/2026]** Sau khi khởi động lại controller: `opennebula`, `nginx`, `grafana-server` tự lên; VM con ở trạng thái `poff` (bật lại bằng `onevm resume ID`, ứng dụng trong VM tự chạy lại); Prometheus, discovery, autoscaler và `http.server` **mất hết** vì chạy bằng `nohup`. Làm lại theo thứ tự: resume VM, C2 (http.server), D1 (Prometheus), D2 (discovery), chờ CPU nhóm VM dưới 20% rồi mới E2 (autoscaler). Chi tiết ở mục 8 của `RUNBOOK.md`. Dữ liệu Prometheus ở `/tmp/prom-data` mất sau mỗi lần khởi động lại. Hai thiết lập IPv6 và MTU ở C1 cũng mất [CHƯA KIỂM CHỨNG lại, chỉ cần khi `pip` timeout].
- Trước buổi demo: chạy thử 2 đến 3 lần cả vòng; một vòng đầy đủ (tăng và giảm) mất 6 đến 10 phút.
- Dọn dẹp: `onevm terminate --hard ID`. Hỏng nặng: quay lại snapshot VMware gần nhất.
