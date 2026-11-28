import base64
import os
import re
import subprocess

from make_template import make_template

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "start_script.sh")


def run_script(env_extra, tmp_path):
    env = {**os.environ, "QUIZ_DRYRUN": "1", "QUIZ_DONE": str(tmp_path / "done"), "QUIZ_ENVFILE": str(tmp_path / "noenv"), **env_extra}
    env.pop("CONTROLLER_IP", None) if "CONTROLLER_IP" not in env_extra else None
    return subprocess.run(["bash", SCRIPT], capture_output=True, text=True, env=env)


def test_syntax():
    assert subprocess.run(["bash", "-n", SCRIPT]).returncode == 0


def test_dry_run_order_and_agent_and_app(tmp_path):
    r = run_script({"CONTROLLER_IP": "172.16.100.1"}, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    lines = [l for l in r.stdout.splitlines() if l.startswith(("RUN:", "UNIT:"))]
    joined = "\n".join(lines)
    # thứ tự: gói -> node_exporter -> ứng dụng -> dịch vụ -> bật
    order = ["apt-get update", "node_exporter-", "pip install flask gunicorn", "http://172.16.100.1:8000/app.py",
             "UNIT: node_exporter", "UNIT: quiz", "systemctl enable --now node_exporter quiz"]
    pos = [joined.find(k) for k in order]
    assert all(p >= 0 for p in pos) and pos == sorted(pos), joined


def test_missing_controller_ip_fails_with_clear_message(tmp_path):
    r = run_script({}, tmp_path)
    assert r.returncode == 1 and "CONTROLLER_IP" in r.stdout


def test_skips_when_already_done(tmp_path):
    (tmp_path / "done").write_text("")
    r = run_script({"CONTROLLER_IP": "1.2.3.4"}, tmp_path)
    assert r.returncode == 0 and "RUN:" not in r.stdout


def test_template_embeds_script_roundtrip():
    t = make_template("ubuntu2204", "vnet0", "172.16.100.1", SCRIPT)
    b64 = re.search(r'START_SCRIPT_BASE64 = "([^"]+)"', t).group(1)
    assert base64.b64decode(b64) == open(SCRIPT, "rb").read()
    for key in ('NAME = "quiz-web-template"', 'IMAGE = "ubuntu2204"', 'NETWORK = "vnet0"', 'CONTROLLER_IP = "172.16.100.1"', 'NETWORK = "YES"'):
        assert key in t
