---
name: pokemon-custom-effect
display_name: 宝可梦自定义效果脚本
display_name_en: Pokémon Custom Effects & Scripts
description: 给 Pokémon Essentials 同人游戏加「自定义效果」和「自定义脚本」—— 特性/道具/招式效果、没有钩子时的方法级补丁，以及用户想要的任何功能脚本（变速、热键、自动回血、跳过演出、遇敌开关、HUD、自动存档…）。自动识别引擎世代（v16~v21.1）与计时模型（按帧 / 按秒）、读出游戏自己的效果注册表与参数签名、在当前游戏里找出脚本该挂的位置（每帧 / 输入 / 战斗 / 存档 / 换图）、把代码写成一段可回滚的脚本插到 Main 之前。当用户说要加特性/道具/招式效果、改战斗逻辑、挂 BattleHandlers/AbilityEffects、加任何全局功能脚本（变速、热键、常驻逻辑、改引擎行为），或者问「这个效果/功能该写在哪」时使用。
---

# 宝可梦同人工具 · 自定义效果 / 脚本

给游戏加一段代码，走完整条链：**认引擎 → 认落点 → 读参数 → 生成 → 校验 → 落盘**。

两种活，别混：

| | 落点 | 用什么 |
|---|---|---|
| **效果**（特性 / 道具 / 招式） | 挂在一个 ID 上的战斗逻辑 | `hooks` 现读处理器 → `--kind ability/item/move` |
| **脚本**（用户想要的任何功能） | 时机：每帧 / 按键 / 某个方法 / 启动时 | `entry` 找落点 + `tpl` 选骨架 → `--kind script` |

工具不猜：钩子名、参数个数、招式类名全部从**这个游戏自己的脚本**里读出来；
引擎版本先看版本号，再用函数指纹对官方基准（9 个版本内置）；
**脚本能挂在哪**（`entry`）和**计时模型**（按帧还是按秒）同样是现读的。

## 环境

- **Python 3.8+，零第三方依赖**。整个 `pokemon-custom-effect/` 目录拷走就能用，
  不需要 pip install、不需要本仓库其它代码。
- 内置 `_vendor/rmarshal.py`（Ruby Marshal 读写）和 `data/baselines.json.gz`
  （9 个版本的函数指纹基准，约 800KB）。
- `python ce_cli.py doctor` 自查：Python 版本、内置依赖、能不能读目标游戏。
- 想额外看「官方引擎源码」做对照时才需要主项目（`PKMN_TOOLS_ROOT` 指过去即可），
  没有也完全不影响改效果。

## 铁律

1. **不要手写注册语句去试。** 先 `hooks` 拿现成的钩子名和参数名 ——
   v19 的登场处理器 3 个参数、v20 的 4 个；同人游戏的参数名还可能被改成
   `power` 而不是官方的 `baseDmg`。猜错就是 `ArgumentError` 或静默不触发。
2. **优先挂处理器**，别改引擎原函数。v18+ 走
   `BattleHandlers::X.add` / `Battle::AbilityEffects::X.add` /
   `Battle::ItemEffects::X.add`；v16/v17 没有处理器，只能 alias。
3. **只有「没有钩子的全局判定」才用 `--kind patch`**（例如让对手特性失效要改
   `Battle::Battler#abilityActive?`）。patch 必须 alias 原方法再调用它，
   **不能把原逻辑删掉重写**。
   ★ **有插件的游戏必须 `--defer`（默认 auto）**：插件脚本在普通脚本之后才加载，
   插件里同名 `def` 会把我们的覆盖顶掉。`install` 的 `plugin_overrides`
   字段会列出「哪些插件也定义了这个方法」，非空就一定要延迟。
4. **产物只写进一个脚本**：`[ce] custom effects`，插在 Main 之前，每段用
   `# >>> ce:<slug>` / `# <<< ce:<slug>` 包着。重跑同 slug = 替换，不会堆。
5. **改之前一定有备份**，改之后一定回读校验。`install` 自动做这两件事。
6. **没有数据就没有效果。** 特性/道具/招式的 ID 必须先存在于
   `PBS/abilities.txt` / `items.txt` / `moves.txt`（或 `.dat`），
   否则代码挂上去也永远不触发。`check` 会告诉你缺哪条、要补什么。
7. **对玩家显示的文本一律 `_INTL("…")`**，否则翻译不了。
8. **想改官方已有特性的行为**：用同一个 ID 再注册一次
   （`HandlerHash#add` 是覆盖写）。注意那是**替换**不是叠加。

