"""Synthetic protocol tests for main.py. Run: python3 tests/test_main.py"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEP = 900_000
T0 = 1_800_000_000_000
BASE = {"ETH": 28_000_000_000, "SOL": 1_200_000_000, "RAY": 22_000_000}


def run(lines):
    inp = "\n".join(lines) + "\n"
    p = subprocess.run([sys.executable, "-P", "-s",
                        os.path.join(ROOT, "main.py")],
                       input=inp, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert p.stderr == "", p.stderr
    out = p.stdout.splitlines()
    assert len(out) == len(lines), (len(out), len(lines))
    return [json.loads(x) for x in out]


def candle(asset, step, close, open_=None):
    o = close if open_ is None else open_
    return json.dumps({"asset": asset, "t": T0 + step * STEP,
                       "open": str(o), "high": str(max(o, close)),
                       "low": str(min(o, close)), "close": str(close),
                       "volume": "0"}, separators=(",", ":"))


def flat(steps, drift=None):
    lines = []
    for s in range(steps):
        for a in ("ETH", "SOL", "RAY"):
            px = BASE[a]
            if drift and a in drift:
                px = int(px * drift[a] ** s)
            lines.append(candle(a, s, px))
    return lines


def test_malformed_lines_hold():
    out = run(["not json", "{}", '{"asset":"DOGE","t":1}',
               candle("ETH", 0, BASE["ETH"])])
    assert out == [{"action": "hold"}] * 4, out


def test_flat_market_fallback_trades():
    # No impulse ever: the step-200 fallback must place one 20% buy so the
    # entry is prize-eligible, and nothing else.
    out = run(flat(288))
    buys = [d for d in out if d["action"] == "buy"]
    assert buys == [{"action": "buy", "pct": 20}], buys


def test_impulse_entry_and_trailing_exit():
    # All assets rise 0.4%/step for 40 steps (mom8 ~ +3.2%), then fall
    # 0.5%/step: expect one 50% buy, then a 100% sell on the trailing stop.
    lines = []
    for s in range(90):
        mult = 1.004 ** s if s < 40 else 1.004 ** 40 * 0.995 ** (s - 40)
        for a in ("ETH", "SOL", "RAY"):
            lines.append(candle(a, s, int(BASE[a] * mult)))
    out = run(lines)
    actions = [d for d in out if d["action"] != "hold"]
    assert actions[0] == {"action": "buy", "pct": 50}, actions
    assert {"action": "sell", "pct": 100} in actions, actions
    assert sum(1 for d in actions if d["action"] == "buy") <= 2, actions


def test_downtrend_never_buys_early():
    out = run(flat(120, drift={"ETH": 0.998, "SOL": 0.998, "RAY": 0.998}))
    assert all(d == {"action": "hold"} for d in out), out


def test_deterministic():
    lines = flat(288, drift={"ETH": 1.001, "SOL": 1.0005, "RAY": 0.9995})
    assert run(lines) == run(lines)


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("all tests passed")
