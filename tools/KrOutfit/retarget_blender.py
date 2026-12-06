"""Rigged Blender character -> workshop suit mesh (Blender side: run inside Blender, Scripting workspace or MCP).

    exec(compile(open(r'<this file>', encoding='utf-8').read(), 'retarget_blender.py', 'exec'))
    run(CONFIG)          # CONFIG: see bigfish_blender.py / taffy_blender.py

Steps (all in one call):
 1. take the listed mesh objects in the rig's REST pose, modifiers evaluated (masks, solidify, geometry nodes),
    vertex groups kept; decimate each to its budget;
 2. join them, give the result a packed atlas UV and bake the materials' emission (they are unlit toon shaders)
    into one texture;
 3. retarget: every source deform bone maps to a player Bip01 bone (CONFIG['map'], unmapped bones fall back to their
    nearest mapped ancestor, or to CONFIG['fallback']); each source bone gets the rigid transform that moves its head
    onto the player joint and turns its direction onto the player bone direction, so the mesh lands in the player's
    bind pose (A-pose) with its joints exactly on the player skeleton, and its weights go to the mapped Bip01 bones;
 4. write <work>/<stem>_mesh.npz (V: pos3 normal3 uv2 with v from the top, T, W, names), <stem>_body.png, icon_256.png
    for prepare_naiwa_suit.py --stem <stem>.
Source orientation: CONFIG['to_ms2'] is a 3x3 matrix from Blender world axes to game axes (game: Z up, facing -Y,
character's left = +X); CONFIG['scale'] the uniform scale applied after it.
"""
import bpy, bmesh, json, math
import numpy as np
from mathutils import Vector, Matrix


LOG = None


def log(*a):
    """print, and append to <work>/run.log so a run the MCP call timed out on can still be followed."""
    import time
    msg = time.strftime('%H:%M:%S ') + ' '.join(str(x) for x in a)
    print(msg)
    if LOG:
        with open(LOG, 'a', encoding='utf-8') as f: f.write(msg + chr(10))


def sm(x):
    x = np.clip(x, 0, 1); return x * x * (3 - 2 * x)


def rot_between(a, b):
    """Rotation matrix (3x3) turning direction a onto direction b by the smallest angle."""
    a = a / np.linalg.norm(a); b = b / np.linalg.norm(b)
    v = np.cross(a, b); c = float(a @ b)
    if np.linalg.norm(v) < 1e-8:
        if c > 0: return np.eye(3)
        p = np.cross(a, [1, 0, 0]) if abs(a[0]) < 0.9 else np.cross(a, [0, 1, 0]); p /= np.linalg.norm(p)
        return 2 * np.outer(p, p) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx * (1 / (1 + c))


def evaluated_copy(obj, name):
    """A new object holding obj's evaluated mesh in world space, with vertex groups."""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)
    me.transform(obj.matrix_world)
    new = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(new)
    for g in obj.vertex_groups: new.vertex_groups.new(name=g.name)
    # Materials may read object properties (Attribute node, type OBJECT: the bigfish face picks its mouth shape from
    # mouth_smile etc.); without them every expression reads 0 and the mouth turned into a pout.
    for k in obj.keys():
        if isinstance(obj[k], (int, float)): new[k] = obj[k]
    return new


def decimate(obj, budget):
    n = len(obj.data.vertices)
    if budget and n > budget:
        mod = obj.modifiers.new('dec', 'DECIMATE'); mod.ratio = budget / n
        select_only([obj], obj); bpy.ops.object.modifier_apply(modifier='dec')


def split_face(cp, fc):
    """Decimate the head of a body mesh gently and the rest hard, and tag the head vertices 'is_face'.
    (bigfish v3: one 44k body budget of 12k turned the face into big facets that the game lit as dark patches.)"""
    gi = cp.vertex_groups[fc['bone']].index
    head = np.zeros(len(cp.data.vertices), bool)
    for v in cp.data.vertices:
        for g in v.groups:
            if g.group == gi and g.weight > 0.5: head[v.index] = True
    rest = cp.copy(); rest.data = cp.data.copy(); bpy.context.scene.collection.objects.link(rest)
    for obj, keep_head in ((cp, True), (rest, False)):
        bm = bmesh.new(); bm.from_mesh(obj.data); bm.faces.ensure_lookup_table()
        kill = [f for f in bm.faces if all(head[v.index] for v in f.verts) != keep_head]
        bmesh.ops.delete(bm, geom=kill, context='FACES')
        bm.to_mesh(obj.data); bm.free()
    decimate(cp, fc['budget']); decimate(rest, fc['rest_budget'])
    a = cp.data.attributes.new('is_face', 'INT', 'POINT'); a.data.foreach_set('value', [1] * len(cp.data.vertices))
    select_only([cp, rest], cp); bpy.ops.object.join()
    print('face split: head', fc['budget'], 'rest', fc['rest_budget'], '->', len(cp.data.vertices))
    return cp


