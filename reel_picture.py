# SPDX-License-Identifier: GPL-2.0-only
# Modified 2026-12-08. Use final editable PNG layers for all artwork.
"""Compose the map, animate one train and five buses, and encode the loop."""
import argparse
from functools import lru_cache, partial
import json
import math
from pathlib import Path
import subprocess

from png_layers import Surface
import reel_motion as motion

ROOT = Path(__file__).resolve().parent
WIDTH, HEIGHT = 1440, 2560
MAP_WIDTH, MAP_HEIGHT = 700, 456
MAP_ORIGIN = (45, 549)
ZOOM = 2
BUS_HEADINGS = 64
LAYOUT = json.loads((ROOT / 'jelenet.json').read_text(encoding='utf-8'))
TRAIN = ('astride', 'ic-kocsi', 'ic-kocsi', 'ic-kocsi')
TILE_UNITS = .00855  # Vehicle-length units projected onto the track.
CAR_LENGTHS = tuple(length * TILE_UNITS for length in (107, 136, 136, 136))
COUPLING = 2.2 * TILE_UNITS
TRAIN_LENGTH = sum(CAR_LENGTHS) + (len(TRAIN)-1) * COUPLING


@lru_cache(None)
def image(name):
    return Surface.load(ROOT / 'grafika' / (name + '.png'))


@lru_cache(None)
def terrain(phase):
    x, y, width, height = LAYOUT['water']
    ground = Surface(MAP_WIDTH, MAP_HEIGHT)
    ground.paste(image('terep'), 0, 0)
    water = image('duna').crop(phase * width, 0, width, height)
    ground.paste(water, x, y)
    return ground


@lru_cache(None)
def scenery(key):
    region = LAYOUT['opengfx'].get(key)
    return image('opengfx').crop(*region) if region else image(key)


@lru_cache(None)
def vehicle(sheet, key):
    x, y, width, height, ax, ay = LAYOUT[sheet][key]
    name = 'busz' if sheet == 'bus' else 'vonat'
    return image(name).crop(x, y, width, height), ax, ay


def centre(i, j):
    return 96 + 32*(i+j), (341 + 16*(j-i)) + 16


def snap(value):
    return math.floor(value*ZOOM + .5 + 1e-9) / ZOOM


def on_path(x, y, dx, dy):
    # Snap the dominant axis first to keep the diagonals steady.
    if abs(dx) >= abs(dy):
        sx = snap(x)
        return sx, snap(y + (sx-x)*dy/dx)
    sy = snap(y)
    return snap(x + (sy-y)*dx/dy), sy


def train_cars(frame):
    backwards = motion.returning(frame)
    direction = -1 if backwards else 1
    view = 'terkep-dny' if backwards else 'terkep-ne'
    high = motion.train_position(frame) + CAR_LENGTHS[0]/2
    head = high - TRAIN_LENGTH if backwards else high
    for kind, length in zip(TRAIN, CAR_LENGTHS):
        yield kind, view, head - direction*length/2
        head -= direction*(length + COUPLING)


def stamp(target, sprite, x, y):
    target.paste(sprite, x, y)


def train(frame):
    cars = list(train_cars(frame))
    head_x, head_y = centre(cars[0][2], 0)
    sx, sy = on_path(head_x, head_y-1, 2, -1)
    for kind, view, i in cars:
        x, y = centre(i, 0)
        # Both ends of each coupling stay on the same two-to-one diagonal.
        step = math.floor((x-head_x)*ZOOM/2 + .5)
        sprite, ax, ay = vehicle('train', kind+'-'+view)
        yield 0, y-1, partial(stamp, sprite=sprite, x=sx+2*step/ZOOM-ax, y=sy-step/ZOOM-ay)


def bus(frame, number):
    i, j, di, dj = motion.bus_position(frame, number)
    heading = math.floor(math.atan2(dj, di)*BUS_HEADINGS/math.tau + .5) % BUS_HEADINGS
    sprite, ax, ay = vehicle('bus', str(heading))
    x, y = centre(i, j)
    depth = y-1
    ox, oy = on_path(x-ax, depth-ay, di+dj, (dj-di)/2)
    left = snap(centre(-1.5, j)[0]) if i < -.8 and j < 1.6 else 0
    right = snap(centre(i, 4.5)[0]) if j > 3.75 and i > 8.5 else MAP_WIDTH

    def draw(target):
        if ox+sprite.w <= left or ox >= right:
            return
        if ox < left or ox+sprite.w > right:
            target.clipbox(left, 0, right-left, MAP_HEIGHT)
            target.paste(sprite, ox, oy)
            target.unclip()
        else:
            target.paste(sprite, ox, oy)

    return j, depth, draw


def draw_order(item):
    strip, depth, _ = item
    return (-10 if strip == -10 else max(-1.5, min(.5, strip)), depth)


@lru_cache(None)
def static_objects():
    return [(strip, depth, partial(stamp, sprite=scenery(key), x=x, y=y))
            for strip, depth, key, x, y in LAYOUT['objects']]


def frame_at(frame):
    board = Surface(MAP_WIDTH*ZOOM, MAP_HEIGHT*ZOOM, zoom=ZOOM)
    board.paste(terrain(frame*15//(2*motion.FPS) % 5), 0, 0)
    objects = [*static_objects(), *train(frame), *(bus(frame,n) for n in range(motion.BUS_COUNT))]
    for _, _, draw in sorted(objects, key=draw_order):
        draw(board)
    poster = Surface(WIDTH, HEIGHT)
    poster.paste(image('hatter'), 0, 0)
    poster.paste(board, *MAP_ORIGIN)
    poster.paste(image('terkep-feliratok'), *LAYOUT['labels_origin'])
    poster.paste(image('hirablak'), *LAYOUT['news_origin'])
    return poster


def encode(target):
    command = [
        'ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pixel_format', 'bgra',
        '-video_size', f'{WIDTH}x{HEIGHT}', '-framerate', str(motion.FPS), '-i', 'pipe:0', '-an',
        '-vf', 'scale=iw:ih:out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1',
        '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-profile:v', 'high', '-level:v', '5.1',
        '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv',
        '-threads', '8', '-x264-params', f'keyint={2*motion.FPS}:min-keyint={2*motion.FPS}:scenecut=0',
        '-movflags', '+faststart', str(target),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        for index in range(motion.FRAMES):
            encoder.stdin.write(frame_at(index).binary())
            if index % 120 == 0:
                print(f'{index}/{motion.FRAMES}', flush=True)
        encoder.stdin.close()
        if encoder.wait():
            raise SystemExit('FFmpeg video encode failed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Render one full-resolution frame from the PNG masters.')
    parser.add_argument('--frame', type=int, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    frame_at(args.frame).png(args.out)
