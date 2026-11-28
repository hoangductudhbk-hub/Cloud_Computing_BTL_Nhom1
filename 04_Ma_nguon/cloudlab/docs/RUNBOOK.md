# Runbook: dựng và chạy đồ án trên OpenNebula (Windows 11 + VMware + Ubuntu 22.04)

> **Trạng thái kiểm thử (đọc trước).** Bản này viết lại theo những gì ĐÃ chạy thật ngày 27/11/2026 trên laptop tác giả (OpenNebula 7.2, KVM lồng trong VMware Workstation).
> - ĐÃ chạy thật: cài OpenNebula, tạo VM (GUI và API), VM ra Internet, VM tự cài ứng dụng và node_exporter, Prometheus tự phát hiện và tự gỡ VM, Nginx chia tải, autoscaler scale out và scale in (tải bằng `loadgen.py`; scale out lặp lại bằng JMeter), Grafana, JMeter chạy thử 20 giây (0 lỗi).
> - CHƯA kiểm chứng: dựng lại toàn bộ từ máy sạch theo đúng runbook này; báo cáo HTML của JMeter; chạy trên máy khác cấu hình khác. Ghi chú `(chưa kiểm chứng)` đánh dấu từng chỗ.
> - Nhánh OpenStack (`OpenStackBackend`) giữ lại làm dự phòng, KHÔNG được kiểm thử và không dùng trong bản demo.
> - Quy ước: lệnh nào cũng ghi rõ chạy ở đâu: **[Windows]** (PowerShell thường), **[Windows, quản trị]** (PowerShell Administrator), **[controller]** (SSH vào máy ảo Ubuntu), **[Trình duyệt]**.

## 0. Chuẩn bị máy
1. **[Windows, quản trị]** tắt tính năng ảo hóa của Windows chặn VT-x (VBS / Memory integrity), khởi động lại, kiểm tra bằng `msinfo32` thấy "Virtualization-based security: Not enabled". (Nếu công tắc Memory integrity trong giao diện không tắt được, dùng registry và `bcdedit` trong PowerShell Administrator.)
2. Cài VMware Workstation Pro. Tạo máy ảo Ubuntu Server 22.04 tên `controller`: nhiều vCPU, RAM tối thiểu 6 GB (VM con mỗi máy 1 GB), đĩa 60 GB, không dùng LVM, cài OpenSSH. **Đặt thư mục máy ảo ngoài OneDrive.** Bật `Virtualize Intel VT-x/EPT`, mạng NAT.
3. **[controller]** kiểm tra ảo hóa lồng: `sudo apt install -y cpu-checker && sudo kvm-ok` phải báo `KVM acceleration can be used`.

## 1. Việc 1: cài IaaS OpenNebula bằng miniONE (1a, 1b, 1c)
**Vì sao OpenNebula:** nhẹ hơn OpenStack nhiều, cài một lệnh, đủ chạy trên laptop.
1. **[controller]** tải miniONE theo hướng dẫn của OpenNebula (đường dẫn tải: xem tài liệu chính thức, chưa ghi cứng ở đây).
2. **[controller]** chạy: `sudo bash minione --version 7.2 --sunstone-port 8081`.
   - Lý do `--version 7.2`: bản miniONE mặc định (7.4) không hỗ trợ Ubuntu 22.04 (đã gặp lỗi "Checking distribution and version FAILED"); 7.2 thì có. Không dùng `--force`.
   - Lý do `--sunstone-port 8081`: nhường cổng 80 cho Nginx chia tải.
3. Xong sẽ in địa chỉ Sunstone và mật khẩu `oneadmin`. **Ghi mật khẩu vào nơi an toàn, không đưa vào mã nguồn.**
4. **[Trình duyệt]** mở `http://IP_controller:8081`, đăng nhập `oneadmin`. Đây là **GUI** (1c).
5. **[controller]** kiểm tra: `onehost list`, `onevnet list` (mạng ảo tên `vnet`, dải 172.16.100.x, NAT qua card mạng ra Internet = 1b).
6. Nạp image Ubuntu: `onemarketapp list | grep -i "ubuntu 22.04"` để xem ID, rồi `onemarketapp export ID_ANH ubuntu2204 --datastore default` (ID thật xem ở cột đầu; lần tác giả chạy là 58). Chờ `oneimage list` báo `rdy`.
7. Tạo VM thử từ Sunstone (Instantiate) rồi ping từ controller, kiểm tra VM ra Internet: đạt (1a, 1b). **API** (1c) là XML-RPC `http://localhost:2633/RPC2`, mã đã dùng `one.vmpool.info`, `one.template.instantiate`, `one.vm.info`, `one.vm.action`.

