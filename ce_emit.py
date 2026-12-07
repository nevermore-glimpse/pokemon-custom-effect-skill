# -*- coding: utf-8 -*-
"""
生成代码：把「需求 + 钩子 + 参数表」套进对应世代的模板。

三种效果 × 四代 API：

  特性  v18+  {{REGISTRY}}::{{HOOK}}.add(:ID, proc { |参数来自游戏自己| … })
        legacy class PokeBattle_Battler; alias 原方法; 加分支
  道具  v18+  同上（BattleHandlers / Battle::ItemEffects），
        背包那种走 ItemHandlers::UseOnPokemon
  招式  v20+  class Battle::Move::<FunctionCode> < Battle::Move
        v18/19 class PokeBattle_Move_<FunctionCode> < PokeBattle_Move
        legacy class PokeBattle_Move_<FunctionCode> + 五参数 pbEffect

★ 参数表**永远**从游戏里现读（ce_locate.handler_tables），模板只负责骨架：
  v19 的 SpeedCalcAbility 是 |ability,battler,mult|，
  v20 的 SpeedCalc 也是 |ability,battler,mult|，但 OnSwitchIn 是四参数 ——
  写死一个版本必错。
"""
import difflib
import io
import os
import re

import ce_boot

ce_boot.bootstrap()

import ce_game as G      # noqa: E402
import ce_locate as L    # noqa: E402

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "templates")

# 延迟安装器：插件脚本在普通脚本**之后**才 eval，要覆盖方法的补丁必须等它跑完。
# slug 固定，装一次就够，多个补丁共用。
PLUGIN_HOOK_SLUG = "ce_plugin_hook"
PLUGIN_HOOK_CODE = """# ---- ce_plugin_hook ----
# 延迟安装器：这个游戏有插件，插件脚本在普通脚本之后才 eval。
# 需要覆盖引擎方法时，用 PkmnCE.after_plugins { ... } 把补丁推迟到插件加载完再打。
module PkmnCE
  class << self
    def after_plugins(&blk)
      (@after_plugins ||= []) << blk
      if defined?(PluginManager) && PluginManager.respond_to?(:runPlugins)
        hook_plugin_manager
      else
        run_after_plugins
      end
    end

    def run_after_plugins
      list = @after_plugins || []
      @after_plugins = []
      list.each { |b| b.call }
    end

    def hook_plugin_manager
      return if @hooked
      @hooked = true
      PluginManager.module_eval do
        class << self
          alias_method :__ce_orig_runPlugins, :runPlugins
          def runPlugins(*args)
            ret = __ce_orig_runPlugins(*args)
            PkmnCE.run_after_plugins
            ret
          end
        end
      end
    end
  end
end"""


# 招式效果方法 → 参数表（官方基准签名，不是猜的）
MOVE_METHOD_ARGS = {
    "pbEffect": "attacker, opponent, hitnum = 0, alltargets = nil, showanimation = true",
    "pbAdditionalEffect": "user, target",
    "pbEffectAfterHit": "attacker, opponent, turneffects",
    "pbEffectGeneral": "user",
    "pbEffectAgainstTarget": "user, target",
    "pbEffectWhenDealingDamage": "user, target",
    "pbEffectAfterAllHits": "user, target",
}
# v16/v17 的 pbAdditionalEffect 是两参数
LEGACY_MOVE_METHOD_ARGS = {
    "pbEffect": "attacker, opponent, hitnum = 0, alltargets = nil, showanimation = true",
    "pbAdditionalEffect": "attacker, opponent",
    "pbEffectAfterHit": "attacker, opponent, turneffects",
}

