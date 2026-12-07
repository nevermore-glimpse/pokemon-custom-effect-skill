# ---- {{SLUG}} ----
# {{DESC}}
# ★ 这段原样执行：定义模块 / 挂方法 / 改全局开关都行。
#   它跑在 Game.initialize 之前 —— 别在这里读存档、地图、GameData。
#   想「游戏跑起来之后」再干活，就挂到 Input.update / System.uptime 之类的每帧入口。
{{BODY}}
