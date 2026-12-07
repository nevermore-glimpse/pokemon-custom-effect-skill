# -*- coding: utf-8 -*-
"""
自测：拿官方 20.1（解包形态）和 16（rxdata 形态）各跑一遍完整链路。

    python pokemon-custom-effect/tests/selftest.py [--keep]

★ 全程在 Temp/ 下复制副本上做，绝不碰 E:/Pokemon Essentials 原目录。
★ 用 D:/python/.venv/Scripts/python.exe 跑（managed python 没有 tkinter，
  但这里不需要 tkinter；主要是为了和主项目其他测试保持一致）。
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import ce_boot                                     # noqa: E402

ROOT = ce_boot.bootstrap()

import ce_apply as A                               # noqa: E402
import ce_emit as E                                # noqa: E402
import ce_game as G                                # noqa: E402
import ce_locate as L                              # noqa: E402
import ce_verify as V                              # noqa: E402
import ce_core as C                               # noqa: E402

SRC = "E:/Pokemon Essentials"
TMP = os.path.join(ROOT, "Temp")
fails = []


def check(name, cond, detail=""):
    print(("  [ok] " if cond else "  [FAIL] ") + name + (
        "" if cond else "  " + str(detail)))
    if not cond:
        fails.append(name)


def make_v20():
    """解包形态：Data/Scripts + 1 条占位 rxdata。"""
    d = os.path.join(TMP, "ce_self_v20")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "Data"))
    shutil.copytree(os.path.join(SRC, "pokemon-essentials-20.1", "Data",
                                 "Scripts"), os.path.join(d, "Data", "Scripts"))
    shutil.copyfile(os.path.join(SRC, "pokemon-essentials-20.1", "Data",
                                 "Scripts.rxdata"),
                    os.path.join(d, "Data", "Scripts.rxdata"))
    shutil.copytree(os.path.join(SRC, "pokemon-essentials-20.1", "PBS"),
                    os.path.join(d, "PBS"))
    return d


def make_v16():
    """rxdata 形态：只有 Scripts.rxdata。"""
    d = os.path.join(TMP, "ce_self_v16")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "Data"))
    shutil.copyfile(os.path.join(SRC, "pokemon-essentials-16", "Data",
                                 "Scripts.rxdata"),
                    os.path.join(d, "Data", "Scripts.rxdata"))
    return d


def make_v21():
    """v21.1 解包形态：按秒计时（System.uptime）那一代。"""
    d = os.path.join(TMP, "ce_self_v21")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "Data"))
    shutil.copytree(os.path.join(SRC, "pokemon-essentials-21.1", "Data",
                                 "Scripts"), os.path.join(d, "Data", "Scripts"))
    return d


BODY_AB = """battle.pbShowAbilitySplash(battler)
battle.allOtherSideBattlers(battler.index).each do |b|
  next if !b.near?(battler)
  next if !b.pbCanLowerStatStage?(:ATTACK, battler)
  b.pbLowerStatStage(:ATTACK, 1, battler)
