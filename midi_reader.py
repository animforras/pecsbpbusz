# SPDX-License-Identifier: GPL-2.0-only
"""Read the musical events, instrument settings and tempo of a Standard MIDI File."""
from collections import defaultdict, deque
from pathlib import Path
import struct
import sys


def variable(data, offset):
    number = 0
    while True:
        byte = data[offset]
        number = (number << 7) + (byte & 127)
        offset += 1
        if byte < 128:
            return number, offset


def read(path):
    data = Path(path).read_bytes()
    assert data[:4] == b'MThd'
    header, fmt, count, division = struct.unpack_from('>IHHH', data, 4)
    if fmt > 1 or division & 0x8000:
        raise ValueError('This renderer needs a metrical type 0 or type 1 MIDI')
    pos = 8 + header
    events, info = [], []
    for track in range(count):
        assert data[pos:pos+4] == b'MTrk'
        stop = pos + 8 + int.from_bytes(data[pos+4:pos+8], 'big')
        p, tick, running = pos + 8, 0, None
        while p < stop:
            dt, p = variable(data, p)
            tick += dt
            if data[p] >= 128:
                status = data[p]
                p += 1
                running = status if status < 0xf0 else None
            else:
                status = running
            if status == 0xff:
                kind = data[p]
                n, p = variable(data, p + 1)
                info.append((tick, track, kind, data[p:p+n]))
                p += n
            elif status in (0xf0, 0xf7):
                n, p = variable(data, p)
                p += n
            else:
                kind, channel = status >> 4, status & 15
                n = 1 if kind in (12, 13) else 2
                events.append((tick, track, channel, kind, *data[p:p+n]))
                p += n
        pos = stop
    # Stable sorting preserves the exact in-track event order.
    return division, sorted(events, key=lambda e:(e[0], e[1])), sorted(info, key=lambda e:e[:2])


def notes(events):
    programs, volume, pan, expression = [0]*16, [100]*16, [64]*16, [127]*16
    pedal = [False]*16
    pressed, deferred = defaultdict(deque), defaultdict(list)
    result = []
    def end(note, tick):
        if tick > note[0]:
            result.append((note[0], tick, *note[1:]))
    for tick, _, ch, kind, *v in events:
        if kind == 12:
            programs[ch] = v[0]
        elif kind == 11:
            ctrl, val = v
            if ctrl in (7, 10, 11):
                {7: volume, 10: pan, 11: expression}[ctrl][ch] = val
            elif ctrl == 64:
                pedal[ch] = val >= 64
                if not pedal[ch]:
                    for note in deferred.pop(ch, []):
                        end(note, tick)
        elif kind == 9 and v[1] > 0:
            pressed[ch, v[0]].append((tick, ch, programs[ch], v[0], v[1], volume[ch], pan[ch], expression[ch]))
        elif kind in (8, 9):
            queue = pressed[ch, v[0]]
            if queue:
                note = queue.popleft()
                if pedal[ch]:
                    deferred[ch].append(note)
                else:
                    end(note, tick)
    return sorted(result)


if __name__ == '__main__':
    from collections import Counter
    for name in sys.argv[1:]:
        div, ev, info = read(name)
        melody = notes(ev)
        tempos = [(t/div, round(60e6/int.from_bytes(v,'big'),2)) for t,_,k,v in info if k==81]
        meters = [(t/div, v[0], 2**v[1]) for t,_,k,v in info if k==88]
        print(Path(name).name, div, tempos[:7], meters[:4], 'programs',
              sorted(set((n[2], n[3]) for n in melody)), 'info',[(t/div,p.decode('latin1')[:35]) for t,_,k,p in info if k in (3,6)][:18])
        for bar in range(10):
            ns = [n for n in melody if div*4*bar<=n[0]<div*4*(bar+1)]
            print(bar+1,len(ns),Counter(n[2] for n in ns).most_common(4),end='  ')
        print()
