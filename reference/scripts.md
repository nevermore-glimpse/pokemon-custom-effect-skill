# 自定义脚本（没有钩子、也不挂 ID 的活）

效果（特性 / 道具 / 招式）解决的是「某个 ID 的战斗逻辑」。
这一页解决的是另一种需求：**给整个游戏加功能** —— 变速、热键、常驻 UI、跳过演出、
随机遇敌开关、调试输出。

三条命令覆盖全部：

```bash
$CE tpl     <游戏>                                  # 模板清单 + 这个游戏适合哪个
$CE install <游戏> --kind script --template speed --slug game_speed --params "factor=2.5"
$CE install <游戏> --kind script --template hotkey --params "key=F6" --body press.rb
$CE install <游戏> --kind script --template misc --body code.rb
$CE remove  <游戏> --slug game_speed                # 撤掉（备份照旧）
```

| 模板 | 要正文 | 参数 | 干什么 |
|---|---|---|---|
| `speed` | 不要 | `factor` `hold_key` `toggle_key` | 按住加速 / 按一下锁存 |
| `hotkey` | 要 | `key` | 按一下某个键跑你的正文 |
| `misc` | 要 | — | 原样落一段 Ruby |

生成物和效果代码进同一个脚本（`[ce] custom effects`，插在 Main 之前），
一样按 `# >>> ce:<slug>` 分段、可单独 `remove`。

---

## 一、变速：为什么有两套写法（实测，不是猜的）

变速在所有引擎上都不是「一行代码」的事，因为**世代之间的计时方式整个换了**：

| 世代 | 计时方式 | 实测依据 | 变速怎么做 |
|---|---|---|---|
| v16 ~ v18 | 按帧（RGSS1 原生 40 帧） | 老引擎就是 40 帧/秒的帧计数 | `Graphics.frame_rate` 上调 |
| v19 ~ v20.1 | 按帧 | v20.1 脚本里 `Graphics.frame_rate` 出现 **224 次**、`System.uptime` **0 次**；`001_Technical/001_MKXP_Compatibility.rb` 第一行就是 `Graphics.frame_rate = 40` | 同上 |
| v21 / v21.1 | 按秒 | 脚本里 `System.uptime` 出现 **333 次**、`Graphics.frame_rate` 只有 **4 次**；`mkxp.json` 里 `vsync: true` + `syncToRefreshrate: true`（帧率锁死显示器刷新率） | 缩放 `System.uptime` |

`ce_cli` 自己读这个游戏的脚本来判断，不用你指定：

```bash
$CE tpl <游戏> --name speed
# plan.model = frame / time / mixed
# plan.note  = 「这个游戏按秒计时（System.uptime 出现 333 次…），改帧率无效 —— 改成缩放时间」
```

### 帧率法（v16 ~ v20.1）

```ruby
@base_rate ||= (Graphics.frame_rate rescue 40)
rate = (@base_rate * (want ? FACTOR : 1.0)).round
begin
  Graphics.frame_rate = rate
rescue StandardError
  # 这个引擎不让写帧率：别炸，靠时间缩放那条路
end
```

动画、`pbWait`、移动、演出全按帧算，帧率翻倍 = 整局翻倍。这是从 v16 用到 v20.1 的老办法
（社区里叫 turbo / 加速脚本，KleinStudio 那版就是按 `Input.pressex?` 切 `Graphics.frame_rate`）。

### 时间缩放（v21 起）

v21 的引擎重写过计时：**动画、等待、玩家移动全按秒**。证据：

- `Game_Player`：`System.uptime - @lastdirframe >= 0.075`（转向/走动节流）
- `Game_Character`：`@wait_start = System.uptime`、`System.uptime - @wait_start < @wait_count`
- `TilemapRenderer`：动画帧用 `(System.uptime - @timer_start) / @frame_duration`

所以把「交回去的秒数」乘上倍率，等于整局加速：

```ruby
module System
  class << self
    unless method_defined?(:__ce_orig_uptime)
      alias_method :__ce_orig_uptime, :uptime
    end

    def uptime
      PkmnCE::Speed.scale(__ce_orig_uptime)
    end
  end
end
```

`scale` 用「真实 delta × 当前倍率」累加虚拟时钟，切换倍率时**不断档**（不会跳、不会回退）：

```ruby
def scale(real)
  if @last_real.nil? || real < @last_real      # 首次 / 时钟回退（重启、换档）
    @last_real = real
    @virt = real
    return real
  end
  delta = real - @last_real
  @last_real = real
  @virt += delta * (active? ? FACTOR : 1.0)
  @virt
end
```

### 别踩的

- **v21 上写 `Graphics.frame_rate = 120` 是白费力气**：vsync + syncToRefreshrate 把帧率锁在
  显示器刷新率，而且动画根本不按帧计时。`verify` 会对这种代码直接给 warning。
