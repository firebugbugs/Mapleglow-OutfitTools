"""Example config for an MMD (PMX) model, using the standard Japanese MMD bone names. It was written for a
cat-eared PMX character; the model itself is not part of this repository.
Run inside Blender (Scripting workspace or an MCP-driven Blender), in two separate runs (the import leaves the
context without an active object):
    1) exec(...pmx_blender.py); import_pmx(r'D:\\suit\\src\\model.pmx', 1.0, 'Taffy')   [IMPORT below]
    2) exec(compile(open(r'<this file>', encoding='utf-8').read(), 'taffy_blender.py', 'exec'))
For your own model: change KROUTFIT, IMPORT, the object names (rig, meshes) and drop_materials (see README).
The PMX imports in game axes already. Her proportions are close to a MS2 character (head ~41 % of her height, neck
at 58.6 %), so a plain uniform scale (neck -> 77) and the joint mapping below are enough. MMD deforms with the "D"
bones (足D, ひざD, 腕D ...) and twist bones (腕捩, 手捩) that hang under them.
"""
# Change this to the tools\KrOutfit folder of your clone:
KROUTFIT = r'C:\tools\Mapleglow-OutfitTools\tools\KrOutfit'
exec(compile(open(KROUTFIT + r'\retarget_blender.py', encoding='utf-8').read(), 'retarget_blender.py', 'exec'))

IMPORT = (r'D:\suit\src\model.pmx', 1.0, 'Taffy')


def side(j, S):
    return {
        f'{j}肩D': (f'Bip01 {S} Clavicle', f'Bip01 {S} UpperArm'),
        f'{j}腕D': (f'Bip01 {S} UpperArm', f'Bip01 {S} Forearm'),
        f'{j}ひじD': (f'Bip01 {S} Forearm', f'Bip01 {S} Hand'),
        f'{j}手首': (f'Bip01 {S} Hand', f'Bip01 {S} Finger2'),
        f'{j}親指０': (f'Bip01 {S} Finger0', f'Bip01 {S} Finger01'),
        f'{j}人指１': (f'Bip01 {S} Finger1', f'Bip01 {S} Finger11'),
        f'{j}中指１': (f'Bip01 {S} Finger2', f'Bip01 {S} Finger21'),
        f'{j}薬指１': (f'Bip01 {S} Finger3', f'Bip01 {S} Finger31'),
        f'{j}小指１': (f'Bip01 {S} Finger4', f'Bip01 {S} Finger41'),
        f'{j}足D': (f'Bip01 {S} Thigh', f'Bip01 {S} Calf'),
        f'{j}ひざD': (f'Bip01 {S} Calf', f'Bip01 {S} Foot'),
        f'{j}足首D': (f'Bip01 {S} Foot', f'Bip01 {S} Toe0'),
    }


def side_dir(j):
    return {f'{j}肩D': f'{j}腕D', f'{j}腕D': f'{j}ひじD', f'{j}ひじD': f'{j}手首', f'{j}手首': f'{j}中指１',
            f'{j}親指０': f'{j}親指１', f'{j}人指１': f'{j}人指２', f'{j}中指１': f'{j}中指２', f'{j}薬指１': f'{j}薬指２',
            f'{j}小指１': f'{j}小指２', f'{j}足D': f'{j}ひざD', f'{j}ひざD': f'{j}足首D', f'{j}足首D': f'{j}足先EX'}


MAP = {'下半身': ('Bip01 Pelvis', None), '上半身': ('Bip01 Spine1', None), '上半身2': ('Bip01 Spine2', None),
       '首': ('Bip01 Neck', None), '頭': ('Bip01 Head', None)}
MAP.update(side('左', 'L')); MAP.update(side('右', 'R'))
DIRS = {}; DIRS.update(side_dir('左')); DIRS.update(side_dir('右'))

CONFIG = dict(
    work=r'D:\suit\work' + '\\',     # the step 1 work folder (skel_m.json is read from here, results written here)
    stem='taffy', rig='Taffy_rig', rest_rigs=['Taffy_rig'],
    meshes={'Taffy': None},          # no decimation: 45.7k verts fits, and decimating mixed the skirt's two shells
    # expression overlays (shown by morphs only), mouth interior, tongue and teeth: never visible in game
    drop_materials=['Hot+Love', 'Red+Star', 'Roll+Dark+Water', 'Cry+Money', 'Yachi', 'KouQiang', 'SheTou', 'CiYa'],
    map=MAP, dir_child=DIRS, fallback='下半身',
    to_ms2=[[1, 0, 0], [0, 1, 0], [0, 0, 1]],
    match=('首', 'Bip01 Neck'),
    torso_snap=False,                # 下半身/上半身 heads are not at the Bip01 joints; only the limbs snap
    texture=2048,
    ground_bones=['Bip01 L Foot', 'Bip01 R Foot'],
    hair_blend=dict(materials=['HairBack', 'HairFront'], to='Bip01 Neck', span=30.0),
)
if 'Taffy_rig' in bpy.data.objects:
    run(CONFIG)
