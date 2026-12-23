"""Local interpretation for device controls and unambiguous alarm operations."""

import re
import unicodedata


NUM = r"[0-9]{1,3}|[零〇一二两三四五六七八九十百]{1,5}"
DIGITS = dict(zip("零一二三四五六七八九", range(10))) | {"〇": 0, "两": 2}
TIME = re.compile(rf"(?P<period>早上|上午|凌晨|中午|下午|晚上)?"
                  rf"(?P<hour>{NUM})(?:[:点时](?P<minute>半|一刻|三刻|{NUM})?分?)")


def phrase(text):
    return re.sub(r"[\s，,。！？!?、]", "", unicodedata.normalize("NFKC", text))


def number(text):
    if text.isascii():
        return int(text)
    if text in DIGITS:
        return DIGITS[text]
    total = 0
    for mark, scale in (("百", 100), ("十", 10)):
        if mark in text:
            part, text = text.split(mark, 1)
            total += (DIGITS[part[-1]] if part else 1) * scale
    return total + (DIGITS[text[-1]] if text else 0)


def spoken_time(text):
    match = TIME.search(text)
    if not match:
        return None
    hour = number(match["hour"])
    part = match["minute"]
    minute = {"半": 30, "一刻": 15, "三刻": 45}.get(part)
    if minute is None:
        minute = number(part) if part else 0
    if match["period"] in ("下午", "晚上") and hour < 12:
        hour += 12
    if match["period"] == "中午" and hour < 11:
        hour += 12
    if match["period"] == "凌晨" and hour == 12:
        hour = 0
    return hour * 60 + minute if hour < 24 and minute < 60 else None


def alarm_intent(text):
    text = phrase(text)
    day = alarm_intent_day(text)
    if day and re.search(r"(?:明晚|今晚)(?!上)", text):
        text = re.sub(r"(明晚|今晚)", r"\1晚上", text)
    minute = spoken_time(text)
    ordinal = re.search(rf"(?:第({NUM})(?:个|号)|({NUM})号闹钟)", text)
    slot = number(ordinal[1] or ordinal[2]) - 1 if ordinal else None
    recent = bool(re.search("刚才|刚刚|那个|这一个|这个|这条", text))
    part = alarm_intent_part(text)
    if re.search("取消|删掉|删除|停用|关掉|关闭|撤销", text) and (
            recent or day or minute is not None or "闹钟" in text):
        return dict(action="alarm_cancel", day=day, part=part, minute=minute, recent=recent, slot=slot)
    update = re.search("改成|改到|改为|改一下|换成|换到|调到|推迟到|提前到|重新设", text)
    if update and (minute is not None or "闹钟" in text) and not re.search("亮度|音量|声音|主题|表盘", text):
        target, replacement = text[:update.start()], text[update.end():]
        replacement_day = alarm_intent_day(replacement)
        return dict(action="alarm_edit", day=alarm_intent_day(target), minute=spoken_time(target),
                    part=alarm_intent_part(target), new_minute=spoken_time(replacement),
                    new_day=replacement_day, recent=recent or not target, slot=slot)
    if re.search("几点|什么时间|什么时候|哪些|几个|有没有|查看|查一下|下一次", text) and (
            re.search("闹钟|叫醒?我|喊我|起床|叫醒", text) or ("叫我" in text and day)):
        return dict(action="alarm_query", day=day, part=part, minute=minute, recent=recent, slot=slot,
                    next_only=bool(re.search("下次|下一次|下一个", text)))
    if (re.search("叫醒?我|喊我起床|唤醒我|提醒我起床", text) or
            re.search("(设|定|加|开|要|建|订).*闹钟|闹钟.*[设定到]", text)):
        if minute is None:
            return {"action": "clarify", "reply": "想几点响铃？请说出具体时间。"}
        repeat = 1 if re.search("工作日|周一到周五|周一至周五|星期一到星期五", text) else (
            2 if re.search("每天|每日|天天", text) else 0)
        return dict(action="alarm_create", minute=minute, seconds=60 if re.search("一分钟|1分钟|60秒", text) else 30,
                    day=(day or "next") if not repeat else "next", repeat=repeat)
    return None


def alarm_intent_day(text):
    if re.search("明天|明早|明晚|明儿", text):
        return "tomorrow"
    if re.search("今天|今早|今晚", text):
        return "today"
    return None


def alarm_intent_part(text):
    if re.search("明早|今早|早上|上午|凌晨", text):
        return "morning"
    if re.search("明晚|今晚|晚上|下午", text):
        return "afternoon"
    return None


def level_intent(text):
    text = phrase(text)
    volume = bool(re.search("音量|声音|声儿|声响|静音|小声|大声|响一点|响一些", text))
    brightness = bool(re.search("亮度|屏幕|[亮暗]一点|[亮暗]一些|亮一点儿|[亮暗]些", text))
    if volume == brightness:
        return None
    action = "volume" if volume else "brightness"
    absolute = re.search(rf"(?:百分之({NUM})|({NUM})%|调到({NUM})$|设为({NUM})$)", text)
    if absolute:
        level = number(next(value for value in absolute.groups() if value is not None))
        if not 0 <= level <= 100:
            return {"action": "clarify", "reply": "请给出零到一百的百分比。"}
        return dict(action=action, mode="set", percent=level)
    if volume and "静音" in text:
        return dict(action=action, mode="set", percent=0)
    if re.search("降低|调低|放低|调小|放小|调暗|变暗|关小|减小|减低|小声|暗一|暗些|小一点|轻一点|低一点|低一些", text):
        return dict(action=action, mode="adjust", percent=-10)
    if re.search("升高|增加|提高|放大|调大|调亮|加大|大声|亮一|亮些|大一点|高一点|高一些|响一", text):
        return dict(action=action, mode="adjust", percent=10)
    return None
