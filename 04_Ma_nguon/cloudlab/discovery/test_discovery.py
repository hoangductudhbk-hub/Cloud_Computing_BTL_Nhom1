import json

from backends import Instance, MockBackend
from discovery import build_targets, sync_once, write_atomic


def test_only_running_with_ip():
    ins = [Instance("1", "quiz-web-1", "10.0.0.1", True), Instance("2", "quiz-web-2", "10.0.0.2", False),
           Instance("3", "quiz-web-3", None, True)]
    t = build_targets(ins)
    assert [x["targets"] for x in t] == [["10.0.0.1:9100"]]
    assert t[0]["labels"] == {"vm_id": "1", "vm_name": "quiz-web-1"}


def test_atomic_write_and_no_change(tmp_path):
    f = tmp_path / "t.json"
    assert write_atomic(str(f), [{"targets": ["a:1"]}]) is True
    assert write_atomic(str(f), [{"targets": ["a:1"]}]) is False
    assert not (tmp_path / "t.json.tmp").exists()
    assert json.loads(f.read_text()) == [{"targets": ["a:1"]}]


def test_api_failure_keeps_old_file(tmp_path):
    f = tmp_path / "t.json"
    be = MockBackend(2)
    assert sync_once(be, str(f)) is True
    before = f.read_text()

    def boom():
        raise ConnectionError("mất kết nối")
    be.list_instances = boom
    assert sync_once(be, str(f)) is None
    assert f.read_text() == before                      # target cũ vẫn còn


def test_deleted_vm_disappears(tmp_path):
    f = tmp_path / "t.json"
    be = MockBackend(2)
    sync_once(be, str(f))
    be.delete_instance(be.instances[-1])
    sync_once(be, str(f))
    assert len(json.loads(f.read_text())) == 1