### 脚本类（`--kind script`）的额外铁律

9. **每帧入口只能 alias 再调原方法**：`Input.update`、`Graphics.update`、
   `System.uptime` 都有人用，直接 `def` 会把原逻辑整个顶掉（`verify` 会给 warning）。
   `unless method_defined?(:__ce_orig_xxx)` 守卫必须写，否则重载会套娃。
10. **变速要先看计时模型，别背咒语**：v20.1 及以前按帧计时 →
    改 `Graphics.frame_rate`；v21 起改成按秒（`System.uptime` 满脚本都是）+
    `vsync`/`syncToRefreshrate` 锁帧 → 改帧率**一点用都没有**，只能缩放时间。
    `tpl --name speed` 会给出 `plan.model`，`--template speed` 自动按它生成。
11. **按键只能是 RGSS 常量**（`SHIFT/CTRL/ALT/F5~F12/A/B/C/X/Y/Z/L/R`）。
    写 `Input::Q` = 启动 `NameError` 黑屏；工具会拒绝游戏里没用过的非标准键名。
    也别用 `Input.pressex?`（RMXP 有、mkxp 没有）。
12. **别用 `puts` 调试**：Windows 版没控制台，写文件（`reference/scripts.md` 有现成写法）。
13. **脚本跑在 `Game.initialize` 之前**：只做「定义模块 / 挂方法 / 设开关」，
    别读存档、地图、`GameData`（会 `Unknown ID`）。
14. **要覆盖插件里也定义的方法就 `--defer`**：我们排在插件之前，
    被抢了就包进 `PkmnCE.after_plugins`。
15. **脚本先找落点，再写代码**：需求 → `entry`（现读这个游戏）→ 形态 → 代码。
    别背方法名：换地图 v21.1 是 `Scene_Map#transfer_player`、旧版是
    `pbTransferPlayer`；`entry` 的 `missing` 就是在提醒你改名了。

## 工作流

```bash
CE="python <技能目录>/ce_cli.py"
```

下面是**效果**的六步；**脚本**（用户想要的任何功能）跳到最后那节「自定义脚本」。

### 1. 认引擎

```bash
$CE doctor <游戏目录>          # 环境 + 游戏一起看
$CE scan   <游戏目录> --deep   # family（16/17/18/19/20/21）、脚本容器、PBS、注册表、计时模型
```

版本号读不出来时会按指纹兜底，`baseline_why` 里写得明明白白。

### 2. 认钩子

```bash
$CE hooks <游戏目录> --kind ability --want "登场时降低对手攻击"
# → best.hook = OnSwitchIn, args = ability,battler,battle,switch_in

$CE hooks <游戏目录> --kind ability     # 列出全部可用钩子
$CE hooks <游戏目录> --kind move --want "命中后追加灼伤"
```

`--kind`：`ability` / `item` / `move`（招式返回「重写哪个方法」）。

### 3. 确认 ID 存在

```bash
$CE check <游戏目录> --kind ability --id MYABILITY
# exists=false 时 hint 里直接给 PBS 该追加的那几行
```

新招式还要看 `function_code`：`FunctionCode` 必须写成它给的那个值。

### 4. 写代码（写到临时文件）

只写**方法体 / proc 体**，外壳由模板生成：

```ruby
battle.pbShowAbilitySplash(battler)
battle.allOtherSideBattlers(battler.index).each do |b|
  next if !b.near?(battler)
  next if !b.pbCanLowerStatStage?(:ATTACK, battler)
  b.pbLowerStatStage(:ATTACK, 1, battler)
end
battle.pbHideAbilitySplash(battler)
```

参数名用 `hooks` 返回的那几个。招式用 `user` / `target`；
v16/v17 的 `pbEffect` 用 `attacker` / `opponent`。

### 5. 生成 + 校验 + 落盘

```bash
$CE install <游戏目录> \
    --kind ability --id MYABILITY --hook OnSwitchIn \
    --slug my_ability --body /tmp/body.rb --desc "登场时降低对手攻击"
```

没有钩子、必须改判定的：

```bash
$CE install <游戏目录> --kind patch --parent Battle::Battler \
    --hook "abilityActive?" --slug my_patch --body /tmp/patch.rb
# 有插件会自动加 --defer（延迟到 PluginManager.runPlugins 之后）；
# 输出里的 plugin_overrides 会告诉你哪些插件也定义了这个方法
```

