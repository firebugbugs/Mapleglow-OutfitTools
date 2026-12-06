"""Put a mesh retargeted in Blender (retarget_blender.py) into the workshop suit NIF layout.

Input  <work>/<stem>_mesh.npz (V: pos3 normal3 uv2, T, W, names), <stem>_body.png, icon_256.png  (from Blender)
       <work>/template/m.nif, f.nif   any approved workshop suit from the launcher cache, e.g. 12299810 (see README)
Output <out>/m.nif f.nif ws_<prefix>_<name>.dds icon.png suit-report.json   (for Pack-Suit.ps1)

The template supplies the player skeleton, the CL material and the PA/GL/SH placeholders; only the CL geometry
and the texture name are replaced.

    python prepare_naiwa_suit.py --work D:\\suit\\work --out D:\\suit\\out --stem mysuit --texture ws_3fa91c07_body.dds
(The name is historical: the first suit built this way was the "naiwa" frog.)
"""
from pathlib import Path
import argparse
import hashlib
import json
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import suitlib as G
from suitlib import N, NifFile, np

TEXTURE_NAME = re.compile(r'^ws_[0-9a-f]{8}_[a-z0-9_]{1,40}\.dds$')


def template_dir(work):
    for name in ('template', 'gwen'):  # 'gwen' = folder name used by older versions of the guide
        d = work / name
        if (d / 'm.nif').exists() and (d / 'f.nif').exists(): return d
    sys.exit(f'Template not found: put m.nif and f.nif of a workshop suit into {work / "template"} (see README step 1)')


def texture_names(nif):
    return {str(p.base_texture.source.file_name) for b in nif.blocks if isinstance(b, N.NiMesh)
            for p in b.properties if isinstance(p, N.NiTexturingProperty) and p.base_texture.source is not None}


def build(template, mesh, out_path, texture):
    nif = NifFile.from_path(str(template))
    old_textures = texture_names(nif)
    tree = G.Tree(nif)
    V, T, W, names = mesh['V'], mesh['T'], mesh['W'], [str(n) for n in mesh['names']]
    if len(V) > 65535: raise ValueError('Too many vertices for 16-bit indices (lower the budgets in your Blender config)')
    missing = [n for n in names if n not in tree.nodes]
    if missing: raise ValueError('Skeleton lacks ' + ', '.join(missing))
    root = nif.roots[0]
    cl = next((b for b in nif.blocks if isinstance(b, N.NiMesh) and str(b.name) == 'CL'), None)
    if cl is None: raise ValueError(f'{template} has no CL mesh: use a workshop suit as the template')
    refs = {}
    for r in cl.datastreams:
        for c in r.component_semantics: refs[str(c.name)] = r
    out = bytearray()
    for row, w in zip(V, W):
        pos, nor, uv = row[0:3], row[3:6], row[6:8]
        nor = nor / max(np.linalg.norm(nor), 1e-9)
        tan = np.cross([0.0, 0.0, 1.0], nor)
        if np.linalg.norm(tan) < 1e-4: tan = np.array([1.0, 0.0, 0.0])
        tan /= np.linalg.norm(tan)
        binormal = np.cross(nor, tan)
        top = sorted(range(len(names)), key=lambda i: -w[i])[:4]
        ws = np.array([w[i] for i in top]); ws = ws / ws.sum()
        out += G.VERTEX.pack(*uv, *pos, *nor, *binormal, *tan, *top, *ws[:3])
    G.replace_stream(refs['POSITION_BP'].stream, bytes(out), nif)
    G.replace_stream(refs['INDEX'].stream, T.astype('<u2').tobytes(), nif)
    G.replace_stream(refs['BONE_PALETTE'].stream, np.arange(len(names), dtype='<u2').tobytes(), nif)
    skin = cl.modifiers[0]
    skin.skeleton_root = root
    skin.num_bones = len(names)
    for field in ('bones', 'bone_transforms', 'bone_bounds'): skin.reset_field(field)
    skin.bones[:] = [tree.nodes[n] for n in names]
    for i, n in enumerate(names):
        G.set_local(skin.bone_transforms[i], np.linalg.inv(tree.world(tree.nodes[n])))
        c = skin.bone_bounds[i].center; c.x = c.y = c.z = 0.0
        skin.bone_bounds[i].radius = 400
    pts = V[:, :3]; center = (pts.min(0) + pts.max(0)) / 2
    s = cl.bounding_sphere
    s.center.x, s.center.y, s.center.z = map(float, center)
    s.radius = float(np.linalg.norm(pts - center, axis=1).max() + 30)
    for prop in cl.properties:
        if isinstance(prop, N.NiTexturingProperty): prop.base_texture.source.file_name = texture
    keep = [c for c in root.children if c is not None and not str(c.name).startswith('CL_')]
    for other in keep:
        # Placeholders share the CL material, so nothing else references a template texture.
        if isinstance(other, N.NiMesh) and other is not cl:
            other.num_properties = cl.num_properties; other.reset_field('properties'); other.properties[:] = list(cl.properties)
            other.num_extra_data_list = cl.num_extra_data_list; other.reset_field('extra_data_list')
            other.extra_data_list[:] = list(cl.extra_data_list)
    root.num_children = len(keep); root.reset_field('children'); root.children[:] = keep
    out_path.parent.mkdir(parents=True, exist_ok=True)
    NifFile.to_path(str(out_path), nif)
    raw = out_path.read_bytes()
    for old in old_textures - {texture}:
        if old.encode() in raw: raise ValueError(f'Template texture name {old} survived')
    check = NifFile.from_path(str(out_path))
    return dict(file=out_path.name, bytes=len(raw), vertices=len(V), triangles=len(T), bones=names,
                meshes=sorted(str(b.name) for b in check.blocks if isinstance(b, N.NiMesh)),
                textures=sorted(texture_names(check)), sha256=hashlib.sha256(raw).hexdigest())


