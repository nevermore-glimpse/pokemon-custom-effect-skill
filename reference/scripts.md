# 自定义脚本：从一句需求到能跑的代码

效果（特性 / 道具 / 招式）解决「挂在某个 ID 上的战斗逻辑」。
**自定义脚本解决其它一切**：任意功能都算 —— 变速、热键、自动回血、跳过演出、
遇敌开关、HUD、自动存档、把数据写进存档、改某个引擎方法的判定……

工具给的不是「一堆模板让你套」，是**一条流程**：
**说清什么时候发生什么 → 在这个游戏里找到那个位置 → 选对形态写最小代码 → 校验 → 进游戏验**。

---

## 一、先分清是哪一类（这决定代码长什么样）

| 需求的形状 | 例子 | 挂在哪 | 形态 |
|---|---|---|---|
| 一直在起作用 | 自动回血、秒表 HUD、检测某状态就做点事 | 每帧入口（`Input.update` / `Graphics.update`） | `--template loop` |
| 玩家按键触发 | 一键存档、调试开关、跳过演出、开菜单 | `Input.update` 之后判键 | `--template hotkey` |
| 某件事发生时插一段 | 开战前改配置、进图时初始化、存档前写数据 | 那个方法本身 | `--kind patch`（alias 后调原方法） |
| 启动时跑一次 | 读配置、注册全局开关、定义新类 | 脚本加载时（Main 之前） | `--template misc` |
| 需要「新东西」 | 新的窗口类、新的数据结构 | 自己定义类/模块 | `--template misc` |
| 战斗内某 ID 的逻辑 | 特性、道具、招式效果 | **那不是脚本**，是效果 | `hooks` + `--kind ability/item/move` |

判据很简单：**「什么时候发生」有现成的方法吗？**
有 → patch 它；没有、但需要「一直」或「按键」→ loop / hotkey；什么都没有 → misc 自己造。

---

## 二、五步流程

### ① 把需求翻译成「什么时机 + 什么条件 + 做什么」

「队伍受伤自动回血」→ 每帧检查队伍里有没有 `0 < hp < totalhp` 的怪，有就回 1 点。
「遇敌率减半」→ 遇敌判定时把概率乘 0.5。
说不清时机的需求，先拆时机，别急着写代码。

### ② 在这个游戏里找落点（别背方法名）

```bash
$CE entry <游戏>                 # 每帧 / 输入 / 战斗 / 遇敌 / 换图 / 存档 / HP / 对话框
$CE entry <游戏> --want 战斗     # 按关键词筛
```

输出是**这个游戏真实的脚本名 + 行号**：

```json
{"key": "transfer", "label": "换地图", "script": "Scene_Map", "line": 72,
 "text": "def transfer_player(cancel_swimming = true)",
 "advice": "地图切换入口。进图时初始化自己的数据挂这里"}
```

找不到的会列进 `missing`（说明这一代改了名或拆过类），那就换关键词：

```bash
$CE grep <游戏> --pattern "def .*transfer"
$CE grep <游戏> --pattern "pbGenerateWildPokemon|wild_battle"
$CE func <游戏> --script Scene_Map --name transfer_player   # 看真实源码再动手
```

★ 同一件事在不同世代名字不一样，**以 entry / grep 的结果为准**。例：
换地图在 v21.1 是 `Scene_Map#transfer_player`（`003_Game processing/002_Scene_Map.rb:72`），
旧版常见 `pbTransferPlayer`；存档在 v21.1 是 `StartGame` 里的 `def self.save(...)`。

### ③ 选形态

- **能改一个已有方法就够** → `--kind patch`（alias 原方法 → 先调它 → 再插自己的逻辑）。
  有插件的游戏默认 `--defer auto`，会推迟到插件加载之后。
- **需要「一直」或「按键」** → loop / hotkey 模板，它已经帮你把 `Input.update` 挂好、
  加了 `unless method_defined?` 守卫。
- **啥都没有** → misc，自己定义模块/类；注意它跑在 `Game.initialize` 之前。

### ④ 写最小代码

四条硬规矩（`verify` 会查前三条）：

1. **不改原逻辑**：patch 里用 `ret = __ce_orig_xxx(*args)` 拿原结果，再基于它返回。
2. **有守卫**：alias 用 `unless method_defined?(:__ce_orig_xxx)`；
   patch 一个会被自己间接调用的方法（如 `abilityActive?`）时加全局守卫防递归。
3. **能关掉**：loop 模板给你 `$ce_<slug>_on`；自己写的也用 `$ce_` 前缀的全局变量，
   别污染 `$game_*`。
4. **对玩家显示的文字 `_INTL("…")`**。