# 「玩家说法 → 处理器名」的关键词表（顺序无关，命中越多越靠前）
HOOK_KEYWORDS = (
    (("登场", "上场", "换入", "出场"), ("OnSwitchIn", "pbAbilitiesOnSwitchIn")),
    (("下场", "换下", "离场"), ("OnSwitchOut",)),
    (("速度", "先手", "先制", "优先度", "优先"), ("SpeedCalc", "PriorityChange",
                                                "PriorityBracketChange")),
    (("增伤", "伤害提高", "威力提高", "加强伤害"), ("DamageCalcFromUser",
                                                   "DamageCalcUser")),
    (("减伤", "受伤减", "抵抗", "耐打"), ("DamageCalcFromTarget",)),
    (("命中", "命中率"), ("AccuracyCalcFromUser", "AccuracyCalcFromTarget")),
    (("暴击", "会心"), ("CriticalCalcFromUser", "CriticalCalcFromTarget")),
    (("免疫", "无效", "挡下"), ("MoveImmunity", "MoveBlocking",
                                "StatusImmunity", "MoveImmunityTarget")),
    (("被击中", "挨打", "受到攻击"), ("OnBeingHit", "TargetAbilityOnHit",
                                      "TargetItemOnHit")),
    (("攻击后", "打中后", "造成伤害"), ("OnDealingHit", "UserAbilityOnHit",
                                        "pbEffectsOnDealingDamage")),
    (("回合结束", "每回合"), ("EndOfRoundEffect", "EndOfRoundHealing",
                              "EndOfRoundWeather")),
    (("状态", "异常", "中毒", "麻痹", "睡眠", "灼伤", "冰冻"),
     ("OnStatusInflicted", "StatusImmunity", "StatusCure")),
    (("回复", "回血", "治疗"), ("EndOfRoundHealing", "OnHPDroppedBelowHalf",
                                "HPHealItem")),
    (("倒下", "濒死", "被打倒"), ("ChangeOnBattlerFainting", "OnBattlerFainting")),
    (("天气",), ("EndOfRoundWeather", "OnTerrainChange")),
    (("能力等级", "降能力", "升能力"), ("StatLossImmunity", "OnStatLoss",
                                        "OnStatGain")),
)

# v16 / v17 只能挂钩方法：给几个确认存在的锚点
LEGACY_ANCHORS = {
    "速度": ("PokeBattle_Battler", "pbSpeed"),
    "先制": ("PokeBattle_Battler", "pbSpeed"),
    "登场": ("PokeBattle_Battler", "pbAbilitiesOnSwitchIn"),
    "上场": ("PokeBattle_Battler", "pbAbilitiesOnSwitchIn"),
    "伤害": ("PokeBattle_Battler", "pbEffectsOnDealingDamage"),
    "攻击后": ("PokeBattle_Battler", "pbEffectsOnDealingDamage"),
}

# 招式 FunctionCode 建议值（避开官方 000-1FF 与描述式命名）
_DEFAULT_MOVE_CODE = {"legacy": "1F0", "v18": "1F0", "v19": "1F0"}

# ------------------------------------------------------------------
# 自定义脚本模板（不是「效果」——没有钩子，直接给游戏加功能）
# ------------------------------------------------------------------
# params 是默认值；`--params "factor=3,hold_key=CTRL"` 覆盖。
SCRIPT_TEMPLATES = {
    "loop": {
        "file": "script_loop.rb",
        "title": "每帧常驻逻辑",
        "desc": "每帧跑一段（挂在 Input.update 之后），带开关和日志 —— 大多数脚本需求都是这个形状",
        "when": "「一直都在起作用」的功能：检测、UI 刷新、自动行为、条件触发",
        "params": {},
        "body": True,
    },
    "hotkey": {
        "file": "script_hotkey.rb",
        "title": "热键触发",
        "desc": "按一下某个键就跑一段代码",
        "when": "玩家主动触发的功能：调试开关、一键存档、跳过演出、开菜单",
        "params": {"key": "F6"},
        "body": True,
    },
    "speed": {
        "file": "script_speed.rb",
        "title": "游戏变速",
        "desc": "按住 / 锁存加速（帧率法 + 时间缩放，按这个游戏的计时模型自动选）",
        "when": "变速范例：需要读引擎计时模型的复杂脚本，流程和其它脚本一样",
        "params": {"factor": "2.0", "hold_key": "SHIFT", "toggle_key": "F5"},
        "body": False,
    },
    "misc": {
        "file": "script_misc.rb",
        "title": "任意脚本",
        "desc": "原样落一段 Ruby（定义模块、alias 某个方法、初始化都行）",
        "when": "上面三个都不像时：自定义类、启动时跑一次、改别人的方法",
        "params": {},
        "body": True,
    },
}
SCRIPT_TEMPLATE_ORDER = ("loop", "hotkey", "speed", "misc")

