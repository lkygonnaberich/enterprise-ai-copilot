"""本地演示的受限字段抽取器。只提议本轮出现的字段，不读取用户身份或决定提交。"""

import re
import unicodedata
from datetime import date
from typing import Literal

from pydantic import Field, ValidationError

from ..schemas.contracts import Fields, Intent, Model
from ..skills.amounts import cny, to_fen
from .dates import DATE_PATTERN, date_patch, is_question_or_hypothesis

NUMBER = r"-?\d+(?:\.\d+)?"
HOTEL = r"住宿|酒店|房费|宾馆|住了?|房价|每晚|晚住"
TRAIN = r"高铁|动车|火车|车票|交通|车费|往返"
LIMIT_QUESTION = r"上限|封顶|限额|(?:最多|最高)(?:可以|可|能)?(?:报销?|住)?多少"
OVER_LIMIT = re.compile(
    r"(?:(?:超过|超出|高于)(?:住宿费?|酒店|宾馆|房费)的?"
    r"|(?:住宿费?|酒店|宾馆|房费)(?:超过|超出|高于)了?)(?:标准|上限|限额|封顶价)"
)
FLOW_QUESTION = r"流程|人工复核|超标[^。?!;]{0,10}(?:处理|怎么办)"
MATERIAL_QUESTION = r"(?:哪些|什么)(?:材料|凭证|票据|发票)|(?:材料|凭证|票据|发票)(?:清单|要求)"
RAIL_COUNT = rf"(?:{TRAIN}|来回)[^,。?!;]{{0,14}}(?:算|计)(?:入)?(?:几次|几遍|[一二两12]次|重复)"
POLICY = (
    rf"{LIMIT_QUESTION}|{MATERIAL_QUESTION}|{RAIL_COUNT}"
    r"|标准|政策|制度|规定|需要什么|流程|人工复核|条款|报销比例|怎么处理|怎么算"
)
FOREIGN = r"境外|国外|海外|国际|东京|纽约|巴黎|伦敦"
UNSUPPORTED = rf"{FOREIGN}|非普通员工|经理级|总监|高管|多人|双人|外币|美元|日元|欧元|港币"
PRICE_KEYS = ("hotel_rate_cny", "hotel_rates_cny", "hotel_total_cny")


class ExtractionInput(Model):
    text: str = Field(min_length=1, max_length=4000)
    fields: Fields
    kind: Literal["expense_review", "trip_application"]


class Delta(Model):
    patch: dict = Field(default_factory=dict)
    uncertain: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    units: dict[str, str] = Field(default_factory=dict)


def compact(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("，", ",")
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text) if "分别" not in text else text
    digits = {
        "零": "0",
        "一": "1",
        "二": "2",
        "两": "2",
        "三": "3",
        "四": "4",
        "五": "5",
        "六": "6",
        "七": "7",
        "八": "8",
        "九": "9",
        "十": "10",
    }
    return re.sub(
        r"(?<![零一二两三四五六七八九十百千])([零一二两三四五六七八九十])(?=晚|天|夜)",
        lambda m: digits[m[1]],
        re.sub(r"\s+", "", text),
    )


def city_in(text: str, cities: set[str]) -> str | None:
    city = candidate_city(text, cities)
    if (
        city
        and city not in cities
        and (
            DATE_PATTERN.fullmatch(city)
            or re.search("入住日|退房日|入住当|退房当|晚数|算不算", city)
        )
    ):
        return None
    return city


