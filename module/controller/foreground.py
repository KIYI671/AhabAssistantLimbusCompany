import re

# 优先看活跃页面，避免系统弹窗取得窗口焦点时误判游戏已退出。
_PACKAGE_PATTERN = r"[^}]*?\s+([^\s/}]+)/[^\s}]+"
_FOREGROUND_PATTERNS = (
    re.compile(r"\bm?ResumedActivity:\s*ActivityRecord\{" + _PACKAGE_PATTERN),
    re.compile(r"\btopResumedActivity\s*=\s*ActivityRecord\{" + _PACKAGE_PATTERN),
    re.compile(r"\bmCurrentFocus\s*=\s*Window\{" + _PACKAGE_PATTERN),
    re.compile(r"\bmFocusedApp\s*=\s*AppWindowToken\{[^}]*?\bActivityRecord\{" + _PACKAGE_PATTERN),
)


def parse_foreground_package(activities: str) -> str:
    """从 dumpsys activity activities 输出中提取前台应用包名。"""
    for pattern in _FOREGROUND_PATTERNS:
        if match := pattern.search(activities):
            return match.group(1)
    return ""


def get_foreground_package(device) -> str:
    # 部分 MuMu 版本上 app_current() 会执行耗时约 5 秒的 activity top，仅在解析失败时调用。
    activities = device.shell(["dumpsys", "activity", "activities"])
    return parse_foreground_package(activities) or device.app_current().package
