# SPDX-License-Identifier: GPL-2.0-only
# Created 2026-12-08 for the Pécs–Budapest animation.
"""Render a short electric train horn from two modelled reeds and moving air."""
from array import array
import math
from pathlib import Path
import sys
import wave


def reed(t, frequency, duration):
    if t <= 0:
        return 0.0
    attack = 1 - math.exp(-t / 0.040)
    release = math.exp(-max(0.0, t - duration) / 0.060)
    # A small pitch rise follows the pressure at the onset of the blast.
    phase = math.tau * frequency * (t - 0.0026 * (1 - math.exp(-t / 0.055)))
    colour = (math.sin(phase) + 0.36 * math.sin(2 * phase + 0.15)
              + 0.29 * math.sin(3 * phase) + 0.14 * math.sin(5 * phase + 0.27))
    return attack * release * colour


def write_train_horn(path, rate=48000):
    dry = array('d')
    state = 3107
    air_low = 0.0
    count = round(1.48 * rate)
    for i in range(count):
        t = i / rate
        state = (1664525 * state + 1013904223) & 0xFFFFFFFF
        noise = state / 2147483648 - 1
        air_low += 0.16 * (noise - air_low)
        air = air_low * (1 - math.exp(-t / 0.022)) * math.exp(-max(0.0, t - 0.51) / 0.085)
        dry.append(0.42 * reed(t - 0.022, 368, 0.52)
                   + 0.25 * reed(t - 0.057, 651, 0.46) + 0.095 * air)

    reflections = [(round(0.083 * rate), 0.14), (round(0.163 * rate), 0.065)]
    pcm = array('h')
    for i, direct in enumerate(dry):
        sample = direct + sum(gain * dry[i - delay] for delay, gain in reflections if i >= delay)
        fade = min(1.0, (count - 1 - i) / (0.03 * rate))
        pcm.append(round(27000 * math.tanh(sample) * fade))
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        out.writeframes(pcm.tobytes())


if __name__ == '__main__':
    write_train_horn(Path(sys.argv[1]) if len(sys.argv) > 1 else Path('vonatkurt.wav'))
