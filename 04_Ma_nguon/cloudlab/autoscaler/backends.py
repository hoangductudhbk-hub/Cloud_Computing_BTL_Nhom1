"""Các backend IaaS cho autoscaler và discovery.

Giao diện chung (mọi backend đều có):
  list_instances() -> list[Instance]     máy ảo thuộc nhóm ứng dụng (theo tiền tố tên)
  create_instance() -> Instance          yêu cầu IaaS tạo 1 máy (chưa chắc đã chạy xong)
  get_instance(id)  -> Instance | None   lấy trạng thái mới nhất của 1 máy
  delete_instance(Instance)              yêu cầu IaaS xoá máy

Instance.running = True khi IaaS báo máy đã chạy (với OpenNebula: STATE=ACTIVE và LCM_STATE=RUNNING).
"""
from __future__ import annotations

import base64
import itertools
import os
import time
import xml.etree.ElementTree as ET
import xmlrpc.client
from dataclasses import dataclass


@dataclass
class Instance:
    id: str
    name: str
    ip: str | None = None
    running: bool = True
    created: float = 0.0


# ----------------------------------------------------------------------------
# Giả lập trong bộ nhớ (dùng cho test, không cần IaaS)
# ----------------------------------------------------------------------------
class MockBackend:
    def __init__(self, initial: int = 1, boot_polls: int = 0, name_prefix: str = "quiz-web-"):
        self._seq = itertools.count(1)
        self._clock = itertools.count(1)
        self.prefix = name_prefix
        self.boot_polls = boot_polls          # số lần hỏi trạng thái trước khi máy mới "chạy"
        self._pending: dict[str, int] = {}
        self.instances: list[Instance] = []
        self.deleted: list[str] = []
        for _ in range(initial):
            inst = self.create_instance()
            inst.running = True
            self._pending.pop(inst.id, None)

    def list_instances(self) -> list[Instance]:
        for i in self.instances:
            self._tick(i)
        return list(self.instances)

    def create_instance(self) -> Instance:
        n = next(self._seq)
        inst = Instance(id=f"mock-{n}", name=f"{self.prefix}{n}", ip=f"10.0.0.{10 + n}",
                        running=self.boot_polls == 0, created=float(next(self._clock)))
        if self.boot_polls:
            self._pending[inst.id] = self.boot_polls
        self.instances.append(inst)
        return inst

    def _tick(self, inst: Instance) -> None:
        if inst.id in self._pending:
            self._pending[inst.id] -= 1
            if self._pending[inst.id] <= 0:
                inst.running = True
                del self._pending[inst.id]

    def get_instance(self, inst_id: str) -> Instance | None:
        for i in self.instances:
            if i.id == inst_id:
                self._tick(i)
                return i
        return None

    def delete_instance(self, inst: Instance) -> None:
        self.deleted.append(inst.id)
        self.instances = [i for i in self.instances if i.id != inst.id]


# ----------------------------------------------------------------------------
# OpenNebula qua XML-RPC (chỉ dùng thư viện chuẩn xmlrpc.client)
# Tham chiếu: tài liệu "XML-RPC API" của OpenNebula (one.template.instantiate,
# one.vmpool.info, one.vm.info, one.vm.action).
# ----------------------------------------------------------------------------
class OpenNebulaError(RuntimeError):
    def __init__(self, message: str, code: int = -1):
        super().__init__(f"OpenNebula lỗi 0x{code:04x}: {message}" if code >= 0 else message)
        self.code = code


STATE_ACTIVE = 3        # STATE của VM: ACTIVE
LCM_RUNNING = 3         # LCM_STATE: RUNNING  (GIẢ ĐỊNH: cần đối chiếu bảng LCM_STATE của đúng phiên bản)


