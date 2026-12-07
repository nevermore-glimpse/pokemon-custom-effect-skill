# -*- coding: utf-8 -*-
"""
在游戏脚本里定位「效果该挂在哪」。

三件事：
  1. scripts() / script_text()  —— 读脚本（解包 .rb 与 Scripts.rxdata 两处都收）
  2. handler_tables()           —— 从游戏**自己的**脚本里读出效果注册表
                                   （BattleHandlers / Battle::AbilityEffects /
                                     Battle::ItemEffects / ItemHandlers）
  3. func() / move_class()      —— 取某个函数 / 某个招式效果类的源码

★ 为什么不写死一张「版本 → 钩子名」的表：
  同人游戏经常自己往 Battle::AbilityEffects 里加处理器（`OnXxx = AbilityHandlerHash.new`），
  也会改名。从游戏脚本里现读，拿到的就是**这个游戏真有**的钩子。
★ 参数表也现读：拿同一个处理器里已有的 `.add(:XXX, proc { |a,b,c|` 抄参数名。
  不同版本的参数个数**确实不一样**（v19 登场三个参数、v20 四个），猜必错。
"""
import os
import re

import ce_boot

ce_boot.bootstrap()

import ce_core as C      # noqa: E402

_CACHE = {}


def scripts(game_dir, both=True):
    """
    游戏脚本 → [(mode, key, path, name, text), ...]

    ★ both=True 默认：解包 .rb 与 Scripts.rxdata 同时收 —— 改脚本要两处都改。
      只做「找东西」时可以传 False。
    """
    key = (os.path.abspath(str(game_dir)), bool(both))
    if key not in _CACHE:
        _CACHE[key] = list(C.iter_named_scripts(game_dir, both=both))
    return _CACHE[key]


def game_scripts(game_dir):
    """
    游戏**自己**的脚本（排除我们生成的 ce 脚本）。

    ★ 自检类判断（计时模型、键名用没用过）不能把我们自己写进去的东西算进去 ——
      否则装过一次错误脚本之后，「这个游戏用过 Input::Q」就成立了，越查越错。
    """
    return [s for s in scripts(game_dir, both=False)
            if "ce_custom_effects" not in str(s[3]).lower()
            and "[ce]" not in str(s[3]).lower()]


def clear_cache():
    _CACHE.clear()
    C.clear_cache()


def text_by_name(game_dir):
    """{脚本名: [(mode, key, path, text), ...]}（同名脚本可能不止一份）。"""
    out = {}
    for mode, key, path, name, text in scripts(game_dir):
        out.setdefault(name, []).append((mode, key, path, text))
    return out


def script_text(game_dir, name):
    """按脚本名取源码（多份就全都接起来），找不到返回 ""。"""
    got = text_by_name(game_dir).get(name) or []
    return "\n".join(t for _m, _k, _p, t in got)


# ------------------------------------------------------------------
# 效果注册表
# ------------------------------------------------------------------
# `OnSwitchIn = AbilityHandlerHash.new` 这类声明；ItemHandlers 里是裸 HandlerHash
_HASH_DECL_RE = re.compile(
    r"^[ \t]*([A-Za-z_]\w*)[ \t]*=[ \t]*(\w*HandlerHash)\.new\b", re.M)

# 注册表的「容器」→ (限定前缀, 种类)
_CONTAINERS = (
    ("Battle::AbilityEffects", "Battle::AbilityEffects::", "ability"),
    ("Battle::ItemEffects", "Battle::ItemEffects::", "item"),
    ("BattleHandlers", "BattleHandlers::", None),   # 两种混在一起，按 Hash 类型分
    ("ItemHandlers", "ItemHandlers::", "item"),
)

_RE_MOVE_CLASS = re.compile(
    r"^class[ \t]+(Battle::Move::(\w+)|PokeBattle_Move_(\w+))"
    r"(?:[ \t]*<[ \t]*([\w:]+))?", re.M)

