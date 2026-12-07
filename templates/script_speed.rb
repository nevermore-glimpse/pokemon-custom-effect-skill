# ---- {{SLUG}} ----
# {{DESC}}
# ★ 变速做法：{{PLAN_NOTE}}
#   · 按住 {{HOLD_KEY}} 临时加速，松开恢复；按一下 {{TOGGLE_KEY}} 锁存 / 取消
#   · 换键就改下面的 HOLD_KEY / TOGGLE_KEY（值是 Input:: 后面的常量名）
module PkmnCE
  module Speed
    FACTOR     = {{FACTOR}}
    HOLD_KEY   = Input::{{HOLD_KEY}}
    TOGGLE_KEY = Input::{{TOGGLE_KEY}}

    class << self
      def active?
        @latched || @holding
      end

      # 每帧在 Input.update 之后跑一次（这一步之后输入状态才是最新的）
      def poll
        @latched = !@latched if Input.trigger?(TOGGLE_KEY)
        @holding = Input.press?(HOLD_KEY)
        apply
      end

      def apply
        want = active?
        return if want == @applied
        @applied = want
{{APPLY_BODY}}
      end
{{SCALE_BLOCK}}    end
  end
end

module Input
  class << self
    unless method_defined?(:__ce_orig_update)
      alias_method :__ce_orig_update, :update
    end

    def update(*args)
      ret = __ce_orig_update(*args)
      PkmnCE::Speed.poll
      ret
    end
  end
end
{{SYSTEM_HOOK_BLOCK}}