### ⑤ 校验 + 进游戏验

```bash
$CE install <游戏> --kind script --template loop --slug my_thing --body body.rb
$CE verify  <游戏>          # 结构 + ruby -c + 脚本专有 warning
$CE list    <游戏>          # 确认这一段在
```

游戏侧：能进标题 / 能读档 = 脚本没炸（`NameError` 会直接黑屏）；
行为不对就看 `errorlog.txt` 和 `ce_script.log`。不生效的排查表在最后一节。

---

## 三、四种骨架（模板只是骨架，正文是你的逻辑）

### A. 每帧常驻（`--template loop`）—— 大多数需求是这个形状

```bash
$CE install <游戏> --kind script --template loop --slug auto_heal \
    --desc "队伍有怪受伤时回血" --inline 'return if !$player || !$player.party
hurt = $player.party.find { |p| p.hp > 0 && p.hp < p.totalhp }
return if !hurt
hurt.pbRecoverHP(1)'
```

生成的外壳（节选）：

```ruby
module PkmnCE
  module AutoHeal
    class << self
      def enabled?
        $ce_auto_heal_on != false        # 想关掉：$ce_auto_heal_on = false
      end

      def log(text)                      # 落 ce_script.log；游戏里没有 stdout
        File.open("ce_script.log", "a") do |f|
          f.puts("#{Time.now.strftime('%Y-%m-%d %H:%M:%S')} [auto_heal] #{text}")
        end
      rescue StandardError
        nil
      end

      def update
        return if !enabled?
        # ↑ 你的正文，每帧跑一次
      end
    end
  end
end

module Input
  class << self
    unless method_defined?(:__ce_orig_update)
      alias_method :__ce_orig_update, :update
    end

    def update(*args)
      ret = __ce_orig_update(*args)
      PkmnCE::AutoHeal.update
      ret
    end
  end
end
```

要点：每帧都跑，**只做判断 + 改状态**；要节流就自己计数（`@tick % 40`），
或者比 `System.uptime` 的差值；重活（读文件、遍历大会话）别放进来。

### B. 热键（`--template hotkey`）

```bash
$CE install <游戏> --kind script --template hotkey --slug quick_save \
    --params "key=F6" --inline 'SaveData.save if $player'
```

按键**必须**在 `Input.update` 之后判断（这一步才刷新状态），否则 `trigger?`
可能连触发两帧，锁存类功能表现为「按了没反应」。
`trigger?` = 刚按下；`press?` = 按住。按键名只能是 RGSS 常量
（`A B C X Y Z L R SHIFT CTRL ALT DOWN LEFT RIGHT UP F5~F12`），
写 `Input::Q` 会在启动时 `NameError`；工具会拒绝游戏里没用过的非标准键名。

### C. 改已有方法（`--kind patch`）—— 「某件事发生时插一段」

```bash
$CE install <游戏> --kind patch --parent Scene_Map --hook "transfer_player" \
    --slug init_on_map --body patch.rb
```

```ruby
ret = __ce_orig_transfer_player(*args)      # 先让原逻辑跑
$ce_map_visited ||= {}
$ce_map_visited[$game_map.map_id] = true    # 再补自己的事
ret
```

- 参数个数不固定 → 用 `*args` 收，原样传回去。
- 有插件时用 `--defer`（auto 已处理）：插件在本脚本之后加载，同名 `def` 会顶掉你。
- 只想改返回值（伤害、速度、概率）就别 patch，走效果钩子，那里有现成的 `mult`。

### D. 启动时一次 / 自己造东西（`--template misc`）

```ruby
module PkmnCE
  def self.config
    @config ||= { "fast_text" => true }
  end
end
```

这段在 `Game.initialize` 之前跑：可以定义类、模块、全局开关；
**不能**读存档、地图、`GameData`（数据还没加载，会 `Unknown ID`）。

---

## 四、按需求挑落点（entry 能查到的东西，各自的用法）

| 想做的事 | 挂哪（以 entry 结果为准） | 注意 |
|---|---|---|
| 一直在跑的逻辑 | loop / `Input.update` | 每帧都跑，别放重活 |
| 按键触发 | hotkey / `Input.update` | 只在 `Input.update` 之后判键 |
| 开战前 / 战斗开始时 | `pbStartBattle` / `start_core` | 战斗对象还没建好时别碰 battler |
| 遇敌率、条件遇敌 | `pbGenerateWildPokemon` / `pbWildBattle` | 返回 `nil` = 不遇敌 |
| 进图初始化 | `transfer_player` / `pbTransferPlayer` / `Game_Map#setup` | 老版新名不同，先 entry |
| 存档前后 | `Game.save` / `StartGame#save` | 想存自定义数据就塞进存档哈希 |
| 掉血 / 回血全局处理 | `pbChangeHP` / `pbRecoverHP` | 比逐个招式钩省事 |
| 弹一句话 | `pbMessage` | 演出类脚本必用 |
| 逐帧时间 | `System.uptime`（v21+）/ `Graphics.frame_count`（v20-） | 别用帧数当秒 |

