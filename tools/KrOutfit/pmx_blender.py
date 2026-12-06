"""Minimal PMX (MikuMikuDance model, 2.0/2.1) importer for Blender, enough for retarget_blender.py:
mesh (positions, UVs, BDEF1/2/4 + SDEF/QDEF as linear weights), materials with their base texture as an unlit
emission shader, and an armature with the bone hierarchy. Morphs, physics, IK and display frames are ignored.

    exec(compile(open(r'<this file>', encoding='utf-8').read(), 'pmx_blender.py', 'exec'))
    rig, mesh = import_pmx(r'model.pmx', scale)

Axes: MMD is Y up with the model facing -Z and its left hand on +X. The import writes game axes directly
(x, z, y): Z up, facing -Y, left = +X (a reflection, so triangle winding is flipped).
"""
import os, struct
import bpy
from mathutils import Vector


class _R:
    def __init__(self, data): self.d = data; self.p = 0
    def take(self, n): b = self.d[self.p:self.p + n]; self.p += n; return b
    def u(self, fmt): v = struct.unpack_from('<' + fmt, self.d, self.p); self.p += struct.calcsize('<' + fmt); return v
    def i32(self): return self.u('i')[0]
    def f(self, n=1): v = self.u('%df' % n); return v if n > 1 else v[0]
    def b(self): return self.u('B')[0]