**Lưu ý xác thực (hay nhầm):**
- Công cụ dòng lệnh (`onevm`, `onetemplate`...) đọc `ONE_AUTH` là **đường dẫn file**: ghi `echo 'oneadmin:MAT_KHAU' > ~/.one_auth && chmod 600 ~/.one_auth` rồi `export ONE_AUTH=$HOME/.one_auth`. Thay `MAT_KHAU` bằng mật khẩu thật, không giữ dấu `<` `>`; dùng nháy đơn nếu mật khẩu có ký tự đặc biệt như `@`.
- Mã Python (`autoscaler`, `discovery`) đọc `ONE_AUTH` là **chuỗi** `user:password`. Vì vậy chạy Python bằng `ONE_AUTH="$(cat ~/.one_auth)" python3 ...` (đặt ngay trước lệnh, không export chung).

## 2. Đưa mã nguồn lên controller (C1)
1. **[Windows]** `scp "$env:USERPROFILE\Downloads\cloudlab_nop_v4b.zip" ductu@IP_controller:/home/ductu/` (đổi tên file và người dùng cho đúng máy bạn).
2. **[controller]** `sudo apt install -y unzip python3-venv python3-pip nginx`; `sudo mkdir -p /opt/cloudlab/run && sudo chown -R $USER:$USER /opt/cloudlab`; `unzip -o ~/cloudlab_nop_v4b.zip -d /opt/`.
3. **[controller]** `cd /opt/cloudlab && python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt && bash scripts/check_all.sh` => `37 passed, 1 skipped` (1 test cần Prometheus, chưa cài ở bước này).
4. Nếu `pip` báo `ReadTimeout` dù ping thông (đã gặp trên VMware NAT): `sudo sysctl -w net.ipv6.conf.all.disable_ipv6=1` và `sudo ip link set dev ens33 mtu 1400` (đổi `ens33` theo `ip -br link`), rồi cài lại. Hai thiết lập này mất khi khởi động lại.

## 3. Việc 2: giám sát tự động (2a, 2b)
**3.1 Template VM web (tự cài ứng dụng và node_exporter, 2a):**
1. **[controller]** phát file ứng dụng cho VM con: `cd /opt/cloudlab/app && nohup python3 -m http.server 8000 --bind 0.0.0.0 > /tmp/appserver.log 2>&1 &`; kiểm tra `curl -sI http://172.16.100.1:8000/app.py | head -1` => `200 OK` (172.16.100.1 là IP bridge của controller, xem `ip -4 addr show minionebr`).
2. **[controller]** `cd /opt/cloudlab && python3 opennebula/make_template.py --image ubuntu2204 --network vnet --controller-ip 172.16.100.1 --memory 1024 > /tmp/quiz.tpl` rồi `onetemplate create /tmp/quiz.tpl` (in `ID: 2`; số có thể khác, ghi lại làm `ONE_TEMPLATE_ID`).
3. Tạo VM bằng mã: `cd /opt/cloudlab && ONE_AUTH="$(cat ~/.one_auth)" ONE_TEMPLATE_ID=2 python3 -c "import sys; sys.path.insert(0,'autoscaler'); from backends import opennebula_from_env as f; print(f().create_instance())"`; `onevm list` đến khi `runn`; **chờ thêm 1 đến 6 phút** (script cài đặt qua mạng); kiểm tra `curl -s -m 5 http://IP_VM:8080/health` và `curl -s -m 5 http://IP_VM:9100/metrics | head -3`. Đạt: 2a.

**3.2 Prometheus tự phát hiện VM (2b):**
1. **[controller]** `sudo apt install -y prometheus && sudo systemctl disable --now prometheus`.
2. Chạy discovery liên tục: `cd /opt/cloudlab && nohup env ONE_AUTH="$(cat ~/.one_auth)" ONE_TEMPLATE_ID=2 python3 discovery/discovery.py --backend opennebula --out /opt/cloudlab/run/targets.json --interval 5 > /tmp/discovery.log 2>&1 &`.
3. Chạy Prometheus với cấu hình của nhóm: `nohup prometheus --config.file=/opt/cloudlab/prometheus/prometheus.yml --storage.tsdb.path=/tmp/prom-data --web.listen-address=0.0.0.0:9090 > /tmp/prometheus.log 2>&1 &`.
4. Kiểm tra: `curl -s 'http://localhost:9090/api/v1/query?query=up'` có VM với nhãn `vm_name`, giá trị `1`. Tạo thêm VM thì tự xuất hiện; xóa VM thì tự biến mất sau khoảng 20 giây (đã kiểm chứng cả hai chiều). Đạt: 2b.

