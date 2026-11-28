"""Test logic co giãn: ngưỡng, cooldown, min/max, chờ sẵn sàng, rút Nginx trước khi xoá."""
from autoscaler import Config, State, decide, step, wait_ready
from backends import MockBackend
from lb import LoadBalancer

CFG = Config(cooldown_seconds=60, breach_samples=2, min_instances=1, max_instances=2, drain_seconds=0, ready_timeout=30)
ok_health = lambda ip, port, path: True
no_sleep = lambda s: None


def run(cpus, backend=None, cfg=CFG, dt=15, lb=None, health=ok_health, ready_count_override=None):
    be = backend or MockBackend(1)
    lb = lb or LoadBalancer(None)
    st, t, acts = State(), 1000.0, []
    it = iter(cpus)
    for _ in cpus:
        acts.append(step(be, cfg, st, t, lb, lambda n: next(it), health, no_sleep))
        t += dt
    return be, acts


# ---- decide() ----
def test_no_data_does_nothing():
    be, acts = run([None, None, None])
    assert acts == [None] * 3 and len(be.instances) == 1


def test_needs_consecutive_breaches():
    _, acts = run([90, 50, 90, 50])
    assert acts == [None] * 4


def test_boundaries_inclusive():
    cfg = Config(cooldown_seconds=0, breach_samples=1, max_instances=3)
    assert decide(80.0, 1, cfg, State(), 1000) == "out"      # >= 80
    assert decide(20.0, 2, cfg, State(), 1000) == "in"       # <= 20
    assert decide(50.0, 2, cfg, State(), 1000) is None


def test_scale_out_after_two_breaches():
    be, acts = run([90, 90])
    assert acts == [None, "out"] and len(be.instances) == 2


def test_cooldown_blocks_next_action():
    cfg = Config(cooldown_seconds=60, breach_samples=1, min_instances=1, max_instances=3, drain_seconds=0)
    be, acts = run([90, 90, 90, 90], cfg=cfg)               # 4 chu kỳ x 15s = 45s < 60s cooldown
    assert acts.count("out") == 1 and len(be.instances) == 2


def test_respects_max_and_min():
    cfg = Config(cooldown_seconds=0, breach_samples=1, min_instances=1, max_instances=2, drain_seconds=0)
    be, _ = run([95] * 5, cfg=cfg)
    assert len(be.instances) == 2
    be, _ = run([5] * 5, backend=MockBackend(2), cfg=cfg)
    assert len(be.instances) == 1


# ---- chờ sẵn sàng và Nginx ----
def test_new_vm_not_added_to_lb_until_healthy(tmp_path):
    conf = tmp_path / "up.conf"
    lb = LoadBalancer(str(conf))
    cfg = Config(cooldown_seconds=0, breach_samples=1, max_instances=2, drain_seconds=0, ready_timeout=30)
    be = MockBackend(1, boot_polls=2)
    calls = {"n": 0}

    def health(ip, port, path):            # máy "khỏe" từ lần hỏi thứ 3
        calls["n"] += 1
        return calls["n"] >= 3

    st = State()
    act = step(be, cfg, st, 1000.0, lb, lambda n: 95, health, no_sleep)
    assert act == "out" and calls["n"] >= 3
    assert conf.read_text().count("server 10.0.0.") == 2     # cả hai máy đã vào Nginx


def test_unhealthy_vm_never_added(tmp_path):
    conf = tmp_path / "up.conf"
    lb = LoadBalancer(str(conf))
    clock = iter(range(0, 1000, 5))
    cfg = Config(cooldown_seconds=0, breach_samples=1, max_instances=2, drain_seconds=0, ready_timeout=20)
    be = MockBackend(1)
    inst = None

    def never(ip, port, path):
        return False

    st = State()
    # mô phỏng wait_ready quá hạn bằng đồng hồ giả
    import autoscaler as A
    orig = A.wait_ready
    A.wait_ready = lambda b, i, c, h, s: orig(b, i, c, h, s, clock=lambda: next(clock), poll=1)
    try:
        act = step(be, cfg, st, 1000.0, lb, lambda n: 95, never, no_sleep)
    finally:
        A.wait_ready = orig
    assert act == "out-failed"
    assert conf.read_text().count("server 10.0.0.") == 1     # máy lỗi KHÔNG vào Nginx


def test_scale_in_removes_from_lb_before_delete(tmp_path):
    conf = tmp_path / "up.conf"
    events = []

    class Spy(MockBackend):
        def delete_instance(self, inst):
            events.append(("delete", conf.read_text()))      # chụp nội dung Nginx tại lúc xoá
            super().delete_instance(inst)

    cfg = Config(cooldown_seconds=0, breach_samples=1, min_instances=1, max_instances=2, drain_seconds=0)
    be = Spy(2)
    st = State()
    act = step(be, cfg, st, 1000.0, LoadBalancer(str(conf)), lambda n: 5, ok_health, no_sleep)
    assert act == "in"
    assert events and events[0][1].count("server 10.0.0.") == 1   # lúc xoá, máy bị xoá đã rời Nginx
    assert be.deleted == ["mock-2"]                                # xoá máy mới nhất


def test_skip_when_machine_not_ready():
    be = MockBackend(1, boot_polls=5)
    be.create_instance()                                   # có máy đang khởi tạo
    be.instances[0].running = True
    acts = []
    cfg = Config(cooldown_seconds=0, breach_samples=1, max_instances=5, drain_seconds=0)
    st = State()
    acts.append(step(be, cfg, st, 1000.0, LoadBalancer(None), lambda n: 99, ok_health, no_sleep))
    assert acts == [None] and len(be.instances) == 2       # không tạo thêm khi còn máy chưa sẵn sàng


def test_metrics_gap_blocks_decision():
    be, acts = run([None, None])
    assert acts == [None, None]


def test_wait_ready_returns_none_when_instance_vanishes():
    be = MockBackend(1)
    inst = be.create_instance()
    be.instances = [i for i in be.instances if i.id != inst.id]
    assert wait_ready(be, inst, CFG, ok_health, no_sleep) is None