先 `--dry` 看 `applied.targets` 是不是想写的位置。校验不过不写，`--force` 才硬写。

### 6. 收尾

```bash
$CE list   <游戏目录>             # 现在装了哪些段
$CE remove <游戏目录> --slug xxx  # 只删这一段（备份照旧）
$CE verify <游戏目录>             # 整份脚本结构检查
```

## 自定义脚本（用户想要的任何功能）

脚本 = 不挂 ID、不靠处理器的一切功能：变速、热键、自动回血、跳演出、遇敌开关、
HUD、自动存档、改某个引擎方法的判定……**变速只是其中一个例子，别把它当模板**。

要交付的是**流程**，不是「从模板里挑一个」：
**判形态 → 在这个游戏里找落点 → 写最小代码 → 校验 → 进游戏验**。

### 1. 判形态（决定代码长什么样）

| 需求形状 | 例子 | 形态 |
|---|---|---|
| 一直在起作用 | 自动回血、HUD、检测到就做点事 | `--template loop`（每帧，挂 `Input.update`） |
| 玩家按键触发 | 一键存档、调试开关、跳过演出 | `--template hotkey` |
| 某件事发生时插一段 | 开战前改配置、进图初始化、存档前写数据 | `--kind patch` 那个方法 |
| 启动时一次 / 自己造东西 | 读配置、定义新类 | `--template misc` |
| 战斗内某 ID 的逻辑 | 特性 / 道具 / 招式效果 | **不是脚本**，回去走 `hooks` |

判据：**「什么时候发生」有现成方法吗？** 有 → patch；没有但需要「一直/按键」→
loop / hotkey；都没有 → misc 自己造。

### 2. 找落点（现读这个游戏，别背方法名）

```bash
$CE entry <游戏目录>                  # 每帧 / 输入 / 战斗 / 遇敌 / 换图 / 存档 / HP / 对话框
$CE entry <游戏目录> --want 存档      # 按关键词筛
$CE tpl   <游戏目录>                  # 四个模板 + 这个游戏适合哪个
```

`entry` 给的是**这个游戏真实的脚本名 + 行号 + 建议**；`missing` 里的说明这一代
改名/拆类了 → 换 `grep` 搜关键词，再 `func` 读真实源码。

同一件事跨版本名字不同，**以 entry/grep 为准**：换地图 v21.1 是
`Scene_Map#transfer_player`，旧版常见 `pbTransferPlayer`。

### 3. 装

```bash
# 每帧常驻（大多数需求）：正文 = 每帧要做的事
$CE install <游戏目录> --kind script --template loop --slug auto_heal \
    --inline 'return if !$player || !$player.party
hurt = $player.party.find { |p| p.hp > 0 && p.hp < p.totalhp }
return if !hurt
hurt.pbRecoverHP(1)'

# 热键
$CE install <游戏目录> --kind script --template hotkey --slug quick_save \
    --params "key=F6" --inline 'SaveData.save if $player'

# 某件事发生时（patch）：先 alias 原方法再调
$CE install <游戏目录> --kind patch --parent Scene_Map \
    --hook "transfer_player" --slug init_on_map --body /tmp/patch.rb

# 变速（特例：要读计时模型，见下）
$CE install <游戏目录> --kind script --template speed --slug game_speed \
    --params "factor=2.5"
```

### 4. 变速为什么特殊（唯一需要先读引擎的需求）

```bash
$CE tpl <游戏目录> --name speed     # plan.model = frame / time / mixed
```

v20.1 及以前按帧计时（脚本里 `Graphics.frame_rate` 出现 224 次）→ 改帧率就快；
v21 起按秒计时（`System.uptime` 333 次）+ `vsync`/`syncToRefreshrate` 锁帧 →
改帧率**完全无效**，只能缩放 `System.uptime`。模板按 `plan.model` 自动选，不用你判断。

### 5. 验

```bash
$CE verify <游戏目录>   # 结构 + ruby -c + 脚本专有 warning（改帧率没用、直接 def update、puts）
$CE remove <游戏目录> --slug game_speed
```

游戏侧：能进标题、能读档 → 没崩（`NameError` 会直接黑屏）；行为不对看
`errorlog.txt` 和自己写的 `ce_script.log`。排查表在 `reference/scripts.md`。