# 按键名：Input:: 后面的常量。给错就是 NameError（游戏一启动就黑屏），必须挡在前面。
_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
# RGSS1 ~ mkxp 都认的按键常量，这些不用去游戏里找痕迹
_STD_KEYS = set(["A", "B", "C", "X", "Y", "Z", "L", "R", "SHIFT", "CTRL", "ALT",
                 "DOWN", "LEFT", "RIGHT", "UP",
                 "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12"])
_MAX_FACTOR = 8.0
_MIN_FACTOR = 0.1



def read_template(name):
    with io.open(os.path.join(TEMPLATE_DIR, name), "r", encoding="utf-8") as f:
        return f.read()


def _indent(text, n=4):
    pad = " " * n
    lines = str(text or "").strip("\n").split("\n")
    return "\n".join((pad + ln) if ln.strip() else ""
                     for ln in lines)


def _fill(tpl, mapping):
    out = tpl
    for k, v in mapping.items():
        out = out.replace("{{%s}}" % k, str(v))
    return out


# ------------------------------------------------------------------
# 钩子推荐
# ------------------------------------------------------------------
def guess_hook(game_dir, kind, want, family=None):
    """
    按中文需求推荐处理器 → [{"hook","args","qualified","score","note"}, ...]

    kind = ability / item / move
    ★ 招式没有处理器，返回的是「重写哪个方法」的候选。
    """
    fam = family or G.profile(game_dir)["family"]
    want = str(want or "")
    if kind == "move":
        methods = G.MOVE_METHODS.get(fam, ("pbEffect",))
        out = []
        for m in methods:
            score = 0
            if any(k in want for k in ("追加", "额外", "附加")) and "Additional" in m:
                score += 3
            if any(k in want for k in ("全体", "所有目标", "对目标")) and \
                    "AgainstTarget" in m:
                score += 2
            out.append({"hook": m, "score": score,
                        "args": (LEGACY_MOVE_METHOD_ARGS if fam in ("16", "17")
                                 else MOVE_METHOD_ARGS).get(m, "")})
        out.sort(key=lambda x: -x["score"])
        return out

    tables = L.handler_tables(game_dir, only=kind)
    handlers = (tables.get(kind) or {}).get("handlers") or {}
    prefix = (tables.get(kind) or {}).get("prefix") or ""

    cands = []
    for kw, hooks in HOOK_KEYWORDS:
        if not any(k in want for k in kw):
            continue
        for h in hooks:
            for name, info in handlers.items():
                core = name.replace("Ability", "").replace("Item", "")
                if h.lower() in core.lower() or core.lower() in h.lower():
                    cands.append({
                        "hook": name,
                        "args": info.get("args") or [],
                        "qualified": info.get("qualified") or prefix + name,
                        "sample": info.get("sample", ""),
                        "score": len(h) + 1,
                        "container": (tables.get(kind) or {}).get("container"),
                    })
    # 同分去重
    seen, out = set(), []
    for c in sorted(cands, key=lambda x: -x["score"]):
        if c["hook"] in seen:
            continue
        seen.add(c["hook"])
        out.append(c)

    if not out and fam in ("16", "17") and kind in ("ability", "item"):
        for kw, (cls, meth) in LEGACY_ANCHORS.items():
            if kw in want:
                out.append({"hook": meth, "args": "", "qualified": "",
                            "score": 1, "legacy_anchor": True, "class": cls,
                            "note": "v16/v17 没有处理器表，只能 alias 覆盖这个方法"})
                break
    return out


# ------------------------------------------------------------------
# 招式 FunctionCode
# ------------------------------------------------------------------
def move_class_name(family, code):
    """招式效果类名（v20 起命名空间是 Battle::Move）。"""
    code = str(code)
    if family in ("20", "21"):
        return ("Battle::Move::Effect" + code) if code[:1].isdigit() \
            else ("Battle::Move::" + code)
    return "PokeBattle_Move_" + code


def move_code_taken(game_dir, family, code):
    """这个 FunctionCode 是否已经被某个招式效果类占用。"""
    return bool(L.move_class(game_dir, str(code)))


def suggest_move_code(game_dir, family):
    """给一个没被占用的 FunctionCode。"""
    if family in ("20", "21"):
        base = "PokeCE"
        n = 0
        while True:
            code = base if n == 0 else "%s%d" % (base, n)
            if not move_code_taken(game_dir, family, code):
                return code
            n += 1
    n = 0x1F0
    while move_code_taken(game_dir, family, "%03X" % n):
        n += 1
    return "%03X" % n