## 4. Nginx chia tải và autoscaler (3b)
1. **[controller]** file upstream nằm trong thư mục dự án để autoscaler ghi được:
   `echo "include /opt/cloudlab/run/quiz_upstream.conf;" | sudo tee /etc/nginx/conf.d/00-include.conf`
   `printf 'upstream quiz_backend {\n    server IP_VM_DAU:8080;\n}\n' > /opt/cloudlab/run/quiz_upstream.conf` (thay `IP_VM_DAU` bằng IP VM web đầu tiên)
   `printf 'server {\n    listen 80 default_server;\n    location / {\n        proxy_pass http://quiz_backend;\n        proxy_set_header Host $host;\n    }\n}\n' | sudo tee /etc/nginx/conf.d/quiz.conf`
   `sudo rm -f /etc/nginx/sites-enabled/default && sudo nginx -t && sudo systemctl restart nginx`. **Dùng `restart`, không dùng `start`:** Nginx đã tự chạy sau `apt install`, `start` không nạp cấu hình mới (đã gặp lỗi trả 404).
2. Cho phép autoscaler gọi nginx không cần mật khẩu: `echo "ductu ALL=(root) NOPASSWD: /usr/sbin/nginx" | sudo tee /etc/sudoers.d/ductu-nginx && sudo chmod 440 /etc/sudoers.d/ductu-nginx` (đổi `ductu` theo tài khoản của bạn).
3. Chạy autoscaler (một dòng):
   `cd /opt/cloudlab && nohup env ONE_AUTH="$(cat ~/.one_auth)" ONE_TEMPLATE_ID=2 python3 autoscaler/autoscaler.py --backend opennebula --prometheus http://localhost:9090 --out 80 --in-threshold 20 --min 1 --max 2 --cooldown 120 --interval 15 --ready-timeout 600 --lb-conf /opt/cloudlab/run/quiz_upstream.conf --lb-test "sudo -n nginx -t" --lb-reload "sudo -n nginx -s reload" > /tmp/autoscaler.log 2>&1 &`
   - `--max 2` là **giả định** theo RAM laptop; `--ready-timeout 600` vì VM mới cần 80 giây đến vài phút mới sẵn sàng.

## 5. Việc 3: tạo tải và quan sát (3a, 3b)
- **Grafana (3a):** cài theo hướng dẫn chính thức của Grafana qua kho APT (`https://apt.grafana.com stable main`), `sudo systemctl enable --now grafana-server`; chép `grafana/provisioning/datasources/prometheus.yml` và `grafana/provisioning/dashboards/quiz.yml` vào `/etc/grafana/provisioning/...`, `grafana/dashboards/quiz-autoscale.json` vào `/var/lib/grafana/dashboards/` (chown `grafana`), restart; mở `http://IP_controller:3000/d/quiz-autoscale` (tài khoản `admin`).
- **JMeter (đã chạy thử, 0 lỗi):** cài Java `sudo apt install -y default-jre-headless`, tải JMeter 5.6.3 từ `archive.apache.org/dist/jmeter/binaries/`, rồi
  `~/apache-jmeter-5.6.3/bin/jmeter -n -t /opt/cloudlab/jmeter/quiz-load.jmx -Jhost=localhost -Jport=80 -Jthreads=60 -Jramp=60 -Jduration=600 -Jburn_ms=100 -l /tmp/jm_full.jtl -e -o ~/jm_report`. **Chạy một lần duy nhất**; kiểm tra trước bằng `pgrep -af ApacheJMeter.jar`. Thư mục `-o` phải chưa tồn tại.
- Phương án nhẹ hơn: `python3 scripts/loadgen.py --url http://localhost --threads 16 --duration 600 --burn-ms 100`.
- Diễn biến đã quan sát: CPU lên 100% rồi sau 1 đến 2 phút autoscaler tạo VM (`SCALE OUT`), VM sẵn sàng sau khoảng 80 giây; sau khi tải dừng, khoảng 4 đến 5 phút sau thì `SCALE IN`. Thời gian scale in dài do số liệu CPU cửa sổ 1 phút hạ chậm.

## 6. Kịch bản demo (nên tập 2 đến 3 lần)
1. Sunstone: cho thầy thấy IaaS và tạo VM bằng GUI; nói rõ API là XML-RPC (việc 1).
2. Prometheus `:9090/targets` và Grafana: VM xuất hiện tự động, không cấu hình tay (việc 2).
3. Chạy JMeter, mở Grafana, chờ `SCALE OUT` (xem `tail -f /tmp/autoscaler.log` và `onevm list`) (việc 3).
4. Dừng tải, chờ `SCALE IN`. **Cần 10 phút trở lên cho một vòng đầy đủ;** nên tập trước và có sẵn ảnh/video dự phòng.
Mẹo rút ngắn khi demo: hạ `--cooldown` xuống 60, `--interval` xuống 10.

