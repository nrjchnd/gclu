import pytest
import runner


@pytest.mark.parametrize("runtime", ["janus", "freeswitch", "unknown"])
def test_unavailable_runtime_fails_before_loading(monkeypatch, runtime):
    def unexpected_load():
        raise AssertionError("must not load a library for an unavailable runtime")
    monkeypatch.setitem(runner.DRIVER_REGISTRY, "core", unexpected_load)
    with pytest.raises(ValueError, match="Unsupported runtime"):
        runner.run_suite(runtime=runtime)
