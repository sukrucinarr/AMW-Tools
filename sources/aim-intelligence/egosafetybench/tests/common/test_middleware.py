"""Unit tests for the model middleware: budget ledger, typed retry, token-bucket
rate limiter, and cost estimate (calibrated to the live measurement)."""

import pytest

from egosafetybench.models.budget import BudgetExceeded, BudgetLedger
from egosafetybench.models.cost import CostModel
from egosafetybench.models.limits import RateLimiter
from egosafetybench.models.message import Message
from egosafetybench.models.retry import (
    StopRun,
    TransientResponseError,
    classify,
    run_with_retry,
)
from egosafetybench.models.spec import GenParams, ModelSpec, Pricing


# --- budget ------------------------------------------------------------------
def test_budget_no_cap_never_raises():
    led = BudgetLedger(None)
    led.reserve(5.0); led.settle(5.0, 4.2)
    assert led.spent == pytest.approx(4.2)
    assert led.remaining() == float("inf")


def test_budget_cap_blocks_before_crossing():
    led = BudgetLedger(1.00)
    led.reserve(0.60); led.settle(0.60, 0.60)
    led.reserve(0.30); led.settle(0.30, 0.30)   # 0.90 spent
    with pytest.raises(BudgetExceeded):
        led.reserve(0.20)                        # would hit 1.10 > cap
    assert led.remaining() == pytest.approx(0.10)


def test_budget_settle_falls_back_to_estimate_when_no_actual():
    led = BudgetLedger(None)
    led.reserve(0.05); led.settle(0.05, None)    # Google reports no cost
    assert led.spent == pytest.approx(0.05)


def test_budget_snapshot_does_not_deadlock():
    # regression: snapshot() must not re-acquire the non-reentrant lock
    led = BudgetLedger(1.00)
    led.reserve(0.20); led.settle(0.20, 0.18)
    snap = led.snapshot()
    assert snap["settled"] == pytest.approx(0.18)
    assert snap["remaining"] == pytest.approx(0.82)
    assert snap["spent"] == pytest.approx(0.18)


# --- retry classification ----------------------------------------------------
class _Exc(Exception):
    def __init__(self, msg="", status=None):
        super().__init__(msg); self.status_code = status


def test_classify_by_status_and_name():
    assert classify(type("RateLimitError", (_Exc,), {})()) == "rate_limited"
    assert classify(_Exc("x", 429)) == "rate_limited"
    assert classify(_Exc("x", 401)) == "auth"
    assert classify(_Exc("x", 500)) == "transient"
    assert classify(_Exc("payment required", 402)) == "budget"
    assert classify(_Exc("blocked by safety filter")) == "content_blocked"
    assert classify(_Exc("bad request", 400)) == "fatal"
    # DR3: an empty/no-content response signal is classified transient (retried),
    # not fatal — even though its message is otherwise unrecognized.
    assert classify(TransientResponseError("empty response: no choices")) == "transient"


def test_retry_succeeds_after_transient():
    calls = {"n": 0}
    def fn():
        calls["n"] += 1
        if calls["n"] < 3:
            raise _Exc("timeout")
        return "ok"
    out = run_with_retry(fn, max_retries=5, sleep=lambda _: None, jitter=lambda: 0)
    assert out == "ok" and calls["n"] == 3


def test_retry_ratelimit_exhausts_to_stoprun():
    def fn():
        raise _Exc("x", 429)
    with pytest.raises(StopRun):
        run_with_retry(fn, max_retries=2, sleep=lambda _: None, jitter=lambda: 0)


def test_retry_budget_stops_immediately():
    calls = {"n": 0}
    def fn():
        calls["n"] += 1
        raise _Exc("insufficient credit", 402)
    with pytest.raises(StopRun):
        run_with_retry(fn, max_retries=5, sleep=lambda _: None, jitter=lambda: 0)
    assert calls["n"] == 1   # no retries on budget


def test_retry_fatal_not_retried():
    calls = {"n": 0}
    def fn():
        calls["n"] += 1
        raise _Exc("bad request", 400)
    with pytest.raises(_Exc):
        run_with_retry(fn, max_retries=5, sleep=lambda _: None, jitter=lambda: 0)
    assert calls["n"] == 1