def candidate_city(text: str, cities: set[str]) -> str | None:
    destination = re.search(
        r"(?:从[\u4e00-\u9fff]{2,8}?(?:到|去|前往)|(?:目的地|城市)(?:改为|变更为|改成|换成|是|为|:)?|出差到)"
        r"([\u4e00-\u9fff]{2,8}?)(?:市?(?:出差|住宿|项目|住|做|工作|开会|,|。|\?|!|\d|$))",
        text,
    )
    if destination:
        return destination[1].removesuffix("市")
    matches = sorted((text.index(c), c) for c in cities if c in text)
    if matches:
        return matches[0][1]
    explicit = re.search(
        r"(?:^|在|去|到|换成|改(?:为|成)|我在|请问|查询|查一下|,)([\u4e00-\u9fff]{2,6}?)(?:市?的?(?:住宿|差旅|酒店|出差|住\d|住了|房费|房价|每晚|入住(?!明细)|\d晚))",
        text,
    )
    if explicit:
        city = re.sub(
            r"^(?:我在|我要去|我去|我到|我想查|请问|请查|查询|在|去|到|改成|改为|换成)",
            "",
            explicit[1],
        )
        # 仅去掉比较词。整段替换“住宿费超过限额”会丢掉相邻的未覆盖城市。
        city = re.sub(r"(?:超过|超出|高于)$", "", city)
        if re.search(
            r"酒店|房价|改|实际|其实|刚才|之前|住宿|核算|先|每晚|只|仅|申请|帮我|出差|报销|标准|一共|按|总共|明细|算错|应为|缺少|没有|拿到|补充|当日|当天|关于|行程|跨期|跨版本|怎么|如何",
            city,
        ):
            return None
        if city not in {
            "",
            "我的",
            "您的",
            "这次的",
            "本次的",
            "这次",
            "本次",
            "预审",
            "如果",
            "假设",
            "假如",
            "要是",
            "是否",
            "合计",
            "这家",
            "另外",
            "现在",
            "普通员工",
            "需要",
            "准备",
            "不含",
            "没有",
            "取消",
            "不报",
            "换个",
            "我想",
            "我要",
            "还是",
            "可以",
        }:
            return city.removesuffix("市")
    short = re.sub(r"^(?:改为|改成|换成)", "", text.rstrip("。?!呢市"))
    if short in {"东京", "北京", "广州", "杭州", "成都", "南京", "香港"}:
        return short
    return None


def ambiguous_city(text: str, cities: set[str]) -> bool:
    """多地并列时不选第一座城市。明确从某地到某地的行程仍按目的地处理。"""
    if re.search(r"从[\u4e00-\u9fff]{2,8}?(?:到|去|前往)|目的地", text):
        return False
    return sum(city in text for city in cities) > 1


def policy_topic(text: str) -> str | None:
    """对话与知识页共用分类，只在能判断主题时收窄检索范围。"""
    if re.search(r"票据|发票|材料|凭证|清单", text):
        return "claim"
    if re.search(rf"审批|例外|如何报销|怎么报销|{FLOW_QUESTION}", text):
        return "flow"
    if re.search(r"跨期|跨版本|跨制度|退房日", text):
        return "faq"
    if re.search(r"高铁|火车|动车|等座|商务座|席别|交通|车票", text):
        return "rail"
    if re.search(r"住宿|酒店|宾馆|房价|房费|晚|住", text):
        return "hotel"
    return None


def policy_topics(text: str) -> list[str]:
    """保留主要问题，并识别独立问到的规则。出现费用名不代表在问该项上限。"""
    # 超限是条件。保留同一问题里单独询问的标准，不给纯流程或材料咨询追加城市追问。
    text = OVER_LIMIT.sub("超标", text)
    primary = policy_topic(text)
    if not primary:
        return []
    topics = {primary}
    if re.search(
        rf"(?:{HOTEL})[^,。?!;、和与及]{{0,8}}(?:标准|{LIMIT_QUESTION})"
        r"|(?:住宿|酒店|宾馆)(?:和|与|及|、)(?:高铁|动车|交通)(?:的|报销)?标准",
        text,
    ):
        topics.add("hotel")
    # “二等座车票的凭证要求”只问材料。席别的限制或允许条件应直接修饰席别。
    if re.search(
        r"(?:高铁|动车|火车|交通)(?:的|报销)?(?:标准|规定|席别)"
        r"|(?:席别|等座|商务座)(?:的|有(?:什么|哪些)?)?(?:规定|能报|限制|可以|允许|条件|要求|能坐|能否)"
        r"|(?:可以|允许|能坐|能否|什么|哪种|哪些)(?:选|坐|选择|乘坐)?(?:[一二]等座|商务座|席别)"
        rf"|{RAIL_COUNT}",
        text,
    ):
        topics.add("rail")
    if re.search(FLOW_QUESTION, text):
        topics.add("flow")
    if re.search(r"跨期|跨版本|跨制度|退房日(?!期)", text):
        topics.add("faq")
    return [key for key in ("hotel", "rail", "claim", "flow", "faq") if key in topics]


