# Mapleglow 工坊时装制作工具

把带骨骼的人形模型（Blender 场景、fbx、glb、MMD pmx）转成 Mapleglow 创意工坊时装包（`.mgsuit`）的脚本。完整流程：**取模板 → Blender 里重定向骨骼 → 生成 NIF → 打包 → 启动器预览并上传工坊**。

这里只有脚本和说明，不含任何游戏资源；模板模型从你自己的启动器缓存里取。启动器「工坊 → 看时装制作教程」里的说明和这份 README 是同一套流程。

## 交给 AI 助手做（推荐）

步骤比较多，最省事的做法是把这个仓库和你的模型一起交给能操作电脑的 AI 编程助手（如 Claude Code、Codex），让它照着这份 README 做。可以这样说：

```text
请克隆 https://github.com/firebugbugs/Mapleglow-OutfitTools ，按它的 README 把这个模型做成 Mapleglow 工坊时装包（.mgsuit）。
模型文件：<路径>；授权：<CC0 / CC BY …，作者和链接>；时装名：<名字>。
先检查授权是否符合要求（目前只收 CC0），不符合就停下告诉我。
工具缺什么就帮我安装；每一步做完说明结果，最后告诉我 .mgsuit 的位置。
```

给 AI 的要点：先核对授权；严格按第一步到第四步做；Blender 里打开文件和运行脚本分两次进行；出问题先查文末「自检与常见问题」。

## 授权要求

模型放进游戏要经过修改（转换、重绑骨骼、减面）并分发给所有玩家，所以授权必须允许这样用。

- **目前只放行 CC0 / 公有领域的模型。** CC BY（署名）等其他授权，先问管理员（QQ 群 1067121083）。
- 游戏、动漫或其他公司的角色模型（拆包的、来路不明的）一律不能传，会被拒或下架。
- 上传时在「说明」里写清原作者、授权和出处链接。

## 目标产物

`.mgsuit` 是改了扩展名的 zip，里面只能有这些文件：

| 文件 | 要求 |
| --- | --- |
| `m.nif`、`f.nif` | Gamebryo NIF 30.2.0.3；蒙皮到玩家 Bip01 骨架，绑定姿势是游戏角色的 A 字姿势；主体网格叫 `CL`，另有 `PA`/`GL`/`SH` 占位网格 |
| `ws_xxxxxxxx_body.dds` | 贴图名前缀是随机 8 位十六进制，NIF 里引用的就是这个名字 |
| `icon.png` | 128×128 物品图标 |
| `suit.json` | 描述文件，第四步生成 |

尺寸以游戏单位计：脚底在 0，髋关节约 43，脖子约 77，全身 120～140；角色面朝 -Y，Z 向上，角色左手是 +X。包不超过 32 MB。没有骨骼的静态模型，先用 Blender 的 Rigify 或 Mixamo 自动绑骨再走这个流程。

## 准备工具

