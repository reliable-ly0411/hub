"""表格布局用逻辑像素持久化，实际绘制和命中测试共用同一组物理像素。"""
from probes import SITES

# 列名、最小宽度、默认宽度、富余空间权重。例如把别名的 166 调大可优先显示更长名称。
_COLUMNS = {
    None: ("", 38, 38, 0),
    "protocol": ("类型", 62, 86, 1),
    "name": ("别名", 86, 166, 6),
    "server": ("地址", 102, 166, 3),
    "port": ("端口", 55, 68, 0),
    "group": ("订阅分组", 82, 108, 3),
    "delay": ("原延迟", 66, 80, 1),
    "score": ("通过", 48, 58, 0),
    **{site: (site, 111, 144, 2) for site in SITES},
}
COLUMN_MIN = {key: spec[1] for key, spec in _COLUMNS.items() if key}
COLUMN_MAX = 1400
CHECK_WIDTH = _COLUMNS[None][1]


def columns(view, scale, address, custom):
    visible = {key: spec for key, spec in _COLUMNS.items()
               if address or key not in ("server", "port")}
    widths = {key: round(scale * custom.get(key, spec[1])) for key, spec in visible.items()}
    spare = view - sum(widths.values())
    # 只调整自动列。先按缺口补足默认宽度，再按权重分配余量。累计取整避免多出 1px 滚动条。
    for index in (2, 3):
        if spare <= 0:
            break
        weights = {key: (round(scale * spec[2]) - widths[key] if index == 2 else spec[3])
                   for key, spec in visible.items() if key not in custom}
        total = sum(weights.values())
        if not total:
            continue
        amount = min(spare, total) if index == 2 else spare
        used = cumulative = 0
        for key, weight in weights.items():
            cumulative += weight
            end = round(amount * cumulative / total)
            widths[key] += end - used
            used = end
        spare -= amount
    return [(key, spec[0], widths[key]) for key, spec in visible.items()]
