"""Shared NIF helpers for the outfit scripts (dump_skeleton.py, prepare_naiwa_suit.py).

Dependencies are found in this order:
  1. tools/KrOutfit/vendor/        (Setup-Tools.ps1 puts nifgen here)
  2. MAPLE_PYLIBS                   (extra folders, separated by ';', e.g. the folder holding numpy)
  3. the normal Python site-packages
ffmpeg: MAPLE_FFMPEG, otherwise tools/KrOutfit/vendor/ffmpeg.exe, otherwise 'ffmpeg' on PATH.
"""
from pathlib import Path
import os
import shutil
import struct
import sys
import warnings

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'pystub'))      # Python 3.12+ has no distutils; nifgen only needs distutils.cmd.Command
sys.path.insert(0, str(HERE / 'vendor'))
for extra in os.environ.get('MAPLE_PYLIBS', '').split(';'):
    if extra: sys.path.insert(0, extra)
warnings.filterwarnings('ignore')

try:
    import numpy as np
except ImportError:
    sys.exit('numpy not found: run  python -m pip install numpy  (or put its folder in MAPLE_PYLIBS)')
try:
    from nifgen.formats.nif import NifFile, classes as N
    from nifgen.formats.nif.nimesh.structs.DataStreamData import DataStreamData
except ImportError:
    sys.exit('nifgen not found: run tools\\KrOutfit\\Setup-Tools.ps1 first (or put the folder holding nifgen in MAPLE_PYLIBS)')


def find_ffmpeg():
    env = os.environ.get('MAPLE_FFMPEG')
    if env: return Path(env)
    local = HERE / 'vendor' / 'ffmpeg.exe'
    if local.exists(): return local
    found = shutil.which('ffmpeg')
    if found: return Path(found)
    sys.exit('ffmpeg not found: install it and put it on PATH, or set MAPLE_FFMPEG to ffmpeg.exe')


VERTEX = struct.Struct('<14f4B3f')  # uv, position, normal, binormal, tangent, 4 bone indices, 3 weights


def colmat(m):
    return np.array([[getattr(m, f'm_{c+1}{r+1}') for c in range(3)] for r in range(3)], dtype=float)


def setmat(target, m):
    for i in range(3):
        for j in range(3):
            setattr(target, f'm_{i+1}{j+1}', float(m[j, i]))


def local(o):
    L = np.eye(4)
    L[:3, :3] = colmat(o.rotation) * o.scale
    L[:3, 3] = [o.translation.x, o.translation.y, o.translation.z]
    return L


def set_local(o, M):
    s = float(np.cbrt(abs(np.linalg.det(M[:3, :3]))))
    setmat(o.rotation, M[:3, :3] / s)
    o.translation.x, o.translation.y, o.translation.z = map(float, M[:3, 3])
    o.scale = s


class Tree:
    """Node hierarchy of a NIF: name -> node, parent links, world matrices."""
    def __init__(self, nif):
        self.parent, self.nodes = {}, {}
        for b in nif.blocks:
            for c in getattr(b, 'children', []) or []:
                if c is not None: self.parent[id(c)] = b
        for b in nif.blocks:
            if isinstance(b, N.NiNode) and not isinstance(b, N.NiMesh): self.nodes[str(b.name)] = b

    def world(self, b):
        M = np.eye(4)
        while b is not None:
            M = local(b) @ M
            b = self.parent.get(id(b))
        return M

    def parent_name(self, name):
        p = self.parent.get(id(self.nodes[name]))
        return str(p.name) if p is not None and str(p.name) in self.nodes else None


def replace_stream(stream, raw, nif):
    import io
    stride = DataStreamData.size_from_components(stream.component_formats)
    stream.num_bytes = len(raw)
    stream.regions[0].start_index = 0
    stream.regions[0].num_indices = len(raw) // stride
    stream.data = DataStreamData.from_stream(io.BytesIO(raw), nif, (len(raw), stream.component_formats))


def write_dds(path, rgba):
    """Uncompressed A8R8G8B8 DDS with a full mip chain (box filtered)."""
    h, w = rgba.shape[:2]
    levels = [np.clip(np.rint(rgba), 0, 255).astype(np.uint8)]
    while levels[-1].shape[0] > 1 or levels[-1].shape[1] > 1:
        a = levels[-1].astype(np.float64)
        a = a[:a.shape[0] // 2 * 2 or 1, :a.shape[1] // 2 * 2 or 1]
        if a.shape[0] > 1: a = (a[0::2] + a[1::2]) / 2
        if a.shape[1] > 1: a = (a[:, 0::2] + a[:, 1::2]) / 2
        levels.append(np.clip(np.rint(a), 0, 255).astype(np.uint8))
    header = struct.pack('<4s7I44x', b'DDS ', 124, 0x1 | 0x2 | 0x4 | 0x8 | 0x1000 | 0x20000, h, w, w * 4, 0, len(levels))
    pixel_format = struct.pack('<2I4s5I', 32, 0x1 | 0x40, b'\0\0\0\0', 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
    caps = struct.pack('<5I', 0x1000 | 0x8 | 0x400000, 0, 0, 0, 0)
    body = b''.join(l[..., [2, 1, 0, 3]].tobytes() for l in levels)  # BGRA in memory
    Path(path).write_bytes(header + pixel_format + caps + body)