# ------------------------------------------------------------------
# 渲染
# ------------------------------------------------------------------
def render(kind, family, hook, target_id, slug, body, desc="",
           args=None, code=None, parent=None, game_dir=None, defer=False,
           template=None, params=None):
    """
    返回成品 Ruby 片段（一段，带 ce:<slug> 标记）。

      kind     ability / item / move / patch / snippet / script
      family   16 / 17 / 18 / 19 / 20 / 21
      hook     ability、item：处理器名（OnSwitchIn / UseOnPokemon …）
               move：重写的方法名（pbEffectGeneral …）
      target_id  特性 / 道具 / 招式的 ID（带不带冒号都行）
      slug     这一段的唯一名字，重跑同 slug 会就地替换
      body     代码正文（不带缩进也行，统一缩进 4 格）
      args     参数名列表（现读的）；不给就按签名默认
      code     move 专用：FunctionCode
      parent   move 专用：父类
      template script 专用：speed / hotkey / misc
    """
    if kind == "script":
        return render_script(template or "misc", family, slug, body, desc=desc,
                             params=params, game_dir=game_dir,
                             defer=defer)["code"]
    fam = str(family)
    ident = str(target_id or "").strip()
    ident = ident if ident.startswith(":") else ":" + ident if ident else ""
    body_txt = _indent(body)
    desc = desc or slug

    if kind == "move":
        if not code and game_dir:
            code = suggest_move_code(game_dir, fam)
        code = str(code or suggest_move_code_default(fam))
        cls = move_class_name(fam, code)
        tpl_name = "move_class.rb"
        method = hook or (G.MOVE_METHODS.get(fam) or ("pbEffect",))[0]
        if fam in ("16", "17"):
            margs = LEGACY_MOVE_METHOD_ARGS.get(method, "")
        else:
            margs = MOVE_METHOD_ARGS.get(method, "user")
        parent = parent or ("Battle::Move" if fam in ("20", "21")
                            else "PokeBattle_Move")
        return _fill(read_template(tpl_name), {
            "SLUG": slug, "DESC": desc, "CLASS": cls, "PARENT": parent,
            "METHOD": method, "ARGS": margs, "BODY": body_txt, "CODE": code,
        })

    if kind == "snippet":
        # 原样落一段代码（模块定义、自检、调试打印都行）
        return _fill(read_template("snippet.rb"), {
            "SLUG": slug, "DESC": desc, "BODY": str(body or "").strip("\n"),
        })

    if kind == "patch":
        # 覆盖已有方法（alias 原方法后自己实现）。不需要 ID，也不需要钩子表。
        cls = parent or "Object"
        meth = hook or ""
        if not meth:
            raise ValueError("patch 需要 --hook 指定方法名（例如 abilityActive?）")
        alias_name = "__ce_orig_" + re.sub(r"[?!]$", "", meth)
        if defer:
            # 有插件的游戏：插件在我们之后加载，必须延迟到 runPlugins 之后
            return _fill(read_template("patch_deferred.rb"), {
                "SLUG": slug, "DESC": desc, "CLASS": cls, "METHOD": meth,
                "ALIAS": alias_name, "BODY": _indent(body, 6),
            })
        return _fill(read_template("patch_method.rb"), {
            "SLUG": slug, "DESC": desc, "CLASS": cls, "METHOD": meth,
            "ALIAS": alias_name, "BODY": body_txt,
        })

    if kind == "move":
        methods = G.MOVE_METHODS.get(str(family), ("pbEffect",))
        if hook and hook not in methods:
            raise ValueError(
                "v%s 的招式效果只有这几个方法可重写：%s（给的是 %r）"
                % (family, " / ".join(methods), hook))
    argl, qual = _resolve_hook(game_dir, kind, hook, args)
    if kind in ("ability", "item") and str(family) not in ("16", "17"):
        if game_dir and not qual:
            raise ValueError(
                "这个游戏里没有效果处理器 %r。%s" % (hook, _hook_hint(game_dir, kind, hook)))
        if not argl:
            raise ValueError(
                "处理器 %s 抄不到参数表（游戏里没人用过它），请用 --args 明确给出" % qual)

    if kind == "item" and str(hook).startswith(("Use", "Can", "Confirm")):
        return _fill(read_template("item_field.rb"), {
            "SLUG": slug, "DESC": desc, "HOOK": hook, "ID": ident,
            "ARGS": ", ".join(argl), "BODY": body_txt,
        })

    if kind == "ability" and fam in ("16", "17"):
        cls = (args or {}).get("class") if isinstance(args, dict) else None
        anchor = hook or "pbSpeed"
        return _fill(read_template("ability_legacy.rb"), {
            "SLUG": slug, "DESC": desc, "CLASS": cls or "PokeBattle_Battler",
            "ANCHOR": anchor, "ALIAS": "__ce_orig_%s" % anchor,
            "BODY": body_txt,
        })

    # v18+ 的处理器（特性 / 道具战斗效果）
    return _fill(read_template("handler.rb"), {
        "SLUG": slug, "DESC": desc, "QUAL": qual or hook, "ID": ident,
        "ARGS": ", ".join(argl or []), "BODY": body_txt,
    })


