import json
import ssl
from urllib.parse import urlencode
from urllib.request import urlopen

import truststore

from datetime import date, datetime
from zoneinfo import ZoneInfo

def search_locations(city: str) -> list[dict]:
    """按地名查询候选地点，返回名称、行政区、经纬度等信息。"""
    city = city.strip()
    if not city:
        return []

    params = {
        "name": city,
        "count": 5,
        "language": "zh",
    }
    url = "https://geocoding-api.open-meteo.com/v1/search?" + urlencode(params)

    tls_context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with urlopen(url, timeout=15, context=tls_context) as response:
        data = json.load(response)

    return data.get("results", [])


def get_weather_at(latitude: float, longitude: float) -> dict:
    """根据已确认的经纬度查询当地气温和数据时间。"""
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m",
        "temperature_unit": "celsius",
        "timezone": "auto",
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urlencode(params)

    tls_context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with urlopen(url, timeout=15, context=tls_context) as response:
        data = json.load(response)

    current = data["current"]
    return {
        "time": current["time"],
        "timezone": data["timezone"],
        "temperature": current["temperature_2m"],
        "unit": data["current_units"]["temperature_2m"],
    }

def get_daily_weather(
    latitude: float,
    longitude: float,
    target_date: date,
    timezone_name: str,
) -> dict[str, object]:
    """查询地点在指定日期的最低温、最高温和日降水量。"""
    today = datetime.now(ZoneInfo(timezone_name)).date()
    days_ahead = (target_date - today).days

    if days_ahead > 15:
        raise ValueError("该日期超出当前预报范围，可以查询往年同期作为参考。")

    if days_ahead < -5:
        endpoint = "https://archive-api.open-meteo.com/v1/archive"
        source = "历史再分析"
    else:
        endpoint = "https://api.open-meteo.com/v1/forecast"
        source = "天气预报" if days_ahead >= 0 else "近期天气资料"

    params = {
        "latitude": latitude,
        "longitude": longitude,
        "start_date": target_date.isoformat(),
        "end_date": target_date.isoformat(),
        "timezone": timezone_name,
        "daily": "temperature_2m_min,temperature_2m_max,precipitation_sum",
    }
    url = endpoint + "?" + urlencode(params)

    tls_context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with urlopen(url, timeout=15, context=tls_context) as response:
        data = json.load(response)

    daily = data["daily"]
    return {
        "date": daily["time"][0],
        "timezone": data["timezone"],
        "source": source,
        "min_temperature": daily["temperature_2m_min"][0],
        "max_temperature": daily["temperature_2m_max"][0],
        "temperature_unit": data["daily_units"]["temperature_2m_max"],
        "precipitation": daily["precipitation_sum"][0],
        "precipitation_unit": data["daily_units"]["precipitation_sum"],
    }


def get_current_weather(city: str) -> dict[str, object]:
    """查询杭州市区的当前气温，返回地点、数据时间和温度单位。"""
    city = city.strip()
    if city not in ("杭州", "杭州市"):
        raise ValueError(f"当前只支持查询杭州，收到的城市是：{city}")

    params = {
        "latitude": 30.27,
        "longitude": 120.15,
        "current": "temperature_2m",
        "temperature_unit": "celsius",
        "timezone": "Asia/Shanghai",
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urlencode(params)

    tls_context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with urlopen(url, timeout=15, context=tls_context) as response:
        data = json.load(response)

    return {
        "city": "杭州",
        "time": data["current"]["time"],
        "timezone": data["timezone"],
        "temperature": data["current"]["temperature_2m"],
        "unit": data["current_units"]["temperature_2m"],
    }