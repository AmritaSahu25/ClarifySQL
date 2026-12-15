from app.services.request_limits import RequestLimits


def test_visitor_and_shared_limits_expire():
    now = [0]
    limits = RequestLimits(lambda: now[0])
    assert all(limits.admit("a") for _ in range(3))
    assert not limits.admit("a")
    assert all(limits.admit("b") for _ in range(2))
    assert not limits.admit("c")
    now[0] = 600
    for i in range(45):
        now[0] += 61
        assert limits.admit(str(i))
    assert not limits.admit("new")
    now[0] = 86400
    assert limits.admit("new")
