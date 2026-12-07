from typing import Literal, NotRequired, TypedDict
from urllib.error import URLError
import json

from langgraph.graph import END, START, StateGraph

from langgraph.runtime import Runtime
from sqlalchemy.engine import Engine

from routes import ROUTE_IDS, ROUTE_WEATHER_POINTS
from search_chunks import answer_question, call_deepseek

from search_chunks import PLACE_HANDBOOKS, answer_question, call_deepseek

from backpack_tools import GearItem, get_backpack
from gear_check import compare_gear

from backpack_tools import get_backpack

from handbook_tools import load_published_requirements
import re
from typing import Literal, NotRequired, TypedDict

from langgraph.checkpoint.memory import InMemorySaver

from datetime import date, datetime
from zoneinfo import ZoneInfo

from weather_agent import extract_weather_query
from weather_tools import get_daily_weather, get_weather_at, search_locations
from search_chunks import request_deepseek_message

TripIntent = Literal["handbook", "gear_plan", "weather"]

class TripState(TypedDict):
    question: str
    intent: NotRequired[TripIntent]
    handbook_slug: NotRequired[str | None]
    response: NotRequired[str]
    gear_result: NotRequired[dict[str, list[str]]]
    pending_gear_question: NotRequired[str | None] #问题缺月份
    pending_gear_field: NotRequired[Literal["month", "place"] | None] 
    pending_weather_question: NotRequired[str | None]
    pending_weather_locations: NotRequired[list[dict]]
    gear_result: NotRequired[dict[str, list[str]] | None]
    active_route_id: NotRequired[str]
    selected_location_id: NotRequired[int | None]
    pending_weather_query: NotRequired[dict | None]

class TripContext(TypedDict):
    engine: Engine
    user_id: NotRequired[str]


def classify_intent_node(state: TripState) -> dict[str, object]:
    """判断本轮是在问手册，还是要按个人背包规划装备。"""

    if state.get("selected_location_id") is not None:
        return {"intent": "weather", "gear_result": None}

    question = state["question"].strip()
    pending_question = state.get("pending_gear_question")
    pending_field = state.get("pending_gear_field")
    short_reply = question.rstrip("。！？!?").strip()

    pending_weather = state.get("pending_weather_question")
    if pending_weather and short_reply in ("杭州", "杭州市"):
        return {
            "intent": "weather",
            "question": f"{pending_weather}\n用户补充的地点：{short_reply}",
            "pending_weather_question": None,
            "gear_result": None,
        }


    is_month_reply = (
        pending_field == "month"
        and re.fullmatch(r"[\d一二三四五六七八九十]+月", short_reply)
        and extract_month(short_reply) is not None
    )
    is_place_reply = (
        pending_field == "place"
        and short_reply in PLACE_HANDBOOKS
    )

    if pending_question and (is_month_reply or is_place_reply):
        return {
            "intent": "gear_plan",
            "question": f"{pending_question}\n用户补充：{short_reply}",
            "pending_gear_question": None,
            "pending_gear_field": None,
            "gear_result": None,
            "pending_weather_question": None,
        }

    
    route_names = "、".join(ROUTE_IDS)
    message = request_deepseek_message({
        "model": "deepseek-flash",
        "stream": False,
        "thinking": {"type": "disabled"},
        "response_format": {"type": "json_object"},
        "max_tokens": 256,
        "messages": [
            {
                "role": "system",
                "content": (
                    "返回一个 JSON 对象，包含 intent 和 selected_route。"
                    '示例：{"intent":"handbook","selected_route":"松岚步道"}。'
                    "查个人背包时 intent 为 gear_plan，查天气时为 weather，"
                    "查手册、设施或单纯表达行程选择时为 handbook。"
                    f"已知路线有：{route_names}。"
                    "用户明确表示自己计划走、决定走或改走某条路线时，"
                    "selected_route 填该路线的完整名称。"
                    "只询问、比较、提到路过、否定或尚未决定时，填 null。"
                    "如果用户明确说从一条路线改走另一条，填改走后的路线。"
                ),
            },
            {"role": "user", "content": question},
        ],
    })

    print("classify_intent_node response:", message)

    data = json.loads(message.get("content") or "{}")
    intent = data.get("intent")
    if intent not in ("handbook", "gear_plan", "weather"):
        raise ValueError("模型返回了无法识别的意图")

    update: dict[str, object] = {
        "intent": intent,
        "pending_gear_question": None,
        "pending_gear_field": None,
        "gear_result": None,
        "pending_weather_question": None,
        "pending_weather_locations": [],
    }

    route_name = data.get("selected_route")
    if (
        isinstance(route_name, str)
        and route_name in ROUTE_IDS
        and route_name in question
    ):
        update["active_route_id"] = ROUTE_IDS[route_name]

    return update


