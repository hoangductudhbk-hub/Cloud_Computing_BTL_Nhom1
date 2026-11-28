from lb import LoadBalancer, render_upstream


def test_render():
    assert "server 10.0.0.1:8080;" in render_upstream(["10.0.0.1"])
    assert "127.0.0.1:65535" in render_upstream([])


def test_write_only_when_changed(tmp_path):
    conf = tmp_path / "u.conf"
    lb = LoadBalancer(str(conf), test_cmd="true", reload_cmd="true")
    assert lb.apply(["10.0.0.1", "10.0.0.2"]) is True
    assert lb.apply(["10.0.0.2", "10.0.0.1"]) is False


def test_rollback_when_config_test_fails(tmp_path):
    conf = tmp_path / "u.conf"
    LoadBalancer(str(conf)).apply(["10.0.0.1"])
    before = conf.read_text()
    lb = LoadBalancer(str(conf), test_cmd="false", reload_cmd="echo SHOULD_NOT_RUN > " + str(tmp_path / "reloaded"))
    assert lb.apply(["10.0.0.1", "10.0.0.9"]) is False
    assert conf.read_text() == before                        # đã hoàn tác
    assert not (tmp_path / "reloaded").exists()              # không reload khi kiểm tra lỗi


def test_rollback_when_reload_fails(tmp_path):
    conf = tmp_path / "u.conf"
    LoadBalancer(str(conf)).apply(["10.0.0.1"])
    before = conf.read_text()
    assert LoadBalancer(str(conf), test_cmd="true", reload_cmd="false").apply(["10.0.0.5"]) is False
    assert conf.read_text() == before


def test_no_conf_path_is_noop():
    assert LoadBalancer(None).apply(["10.0.0.1"]) is False
