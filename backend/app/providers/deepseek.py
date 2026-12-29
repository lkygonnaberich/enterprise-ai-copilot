"""只对 DeepSeek 官方 Chat Completions 做协议转换，不改变工具权限和业务校验。"""

import json

from ..core import encode

JSON_RULE = (
    "\n仅输出一个符合最后一条消息中 output_schema 的 JSON 对象，不要代码围栏或解释。"
    "format_example 只示范结构，请根据输入独立取值，未提供的可选字段不要猜测。"
)


def _example(schema: dict) -> dict:
    example = {}
    for name in schema.get("required", []):
        spec = schema["properties"][name]
        if spec.get("enum"):
            example[name] = spec["enum"][0]
        elif spec.get("type") == "array":
            example[name] = []
        else:
            example[name] = "示例文本"
    return example


def prepare(payload: dict) -> dict:
    # 必选工具与思考模式不兼容。工具历史由工作流保管，不在原消息上追加格式要求。
    body = {**payload, "thinking": {"type": "disabled"}}
    fmt = body.get("response_format", {})
    if fmt.get("type") != "json_schema":
        return body
    schema = fmt["json_schema"]["schema"]
    messages = list(body["messages"])
    first, last = messages[0], messages[-1]
    if first["role"] != "system" or last["role"] != "user":
        raise ValueError("结构化输出缺少系统或用户消息")
    data = json.loads(last["content"])
    # 枚举值可能来自条款或任务，只能放在数据区，不能拼进系统指令。
    data.update(output_schema=schema, format_example=_example(schema))
    messages[0] = {**first, "content": first["content"] + JSON_RULE}
    messages[-1] = {**last, "content": encode(data)}
    return {**body, "messages": messages, "response_format": {"type": "json_object"}}


def http_error(status: int) -> str:
    # 不向前端或日志转发供应商的错误正文、请求头或地址。
    reason = {
        400: "请求格式不兼容，请检查模型和参数",
        401: "认证失败，请检查 API Key",
        402: "账户余额不足",
        403: "当前凭据没有访问权限",
        404: "接口或模型不可用",
        422: "请求参数有误",
        429: "请求达到限额，请稍后重试",
        500: "服务异常",
        503: "服务繁忙，请稍后重试",
        504: "网关超时",
    }.get(status, "服务未返回可用响应")
    return f"DeepSeek {status} {reason}"


def response_error(result: dict, *, tool: bool) -> str | None:
    choices = result.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        return "DeepSeek 返回结构无效"
    choice = choices[0]
    message = choice.get("message")
    if not isinstance(message, dict):
        return "DeepSeek 返回结构无效"
    message.pop("reasoning_content", None)
    if message.get("server_tool_calls"):
        return "DeepSeek 提出未授权的服务端工具"
    if choice.get("finish_reason") != ("tool_calls" if tool else "stop"):
        return "DeepSeek 未完成预期响应"
    if not tool and (not isinstance(message.get("content"), str) or not message["content"].strip()):
        return "DeepSeek 返回空内容"
    return None