def choose_next(state: TripState) -> TripIntent:
    """根据当前状态里的意图选择下一个节点。"""
    return state["intent"]


def handbook_node(
    state: TripState, runtime: Runtime[TripContext]
) -> dict[str, str]:
    """调用手册检索与问答流程，返回带引用的回答。"""
    engine = runtime.context["engine"]
    answer = answer_question(state["question"], engine)
    return {"response": answer}


def gear_plan_node(
        state: TripState, runtime: Runtime[TripContext]
) -> dict[str, str | None]:
    """确认过夜地点，或请用户补充信息。"""
    question = state["question"]
    places = [place for place in PLACE_HANDBOOKS if place in question]

    if not places:
        return {
            "handbook_slug": None,
            "pending_gear_question": question,
            "pending_gear_field": "place",
            "response": "你计划在哪个山屋或营地过夜？请告诉我具体地点。",
        }

    if len(places) != 1:
        return {
            "handbook_slug": None,
            "pending_gear_question": question,
            "pending_gear_field": "place",
            "response": "你计划在哪个山屋或营地过夜？请告诉我具体地点。",
        }

    place = places[0]
    slug, route = PLACE_HANDBOOKS[place]

    if any(name in question and name != route for name in ("松岚", "竹溪")):
        return {
            "handbook_slug": None,
            "pending_gear_question": question,
            "pending_gear_field": "place",
            "response": f"{place}的手册对应{route}步道。请确认你要走的路线或过夜地点。",
        }

    context = runtime.context or {}
    user_id = context.get("user_id")
    engine = context.get("engine")
  

    if user_id is None or engine is None:
        return {
            "handbook_slug": slug,
            "pending_gear_question": question,
            "pending_gear_field": "place",
            "response": "已确认过夜地点，请先选择要核对的背包。",
        }

    month = extract_month(question)   
    if month is None:
        return {
            "handbook_slug": slug,
            "pending_gear_question": question,
            "pending_gear_field": "month",
            "response": "请告诉我你计划几月在这里过夜，方便按当月规则核对装备。",
        }

    requirements = load_published_requirements(slug, month, engine)
    if requirements is None:
        return {
            "handbook_slug": slug,
            "response": f"当前发布的{place}手册没有可用于核对的{month}月装备规则。",
        }

    backpack = get_backpack(user_id, engine)
    if backpack is None:
        return {
            "handbook_slug": slug,
            "response": "找不到你的背包记录，请先录入装备。",
        }

    result = compare_gear(backpack, requirements)
    print("核对结果------", result)
    return {
        "handbook_slug": slug,
        "gear_result": result,
        "response": (
            f"{place}装备核对结果：已具备 {result['have']}，"
            f"需补充 {result['need']}，待确认 {result['unknown']}。"
        ),
    }

def extract_month(question: str) -> int | None:
    """只有问题明确提到一个月份时，才返回月份。"""
    chinese_months = (
        "一", "二", "三", "四", "五", "六",
        "七", "八", "九", "十", "十一", "十二",
    )
    month_numbers = {
        name: number for number, name in enumerate(chinese_months, start=1)
    }
    matches = re.findall(
        r"(?<![\d一二三四五六七八九十])"
        r"(1[0-2]|[1-9]|十[一二]?|[一二三四五六七八九])月",
        question,
    )
    months = {
        int(match) if match.isdigit() else month_numbers[match]
        for match in matches
    }
    return next(iter(months)) if len(months) == 1 else None


