# 阵营 JSON 说明

一个 JSON 文件 = 一个完整可玩的阵营：名称、配色、6 个常规兵种（**造型由 JSON 的 `draw` 图元决定**）、
可选的 1 个神话单位、防御塔、被动、法术、3 个不同类别的危机大招。导入后即可在对战模式、
危机模式、连续观战、视频工坊、数值控制台中使用，和内置五大阵营完全平等。

示例：`卫盾.json`、`琥珀古纪.json`、`青花瓷庭.json`
（全部为 `draw` 自绘；卫盾演示费用成长、按百分比解锁多武器、自定义技能、护盾、永久指挥光环和前线部署；
琥珀古纪演示破珀狂暴、树脂控制与成长后的法术进化；青花瓷庭演示闪避/釉盾、混合弹道与敌军重铸）。
渲染效果检查：`python tools/faction_draw_sheet.py`。

---

## 1. 在哪里导入

**方式一：游戏内入口**

1. 主菜单 →「对战模式」或「危机模式」进入阵营选择界面；
2. 点左下角「导入阵营 JSON…」（或按 `I`）；
3. 左上角有「阵营目录 / 示例模板 / 桌面 / 文档 / 下载」快捷入口，
   也可以点「目录」路径框直接输入完整路径；
4. 选中 `.json` 文件，右侧会显示校验结果 → 点「导入选中阵营」（或双击文件 / 回车）。

成功后阵营会立即出现在左右两边的阵营列表中（滚动鼠标滚轮查看更多），并自动选中。
在预览面板右上角可以：

* **导出模板**（内置阵营）/ **导出 JSON**（导入阵营）：生成规范的 JSON，改完后可再次导入；
* **移除阵营**（仅导入阵营）：连点两次确认，删除导入数据与用户目录里的 JSON。

**方式二：拖拽**

把 `.json` 文件直接拖进游戏窗口（任何界面，包括选择界面和导入界面）即可导入。

**方式三：放到阵营目录**

