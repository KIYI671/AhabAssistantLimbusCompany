import re

from adbutils import AdbDevice

# Keep the fast markers in front of the slow fallback used by adbutils.app_current().
_FOREGROUND_PACKAGE_PATTERNS = (
    re.compile(
        r"\b(?:mResumedActivity|ResumedActivity):\s*ActivityRecord\{"
        r"[^}]*?\s+(?P<package>[^\s/}]+)/[^\s}]+"
    ),
    re.compile(
        r"\btopResumedActivity\s*=\s*ActivityRecord\{"
        r"[^}]*?\s+(?P<package>[^\s/}]+)/[^\s}]+"
    ),
    re.compile(
        r"\bmCurrentFocus\s*=\s*Window\{"
        r"[^}]*?\s+(?P<package>[^\s/}]+)/[^\s}]+"
    ),
    re.compile(
        r"\bmFocusedApp\s*=\s*AppWindowToken\{"
        r"[^}]*?\bActivityRecord\{[^}]*?\s+(?P<package>[^\s/}]+)/[^\s}]+"
    ),
)


def parse_foreground_package(dumpsys_output: str) -> str:
    """Extract the foreground package from ``dumpsys activity activities``."""
    for pattern in _FOREGROUND_PACKAGE_PATTERNS:
        match = pattern.search(dumpsys_output)
        if match:
            return match.group("package")
    return ""


def get_foreground_package(device: AdbDevice) -> str:
    """Return the foreground package without adbutils' slow ``activity top`` fallback."""
    output = device.shell(["dumpsys", "activity", "activities"])
    package = parse_foreground_package(output)
    if package:
        return package
    return device.app_current().package