# 招式效果「该重写哪个方法」的候选（v18 起统一成这三个 + 几个衍生）
MOVE_EFFECT_METHODS = ("pbEffectGeneral", "pbEffectAgainstTarget",
                       "pbAdditionalEffect", "pbEffectWhenDealingDamage",
                       "pbEffectAfterAllHits")
# v16 / v17 只有一个大 pbEffect
LEGACY_MOVE_EFFECT_METHODS = ("pbEffect", "pbAdditionalEffect", "pbEffectAfterHit")


def _module_block(text, container):
    """从整份脚本里抠出 `module Xxx` 的块（找不到返回 ""）。"""
    pat = re.compile(r"^(?:module|class)[ \t]+" + re.escape(container) + r"\b", re.M)
    m = pat.search(text)
    return _block_from(text, m.start()) if m else ""


def _block_from(text, pos):
    """从 pos 所在的 module/class 行起，按缩进配对到它的 end。"""
    all_lines = text.split("\n")
    start = text[:pos].count("\n")
    indent = len(all_lines[start]) - len(all_lines[start].lstrip())
    depth = 0
    for j in range(start + 1, len(all_lines)):
        s = all_lines[j].strip()
        if not s or s.startswith("#"):
            continue
        ind = len(all_lines[j]) - len(all_lines[j].lstrip())
        if C.OPEN_RE.match(s) or C.DO_RE.search(s.rstrip()):
            if ind >= indent or C.DO_RE.search(s.rstrip()):
                depth += 1
        elif re.match(r"^end\b", s):
            if depth == 0 and ind <= indent:
                return "\n".join(all_lines[start:j + 1])
            depth -= 1
    return "\n".join(all_lines[start:])


def _kind_of_hash(hash_class, default):
    if hash_class == "AbilityHandlerHash":
        return "ability"
    if hash_class == "ItemHandlerHash":
        return "item"
    if hash_class == "MoveHandlerHash":
        return "move"
    return default


# 一次扫完所有 `.add( / .addIf( / .copy(`，建「限定名 → 参数表」索引
#   `BattleHandlers::SpeedCalcAbility.add(:CHLOROPHYLL,\n  proc { |ability,battler,mult|`
#   ★ 声明和注册**经常不在同一个脚本里**（v19 的 SpeedCalcAbility 声明在
#     BattleHandlers、注册在 BattleHandlers_Abilities），所以必须先拼全文再扫。
_ADD_RE = re.compile(
    r"([A-Za-z_][\w:]*(?:::\w+)+)\.(addIf|add|copy)\(\s*:?(\w+)?")


def _add_index(game_dir):
    """{限定名: {"args": [...], "sample": str, "how": str}}（带缓存）。"""
    ck = ("adds", os.path.abspath(str(game_dir)))
    if ck in _CACHE:
        return _CACHE[ck]
    blob = "\n".join(t for _m, _k, _p, _n, t in scripts(game_dir))
    idx = {}
    for m in _ADD_RE.finditer(blob):
        qual, how, sample = m.group(1), m.group(2), m.group(3) or ""
        old = idx.get(qual)
        # ★ addIf/copy 的第一个 proc 常常是「过滤器」（`|item|`），
        #   拿它当注册参数会少一半参数 —— 有普通 add 就一定要用 add 的。
        if old and (old["how"] == "add" or how != "add"):
            continue
        tail = blob[m.end():m.end() + 400]
        am = re.search(r"proc\s*(?:\(\s*)?\{?\s*\|([^|]*)\|", tail)
        args = [x.strip() for x in am.group(1).split(",") if x.strip()] if am else []
        idx[qual] = {"args": args, "sample": sample, "how": how}
    _CACHE[ck] = idx
    return idx