---

## 五、案例：变速（为什么它比一般脚本麻烦）

变速是「每帧 + 要懂引擎计时」的特例，正好演示**为什么要现读引擎而不是背写法**。

| 世代 | 实测 | 变速怎么做 |
|---|---|---|
| v16 ~ v18 | RGSS1 原生按帧 | `Graphics.frame_rate` 上调 |
| v19 ~ v20.1 | 脚本里 `Graphics.frame_rate` 出现 **224~237 次**、`System.uptime` **0 次**（v20.1 自己就写 `Graphics.frame_rate = 40`） | 同上 |
| v21 / v21.1 | `System.uptime` **333 次**、`Graphics.frame_rate` 只剩 4 次；`mkxp.json` 开着 `vsync` + `syncToRefreshrate` | **改帧率无效**，缩放 `System.uptime` |

`ce_cli` 自己数这些出现次数得出 `plan.model`：

```bash
$CE tpl <游戏> --name speed
# plan.model = frame / time / mixed    ← 这就是该用哪套写法的唯一依据
```

时间缩放的核心（`--template speed` 生成的就是这段）：

```ruby
module System
  class << self
    unless method_defined?(:__ce_orig_uptime)
      alias_method :__ce_orig_uptime, :uptime
    end

    def uptime                          # 交回去的是「虚拟时钟」
      PkmnCE::Speed.scale(__ce_orig_uptime)
    end
  end
end
```

```ruby
def scale(real)
  if @last_real.nil? || real < @last_real      # 首次 / 时钟回退
    @last_real = real
    @virt = real
    return real
  end
  delta = real - @last_real
  @last_real = real
  @virt += delta * (active? ? FACTOR : 1.0)     # 累加，不是 real * FACTOR
  @virt
end
```

为什么必须累加：直接 `real * FACTOR` 会在切倍率那一瞬间跳一大截，
引擎里存着的 `@wait_start`、`@lastdirframe` 全是旧基准 → 画面抽一下。

其它注意：v21 上写 `Graphics.frame_rate = 120` 白费力气（`verify` 会 warning）；
倍率别超 4（有逻辑按「每帧最多推进多少秒」写，会抖）；BGM 不跟着快；
游戏内「游戏时间」统计会虚高。

**换任何别的脚本需求，流程一模一样**：先 `entry` 找落点，再按形态写，
最后 `verify`。区别只是变速这一步多了一个「读计时模型」的判断。

---

## 六、调试与排查

游戏里没有可见的 stdout（Windows 版连控制台都不开），日志写文件：

```ruby
PkmnCE::AutoHeal.log("hp changed: #{hurt.name}")     # loop 模板自带
File.open("ce_script.log", "a") { |f| f.puts "…" }   # 手写也行
```

| 现象 | 先查 |
|---|---|
| 启动黑屏 / 报 `NameError` | 键名写错、常量不存在、脚本写在 Main 之后 |
| 代码跑了但没效果 | 落点错了（`entry` 给的真的是那个方法吗）、条件永远不成立、`enabled?` 被关 |
| 改的方法没生效 | 被插件顶掉 → `--defer on` 重装；或作者改过签名 → `func` 看真实源码 |
| 只在一部分场景生效 | 挂的入口只覆盖那个场景（战斗内 vs 地图上），换 `entry` 里的另一个落点 |
| 时快时慢 / 抖动 | 每帧逻辑里有重活，或者拿帧数当秒用了 |
| `patch` 后功能诡异 | 没调原方法、或者递归了自己（加守卫） |

---

## 七、和「效果」的分界（别混）

| | 效果 | 脚本 |
|---|---|---|
| 触发者 | 某个 ID 被用到（特性/道具/招式） | 时机（每帧、按键、某方法） |
| 数据要求 | ID 必须存在于 PBS/.dat | 不需要 |
| 写法 | 处理器注册 / 招式效果类 | loop / hotkey / patch / misc |
| 命令 | `hooks` → `--kind ability/item/move` | `entry`/`tpl` → `--kind script` |

「让某个特性的伤害 +20%」是效果；「全局伤害 +20%」是脚本（用不了处理器，
得 patch 伤害计算的公共入口 —— `entry` 里能找到它）。