| 工具 | 用途 | 备注 |
| --- | --- | --- |
| Blender 4.x / 5.x | 导入模型、重定向骨骼、烘焙贴图 | [blender.org](https://www.blender.org/download/) |
| Python 3.12 以上 + numpy | 跑生成 NIF 的脚本 | 独立安装的 Python（[python.org](https://www.python.org/downloads/)），不是 Blender 自带的；装好后 `python -m pip install numpy` |
| ffmpeg | 读 PNG、缩放图标 | 任意近期版本，放进 PATH，或设 `$env:MAPLE_FFMPEG` |
| nifgen | 读写 NIF 文件 | 安装脚本自动从 Blender NifTools 插件 v0.1.1 的官方发布包里取 |
| Mapleglow 启动器 | 取模板模型、预览、上传 | 装好并检查过一次更新 |

```powershell
git clone https://github.com/firebugbugs/Mapleglow-OutfitTools
cd Mapleglow-OutfitTools
powershell -ExecutionPolicy Bypass -File tools\KrOutfit\Setup-Tools.ps1
```

最后打印 `Ready.` 就说明 nifgen、numpy、ffmpeg 都找到了。下载不了 GitHub 的话，自己下好 [NifTools 插件 zip](https://github.com/niftools/blender_niftools_addon/releases/tag/v0.1.1)，再运行 `Setup-Tools.ps1 -Zip <zip路径>`。numpy 装在别处时用 `$env:MAPLE_PYLIBS='<numpy 所在文件夹>'` 指过去（多个用分号分隔）。

下文的 `tools\KrOutfit\…` 都是相对仓库根目录的路径：

| 文件 | 作用 |
| --- | --- |
| `Setup-Tools.ps1` | 一次性准备依赖 |
| `dump_skeleton.py` | 导出模板的玩家骨架 |
| `retarget_blender.py` | Blender 里重定向、减面、烘焙（通用流程，不用改） |
| `bigfish_blender.py` | 配置示例：普通 Blender 骨架 |
| `taffy_blender.py` + `pmx_blender.py` | 配置示例：MMD 模型（先用 `pmx_blender.py` 导入 pmx） |
| `prepare_naiwa_suit.py` | 生成男女 NIF、DDS 贴图和图标 |
| `Pack-Suit.ps1` | 打包 `.mgsuit` |
| `suitlib.py`、`pystub/` | 公用代码，和脚本放在一起 |

## 第一步：取模板 NIF 和玩家骨架

生成 NIF 时要一个现成的工坊时装做模板（带玩家骨架、材质和占位网格），用工坊里的「大肥鱼鲸鱼女仆」12299810 即可。

1. 建一个工作目录，例如 `D:\suit\work\`，里面再建 `template` 子文件夹。
2. 在 `%LOCALAPPDATA%\MapleVerse\workshop\` 里找到 `12299810-….mgsuit`（启动器的工坊缓存，检查过一次更新就会下载），复制一份改名为 `.zip`，把里面的 `m.nif`、`f.nif` 解压到 `work\template\`。
3. 导出玩家骨架，给 Blender 重定向用：

```powershell
python tools\KrOutfit\dump_skeleton.py D:\suit\work\template\m.nif D:\suit\work\skel_m.json
```

打印 `77 bones; meshes ['CL', 'PA', 'GL', 'SH']` 这样的结果就对了。

## 第二步：Blender 里重定向到游戏骨架

`retarget_blender.py` 把你的骨骼逐根对到玩家 Bip01 骨骼上：四肢骨头的起点移到玩家关节、方向转到玩家骨骼方向，网格随之变成游戏的 A 字姿势，权重转到 Bip01 骨骼上；同时减面、重排 UV，把所有材质烘成一张贴图。

1. 在 Blender 里打开模型的 .blend（fbx/glb 先导入再另存；MMD 模型先用 `pmx_blender.py` 导入，见 `taffy_blender.py` 开头的说明）。
2. 复制 `bigfish_blender.py` 改名（如 `my_blender.py`），把开头 `KROUTFIT` 改成你克隆下来的 `tools\KrOutfit` 文件夹，删掉末尾 `PHYSICS_HAIR` 那段，然后改 `CONFIG`：

| 字段 | 含义 |
| --- | --- |
| `work` | 第一步的工作目录，结尾带 `\\` |
| `stem` | 输出文件名前缀，如 `mysuit` |
| `rig` | 你的骨架对象名 |
| `meshes` | 要保留的网格对象名 → 减面后的顶点预算（`None` 不减面），全身合计建议 3 万以内 |
| `map` | 你的骨骼名 → (对应的 Bip01 骨骼, 它的子骨骼)。至少要有骨盆、脊柱、脖子、头、左右上臂/前臂/手、大腿/小腿/脚；没列出的骨骼（裙子、尾巴、头发）自动跟最近的已映射父骨骼 |
| `fallback` | 实在找不到时跟哪根，一般填你的骨盆/根骨骼 |
| `to_ms2` | Blender 坐标轴到游戏坐标轴的 3×3 矩阵；要让角色面朝 -Y、左手在 +X、Z 向上 |
| `match` | 用哪个关节对齐高度，一般 `('你的脖子骨骼', 'Bip01 Neck')`，脖子就会落在 77 |
| `ground_bones` | 把哪些骨骼的低点放回地面，一般填左右脚 |
| `torso_snap` | 默认 `True`。头被压进衣领、MMD 裙子被拉低时改 `False`，只吸附四肢 |
| `drop_materials` | 要删掉的材质名前缀（衣物内衬、MMD 表情贴片、口腔） |
| `texture` | 烘焙贴图边长，2048 即可 |

3. 在 Blender 的「Scripting」工作区打开 `my_blender.py` 运行。开文件和运行脚本分两次做，不要在同一个脚本里先打开文件。进度写在 `work\run.log`。
4. 完成后工作目录里会有 `mysuit_mesh.npz`、`mysuit_body.png`、`icon_256.png`。

贴图是按材质的**自发光**烘的，适合卡通/无光照材质。普通 PBR 材质要先把基础色接到自发光上，否则烘出来是黑的。

## 第三步：生成 NIF、贴图和图标

先给贴图起一个随机的 8 位十六进制前缀（只用 0–9 和小写 a–f），例如 `ws_3fa91c07_body.dds`。这个前缀在全服要唯一，新做一版就换一个。

```powershell
python tools\KrOutfit\prepare_naiwa_suit.py --work D:\suit\work --out D:\suit\out --stem mysuit --texture ws_3fa91c07_body.dds
```

脚本以 `work\template\` 的模型为模板，换掉主体几何，在 `D:\suit\out\` 写出：

- `m.nif`、`f.nif`：男女模型，贴图引用已经改成你的前缀；
- `ws_3fa91c07_body.dds`：贴图；
- `icon.png`：从 `icon_256.png` 缩到 128×128（想用自己画的图标，直接用 128×128 的 PNG 替换）；
- `suit-report.json`：顶点数、三角形数、网格名，用来核对（不要放进包里）。

## 第四步：打包 .mgsuit

```powershell
tools\KrOutfit\Pack-Suit.ps1 -Name '我的时装' -Male D:\suit\out\m.nif -Female D:\suit\out\f.nif -Textures D:\suit\out\ws_3fa91c07_body.dds -Icon D:\suit\out\icon.png -Out D:\suit\mysuit.mgsuit
```

想限定职业就加 `-Jobs 70,80`（1 新手、10 骑士、20 狂战士、30 魔法师、40 牧师、50 弓箭手、60 重炮手、70 盗贼、80 刺客、90 符文战士、100 格斗家、110 灵魂法师）。`-Name` 最多 20 个字。

不用脚本也可以手工打包：把下面的 `suit.json` 和第三步的四个文件放在同一层，压成 zip 再把扩展名改成 `.mgsuit`。包里不能有其他文件。

```json
{
  "format": 1,
  "name": "我的时装",
  "cutting": ["HR", "FA", "FA_Skin", "FA_EA", "EA", "GL", "SH"],
  "male": "m.nif",
  "female": "f.nif",
  "textures": ["ws_3fa91c07_body.dds"],
  "icon": "icon.png",
  "jobs": [70, 80]
}
```

`cutting` 是穿上后隐藏的玩家身体部位（头发、脸、脸部皮肤、耳饰、耳朵、手套、鞋），保持这组即可；`jobs` 不限职业就整行去掉。

## 上传工坊

启动器「工坊时装 → 上传模型 → 选择模型文件」：启动器会先检查包格式，预览可以拖动旋转、切男女、选职业播「奔跑」「普通攻击」，只看不提交也可以。确认没问题后填名字和说明（写清原作者、授权、出处链接）提交审核。预览没有游戏里的光照，细节以游戏内为准。

## 自检与常见问题

| 现象 | 原因与办法 |
| --- | --- |
| `nifgen not found` / `numpy not found` | 重新运行 `Setup-Tools.ps1`；numpy 装在别处就设 `MAPLE_PYLIBS` |
| `Template not found` | 第一步的 `m.nif`、`f.nif` 要放在 `work\template\` |
| 一跑动或放技能关节就扭曲 | `map` 漏了骨骼或对错了左右；源模型比例离髋 43、颈 77 太远也会错位 |
| 头陷进衣领、没有下巴 | 躯干逐根吸附拉低了头，把 `torso_snap` 改成 `False` |
| 衣服里透出另一层颜色 | 加厚衣物的内衬减面后与外层互相穿插，把内衬材质加进 `drop_materials` |
| 长发在战斗站姿里张开 | 头发权重跟到了背部；参考 `bigfish_blender.py` 的 `hair_weights`，脖子以上跟头、往下渐变到 Neck |
| 嘴、眉毛在游戏里消失，脸上有色块 | 脸在图集里太小。用 `face` 选项单独给头部留更多顶点、放大脸的 UV（参考 `bigfish_blender.py`） |
| 贴图全黑或缺块 | 材质没有自发光；把基础色接到自发光后重新运行第二步 |
| 脚悬空或陷进地面 | 检查 `ground_bones` 是不是左右脚 |
| 武器悬在手外 | 武器挂在玩家手骨上，手臂映射要对准玩家的 UpperArm/Forearm/Hand |
| `Too many vertices` | 顶点超过 65535，调低 `meshes` 里的预算 |
| 打包报贴图名不对 | 名字必须是 `ws_` + 8 位小写十六进制 + `_` + 小写字母数字 + `.dds` |

模型脸不会做表情（玩家表情只动游戏自带的脸部骨骼），头发只会跟着头转，这是正常的。

## 许可证

脚本以 MIT 许可证发布（见 [LICENSE](LICENSE)）；第三方内容见 [NOTICE.md](NOTICE.md)。问题和反馈：QQ 群 1067121083。
