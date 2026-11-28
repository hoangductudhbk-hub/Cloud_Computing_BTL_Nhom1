"""Kiểm thử OpenNebulaBackend với server XML-RPC GIẢ (xem fake_one_server.py về giới hạn)."""
import pytest

from backends import OpenNebulaBackend, OpenNebulaError
from fake_one_server import FakeOpenNebula


@pytest.fixture
def one():
    fake = FakeOpenNebula(session="oneadmin:secret")
    url = fake.start()
    yield fake, url
    fake.stop()


def backend(url, session="oneadmin:secret", **kw):
    return OpenNebulaBackend(url, session, template_id=7, **kw)


def test_create_calls_instantiate_with_documented_params(one):
    fake, url = one
    inst = backend(url, extra_template='CONTEXT=[X="1"]').create_instance()
    name = fake.vms[int(inst.id)]["name"]
    # (tên, template_id, vm name, hold=False, extra_template, persistent=False) theo tài liệu one.template.instantiate
    assert fake.calls[-1] == ("one.template.instantiate", 7, name, False, 'CONTEXT=[X="1"]', False)
    assert name.startswith("quiz-web-") and inst.running is False


def test_list_filters_by_prefix_and_parses_running(one):
    fake, url = one
    b = backend(url)
    fake.template_instantiate("oneadmin:secret", 7, "quiz-web-1", False, "", False)
    fake.template_instantiate("oneadmin:secret", 7, "other-vm", False, "", False)
    got = b.list_instances()
    assert [i.name for i in got] == ["quiz-web-1"]
    assert got[0].running is True and got[0].ip == "172.16.100.11"
    assert fake.calls[-1][:2] == ("one.vmpool.info", -2) and fake.calls[-1][2:] == (-1, -1, -1)


def test_not_running_until_lcm_running():
    fake = FakeOpenNebula(boot_polls=2)
    url = fake.start()
    try:
        b = backend(url)
        inst = b.create_instance()
        assert b.get_instance(inst.id).running is False      # đang boot
        assert b.get_instance(inst.id).running is True       # sau vài lần hỏi
    finally:
        fake.stop()


def test_ip_falls_back_to_vm_info_when_pool_is_trimmed():
    fake = FakeOpenNebula(hide_nic_in_pool=True)
    url = fake.start()
    try:
        b = backend(url)
        b.create_instance()
        got = b.list_instances()
        assert got[0].ip == "172.16.100.11"                  # lấy được nhờ one.vm.info
        assert any(c[0] == "one.vm.info" for c in fake.calls)
    finally:
        fake.stop()


def test_delete_uses_terminate_and_vm_disappears(one):
    fake, url = one
    b = backend(url)
    inst = b.create_instance()
    b.delete_instance(inst)
    assert fake.calls[-1] == ("one.vm.action", "terminate", int(inst.id))
    assert b.list_instances() == []
    assert b.get_instance(inst.id) is None                   # NO_EXISTS => None


def test_wrong_credentials_raise_clear_error(one):
    _, url = one
    with pytest.raises(OpenNebulaError) as e:
        backend(url, session="oneadmin:wrong").list_instances()
    assert e.value.code == 0x0100 and "Authentication" in str(e.value)


def test_unknown_action_error_surfaces(one):
    fake, url = one
    b = backend(url, terminate_action="bogus")
    inst = b.create_instance()
    with pytest.raises(OpenNebulaError) as e:
        b.delete_instance(inst)
    assert e.value.code == 0x0800
