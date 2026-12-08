# SPDX-License-Identifier: GPL-2.0-only
# Modified 2026-12-08. Composite the editable PNG layers using Cairo.
"""Small Cairo image interface. Positions use top-left coordinates."""
import ctypes
import os


_cairo = ctypes.CDLL('libcairo.so.2')
_pointer = ctypes.c_void_p
_number = ctypes.c_double
_integer = ctypes.c_int
_path = ctypes.c_char_p


def _bind(name, result, *arguments):
    function = getattr(_cairo, 'cairo_' + name)
    function.restype = result
    function.argtypes = arguments
    return function


_blank = _bind('image_surface_create', _pointer, _integer, _integer, _integer)
_load = _bind('image_surface_create_from_png', _pointer, _path)
_width = _bind('image_surface_get_width', _integer, _pointer)
_height = _bind('image_surface_get_height', _integer, _pointer)
_status = _bind('surface_status', _integer, _pointer)
_destroy = _bind('surface_destroy', None, _pointer)
_context = _bind('create', _pointer, _pointer)
_destroy_context = _bind('destroy', None, _pointer)
_source = _bind('set_source_surface', None, _pointer, _pointer, _number, _number)
_pattern = _bind('get_source', _pointer, _pointer)
_filter = _bind('pattern_set_filter', None, _pointer, _integer)
_paint = _bind('paint', None, _pointer)
_save = _bind('save', None, _pointer)
_restore = _bind('restore', None, _pointer)
_rectangle = _bind('rectangle', None, _pointer, _number, _number, _number, _number)
_clip = _bind('clip', None, _pointer)
_scale = _bind('scale', None, _pointer, _number, _number)
_flush = _bind('surface_flush', None, _pointer)
_data = _bind('image_surface_get_data', _pointer, _pointer)
_write = _bind('surface_write_to_png', _integer, _pointer, _path)


class Surface:
    def __init__(self, width, height, zoom=1):
        self.w, self.h = width, height
        self.surface = _blank(0, width, height)  # Cairo ARGB32.
        self.context = _context(self.surface)
        if zoom != 1:
            _scale(self.context, zoom, zoom)

    def __del__(self):
        if getattr(self, 'context', None):
            _destroy_context(self.context)
            _destroy(self.surface)

    @classmethod
    def load(cls, path):
        source = _load(os.fsencode(path))
        try:
            if _status(source):
                raise ValueError(f'Cannot read PNG: {path}')
            image = cls(_width(source), _height(source))
            _source(image.context, source, 0, 0)
            _paint(image.context)
            return image
        finally:
            _destroy(source)

    def crop(self, x, y, width, height):
        result = Surface(width, height)
        result.paste(self, -x, -y)
        return result

    def paste(self, image, x, y):
        _source(self.context, image.surface, x, y)
        _filter(_pattern(self.context), 3)  # Nearest-neighbour for the game pixels.
        _paint(self.context)

    def clipbox(self, x, y, width, height):
        _save(self.context)
        _rectangle(self.context, x, y, width, height)
        _clip(self.context)

    def unclip(self):
        _restore(self.context)

    def binary(self):
        _flush(self.surface)
        return ctypes.string_at(_data(self.surface), self.w * self.h * 4)

    def png(self, path):
        if _write(self.surface, os.fsencode(path)):
            raise OSError(f'Cannot write PNG: {path}')
