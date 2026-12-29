"""本轮建议与工具协议。任何模型失败只关闭本轮建议，业务步骤不回放。"""

import re
import time
from collections.abc import Callable

from pydantic import TypeAdapter

from ..core import Config, encode
from ..prompts import ANSWER, EXPRESSION, EXTRACT, INTENT, TOOL, Prompt, Slots, ToolArguments
from ..providers import chat
from ..providers.chat import ProtocolError
from ..schemas.contracts import Id, TaskState
from ..skills.amounts import cny, to_fen
from ..skills.registry import SKILLS
from .dates import is_question_or_hypothesis
from .extract import PRICE_KEYS, UNSUPPORTED, Delta, compact

CALL_ID = TypeAdapter(Id)


class Advisor:
    def __init__(self, config: Config, deadline: float, ensure_active: Callable[[], None]):
        self.provider = chat.make_provider(config)
        self.model = config.llm_model
        self.deadline = deadline
        self.ensure_active = ensure_active
        self.calls: list[dict] = []
        self.history: list[dict] = []
        self.reason: str | None = None
        self.pending: tuple[dict, ToolArguments] | None = None
        self.slots: Slots | None = None
        self.proposed: str | None = None
        self.timeout = config.llm_timeout

    def fail(self, reason: str):
        self.reason = reason + "，已使用本地流程。"
        if self.calls:
            self.calls[-1].update(status="failed", reason=reason)

    def ask(self, prompt: Prompt, *, tool: str | None = None, **data):
        if self.reason:
            return None
        self.ensure_active()
        started = time.monotonic()
        entry = dict(
            prompt=prompt.name,
            version=prompt.version,
            source=self.provider.source,
            model=self.model,
            status="ok",
        )
        self.calls.append(entry)
        try:
            budget = min(self.timeout, self.deadline - started - 0.5)
            if budget <= 0:
                raise TimeoutError
            if len(self.calls) > 11:
                raise ProtocolError("模型调用次数达到上限")
            schema = prompt.output.model_json_schema()
            if prompt == ANSWER:
                schema["properties"]["answer"] = {"type": "string", "enum": data["allowed"]}
                schema["properties"]["clause_id"] = {
                    "type": "string",
                    "enum": [data["evidence"]["clause_id"]],
                }
            payload = {"model": self.model, "temperature": 0, "max_tokens": 256, "stream": False}
            if tool:
                payload["messages"] = self.history + [
                    {"role": "user", "content": SKILLS[tool].label}
                ]
                payload["tools"] = [
                    {
                        "type": "function",
                        "function": {
                            "name": tool,
                            "description": SKILLS[tool].label,
                            "parameters": schema,
                        },
                    }
                ]
                payload["tool_choice"] = "required"
            else:
                messages = prompt.messages(**data)
                if prompt in (ANSWER, EXPRESSION) and len(self.history) > 2:
                    messages = [messages[0], *self.history[1:], messages[-1]]
                payload["messages"] = messages
                payload["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": prompt.name, "schema": schema},
                }
            if len(encode(payload["messages"])) > chat.MAX_MESSAGES:
                raise ProtocolError("模型上下文超过限制")
            response = self.provider.complete(payload, budget)
            if time.monotonic() - started > budget:
                raise TimeoutError
            # 收到携带工具结果的后续请求的响应，才将该轮记为已配对。
            paired_ids = {
                msg["tool_call_id"] for msg in payload["messages"] if msg["role"] == "tool"
            }
            for previous in self.calls:
                if previous.get("tool_call_id") in paired_ids:
                    previous["paired"] = True
            choices = response["choices"]
            if len(choices) != 1 or choices[0].get("finish_reason") in ("length", "content_filter"):
                raise ProtocolError("模型未完成响应")
            message = choices[0]["message"]
            if message.get("role") != "assistant" or message.get("refusal"):
                raise ProtocolError("模型拒绝或返回非助手消息")
            usage = response.get("usage") or {}
            for key in ("prompt_tokens", "completion_tokens"):
                if type(usage.get(key)) is int and 0 <= usage[key] < 10**9:
                    entry[key] = usage[key]
            if tool:
                return self._tool_request(tool, message, entry)
            if message.get("tool_calls") or message.get("function_call"):
                raise ProtocolError("模型提出未授权工具")
            result = prompt.output.model_validate(chat.decode(message["content"]))
            if prompt == ANSWER:
                if (
                    result.answer not in data["allowed"]
                    or result.clause_id != data["evidence"]["clause_id"]
                ):
                    raise ProtocolError("模型回答与依据不符")
            return result
        except TimeoutError:
            self.fail("模型调用超时")
        except ProtocolError as exc:
            self.fail(str(exc))
        except (KeyError, IndexError, ValueError, TypeError, AttributeError, RecursionError):
            self.fail("模型返回结构无效")
        finally:
            entry["duration_ms"] = int((time.monotonic() - started) * 1000)
        return None

    def _tool_request(self, tool: str, message: dict, entry: dict) -> None:
        calls = message.get("tool_calls")
        if not isinstance(calls, list) or len(calls) != 1:
            raise ProtocolError("模型须请求单个工具")
        call = calls[0]
        fn = call["function"]
        if call["type"] != "function" or fn["name"] != tool or not SKILLS[tool].model_allowed:
            raise ProtocolError("模型提出未授权工具")
        call_id = CALL_ID.validate_python(call["id"], strict=True)
        if any(old.get("tool_call_id") == call_id for old in self.calls):
            raise ProtocolError("模型重复使用工具调用编号")
        try:
            args = ToolArguments.model_validate(chat.decode(fn["arguments"]))
        except (ValueError, TypeError, KeyError) as exc:
            raise ProtocolError("模型工具参数不合法") from exc
        entry.update(tool=tool, tool_call_id=call_id, paired=False)
        self.pending = (entry, args)
        self.history.extend(
            [
                {"role": "user", "content": SKILLS[tool].label},
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {"name": tool, "arguments": encode(args.model_dump())},
                        }
                    ],
                },
            ]
        )

    def before(self, tool: str):
        if SKILLS[tool].model_allowed:
            self.ask(TOOL, tool=tool)

    def after(self, tool: str, result: dict, status: str):
        if not self.pending:
            return
        record, args = self.pending
        assert record["tool"] == tool
        visible = {"status": status, "detail": result.get("detail", "")}
        if args.detail == "items":
            for key in (
                "fields",
                "units",
                "known_cny",
                "within_cny",
                "excess_cny",
                "pending_cny",
                "clause_ids",
            ):
                if key in result:
                    visible[key] = result[key]
        self.history.append(
            {"role": "tool", "tool_call_id": record["tool_call_id"], "content": encode(visible)}
        )
        self.pending = None

    def route(self, text: str, state: TaskState):
        self.text = text
        self.current = {
            "intent": state.intent,
            "missing": state.missing[:12],
            "fields": state.confirmed_fields.model_dump(
                include=set(Slots.model_fields), exclude_none=True
            ),
        }
        self.history = TOOL.messages(text=text, current=self.current)
        result = self.ask(INTENT, text=text, current=self.current)
        self.proposed = result.intent if result else None
        return self.proposed

    def extract(self):
        self.slots = self.ask(EXTRACT, text=self.text, current=self.current)

    def assist(self, text: str, delta: Delta, cities: set[str]) -> None:
        """只扩充能逐项定位原文、并且不会覆盖本地识别或解除疑义的字段。"""
        if not self.slots or self.reason or delta.uncertain or delta.issues:
            return
        if is_question_or_hypothesis(text) or re.search(
            UNSUPPORTED + r"|不|没|否|取消|作废|退费|合计|总计|之前", text
        ):
            return
        proposal = self.slots.model_dump(exclude_none=True)
        if (city := proposal.get("city")) and city in cities and city not in delta.patch.values():
            if re.fullmatch(rf"(?:此行抵达|此行前往|目的城市是){city}市?[。!]?", text):
                delta.patch.setdefault("city", city)
        nights = proposal.get("hotel_nights")
        if nights and re.fullmatch(rf"(?:客房订了|留宿|过夜){nights}夜[。!]?", text):
            delta.patch.setdefault("hotel_nights", nights)
        # 无相应单位的数字、合计、多个金额和受限币种一律不采纳。
        if len(re.findall(r"\d+(?:\.\d+)?", text)) != 1:
            return
        for key, pattern in [
            (
                "hotel_rate_cny",
                r"(?:客房|房间|旅馆)(?:每夜|单夜)(?:花了|实付|收取|是)?(\d{1,8}(?:\.\d\d?)?)元",
            ),
            (
                "train_round_trip_total_cny",
                r"(?:动车|高铁)(?:来回|去回)(?:实付|花了)(\d{1,8}(?:\.\d\d?)?)元",
            ),
        ]:
            match = re.fullmatch(pattern + r"[。!]?", compact(text))
            if key == "hotel_rate_cny" and set(PRICE_KEYS).intersection(delta.patch):
                continue
            if match and proposal.get(key) == cny(to_fen(match[1])):
                delta.patch.setdefault(key, proposal[key])
                delta.units[key] = "每晚" if key == "hotel_rate_cny" else "往返合计"

    def express(self, reply):
        if self.reason:
            return
        if any(c.source_path.startswith("uploads/") for c in reply.citations):
            self.ask(
                EXPRESSION, status=reply.status, missing=[], result="已按权限返回参考资料原文。"
            )
            return
        if (
            reply.intent == "policy_qa"
            and reply.status == "completed"
            and len(reply.citations) == 1
        ):
            cite = reply.citations[0]
            body, separator, source = reply.text.rpartition("\n")
            if not separator:
                body = reply.text
            # 资料文本仅可作为引用显示，不能被改写成有财务效力的结论。
            allowed = [body, "按本次适用条款，" + body]
            result = self.ask(
                ANSWER,
                question=self.text,
                evidence={
                    "clause_id": cite.clause_id,
                    "as_of": cite.as_of,
                    "version": cite.version,
                    "quote": cite.excerpt[:900],
                },
                allowed=allowed,
            )
            if result:
                reply.text = result.answer + separator + source
        else:
            result = self.ask(
                EXPRESSION, status=reply.status, missing=reply.missing[:12], result=reply.text[:500]
            )
            if (
                result
                and result.style == "steps"
                and reply.question
                and reply.text != reply.question
            ):
                if reply.text.endswith(reply.question):
                    reply.text = (
                        reply.text.removesuffix(reply.question).rstrip()
                        + "\n下一步请补充\n"
                        + reply.question
                    )
