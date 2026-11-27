# AGENTS.md · 塔战模拟器「JSON 导入阵营」开发说明

给后续自动化 agent / 开发者的操作手册。目标：在不改引擎代码的前提下，用 JSON 新增一个与内置五大阵营
完全对等的阵营；兵种怎么画、防御塔怎么画/怎么攻击、大招是什么效果，都由 JSON 决定。

---

## 1. 相关文件（先看这些）

| 路径 | 作用 |
| --- | --- |
| `src/sim/factions.py` | **JSON 校验、注册、持久化、自动加载、导出**（核心） |
| `src/sim/defs.py` | 阵营/兵种/防御塔/大招的运行时注册表；末尾调用 `factions.bootstrap()` |
| `src/gfx/art.py` | `Pen` 绘制工具 + **JSON draw 图元解释器** `draw_custom()` |
| `src/gfx/sprites.py` | 贴图缓存；把 `unit["draw"]` 传给 `art.make_unit_master()` |
| `src/scenes/faction_import.py` | 游戏内导入界面（浏览 JSON / 校验预览 / 双击导入） |
| `src/scenes/select.py` | 阵营选择：滚动列表、拖拽导入、导入/导出/移除按钮 |
| `src/scenes/video_scene.py` | 视频工坊：分页图标列表（导入阵营自动出现） |
| `src/scenes/console.py` | 数值控制台：导入阵营分类、兵种、大招、防御塔自动出现 |
| `factions/*.json` | 示例阵营（兵种、神话单位与防御塔全部为 draw 自绘） |
| `factions/阵营JSON说明.md` | 面向人类的完整字段手册（与本文件配套） |
| `tools/ward_test.py` | 卫盾机制测试：成长/解锁、二分之一部署、权重重铸/前线顺序、法术切换、三重大招、塔、导出 |
| `tools/faction_draw_sheet.py` | 渲染兵种/神话单位/防御塔，检查 JSON draw 效果 |
| `tools/smoke.py` | 无界面遍历场景的冒烟测试 |

数据流：

```
JSON 文件
  └─ factions.load_spec()      校验 + 规范化（补默认值、算 draw.box）
      └─ factions.register()   写入 defs.FACTIONS / UNITS / DEFAULT_UNITS / ULTS / TOWER_ATK …
          └─ sprites.bank().unit()/portrait()
              └─ art.make_unit_master(art, pal, r, draw=unit["draw"])
                  └─ Pen + draw_custom()   ← 与内置兵种完全相同的绘制/描边/缩放流程
          └─ sprites.bank().struct()
              └─ art.make_struct_master(style, kind, pal, dmg, draw=TOWER_DRAW[style])
                  └─ Pen + draw_custom()   ← 与内置塔完全相同的绘制/损伤/废墟流程
```

导入的阵营会持久化到 `%APPDATA%\TowerWarSim\factions\<id>.json`，进程启动时
`sim.defs` 末尾的 `factions.bootstrap()` 自动加载。视频工坊的子进程也会自动加载，
所以视频渲染前不需要额外注册。

---

## 2. 快速验证命令

```powershell
# 只做 JSON 校验（PowerShell；使用临时 APPDATA，不影响真实存档）
$env:APPDATA = Join-Path $env:TEMP ("tw_" + [guid]::NewGuid().ToString("N"))
cd src
python -c "
from sim import factions
s = factions.load_spec('../factions/卫盾.json')
print(s['id'], [u['cat'] for u in s['ults']], [u.get('draw') is not None for u in s['units']])
print('tower', s['tower']['name'], s['tower'].get('attack', {}).get('kind'), list(s['tower'].get('draw', {})))
"
cd ..

# 渲染立绘（无界面，输出 tools/shots/faction_draw_<id>.png）
python tools/faction_draw_sheet.py

# 卫盾机制测试（临时 APPDATA，不影响真实存档）
python tools/ward_test.py

# 现有场景冒烟测试（console / video 涉及多进程，建议在正常桌面环境运行）
$env:TW_NO_FACTIONS = "1"
python tools/smoke.py menu select crisis_select settings
Remove-Item Env:TW_NO_FACTIONS

# 直接运行
python src/main.py
```

JSON 校验失败时 `FactionError.errors` 是逐条中文提示；导入界面会显示前几条。
**不要只凭“看起来对”就交付**：必须跑 `tools/ward_test.py` 与 `tools/faction_draw_sheet.py`，
并至少实际打一场对战/危机。