def handler_tables(game_dir, only=None):
    """
    读出这个游戏**实际存在**的效果注册表。

    返回 {kind: {container, prefix, script, handlers: {名字: {...}}}}

      kind      = "ability" / "item" / "move"
      handlers[名字] = {"args": [...], "sample": 已有条目, "qualified": 限定名}

    ★ 同一 kind 可能在多个容器里都有（v20 战斗效果在 Battle::ItemEffects，
      背包道具在 ItemHandlers），handlers 是**合并**的，各自的 qualified 不同。
    """
    out = {}
    adds = _add_index(game_dir)
    for mode, key, path, name, text in scripts(game_dir):
        for container, prefix, forced in _CONTAINERS:
            if container not in text:
                continue
            if not re.search(r"^(?:module|class)[ \t]+"
                             + re.escape(container) + r"\b", text, re.M):
                continue
            block = _module_block(text, container)
            if not block:
                continue
            for hm in _HASH_DECL_RE.finditer(block):
                hname, hclass = hm.group(1), hm.group(2)
                kind = forced or _kind_of_hash(hclass, None)
                if not kind or (only and kind != only):
                    continue
                slot = out.setdefault(kind, {
                    "container": container, "prefix": prefix,
                    "script": name, "handlers": {}})
                if hname in slot["handlers"]:
                    continue
                qual = prefix + hname
                info = adds.get(qual) or {}
                slot["handlers"][hname] = {
                    "args": info.get("args") or [],
                    "sample": info.get("sample", ""),
                    "how": info.get("how", ""),
                    "hash": hclass,
                    "qualified": qual,
                    "container": container,
                    "script": name,
                }
    return out


def move_containers(game_dir):
    """招式效果类所在命名空间 → {container, script, count, samples}。"""
    out = {}
    for mode, key, path, name, text in scripts(game_dir):
        for m in _RE_MOVE_CLASS.finditer(text):
            full = m.group(1)
            if full.startswith("Battle::Move::"):
                container, stem = "Battle::Move", m.group(2)
            else:
                container, stem = "PokeBattle_Move", m.group(3)
            if not stem:
                continue
            slot = out.setdefault(container, {
                "container": container, "script": name, "count": 0,
                "samples": [], "parents": []})
            slot["count"] += 1
            if len(slot["samples"]) < 8:
                slot["samples"].append(stem)
            if m.group(4) and len(slot["parents"]) < 8:
                slot["parents"].append(m.group(4))
    return out


# ------------------------------------------------------------------
# 取源码
# ------------------------------------------------------------------
def func(game_dir, script, fname):
    """取游戏里某个函数 → {"mode","key","path","name","source","line"}；找不到 None。"""
    for mode, key, path, name, text in scripts(game_dir):
        if name != script:
            continue
        src = C.extract_func(text, fname)
        if not src:
            continue
        at = text.find(src)
        return {"mode": mode, "key": key, "path": path, "name": name,
                "source": src, "line": text[:at].count("\n") + 1 if at >= 0 else 0}
    return None


def extract_class(text, class_name):
    """抠出 `class <class_name>` 整块（含嵌套 end）；找不到返回 ""。"""
    pat = re.compile(r"^([ \t]*)(?:class|module)[ \t]+"
                     + re.escape(class_name) + r"\b", re.M)
    m = pat.search(text)
    return _block_from(text, m.start()) if m else ""


def move_class(game_dir, name):
    """找招式效果类（`Battle::Move::Xxx` / `PokeBattle_Move_Xxx`）→ 源码块。"""
    want = ("Battle::Move::" + name, "PokeBattle_Move_" + name, name)
    for mode, key, path, sname, text in scripts(game_dir):
        for w in want:
            src = extract_class(text, w)
            if src:
                return {"script": sname, "mode": mode, "path": path,
                        "class": w, "source": src}
    return None


def grep(game_dir, pattern, limit=60, flags=0):
    """在游戏脚本里搜正则 → [{"script","line","text","mode"}, ...]"""
    rx = re.compile(pattern, flags)
    out = []
    for mode, key, path, name, text in scripts(game_dir):
        for i, line in enumerate(text.split("\n"), 1):
            if rx.search(line):
                out.append({"script": name, "line": i, "mode": mode,
                            "text": line.strip()[:300]})
                if len(out) >= limit:
                    return out
    return out


