from typing import Union


def human_readable_eta(seconds):
    days = seconds // 86400
    hours = seconds // 3600 % 24
    minutes = seconds // 60 % 60
    seconds = seconds % 60
    ret = str(round(days)) + "d" if days > 0 else ""
    ret += str(round(hours)) + "h" if hours > 0 else ""
    ret += str(round(minutes)) + "m" if minutes > 0 else ""
    ret += (
        str(round(seconds)) + "s" if seconds > 0 and minutes + days + hours < 1 else ""
    )
    return ret


def size_of_metric_fmt(num: Union[int, float], suffix: str = "B") -> str:
    for unit in ["", "K", "M", "G", "T", "P", "E", "Z"]:
        if abs(num) < 1000.0:
            return "%3.1f %s%s" % (num, unit, suffix)
        num /= 1000.0
    return "%.1f %s%s" % (num, "Y", suffix)