---

## 3. 新增阵营的步骤

1. 复制 `factions/卫盾.json`（成长/护盾/多武器/重铸）或 `factions/琥珀古纪.json`（狂暴/控制/成长）为模板；
2. 改 `id`（2~24 位小写字母/数字/下划线，字母开头，不能与内置 id 重名）、名称、配色；
3. 6 个 `units` 必须覆盖 `m1 r1 t2a t2b t3 t4`，每个用 `draw` 描述造型（或 `art` 复用内置外观）；
   `tower` 用 `draw` 描述 guard/core 造型、用 `attack` 描述完整攻击（见第 6 节）；
4. 如果要选召唤类大招模板，必须提供 `mythic`（见第 5 节）；
5. `ults` **必须正好 3 个**，且 `cat` 互不相同，只能取 `清场 / 召唤 / 增益 / 控制`；
6. 用第 2 节命令校验 → 渲染立绘检查 → 游戏内导入 → 实战观察。

导入方式：
- 游戏内「对战/危机 → 阵营选择 → 导入阵营 JSON…」（快捷键 `I`）；
- 直接把 `.json` 拖进游戏窗口；
- 或放进 `%APPDATA%\TowerWarSim\factions\`，下次启动自动加载。
同一 `id` 再次导入会替换旧版（并清掉该阵营在数值控制台里的旧覆盖值）。

---

## 4. 单位绘制：`draw`（核心）

`draw` 是**矢量图元数组**。每个图元会被翻译成和内置美术相同的 `Pen` 调用，
最终走同一套 3 倍超采样 → 描边 → 平滑缩小 → 贴图缓存流程。坐标单位 = 兵种半径 `r`；
脚底在 `y = +1`，头顶大致 `y = -1`，向右为 `+x`。

```jsonc
"draw": {
  "outline": "#100c16",     // 可选，整体描边颜色（默认深色）
  "outline_w": 0.07,        // 可选，描边宽度（单位=半径）
  "box": [4.8, 4.8, 2.4, 2.6], // 可选，画布 [宽, 高, 原点x, 原点y]；不写则按图元自动计算
  "shapes": [
    {"kind": "ellipse", "x": 0, "y": 0.98, "w": 1.8, "h": 0.34, "color": "d", "alpha": 150},
    {"kind": "rect", "x": -0.32, "y": 0.30, "w": 0.26, "h": 0.70, "rad": 0.10,
     "color": "steel_d", "mirror": true},
    {"kind": "bar", "x1": 0.56, "y1": 0.58, "x2": 0.88, "y2": -1.02, "w": 0.12, "color": "wood"},
    {"kind": "poly", "pts": [[0.62,-1.12],[1.14,-1.07],[1.00,-0.70]], "color": "steel_l"},
    {"kind": "circle", "x": 0.0, "y": -0.84, "r": 0.30, "color": "skin"},
    {"kind": "star", "x": 0, "y": -0.1, "r": 0.16, "points": 6, "inner": 0.45, "color": "a"}
  ]
}
```

### 4.1 图元 `kind`

| kind | 必填字段 | 说明 |
| --- | --- | --- |
| `circle` | x, y, r | 实心圆 |
| `ring` | x, y, r, w | 圆环（w=线宽） |
| `ellipse` | x, y, w, h | 椭圆；可选 `width`（>0 时为空心线框） |
| `rect` | x, y, w, h | 矩形（x,y 为左上角）；可选 `rad` 圆角 |
| `poly` | pts | 多边形，至少 3 个 `[x,y]` 点 |
| `line` | x1, y1, x2, y2, w | 直线 |
| `bar` | x1, y1, x2, y2, w | 圆头粗线（肢体/武器杆） |
| `arc` | x, y, rx, ry, a0, a1, w | 圆弧；**a0/a1 为角度制** |
| `shade` | x, y, r | 带高光的球体（常用于头/宝石） |
| `star` | x, y, r | 星形；可选 `points`（3~24，默认 5）、`inner`（0.05~0.98，默认 0.45） |

公共可选字段：
- `color`：颜色名 / `[R,G,B]` / `"#RRGGBB"`，缺省 `"p"`；
- `alpha`：0~255；
- `mirror: true`：把该图元沿 `x=0` 镜像再画一次（左右对称的腿/肩/翅膀/羽毛非常好用）。
  `rect` 会正确按 `x' = -x - w` 镜像；`arc` 会同时镜像角度。