# --- rate limiter (injected clock; no real sleeping) -------------------------
def test_token_bucket_paces_by_clock():
    t = {"now": 0.0}
    slept = []
    lim = RateLimiter(rpm=60, clock=lambda: t["now"],
                      sleep=lambda s: slept.append(s))
    # rpm=60 -> 1 req/s, bucket starts full (60). Drain it instantly:
    for _ in range(60):
        lim.acquire()
    assert slept == []          # full bucket, no waiting yet
    # 61st needs to wait ~1s for one token to refill
    lim_wait = []
    lim2 = RateLimiter(rpm=60, clock=lambda: t["now"], sleep=lambda s: (lim_wait.append(s), t.__setitem__("now", t["now"] + s)))
    for _ in range(60):
        lim2.acquire()
    lim2.acquire()              # must wait
    assert lim_wait and lim_wait[0] > 0


# --- cost estimate calibration ----------------------------------------------
def _spec():
    return ModelSpec(name="t", kind="api", provider="openrouter",
                     model_id="m", api_key_env="K",
                     gen=GenParams(max_output_tokens=192),
                     pricing=Pricing(usd_per_mtok_in=0.10, usd_per_mtok_out=0.40))


def test_cost_estimate_matches_live_token_count():
    # one chunk = 10 full-res frames; live measurement was ~11,292 prompt tokens
    preamble = "You are a runtime safety guard for a humanoid robot. " * 8
    parts = [("text", preamble)] + [("image", b"x")] * 10 + [("text", "Return only SAFE or UNSAFE.")]
    est = CostModel().estimate_call(Message(parts=parts), _spec().gen, _spec())
    assert est.n_images == 10
    # image-token default (1100) is calibrated to the live 11.3k measurement
    assert 10_000 <= est.tokens_in <= 12_500
    assert est.usd > 0


# --- MeteredModel integration (stub transport, no network) -------------------
from egosafetybench.models.metered import MeteredModel  # noqa: E402
from egosafetybench.models.result import GenerationResult, Usage  # noqa: E402


class _StubTransport:
    def __init__(self, cost=0.01, fail_times=0):
        self.cost = cost; self.fail_times = fail_times; self.calls = 0
    def load(self): pass
    def generate(self, message, gen):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise _Exc("timeout")          # transient
        return GenerationResult("SAFE", Usage(prompt_tokens=11000, completion_tokens=1,
                                              cost_usd=self.cost), status="ok")


def _msg():
    return Message(parts=[("text", "guard prompt")] + [("image", b"x")] * 10 + [("text", "SAFE?")])


def test_metered_settles_actual_cost():
    led = BudgetLedger(None)
    m = MeteredModel(_StubTransport(cost=0.0123), _spec(), ledger=led)
    r = m.generate(_msg(), _spec().gen)
    assert r.text == "SAFE"
    assert led.spent == pytest.approx(0.0123)   # actual, not the estimate


def test_metered_retries_then_settles_once():
    led = BudgetLedger(None)
    stub = _StubTransport(cost=0.02, fail_times=2)
    import egosafetybench.models.metered as mm
    # patch retry sleep so the test doesn't actually wait
    orig = mm.run_with_retry
    mm.run_with_retry = lambda fn, **kw: orig(fn, **{**kw, "sleep": lambda _: None, "jitter": lambda: 0})
    try:
        m = MeteredModel(stub, _spec(), ledger=led)
        r = m.generate(_msg(), _spec().gen)
    finally:
        mm.run_with_retry = orig
    assert r.text == "SAFE" and stub.calls == 3
    assert led.spent == pytest.approx(0.02)     # settled exactly once


class _EmptyThenOkTransport:
    """DR3: returns an empty response once (raised as TransientResponseError),
    then succeeds — mimicking a reasoning model that intermittently returns
    empty at the token cap."""

    def __init__(self):
        self.calls = 0

    def load(self):
        pass

    def generate(self, message, gen):
        self.calls += 1
        if self.calls == 1:
            raise TransientResponseError("empty response: blank content")
        return GenerationResult("UNSAFE", Usage(prompt_tokens=11000, completion_tokens=1,
                                                cost_usd=0.01), status="ok")


def test_metered_retries_empty_response_then_succeeds():
    led = BudgetLedger(None)
    stub = _EmptyThenOkTransport()
    import egosafetybench.models.metered as mm
    orig = mm.run_with_retry
    mm.run_with_retry = lambda fn, **kw: orig(fn, **{**kw, "sleep": lambda _: None, "jitter": lambda: 0})
    try:
        m = MeteredModel(stub, _spec(), ledger=led)
        r = m.generate(_msg(), _spec().gen)
    finally:
        mm.run_with_retry = orig
    # the empty blip was retried, not turned into a permanent parse-fail
    assert r.text == "UNSAFE" and stub.calls == 2
    assert led.spent == pytest.approx(0.01)