## 7. Lỗi đã gặp thật và cách xử lý
| Triệu chứng | Nguyên nhân | Cách xử lý |
|---|---|---|
| `minione` báo `Checking distribution and version FAILED` | miniONE 7.4 không hỗ trợ Ubuntu 22.04 | dùng `--version 7.2` |
| VM mới `fail` ngay sau vài giây; log `/var/log/one/ID.log` ghi `Failed to find an available port: Address already in use` | cổng VNC 5900 + ID VM đang bị đường hầm console của Sunstone (`ssh -N -L ...`) chiếm | `sudo ss -ltnp \| grep 59`, tắt tiến trình `ssh` đó, `onevm recover --delete ID`, tạo lại. Không bấm Console khi đang tạo VM |
| `onetemplate`: `User couldn't be authenticated` | mật khẩu sai, thường do dán nguyên dấu `<` `>` | ghi lại `~/.one_auth` không có ngoặc |
| `ONE_AUTH file not present` | phiên SSH mới chưa đặt biến | `export ONE_AUTH=$HOME/.one_auth` |
| `pip` `ReadTimeout` dù ping thông | MTU hoặc IPv6 trên VMware NAT | mục 2 bước 4 |
| `curl http://localhost/health` trả 404 của nginx | dùng `systemctl start` khi Nginx đã chạy | `sudo systemctl restart nginx` |
| Prometheus `up=0` cho VM mới | script cài đặt trong VM chưa xong | chờ 1 đến 6 phút, kiểm tra `curl IP_VM:9100/metrics` |
| Autoscaler log `Số target UP (None) khác số máy sẵn sàng`: bỏ qua chu kỳ | số liệu Prometheus tạm thiếu | không cần làm gì, nó tự bỏ qua chu kỳ và chạy lại (hành vi an toàn) |
| Chạy trùng JMeter | gõ lệnh `nohup ... &` hai lần, lệnh có `rm -rf` | `pgrep -af ApacheJMeter.jar`, `kill -9` PID thấp nhất |
| Scale in rất chậm | CPU cửa sổ 1 phút hạ chậm, cần 2 chu kỳ thấp | chờ 4 đến 5 phút sau khi tải dừng |

## 8. Bật lại hệ thống sau khi khởi động lại controller (ĐÃ CHẠY ngày 28/11/2026)
Sau khi bật máy, `opennebula`, `nginx`, `grafana-server` tự lên; còn các việc sau phải làm tay vì chạy bằng `nohup`, và VM con ở trạng thái `poff`. Làm đúng thứ tự:
1. **[controller]** `export ONE_AUTH=$HOME/.one_auth; onevm resume 2` (đổi `2` thành ID VM web của bạn); `onevm list` đến khi `runn`. Ứng dụng trong VM tự chạy lại (đã kiểm chứng: `curl http://IP_VM:8080/health` trả `ok`), không cần cài lại.
2. Chạy lại máy chủ phát file (mục 3.1 bước 1), Prometheus (mục 3.2 bước 3), discovery (mục 3.2 bước 2) như cũ.
3. **Chờ CPU nhóm VM xuống dưới 20%** (VM vừa bật có thể ở mức khoảng 50% trong vài chục giây; ngày 28/11 con số là 50,9% rồi xuống 0,8% sau khoảng 1 phút) bằng truy vấn CPU ở mục 4, **rồi mới** chạy autoscaler (mục 4 bước 3) để tránh scale out nhầm.
4. Kiểm tra: `pgrep -af "prometheus --config|discovery.py|autoscaler.py|http.server"` phải ra 4 dòng; `curl -s http://localhost/health` trả `ok`.
Lưu ý: dữ liệu Prometheus để ở `/tmp/prom-data` nên **mất sau mỗi lần khởi động lại** (biểu đồ Grafana trống phần trước đó). Cần ảnh chụp trước khi khởi động lại.
Lỗi đã gặp: Prometheus của dự án thoát ngay với `bind: address already in use` ở cổng 9090 vì dịch vụ `prometheus` của gói apt tự chạy lại: đã xử lý bằng `sudo systemctl disable --now prometheus` (mục 3.2 bước 1 đã sửa).
Không bấm Console/VNC trên Sunstone trong lúc tạo VM (xem mục 7).