### 4.2 颜色名

阵营调色板（来自 JSON 的 `color/color2/accent/dark`）：

```
p   主色        s   副色        a   点缀色
d   暗色        l   亮色        pd  主色加深
```

固定材质色（与内置兵种共用）：

```
white dark steel steel_d steel_l wood wood_d leather gold gold_d
bone bone_d skin orc orc_d troll fur fur_d ice ice_d flesh flesh_d
bark bark_d leaf leaf_d void void_d void_l
```

也可直接写 `[122,168,255]` 或 `"#7aa8ff"`。

### 4.3 画布与锚点

- 不写 `box` 时，引擎按所有图元（含 mirror）的包围盒自动加 0.3 半径边距，自动计算画布。
  因此通常**不需要手写 box**；
- 如果要精确控制立绘比例/留白，再写 `box`；原点必须在画布内；
- 脚底锚点固定为图元坐标 `(0, +1)`。地面单位在 `y≈0.98` 画一个椭圆阴影即可；
  **飞行单位不要画地面阴影**（渲染时整个精灵会随 `fly_z` 抬高，阴影会浮在天上）。

### 4.4 绘制顺序

`shapes` 按数组顺序从后往前画：先画披风/翅膀/尾巴/阴影，再画身体、护甲，最后画头、眼睛、武器、发光点。

### 4.5 单位字段

```jsonc
{
  "role": "m1",                 // 必填：m1/r1/t2a/t2b/t3/t4
  "name": "铸炉铁卫",
  "draw": { ... },              // 与 "art" 二选一；有 draw 时忽略 art
  "art": "footman",             // 可选：复用内置外观（不想自绘时用）
  "hp": 320, "armor": 0.12, "speed": 48, "r": 12, "squad": 1,
  "weight": 1.0,                 // 可选：被重铸时的权重（默认 1/3/8/16/24）
  "flying": false, "fly_z": 46, "hover": 0,
  "mech": false, "undead": false, "berserk": false,
  "evasion": 0, "regen": 0, "thorns": 0, "reassemble": 0,
  "prefer": "backline",         // backline / struct
  "atk": { ... }, "atk2": { ... }, "aura": { ... }, "skills": [ ... ], "on_death": { ... },
  "desc": "……"
}
```

`atk` / `aura` / `skills` / `on_death` 的字段与内置兵种完全一致，详见
`factions/阵营JSON说明.md` 第 4 节。

### 4.5.1 攻击机制：`kind` 或 `behaviors`

- `atk.kind` 是 7 种内置原型：`melee / proj / hitscan / beam / chain / cone / artillery`；
- 更自由的做法是写 `atk.behaviors` 数组，按顺序组合：
  `projectile`（linear/homing/ballistic + 命中附加）、`hitscan`、`melee`、`beam`、`chain`、`cone`、
  `heal`、`buff`、`spawn`、`zone`；
- `aim` 可选 `nearest / backline / struct / strongest / densest / random`；
- `atk2` 是结构相同的副武器，拥有独立冷却/射程/选敌。示例：

```jsonc
"atk":  {"range": 360, "cd": 2.8, "air": false, "aim": "strongest",
          "behaviors": [{"type": "projectile", "motion": "ballistic", "dmg": 170,
                          "splash": 88, "siege": 1.7, "flight": 0.8, "proj": "shell"}]},
"atk2": {"range": 240, "cd": 0.35, "air": true, "aim": "nearest",
          "behaviors": [{"type": "hitscan", "dmg": 8, "count": 1, "proj": "bullet"}]}
```

`behaviors` 的完整字段表见 `factions/阵营JSON说明.md` 4.1.1。**不需要引擎里存在“机械阵营”**：
`mech:true` + 自绘 `draw` + `atk`/`atk2` 就能定义坦克。

### 4.5.2 成长/多武器/自定义技能（卫盾示例）

- `progression`：`cost` 累计为“费”，按 `pct_per_point` 转成成长百分比；`hp_per_pct`/`shield_per_pct`
  给现有和未来单位加生命/护盾；每 `trigger_every` 费触发一次全阵营技能。
