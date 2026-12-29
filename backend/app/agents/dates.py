"""先识别上海自然日，再按用户标明的用途归入行程、住宿或乘车。"""

import re
from datetime import date, timedelta

DATE_PATTERN = re.compile(
    r"(?<![\d.])(?:(?:(\d{4})[-/年])?(\d{1,2})[-/月])(\d{1,2})(?!\d)(?:日|号)?"
    r"|(?<!\d)(\d{1,2})(?:日|号)"
    r"|(下周|下星期|本周|这周)([一二三四五六日天])|今天|昨天|明天|后天"
)
OFFSETS = {"今天": 0, "昨天": -1, "明天": 1, "后天": 2}


def is_question_or_hypothesis(clause: str) -> bool:
    """共享日期、均价和凭证等声明不能从疑问句或假设中得出。"""
    return bool(re.search(r"如果|假设|假如|要是|若|是否|是不是|能否|可否|吗|么[?。!]*$|\?", clause))


def dates_in(text: str, today: date) -> list[date]:
    """同一条消息里的“12 月 20 日，22 日”允许沿用前一个月份。"""
    year, month = today.year, today.month
    days = []
    for match in DATE_PATTERN.finditer(text):
        if match[5]:
            weekday = "一二三四五六日".index(match[6].replace("天", "日"))
            offset = weekday - today.weekday() + (7 if match[5].startswith("下") else 0)
            day = today + timedelta(days=offset)
        elif match[0] in OFFSETS:
            day = today + timedelta(days=OFFSETS[match[0]])
        else:
            day = date(int(match[1] or year), int(match[2] or month), int(match[3] or match[4]))
        days.append(day)
        year, month = day.year, day.month
    return days


def date_patch(text: str, today: date, fields: dict, kind: str) -> dict:
    days = iter(dates_in(text, today))
    proposed: dict = {}
    rail: list[str] = []
    trip: list[date] = []

    def assign(key: str, day: date) -> None:
        if key in proposed and proposed[key] != day.isoformat():
            raise ValueError("同一日期字段出现多个值")
        proposed[key] = day.isoformat()

    # 同一短句内先看明确的动作词，避免把报价中的“往返”当作乘车日期。
    for clause in re.split(r"[,。;!?]", text):
        matches = list(DATE_PATTERN.finditer(clause))
        if not matches:
            continue
        values = [next(days) for _ in matches]
        if kind == "trip_application":
            trip.extend(values)
            continue
        if re.search(r"乘车|坐高铁|乘高铁|去程|返程|车次日期|高铁日期", clause) and not re.search(
            r"入住|退房|出发|返回", clause
        ):
            rail.extend(day.isoformat() for day in values)
            continue
        if len(values) == 2 and re.search(
            r"住宿(?:日期|时间|区间)|入住(?:日期|时间)?[^,]{0,14}(?:至|到)", clause
        ):
            assign("check_in", values[0])
            assign("check_out", values[1])
            continue
        for i, (match, day) in enumerate(zip(matches, values, strict=True)):
            left = clause[matches[i - 1].end() if i else 0 : match.start()]
            right = clause[match.end() : matches[i + 1].start() if i + 1 < len(matches) else None]
            action = re.match(
                r"(?:当天|当日|早上|上午|晚上|下午|从酒店)?(入住|退房|出发|返回|回程|返程|回家|去|回)",
                right,
            )
            before = re.search(
                r"(入住|退房|出发|返回|回程|返程)(?:日期|时间|日)?(?:改为|改成|是|为|:)?$", left
            )
            role = action[1] if action else before[1] if before else None
            if role == "入住":
                assign("check_in", day)
            elif role == "退房":
                assign("check_out", day)
                if re.search("返回|回程|返程|回家", right):
                    assign("end_date", day)
            elif role in ("返回", "回程", "返程", "回", "回家"):
                assign("end_date", day)
            elif role in ("出发", "去"):
                assign("start_date", day)
            else:
                trip.append(day)
            if re.search(r"(?:坐|乘|搭乘)高铁|乘车", right):
                rail.append(day.isoformat())

    # 单个实际行程日期与明确天数可以给出返回日，天数不能推算酒店晚数。
    if len(trip) > 2:
        raise ValueError("无法唯一确定行程日期")
    if trip:
        assign("start_date", trip[0])
        if len(trip) == 2:
            assign("end_date", trip[1])
    if "start_date" in proposed and "end_date" not in proposed and fields.get("travel_days"):
        start = date.fromisoformat(proposed["start_date"])
        assign("end_date", start + timedelta(days=fields["travel_days"] - 1))
    if kind == "trip_application":
        return proposed

    def copy_day(target: str, source: str) -> None:
        if raw := proposed.get(source, fields.get(source)):
            assign(target, date.fromisoformat(raw))

    # “行程和住宿日期”只是并列提及。撤回同日说法必须暂停原预览，待用户更正。
    statements = ",".join(
        clause for clause in re.split(r"[,。;!]", text) if not is_question_or_hypothesis(clause)
    )
    if re.search(
        r"(?:不|没|未|并非)(?:是|在|有)?(?:当天|当日|出发日|返回日|返程日|回程日)(?:入住|退房|坐高铁|乘高铁)"
        r"|(?:行程|住宿|乘车)(?:日期)?(?:和|与|同)(?:行程|住宿)(?:日期)?(?:不|有别)"
        r"|(?:入住和退房|行程|住宿|乘车)(?:日期)?(?:并非|不是|不)同(?:起止日|行程|住宿)",
        statements,
    ):
        raise ValueError("行程和费用日期需分别确认")
    if re.search(r"(?:当天|当日|出发日)入住", statements):
        copy_day("check_in", "start_date")
    if re.search(r"(?:返回日|返程日|回程日)退房", statements):
        copy_day("check_out", "end_date")
    if re.search(
        r"(?:入住和退房|住宿日期|住宿)(?:同起止日|同行程|与行程相同|覆盖全程)", statements
    ):
        copy_day("check_in", "start_date")
        copy_day("check_out", "end_date")
    if re.search(
        r"行程(?:日期)?(?:(?:与|和)住宿(?:日期)?(?:相同|一致|一样)|同住宿(?:日期)?)", statements
    ):
        copy_day("start_date", "check_in")
        copy_day("end_date", "check_out")
    if re.search(
        r"(?:去回|来回|往返)(?:当天|当日)(?:坐|乘)?高铁|乘车日期(?:同行程|与行程相同)", statements
    ):
        start = proposed.get("start_date", fields.get("start_date"))
        end = proposed.get("end_date", fields.get("end_date"))
        if start and end:
            if rail and rail != [start, end]:
                raise ValueError("乘车日期相互矛盾")
            rail = [start, end]
    if len(rail) > 2:
        raise ValueError("乘车日期超出范围")
    if rail:
        proposed["rail_dates"] = rail
    return proposed