def _hook_hint(game_dir, kind, hook):
    """给个「你是不是想找」的候选，别让人对着空结果猜。"""
    tables = L.handler_tables(game_dir, only=kind)
    names = sorted(((tables.get(kind) or {}).get("handlers") or {}))
    near = difflib.get_close_matches(str(hook), names, n=4, cutoff=0.4) or names[:8]
    if not names:
        return "这个世代的 %s 没有处理器表（v16/v17 只能 alias 覆盖方法）" % kind
    return "候选：%s" % " / ".join(near)


def _resolve_hook(game_dir, kind, hook, args):
    """
    钩子名 → (参数名列表, 完整限定名)

    ★ 光给 `OnSwitchIn` 生成出来的代码是 `OnSwitchIn.add(...)` —— 根本不存在。
      必须补成 `Battle::AbilityEffects::OnSwitchIn` / `BattleHandlers::OnSwitchIn`。
    ★ 参数名也从游戏里现读，不猜。
    """
    hook = str(hook or "")
    if "::" in hook:
        short, qual = hook.split("::")[-1], hook
    else:
        short, qual = hook, ""
    argl = list(args) if args else []
    if not game_dir:
        return argl, qual
    tables = L.handler_tables(game_dir, only=kind)
    slot = tables.get(kind) or {}
    info = (slot.get("handlers") or {}).get(short)
    if info:
        if not qual:
            qual = info.get("qualified") or ((slot.get("prefix") or "") + short)
        if not argl:
            argl = info.get("args") or []
    return argl, qual


def suggest_move_code_default(family):
    return _DEFAULT_MOVE_CODE.get(str(family), "1F0")


# ------------------------------------------------------------------
# 自定义脚本（不是「效果」：没有钩子，直接给游戏加功能）
# ------------------------------------------------------------------
# 帧率法：v19~v20.1 全程按帧计时，改帧率 = 整局快。必须留在 begin/rescue 里 ——
# v21 起的引擎可能不让写（写了也不会快，vsync 锁在显示器刷新率）。
_RATE_APPLY = """# 帧率法：这个引擎按帧计时，帧率一改，整局都快（动画 / 等待 / 移动全按帧算）
@base_rate ||= (Graphics.frame_rate rescue 40)
rate = (@base_rate * (want ? FACTOR : 1.0)).round
rate = 1 if rate < 1
begin
  Graphics.frame_rate = rate
rescue StandardError
  # 这个引擎不让写帧率（v21 起常见）：别炸，靠时间缩放那条路
end"""

# 时间缩放：v21 起动画/等待/移动全读 System.uptime（秒）。把它乘上倍率，
# 等于把整局的「经过时间」放大 —— 这才是 v21 唯一有效又不断档的做法。
_SCALE_METHOD = """# System.uptime 是引擎的秒表（v21 起几乎所有动画 / 等待 / 移动都读它）。
# 把「真实经过的秒数」乘上倍率交回去 = 整局加速；切换倍率时不断档。
def scale(real)
  if @last_real.nil? || real < @last_real
    @last_real = real
    @virt = real
    return real
  end
  delta = real - @last_real
  @last_real = real
  @virt += delta * (active? ? FACTOR : 1.0)
  @virt
end"""

