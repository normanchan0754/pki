import requests
from datetime import datetime


OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"


WEATHER_CODES = {
    0: ("Trời quang", None),
    1: ("Trời khá quang", None),
    2: ("Mây rải rác", None),
    3: ("Nhiều mây", None),

    45: ("Sương mù", None),
    48: ("Sương mù", None),

    51: ("Mưa phùn nhẹ", None),
    53: ("Mưa phùn", None),
    55: ("Mưa phùn lớn", None),

    56: ("Mưa phùn đóng băng", None),
    57: ("Mưa phùn đóng băng", None),

    61: ("Mưa nhẹ", None),
    63: ("Mưa", None),
    65: ("Mưa lớn", None),

    66: ("Mưa đóng băng", None),
    67: ("Mưa đóng băng", None),

    71: ("Tuyết nhẹ", None),
    73: ("Tuyết", None),
    75: ("Tuyết lớn", None),
    77: ("Hạt tuyết", None),

    80: ("Mưa rào", None),
    81: ("Mưa rào", None),
    82: ("Mưa rào lớn", None),

    85: ("Tuyết rào", None),
    86: ("Tuyết rào lớn", None),

    95: ("Dông", None),
    96: ("Dông và mưa đá", None),
    99: ("Dông và mưa đá", None),
}


DAY_NAMES = [
    "Thứ Hai",
    "Thứ Ba",
    "Thứ Tư",
    "Thứ Năm",
    "Thứ Sáu",
    "Thứ Bảy",
    "Chủ Nhật",
]


def get_weather(
    latitude,
    longitude,
    city="Ho Chi Minh City",
):

    params = {
        "latitude": latitude,
        "longitude": longitude,

        "current": (
            "temperature_2m,"
            "apparent_temperature,"
            "relative_humidity_2m,"
            "wind_speed_10m,"
            "wind_direction_10m,"
            "precipitation,"
            "weather_code"
        ),

        "daily": (
            "weather_code,"
            "temperature_2m_max,"
            "temperature_2m_min,"
            "precipitation_probability_max"
        ),

        "hourly": (
            "temperature_2m,"
            "relative_humidity_2m,"
            "precipitation_probability,"
            "wind_speed_10m,"
            "wind_direction_10m,"
            "weather_code"
        ),

        "timezone": "Asia/Ho_Chi_Minh",

        "forecast_days": 7,

        "temperature_unit": "celsius",

        "wind_speed_unit": "kmh",
    }


    response = requests.get(
        OPEN_METEO_URL,
        params=params,
        timeout=5,
    )

    response.raise_for_status()

    data = response.json()


    current = data["current"]
    daily = data["daily"]
    hourly = data["hourly"]


    # ==================================================
    # CURRENT WEATHER
    # ==================================================

    weather_code = current["weather_code"]

    description, _ = WEATHER_CODES.get(
        weather_code,
        ("Không xác định", None),
    )


    # ==================================================
    # HOURLY
    # ==================================================

    current_time = current["time"]

    current_hour = datetime.fromisoformat(
        current_time
    ).hour


    hourly_data = []


    for i, time_string in enumerate(
        hourly["time"]
    ):

        time_obj = datetime.fromisoformat(
            time_string
        )

        # 只保留目前時間附近及未來
        if (
            time_obj.date()
            != datetime.fromisoformat(
                current_time
            ).date()
        ):
            continue


        hour_code = hourly[
            "weather_code"
        ][i]


        hour_description, _ = WEATHER_CODES.get(
            hour_code,
            ("Không xác định", None),
        )


        hourly_data.append({

            "time":
                time_obj.strftime("%H:%M"),

            "hour":
                time_obj.hour,

            "temperature":
                round(
                    hourly[
                        "temperature_2m"
                    ][i]
                ),

            "rain_probability":
                round(
                    hourly[
                        "precipitation_probability"
                    ][i]
                ),

            "wind_speed":
                round(
                    hourly[
                        "wind_speed_10m"
                    ][i]
                ),

            "wind_direction":
                round(
                    hourly[
                        "wind_direction_10m"
                    ][i]
                ),

            "humidity":
                round(
                    hourly[
                        "relative_humidity_2m"
                    ][i]
                ),

            "weather_code":
                hour_code,

            "description":
                hour_description,
        })


    # ==================================================
    # DAILY
    # ==================================================

    daily_data = []


    for i, date_string in enumerate(
        daily["time"]
    ):

        date_obj = datetime.fromisoformat(
            date_string
        )


        code = daily[
            "weather_code"
        ][i]


        day_description, _ = WEATHER_CODES.get(
            code,
            ("Không xác định", None),
        )


        daily_data.append({

            "date":
                date_string,

            "name":
                DAY_NAMES[
                    date_obj.weekday()
                ],

            "weather_code":
                code,

            "description":
                day_description,

            "high":
                round(
                    daily[
                        "temperature_2m_max"
                    ][i]
                ),

            "low":
                round(
                    daily[
                        "temperature_2m_min"
                    ][i]
                ),

            "rain_probability":
                round(
                    daily[
                        "precipitation_probability_max"
                    ][i]
                    or 0
                ),
        })


    # ==================================================
    # RETURN
    # ==================================================

    return {

        "city":
            city,

        "temperature":
            round(
                current[
                    "temperature_2m"
                ]
            ),

        "apparent_temperature":
            round(
                current[
                    "apparent_temperature"
                ]
            ),

        "humidity":
            round(
                current[
                    "relative_humidity_2m"
                ]
            ),

        "wind_speed":
            round(
                current[
                    "wind_speed_10m"
                ]
            ),

        "wind_direction":
            round(
                current[
                    "wind_direction_10m"
                ]
            ),

        "rain_probability":
            (
                hourly_data[0][
                    "rain_probability"
                ]
                if hourly_data
                else 0
            ),

        "description":
            description,

        "weather_code":
            weather_code,

        "high":
            round(
                daily[
                    "temperature_2m_max"
                ][0]
            ),

        "low":
            round(
                daily[
                    "temperature_2m_min"
                ][0]
            ),

        "hourly":
            hourly_data,

        "daily":
            daily_data,
    }