def import_pmx(path, scale=1.0, name='PMX'):
    r = _R(open(path, 'rb').read())
    if r.take(4) != b'PMX ': raise ValueError('not a PMX file')
    r.f()
    g = r.take(r.b())
    enc = 'utf-16-le' if g[0] == 0 else 'utf-8'
    add_uv, vsz, tsz, msz, bsz = g[1], g[2], g[3], g[4], g[5]
    def text(): n = r.i32(); return r.take(n).decode(enc, 'replace')
    def idx(size, signed=True):
        fmt = {1: 'b', 2: 'h', 4: 'i'}[size] if signed else {1: 'B', 2: 'H', 4: 'i'}[size]
        return r.u(fmt)[0]
    for _ in range(4): text()
    conv = lambda x, y, z: (x * scale, z * scale, y * scale)

    nv = r.i32()
    pos, uvs, weights = [], [], []
    for _ in range(nv):
        x, y, z = r.f(3); r.f(3); u, v = r.f(2)
        if add_uv: r.f(4 * add_uv)
        t = r.b()
        if t == 0: w = [(idx(bsz), 1.0)]
        elif t == 1:
            a, b_ = idx(bsz), idx(bsz); wa = r.f(); w = [(a, wa), (b_, 1 - wa)]
        elif t in (2, 4):
            ids = [idx(bsz) for _ in range(4)]; ws = r.f(4); w = list(zip(ids, ws))
        elif t == 3:
            a, b_ = idx(bsz), idx(bsz); wa = r.f(); r.f(9); w = [(a, wa), (b_, 1 - wa)]
        else: raise ValueError('weight type %d' % t)
        r.f()                                   # edge scale
        pos.append(conv(x, y, z)); uvs.append((u, 1 - v)); weights.append(w)
    ni = r.i32()
    vi = [idx(vsz, signed=False) for _ in range(ni)]
    tris = [(vi[k], vi[k + 2], vi[k + 1]) for k in range(0, ni, 3)]      # winding flipped with the axis swap
    textures = [text() for _ in range(r.i32())]
    mats = []
    for _ in range(r.i32()):
        mname = text(); text()
        diffuse = r.f(4); r.f(3); r.f(); r.f(3); flags = r.b(); r.f(4); r.f()
        tex = idx(tsz); idx(tsz); r.b()
        if r.b() == 0: idx(tsz)
        else: r.b()
        text(); count = r.i32()
        mats.append((mname, diffuse, tex, count, flags))
    bones = []
    for _ in range(r.i32()):
        bname = text(); text()
        x, y, z = r.f(3); parent = idx(bsz); r.i32(); fl = r.u('H')[0]
        if fl & 0x1: tail = ('bone', idx(bsz))
        else: tail = ('offset', r.f(3))
        if fl & 0x300: idx(bsz); r.f()
        if fl & 0x400: r.f(3)
        if fl & 0x800: r.f(6)
        if fl & 0x2000: r.i32()
        if fl & 0x20:
            idx(bsz); r.i32(); r.f()
            for _ in range(r.i32()):
                idx(bsz)
                if r.b(): r.f(6)
        bones.append(dict(name=bname, pos=conv(x, y, z), parent=parent, tail=tail, deform=bool(fl & 0x8) or True))

    # ---- armature ----
    arm_data = bpy.data.armatures.new(name + '_rig')
    rig = bpy.data.objects.new(name + '_rig', arm_data)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode='EDIT')
    ebs = []
    for b in bones:
        eb = arm_data.edit_bones.new(b['name']); eb.head = Vector(b['pos']); ebs.append(eb)
    for b, eb in zip(bones, ebs):
        if b['tail'][0] == 'bone' and 0 <= b['tail'][1] < len(bones) and b['tail'][1] != bones.index(b):
            t = Vector(bones[b['tail'][1]]['pos'])
        elif b['tail'][0] == 'offset' and Vector(b['tail'][1]).length > 1e-6:
            o = b['tail'][1]; t = eb.head + Vector(conv(*o))
        else:
            t = eb.head + Vector((0, 0, 0.5 * scale))
        if (t - eb.head).length < 1e-5 * max(scale, 1e-6): t = eb.head + Vector((0, 0, 0.5 * scale))
        eb.tail = t
        if 0 <= b['parent'] < len(ebs): eb.parent = ebs[b['parent']]
    bpy.ops.object.mode_set(mode='OBJECT')

    # ---- mesh ----
    me = bpy.data.meshes.new(name)
    me.from_pydata(pos, [], tris); me.update()
    uv = me.uv_layers.new(name='UVMap')
    for poly in me.polygons:
        for li, v in zip(poly.loop_indices, poly.vertices): uv.data[li].uv = uvs[v]
    folder = os.path.dirname(path)
    cache = {}
    face = 0
    for mname, diffuse, tex, count, flags in mats:
        m = bpy.data.materials.new(mname); m.use_nodes = True
        nt = m.node_tree; nt.nodes.clear()
        out = nt.nodes.new('ShaderNodeOutputMaterial'); em = nt.nodes.new('ShaderNodeEmission')
        nt.links.new(em.outputs['Emission'], out.inputs['Surface'])
        if 0 <= tex < len(textures):
            p = os.path.join(folder, textures[tex].replace('\\', os.sep))
            if p not in cache:
                try: cache[p] = bpy.data.images.load(p)
                except RuntimeError: cache[p] = None
            if cache[p] is not None:
                ti = nt.nodes.new('ShaderNodeTexImage'); ti.image = cache[p]
                nt.links.new(ti.outputs['Color'], em.inputs['Color'])
        else:
            em.inputs['Color'].default_value = (*diffuse[:3], 1)
        me.materials.append(m)
        for k in range(face, face + count // 3): me.polygons[k].material_index = len(me.materials) - 1
        face += count // 3
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    for b in bones: obj.vertex_groups.new(name=b['name'])
    for i, w in enumerate(weights):
        for bi, wt in w:
            if 0 <= bi < len(bones) and wt > 0: obj.vertex_groups[bi].add([i], wt, 'ADD')
    obj.parent = rig
    mod = obj.modifiers.new('arm', 'ARMATURE'); mod.object = rig
    print('pmx', os.path.basename(path), len(pos), 'verts', len(tris), 'tris', len(mats), 'materials', len(bones), 'bones')
    return rig, obj, [(m[0], m[3] // 3, m[1][3], textures[m[2]] if 0 <= m[2] < len(textures) else '') for m in mats]
