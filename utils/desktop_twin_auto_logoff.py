# coding: utf-8
"""桌面分身：任务全部完成后自动注销所在子会话。

设计要点：
- 只在校验通过的桌面分身环境生效，绝不注销主桌面会话。
- 注销前强制写盘：镜牢统计等状态是属性直改，不走 cfg.set_value() 的延迟
  保存，必须显式落盘，否则注销进程后内存状态丢失（见 mirror.py 的修复）。
- 用 WTSLogoffSession 注销会话本身，让控制端轮询感知并收尾 UI，
  不直接杀进程（那样控制端会当成异常断连）。
"""
from module.logger import log


def should_auto_logoff(*, in_twin: bool, enabled: bool, completion_suspended: bool) -> bool:
    """是否满足自动注销条件（纯函数，便于测试）。

    completion_suspended 为真表示队列里还有任务待跑，此时绝不能注销，
    否则会打断后续任务。
    """
    return bool(in_twin and enabled and not completion_suspended)


def auto_logoff_after_completion() -> bool:
    """任务全部完成后调用：满足条件则落盘并注销当前分身会话。

    返回是否真正发起了注销。任何异常都被吞掉并记日志——收尾阶段不能因为
    注销失败而让整个任务线程报错。
    """
    from utils.desktop_twin_env import in_desktop_twin

    if not in_desktop_twin():
        return False
    from module.config import cfg

    if not cfg.get_value("desktop_twin_auto_logoff", False):
        return False

    # 队列仍有任务时不注销（与 execute_after_completion 的抑制口径一致）。
    from module.system_actions import completion_actions_suspended

    if completion_actions_suspended():
        log.info("桌面分身：仍有排队任务，跳过任务完成后的自动注销")
        return False

    try:
        from utils.desktop_twin import SessionContext
        from utils.windows_session import process_session_id, session_info

        context = SessionContext.from_environment()
        if context is None:
            log.warning("桌面分身：缺少会话上下文，拒绝自动注销")
            return False
        current = process_session_id()
        # 只认启动时校验过的会话身份（session_id + logon_time）。logon_time
        # 一起比对，防止会话 ID 被系统复用后误注销别的会话。
        # 不能用 WTSGetChildSessionId：那是父会话查自己子会话的 API，分身进程
        # 本来就跑在子会话里，它查不到"自己的子会话"，会永远返回 None。
        if current != context.session.session_id or session_info(current).identity != context.session:
            log.warning(
                f"桌面分身：当前会话({current})与启动子会话({context.session.session_id})不符，拒绝自动注销"
            )
            return False

        # 统计落盘：mirror 用属性直改统计，未走延迟保存；这里统一强制写盘。
        cfg.save(instant=True)
        log.info(f"桌面分身：任务完成且状态已落盘，注销子会话 {current}")

        import win32ts

        win32ts.WTSLogoffSession(None, current, False)
        return True
    except Exception:
        log.exception("桌面分身：任务完成后自动注销失败")
        return False