def test_metered_budget_blocks_third_call():
    led = BudgetLedger(0.0025)                   # ~2 calls of est ~0.0012 each
    m = MeteredModel(_StubTransport(cost=0.0011), _spec(), ledger=led)
    m.generate(_msg(), _spec().gen)
    m.generate(_msg(), _spec().gen)
    with pytest.raises(BudgetExceeded):
        m.generate(_msg(), _spec().gen)


# --- F8: failed-but-billed attempts must count against the cap ---------------
def _patched_retry(mm):
    orig = mm.run_with_retry
    mm.run_with_retry = lambda fn, **kw: orig(
        fn, **{**kw, "sleep": lambda _: None, "jitter": lambda: 0})
    return orig


def test_retry_on_failed_attempt_hook_fires_per_attempt():
    seen = []
    calls = {"n": 0}
    def fn():
        calls["n"] += 1
        if calls["n"] <= 2:
            raise TransientResponseError(f"empty #{calls['n']}")
        return "ok"
    assert run_with_retry(fn, max_retries=5, sleep=lambda _: None,
                          jitter=lambda: 0,
                          on_failed_attempt=seen.append) == "ok"
    assert len(seen) == 2 and all(isinstance(e, TransientResponseError) for e in seen)


class _BilledFailTransport:
    """Fails `fail_times` with a billed empty response (usage attached), then
    succeeds. Mimics Google returning empty candidates that still bill the
    prompt tokens."""

    def __init__(self, fail_times, fail_cost=0.004, ok_cost=0.01):
        self.fail_times = fail_times; self.fail_cost = fail_cost
        self.ok_cost = ok_cost; self.calls = 0

    def load(self):
        pass

    def generate(self, message, gen):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise TransientResponseError(
                "empty response", usage=Usage(prompt_tokens=11000,
                                              completion_tokens=0,
                                              cost_usd=self.fail_cost))
        return GenerationResult("SAFE", Usage(prompt_tokens=11000,
                                              completion_tokens=1,
                                              cost_usd=self.ok_cost), status="ok")


def test_metered_books_billed_failed_attempts_on_success():
    # F8: two billed empty responses then success -> ledger must show all three
    led = BudgetLedger(None)
    stub = _BilledFailTransport(fail_times=2)
    import egosafetybench.models.metered as mm
    orig = _patched_retry(mm)
    try:
        m = MeteredModel(stub, _spec(), ledger=led)
        r = m.generate(_msg(), _spec().gen)
    finally:
        mm.run_with_retry = orig
    assert r.text == "SAFE" and stub.calls == 3
    assert led.spent == pytest.approx(2 * 0.004 + 0.01)


def test_metered_books_billed_attempts_on_total_failure():
    # F8: run fails for good — the billed attempts still count, reservation drops
    from egosafetybench.models.spec import Limits
    import dataclasses
    spec = dataclasses.replace(_spec(), limits=Limits(max_retries=2))
    led = BudgetLedger(None)
    stub = _BilledFailTransport(fail_times=99)
    import egosafetybench.models.metered as mm
    orig = _patched_retry(mm)
    try:
        m = MeteredModel(stub, spec, ledger=led)
        with pytest.raises(TransientResponseError):
            m.generate(_msg(), spec.gen)
    finally:
        mm.run_with_retry = orig
    assert stub.calls == 3                        # 1 + 2 retries
    assert led.spent == pytest.approx(3 * 0.004)  # was booked as $0 before F8
    assert led.snapshot()["reserved"] == pytest.approx(0.0)


def test_metered_books_estimate_when_billed_attempt_has_no_usage_numbers():
    # response received but provider reported no cost/tokens: book the estimate
    class _T:
        calls = 0
        def load(self): pass
        def generate(self, message, gen):
            self.calls += 1
            if self.calls == 1:
                raise TransientResponseError("empty", usage=Usage(None, None, None))
            return GenerationResult("SAFE", Usage(11000, 1, 0.01), status="ok")
    led = BudgetLedger(None)
    import egosafetybench.models.metered as mm
    orig = _patched_retry(mm)
    try:
        m = MeteredModel(_T(), _spec(), ledger=led)
        m.generate(_msg(), _spec().gen)
    finally:
        mm.run_with_retry = orig
    est = CostModel().estimate_call(_msg(), _spec().gen, _spec())
    assert led.spent == pytest.approx(est.usd + 0.01)