end
battle.pbHideAbilitySplash(battler)
"""

BODY_LEGACY = "return ret * 2 if hasWorkingAbility?(:SWIFTSWIM)\n"


def test_v20():
    print("\n== v20.1（解包形态）")
    g = make_v20()
    p = G.profile(g, deep=True)
    check("识别版本 20.1", p["version"] == "20.1", p["version"])
    check("世代 20", p["family"] == "20", p["family"])
    check("读到 AbilityEffects 注册表",
          (p["handlers"].get("ability") or {}).get("container")
          == "Battle::AbilityEffects")
    check("招式效果类在 Battle::Move",
          "Battle::Move" in (p.get("moves") or {}))
    check("PBS 章节式", p["pbs"].get("style") == "section", p["pbs"])

    hooks = E.guess_hook(g, "ability", "登场时降低对手攻击")
    check("推荐出 OnSwitchIn", hooks and hooks[0]["hook"] == "OnSwitchIn",
          hooks[:1])
    check("参数表 4 个", hooks and hooks[0]["args"] ==
          ["ability", "battler", "battle", "switch_in"], hooks[0]["args"])

    code = E.render("ability", "20", "OnSwitchIn", "INTIMIDATE", "t_ab",
                    BODY_AB, desc="测试", game_dir=g)
    check("补全限定名", "Battle::AbilityEffects::OnSwitchIn.add" in code)
    check("结构校验通过", V.check_snippet(code, g)["ok"],
          V.check_snippet(code, g)["problems"])

    rep = A.upsert(g, "t_ab", code)
    check("写入成功", rep["verified"], rep)
    ok, n = A.check_installed(g, "t_ab")
    check("回读有这一趴", ok and n == 1, (ok, n))
    f = [t for t in rep["targets"] if t["mode"] == "file"][0]
    check("脚本名排在 Main 前", os.path.basename(f["path"]).startswith("998"),
          f["path"])

    rep2 = A.upsert(g, "t_ab", code)
    check("同 slug 重写 = 替换不是叠加", A.check_installed(g, "t_ab")[1] == 1,
          rep2)

    A.upsert(g, "t_ab2", code.replace("t_ab", "t_ab2"))
    check("两段并存", A.check_installed(g, "t_ab")[1] == 2)
    A.remove(g, "t_ab")
    ok, n = A.check_installed(g, "t_ab")
    check("删一段后剩一段", (not ok) and n == 1, (ok, n))
    A.remove(g, "t_ab2")
    check("全删后脚本文件没了",
          not os.path.isfile(A._file_path(g)), A._file_path(g))

    # 招式
    mv = E.render("move", "20", "pbEffectGeneral", "TACKLE", "t_mv",
                  "target.pbLowerStatStage(:DEFENSE, 1, user)\n", game_dir=g)
    check("招式类名 Battle::Move::PokeCE", "class Battle::Move::PokeCE" in mv, mv)
    code_taken = E.move_code_taken(g, "20", "PokeCE")
    check("PokeCE 没被占用", not code_taken)


def test_v16():
    print("\n== v16（rxdata 形态）")
    g = make_v16()
    p = G.profile(g)
    check("世代 16", p["family"] == "16", (p["version"], p["family"]))
    check("只有 rxdata 容器",
          [c["mode"] for c in p["containers"]] == ["rxdata"])
    check("没有特性处理器表",
          "ability" not in (L.handler_tables(g) or {}))

    hook = E.guess_hook(g, "ability", "速度翻倍")
    check("老引擎给出 alias 锚点",
          hook and hook[0]["hook"] == "pbSpeed", hook[:1])

    before = C.read_rxdata_entries(C.rxdata_path(g))[1]
    code = E.render("ability", "16", "pbSpeed", "SWIFTSWIM", "t_legacy",
                    BODY_LEGACY, desc="测试", game_dir=g)
    check("生成 alias 外壳",
          "alias __ce_orig_pbSpeed pbSpeed" in code
          and "method_defined?(:__ce_orig_pbSpeed)" in code, code)
    check("结构校验通过", V.check_snippet(code, g)["ok"],
          V.check_snippet(code, g)["problems"])

    A.upsert(g, "t_legacy", code)
    ents = C.read_rxdata_entries(C.rxdata_path(g))[0]
    total = C.read_rxdata_entries(C.rxdata_path(g))[1]
    check("条目 +1", total == before + 1, (before, total))
    ce_at = [i for i, t, _x in ents if t == A.CE_TITLE]
    main_at = [i for i, t, _x in ents if t.strip().lower() == "main"]
    check("插在 Main 前面", ce_at and main_at and ce_at[0] < main_at[0],
          (ce_at, main_at))

    A.remove(g, "t_legacy")
    check("删完条目还原", C.read_rxdata_entries(C.rxdata_path(g))[1] == before)


def test_script():
    """自定义脚本：变速 / 热键 / 任意 Ruby（v20.1 按帧、v21.1 按秒）。"""
    print("\n== 自定义脚本")
    g20 = os.path.join(TMP, "ce_self_v20")
    g21 = make_v21()

    check("v20.1 认成按帧计时", G.timing(g20)["model"] == "frame",
          G.timing(g20))
    check("v21.1 认成按秒计时", G.timing(g21)["model"] == "time",
          G.timing(g21))

    sp20 = E.render_script("speed", "20", "sp20", params="factor=2", game_dir=g20)
    check("v20 走帧率法", sp20["plan"]["use_rate"] and not sp20["plan"]["use_time"],
          sp20["plan"])
    check("v20 生成帧率赋值", "Graphics.frame_rate = rate" in sp20["code"])
    check("v20 不挂 System.uptime",
          "System.uptime" not in sp20["code"].split("module Input")[0]
          and "def uptime" not in sp20["code"])
    check("v20 变速代码结构 OK", V.check_snippet(sp20["code"], g20)["ok"],
          V.check_snippet(sp20["code"], g20)["problems"])

    sp21 = E.render_script("speed", "21", "sp21", params="factor=3",
                           game_dir=g21)
    check("v21 走时间缩放",
          sp21["plan"]["use_time"] and not sp21["plan"]["use_rate"],
          sp21["plan"])
    check("v21 挂 System.uptime", "def uptime" in sp21["code"])
    check("v21 不写帧率", "Graphics.frame_rate =" not in sp21["code"])
    check("v21 变速代码结构 OK", V.check_snippet(sp21["code"], g21)["ok"],
          V.check_snippet(sp21["code"], g21)["problems"])
    check("倍率写进常量", "FACTOR     = 3.0" in sp21["code"])

    hot = E.render_script("hotkey", "21", "hot", body='pbMessage(_INTL("x"))',
                          params="key=F6", game_dir=g21)
    check("热键挂在 Input.update 后面",
          "alias_method :__ce_orig_update, :update" in hot["code"]
          and "trigger?(Input::F6)" in hot["code"], hot["code"][:200])
    check("热键代码结构 OK", V.check_snippet(hot["code"], g21)["ok"],
          V.check_snippet(hot["code"], g21)["problems"])

    one_line = 'module Pk; def self.x; 1; end; end'
    misc = E.render_script("misc", "21", "misc", body=one_line, game_dir=g21)
    check("一行式 Ruby 不误判少 end",
          V.check_snippet(misc["code"], g21)["ok"],
          V.check_snippet(misc["code"], g21)["problems"])

    for bad, why in ((dict(params="factor=99"), "倍率超范围"),
                     (dict(params="hold_key=Q"), "不存在的键名")):
        try:
            E.render_script("speed", "21", "bad", game_dir=g21, **bad)
            check("拒绝" + why, False, "没报错")
        except ValueError:
            check("拒绝" + why, True)

    # 通用脚本：先找落点，再用「每帧常驻」骨架
    ent = L.entries(g21)
    keys = [e["key"] for e in ent["entries"]]
    check("找到每帧 / 输入落点", "loop" in keys and "input" in keys, keys)
    check("v21 九类落点都在", not ent["missing"],
          [m["key"] for m in ent["missing"]])
    check("落点带脚本名和行号",
          all(e["script"] and e["line"] > 0 for e in ent["entries"]))
    check("按关键词筛（战斗）", any(e["key"] == "battle"
                                    for e in L.entries(g21, "战斗")["entries"]))
    check("v21 换图是新名字",
          any("transfer_player" in e["text"]
              for e in ent["entries"] if e["key"] == "transfer"))

    loop_ = E.render_script("loop", "21", "auto_heal",
                            body='$ce_healed = 1 if $player', game_dir=g21)
    check("每帧模板带开关", "$ce_auto_heal_on" in loop_["code"], loop_["plan"])
    check("每帧模板带日志", "ce_script.log" in loop_["code"])
    check("每帧模板挂在 Input.update 后面",
          "alias_method :__ce_orig_update, :update" in loop_["code"])
    check("每帧模板结构 OK", V.check_snippet(loop_["code"], g21)["ok"],
          V.check_snippet(loop_["code"], g21)["problems"])
    check("每个模板都写了适用场景",
          all(E.SCRIPT_TEMPLATES[t].get("when") for t in E.SCRIPT_TEMPLATE_ORDER))

    dfor = E.render_script("speed", "21", "spd", game_dir=g21, defer=True)
    check("--defer 包上 after_plugins",
          "PkmnCE.after_plugins do" in dfor["code"], dfor["code"][:120])

    rep = A.upsert(g21, "sp21", sp21["code"])
    check("脚本写入成功", rep["verified"], rep)
    check("回读有这一段", A.check_installed(g21, "sp21")[0])
    A.remove(g21, "sp21")
    check("删掉后没了", not A.check_installed(g21, "sp21")[0])

    # 装过之后自检不能「自己检测自己」
    A.upsert(g21, "sp21", sp21["code"])
    check("自检排除自家脚本", G.timing(g21)["model"] == "time",
          G.timing(g21))
    A.remove(g21, "sp21")

    sim = E.render_script("speed", "21", "sim", params="factor=2",
                          game_dir=g21)["code"]
    _sim(sim)
    _sim_rate(E.render_script("speed", "20", "sim20", params="factor=2",
                              game_dir=g20)["code"])


SIM_RB = r"""
$t = 0.0
$press = nil
$trig = nil
module Graphics
  class << self
    attr_accessor :frame_rate
  end
  self.frame_rate = 40
  def self.update; end