def boost_islands(me, layer, flag, factor):
    """Scale the UV islands made of flagged vertices (the face) by factor, so packing gives them more texels: the
    1-2 px mouth line vanished in game under mip-mapping."""
    flags = np.zeros(len(me.vertices), int); me.attributes[flag].data.foreach_get('value', flags)
    bm = bmesh.new(); bm.from_mesh(me); bm.faces.ensure_lookup_table()
    uvl = bm.loops.layers.uv[layer]
    parent = list(range(len(bm.faces)))
    def find(i):
        while parent[i] != i: parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for e in bm.edges:
        if len(e.link_faces) != 2: continue
        a, b = e.link_faces
        same = True
        for v in e.verts:
            ua = next(l[uvl].uv for l in a.loops if l.vert == v); ub = next(l[uvl].uv for l in b.loops if l.vert == v)
            if (ua - ub).length > 1e-6: same = False
        if same: parent[find(a.index)] = find(b.index)
    groups = {}
    for f in bm.faces: groups.setdefault(find(f.index), []).append(f)
    n = 0
    for fs in groups.values():
        if sum(all(flags[v.index] for v in f.verts) for f in fs) * 2 < len(fs): continue
        loops = [l for f in fs for l in f.loops]
        c = sum((l[uvl].uv for l in loops), Vector((0, 0))) / len(loops)
        for l in loops: l[uvl].uv = c + (l[uvl].uv - c) * factor
        n += 1
    bm.to_mesh(me); bm.free()
    print('boosted face islands', n, 'x', factor)


def select_only(objs, active):
    for x in bpy.context.view_layer.objects: x.select_set(False)
    for x in objs: x.select_set(True)
    bpy.context.view_layer.objects.active = active


