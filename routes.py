from typing import TypedDict


class WeatherPoint(TypedDict):
    label: str
    latitude: float
    longitude: float
    timezone: str

ROUTE_IDS = {
    "松岚步道": "songlan",
    "竹溪步道": "zhuxi",
}

ROUTE_WEATHER_POINTS: dict[str, WeatherPoint] = {
    "songlan": {
        "label": "松岚步道天气参考点（浙江杭州）",
        "latitude": 30.29365,
        "longitude": 120.16142,
        "timezone": "Asia/Shanghai",
    },
}