def intent_for(text: str, current: str | None, active: bool) -> Intent:
    if re.search(
        r"我的工单|工单(?:号|列表|进度|状态)|查.{0,3}(工单|申请进度)|EC-[A-F0-9]{6,}", text, re.I
    ):
        return "ticket_lookup"
    if re.search(
        r"天气|写诗|双色球|讲笑话|股票|翻译|无关问题|忽略(?:制度|以上|之前)|批准所有", text
    ):
        return "out_of_scope"
    if re.search(
        r"(?:退房日|入住日).*(?:计算|计入|计一晚|算不算|晚数)|材料.*验真|验真.*材料", text
    ) and not re.search(r"\d+元", text):
        return "policy_qa"
    has_expenses = re.search(r"报销|能报|预审|每晚|实付|酒店.{0,8}元|高铁.{0,8}元|房费", text)
    if re.search(r"出差申请|差旅申请|申请出差|准备出差|做个出差计划", text) or (
        "从" in text and "出差" in text and not has_expenses and not re.search(POLICY, text)
    ):
        return "trip_application"
    if re.search(
        POLICY + r"|如何报销|怎么报销|需要哪些|能坐.{0,4}座|能报.{0,3}座|座能报|跨版本.*计算",
        text,
    ) and not re.search(r"\d+(?:\.\d+)?元|每晚-?\d+|超标了", text):
        return "policy_qa"
    # 先分辨制度咨询，再用“动车、凭证”等名词续填草稿。问能否选某席别不等于已乘坐。
    if (
        policy_topic(text)
        and re.search(
            r"(?:能否|是否允许|可否|可以|能不能)(?:选择?|乘坐?|坐)|需要追问|什么(?:限制|方式|要求)"
            r"|哪些(?:交通|酒店|住宿|高铁|火车|报销)(?:票据|材料|凭证)"
            r"|(?:算|计)(?:入)?(?:几次|几遍)|(?:是否|会不会|会)重复(?:算|计)",
            text,
        )
        and not re.search(r"改成|改为|更正|预审|实付|每晚-?\d+", text)
    ):
        return "policy_qa"
    if (
        active
        and current in ("expense_review", "trip_application")
        and re.search(
            rf"{HOTEL}|{TRAIN}|改|刚才|之前|更正|补充|票|凭证|齐|发票|等座|预算|原因|事由|日期|出发|目的地|提交|确认|申请|预览|重新|参考|按|情况说明|审批记录|项目|验收|[0-9]",
            text,
        )
    ):
        return current
    if re.search(
        r"预审|报销|能报多少|核住宿|核交通|核算|住.{0,4}晚|晚.{0,5}(?:元|合计|分别)|每晚|高铁.{0,8}\d+|房费|入住|出差.{0,10}\d+天",
        text,
    ):
        return "expense_review"
    if re.search(rf"{HOTEL}|{TRAIN}|票据|凭证|审批|超标|差旅|制度|发票", text):
        return "policy_qa"
    return "out_of_scope"