def timing(game_dir):
    """
    这个游戏按什么计时 → {"model","uptime_hits","frame_rate_hits","why"}

    ★ 决定「变速脚本」怎么写，不是猜的：
      v19 ~ v20.1 —— 全程按帧计时，脚本里 `Graphics.frame_rate` 出现 200+ 次
                     （v20.1 自己就 `Graphics.frame_rate = 40`），改帧率 = 整局快。
      v21 起      —— 改成按秒计时，`System.uptime` 出现 300+ 次、帧率只剩个位数；
                     mkxp.json 里 `vsync`/`syncToRefreshrate` 打开，帧率锁在显示器刷新率，
                     改帧率**一点用都没有**，只能缩放时间（见 reference/scripts.md）。
    """
    up = fr = 0
    for _mode, _key, _path, _name, text in game_scripts(game_dir):
        up += text.count("System.uptime")
        fr += text.count("Graphics.frame_rate")
    if up >= 20 and up > fr * 3:
        model, why = "time", "脚本里 System.uptime 出现 %d 次、Graphics.frame_rate 只有 %d 次" % (up, fr)
    elif fr >= 10 and up * 5 < fr:
        model, why = "frame", "脚本里 Graphics.frame_rate 出现 %d 次、System.uptime 一次没有" % fr
    elif up or fr:
        model, why = "mixed", "两种计时都在用（uptime %d / frame_rate %d）" % (up, fr)
    else:
        model, why = "unknown", "脚本里读不到计时调用（可能没解包，或引擎被改过）"
    return {"model": model, "uptime_hits": up, "frame_rate_hits": fr, "why": why}


# ------------------------------------------------------------------
# 脚本落点（用户想「给游戏加个功能」时，先在这个游戏里找能挂的地方）
# ------------------------------------------------------------------
# 不做「版本 → 入口名」的死表：同人游戏会把方法改名、拆类，所以每条候选都
# ① 先看特征字符串在不在，② 再用正则取位置，③ 找不到就明说「这个游戏里没有」。
_ENTRIES = (
    {"key": "loop", "label": "每帧循环",
     "need": "Graphics.update",
     "rx": r"^[ \t]*Graphics\.update[ \t]*$",
     "advice": "整帧的主循环。想「一直都在起作用」的逻辑挂在这里（或挂 Input.update）；"
               "注意每帧都跑，别放重活"},
    {"key": "input", "label": "输入刷新 Input.update",
     "need": "Input",
     "scope": r"(?:module|class)[ \t]+Input\b",
     "rx": r"^[ \t]*def[ \t]+(?:self\.)?update\b",
     "advice": "热键 / 按键类逻辑挂这里最稳：Input.update 之后按键状态才刷新，"
               "trigger? 不会连触发两帧"},
    {"key": "boot", "label": "启动流程",
     "need": "mainFunction",
     "rx": r"^[ \t]*def[ \t]+mainFunction\w*|PluginManager\.runPlugins|Game\.initialize",
     "advice": "脚本加载后、进游戏前。初始化开关/读配置可以，别读存档和地图"},
    {"key": "battle", "label": "战斗开始",
     "need": "Battle",
     "rx": r"^[ \t]*def[ \t]+(?:self\.)?(?:pbStartBattle|start_core|pbBattle)\b",
     "advice": "每场战斗的入口。要「开战前改点什么」就 patch 它（alias 后先跑原逻辑）"},
    {"key": "encounter", "label": "野生遇敌",
     "need": "Wild",
     "rx": r"^[ \t]*def[ \t]+(?:self\.)?pbGenerateWildPokemon\b"
           r"|^[ \t]*def[ \t]+(?:self\.)?pbWildBattle\b",
     "advice": "遇敌判定/生成。改遇敌率、加条件遇敌都从这儿进"},
    {"key": "transfer", "label": "换地图",
     "need": "transfer",
     "rx": r"^[ \t]*def[ \t]+(?:self\.)?(?:pbTransferPlayer|transfer_player)\b"
           r"|^[ \t]*def[ \t]+setup\([ \t]*map_id",
     "advice": "地图切换入口。进图时初始化自己的数据挂这里"},
    {"key": "save", "label": "存档",
     "need": "save",
     "rx": r"^[ \t]*def[ \t]+(?:self\.)?save\b|^[ \t]*def[ \t]+pbSave\b",
     "advice": "存档入口。想把自定义数据写进存档，就在这里前后插一段"},
    {"key": "hp", "label": "HP 变化",
     "need": "HP",
     "rx": r"^[ \t]*def[ \t]+pbChangeHP\b|^[ \t]*def[ \t]+pbRecoverHP\b",
     "advice": "掉血/回血的公共口。做「残血效果」这类全局逻辑比逐个招式钩更省事"},
    {"key": "message", "label": "对话框",
     "need": "pbMessage",
     "rx": r"^[ \t]*def[ \t]+pbMessage\b",
     "advice": "弹一句提示的最短路径；演出类脚本多半会用到"},
)