_SYSTEM_HOOK = """if defined?(System) && System.respond_to?(:uptime)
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
end"""


def script_params(name, raw):
    """
    模板默认值 + `--params "k=v,k=v"` → 参数字典。

    ★ 参数名写错直接报错（并列可用参数），别等到游戏里发现没生效。
    """
    spec = SCRIPT_TEMPLATES.get(str(name or ""))
    if not spec:
        raise ValueError("没有脚本模板 %r（可选：%s）"
                         % (name, " / ".join(SCRIPT_TEMPLATE_ORDER)))
    out = dict(spec["params"])
    for part in str(raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValueError("--params 要写成 k=v,k=v（现在 %r）" % part)
        k, v = part.split("=", 1)
        k = k.strip().lower()
        if k not in out:
            raise ValueError("模板 %s 没有参数 %s（可用：%s）"
                             % (name, k, ", ".join(sorted(out)) or "无"))
        out[k] = v.strip()
    return out


def _factor_of(raw):
    try:
        f = float(str(raw).strip())
    except (TypeError, ValueError):
        raise ValueError("factor 要给数字（现在 %r，例如 factor=2.5）" % raw)
    if f < _MIN_FACTOR or f > _MAX_FACTOR:
        raise ValueError("factor 只支持 %s ~ %s（现在 %s）"
                         % (_MIN_FACTOR, _MAX_FACTOR, f))
    return f


def _key_of(raw, field):
    k = str(raw or "").strip().upper()
    if not _KEY_RE.match(k):
        raise ValueError(
            "%s 要写 Input 的按键常量（SHIFT / CTRL / ALT / F5~F9 / A / B / C / X / Y / Z / L / R），"
            "现在 %r —— 写错会在游戏启动时 NameError 黑屏" % (field, raw))
    return k


def _fmt_factor(f):
    """2.0 → "2.0"，0.5 → "0.5"（Ruby 里必须是浮点，整数倍率乘出来会被截断）。"""
    s = ("%.2f" % float(f)).rstrip("0").rstrip(".")
    return s if "." in s else s + ".0"


def _key_used(game_dir, key):
    """这个游戏自己的脚本里有没有用过 Input::KEY（判断键名靠不靠谱）。"""
    if not game_dir:
        return None
    needle = "Input::" + key
    for _m, _k, _p, _n, text in L.game_scripts(game_dir):
        if needle in text:
            return True
    return False


def _ident_of(slug):
    """slug → 合法的 Ruby 标识符片段（game-speed → game_speed）。"""
    s = re.sub(r"[^0-9A-Za-z]+", "_", str(slug or "")).strip("_").lower()
    if not s:
        s = "script"
    return ("ce_" + s) if s[0].isdigit() else s


def _camel_of(ident):
    """game_speed → GameSpeed（模块名）。"""
    parts = [p for p in str(ident or "").split("_") if p]
    return "".join(p[:1].upper() + p[1:] for p in parts) or "Script"


def _check_key(game_dir, key, field):
    """
    键名不在 RGSS 标准表里、这个游戏又没用过 → 直接拒。

    ★ `Input::Q` 这种不存在于任何 RGSS 版本的常量，写在脚本里 =
      游戏启动 NameError 黑屏，比「不生效」严重得多，不能只提示。
    """
    if key in _STD_KEYS:
        return
    seen = _key_used(game_dir, key)
    keys = " / ".join(sorted(_STD_KEYS))
    if seen:
        return
    if seen is None:
        raise ValueError("%s=%s 不是 RGSS 标准键名，又没给游戏目录没法确认；"
                         "标准键：%s" % (field, key, keys))
    raise ValueError("%s=%s：这个游戏里从没出现过 Input::%s，RGSS 只认 %s；"
                     "写错会让游戏启动时 NameError" % (field, key, key, keys))


def speed_plan(game_dir, family, params=None):
    """
    变速脚本的最佳策略（按这个游戏的计时模型定，不猜）：

      frame  v19~v20.1：按帧计时 → 改 Graphics.frame_rate
      time   v21 起    ：按秒计时 + vsync 锁帧 → 缩放 System.uptime
      mixed  /unknown  ：两条路都挂，运行时自己兜底
    """
    t = G.timing(game_dir) if game_dir else {}
    model = (t or {}).get("model") or "unknown"
    if model == "unknown":
        use_rate = use_time = True
    else:
        use_rate = model in ("frame", "mixed")
        use_time = model in ("time", "mixed")
    if not use_rate and not use_time:
        use_rate = use_time = True
    notes = {
        "frame": "这个游戏按帧计时（脚本里 Graphics.frame_rate 出现 %d 次），"
                 "改帧率就能整局加速" % int(t.get("frame_rate_hits") or 0),
        "time": "这个游戏按秒计时（System.uptime 出现 %d 次，帧率锁在显示器刷新率），"
                "改帧率无效 —— 改成缩放时间" % int(t.get("uptime_hits") or 0),
        "mixed": "这个游戏两种计时都在用（uptime %d / frame_rate %d），帧率和时间一起调"
                 % (int(t.get("uptime_hits") or 0), int(t.get("frame_rate_hits") or 0)),
        "unknown": "认不出计时模型（脚本没解包或引擎被改过），帧率和时间两条路都挂上",
    }
    return {"model": model, "use_rate": use_rate, "use_time": use_time,
            "uptime_hits": int(t.get("uptime_hits") or 0),
            "frame_rate_hits": int(t.get("frame_rate_hits") or 0),
            "why": (t or {}).get("why", ""),
            "note": notes.get(model, notes["unknown"])}


def render_script(template, family, slug, body="", desc="", params=None,
                  game_dir=None, defer=False):
    """
    自定义脚本 → {"code","template","params","plan","warnings"}

      speed   变速：按住加速 / 锁存，按计时模型自动选帧率法或时间缩放
      hotkey  Input.update 之后判断按键，跑正文
      misc    原样落一段（等价于老 snippet，但有话说明白）
    """
    name = str(template or "misc").strip().lower()
    spec = SCRIPT_TEMPLATES.get(name)
    if not spec:
        raise ValueError("没有脚本模板 %r（可选：%s）"
                         % (template, " / ".join(SCRIPT_TEMPLATE_ORDER)))
    p = dict(spec["params"])
    if isinstance(params, str):
        p = script_params(name, params)
    elif params:
        for k, v in params.items():
            k = str(k).strip().lower()
            if k not in p:
                raise ValueError("模板 %s 没有参数 %s（可用：%s）"
                                 % (name, k, ", ".join(sorted(p)) or "无"))
            p[k] = str(v)
    desc = desc or spec["title"]
    plan, warns = {}, []

    if name == "speed":
        plan = speed_plan(game_dir, family, p)
        factor = _factor_of(p.get("factor"))
        hold = _key_of(p.get("hold_key"), "hold_key")
        toggle = _key_of(p.get("toggle_key"), "toggle_key")
        if factor > 4:
            warns.append("倍率 %s 偏高：有些逻辑按「每帧最多推进多少秒」写的，太高会跳帧/抖动，3~4 最稳"
                         % p.get("factor"))
        if factor < 1:
            warns.append("倍率 < 1 是慢放：帧率法会明显掉帧，时间缩放那条路才干净")
        for field, key in (("hold_key", hold), ("toggle_key", toggle)):
            _check_key(game_dir, key, field)
        apply_body = []
        if plan["use_rate"]:
            apply_body.append(_RATE_APPLY)
        if plan["use_time"]:
            apply_body.append("# 时间缩放不用在切换时做任何事：scale() 每帧按当时的倍率累计")
        code = _fill(read_template(spec["file"]), {
            "SLUG": slug, "DESC": desc, "PLAN_NOTE": plan["note"],
            "FACTOR": _fmt_factor(factor), "HOLD_KEY": hold, "TOGGLE_KEY": toggle,
            "APPLY_BODY": _indent("\n".join(apply_body), 8) if apply_body else "",
            "SCALE_BLOCK": ("\n" + _indent(_SCALE_METHOD, 6) + "\n")
            if plan["use_time"] else "",
            "SYSTEM_HOOK_BLOCK": ("\n" + _SYSTEM_HOOK) if plan["use_time"] else "",
        })
    elif name == "hotkey":
        key = _key_of(p.get("key"), "key")
        if not str(body or "").strip():
            raise ValueError("hotkey 模板要正文：按键时要干的事（--body 文件 / --inline 代码）")
        _check_key(game_dir, key, "key")
        plan = {"key": key}
        code = _fill(read_template(spec["file"]), {
            "SLUG": slug, "DESC": desc, "KEY": key, "BODY": _indent(body, 8),
        })
    elif name == "loop":
        if not str(body or "").strip():
            raise ValueError("loop 模板要正文：每帧要干的事（--body 文件 / --inline 代码）")
        ident = _ident_of(slug)
        mod = _camel_of(ident)
        plan = {"module": "PkmnCE::" + mod, "flag": "$ce_%s_on" % ident}
        code = _fill(read_template(spec["file"]), {
            "SLUG": slug, "DESC": desc, "MODULE": mod,
            "FLAG": "ce_%s_on" % ident, "BODY": _indent(body, 8),
        })
    else:                                    # misc
        if not str(body or "").strip():
            raise ValueError("misc 模板要正文（--body 文件 / --inline 代码）")
        plan = {"body_lines": str(body).strip("\n").count("\n") + 1}
        code = _fill(read_template(spec["file"]), {
            "SLUG": slug, "DESC": desc, "BODY": str(body).strip("\n"),
        })

    if defer:
        # 模板头两行是 `# ---- slug ----` / `# desc`，外壳里已经有了，去掉免得重复
        inner = "\n".join(str(code).split("\n")[2:]).lstrip("\n")
        code = _fill(read_template("script_deferred.rb"), {
            "SLUG": slug, "DESC": desc, "BODY": _indent(inner, 2),
        })
    return {"code": code, "template": name, "params": p,
            "plan": plan, "warnings": warns}



# ------------------------------------------------------------------
# 数据（PBS）提示
# ------------------------------------------------------------------
PBS_TEMPLATES = {
    # v20+ 章节式
    "section": {
        "ability": "[{id}]\nName = {name}\nDescription = {desc}\n",
        "item": "[{id}]\nName = {name}\nPocket = 1\nPrice = 0\n"
                "Description = {desc}\n",
        "move": "[{id}]\nName = {name}\nType = NORMAL\nCategory = Physical\n"
                "BaseDamage = 40\nAccuracy = 100\nTotalPP = 20\n"
                "Target = NearOther\nFunctionCode = {code}\n"
                "Flags = CanProtect\nDescription = {desc}\n",
    },
    # v16~v19 CSV 式（列顺序：编号,ID,名字,…）
    "csv": {
        "ability": None,   # CSV 的列数按版本变，不自动生成，只提示手填
        "item": None,
        "move": None,
    },
}


def pbs_hint(game_dir, kind, target_id, code=None, name=None, desc=None):
    """
    这个 ID 在游戏数据里存不存在 → dict

      {"exists": True/False/None, "source": "PBS/abilities.txt", "hint": "…"}
      exists=None 表示查不出来（既没 PBS 也没 .dat）。
    """
    ids, source = G.data_ids(game_dir, kind)
    tid = str(target_id or "").lstrip(":").upper()
    info = {"id": tid, "kind": kind, "source": source, "hint": ""}
    if ids is None:
        info["exists"] = None
        info["hint"] = ("找不到 PBS 也没有 Data/%s.dat —— 这个 ID 是否合法无法确认，"
                        "代码先挂着，游戏里若报「Undefined …」就是数据没建" % kind)
        return info
    info["exists"] = tid in ids
    if info["exists"]:
        return info
    style = (G.pbs_info(game_dir).get("style") or "section")
    tpl = (PBS_TEMPLATES.get(style) or {}).get(kind)
    if not tpl:
        info["hint"] = ("PBS/%s 里没有 %s —— 需要先加一条数据（CSV 格式，"
                        "按同文件已有行的列数补），否则效果代码永远不会触发"
                        % (G.PBS_FILES.get(kind, kind), tid))
        return info
    row = tpl.format(id=tid, name=name or tid.title(),
                     desc=desc or "Custom %s" % kind, code=code or "")
    info["hint"] = ("PBS/%s 里没有 %s，把下面这段追加进去，再用游戏的"
                    "「编译数据」重编译一次：\n%s"
                    % (G.PBS_FILES.get(kind, kind), tid, row))
    info["pbs_row"] = row
    return info
