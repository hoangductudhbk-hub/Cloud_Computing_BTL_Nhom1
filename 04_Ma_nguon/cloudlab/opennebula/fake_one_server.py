"""Server XML-RPC GIẢ mô phỏng một phần API OpenNebula, chỉ để kiểm thử mã gọi API.

LƯU Ý QUAN TRỌNG: định dạng trả về ở đây được viết theo tài liệu "XML-RPC API" của OpenNebula
(mỗi lời gọi trả về [thành công, dữ liệu hoặc lỗi, mã lỗi]; thông tin VM dạng XML). Đây KHÔNG phải
OpenNebula thật, nên test đạt chỉ chứng minh mã khớp với cách hiểu tài liệu, chưa chứng minh chạy được
trên bản cài thật.
"""
from __future__ import annotations

import threading
from xmlrpc.server import SimpleXMLRPCRequestHandler, SimpleXMLRPCServer

AUTH_ERR, NOT_EXISTS, ACTION_ERR = 0x0100, 0x0400, 0x0800


class FakeOpenNebula:
    def __init__(self, session="oneadmin:secret", boot_polls=0, hide_nic_in_pool=False):
        self.session = session
        self.boot_polls = boot_polls            # số lần one.vm.info/vmpool.info trước khi VM sang RUNNING
        self.hide_nic_in_pool = hide_nic_in_pool  # mô phỏng vmpool.info rút gọn TEMPLATE
        self.vms: dict[int, dict] = {}
        self.next_id = 0
        self.calls: list[tuple] = []
        self._server = None
        self._thread = None

    # --- định dạng XML ---
    def _vm_xml(self, vm, with_nic=True) -> str:
        nic = f"<NIC><IP>{vm['ip']}</IP></NIC>" if with_nic and vm["ip"] else ""
        return (f"<VM><ID>{vm['id']}</ID><NAME>{vm['name']}</NAME><STATE>{vm['state']}</STATE>"
                f"<LCM_STATE>{vm['lcm']}</LCM_STATE><STIME>{vm['stime']}</STIME><TEMPLATE>{nic}</TEMPLATE></VM>")

    def _advance(self, vm):
        if vm["state"] == 3 and vm["lcm"] != 3:
            vm["polls"] -= 1
            if vm["polls"] <= 0:
                vm["lcm"] = 3

    def _auth(self, session):
        return session == self.session

    # --- các hàm API (tên khớp phương thức XML-RPC) ---
    def template_instantiate(self, session, tid, name, hold, extra, persistent):
        self.calls.append(("one.template.instantiate", tid, name, hold, extra, persistent))
        if not self._auth(session):
            return [False, "Authentication failure", AUTH_ERR]
        self.next_id += 1
        vid = self.next_id
        self.vms[vid] = dict(id=vid, name=name or f"one-{vid}", state=3, lcm=2 if self.boot_polls else 3,
                             polls=self.boot_polls, ip=f"172.16.100.{10 + vid}", stime=1000 + vid)
        return [True, vid, 0]

    def vmpool_info(self, session, flag, start, end, state):
        self.calls.append(("one.vmpool.info", flag, start, end, state))
        if not self._auth(session):
            return [False, "Authentication failure", AUTH_ERR]
        for vm in self.vms.values():
            self._advance(vm)
        body = "".join(self._vm_xml(v, with_nic=not self.hide_nic_in_pool) for v in self.vms.values() if v["state"] != 6)
        return [True, f"<VM_POOL>{body}</VM_POOL>", 0]

    def vm_info(self, session, vid):
        self.calls.append(("one.vm.info", vid))
        if not self._auth(session):
            return [False, "Authentication failure", AUTH_ERR]
        vm = self.vms.get(vid)
        if vm is None or vm["state"] == 6:
            return [False, f"[VirtualMachineInfo] Error getting virtual machine [{vid}].", NOT_EXISTS]
        self._advance(vm)
        return [True, self._vm_xml(vm), 0]

    def vm_action(self, session, action, vid):
        self.calls.append(("one.vm.action", action, vid))
        if not self._auth(session):
            return [False, "Authentication failure", AUTH_ERR]
        vm = self.vms.get(vid)
        if vm is None:
            return [False, "not found", NOT_EXISTS]
        if action in ("terminate", "terminate-hard"):
            vm["state"] = 6   # DONE
            return [True, vid, 0]
        return [False, f"unknown action {action}", ACTION_ERR]

    # --- vòng đời server ---
    def start(self) -> str:
        class Quiet(SimpleXMLRPCRequestHandler):
            def log_message(self, *a):  # tắt log
                pass
        self._server = SimpleXMLRPCServer(("127.0.0.1", 0), requestHandler=Quiet, logRequests=False, allow_none=True)
        for name, fn in {
            "one.template.instantiate": self.template_instantiate,
            "one.vmpool.info": self.vmpool_info,
            "one.vm.info": self.vm_info,
            "one.vm.action": self.vm_action,
        }.items():
            self._server.register_function(fn, name)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return f"http://127.0.0.1:{self._server.server_address[1]}/RPC2"

    def stop(self):
        if self._server:
            self._server.shutdown()
            self._server.server_close()