class OpenNebulaBackend:
    def __init__(self, endpoint: str, session: str, template_id: int,
                 name_prefix: str = "quiz-web-", extra_template: str = "",
                 filter_flag: int = -2, terminate_action: str = "terminate",
                 proxy=None, timeout: float = 15.0):
        """session có dạng "user:password" (hoặc token); KHÔNG ghi cứng trong mã, lấy từ biến môi trường."""
        if proxy is None:
            import socket
            socket.setdefaulttimeout(timeout)
            proxy = xmlrpc.client.ServerProxy(endpoint)
        self.proxy = proxy
        self.session = session
        self.template_id = int(template_id)
        self.prefix = name_prefix
        self.extra_template = extra_template
        self.filter_flag = filter_flag        # -2: mọi VM, -3: VM của user hiện tại (theo tài liệu one.vmpool.info)
        self.terminate_action = terminate_action

    # --- gọi API và kiểm tra cờ thành công ---
    def _call(self, method: str, *args):
        res = getattr(self.proxy, method)(self.session, *args)
        if not res[0]:
            raise OpenNebulaError(str(res[1]), int(res[2]) if len(res) > 2 else -1)
        return res[1]

    @staticmethod
    def _parse_vm(vm: ET.Element) -> Instance:
        state = int(vm.findtext("STATE", "-1"))
        lcm = int(vm.findtext("LCM_STATE", "-1"))
        ip = vm.findtext("TEMPLATE/NIC/IP")
        created = float(vm.findtext("STIME", "0") or 0)
        return Instance(id=vm.findtext("ID", ""), name=vm.findtext("NAME", ""), ip=ip,
                        running=(state == STATE_ACTIVE and lcm == LCM_RUNNING), created=created)

    def _fill_ip(self, inst: Instance) -> Instance:
        # vmpool.info có thể rút gọn TEMPLATE => nếu thiếu IP thì hỏi riêng one.vm.info
        if inst.running and not inst.ip:
            root = ET.fromstring(self._call("one.vm.info", int(inst.id)))
            inst.ip = root.findtext("TEMPLATE/NIC/IP")
        return inst

    def list_instances(self) -> list[Instance]:
        xml = self._call("one.vmpool.info", self.filter_flag, -1, -1, -1)   # -1,-1: mọi ID; -1: mọi trạng thái trừ DONE
        out = []
        for vm in ET.fromstring(xml).findall("VM"):
            if vm.findtext("NAME", "").startswith(self.prefix):
                out.append(self._fill_ip(self._parse_vm(vm)))
        return sorted(out, key=lambda i: (i.created, i.name))

    def get_instance(self, inst_id: str) -> Instance | None:
        try:
            root = ET.fromstring(self._call("one.vm.info", int(inst_id)))
        except OpenNebulaError as e:
            if e.code == 0x0400:   # NO_EXISTS
                return None
            raise
        return self._parse_vm(root)

    def create_instance(self) -> Instance:
        name = f"{self.prefix}{int(time.time())}"
        # tham số: template_id, tên, hold=false, extra_template, persistent=false
        vm_id = self._call("one.template.instantiate", self.template_id, name, False, self.extra_template, False)
        return Instance(id=str(vm_id), name=name, ip=None, running=False, created=time.time())

    def delete_instance(self, inst: Instance) -> None:
        self._call("one.vm.action", self.terminate_action, int(inst.id))


def opennebula_from_env(name_prefix: str = "quiz-web-") -> OpenNebulaBackend:
    return OpenNebulaBackend(
        endpoint=os.environ.get("ONE_XMLRPC", "http://localhost:2633/RPC2"),
        session=os.environ["ONE_AUTH"],                  # "user:password"
        template_id=int(os.environ["ONE_TEMPLATE_ID"]),
        name_prefix=name_prefix,
    )


# ----------------------------------------------------------------------------
# OpenStack (phương án dự phòng, giữ từ bản 1, CHƯA kiểm thử với OpenStack thật)
# ----------------------------------------------------------------------------
class OpenStackBackend:
    def __init__(self, name_prefix: str = "quiz-web-", cloud: str | None = None):
        import openstack  # import muộn: máy không cài vẫn chạy được backend khác

        self.prefix = name_prefix
        self.conn = openstack.connect(cloud=cloud or os.environ.get("OS_CLOUD"))
        self.image, self.flavor, self.network = os.environ["QUIZ_IMAGE"], os.environ["QUIZ_FLAVOR"], os.environ["QUIZ_NETWORK"]
        self.key_name = os.environ.get("QUIZ_KEYPAIR")
        with open(os.environ.get("QUIZ_USERDATA", "cloud-init/user-data.yaml"), encoding="utf-8") as f:
            self.user_data = f.read()

    @staticmethod
    def _ip(server):
        for addrs in (server.addresses or {}).values():
            for a in addrs:
                if a.get("OS-EXT-IPS:type") == "fixed":
                    return a["addr"]
        return None

    def _to_inst(self, s) -> Instance:
        return Instance(id=s.id, name=s.name, ip=self._ip(s), running=(s.status == "ACTIVE"))

    def list_instances(self):
        return sorted((self._to_inst(s) for s in self.conn.compute.servers(details=True)
                       if s.name.startswith(self.prefix) and s.status in ("ACTIVE", "BUILD")), key=lambda i: i.name)

    def get_instance(self, inst_id):
        s = self.conn.compute.find_server(inst_id, ignore_missing=True)
        return self._to_inst(self.conn.compute.get_server(s.id)) if s else None

    def create_instance(self):
        s = self.conn.compute.create_server(
            name=f"{self.prefix}{int(time.time())}",
            image_id=self.conn.image.find_image(self.image, ignore_missing=False).id,
            flavor_id=self.conn.compute.find_flavor(self.flavor, ignore_missing=False).id,
            networks=[{"uuid": self.conn.network.find_network(self.network, ignore_missing=False).id}],
            key_name=self.key_name,
            user_data=base64.b64encode(self.user_data.encode()).decode(),
        )
        return Instance(id=s.id, name=s.name, running=False)

    def delete_instance(self, inst):
        self.conn.compute.delete_server(inst.id)
