# Anti-Theft Box Alarm - Raspberry Pi Pico (MicroPython)
# Any button press arms the box. If the box is lifted while armed, the alarm
# latches: red LED blinks and buzzer sounds until the correct passcode is
# entered on the red / white / blue buttons. A wrong code changes nothing.

from machine import Pin, I2C
import time

# ---- Pins (match these to your wiring) ----
SENSOR_PIN = 19   # IR obstacle sensor OUT (LOW = surface detected)
BUTTON_PINS = {"R": 20, "W": 21, "B": 22}   # buttons to GND (internal pull-ups)
GREEN_PIN = 16    # green "armed" LED (through 220 ohm resistor)
RED_PIN = 17      # red "alarm" LED (through 220 ohm resistor)
BUZZER_PIN = 18   # NPN transistor base (through 1k resistor) -> buzzer

PASSCODE = ["R", "W", "B", "R"]   # change to your own sequence
LIFT_CONFIRM_MS = 200     # surface must be missing this long to count as a lift
ENTRY_TIMEOUT_MS = 5000   # a half-entered code is cleared after this long
DEBOUNCE_MS = 50
BLINK_MS = 250

sensor = Pin(SENSOR_PIN, Pin.IN, Pin.PULL_UP)
buttons = {name: Pin(n, Pin.IN, Pin.PULL_UP) for name, n in BUTTON_PINS.items()}
green = Pin(GREEN_PIN, Pin.OUT)
red = Pin(RED_PIN, Pin.OUT)
buzzer = Pin(BUZZER_PIN, Pin.OUT)

# ---- Optional 16x2 I2C LCD (needs lcd_api.py + pico_i2c_lcd.py on the Pico) ----
lcd = None
try:
    from pico_i2c_lcd import I2cLcd
    i2c = I2C(0, sda=Pin(0), scl=Pin(1), freq=400000)
    lcd = I2cLcd(i2c, i2c.scan()[0], 2, 16)
except Exception:
    lcd = None  # runs fine without the LCD


def show(line1, line2=""):
    print(line1, "|", line2)
    if lcd:
        lcd.clear()
        lcd.putstr(line1[:16])
        lcd.move_to(0, 1)
        lcd.putstr(line2[:16])


DISARMED, ARMED, ALARM = "DISARMED", "ARMED", "ALARM"
TITLE = {DISARMED: "Disarmed", ARMED: "ARMED", ALARM: "!! ALARM !!"}


def set_state(new_state):
    global state, lift_start, entry
    state = new_state
    lift_start = None
    entry = []
    red.off()
    buzzer.off()
    green.value(new_state == ARMED)
    if new_state == DISARMED:
        show("Disarmed", "Press to arm")
    elif new_state == ARMED:
        show("ARMED", "Code to disarm")
    else:
        show("!! ALARM !!", "Enter code")


def surface_detected():
    return sensor.value() == 0


# ---- Button edge detection (one debounced press per button) ----
last_value = {name: 1 for name in buttons}
last_edge = {name: 0 for name in buttons}


def read_press():
    """Return 'R', 'W' or 'B' once per clean press, else None."""
    now = time.ticks_ms()
    for name, pin in buttons.items():
        value = pin.value()
        if value != last_value[name] and time.ticks_diff(now, last_edge[name]) > DEBOUNCE_MS:
            last_edge[name] = now
            last_value[name] = value
            if value == 0:
                return name
    return None


state = DISARMED
lift_start = None
entry = []
entry_ms = 0
set_state(DISARMED)

while True:
    now = time.ticks_ms()
    key = read_press()

    if key:
        if state == DISARMED:
            set_state(ARMED)                      # any button arms
        else:
            entry.append(key)
            entry_ms = now
            if len(entry) < len(PASSCODE):
                show(TITLE[state], "Code: " + "*" * len(entry))
            elif entry == PASSCODE:
                set_state(DISARMED)               # right code: disarm, alarm off
            else:
                entry = []
                show(TITLE[state], "Wrong code")  # wrong code: nothing changes

    if entry and time.ticks_diff(now, entry_ms) > ENTRY_TIMEOUT_MS:
        entry = []                                # abandoned entry is cleared
        show(TITLE[state], "Enter code")

    if state == ARMED:
        if surface_detected():
            lift_start = None
        elif lift_start is None:
            lift_start = now
        elif time.ticks_diff(now, lift_start) >= LIFT_CONFIRM_MS:
            set_state(ALARM)                      # box lifted: alarm latches

    if state == ALARM:
        on = (now // BLINK_MS) % 2 == 0
        red.value(on)
        buzzer.on()                               # stays on even if box is put back

    time.sleep_ms(10)