def run(C):
    global LOG
    work = C['work']
    LOG = work + 'run.log'
    open(LOG, 'w').close()
    log('start', C['stem'])
    skel = json.load(open(work + 'skel_m.json', encoding='utf-8'))['bones']
    tpos = {n: np.array(b['world'])[:3, 3] for n, b in skel.items()}
    rig = bpy.data.objects[C['rig']]
    for r in C.get('rest_rigs', [C['rig']]): bpy.data.objects[r].data.pose_position = 'REST'
    for o in bpy.data.objects:
        if o.type == 'MESH' and o.name not in C['meshes']: o.hide_render = True
    bpy.context.view_layer.update()

    # ---- 1. evaluated, decimated copies ----
    parts = []
    for name, budget in C['meshes'].items():
        src = bpy.data.objects[name]
        for md in src.modifiers:
            if md.type == 'ARMATURE': md.show_viewport = False      # rest pose anyway; keeps groups intact
        cp = evaluated_copy(src, 'P_' + name)
        for k, v in C.get('object_props', {}).get(name, {}).items(): cp[k] = v      # e.g. a face expression
        for md in src.modifiers:
            if md.type == 'ARMATURE': md.show_viewport = True
        n0 = len(cp.data.vertices)
        fc = C.get('face')
        if fc and name == fc['part']:
            cp = split_face(cp, fc)
        elif budget and n0 > budget:
            decimate(cp, budget)
        # Solidified cloth: the inner shell (its own material) shares the outer shell's UVs and is joined to it at the
        # rim, so both land in one UV island and the bake of the dark lining painted over the lace. Cut the mesh
        # wherever the material changes so each shell is its own island.
        bm = bmesh.new(); bm.from_mesh(cp.data)
        # Decimation leaves zero-area slivers with wide UVs (shoe linings); island scale averaging blew one of them up
        # to the whole atlas. Drop them.
        bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=bm.edges[:])
        slivers = [f for f in bm.faces if f.calc_area() < 1e-9]
        if slivers: bmesh.ops.delete(bm, geom=slivers, context='FACES')
        cut = [e for e in bm.edges if len(e.link_faces) == 2 and e.link_faces[0].material_index != e.link_faces[1].material_index]
        if cut: bmesh.ops.split_edges(bm, edges=cut)
        # Linings of solidified cloth (C['drop_materials']): after decimation the two shells cross each other and the
        # dark lining shows through the lace in patches (pushing it either way did not cure it). Drop the lining.
        drop = {i for i, m in enumerate(cp.data.materials) if m and any(m.name.startswith(p) for p in C.get('drop_materials', []))}
        if drop: bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index in drop], context='FACES')
        bm.to_mesh(cp.data); bm.free()
        cp['source'] = name
        attr = cp.data.attributes.new('part_id', 'INT', 'POINT')
        attr.data.foreach_set('value', [len(parts)] * len(cp.data.vertices))
        log('part', name, n0, '->', len(cp.data.vertices))
        parts.append(cp)
    part_names = [p['source'] for p in parts]
    # parent-bone parented meshes without vertex groups (headdress): one group for the whole part
    for p in parts:
        if len(p.data.vertices) and not any(len(v.groups) for v in p.data.vertices[:50]):
            bone = C['rigid'].get(p['source'])
            if bone:
                g = p.vertex_groups.get(bone) or p.vertex_groups.new(name=bone)
                g.add(list(range(len(p.data.vertices))), 1.0, 'REPLACE')

    log('step 2 join/atlas')
    # ---- 2. join, atlas UV, bake emission ----
    # Each part's render UV becomes 'SRC_UV' so the joined mesh has one layer the plain texture nodes read. Other UV
    # layers stay: the bigfish face draws its eyes and mouth through 'Expression_Reference_Front' (dropping it, or
    # pointing those nodes at the render UV, turned her smile into a pout).
    render_names = set()
    for p in parts:
        uvs = p.data.uv_layers
        render = next((u for u in uvs if u.active_render), uvs[0] if len(uvs) else None)
        if render is None: render = uvs.new(name='UVMap')
        render_names.add(render.name)
        render.name = 'SRC_UV'
    select_only(parts, parts[0]); bpy.ops.object.join()
    J = parts[0]; J.name = 'SUIT'
    me = J.data
    # The atlas starts as a copy of the source UVs and only re-packs their islands: the source seams stay the only
    # seams (a fresh smart projection cut the decimated mesh into ~2x as many export vertices as it has).
    atlas_uv = me.uv_layers.new(name='ATLAS', do_init=True)
    me.uv_layers.active = atlas_uv
    me.uv_layers['SRC_UV'].active_render = True
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.select_all(action='SELECT')
    bpy.ops.uv.average_islands_scale()
    bpy.ops.object.mode_set(mode='OBJECT')
    fc = C.get('face')
    if fc and fc.get('uv_boost', 1) != 1 and 'is_face' in me.attributes:
        log('boost islands'); boost_islands(me, 'ATLAS', 'is_face', fc['uv_boost']); log('boosted')
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT'); bpy.ops.uv.select_all(action='SELECT')
    log('pack'); bpy.ops.uv.pack_islands(margin=0.002, rotate=True, scale=True); log('packed')
    bpy.ops.object.mode_set(mode='OBJECT')
    TEX = C['texture']
    img = bpy.data.images.new('suit_bake', TEX, TEX, alpha=False)
    for m in me.materials:
        if m is None or not m.use_nodes: continue
        # node-based UV lookups by name (UV Map nodes / Attribute) referred to the original layer names
        for nd in m.node_tree.nodes:
            if nd.type == 'UVMAP' and (nd.uv_map in render_names or nd.uv_map == ''): nd.uv_map = 'SRC_UV'
            if nd.type == 'TEX_IMAGE': nd.select = False
        t = m.node_tree.nodes.new('ShaderNodeTexImage'); t.image = img; t.name = 'BAKE_TARGET'
        m.node_tree.nodes.active = t
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 4
    scene.render.bake.margin = 6
    select_only([J], J)
    log('baking')
    bpy.ops.object.bake(type='EMIT')
    log('baked')
    # (do not touch colorspace here: on a generated image that regenerates it and throws the bake away)
    img.filepath_raw = work + C['stem'] + '_body.png'; img.file_format = 'PNG'
    img.save()
    px = np.array(img.pixels[:]).reshape(-1, 4)
    print('bake coverage', round(float((px[:, :3].sum(1) > 0.003).mean()), 3), 'mean', px[:, :3].mean(0).round(3))

    log('step 3 retarget')
    # ---- 3. retarget ----
    bones = {b.name: b for b in rig.data.bones}
    mw = np.array(rig.matrix_world)
    cob = np.array([v.co for v in me.vertices])                      # joined object sits at the origin: world space
    floor_b = cob[:, 2].min()
    scale = C.get('scale')
    if scale is None:                                                 # match one joint's height to the player's
        sb, tb = C['match']
        scale = tpos[tb][2] / ((mw[:3, :3] @ np.array(bones[sb].head_local) + mw[:3, 3])[2] - floor_b)
    to_ms2 = np.array(C['to_ms2'], float) * scale
    print('scale', round(scale, 2), 'height', round((cob[:, 2].max() - floor_b) * scale, 1))
    def src(p): return (to_ms2 @ (mw[:3, :3] @ np.array(p) + mw[:3, 3]))
    co = cob @ to_ms2.T
    floor = co[:, 2].min()
    off = np.array([0, 0, -floor]) + np.array(C.get('offset', (0, 0, 0)))
    co += off
    head = {n: src(b.head_local) + off for n, b in bones.items()}
    tail = {n: src(b.tail_local) + off for n, b in bones.items()}
    def target_of(name):
        b = bones.get(name)
        while b is not None:
            if b.name in C['map']: return b.name
            b = b.parent
        return None
    M = {}                                   # mapped source bone -> (R, translation) game space
    for sname, (tname, tchild) in C['map'].items():
        sdir = (head[C['dir_child'][sname]] if sname in C.get('dir_child', {}) else tail[sname]) - head[sname]
        if tchild is None:                                              # torso: keep the source orientation
            R = np.eye(3)
            if not C.get('torso_snap', True):
                # MMD's 下半身 starts at the waist, not at the hip joint like Bip01 Pelvis: snapping it dragged the
                # skirt 10 units down the legs. Leave torso bones where the uniform scale put them.
                M[sname] = (R, np.zeros(3)); continue
        else:
            tdir = tpos[tchild] - tpos[tname] if isinstance(tchild, str) else np.array(tchild, float)
            R = rot_between(sdir, tdir)
        M[sname] = (R, tpos[tname] - R @ head[sname])
    groups = [g.name for g in J.vertex_groups]
    gmap = {}                                 # vertex group index -> mapped source bone; helper groups are ignored
    extra = {}
    for rname, bone in C.get('extra_rigs', {}).items():
        for b in bpy.data.objects[rname].data.bones: extra[b.name] = bone
    for gi, g in enumerate(groups):
        if g in bones and bones[g].use_deform: gmap[gi] = target_of(g) or C['fallback']
        elif g in extra: gmap[gi] = target_of(extra[g]) or C['fallback']
        elif g in C.get('rigid', {}).values(): gmap[gi] = target_of(g) or C['fallback']
    names = sorted({C['map'][s][0] for s in M})
    W = np.zeros((len(co), len(names)))
    P = np.zeros_like(co); Nrm = np.zeros_like(co)
    nrm_src = np.array([v.normal for v in me.vertices]) @ to_ms2.T
    for vi, v in enumerate(me.vertices):
        acc = {}
        for g in v.groups:
            if g.weight <= 0 or g.group not in gmap: continue
            s = gmap.get(g.group)
            acc[s] = acc.get(s, 0) + g.weight
        if not acc: acc = {C['fallback']: 1.0}
        tot = sum(acc.values())
        for s, w in acc.items():
            R, t = M[s]; w /= tot
            P[vi] += w * (R @ co[vi] + t); Nrm[vi] += w * (R @ nrm_src[vi])
            W[vi, names.index(C['map'][s][0])] += w
    part_id = np.zeros(len(co), int); me.attributes['part_id'].data.foreach_get('value', part_id)
    print('unweighted (fallback) vertices', int(sum(1 for v in me.vertices if not any(g.group in gmap and g.weight > 0 for g in v.groups))))
    # optional per-part override (e.g. long hair: Head blending into a spine bone downwards)
    for pname, fn in C.get('weight_override', {}).items():
        idx = part_names.index(pname)
        sel = part_id == idx
        fn(P, W, names, sel, tpos)
    # optional: long hair picked by material, rigid on the head above the neck and easing onto the neck bone below
    hb = C.get('hair_blend')
    if hb:
        mats = {i for i, m in enumerate(me.materials) if m and m.name in hb['materials']}
        sel = np.zeros(len(co), bool)
        for poly in me.polygons:
            if poly.material_index in mats: sel[list(poly.vertices)] = True
        neck = tpos['Bip01 Neck'][2]
        t = sm((neck - P[:, 2]) / hb.get('span', 30.0))
        h, n = names.index('Bip01 Head'), names.index(hb.get('to', 'Bip01 Neck'))
        W[sel] = 0; W[sel, h] = 1 - t[sel]; W[sel, n] = t[sel]
        print('hair blend vertices', int(sel.sum()))
    Nrm /= np.maximum(np.linalg.norm(Nrm, axis=1, keepdims=True), 1e-9)
    # optional: a part that swings (hair_physics.py). Its triangles leave the suit mesh; they are exported with their
    # weights on the part's own rig bones (raw names, 'Root' = nothing / the rig root) and that rig's bone positions,
    # all in game space like the suit.
    phys = C.get('physics'); PW = None
    if phys:
        psel = part_id == part_names.index(phys['part'])
        prig = bpy.data.objects[phys['rig']]
        pbones = [b for b in prig.data.bones]
        pnames = [b.name for b in pbones]
        hw = np.array(prig.matrix_world)
        Rh, th = M[target_of(C['extra_rigs'][phys['rig']])]
        def psrc(p): return Rh @ (to_ms2 @ (hw[:3, :3] @ np.array(p) + hw[:3, 3]) + off) + th
        pcols = ['Root'] + [n for n in pnames if n != phys.get('root', pnames[0])]
        PW = np.zeros((len(co), len(pcols)))
        for vi in np.nonzero(psel)[0]:
            v = me.vertices[int(vi)]
            for gg in v.groups:
                nm = groups[gg.group]
                if gg.weight > 0 and nm in pnames:
                    PW[vi, pcols.index(nm) if nm in pcols else 0] += gg.weight
            if PW[vi].sum() <= 0: PW[vi, 0] = 1.0
        phys_bones = dict(bones=np.array(pnames), bone_pos=np.array([psrc(b.head_local) for b in pbones]),
                          bone_parent=np.array([b.parent.name if b.parent else '' for b in pbones]))
        print('physics part', phys['part'], int(psel.sum()), 'vertices', len(pnames), 'bones')
    if fc and 'is_face' in me.attributes:
        isf = np.zeros(len(co), int); me.attributes['is_face'].data.foreach_get('value', isf)
        sel = isf > 0
        c = (P[sel].min(0) + P[sel].max(0)) / 2
        sphere = P[sel] - c; sphere /= np.maximum(np.linalg.norm(sphere, axis=1, keepdims=True), 1e-9)
        front = np.array(fc.get('front_normal', (0, -1, -0.15)), float); front /= np.linalg.norm(front)
        t = sm((sphere @ np.array([0, -1.0, 0]) - 0.1) / 0.5)[:, None]   # 1 on the front of the face
        nn = sphere * (1 - t) + front * t
        Nrm[sel] = nn / np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-9)
        print('face normals', int(sel.sum()))
    # Feet: putting the source ankle on the player's foot bone (9.7) sinks the sole into the floor (or leaves it
    # floating). Move whatever follows the ground bones so the sole is back on z = 0.
    for tb in C.get('ground_bones', []):
        if tb not in names: continue
        w = W[:, names.index(tb)]
        dom = w > 0.5
        if dom.any() and abs(P[dom, 2].min()) > 0.05:      # sunk in, or floating above the floor
            lift = -P[dom, 2].min(); P[:, 2] += w * lift
            print('lift', tb, round(lift, 1))

    log('step 4 export')
    # ---- 4. export per corner (split by atlas UV / normal) ----
    me.calc_loop_triangles()
    uvl = me.uv_layers['ATLAS'].data
    verts, wts, index, tris = [], [], {}, []
    hverts, hwts, hindex, htris = [], [], {}, []
    for lt in me.loop_triangles:
        vis = [me.loops[li].vertex_index for li in lt.loops]
        hair_tri = phys is not None and all(psel[vi] for vi in vis)
        vl, wl, ix, tl = (hverts, hwts, hindex, htris) if hair_tri else (verts, wts, index, tris)
        t = []
        for li in lt.loops:
            vi = me.loops[li].vertex_index; u, vv = uvl[li].uv
            key = (vi, round(u, 6), round(vv, 6))
            if key not in ix:
                ix[key] = len(vl)
                vl.append((*P[vi], *Nrm[vi], u, 1 - vv)); wl.append(PW[vi] if hair_tri else W[vi])
            t.append(ix[key])
        tl.append(t)
    if phys:
        np.savez(work + C['stem'] + '_hair.npz', V=np.array(hverts), T=np.array(htris), W=np.array(hwts),
                 names=np.array(pcols), **phys_bones)
        print('hair', len(hverts), 'verts', len(htris), 'tris')
    V = np.array(verts); T = np.array(tris); Wv = np.array(wts)
    keep = Wv.sum(0) > 0
    names_k = [n for n, k in zip(names, keep) if k]; Wv = Wv[:, keep]; Wv /= Wv.sum(1, keepdims=True)
    np.savez(work + C['stem'] + '_mesh.npz', V=V, T=T, W=Wv, names=np.array(names_k))
    print('final', len(V), 'verts', len(T), 'tris', 'bones', names_k, 'bounds', V[:, :3].min(0).round(1), V[:, :3].max(0).round(1))

    log('step 5 preview')
    # ---- 5. preview + icon ----
    for o in bpy.data.objects:
        if o.type == 'MESH': o.hide_render = True; o.hide_set(True)
    fm = bpy.data.meshes.new('CL'); fm.from_pydata([tuple(v[:3]) for v in V], [], [tuple(int(i) for i in t) for t in T]); fm.update()
    uv = fm.uv_layers.new(name='UVMap')
    for p in fm.polygons:
        for li, vi in zip(p.loop_indices, p.vertices): uv.data[li].uv = (V[vi, 6], 1 - V[vi, 7])
    final = bpy.data.objects.new('CL', fm); scene.collection.objects.link(final)
    shown = bpy.data.images.load(work + C['stem'] + '_body.png', check_existing=False)
    fmat = bpy.data.materials.new('suit_final'); fmat.use_nodes = True
    fnode = fmat.node_tree.nodes.new('ShaderNodeTexImage'); fnode.image = shown
    fmat.node_tree.links.new(fnode.outputs['Color'], next(nd for nd in fmat.node_tree.nodes if nd.type == 'BSDF_PRINCIPLED').inputs['Base Color'])
    fm.materials.append(fmat)
    for c in [c for c in bpy.data.objects if c.type == 'CAMERA']: bpy.data.objects.remove(c)
    cam_data = bpy.data.cameras.new('shot'); cam_data.type = 'ORTHO'
    cam = bpy.data.objects.new('shot', cam_data); scene.collection.objects.link(cam); scene.camera = cam
    scene.render.engine = 'BLENDER_WORKBENCH'
    sh = scene.display.shading; sh.light = 'FLAT'; sh.color_type = 'TEXTURE'; sh.show_shadows = False; sh.show_cavity = False
    scene.view_settings.view_transform = 'Standard'
    scene.render.image_settings.file_format = 'PNG'; scene.render.image_settings.color_mode = 'RGBA'
    H = V[:, 2].max()
    def shot(path, loc, target, scale, size, transparent):
        cam.location = loc; cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
        cam_data.ortho_scale = scale; scene.render.resolution_x, scene.render.resolution_y = size
        scene.render.film_transparent = transparent; scene.render.filepath = path; bpy.ops.render.render(write_still=True)
    for nm, loc in (('front', (0, -400, H / 2)), ('side', (400, 0, H / 2)), ('back', (0, 400, H / 2))):
        shot(work + 'stand_' + nm + '.png', loc, (0, 0, H / 2), H * 1.1, (500, 500), False)
    shot(work + 'icon_256.png', (-120, -380, H * 0.75), (0, 0, H * 0.63), H * 0.7, (256, 256), True)
    bpy.ops.wm.save_as_mainfile(filepath=work + C['stem'] + '_convert.blend')
