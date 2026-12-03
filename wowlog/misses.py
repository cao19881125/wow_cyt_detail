from __future__ import annotations

# 战斗日志 _MISSED 事件的全部 missType（见 WoW 战斗日志参考）。
MISS_LABELS = {
    "MISS": "未命中",
    "DODGE": "躲闪",
    "PARRY": "招架",
    "BLOCK": "格挡",
    "DEFLECT": "偏斜",
    "IMMUNE": "免疫",
    "ABSORB": "吸收",
    "REFLECT": "反射",
    "EVADE": "闪避",
    "RESIST": "抵抗",
}


def miss_label(miss_type: str) -> str:
    return MISS_LABELS.get(miss_type.upper(), miss_type)
