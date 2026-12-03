from __future__ import annotations

# WoW Forever（1.60.x）每个职业只有一个职业级 spec ID；数值来自客户端
# C_SpecializationInfo 数据（与 EllesmereUI Presets / LibSpecialization 一致）。
FOREVER_SPEC_CLASSES = {
    1480: "DEMONHUNTER",  # Devourer
    1482: "MAGE",
    1484: "DRUID",
    1485: "HUNTER",
    1486: "PALADIN",
    1487: "PRIEST",
    1488: "ROGUE",
    1489: "SHAMAN",
    1490: "WARLOCK",
    1491: "WARRIOR",
}

# 正式服/其他客户端的标准专精 ID，便于同一套解析器兼容。
RETAIL_SPEC_CLASSES = {
    250: "DEATHKNIGHT",
    251: "DEATHKNIGHT",
    252: "DEATHKNIGHT",
    577: "DEMONHUNTER",
    581: "DEMONHUNTER",
    102: "DRUID",
    103: "DRUID",
    104: "DRUID",
    105: "DRUID",
    1467: "EVOKER",
    1468: "EVOKER",
    1473: "EVOKER",
    253: "HUNTER",
    254: "HUNTER",
    255: "HUNTER",
    62: "MAGE",
    63: "MAGE",
    64: "MAGE",
    268: "MONK",
    269: "MONK",
    270: "MONK",
    65: "PALADIN",
    66: "PALADIN",
    70: "PALADIN",
    256: "PRIEST",
    257: "PRIEST",
    258: "PRIEST",
    259: "ROGUE",
    260: "ROGUE",
    261: "ROGUE",
    262: "SHAMAN",
    263: "SHAMAN",
    264: "SHAMAN",
    265: "WARLOCK",
    266: "WARLOCK",
    267: "WARLOCK",
    71: "WARRIOR",
    72: "WARRIOR",
    73: "WARRIOR",
}

SPEC_CLASSES = {**RETAIL_SPEC_CLASSES, **FOREVER_SPEC_CLASSES}

# 暴雪 RAID_CLASS_COLORS 标准职业颜色。
CLASS_COLORS = {
    "WARRIOR": "#C69B6D",
    "PALADIN": "#F48CBA",
    "HUNTER": "#AAD372",
    "ROGUE": "#FFF468",
    "PRIEST": "#FFFFFF",
    "DEATHKNIGHT": "#C41E3A",
    "SHAMAN": "#0070DD",
    "MAGE": "#3FC7EB",
    "WARLOCK": "#8788EE",
    "MONK": "#00FF98",
    "DRUID": "#FF7C0A",
    "DEMONHUNTER": "#A330C9",
    "EVOKER": "#33937F",
}

CLASS_LABELS = {
    "WARRIOR": "战士",
    "PALADIN": "圣骑士",
    "HUNTER": "猎人",
    "ROGUE": "盗贼",
    "PRIEST": "牧师",
    "DEATHKNIGHT": "死亡骑士",
    "SHAMAN": "萨满祭司",
    "MAGE": "法师",
    "WARLOCK": "术士",
    "MONK": "武僧",
    "DRUID": "德鲁伊",
    "DEMONHUNTER": "恶魔猎手",
    "EVOKER": "唤魔师",
}


def class_from_spec_id(spec_id: int | None) -> str | None:
    if spec_id is None:
        return None
    return SPEC_CLASSES.get(spec_id)


def class_color(class_name: str | None) -> str | None:
    if not class_name:
        return None
    return CLASS_COLORS.get(class_name.upper())


def class_label(class_name: str | None) -> str | None:
    if not class_name:
        return None
    return CLASS_LABELS.get(class_name.upper(), class_name)


def display_player_name(name: str) -> str:
    """只去掉末尾的服务器类型/区服后缀（如 -PvP-CN），保留「姓-名」。"""
    lowered = name.lower()
    for suffix in ("-pvp-cn", "-pve-cn", "-rp-cn"):
        if lowered.endswith(suffix):
            return name[: -len(suffix)]
    return name
