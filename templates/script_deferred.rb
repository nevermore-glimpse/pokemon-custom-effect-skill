# ---- {{SLUG}} ----
# {{DESC}}
# ★ 这段脚本要改的方法，插件里也有同名定义 —— 而插件在本脚本**之后**才加载。
#   所以推迟到 PluginManager.runPlugins 返回之后再挂，否则会被插件顶掉。
PkmnCE.after_plugins do
{{BODY}}
end