def entries(game_dir, want=""):
    """
    这个游戏里「脚本能挂在哪」→ {"entries": [...], "missing": [...], "api": {...}}

    ★ 自定义脚本的通用做法是「先找落点，再写代码」，不是背方法名：
      同人游戏改过名/拆过类时，`func`/`grep` 能读到真相，这张表只是个起点。
    """
    want = str(want or "").strip()
    out, missing, seen = [], [], {}
    max_per_key = 3
    api = {"input_update": False, "uptime": False, "frame_rate": False}
    for _mode, _key, _path, name, text in game_scripts(game_dir):
        text = text.replace("\r\n", "\n").replace("\r", "\n")   # rxdata 里是 CRLF
        if "Input::" in text and "def update" in text:
            api["input_update"] = True
        if "System.uptime" in text:
            api["uptime"] = True
        if "Graphics.frame_rate" in text:
            api["frame_rate"] = True
        for spec in _ENTRIES:
            if spec["need"] not in text:
                continue
            if spec.get("scope") and not re.search(spec["scope"], text):
                continue
            for m in re.finditer(spec["rx"], text, re.M):
                line = text.count("\n", 0, m.start()) + 1
                hit = {"key": spec["key"], "label": spec["label"],
                       "script": name, "line": line,
                       "text": text.split("\n")[line - 1].strip()[:160],
                       "advice": spec["advice"]}
                if seen.get(spec["key"], 0) >= max_per_key or \
                        hit["text"].rstrip().endswith("; end"):
                    continue          # 同一类最多列 3 处；跳过 `def self.x; end` 桩
                if not any(h["key"] == hit["key"] and h["script"] == name
                           for h in out):
                    out.append(hit)
                    seen[spec["key"]] = seen.get(spec["key"], 0) + 1
                break
    found = {h["key"] for h in out}
    for spec in _ENTRIES:
        if spec["key"] not in found:
            missing.append({"key": spec["key"], "label": spec["label"],
                            "why": "这个游戏里没找到（可能被改名/拆过），"
                                   "用 grep --pattern 搜关键词"})
    if want:
        text_of = lambda h: "%s %s %s" % (h["label"], h["key"], h["advice"])
        out = [h for h in out if want in text_of(h)]
    return {"want": want, "entries": out[:40], "missing": missing, "api": api}


def engine_ref(version, script, fname):
    """
    官方同版本某函数的源码（写补丁时当参照）。

    ★ 需要主项目（scripts/essentials_src）。没有主项目返回 "" ——
      这时用 `class` / `func` 读游戏自己的代码一样能改。
    """
    if not ce_boot.host_project():
        return ""
    try:
        import engine_src as ES
        return ES.func_source(version, script, fname)
    except Exception:                              # noqa: BLE001
        return ""


def official_available():
    """能不能读官方引擎源码（有主项目才行）。"""
    return bool(ce_boot.host_project())
