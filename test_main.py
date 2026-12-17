"""Run main.py unchanged against fake machine/time modules and check behaviour.
Usage (on a computer, not the Pico):  python test_main.py main.py
"""
import sys, types

MAIN = sys.argv[1] if len(sys.argv) > 1 else "main.py"


class Stop(Exception):
    pass


def run(scenario):
    clock = {"t": 0}
    pins = {}
    lcd_lines = []

    class Pin:
        IN, OUT, PULL_UP = 0, 1, 2

        def __init__(self, n, mode=None, pull=None):
            self.n = n
            self.v = 1 if pull == Pin.PULL_UP else 0
            pins[n] = self

        def value(self, v=None):
            if v is None:
                return self.v
            self.v = 1 if v else 0

        def on(self): self.v = 1
        def off(self): self.v = 0

    class I2C:
        def __init__(self, *a, **k): pass
        def scan(self): return []          # no LCD attached -> code must cope

    machine = types.ModuleType("machine"); machine.Pin = Pin; machine.I2C = I2C
    tm = types.ModuleType("time")
    tm.ticks_ms = lambda: clock["t"]
    tm.ticks_diff = lambda a, b: a - b
    events = sorted(scenario["events"], key=lambda e: e[0])
    log = []

    def sleep_ms(ms):
        clock["t"] += ms
        while events and events[0][0] <= clock["t"]:
            _, pin, val = events.pop(0)
            pins[pin].v = val
        for at, fn in scenario["checks"]:
            if at <= clock["t"] < at + ms:
                log.append(bool(fn(pins, g, lcd_lines)))
        if clock["t"] >= scenario["end"]:
            raise Stop

    tm.sleep_ms = sleep_ms
    sys.modules["machine"] = machine; sys.modules["time"] = tm
    g = {"__name__": "__main__", "print": lambda *a, **k: lcd_lines.append(" ".join(map(str, a)))}
    try:
        exec(compile(open(MAIN).read(), MAIN, "exec"), g)
    except Stop:
        pass
    return all(log) and len(log) == len(scenario["checks"])


SENSOR, GREEN, RED, BUZZ = 19, 16, 17, 18
BTN = {"R": 20, "W": 21, "B": 22}
TABLE, AIR, UP, DOWN = 0, 1, 1, 0


def press(t, key="R", hold=100):
    return [(t, BTN[key], DOWN), (t + hold, BTN[key], UP)]


def code(t, keys, gap=300):
    ev = []
    for i, k in enumerate(keys):
        ev += press(t + i * gap, k)
    return ev


RIGHT, WRONG = "RWBR", "RWBB"
start = [(0, SENSOR, TABLE)]
armed = start + press(200)                       # armed at ~0.2 s
alarm = armed + [(1000, SENSOR, AIR)]            # alarm at ~1.2 s
state = lambda s: (lambda p, g, l: g["state"] == s)

tests = [
    ("Arm the system", "Disarmed on the table; one press of any button",
     {"events": start + press(500, "B"), "checks": [(1000, lambda p, g, l: g["state"] == "ARMED" and p[GREEN].v == 1 and p[BUZZ].v == 0)], "end": 1100}),
    ("Lift detection", "Armed; surface lost at 1.0 s",
     {"events": alarm, "checks": [(1150, state("ARMED")), (1300, lambda p, g, l: g["state"] == "ALARM" and p[GREEN].v == 0 and p[BUZZ].v == 1)], "end": 1400}),
    ("Alarm latches", "Alarm on; box set back down",
     {"events": alarm + [(1500, SENSOR, TABLE)], "checks": [(4000, lambda p, g, l: g["state"] == "ALARM" and p[BUZZ].v == 1)], "end": 4100}),
    ("Red LED blinks", "Alarm on; sample the red LED",
     {"events": alarm, "checks": [(2120, lambda p, g, l: p[RED].v == 1), (2370, lambda p, g, l: p[RED].v == 0), (2620, lambda p, g, l: p[RED].v == 1)], "end": 2700}),
    ("Correct code stops alarm", "Alarm on; enter R-W-B-R",
     {"events": alarm + code(2000, RIGHT), "checks": [(3500, lambda p, g, l: g["state"] == "DISARMED" and p[RED].v == 0 and p[BUZZ].v == 0 and p[GREEN].v == 0)], "end": 3600}),
    ("Wrong code", "Alarm on; enter R-W-B-B",
     {"events": alarm + code(2000, WRONG), "checks": [(3500, lambda p, g, l: g["state"] == "ALARM" and p[BUZZ].v == 1 and any("Wrong code" in x for x in l))], "end": 3600}),
    ("Wrong, then right", "Alarm on; wrong code, then correct code",
     {"events": alarm + code(2000, WRONG) + code(3500, RIGHT), "checks": [(5000, state("DISARMED"))], "end": 5100}),
    ("Disarm without alarm", "Armed on the table; enter R-W-B-R",
     {"events": armed + code(1000, RIGHT), "checks": [(2500, state("DISARMED"))], "end": 2600}),
    ("Entry timeout", "Alarm on; 2 presses, wait 6 s, then full code",
     {"events": alarm + code(2000, "RW") + code(8500, RIGHT), "checks": [(8000, lambda p, g, l: g["state"] == "ALARM" and g["entry"] == []), (10000, state("DISARMED"))], "end": 10100}),
    ("Bump filtering", "Armed; surface lost for only 100 ms",
     {"events": armed + [(1000, SENSOR, AIR), (1100, SENSOR, TABLE)], "checks": [(2000, state("ARMED"))], "end": 2100}),
    ("Button bounce", "Armed; each code press chatters 3 times",
     {"events": armed + sum(([(t, BTN[k], DOWN), (t + 4, BTN[k], UP), (t + 8, BTN[k], DOWN), (t + 100, BTN[k], UP)] for t, k in zip(range(1000, 2200, 300), RIGHT)), []),
      "checks": [(2500, state("DISARMED"))], "end": 2600}),
    ("No LCD attached", "I2C scan finds no display",
     {"events": start, "checks": [(100, lambda p, g, l: g["lcd"] is None and g["state"] == "DISARMED")], "end": 200}),
]

if __name__ == "__main__":
    passed = 0
    for name, cond, sc in tests:
        ok = run(sc)
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}\t{name}\t{cond}")
    print(f"{passed}/{len(tests)} passed")