end
module System
  def self.uptime; $t; end
end
module Input
  SHIFT = 1
  F5 = 2
  def self.update; end
  def self.trigger?(k); $trig == k; end
  def self.press?(k); $press == k; end
end
load "ce_sim_code.rb"

def advance(n)
  b = System.uptime
  n.times { $t += 0.02; Input.update; System.uptime }
  System.uptime - b
end

warm  = advance(5)                      # 没按键：1 倍
$press = Input::SHIFT
hold  = advance(50)                     # 按住 1 秒：2 倍
$press = nil
$trig = Input::F5
advance(1)
$trig = nil
latch = advance(50)                     # 锁存：2 倍
$trig = Input::F5
advance(1)
$trig = nil
off   = advance(50)                     # 取消：1 倍
near = lambda { |a, b| (a - b).abs < 0.01 }
ok = near.call(warm, 0.10) && near.call(hold, 2.00) &&
     near.call(latch, 2.00) && near.call(off, 1.00)
puts(ok ? "SIM-OK" : "SIM-FAIL %.3f %.3f %.3f %.3f" % [warm, hold, latch, off])
"""


def _sim(code):
    """有 ruby 就用假引擎跑一遍变速脚本：倍率、锁存、取消、单调性都得对。"""
    exe = shutil.which("ruby")
    if not exe:
        print("  [skip] 没有 ruby，跳过变速脚本的行为模拟")
        return
    os.makedirs(TMP, exist_ok=True)
    with open(os.path.join(TMP, "ce_sim_code.rb"), "w", encoding="utf-8") as f:
        f.write(code)
    p = os.path.join(TMP, "ce_sim_speed.rb")
    with open(p, "w", encoding="utf-8") as f:
        f.write(SIM_RB)
    r = subprocess.run([exe, p], cwd=TMP, capture_output=True, text=True,
                       timeout=60)
    check("变速脚本行为正确（2 倍 / 锁存 / 取消）",
          "SIM-OK" in (r.stdout or ""),
          ((r.stdout or "") + (r.stderr or ""))[:400])


SIM_RATE_RB = r"""
$press = nil
module Graphics
  @rate = 40
  class << self
    attr_accessor :frame_rate
  end
  self.frame_rate = 40
  def self.update; end