- `weapons`：额外武器数组，每件独立冷却/射程/选敌，`unlock` 为需要的成长百分比。
- `abilities`：自定义技能，按 `cd` 自动施放，`target` + `behaviors` 组合；`shield` 行为可生成/恢复护盾。
- `shield` / `shield_period` / `shield_regen`：固定护盾、周期补满、脱战回盾。
- `aura.kind="command"`：范围内友军永久 HP/伤害倍率（`exclude_tier` 排除炮台自身）。
- `deploy`：出生位置策略，`"front"` / `"base"` / `"mid"`，或
  `{"mode":"mid","ratio":0.5}`；`mid` 表示“最前排友军—己方核心”连线上按比例插值，
  `0.5` 就是两者二分之一处（只影响出兵槽生成）。
- `factions/卫盾.json` 是完整示例：成长、75/150/200/300% 解锁、二分之一处部署、
  永久重铸法术、三联炮台与多炮塔神话单位。

### 4.5.3 传奇镜头

`Renderer.legend_cam_seen` 按阵营记录，**每场每阵营只拉一次传奇镜头**（对战、连续观战、视频子进程
共用同一路径）。传奇单位仍会正常出现、播报和加特效，只是不再重复拉近/慢放。

---

## 5. 神话单位与危机大招

- `mythic`：可选，但**使用 `light_legion / undead_army / orc_ancestor / mech_frigate / elf_tree`
  这 5 个会召唤神话单位的模板时必须提供**。字段与普通兵种相同（不需要 role/tier），
  会自动成为 5 阶、`summon_only`、`unstoppable`；它同样可以用 `draw` 自绘。
- `ults`：**正好 3 个**，`cat` 必须互不相同，且只能取 `清场 / 召唤 / 增益 / 控制`。
  每个大招用 `template` 复用 15 个内置实现之一（另有一个通用模板 `tower_barrage`），再用 `overrides` 覆盖数值：

```jsonc
{
  "name": "示例清场大招", "cat": "清场", "short": "……",
  "template": "orc_rift", "default": true,
  "power": 1.0, "crisis_power": 1.0,
  "overrides": {"dmg": 650, "length": 2300, "lava_dps": 100}
}
```

模板里的兵种引用（`light_t4`、`undead_m1`、`elf_sacredtree` 等）会自动映射到**本阵营**的
对应 role / mythic，因此导入阵营的召唤类大招会召唤自己的兵种，而不是内置阵营的。

可用模板：

| 类别 | 模板 |
| --- | --- |
| 清场 | `light_oracle` `undead_blight` `orc_rift` `mech_nuke` `elf_starfall` `tower_barrage` |
| 召唤 | `light_legion`* `undead_army`* `orc_ancestor`* `mech_frigate`* `elf_tree`* |
| 增益 | `light_revive` `orc_bloodrage` `elf_volley` |
| 控制 | `undead_frost` `mech_bastion` |

（`*` = 需要 `mythic`）

`overrides` 的键必须存在于模板参数中；写错会报错并列出可用键。
`power` / `crisis_power` 不写时继承模板内置平衡值。

---

## 6. 其他可配置部分（简述）

- `tower`：字符串（`holy/shadow/boulder/tesla/volley/void`，只用于快速原型）或对象；
  完整自定义阵营请写 `draw` + `attack`，不要依赖字符串写法复用内置塔。
  对象支持 **外观 `draw`** 与 **完整攻击 `attack`**，两者都由 JSON 决定：
  ```jsonc
  "tower": {
    "name": "自定义防御塔",
    "base": "tesla",          // 可选：光效/炮台外观/缺省数值模板；写了 draw 不再复用它塔身外观
    "attack": {"range": 290, "cd": 1.5, "air": true, "aim": "nearest",
               "behaviors": [{"type": "chain", "dmg": 36, "jumps": 3, "falloff": 0.85,
                               "jump_r": 140, "dtype": "magic", "proj": "tesla"}],
               "heal_pulse": 10},
    "draw": {"guard": {"shapes": [ ... ]}, "core": {"shapes": [ ... ]}}
  }
  ```
  `attack` 不能包含 `melee`；`heal_pulse` 为每 3 秒固定治疗周围友军。塔坐标系以地面 `y=0`、
  向上为负，画布上限 600。写了 `attack` 就不要再写平铺数值字段。数值是该阵营独立副本，
  不影响内置阵营；会出现在数值控制台「防御塔」分类。
- `passive.traits`：`ooc_regen/ooc_delay/evasion/shield/shield_delay/berserk_hp/berserk_as/berserk_ms`。
  `shield` 只对 `mech:true` 兵种生效，`berserk_*` 只对 `berserk:true` 兵种生效。
