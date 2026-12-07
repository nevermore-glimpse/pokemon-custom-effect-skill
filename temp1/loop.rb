# ---- auto_heal ----
# 队伍有怪受伤时每秒回一点血
# ★ 常驻逻辑骨架：每帧在 Input.update 之后跑一次（输入状态已刷新、还没走场景逻辑）。
#   · 只做「判断 + 改状态」，别放重活（每帧都跑）
#   · 开关：$ce_auto_heal_on = false 关掉（存档/读档不会重置它）
#   · 要日志就用 PkmnCE::AutoHeal.log("…")，会落到游戏根目录 ce_script.log
module PkmnCE
  module AutoHeal
    class << self
      def enabled?
        $ce_auto_heal_on != false
      end

      def log(text)
        File.open("ce_script.log", "a") do |f|
          f.puts("#{Time.now.strftime('%Y-%m-%d %H:%M:%S')} [auto_heal] #{text}")
        end
      rescue StandardError
        nil
      end

      def update
        return if !enabled?
        return if !$player || !$player.party
        hurt = $player.party.find { |p| p.hp > 0 && p.hp < p.totalhp }
        return if !hurt
        @tick = (@tick || 0) + 1
        return if @tick % 40 != 0
        hurt.pbRecoverHP(1)
        log("heal #{hurt.name} -> #{hurt.hp}/#{hurt.totalhp}")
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