把 JSON 放进 `%APPDATA%\TowerWarSim\factions\`，下次启动自动加载。
文件名随意，但建议用 `<id>.json`，便于管理。

> 随程序分发的 `factions/` 目录（exe 同级）**不会自动加载**，只作为「示例模板」来源；
> 想用示例就在导入界面点「示例模板」再导入——这样复制到用户目录，可以正常移除。

---

## 2. 数据位置

| 内容 | 位置 |
| --- | --- |
| 导入的阵营（自动加载） | `%APPDATA%\TowerWarSim\factions\*.json` |
| 导出的模板 / 备份 | `%APPDATA%\TowerWarSim\factions\exports\*.json` |
| 设置与数值覆盖 | `%APPDATA%\TowerWarSim\settings.json`、`unit_overrides.json` |
| 随程序分发的示例 | `<游戏目录>\factions\` |

同一 `id` 再次导入会**替换**旧版本（并清空该阵营在数值控制台里的旧覆盖值），
方便反复修改 JSON 后重新导入。

---

## 3. 顶层字段

```jsonc
{
  "format": "towerwar-faction",   // 可选，固定值
  "version": 1,                    // 可选
  "comment": "任意备注",           // 可选，会被忽略
  "id": "example",                 // 必填，2~24 位小写字母/数字/下划线，字母开头，不能与内置 id 重名
  "name": "示例阵营",               // 必填，≤14 字
  "short": "示例",                  // 必填，≤6 字（用于战报、文件名、HUD）
  "motto": "一句话格言",             // 可选，≤24 字
  "desc": "一句话介绍",             // 可选，≤160 字
  "emblem": "rune",                // 可选：light/undead/orc/mech/elf/rune/void，默认 rune
  "color": [122, 168, 255],        // 必填，主色
  "color2": [226, 236, 255],       // 必填，副色
  "accent": [255, 214, 120],       // 必填，点缀色
  "dark": [22, 32, 70],            // 必填，暗色
  "passive": { ... },
  "progression": { ... },         // 可选：费用成长、每 1% 加血/护盾、每 N 费触发技能
  "spell": { ... },
  "tower": { ... },
  "units": [ ... ],                // 6 个
  "mythic": { ... },               // 可选
  "ults": [ ... ]                  // 正好 3 个，类别互不相同
}
```

颜色可写成 `[R, G, B]`（0~255）或 `"#RRGGBB"`。兵种无论用 `draw` 自绘还是 `art` 复用内置外观，
都会读取这套配色（`p/s/a/d/l/pd`）。

### 3.1 阵营徽记 `emblem` / `emblem_draw`

`emblem` 借用内置纹样：`light`（日曜）/ `undead`（骷髅）/ `orc`（交叉战斧）/ `mech`（齿轮）/
`elf`（叶矛）/ `rune`（符文六芒星）/ `void`（虚空之眼）。

想和内置阵营区分开，可以再写 `emblem_draw`——结构和兵种 `draw` 完全一样（同样支持 circle / ring /
ellipse / rect / poly / line / bar / arc / shade / star 与 `mirror`），坐标以徽记**中心为原点**，
可见范围约 `-1.0 ~ +1.0`：

```jsonc
"emblem": "mech",
"emblem_draw": {
  "outline": "#05080e", "outline_w": 0.05,
  "shapes": [
    {"kind": "arc",  "x": 0, "y": -0.05, "rx": 0.58, "ry": 0.58, "a0": 190, "a1": 350, "w": 0.28, "color": "s"},
    {"kind": "rect", "x": -0.75, "y": -0.12, "w": 0.34, "h": 0.32, "rad": 0.05, "color": "a"},
    {"kind": "rect", "x": 0.41, "y": -0.12, "w": 0.34, "h": 0.32, "rad": 0.05, "color": "p"},
    {"kind": "circle", "x": 0, "y": 0.36, "r": 0.1, "color": "a"}
  ]
}
```

写了 `emblem_draw` 就不再使用 `emblem` 的内置纹样（`emblem` 仍要填一个合法值作为回退）。

---

## 4. 兵种 `units`（必填，正好 6 个）

每个兵种必须给出 `role`，角色与解锁阶段对应：

| role | 阶段 | 说明 |
| --- | --- | --- |
| `m1` | 第一阶段 | 基础近战（普通/混编槽、未解锁槽的替补） |
| `r1` | 第一阶段 | 基础远程 |
| `t2a` | 第二阶段 | 精英 A |
| `t2b` | 第二阶段 | 精英 B |
| `t3` | 第三阶段 | 重装 |
| `t4` | 第四阶段 | 传奇英雄 |

```jsonc
{
  "role": "m1",
  "name": "星辉卫兵",              // 必填，≤14 字
  "draw": { ... },                 // 与 art 二选一：用 JSON 图元自绘（推荐，见 4.5）
  // "art": "footman",             // 或复用内置外观（见 4.6）
  "hp": 245,                       // 必填
  "armor": 0.22,                   // 0~0.95 减伤比例
  "speed": 52,                     // 移动速度
  "r": 11,                         // 体型半径 3~60
  "squad": 1,                      // 每次出兵数量 1~20
  "weight": 1.0,                   // 可选：被重铸时的权重（默认按 tier：1/4/11/16/24）
  "flying": false,                 // 飞行单位（可被对空单位攻击）
  "fly_z": 46,                     // 飞行高度（可选）
  "hover": 0,                      // 悬浮高度（可选）
  "mech": false,                   // 机械单位：配合 passive.traits.shield 获得能量护盾
  "undead": false,                 // 亡灵标记（美术/统计用）
  "berserk": false,                // 狂怒单位：生命低于 traits.berserk_hp 时获得加成
  "evasion": 0.0,                  // 自身闪避（会与 traits.evasion 取较大值）
  "regen": 0.0,                    // 每秒生命再生
  "thorns": 0.0,                   // 荆棘反伤比例
  "reassemble": 0.0,               // 阵亡重组几率
  "prefer": "backline",            // 可选：backline（优先后排）/ struct（优先建筑）
  "cost": 1,                       // 可选：出一次兵累计的“费”，用于 progression
  "atk": { ... },                  // 必填
  "atk2": { ... },                 // 可选：副武器，独立冷却/射程/选敌
  "weapons": [ ... ],              // 可选：更多武器，每个可带 unlock 百分比
  "abilities": [ ... ],            // 可选：自定义技能（behavior 组合 + 冷却/目标）
  "shield": 500,                   // 可选：固定护盾值
  "shield_period": 60,             // 可选：每 N 秒把护盾补满
  "shield_regen": false,           // 可选：是否脱战自动回盾（默认 mech 为 true）
  "deploy": "front",               // 可选：front / mid / base，或 {"mode":"mid","ratio":0.5}
  "aura": { ... },                 // 可选
  "skills": [ ... ],               // 可选
  "on_death": { ... },             // 可选
  "desc": "兵种说明"                // 可选
}
```

### 4.1 攻击 `atk`

```jsonc
{
  "kind": "proj",          // 必填：melee / proj / hitscan / beam / chain / cone / artillery
  "dmg": 22,               // 必填，单次伤害
  "cd": 1.2,               // 必填，攻击间隔（秒，≥0.05）
  "range": 225,            // 必填，射程
  "proj": "arrow",         // 弹道/光束外观名；程序化绘制，可用：arrow / holy / holybeam / shadow / bone
                           // / frost / axe / lightning / bullet / rocket / cannon / shell / flame / thorn
                           // / moon / acid / tesla / boulder / voidbeam 等（未知名称按白色绘制）
  "dtype": "phys",         // phys / magic / pure
  "air": true,             // 能否攻击飞行单位（远程默认 true）
  "pspeed": 580,           // 弹道速度
  "splash": 45,            // 溅射半径
  "multishot": 2,          // 同时攻击目标数（仅 proj）
  "jumps": 3,              // 弹射次数（chain）
  "falloff": 0.8,          // 弹射/连锁衰减
  "jump_r": 130,           // 弹射搜索半径
  "angle": 32,             // 扇形角度（cone）
  "cleave_r": 45,          // 顺劈半径（melee）
  "cleave_pct": 0.5,       // 顺劈伤害比例
  "first": 2.0,            // 首击倍率
  "flight": 1.0,           // 炮弹飞行时间（artillery）
  "slow": [0.3, 2.0],      // [减速比例, 持续秒]
  "burn": [6, 2.0],        // [每秒灼烧伤害, 持续秒]
  "siege": 1.5,            // 对建筑伤害倍率
  "struct": 0.3,           // 对建筑额外系数（可选）
  "splash_pct": 0.5,       // 溅射比例（可选）
  "aim": "strongest"       // 选敌：nearest/backline/struct/strongest/densest/random
}
```

`kind` 写法保留了内置的 7 种攻击原型，适合快速复用。
**如果要把攻击机制完全做成自己的**，用下面的 `behaviors` 组合写法。

#### 4.1.1 组合攻击 `behaviors`

`atk` / `atk2` 可以不写 `kind`，改成 `behaviors` 数组。引擎按数组顺序执行每个组件：

```jsonc
{
  "range": 360,
  "cd": 2.8,
  "air": false,
  "aim": "strongest",
  "behaviors": [
    {"type": "projectile", "motion": "ballistic", "dmg": 170, "splash": 88,
     "splash_pct": 0.7, "siege": 1.7, "flight": 0.8, "proj": "shell"},
    {"type": "hitscan", "dmg": 8, "count": 1, "dtype": "phys", "proj": "bullet"}
  ]
}
```

可用行为：

| type | 作用 | 主要参数 |
| --- | --- | --- |
| `projectile` | 发射弹丸 | `motion`(linear/homing/ballistic)、`dmg`、`speed`、`count`、`splash`、`splash_pct`、`flight`、`proj`、`on_hit` |
| `hitscan` | 瞬发命中（机枪/激光） | `dmg`、`count`、`proj` |
| `melee` | 近战/顺劈 | `dmg`、`cleave_r`、`cleave_pct` |
| `beam` | 光束直击 + 溅射 | `dmg`、`splash`、`proj` |
| `chain` | 连锁闪电 | `dmg`、`jumps`、`falloff`、`jump_r`、`proj` |
| `cone` | 扇形喷射 | `dmg`、`angle`、`slow`、`burn`、`proj` |
| `heal` | 范围治疗 | `amount`、`radius`、`at`(self/target) |
| `buff` | 全队增益 | `as`、`ms`、`dmg_buff`、`t` |
| `spawn` | 召唤本阵营单位 | `role`(m1/r1/t2a/t2b/t3/t4)、`n`、`at`、`radius` |
| `zone` | 在目标/自身留下区域 | `zone`(poison/roots/lava/rad)、`r`、`t`、`dps`、`at` |

通用字段（伤害类组件都可用）：`dmg`、`dtype`、`siege`、`slow`、`burn`、`stun`、`root`、`knock`。
`projectile.on_hit` 可以再挂 `stun/root/slow/burn/knock`，实现“命中后眩晕/击退/点燃”。

`aim` 控制选敌：`nearest`、`backline`（优先后排）、`struct`（优先建筑）、`strongest`（最高生命）、
`densest`（周围敌人最多）、`random`。

#### 4.1.2 副武器 `atk2`

`atk2` 的结构与 `atk` 完全一样，但拥有**独立冷却、射程、选敌和攻击方式**。
例如坦克：

```jsonc
"atk":  {"range": 360, "cd": 2.8, "air": false, "aim": "strongest",
          "behaviors": [{"type": "projectile", "motion": "ballistic", "dmg": 170,
                          "splash": 88, "siege": 1.7, "flight": 0.8, "proj": "shell"}]},
