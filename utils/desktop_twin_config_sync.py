# coding: utf-8
"""桌面分身退出后，把磁盘上的最新配置同步回控制端进程内存。

背景：分身和主桌面是同一安装目录下的两个独立进程，各自持有一份 ``cfg.config``
内存副本，却共用同一个 ``config.yaml``。分身跑完镜牢会用 ``cfg.save(instant=True)``
把统计写盘；如果主桌面进程内存里仍是旧值，它下一次 ``cfg.set_value`` / ``save``
就会把旧值整份写回磁盘，冲掉分身的统计（表现为「内存统计对，磁盘又是 0」）。

解决方案：分身会话结束后，控制端先从磁盘重新加载配置到内存，再立即写盘固化。
这样后续任何 UI 保存都基于含分身统计的新快照，不会再把旧值盖回去。
"""
from module.logger import log

# 只在这些字段由分身侧更新时才需要同步；保留在此便于测试与审计。
_TWIN_WRITABLE_FIELDS = (
    "total_mirror_time_hard",
    "mirror_hard_count",
    "total_mirror_time_normal",
    "mirror_normal_count",
)


def reload_config_from_disk() -> bool:
    """从磁盘重新加载配置并立即固化，返回是否成功。

    供控制端在确认分身会话消失后调用。异常一律吞掉并记日志——收尾阶段
    不能因为配置重载失败而影响注销流程。
    """
    try:
        from module.config import cfg

        cfg.just_load_config()
        # 固化：让磁盘成为新快照的权威副本，避免 atexit flush 再写旧值。
        cfg.save(instant=True)
        log.info("桌面分身：已从磁盘同步分身任务状态到主桌面配置")
        return True
    except Exception:
        log.exception("桌面分身：同步分身任务状态失败")
        return False