def weather_node(state: TripState) -> dict[str, object]:
    """确定地点和日期，再查询当前天气或单日天气。"""
    question = state["question"]
    update: dict[str, object] = {
        "pending_weather_question": None,
        "pending_weather_locations": [],
        "selected_location_id": None,
        "pending_weather_query": None,
    }

    try:
       
        selected_id = state.get("selected_location_id")
        if selected_id is not None:
            query = state.get("pending_weather_query")
            candidates = state.get("pending_weather_locations", [])

            if query is None or not candidates:
                return {**update, "response": "请先提问，获取一组地点候选。"}

            point = next(
                (place for place in candidates if place["id"] == selected_id),
                None,
            )
            if point is None:
                return {
                    "response": "这个地点不在当前候选列表里，请重新选择。",
                    "selected_location_id": None,
                }

            label = " · ".join(
                point[key]
                for key in ("name", "admin1", "country")
                if point.get(key)
            )

        else:
            reference_date = datetime.now(ZoneInfo("Asia/Shanghai")).date()
            query = extract_weather_query(question, reference_date)
    
            if query["time_scope"] == "clarify":
                return {**update, "response": "你想查询哪一天的天气？"}
    
            location = query["location"]
            if location is None:
                route_id = state.get("active_route_id")
                point = ROUTE_WEATHER_POINTS.get(route_id) if route_id else None
                if point is None:
                    return {
                        **update,
                        "response": "你想查哪个地点的天气？",
                        "pending_weather_question": question,
                    }
                label = point["label"]
            else:
                candidates = search_locations(location)
                if not candidates:
                    return {
                        **update,
                        "response": f"没有找到“{location}”。请提供更完整的地名。",
                    }
                if len(candidates) > 1:
                    return {
                        **update,
                        "response": f"找到了多个与“{location}”匹配的地点，请选择一个。",
                        "pending_weather_question": question,
                        "pending_weather_locations": candidates,
                        "pending_weather_query": query,
                    }
                point = candidates[0]
                label = " · ".join(
                    point[key] for key in ("name", "admin1", "country")
                    if point.get(key)
                )
        

        latitude = point["latitude"]
        longitude = point["longitude"]

        if query["time_scope"] == "current":
            weather = get_weather_at(latitude, longitude)
            return {
                **update,
                "response": (
                    f"{label}当前气温为 {weather['temperature']}{weather['unit']}，"
                    f"数据时间为 {weather['time']}（{weather['timezone']}）。"
                ),
            }

        target_date = date.fromisoformat(query["target_date"])
        daily = get_daily_weather(
            latitude, longitude, target_date, point["timezone"]
        )
        return {
            **update,
            "response": (
                f"{label}在 {daily['date']} 的{daily['source']}显示，"
                f"气温为 {daily['min_temperature']}～{daily['max_temperature']}"
                f"{daily['temperature_unit']}，"
                f"日降水量为 {daily['precipitation']}{daily['precipitation_unit']}。"
                f"日期按 {daily['timezone']} 计算。"
            ),
        }
    except (URLError, TimeoutError):
        return {**update, "response": "天气服务暂时不可用，请稍后重试。"}
    except ValueError as exc:
        return {**update, "response": str(exc)}
    except KeyError:
        return {**update, "response": "天气服务返回的信息不完整，请稍后重试。"} 

builder = StateGraph(TripState, context_schema=TripContext)
builder.add_node("classify_intent", classify_intent_node)
builder.add_node("gear_plan", gear_plan_node)
builder.add_node("weather", weather_node)
builder.add_node("handbook", handbook_node)


builder.add_edge(START, "classify_intent")
builder.add_edge("handbook", END)
builder.add_edge("gear_plan", END)
builder.add_edge("weather", END)

builder.add_conditional_edges(
    "classify_intent",
    choose_next,
    {
        "handbook": "handbook",
        "gear_plan": "gear_plan",
        "weather": "weather",
    },
)

trip_graph = builder.compile(checkpointer=InMemorySaver())