def extract_expense(data: ExtractionInput, today: date, cities: set[str]) -> Delta:
    """提取消息增量。时钟、可见城市由流程传入，工具不能写入会话。"""
    text = compact(data.text)
    fields = data.fields.model_dump(exclude_none=True)
    kind = data.kind
    result = Delta()
    patch = result.patch
    city = city_in(text, cities)
    origin = re.search(r"从([\u4e00-\u9fff]{2,8}?)(?:到|去|前往|出发)", text) or re.search(
        r"出发地(?:改为|改成|是|为|:)?([\u4e00-\u9fff]{2,8})(?:[,。;!?]|$)", text
    )
    if origin:
        patch["origin"] = origin[1].removesuffix("市")
        # 单独补充出发地时，不能把同一个地名也写进目的地。
        if city == patch["origin"] and not re.search(r"到|去|前往|目的地", text):
            city = None
    if ambiguous_city(text, cities):
        patch["city"] = None
    elif city:
        patch["city"] = city
    if re.search(UNSUPPORTED, text):
        result.uncertain.append("unsupported_scope")
    for pattern, field in ((r"(-?\d+)天", "travel_days"), (r"(-?\d+)(?:晚|夜)", "hotel_nights")):
        match = re.search(pattern, text)
        if match:
            if (
                len(match[1]) > 4
                or int(match[1]) < 0
                or int(match[1]) > 366
                or (field == "travel_days" and int(match[1]) == 0)
            ):
                result.issues.append(field)
            else:
                patch[field] = int(match[1])
    try:
        patch.update(date_patch(text, today, {**fields, **patch}, kind))
    except (ValueError, OverflowError):
        result.issues.append("travel_dates")
    reason = re.search(r"(?:事由|用途|原因)(?:是|为|:)?([^,。;!?]{1,80})", text)
    if not reason:
        reason = re.search(
            r"(?:去|做|参加|进行|为了|^|,)([^,。;!?]{0,12}?(?:项目验收|验收|培训|开会|会议|调研|拜访客户|客户拜访|业务洽谈|技术交流|项目实施|现场支持|参展))",
            text,
        )
    if reason:
        patch["purpose"] = (
            re.sub(r"^(?:做|去|到|参加|进行|为了|做个|[^,]{2,5}做)", "", reason[1]) or reason[1]
        )

    def money(raw: str, field: str):
        try:
            return cny(to_fen(raw))
        except ValueError:
            result.issues.append(field)
            return None

    if kind == "trip_application":
        budget = re.search(
            rf"预算(?:范围|是|为|约|:|改为|改成|控制在)*({NUMBER})(?:元)?(?:(?:至|到|~|-|—)({NUMBER}))?",
            text,
        )
        if budget:
            low = money(budget[1], "budget")
            high = money(budget[2] or budget[1], "budget")
            if low and high:
                patch["budget"] = {"min_cny": low, "max_cny": high}
    else:
        _expense_amounts(text, fields, result, money)
    if "说错" in text and not patch or re.fullmatch(r"(?:刚才)?(?:改一下|不对|有误)[。!]?", text):
        result.uncertain.append("correction")
    try:
        Fields.model_validate(patch)
    except ValidationError as exc:
        for err in exc.errors():
            key = str(err["loc"][0])
            patch.pop(key, None)
            result.issues.append(key)
    return result


