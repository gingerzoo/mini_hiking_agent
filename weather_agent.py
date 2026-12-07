import json
from urllib.error import URLError

from search_chunks import request_deepseek_message
from weather_tools import get_current_weather

from datetime import date
WEATHER_TOOL = {
    "type": "function",
    "function": {
        "name": "get_current_weather",
        "description": "查询杭州市区当前的气温和数据时间。",
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "用户要查询的城市名称"}
            },
            "required": ["city"],
            "additionalProperties": False,
        },
    },
}

def answer_weather(question: str) -> str:
    """根据用户的问题查询杭州当前气温，或说明还需要哪些信息。"""
    if "杭州" not in question:
        return "当前支持查询杭州市区的气温。你想查哪个地点？"
    messages = [
        {
            "role": "system",
            "content": (
                "你可以查询杭州市区当前气温。地点不明确时先询问城市。"
                "其他城市或未来日期请说明查询范围。"
                "回答气温时依据工具结果，说明地点、数据时间和温度单位。"
            ),
        },
        {"role": "user", "content": question},
    ]
    settings = {
        "model": "deepseek-flash",
        "stream": False,
        "thinking": {"type": "disabled"},
    }

    first = request_deepseek_message({
        **settings,
        "messages": messages,
        "tools": [WEATHER_TOOL],
    })
    calls = first.get("tool_calls") or []

    if not calls:
        return first["content"]  #如果没有调用天气工具，直接返回模型的回答

    if len(calls) != 1:
        raise ValueError("当前天气查询只支持一次工具调用")  

    call = calls[0] 
    if call["function"]["name"] != "get_current_weather":
        raise ValueError("模型请求了未注册的天气工具")

    args = json.loads(call["function"]["arguments"])
    if not isinstance(args, dict) or not isinstance(args.get("city"), str):
        raise ValueError("天气工具需要字符串类型的 city 参数")

    try:
        weather = get_current_weather(city=args["city"])
    except ValueError as exc:
        return str(exc)
    except (URLError, TimeoutError):
        return "暂时无法连接天气服务，请稍后再试。"

    messages.append(first)
    messages.append({
        "role": "tool",
        "tool_call_id": call["id"],
        "content": json.dumps(weather, ensure_ascii=False),
    })
    final = request_deepseek_message({**settings, "messages": messages})
    return final["content"]

def extract_weather_query(question: str, reference_date: date) -> dict:
    """提取地点、查询类型和单日日期。"""
    tool = {
        "type": "function",
        "function": {
            "name": "extract_weather_query",
            "description": "记录用户天气问题中的地点和时间范围。",
            "parameters": {
                "type": "object",
                "properties": {
                    "location": {"type": ["string", "null"]},
                    "time_scope": {
                        "type": "string",
                        "enum": ["current", "single_day", "clarify"],
                    },
                    "target_date": {"type": ["string", "null"]},
                },
                "required": ["location", "time_scope", "target_date"],
                "additionalProperties": False,
            },
        },
    }

    message = request_deepseek_message({
        "model": "deepseek-flash",
        "stream": False,
        "thinking": {"type": "disabled"},
        "messages": [
            {
                "role": "system",
                "content": (
                    f"用户查询地点的参考日期是 {reference_date.isoformat()}。"
                    "调用 extract_weather_query 提取天气查询参数。"
                    "location 只能填写用户原话中的明确地点，省略地点或只说那里时填 null。"
                    "询问当前天气或未指定时间时，time_scope 填 current，target_date 填 null。"
                    "能确定为单个日期时，time_scope 填 single_day，"
                    "target_date 填 YYYY-MM-DD。相对日期按参考日期计算。"
                    "日期不明确，或用户给的是整个月、季节或多天时，"
                    "time_scope 填 clarify，target_date 填 null。"
                ),
            },
            {"role": "user", "content": question},
        ],
        "tools": [tool],
    })

    calls = message.get("tool_calls") or []
    if len(calls) != 1 or calls[0]["function"]["name"] != "extract_weather_query":
        raise ValueError("未取得有效的天气查询参数")

    args = json.loads(calls[0]["function"]["arguments"])
    location = args["location"]
    if location is not None and (
        not isinstance(location, str) or not location.strip() or location not in question
    ):
        raise ValueError("天气地点必须来自用户原话")
    
    scope = args["time_scope"]
    target_date = args["target_date"]

    if scope == "single_day":
        if not isinstance(target_date, str):
            raise ValueError("单日天气查询需要具体日期")

        parsed_date = date.fromisoformat(target_date)
        if parsed_date.isoformat() != target_date:
            raise ValueError("天气日期必须使用 YYYY-MM-DD 格式")

    elif scope not in ("current", "clarify") or target_date is not None:
        raise ValueError("天气查询类型和日期不匹配")

    return args