**别把「效果」写成「脚本」，也别把「脚本」写成「效果」**：
特性/道具/招式逻辑永远走处理器（`hooks`），脚本放其它一切。


## 引擎世代速查

| family | 版本 | 特性 / 道具效果 | 招式效果类 | 数据 API | 计时 |
|---|---|---|---|---|---|
| 16 / 17 | 16~17.x | ❌ 无处理器，alias 覆盖 `PokeBattle_Battler#…` | `PokeBattle_Move_XXX` + `pbEffect(attacker, opponent, …)` | `PBAbilities::` / `PBItems::` | 按帧 |
| 18 / 19 | 18、19、19.1 | `BattleHandlers::XxxAbility.add` | `PokeBattle_Move_XXX` + `pbEffectGeneral(user)` | 18 用 `PBItems::`，19 用 `GameData::` | 按帧 |
| 20 / 21 | 20、20.1、21、21.1 | `Battle::AbilityEffects::X.add`<br>`Battle::ItemEffects::X.add` | `Battle::Move::<FunctionCode>` + `pbEffectGeneral(user)` | `GameData::` | 20.x 按帧<br>21.x 按秒 |

v18 起招式效果方法统一为 `pbEffectGeneral(user)` /
`pbEffectAgainstTarget(user, target)` / `pbAdditionalEffect(user, target)`。

计时那一列只影响**脚本**（变速）：20.1 脚本里 `Graphics.frame_rate` 出现 224 次、
`System.uptime` 0 次；21.1 反过来（`System.uptime` 333 次），且 `mkxp.json` 开了
`vsync` + `syncToRefreshrate` —— 所以 v21 改帧率不加速，得缩放时间。

## 常用工具

```bash
$CE tpl   <游戏>                                                          # 脚本模板 + 这个游戏适合哪个
$CE entry <游戏> [--want 战斗]                                            # 脚本能挂在哪（现读游戏）
$CE func  <游戏> --script Battle_Battler --name "abilityActive?" --official  # 源码 + 与官方基准比对
$CE state <游戏> --script Battle_AbilityEffects                            # 这脚本被作者改过几个函数
$CE class <游戏> --name StatUpMove                                         # 取某个招式效果类
$CE grep  <游戏> --pattern "pbShowAbilitySplash"                           # 全脚本搜索
```

- `func.status = changed` → 作者动过这个函数，patch/alias 前先读它真实源码。
- 想抄官方写法，`class` / `func` 取到的是**这个游戏对应版本**的代码，比抄网上别的版本靠谱。
- 写脚本前先 `grep --pattern "System.uptime|Graphics.frame_rate"` 摸清这个游戏的计时习惯。

## 文档

- `reference/api_matrix.md` —— 三世代 × 三种效果的注册表与参数表（实测）
- `reference/cookbook.md` —— 常见需求的可用代码（照抄改 ID 即可）
- `reference/scripts.md` —— 自定义脚本的方法论：判形态、找落点、四种骨架、排查表
- `reference/pitfalls.md` —— 踩过的坑，写代码前先扫一眼

## 目录

```
pokemon-custom-effect/
├── ce_cli.py      命令行（doctor / scan / hooks / func / class / grep /
│                  check / render / install / tpl / remove / list / verify）
├── ce_core.py     自包含核心：rxdata 读写、脚本枚举、版本识别、函数指纹、基准、PBS/.dat
├── ce_game.py     版本 → 世代；引擎改动比对；数据 ID；计时模型
├── ce_locate.py   读游戏里的注册表、参数签名、函数/类源码、计时 API
├── ce_emit.py     模板渲染 + 钩子推荐 + PBS 提示 + 脚本模板
├── ce_apply.py    落盘（rxdata / .rb / 两处都写）+ 备份 + 幂等 + 回读
├── ce_verify.py   结构校验（end 配对、括号、标记、注册表存在性、脚本专有 warning、可选 ruby -c）
├── ce_boot.py     环境引导（找主项目是可选的）
├── _vendor/       内置 rmarshal.py（Ruby Marshal 读写，纯标准库）
├── data/          baselines.json.gz（9 个版本的函数指纹基准）
├── templates/     .rb 模板（处理器 / 招式类 / 老引擎 alias / 方法补丁 /
│                  每帧常驻 / 热键 / 变速 / 任意脚本）
├── reference/     速查表
├── tools/         维护脚本（重新生成基准包）
└── tests/         自测
```
