# ---- {{SLUG}} ----
# {{DESC}}
# ★ 常驻逻辑骨架：每帧在 Input.update 之后跑一次（输入状态已刷新、还没走场景逻辑）。
#   · 只做「判断 + 改状态」，别放重活（每帧都跑）
#   · 开关：${{FLAG}} = false 关掉（存档/读档不会重置它）
#   · 要日志就用 PkmnCE::{{MODULE}}.log("…")，会落到游戏根目录 ce_script.log
module PkmnCE
  module {{MODULE}}
    class << self
      def enabled?
        ${{FLAG}} != false
      end

      def log(text)
        File.open("ce_script.log", "a") do |f|
          f.puts("#{Time.now.strftime('%Y-%m-%d %H:%M:%S')} [{{SLUG}}] #{text}")
        end
      rescue StandardError
        nil
      end

      def update
        return if !enabled?
{{BODY}}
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
      PkmnCE::{{MODULE}}.update
      ret
    end
  end
end
