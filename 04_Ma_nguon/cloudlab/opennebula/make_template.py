#!/usr/bin/env python3
"""Sinh nội dung VM template của OpenNebula (CONTEXT có START_SCRIPT_BASE64) từ start_script.sh.

Dùng:  python3 make_template.py --image ubuntu2204 --network minionenet --controller-ip 172.16.100.1 > quiz.tpl
Rồi:   onetemplate create quiz.tpl        (hoặc tạo bằng giao diện Sunstone, dán nội dung)
Tên image/network là GIẢ ĐỊNH: thay bằng tên thật trong bản cài của bạn (xem `oneimage list`, `onevnet list`).
"""
import argparse
import base64
import os


def make_template(image: str, network: str, controller_ip: str, script_path: str,
                  name: str = "quiz-web-template", memory: int = 1024, cpu: float = 1.0) -> str:
    with open(script_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    return f'''NAME = "{name}"
CPU = {cpu}
VCPU = 1
MEMORY = {memory}
DISK = [ IMAGE = "{image}" ]
NIC = [ NETWORK = "{network}" ]
GRAPHICS = [ TYPE = "VNC", LISTEN = "0.0.0.0" ]
CONTEXT = [
  NETWORK = "YES",
  SSH_PUBLIC_KEY = "$USER[SSH_PUBLIC_KEY]",
  CONTROLLER_IP = "{controller_ip}",
  START_SCRIPT_BASE64 = "{b64}" ]
'''


def main() -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--image", required=True)
    p.add_argument("--network", required=True)
    p.add_argument("--controller-ip", required=True)
    p.add_argument("--script", default=os.path.join(here, "start_script.sh"))
    p.add_argument("--memory", type=int, default=1024)
    a = p.parse_args()
    print(make_template(a.image, a.network, a.controller_ip, a.script, memory=a.memory), end="")


if __name__ == "__main__":
    main()
