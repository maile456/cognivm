"""Run `python -m examples.procedural_demo` from the repository root."""
from __future__ import annotations

from time import perf_counter_ns

from cognivm import CorrectionRegister


def main() -> None:
    start = perf_counter_ns()
    register = CorrectionRegister(support_threshold=2)

    def check(label: str, slot: str, now_ms: int, expected: list[str]) -> None:
        actual = [record.value for record in register.recall(slot, now_ms=now_ms)]
        if actual != expected:
            raise RuntimeError(f"{label} expected {expected}, got {actual}")
        print(f"{label:<34} {actual}")

    for session in (1, 2):
        register.observe(session_id=f"day-{session}", slot="formatter", value="black",
                         created_at_ms=session * 100)
    check("After two confirmations", "formatter", 200, ["black"])
    register.observe(session_id="day-3", slot="formatter", value="ruff format",
                     correction=True, event_id="switch", created_at_ms=300)
    check("After correction", "formatter", 300, ["ruff format"])
    register.observe(session_id="day-4", slot="output detail", value="verbose",
                     correction=True, temporary=True, ttl_ms=1000, created_at_ms=1000)
    check("During temporary instruction", "output detail", 1999, ["verbose"])
    check("At expiry", "output detail", 2000, [])
    if not register.revoke("switch"):
        raise RuntimeError("Correction missing")
    check("After withdrawing correction", "formatter", 2001, ["black"])
    print(f"Local demo, including output: {(perf_counter_ns() - start) / 1e6:.3f} ms")


if __name__ == "__main__":
    main()
