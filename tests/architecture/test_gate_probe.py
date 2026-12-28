def test_gate_probe_fails_on_purpose() -> None:
    # Probe for the required checks on main. This PR is never merged.
    raise AssertionError("gate probe: this test fails on purpose")
