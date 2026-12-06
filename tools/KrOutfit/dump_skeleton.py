"""Dump the Bip01 skeleton (name, parent, world matrix) of a suit/body NIF to JSON, for rigging in Blender.

    python dump_skeleton.py <in.nif> <out.json>
"""
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from suitlib import N, NifFile, Tree


def main():
    if len(sys.argv) != 3: sys.exit(__doc__)
    nif = NifFile.from_path(sys.argv[1])
    tree = Tree(nif)
    bones = {}
    for name, node in tree.nodes.items():
        bones[name] = dict(parent=tree.parent_name(name), world=tree.world(node).round(5).tolist())
    meshes = [str(b.name) for b in nif.blocks if isinstance(b, N.NiMesh)]
    Path(sys.argv[2]).write_text(json.dumps(dict(bones=bones, meshes=meshes), indent=1), encoding='utf-8')
    print(len(bones), 'bones;', 'meshes', meshes)


if __name__ == '__main__':
    main()