end
module System
  def self.uptime; 0.0; end
end
module Input
  SHIFT = 1
  F5 = 2
  def self.update; end
  def self.trigger?(k); false; end
  def self.press?(k); $press == k; end
end
load "ce_sim_rate.rb"

$press = Input::SHIFT
3.times { Input.update }
fast = Graphics.frame_rate
$press = nil
3.times { Input.update }
slow = Graphics.frame_rate
puts((fast == 80 && slow == 40) ? "SIM-OK" : "SIM-FAIL %s %s" % [fast, slow])
"""


def _sim_rate(code):
    """帧率法（v20 及以前）：按住时 40 → 80，松开回 40。"""
    exe = shutil.which("ruby")
    if not exe:
        print("  [skip] 没有 ruby，跳过帧率法的行为模拟")
        return
    os.makedirs(TMP, exist_ok=True)
    with open(os.path.join(TMP, "ce_sim_rate.rb"), "w", encoding="utf-8") as f:
        f.write(code)
    p = os.path.join(TMP, "ce_sim_rate_main.rb")
    with open(p, "w", encoding="utf-8") as f:
        f.write(SIM_RATE_RB)
    r = subprocess.run([exe, p], cwd=TMP, capture_output=True, text=True,
                       timeout=60)
    check("帧率法行为正确（40 → 80 → 40）", "SIM-OK" in (r.stdout or ""),
          ((r.stdout or "") + (r.stderr or ""))[:400])


def test_doctor():
    print("\n== 引擎指纹 / 基准")
    g = os.path.join(TMP, "ce_self_v20")
    st = G.script_state(g, "Battle_AbilityEffects")
    check("官方 20.1 战斗脚本零改动",
          st["changed"] == 0 and st["total"] > 0, st)
    fc = G.func_check(g, "Battle_Move", "from_pokemon_move")
    check("from_pokemon_move 与基准一致", fc["status"] == "same", fc["status"])


def main():
    test_v20()
    test_v16()
    test_script()
    test_doctor()
    print("\n%s" % ("全部通过" if not fails else "失败 %d 项：%s"
                    % (len(fails), ", ".join(fails))))
    if "--keep" not in sys.argv:
        for d in ("ce_self_v20", "ce_self_v16", "ce_self_v21"):
            shutil.rmtree(os.path.join(TMP, d), ignore_errors=True)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