def read_png(ffmpeg, path):
    probe = subprocess.run([str(ffmpeg), '-hide_banner', '-i', str(path)], capture_output=True, text=True).stderr
    w, h = map(int, re.search(r', (\d+)x(\d+)', probe).groups())
    raw = subprocess.run([str(ffmpeg), '-loglevel', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgba', '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w, 4).astype(np.float64)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--work', required=True, type=Path, help='Blender output folder (retarget CONFIG work)')
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--stem', required=True, help='<work>/<stem>_mesh.npz and <stem>_body.png')
    ap.add_argument('--texture', required=True, help='ws_<8 hex>_<name>.dds written into the NIFs; pick a new random prefix')
    args = ap.parse_args()
    if not TEXTURE_NAME.match(args.texture):
        sys.exit('--texture must look like ws_3fa91c07_body.dds (ws_ + 8 lowercase hex + _ + lowercase name + .dds)')
    ffmpeg = G.find_ffmpeg()
    tpl = template_dir(args.work)
    mesh = np.load(args.work / f'{args.stem}_mesh.npz')
    reports = [build(tpl / f'{g}.nif', mesh, args.out / f'{g}.nif', args.texture) for g in ('m', 'f')]
    img = read_png(ffmpeg, args.work / f'{args.stem}_body.png')
    # Unbaked texels are pure black; mips would pull that into the island edges. Fill them with the median colour.
    empty = img[..., :3].sum(-1) == 0
    if (~empty).any(): img[empty, :3] = np.median(img[~empty][:, :3], axis=0)
    img[..., 3] = 255
    G.write_dds(args.out / args.texture, img)
    subprocess.run([str(ffmpeg), '-loglevel', 'error', '-y', '-i', str(args.work / 'icon_256.png'),
                    '-vf', 'scale=128:128:flags=lanczos', str(args.out / 'icon.png')], check=True)
    (args.out / 'suit-report.json').write_text(json.dumps(reports, indent=1), encoding='utf-8')
    for r in reports: print(r['file'], r['bytes'], 'bytes', r['vertices'], 'verts', r['triangles'], 'tris', r['meshes'])


if __name__ == '__main__':
    main()