- `spell`：`template` 为 `light/undead/orc/mech/elf/convert/turret`，`params` 见说明文档；
  `convert` 是永久重铸（删除敌人并在原处重构我方同 role 兵种）；单位 `weight` + 法术 `budget`
  控制每次重铸的总权重，按前线位置从前往后选、超预算跳下一个；`total_cap` 0=不限；
  `turret` 是向最密集敌群打出的炮台齐射；`spell.switch` 支持在 `ult/time/progression/core_hp`
  时点切换到第二套法术（`switch.to`），例如卫盾的任意大招后切炮台齐射。
- 基础信息：`id/name/short/motto/desc/emblem/color/color2/accent/dark`。
- 名称长度上限：`id` 24、`name` 14、`short` 6、`motto` 24、`desc` 160。

---

## 7. 改代码时的注意事项

1. **不要在业务代码里硬编码导入阵营的 id**。所有地方都用 `defs.FACTIONS` /
   `defs.FACTION_ORDER` / `defs.UNITS[key]["faction"]`。
2. 导入阵营的兵种/防御塔/大招必须同时写入 `UNITS` 与 `DEFAULT_UNITS`（`TOWER_ATK`/
   `DEFAULT_TOWER_ATK`、`ULTS`/`DEFAULT_ULTS`），否则数值控制台的“恢复默认”和
   `settings.overrides` 会失效。
3. 新增绘制图元时，必须同时在：
   - `factions.DRAW_KINDS` / `_DRAW_REQ` / `_draw_shape()` / `_shape_bounds()`；
   - `art.draw_custom()` / `_draw_one()`；
   - `factions/阵营JSON说明.md` 的图元表。
4. 新增大招模板时，同时改 `sim/ults.py` 的 `RUNS`、`gfx/ultfx.py` 的 `INTRO_SFX` /
   `SHOT_ZOOM`、`factions.ULT_TEMPLATES_HINT`，并确认召唤引用会被 `defs.summon_ref()` 映射。
5. 任何 UI 改动都要在真实窗口里点一遍；任何 JSON/绘制改动都要跑立绘渲染 + 实战。
6. 导出模板：`factions.export_file(fac)`；内置阵营导出 id 自动加 `_copy`，导入阵营导出原 id
   （用于备份/恢复）。
7. 视频工坊会派生 worker 与 ffmpeg 子进程：关闭窗口时 `App._shutdown_children()` 调用场景的
   `shutdown()`（`VideoScene` → `BatchRunner.shutdown()` 按进程树结束 worker/ffmpeg 并清理
   `.tmp_*`）；`src/procguard.py` 还在 Windows 上把游戏放进 kill-on-close 的 Job 作为崩溃/
   强杀兜底。新增任何外部子进程时必须同样纳入这两条收尾路径，避免残留 ffmpeg。

---

## 8. 交付前检查清单

- [ ] `factions.load_spec()` 无报错；
- [ ] `tools/faction_draw_sheet.py` 立绘正常、无裁切/穿模/比例异常；
- [ ] 游戏内导入成功，阵营出现在左右列表（超过 6 个可滚轮）；
- [ ] `tools/faction_draw_sheet.py` 出来的 `faction_towers_<id>.png` guard/core 都正常，塔外观没有复用内置塔；
- [ ] 对战模式能开战，HUD/弹珠槽/单位卡/战报正常；塔能发射（自定义 attack）并按预期造成伤害/治疗；
- [ ] 有 `behaviors` / `atk2` / `weapons` 的单位能同时开火，副武器/额外武器冷却不会变成负数；
- [ ] `progression` 能按费用增长，武器按 `unlock` 解锁，技能/护盾/指挥光环/前线部署生效；
- [ ] 同一阵营多个传奇单位出场只拉一次镜头（视频合成也一致）；
- [ ] 危机模式能坚守，大招能触发（召唤类能看到自己的 mythic）；
- [ ] 视频工坊图标/分页/统计或渲染正常（子进程也能加载）；
- [ ] 数值控制台能看到导入阵营的兵种/大招/塔，并能修改/恢复；
- [ ] 移除阵营后 `FACTION_ORDER`、`UNITS`、`ULTS`、文件都清理干净；
- [ ] `tools/ward_test.py` 输出 `ALL OK`；
- [ ] `tools/smoke.py` 无异常退出。