"atk2": {"range": 240, "cd": 0.35, "air": true, "aim": "nearest",
          "behaviors": [{"type": "hitscan", "dmg": 8, "count": 1, "proj": "bullet"}]}
```

主炮打高价值目标，副武器扫步兵/飞行单位。**这不需要引擎里存在“机械阵营”**：
只要写 `mech: true`、自绘 `draw`、再写 `atk`/`atk2` 即可。`卫盾` 的攻击车就是这么做的。

#### 4.1.3 多武器与百分比解锁 `weapons`

`weapons` 是**额外武器**数组（`atk` 和 `atk2` 仍然有效），每件武器独立冷却、射程、选敌：

```jsonc
"weapons": [
  {"range": 320, "cd": 3.0, "air": false, "aim": "densest", "unlock": 150,
   "behaviors": [{"type": "projectile", "motion": "ballistic", "dmg": 150,
                   "splash": 80, "max_targets": 5, "splash_falloff": 1.0,
                   "flight": 0.8, "proj": "shell"}]},
  {"range": 360, "cd": 20.0, "air": true, "unlock": 300,
   "behaviors": [{"type": "projectile", "motion": "homing", "dmg": 100,
                   "count": 10, "proj": "rocket"}]}
]
```

- `unlock`：需要阵营成长达到该百分比才启用（0=一开始就有）；`atk`/`atk2` 也可写 `unlock`。
- `splash_falloff: 1.0` = 溅射**无衰减**；`max_targets` = 一次最多命中几个单位。
- 卫盾的 4 级「要塞炮台」示例就是主炮 + 机枪 + 迫击炮 + 导弹，分别在不同百分比解锁。

#### 4.1.4 自定义技能 `abilities`

`abilities` 是按冷却自动施放的 behavior 组合，不依赖内置技能名：

```jsonc
"abilities": [
  {"name": "强化弹", "cd": 8.0, "target": "enemy", "range": 280,
   "behaviors": [{"type": "projectile", "motion": "linear", "dmg": 90, "speed": 900, "proj": "bullet"}]},
  {"name": "护盾回复", "cd": 10.0, "target": "self",
   "behaviors": [{"type": "shield", "amount": 500, "pct": 0.75, "mode": "restore"}]},
  {"name": "火力过载", "cd": 18.0, "target": "self",
   "behaviors": [{"type": "buff", "at": "self", "as": 0.667, "t": 12.0}]}
]
```

- `target`：`self` / `enemy` / `ally` / `none`；
- `unlock`：可选，成长到该百分比才可用；
- `behavior` 支持 4.1.1 的全部类型，并新增 `shield`：
  `{"type":"shield","amount":5000,"pct":0.75,"mode":"restore|add|set"}`。

#### 4.1.5 护盾、永久光环与部署位置

```jsonc
"shield": 500, "shield_regen": false,
"shield_period": 60,
"aura": {"kind":"command","r":300,"hp_mult":2.0,"dmg_mult":2.0,"exclude_tier":4},
"deploy": {"mode":"mid","ratio":0.5}
```

- `shield`：固定护盾池（与 `mech` 的百分比护盾叠加）；
- `shield_period`：每 N 秒把护盾补满；`shield_regen` 控制脱战自动回盾；
- `aura.kind="command"`：范围内友军（默认排除 4 级及以上）**永久**获得 HP/伤害倍率；
- `deploy`：出生位置策略，字符串或对象都可以：
  - `"front"`：距离敌方最近的我方单位处（旧写法，仍兼容）；
  - `"base"`：核心附近的常规出生点；
  - `"mid"` / `{"mode":"mid","ratio":0.5}`：在“最前排友军”和“己方核心”连线上按
    `ratio` 插值；`0.5` 就是前线与基地的**二分之一处**。`ratio` 范围 0~1，缺省 0.5。
  - 仅对**通过出兵槽生成**的兵种有效（大招/技能召唤仍按各自逻辑落点）。

#### 4.1.6 阵营成长 `progression`

```jsonc
"progression": {
  "name": "卫盾成长",
  "points_per_cost": 1.0,     // 1 费 = 1 成长点
  "pct_per_point": 1.0,       // 1 点 = 1%
  "initial_pct": 0.0,
  "trigger_every": 10.0,      // 每 10 费触发一次阵营 buff
  "cast_all": true,           // 触发所有单位的技能/abilities 一次
  "hp_per_pct": {"1":1, "2":1, "3":2, "4":4},
  "shield_per_pct": {"2":2}
}
```

- 每次 `spawn_role` 按 `unit.cost` 累计（每个实际生成的模型都计一次）；
- 现有单位会即时获得对应生命/护盾；新单位出生时继承当前百分比；
- 每跨过 `trigger_every` 点，触发一次全阵营技能（`cast_all`）；
- 无硬上限，可把 `trigger_every` 设为 0 关闭自动触发。
- **平衡提示**：上面的 `pct_per_point=1.0` 是“1 费=1%”的标准写法；`factions/卫盾.json`
  为了与内置五阵营打得有来有回，实际使用了 `pct_per_point=0.25`（每 4 费 +1%），并把
  `hp_per_pct` 降为 0.3/0.3/0.6/1.2。想要更快成长，直接把这些值调回去即可。

### 4.2 光环 `aura`

```jsonc
{"kind": "devotion", "r": 130, "val": 0.12}
```

* `devotion`：周围友军受伤降低 `val`；
* `plague`：周围敌人每秒受到 `val` 伤害；
* `chill`：周围敌人减速 `val`。

### 4.3 技能 `skills`

```jsonc
{"name": "heal", "cd": 2.2, "amount": 45, "range": 220}
```

可用技能名与必填参数：

| name | 必填参数 | 效果 |
| --- | --- | --- |
| `heal` | range, amount | 治疗生命比例最低的友军 |
| `charge` | dmg, knock | 俯冲突袭并击退 |
| `holy_nova` | r, dmg, heal | 范围伤害 + 范围治疗 |
| `raise` | range | 从尸体唤起 1 名本方基础近战 |
| `army` | n | 在周围召唤 n 名本方基础近战 |
| `bloodlust` | range | 给周围一名友军嗜血 |
| `stomp` | r, dmg, stun | 震地眩晕 |
| `bladestorm` | dur, tick, r, dmg | 剑刃风暴持续绞杀 |
| `laser` | length, dmg, dur | 横扫激光 |
| `entangle` | range, t, dps | 根须缠绕持续伤害 |
| `rejuv` | range, amount | 持续治疗 |
| `starfall` | r, n, dmg, splash | 多颗流星 |
| `spawn_larva` | n | 孵化虚空幼虫（一般只给虚空敌人用） |
| `judgment` | r, n, dmg, splash | 审判之光连击 |
| `freeze_nova` | r, dmg, stun | 冰封新星 |
| `warcry` | r, val, t | 周围友军攻速/移速增益 |
| `salvo` | r, n, dmg, splash | 导弹齐射 |
| `deploy` | n | 投放 n 名本方基础近战 |
| `rootwave` | length, dmg, stun, w | 直线根须穿刺 |
| `grove` | r, pct | 范围治疗（最大生命比例） |

`raise` / `army` / `deploy` 召唤的都是**本阵营的 `m1`兵种**，导入阵营无需改代码。

### 4.4 亡语 `on_death`

```jsonc
{"kind": "poison", "r": 90, "dps": 20, "t": 4.0}
```

目前只支持 `poison`（死亡时留下毒云）。

### 4.5 自定义绘制 `draw`（推荐，造型完全由 JSON 决定）

`draw` 不是贴图，而是**矢量图元数组**；每个图元会被翻译成与内置兵种相同的 `Pen` 调用，
再走同一套超采样、描边、平滑缩小与贴图缓存流程。坐标单位 = 兵种半径 `r`，脚底在 `y = +1`，
头顶约 `y = -1`，向右为 `+x`。

```jsonc
"draw": {
  "outline": "#100c16",       // 可选，整体描边色
  "outline_w": 0.07,          // 可选，描边宽度（单位=半径）
  "box": [4.8, 4.8, 2.4, 2.6],// 可选；不写则按图元自动算画布
  "shapes": [
    {"kind": "ellipse", "x": 0, "y": 0.98, "w": 1.8, "h": 0.34, "color": "d", "alpha": 150},
    {"kind": "rect", "x": -0.32, "y": 0.30, "w": 0.26, "h": 0.70, "rad": 0.10,
     "color": "steel_d", "mirror": true},
    {"kind": "bar", "x1": 0.56, "y1": 0.58, "x2": 0.88, "y2": -1.02, "w": 0.12, "color": "wood"},
    {"kind": "circle", "x": 0.0, "y": -0.84, "r": 0.30, "color": "skin"},
    {"kind": "poly", "pts": [[0.62,-1.12],[1.14,-1.07],[1.00,-0.70]], "color": "steel_l"},
    {"kind": "star", "x": 0, "y": -0.1, "r": 0.16, "points": 6, "inner": 0.45, "color": "a"}
  ]
}
```

| kind | 必填字段 | 说明 |
| --- | --- | --- |
| `circle` | x, y, r | 实心圆 |
| `ring` | x, y, r, w | 圆环 |
| `ellipse` | x, y, w, h | 椭圆；可选 `width` 空心线框 |
| `rect` | x, y, w, h | 矩形（左上角）；可选 `rad` 圆角 |
| `poly` | pts | 多边形，≥3 个 `[x,y]` |
| `line` | x1, y1, x2, y2, w | 直线 |
| `bar` | x1, y1, x2, y2, w | 圆头粗线（肢体/武器杆） |
| `arc` | x, y, rx, ry, a0, a1, w | 圆弧，**角度制** |
| `shade` | x, y, r | 带高光的球体 |
| `star` | x, y, r | 星形；可选 `points`、`inner` |

公共字段：`color`（缺省 `"p"`）、`alpha`（0~255）、`mirror: true`（沿 x=0 镜像再画一次，
左右对称的腿/肩/翅膀/羽毛非常有用）。

颜色名：
- 阵营调色板：`p` 主色、`s` 副色、`a` 点缀色、`d` 暗色、`l` 亮色、`pd` 主色加深；
- 固定材质色：`white dark steel steel_d steel_l wood wood_d leather gold gold_d bone bone_d skin
  orc orc_d troll fur fur_d ice ice_d flesh flesh_d bark bark_d leaf leaf_d void void_d void_l`；
- 也可直接写 `[R,G,B]` 或 `"#RRGGBB"`。

绘制顺序即数组顺序：先画阴影/披风/翅膀/尾巴，再画身体、护甲，最后画头、眼睛、武器与发光点。
地面单位在 `y≈0.98` 画一个椭圆影子；**飞行单位不要画地面影子**（精灵会随 `fly_z` 抬高）。
画布不写 `box` 时按所有图元（含 mirror）自动计算，通常不需要手写。

> 本目录的三个示例阵营（卫盾 / 琥珀古纪 / 青花瓷庭）全部使用 `draw` 自绘，
> 可直接复制修改。想快速看出效果：`python tools/faction_draw_sheet.py`。

### 4.6 复用内置外观 `art`（可选）

不想自绘时，可以改用 `art` 字段复用内置程序化美术：

```
footman longbow paladin cleric gryphon seraph
skeleton skelarcher abomination necro wyrm lichking
grunt axethrower wolfrider shaman tauren warchief
droid rifleman flamewalker rocketeer tank titan
bladedancer ranger bear druid treant priestess
larva spitter carapace flyer brood behemoth voidlord
archangel bonedragon ancestor frigate sacredtree
```

外观会按阵营配色重新上色；同一个外观可以给不同兵种使用。`draw` 与 `art` 同时存在时以 `draw` 为准。

---

## 5. 神话单位 `mythic`（可选）

危机大招模板中的「召唤」类会召唤本阵营的神话单位。字段与普通兵种相同，但不需要
`role`/`tier`，并且会自动成为 5 阶、免疫控制、仅由大招召唤：

```jsonc
{
  "name": "星界执政官",
  "draw": { ... },                 // 与普通兵种相同；也可用 "art": "archangel"
  "hp": 9000,
  "armor": 0.30,
  "speed": 62,
  "r": 30,
  "flying": true,
  "fly_z": 78,
  "atk": {"kind": "beam", "proj": "holybeam", "dmg": 105, "cd": 1.0, "range": 260,
          "dtype": "magic", "splash": 65, "air": true},
  "aura": {"kind": "devotion", "r": 220, "val": 0.15},
  "skills": [{"name": "judgment", "cd": 9.0, "r": 380, "n": 10, "dmg": 175, "splash": 60}],
  "desc": "……"
}
```

**如果你选择的大招模板会召唤神话单位，就必须提供 `mythic`**（否则校验会报错）。
这些模板是：`light_legion`、`undead_army`、`orc_ancestor`、`mech_frigate`、`elf_tree`。

大招模板里对内置兵种的引用（如 `light_t4`、`undead_m1`、`elf_sacredtree`）会自动映射到
本阵营的 `t4` / `m1` / `mythic`，因此不需要在 JSON 里写兵种 key。

---

## 6. 防御塔 `tower`

防御塔的外观（`draw`）和攻击方式（`attack`）都可以完全由 JSON 决定。
`tower` 可以是塔型字符串（只用于快速原型），也可以是对象：

```jsonc
"tower": "tesla"      // 快速原型：外观+数值都沿用该内置塔型
```

> 完整自定义阵营请写 `draw` + `attack`，不要依赖字符串写法复用内置塔。
> 本目录三个示例阵营的塔全部是自绘外观 + 自定义攻击。

```jsonc
"tower": {
  "name": "星界方尖塔",
  "base": "holy",        // 可选：只作为光效/炮台外观/缺省数值的模板；写了 draw 后不再复用它的塔身外观
  "attack": {
    "kind": "proj",      // 必填：proj / hitscan / beam / chain / cone / artillery（塔不能用 melee）
    "proj": "holy",      // 弹道外观（程序化绘制名）
    "dmg": 42, "cd": 1.35, "range": 300,
    "dtype": "magic", "pspeed": 560, "splash": 45, "air": true,
    "heal_pulse": 0      // 可选：每 3 秒治疗周围友军的固定数值（内置圣光塔=15；不写=0）
  },
  "draw": {
    "guard": { "shapes": [ ... ] },   // 护卫塔的图元（坐标系与兵种 draw 相同）
    "core":  { "shapes": [ ... ] }    // 核心的图元
  }
}
```

### 攻击 `attack`

字段与兵种 `atk` 完全一致（见 4.1），此外：

- `kind` 不能是 `melee`；
- `heal_pulse` 为塔专属：每 3 秒治疗 210 范围内友军该数值的生命；
- `core` 的最终伤害 = `dmg × 1.4`，射程 = `range + 30`（与内置塔一致）；
- 攻击数值会进入「数值控制台 → 防御塔」，可继续微调。

想完全自定义攻击时用 `attack`；想沿用 `base` 塔型只改数值时，可以不写 `attack`，
直接在塔对象里写 `dmg/cd/range/...` 平铺字段。**两者不要混用**（校验会报错）。

`attack` 同样支持 `behaviors` 组合攻击：

```jsonc
"attack": {
  "range": 305, "cd": 2.2, "air": true, "aim": "struct",
  "behaviors": [
    {"type": "projectile", "motion": "ballistic", "dmg": 110, "splash": 72,
     "siege": 1.35, "flight": 0.9, "proj": "shell"},
    {"type": "hitscan", "dmg": 11, "count": 2, "proj": "bullet"}
  ]
}
```

### 外观 `draw`

- `guard` / `core` 各是一份 `draw`（结构同 4.5），也可以只写一份共用的 `shapes`；
- 坐标系是塔的画布单位（不是兵种半径）：地面在 `y=0`，向上为负；数值通常用几十到几百；
- 不写 `box` 时按图元自动计算；塔的画布上限 600；
- 受损/重创会在塔身上叠加裂纹，核心/护卫塔被摧毁后使用通用碎石废墟；
- 塔顶部光效位置会按 `core/guard` 画布高度自动计算；
- 三个示例阵营的塔全部为 `draw` 自绘（盾构塔 / 万古松脂母巢塔 / 青花镇妖宝塔），
  攻击方式分别为追踪弹 + 机枪、落石 + 荆棘弹（带治疗脉冲）、追踪弹幕 + 连锁闪电（带治疗脉冲）。

---

## 7. 被动 `passive`

`name`/`desc` 只用于显示；真正的数值在 `traits`：

```jsonc
"passive": {
  "name": "星辰庇护",
  "desc": "全体单位获得8%闪避；脱战3秒后每秒恢复1%最大生命。",
  "traits": {
    "evasion": 0.08,        // 全体闪避（0~1）
    "ooc_regen": 0.01,      // 脱战后每秒回复最大生命比例
    "ooc_delay": 3.0,       // 脱战判定秒数
    "shield": 0.18,         // 机械单位护盾占最大生命比例（需要兵种 mech=true）
    "shield_delay": 4.0,    // 护盾回复延迟
    "berserk_hp": 0.5,      // 狂怒生命阈值（需要兵种 berserk=true）
    "berserk_as": 0.35,     // 狂怒攻速加成
    "berserk_ms": 0.10      // 狂怒移速加成
  }
}
```

不写的数值按 0 处理（`shield` 与 `berserk_*` 未写时会沿用内置同类默认值：护盾 18%、狂怒阈值 50%）。
`shield` 只对 `mech: true` 的兵种生效，`berserk_*` 只对 `berserk: true` 的兵种生效。
导入阵营的被动数值不进入「数值控制台 → 阵营被动」（那里是内置阵营参数），请直接改 JSON 后重新导入。

---

## 8. 法术 `spell`

复用 7 种已经写好的法术实现，可改名字、说明与数值：

```jsonc
"spell": {
  "name": "星辉洗礼",
  "desc": "治疗全军28%生命并赋予护盾，三处敌群遭到星辉惩击。",
  "template": "light",          // light / undead / orc / mech / elf / convert / turret
  "params": {
    "heal": 0.28, "shield": 0.18, "shield_t": 6.0,
    "strikes": 3, "search_r": 90, "strike_r": 80, "strike_dmg": 110, "delay": 0.6
  }
}
```

各模板可用参数：

| template | 参数 |
| --- | --- |
| `light` | heal, shield, shield_t, strikes, search_r, strike_r, strike_dmg, delay |
| `undead` | n, radius, radius_y |
| `orc` | heal, as_buff, as_t, ms_buff, ms_t |
| `mech` | strikes, search_r, strike_r, strike_dmg, delay, gap |
| `elf` | search_r, root_r, root_t, dps, heal |
| `convert` | n, budget, search_r, r, hp_pct, max_tier, air, total_cap |
| `turret` | shells, search_r, r, dmg, splash, flight, stun |

参数可省略，省略时使用模板默认值。`undead` 模板召唤的是本阵营 `m1`。

### 重铸协议 `convert`

`convert` 是**永久重铸/转化**，不是限时魅惑：把敌方单位拆除，再在同一个位置重构为我方单位。

- 在敌军最密集处附近（`search_r` 用于找密集点，`r` 是实际作用半径）选择目标；
- **按前线位置从前往后**依次选：从离己方前线最近的敌人开始，逐个尝试；
  如果加入后总权重超过 `budget`，就跳过这个单位，继续尝试下一个；
- 每个单位有 `weight`（单位字段，可选）：默认按 tier 为 m1/r1=1、t2=3、t3=8、t4=16、
  神话=24；也可以在 JSON 里单独覆盖；
- 在**原位置**重铸为本阵营的**同 role 兵种**（m1→m1、t3→t3、t4→t4；
  特殊 role 按 tier 回退）；
- `budget`：每次施放的**总权重预算**（0=不按权重限制）；传奇单位把 `weight` 设到
  高于 `budget` 就会永远放不进预算，无法被重铸；
- `n`：每次最多重铸几个（0=不限；通常交给 `budget` 控制）；
- `hp_pct`：新单位继承的最大生命比例（0~1，默认 0.8）；
- `max_tier`：最高可重铸到几级（默认 4；神话/5 级和 `unstoppable` 单位永远不可转化）；
- `total_cap`：本局该阵营最多重铸多少个单位（0=不限，默认 0）；
- `air`：1/0，是否把飞行单位也纳入候选。

```jsonc
"spell": {
  "name": "重铸协议", "template": "convert",
  "params": {"n": 0, "budget": 6, "search_r": 240, "r": 300, "hp_pct": 0.6,
             "max_tier": 2, "air": 1, "total_cap": 0}
}
```

卫盾的权重与预算：m1/r1=1、t2=3、t3=8、t4=16、神话=24，`budget=6`、`max_tier=2`。
因此一批普通可重铸 6 个，精英 2 个；重装（t3）与传奇（t4）**不参与重铸**，
`total_cap: 0` 表示不限每局次数。

### 炮台齐射 `turret`

锁定最密集的敌群，从核心/炮台位置打出 `shells` 发重弹，落点带 `splash` 溅射与
`stun` 眩晕。适合作为“法术位切换后的炮台攻击”。

```jsonc
"spell": {
  "name": "要塞炮击", "template": "turret",
  "params": {"shells": 3, "search_r": 260, "r": 180, "dmg": 150,
             "splash": 85, "flight": 0.45, "stun": 0.5}
}
```

### 两套法术与切换 `spell.switch`

一个阵营可以有**两套法术逻辑**，在指定时点切换。`switch.to` 是另一套完整的法术对象
（`name/desc/template/params`，不能再嵌套 `switch`）。

```jsonc
"spell": {
  "name": "重铸协议", "template": "convert", "params": {...},
  "switch": {
    "on": "ult",                 // 任意大招触发；也可用 time/progression/core_hp
    "to": {
      "name": "要塞炮击", "template": "turret", "params": {...}
    }
  }
}
```

| `on` | 触发条件 | 额外字段 |
| --- | --- | --- |
| `ult` | 发动匹配的大招后立即切换 | `template`（大招模板名）和/或 `cat`（大招类别）；都不写=任意大招 |
| `time` | 对局时间到达 `at` 秒 | `at` |
| `progression` | 阵营成长达到 `pct`% | `pct` |
| `core_hp` | 核心生命比例低于 `hp`（0~1） | `hp` |

切换后，HUD/播报会显示新的法术名，下一次法术槽使用新法术；每局只切换一次。
`factions/卫盾.json` 的示例：**任意大招**发动后，法术从“重铸协议”永久切换为
“要塞炮击”（`turret`）。`ult` 触发也可以写 `template`/`cat` 只匹配特定大招；
不写就是任意大招。

---

## 9. 危机大招 `ults`（正好 3 个，类别互不相同）

与内置阵营一致：一个阵营正好三个大招，分别属于 **清场 / 召唤 / 增益 / 控制** 中的不同类别，
`cat` 只能是这四个值之一，且三个不能重复。校验会拒绝数量不对或类别重复的 JSON。

每个大招复用 15 个内置实现之一（`template`；另有通用模板 `tower_barrage`），可以自由改名字、分类、说明、整体强度与单个数值：

```jsonc
{
  "name": "星界审判",
  "cat": "清场",                       // 必填：清场 / 召唤 / 增益 / 控制（三个不能重复）
  "short": "神谕之眼注视战场……",        // 发动时的说明文字
  "template": "light_oracle",          // 必填，内置模板
  "default": true,                     // 可选；不写则第一个为默认（★）
  "power": 1.0,                        // 可选，整体强度倍率（默认继承模板平衡值）
  "crisis_power": 1.0,                 // 可选，危机模式额外强度倍率
  "overrides": {"wave_dmg": 300, "sword_dmg": 950}   // 可选，覆盖模板的数值
}
```

可用模板与类型：

| template | 类型 | 说明 |
| --- | --- | --- |
| `light_oracle` | 清场 | 审判之光三轮 + 神谕之剑 |
| `light_legion` | 召唤 | 大天使 + 炽天使 + 圣骑士（需 mythic） |
| `light_revive` | 增益 | 核心圣盾、复活、全军护盾狂热 |
| `undead_army` | 召唤 | 亡者大军 + 骸骨巨龙（需 mythic） |
| `undead_blight` | 清场 | 瘟疫之潮，被吞噬者化为本方基础兵 |
| `undead_frost` | 控制 | 全场冰封 + 冰霜巨龙 |
| `orc_ancestor` | 召唤 | 先祖英灵（需 mythic） |
| `orc_bloodrage` | 增益 | 全军血怒 + 狼骑/牛头人 |
| `orc_rift` | 清场 | 三道裂谷 + 熔岩 |
| `mech_nuke` | 清场 | 双弹头核爆 + 辐射区 |
| `mech_frigate` | 召唤 | 星际护卫舰（需 mythic） |
| `mech_bastion` | 控制 | EMP + 炮台 + 机甲空投 |
| `elf_tree` | 召唤 | 远古圣木（需 mythic） |
| `elf_starfall` | 清场 | 流星雨 + 月神之矛 |
| `elf_volley` | 增益 | 缠绕 + 箭雨 + 游侠驰援 |
| `tower_barrage` | 清场 | 主炮台弹幕：大量炮弹覆盖战场 + 三发重弹（通用模板，不绑定阵营） |

`overrides` 的键必须存在于模板参数中（写错会报错并列出可用键）。
导入阵营的大招数值同样会出现在「数值控制台 → 危机大招」中，可继续微调；
`power` 与 `crisis_power` 也可以在那里调。

### 9.1 自定义演出 `fx`（大招画面不必和模板一样）

大招的**伤害逻辑**复用模板，但**画面**可以完全自己写。给大招加一个 `fx` 对象，
引擎会按时间轴调用内置特效原语；`replace`（默认 true）为真时，模板自带的演出会被跳过：

```jsonc
{
  "name": "万窑天青雨", "cat": "清场", "template": "light_oracle",
  "fx": {
    "replace": true,
    "colors": ["#58c8d8", "#f2fbff", "#e0a63c"],   // a / b / c 三个颜色别名
    "shake": 12,                                    // 发动时的镜头震动
    "duration": 6.5,                                // 脚本运行时长（秒）
    "zoom": 0.8,                                    // 可选：导播镜头缩放
    "timeline": [
      {"t": 0.0,  "do": "ring",   "at": "core", "r0": 60, "r1": 900, "life": 1.4, "w": 10, "color": "b"},
      {"t": 0.15, "do": "pillar", "at": "core", "w": 220, "h": 1300, "life": 2.0, "color": "a"},
      {"t": 0.25, "do": "burst",  "at": "core", "n": 70, "speed": 420, "life": 1.6, "size": 9, "up": 180},
      {"t": 0.5,  "do": "decal",  "at": "focus", "r": 320, "alpha": 110, "life": 12},
      {"t": 0.0,  "do": "sound",  "name": "holy", "vol": 0.9}
    ],
    "strike": [
      {"do": "ring",  "r": 200, "life": 0.5, "w": 8, "color": "a"},
      {"do": "burst", "n": 18, "speed": 140, "life": 0.6, "size": 6, "up": 80}
    ]
  }
}
```

- `timeline`（最多 16 条）：按 `t` 秒依次播放，`at` 可选 `core`（己方核心）/ `front`（前线）/ `focus`（镜头焦点）。
- `strike`（最多 10 条）：每次打击（弹道/范围命中点）都在落点播放一遍，参数里带 `r` 的会按落点半径缩放。
- 可用原语 `do`：
  | do | 说明 | 主要参数 |
  | --- | --- | --- |
  | `ring` | 地面冲击波环 | r0, r1, life, w |
  | `pillar` | 竖直光柱 | w, h, life |
  | `burst` | 粒子爆散 | n, speed, life, size, up, z |
  | `spark` | 电火花 | n, speed, life, z |
  | `debris` | 碎块飞溅 | n, speed, size |
  | `smoke` | 烟团 | n, size, life, speed, z |
  | `glow` | 光晕点 | r0, r1, life, z |
  | `flash` | 全屏闪光 | alpha, life |
  | `shake` | 镜头震动 | v |
  | `decal` | 地面残留印记 | r, alpha, life, kd |
  | `sound` | 音效 | name, vol |
- `color` 写 `a` / `b` / `c`（映射 `colors` 数组），也可以直接写 `"#RRGGBB"` 或 `[R,G,B]`。
- `replace` 写 false 时，模板演出照常播放，`fx` 只是额外叠加一层。

三个大招生效时的演出直接由模板决定，所以只要模板不同，表现就不同。示例：

| 阵营 | 清场 | 召唤 | 增益 / 控制 |
| --- | --- | --- | --- |
| 卫盾 | `tower_barrage` 要塞齐射 | `undead_army` 钢铁洪流 | `elf_volley` 伪无敌力场（增益） |
| 琥珀古纪 | `elf_starfall` 琥珀纪大灭绝 | `elf_tree` 太古神木龙苏醒 | `undead_frost` 万古琥珀封冻（控制） |
| 青花瓷庭 | `light_oracle` 万窑天青雨 | `light_legion` 九龙仙舫降世 | `light_revive` 冰裂重凝大阵（增益） |

（三个示例分别覆盖 清场/召唤/增益、清场/召唤/控制、清场/召唤/增益；内置阵营也并非每个都同时有清场，
关键是**同阵营内三个类别互不相同**。）

> 平衡提示：内置阵营的数值经过数千局自动平衡。导入阵营默认直接使用你填的数值，
> 建议先复制一个内置阵营的导出模板作为起点，再在数值控制台里用「快速评测」检查兵种强度。

---

## 10. 常见错误

| 提示 | 原因 |
| --- | --- |
| `id：… 是内置/保留名称` | `id` 不能叫 light/undead/orc/mech/elf/random/void 等 |
| `units：缺少 t3 兵种（6 个 role 必须齐全）` | 6 个 role 必须各有一个 |
| `需要一个外观 art…或自定义绘制 draw` | 既没写 `art` 也没写 `draw` |
| `draw.shapes[i].kind：… 不支持` | 图元名拼错，见第 4.5 节 |
| `draw.shapes[i].color：颜色…未知` | 颜色名拼错，见 4.5 节的颜色表 |
| `art：… 不存在` | 复用内置外观时名字拼错，见第 4.6 节 |
| `tower.attack.kind：防御塔不能使用 melee` | 塔攻击改用 proj/hitscan/beam/chain/cone/artillery |
| `tower.dmg：使用 attack 完整定义攻击时，不要再写平铺数值字段` | 统一写进 `tower.attack` |
| `tower.draw：至少需要 guard 或 core 的绘制` | 写 `guard` / `core`，或直接写一份 `shapes` |
| `behaviors：至少需要一个有效行为` | 检查 `type` 是否为支持的 10 种，参数是否齐全 |
| `atk2：应为对象` | 副武器与 `atk` 结构相同；不想要就删掉 |
| `aim：… 不支持` | 选敌只能写 nearest/backline/struct/strongest/densest/random |
| `ults：应为正好 3 个危机大招组成的数组` | 必须正好 3 个 |
| `ults：三个大招的类别必须互不相同` | `cat` 重复了，改成 清场/召唤/增益/控制 中不同的三个 |
| `ults[i].cat：… 不支持` | `cat` 不在四个类别里 |
| `template：… 不支持` | 大招模板名拼错，见第 9 节 |
| `会召唤本阵营的神话单位，请提供 mythic` | 选了召唤类模板但没写 `mythic` |
| `JSON 语法错误：第 X 行第 Y 列` | 逗号 / 引号 / 括号问题（JSON 不支持注释） |
| `文件不是 UTF-8 编码` | 用记事本另存为 UTF-8 |

校验失败时导入界面会显示具体行号/字段名，修正后重新导入即可；同 id 会自动替换。