- **倍率别超 4**。有些逻辑写成「每帧最多推进多少秒」，倍率太高会跳帧、抖动；
  2 ~ 3 是最舒服的区间。
- **BGM 不会跟着变快**（音高也不变），音画会不同步 —— 这是速度挂的通病，接受它。
- **游戏内「游戏时间」会虚高**：v21 的游玩时长是拿 uptime 差值累加的，3 倍速就是 3 倍时长。
- 默认键：按住 `SHIFT` 加速，`F5` 锁存/取消。`F8` 是截图、`F9` 是调试菜单，别抢。

---

## 二、热键

按键必须**在 `Input.update` 之后**判断 —— 那一步才刷新按键状态。写在 `Graphics.update`
之后会读到上一帧的状态，`trigger?` 可能连触发两帧（锁存类功能会「按一次等于没按」）。

```ruby
module Input
  class << self
    unless method_defined?(:__ce_orig_update)
      alias_method :__ce_orig_update, :update
    end

    def update(*args)
      ret = __ce_orig_update(*args)
      if trigger?(Input::F6)
        # 你的正文
      end
      ret
    end
  end
end
```

- `trigger?` = 这一帧刚按下（一次性动作），`press?` = 按住（持续动作）。
- 按键名只能是 RGSS 常量：`A B C X Y Z L R SHIFT CTRL ALT DOWN LEFT RIGHT UP F5~F12`。
  写 `Input::Q` 这种不存在的东西 = 启动时 `NameError`，游戏直接黑屏；工具会**拒绝**
  生成本游戏没用过的非标准键名。
- 别用 `Input.pressex?`（RMXP 有、mkxp 没有 → 一换运行时就是 `NoMethodError`）。

---

## 三、调试：游戏里看不到 `puts`

Windows 版连控制台都不开，`puts` / `p` 写了等于没写。要日志就落文件（落在游戏根目录）：

```ruby
module PkmnCE
  def self.log(text)
    File.open("ce_script.log", "a") { |f| f.puts("#{Time.now.strftime('%H:%M:%S')} #{text}") }
  rescue StandardError
    nil
  end
end

PkmnCE.log("speed factor=2.5 enabled")
```

`verify` 看到 `puts` / `p` 会给 warning（不挡写入，但基本等于白写）。

---

## 四、常驻逻辑挂在哪

| 想干的事 | 挂哪 |
|---|---|
| 每帧跑（UI、计时、条件检测） | `Input.update` 之后（`hotkey` 模板就是这个壳） |
| 每 N 秒 / 定时 | 自己累加 `System.uptime` 差值，别用帧数 |
| 启动时跑一次 | `misc` 模板正文（在 Main 之前，**别读存档 / 地图 / GameData**） |
| 战斗里的每回合、每招 | 那是效果，走 `hooks` + `--kind ability/item/move` |
| 存档 / 读档时 | `--kind patch`（`SaveData`、`Game.save` 之类），带 `--defer` |
| 改某个引擎方法 | `--kind patch`，别在脚本里直接 `def`（会顶掉原逻辑） |

---

## 五、插件：我们的脚本先跑

`[ce] custom effects` 排在插件**之前**，插件里同名 `def` 会把我们顶掉。
脚本模板默认不延迟（`Input.update` / `System.uptime` 很少有插件抢），
真被抢了就加 `--defer on`：

```bash
$CE install <游戏> --kind script --template speed --slug game_speed --defer on
```

生成的代码会被包进 `PkmnCE.after_plugins do ... end`，等 `PluginManager.runPlugins`
返回之后再挂。`--defer auto`（默认）只在插件确实定义了 `update` / `uptime` 时才延迟。

---

## 六、装完怎么验

```bash
$CE verify <游戏>          # 结构 + ruby -c（有 ruby 就跑）
$CE list   <游戏>          # 这一段的 slug / 行数
```

游戏侧检查：

1. 能进标题、能读档 —— 没黑屏说明脚本加载没炸（`NameError` 会直接崩在启动）。
2. 按住 `SHIFT` 有明显加速、松开恢复；`F5` 锁存后画面持续加速。
3. 有异常就看游戏根目录的 `errorlog.txt`，以及你自己写的 `ce_script.log`。

不生效时的排查顺序：

| 现象 | 先查 |
|---|---|
| 一点都不快 | `tpl --name speed` 的 `plan.model` 是不是 `time` 而代码用了帧率法 |
| 只有动画快、走路不快 | 时间缩放没生效（`System.uptime` 钩子被插件顶了 → `--defer on`） |
| 快得发抖 / 卡 | 倍率降到 2~3 |
| 启动直接崩 | 键名写错（`Input::Q` 这种）、或脚本写在 Main 之后 |
