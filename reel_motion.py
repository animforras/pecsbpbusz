# SPDX-License-Identifier: GPL-2.0-only
"""Isometric road geometry and the periodic vehicle timetable, in tiles and seconds."""
from bisect import bisect_right
from dataclasses import dataclass
from math import cos, hypot, pi, sin

FPS = 60
SECONDS = 16
FRAMES = FPS * SECONDS
BUS_COUNT = 5
BUS_PERIOD = SECONDS * BUS_COUNT
LANE = .17
ROUNDING = .41
PECS_ENGINE, KELENFOLD_ENGINE = 2.55, 9.95
BUS_PHASE = 4.7


# The reference point is the centre of the north-east engine before a turn.
# It stays on the rail even when the locomotive moves to the opposite end.
def returning(frame):
    tick=frame % FRAMES
    return FRAMES//2 <= tick < FRAMES-FPS//5


def train_position(frame):
    # A short dwell is shared across the loop boundary at Pécs.
    half = SECONDS / 2
    t = (frame % FRAMES) / FPS
    leg = t if t < half else SECONDS - t
    elapsed = max(0., min(half - .82, leg - .41))
    fraction = accelerated(elapsed, half - .82, 1.4)
    return PECS_ENGINE + fraction * (KELENFOLD_ENGINE - PECS_ENGINE)


def accelerated(t, duration, ramp):
    """Integral of a trapezoidal speed profile, normalised to unit distance."""
    cruise = 1 / (duration - ramp)
    if t < ramp:
        return cruise * t * t / (2 * ramp)
    if t > duration-ramp:
        return 1 - cruise * (duration-t)**2 / (2*ramp)
    return cruise * (t-ramp/2)


@dataclass
class Segment:
    start: tuple
    tangent: tuple
    length: float
    curvature: float = 0

    def position(self, s):
        x, y = self.start
        dx, dy = self.tangent
        if not self.curvature:
            return x+dx*s, y+dy*s, dx, dy
        angle = self.curvature*s
        c, sn = cos(angle), sin(angle)
        return (x + (dx*sn-dy*(1-c))/self.curvature,
                y + (dy*sn+dx*(1-c))/self.curvature, dx*c-dy*sn, dy*c+dx*sn)


def straight(a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    length=hypot(dx,dy)
    return Segment(a,(dx/length,dy/length),length)


def road():
    # The hidden turnarounds are beyond the ends of the stock road graphics.
    points = [(-2.16,1.),(6.,1.),(6.,3.),(9.,3.),(9.,5.18)]
    result=[]
    prev=points[0]
    for a,b,c in zip(points,points[1:],points[2:]):
        ix,iy=straight(a,b).tangent
        ox,oy=straight(b,c).tangent
        entry=(b[0]-ix*ROUNDING,b[1]-iy*ROUNDING)
        exit_=(b[0]+ox*ROUNDING,b[1]+oy*ROUNDING)
        turn=ix*oy-iy*ox
        result.extend((straight(prev,entry),Segment(entry,(ix,iy),ROUNDING*pi/2,turn/ROUNDING)))
        prev=exit_
    result.append(straight(prev,points[-1]))
    return result


ROAD=road()
START=[]
total=0.
for segment in ROAD:
    START.append(total)
    total+=segment.length
LENGTH=total
CAP=pi*LANE
CIRCUIT=2*(LENGTH+CAP)

# The two traffic lanes trace different radii around a bend. Relate the
# original centreline parameter to the actual wheel path for one full circuit.
CENTRE_BREAKS=[0.]
LANE_BREAKS=[0.]
def add_distance(length,curvature):
    CENTRE_BREAKS.append(CENTRE_BREAKS[-1]+length)
    LANE_BREAKS.append(LANE_BREAKS[-1]+length*(1-LANE*curvature))

for section in ROAD:
    add_distance(section.length,section.curvature)
add_distance(CAP,0)
for section in reversed(ROAD):
    add_distance(section.length,-section.curvature)
add_distance(CAP,0)
assert abs(LANE_BREAKS[-1]-CIRCUIT)<1e-8
CENTRE_BREAKS[-1]=LANE_BREAKS[-1]=CIRCUIT


def convert_distance(value,source,target):
    value%=CIRCUIT
    k=bisect_right(source,value)-1
    fraction=(value-source[k])/(source[k+1]-source[k])
    return target[k]+fraction*(target[k+1]-target[k])


def centreline(s):
    k=min(len(ROAD)-1,max(0,bisect_right(START,s)-1))
    return ROAD[k].position(s-START[k])


def turnaround(distance, x, y, dx, dy):
    a=distance/LANE
    u,v=sin(a),cos(a)
    return (x+LANE*(dx*u-dy*v),y+LANE*(dy*u+dx*v),
            dx*v+dy*u,dy*v-dx*u)


def road_position(distance):
    s=distance % CIRCUIT
    if LENGTH <= s < LENGTH+CAP:
        return turnaround(s-LENGTH,*centreline(LENGTH))
    if s >= 2*LENGTH+CAP:
        x,y,dx,dy=centreline(0)
        return turnaround(s-2*LENGTH-CAP,x,y,-dx,-dy)
    forward=s<LENGTH
    x,y,dx,dy=centreline(s if forward else 2*LENGTH+CAP-s)
    if not forward:
        dx,dy=-dx,-dy
    return x-dy*LANE,y+dx*LANE,dx,dy


# Both sides of the two drive-through shelters have scheduled stops.
PECS_STOP = 1 - ROAD[0].start[0]
KELENFOLD_STOP = START[4] + 8 - ROAD[4].start[0]
STOPS = (PECS_STOP,KELENFOLD_STOP,2*LENGTH+CAP-KELENFOLD_STOP,2*LENGTH+CAP-PECS_STOP)
DWELL,RAMP=.82,.78
SPEED=CIRCUIT/(BUS_PERIOD-len(STOPS)*(DWELL+RAMP))
LEGS=[]
clock=0
for k,p in enumerate(STOPS):
    next_stop=STOPS[(k+1)%len(STOPS)]
    distance=(next_stop-p)%CIRCUIT
    moving=distance/SPEED+RAMP
    lane_start=convert_distance(p,CENTRE_BREAKS,LANE_BREAKS)
    lane_end=convert_distance(next_stop,CENTRE_BREAKS,LANE_BREAKS)
    LEGS.append((clock,lane_start,(lane_end-lane_start)%CIRCUIT,moving))
    clock+=DWELL+moving
assert abs(clock-BUS_PERIOD)<1e-8


def bus_distance(frame,bus):
    tick=(frame+FRAMES*bus)%(FRAMES*BUS_COUNT)
    t=(tick/FPS+BUS_PHASE)%BUS_PERIOD
    start,p,dist,travel=next(leg for leg in reversed(LEGS) if leg[0]<=t)
    elapsed=max(0.,min(travel,t-start-DWELL))
    return convert_distance(p+dist*accelerated(elapsed,travel,RAMP),LANE_BREAKS,CENTRE_BREAKS)


def bus_position(frame,bus):
    return road_position(bus_distance(frame,bus))