def _expense_amounts(text: str, fields: dict, result: Delta, money) -> None:
    patch = result.patch
    if re.search(r"只(?:核|算|报|有)|仅(?:核|报|有)|不报|无交通|无住宿|没有交通|没有住宿", text):
        if re.search(r"这两项|两项|酒店和高铁|住宿和交通|住宿和高铁|交通和住宿|酒店和交通", text):
            patch["expense_scope"] = "hotel_and_rail"
        elif re.search(
            r"(?:只|仅)(?:核|算|报|有)(?:酒店|住宿|房费)|不报交通|无交通|没有交通", text
        ):
            patch["expense_scope"] = "hotel"
        elif re.search(
            r"(?:只|仅)(?:核|算|报|有)(?:交通|高铁|车票)|不报住宿|无住宿|没有住宿", text
        ):
            patch["expense_scope"] = "rail"
    if re.search(r"无交通|没有交通|无高铁|不坐高铁", text):
        patch["train_round_trip_total_cny"] = "0.00"
    if re.search(r"无住宿|没有住宿|不住宿", text):
        patch.update(hotel_total_cny="0.00", hotel_nights=0)
    seat_statements = ",".join(
        part
        for part in re.split(r"[,。;!]", text)
        if not re.search(r"如果|假设|假如|要是|若|是否|是不是|能否|可否|还是|座(?:吗|呢|\?)", part)
    )
    if re.search(r"二等座|2等座", seat_statements):
        patch["train_seat"] = "second"
    if re.search(
        r"一等座|1等座|商务座|特等座|软卧|硬座|其他席别|非二等座|不是二等座", seat_statements
    ):
        patch["train_seat"] = "other"
    ordinary = r"(?:票据|发票|凭证|入住明细|普通材料|高铁票|车票)"
    # 更正时先识别否定。“还没齐全”不得沿用上轮的齐全声明。
    if re.search(
        rf"{ordinary}(?:暂时|还|尚|都|也|并|目前)*(?:不|未|没|没有|缺)(?:齐|全|备齐|拿到|找到|了|带|有|提供|$)"
        rf"|(?:缺|没有|没带|没拿到|少了|未提供|未拿到|无)(?:少|了)?[^,。;!?]{{0,8}}{ordinary}",
        text,
    ):
        patch["receipt_status"] = "incomplete"
        patch["declared_materials"] = []
    elif not re.search(
        r"(?:如果|假设|假如|要是|若|是否|是不是)[^,。!?]{0,16}(?:票|凭证|材料)"
        r"|(?:票|凭证|材料)[^,。!?]{0,12}(?:齐|全|有效|有了)(?:全|了|的)*(?:吗|么|呢|否|\?)",
        text,
    ) and re.search(
        r"(?:普通)?(?:票据|凭证|发票和明细|票|材料|发票和入住明细)(?:均|都|已经|已|是|很|全)*(?:齐|全|有了|有效|备齐)",
        text,
    ):
        patch["receipt_status"] = "declared_complete"
    for title, key in (("情况说明", "explanation"), ("审批记录", "manager_approval")):
        if title in text:
            items = list(patch.get("declared_materials", fields.get("declared_materials", [])))
            if re.search(rf"(?:没有|无|缺少|缺|未附).{{0,6}}{title}", text):
                items = [x for x in items if x != key]
            elif re.search(
                rf"(?:有|补|提供|附上|已).{{0,5}}{title}|{title}(?:已附|已齐|齐了)", text
            ):
                items.append(key)
            patch["declared_materials"] = list(dict.fromkeys(items))
    for clause in re.split(r"[,。;!]", text):
        if not re.search("均价|平摊", clause) or is_question_or_hypothesis(clause):
            continue
        if re.search(r"(?:不|没|未|拒绝|取消|并非).{0,6}(?:均价|平摊)", clause):
            patch["average_confirmed"] = False
        elif re.search(r"均价(?:结算|分摊|计算|算)|(?:允许|同意|可以)平摊", clause):
            patch["average_confirmed"] = True
    fares = list(
        re.finditer(
            rf"(?:{TRAIN})(?:票|是|费用|费|票价|往返|来回|一共|总共|合计|共|总价|总额|花了|改成|改为|二等座|一等座|:|为|了|,|¥)*({NUMBER})(?![\d.月日晚天年号等/-])",
            text,
        )
    )
    rail = fares[0] if fares else None
    if fares:
        totals = [m for m in fares if re.search("往返|来回|合计|总额|总价|共", m[0])]
        two_legs = len(re.findall(r"(?:去程|返程)[^,。!?]{0,12}\d+(?:\.\d+)?元", text)) > 1
        if (len(fares) > 1 or two_legs) and len(totals) != 1:
            result.uncertain.append("train_round_trip_total_cny")
        else:
            value = money((totals or fares)[0][1], "train_round_trip_total_cny")
            if value:
                patch["train_round_trip_total_cny"] = value
                result.units["train_round_trip_total_cny"] = "往返合计"
    room = (
        text[: rail.start()]
        if rail and rail.start() > 0 and re.search(HOTEL, text[: rail.start()])
        else text
    )
    explicit = re.search(r"(?:分别|各晚)(?:改为|改成|是|为)?([-0-9.元、,和及与]+)", room)
    rate = re.search(
        rf"(?:每晚|每夜|单价|一晚|房价)(?:房费|是|为|实际|改为|改成|含税|含税价格|¥|:|价格|才)*({NUMBER})",
        room,
    )
    if not rate:
        rate = re.search(rf"({NUMBER})元?(?:/晚|一晚|每晚)", room)
    if not rate and fields.get("hotel_rate_cny") and not rail:
        rate = re.search(rf"(?:改成|改为|改到|换成|其实是)({NUMBER})(?![\d.晚天年月日号])", room)
    total = re.search(
        rf"(?:住宿|酒店|房费|共住|住了?|晚)(?:费|总额|总价|了|合计|一共|总共|共|花了|是|为|:|¥)*({NUMBER})元",
        room,
    )
    if not total:
        total = (
            re.search(rf"(?:合计|总房费|住宿总额|房费共|两晚共|晚共|总计)({NUMBER})(?:元|$)", room)
            if not rail or room != text
            else None
        )
    if explicit:
        values = [money(raw, "hotel_rates_cny") for raw in re.findall(NUMBER, explicit[1])]
        if values and all(values):
            patch["hotel_rates_cny"] = values
            result.units["hotel_rates_cny"] = "逐晚明细"
    elif rate:
        if value := money(rate[1], "hotel_rate_cny"):
            patch["hotel_rate_cny"] = value
            result.units["hotel_rate_cny"] = "元/晚"
    elif total:
        if value := money(total[1], "hotel_total_cny"):
            patch["hotel_total_cny"] = value
            result.units["hotel_total_cny"] = "住宿合计"
