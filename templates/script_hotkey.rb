# ---- {{SLUG}} ----
# {{DESC}}
# ★ 按键在 Input.update 之后判断 —— 那一步之后输入状态才是最新的。
#   下面是「按一下 {{KEY}} 跑一次」的骨架，正文写按键时要干的事。
#   · 正文里可以 return（这是 def），但不能 break
#   · 常驻逻辑别写在这，写在这里 = 只有按键那一帧才跑
module Input
  class << self
    unless method_defined?(:__ce_orig_update)
      alias_method :__ce_orig_update, :update
    end

    def update(*args)
      ret = __ce_orig_update(*args)
      if trigger?(Input::{{KEY}})
{{BODY}}
      end
      ret
    end
  end
end
