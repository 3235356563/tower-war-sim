# 塔战模拟器 (Tower War Simulator)

五大内置阵营 + 三个 JSON 第三方阵营的自动塔战模拟器：弹珠台物理决定出兵、分阶段解锁兵种、
危机爆发与危机模式、自动导播镜头、全局缩略图、程序合成的配乐与音效、多进程批量导出视频、
可调全部数值的控制台。

本仓库是**源码仓库**：`src/` 与 `tools/` 用于开发和重新打包；Windows 预构建完整版放在
[GitHub Releases](https://github.com/3235356563/tower-war-sim/releases/latest)，不纳入 Git。
仓库中不含截图、测试输出、平衡日志和批量生成素材等开发过程产物。

## 特色

- **弹珠台出兵**：小球落入哪个槽位，就派出对应兵种、法术、强化或分裂效果。
- **分阶段战场**：基础兵 → 精英 → 重装 → 传奇英雄 → 终焉之战，核心会随时间崩解，对局必有结果。
- **危机大招**：每个阵营三个不同类别的大招（清场 / 召唤 / 增益 / 控制），对战中在核心低血量时翻盘，
  危机模式中可反复发动。
- **JSON 导入阵营**：一个 JSON 就是完整阵营——6 个常规兵种、可选神话单位、防御塔、被动、法术、
  三个危机大招；兵种造型、防御塔外形和攻击方式都由 JSON 的矢量图元与 `behaviors` 决定。
- **全程序化美术与音频**：不依赖外部图片和音频素材，分辨率无关（900p～4K 原生绘制）。
- **视频工坊**：多进程离线渲染 → ffmpeg 编码 → 混音，批量导出带配乐与音效的 MP4。

## 阵营

**内置五大阵营**（引擎内定义）：

| 阵营 | 特点 |
| --- | --- |
| 圣光王国 `light` | 均衡坚韧，治疗与护盾；圣锤横扫、圣光塔溅射 |
| 亡灵天灾 `undead` | 数量压制，骷髅可重组，死灵法师唤起亡者 |
| 兽人部落 `orc` | 血厚力大，负伤后狂怒，牛头人震地、大酋长剑刃风暴 |
| 机械联邦 `mech` | 远程火力与攻城，能量护盾，泰坦机甲湮灭激光 |
| 精灵森林 `elf` | 超远射程、闪避、根须缠绕，月之女祭司星辰坠落 |

**第三方 JSON 阵营**（`factions/`，随本分发提供）：

| 文件 | id | 特点 |
| --- | --- | --- |
| [`factions/卫盾.json`](factions/卫盾.json) | `ward` | 费用成长、护盾、按 75/150/200/300% 解锁多武器、永久重铸、任意大招后切换炮台齐射 |
| [`factions/琥珀古纪.json`](factions/琥珀古纪.json) | `amber` | 破珀狂暴、树脂禁锢、成长护甲、80% 成长后法术进化为琥珀星陨 |
| [`factions/青花瓷庭.json`](factions/青花瓷庭.json) | `porcelain` | 闪避与釉层护盾、远程弹幕、窑火成长、将敌军烧制成青花瓷偶 |

导入后，阵营会出现在阵营选择、视频工坊和数值控制台中；详细字段见
[`factions/阵营JSON说明.md`](factions/阵营JSON说明.md)。

## 目录结构

```
src/
  main.py            入口（DPI 适配、窗口缩放、场景循环、崩溃日志、--selftest 自检）
  audio.py           numpy 程序化合成：音效 + 双层自适应战斗配乐 / 主题曲 / 胜负乐章
  video.py           视频工坊：多进程战斗渲染 → ffmpeg(H.264) → 混音 → 合成 MP4
  settings.py        设置、数值覆盖、纪录的存取
  procguard.py       Windows 进程守护（退出时清理视频 worker / ffmpeg）
  sim/               纯逻辑模拟（不依赖 pygame，可无界面高速运行）
    defs.py          阵营/兵种/防御塔/阶段/弹珠槽位数据 + 数值覆盖机制
    factions.py      阵营 JSON 的校验、注册、持久化、自动加载与导出
    world.py         单位、建筑、投射物、区域效果、技能、法术
    ults.py          危机大招的时间轴与结算
    plinko.py        弹珠台物理
    match.py         对战模式与危机模式规则
    arena.py         兵种竞技场评测
    tune.py          自动平衡得出的阵营/兵种系数
  gfx/               渲染：程序化美术、精灵缓存、粒子特效、镜头导播、HUD、控件
  scenes/            加载、主菜单、阵营选择、战斗、设置、数值控制台、视频工坊、阵营导入
factions/
  卫盾.json
  琥珀古纪.json
  青花瓷庭.json
  阵营JSON说明.md    面向人类的完整字段手册
tools/
  build.py           PyInstaller 打包到 dist/塔战模拟器/
  make_icon.py       重新生成 assets/icon.ico
  faction_draw_sheet.py  渲染 JSON 阵营的兵种/神话单位/防御塔，检查 draw 效果
  smoke.py           遍历场景的无界面冒烟测试
  ward_test.py       卫盾机制测试：成长/解锁、部署、重铸、法术切换、三重大招、塔、导出
dist/塔战模拟器/     本地打包输出（不纳入 Git；GitHub 下载见 Releases）
  _internal/         运行时依赖（必须与 exe 放在一起）
  ffmpeg.exe         视频导出编码器
  factions/          随完整版分发的三个阵营 JSON 与说明
assets/
  icon.ico           打包用图标（由 make_icon.py 生成）
AGENTS.md            面向开发者 / 自动化 agent 的 JSON 阵营开发手册
使用说明.txt          面向玩家的操作说明
```

## 环境要求

- Windows 10/11（主要测试平台；代码本身使用 pygame，其他桌面平台可自行适配）
- Python 3.11+
- 运行时依赖：`pygame` 2.6、`numpy`、`imageio-ffmpeg`
- 打包依赖：`pyinstaller`；重新生成图标另需 `pillow`

## 运行

**下载预构建完整版**：

到 [GitHub Releases](https://github.com/3235356563/tower-war-sim/releases/latest) 下载
`tower-war-sim-windows-x64-v1.0.0.zip`，解压后双击 `塔战模拟器\塔战模拟器.exe`。

完整版是目录版，请保留同目录的 `_internal\` 与 `ffmpeg.exe`，不要只复制 exe。
只玩不导出视频时可以删除 `ffmpeg.exe`。

**从源码运行**：

```bash
python -m pip install -r requirements.txt
python src/main.py
```

首次启动会用程序实时合成全部音乐与音效（约 3 秒），之后读取本地缓存。
设置、阵营导入数据和音频缓存写入 `%APPDATA%\TowerWarSim\` 与 `%LOCALAPPDATA%\TowerWarSim\cache\`，
不会污染源码目录。

操作与界面说明见 [`使用说明.txt`](使用说明.txt)。

## 重新打包完整版

```bash
python -m pip install -r requirements-dev.txt
python tools/build.py
```

输出到 `dist/塔战模拟器/`，其中包含 `塔战模拟器.exe`、`_internal/`、`ffmpeg.exe`、`使用说明.txt`、
`LICENSE`、`AGENTS.md` 与 `factions/` 示例目录。该目录不纳入 Git；发布时压缩后上传到 GitHub Releases。
打包使用 PyInstaller 的 onedir 模式：目录版启动更快，也能避开单文件自解压在中文/长路径下
无法创建临时目录的问题。`ffmpeg.exe` 来自 `imageio-ffmpeg`；只玩不导出视频时可以删除它。

## 开发与测试

```bash
# JSON 校验（在 src 目录下执行，使用临时 APPDATA，不影响真实存档）
cd src
python -c "from sim import factions; print(factions.load_spec('../factions/卫盾.json')['id'])"
cd ..

# 渲染三个第三方阵营的兵种 / 神话单位 / 防御塔
python tools/faction_draw_sheet.py

# 卫盾机制测试（无界面，输出 tools/shots/ward_test.png）
python tools/ward_test.py

# 场景冒烟测试（console / video 场景涉及多进程，建议在正常桌面环境运行）
python tools/smoke.py menu select crisis_select settings
```

截图输出在 `tools/shots/`（已在 `.gitignore` 中忽略）。新增或修改 JSON 后，至少运行
`faction_draw_sheet.py` 检查造型，并用 `ward_test.py` / 实际对战验证机制。
完整的 JSON 字段、图元、`behaviors`、大招模板和检查清单见 [`AGENTS.md`](AGENTS.md)。

## 导入第三方阵营

- 游戏内：阵营选择界面左下角「导入阵营 JSON…」（快捷键 `I`），或把 `.json` 拖进游戏窗口。
- 也可把 JSON 放进 `%APPDATA%\TowerWarSim\factions\`，下次启动自动加载。
- 随本目录分发的只有三个第三方阵营；如果你以前在本机导入过其它阵营，它们保存在
  `%APPDATA%\TowerWarSim\factions\`，不属于本目录，可在游戏内逐个移除，或清理该用户目录。
- 随分发的 `factions/` 目录只作为「示例模板」来源，不会自动加入游戏；在导入界面点一下即可复制到用户目录。
- 同一 `id` 再次导入会替换旧版本，并清空该阵营在数值控制台中的旧覆盖值。

## 设计说明

- 界面与 HUD 按 1600×900 设计坐标布局，按输出高度原生绘制；战场、文字、兵种和地面纹理都随分辨率重建。
- 所有美术由 `gfx/art.py` 的程序化 `Pen` 图元绘制；导入阵营的 `draw` 走同一套描边、超采样与贴图缓存流程。
- 模拟层（`src/sim/`）不依赖 pygame，可无界面高速批量跑对局，供平衡统计与视频工坊使用。
- 音频由 numpy 离线合成；视频导出按目标分辨率原生渲染，不经过 ffmpeg 缩放。

## 许可

本项目以 [MIT License](LICENSE) 发布。第三方阵营 JSON 与本项目使用同一许可。
