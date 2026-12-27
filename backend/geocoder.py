"""Offline reverse geocoder with Vietnam provinces, tourist spots, and major global cities."""

from __future__ import annotations

import math
from typing import Optional

# Format: (location_name, city, country, lat, lon)
KNOWN_LOCATIONS: list[tuple[str, str, str, float, float]] = [
    # Vietnam - Tourist hotspots & major cities (more specific first)
    ("Đà Lạt, Lâm Đồng", "Đà Lạt", "Việt Nam", 11.9404, 108.4583),
    ("Phú Quốc, Kiên Giang", "Phú Quốc", "Việt Nam", 10.2899, 103.9840),
    ("Hội An, Quảng Nam", "Hội An", "Việt Nam", 15.8801, 108.3380),
    ("Đà Nẵng", "Đà Nẵng", "Việt Nam", 16.0544, 108.2022),
    ("Sa Pa, Lào Cai", "Sa Pa", "Việt Nam", 22.3364, 103.8438),
    ("Hạ Long, Quảng Ninh", "Hạ Long", "Việt Nam", 20.9599, 107.0425),
    ("Nha Trang, Khánh Hòa", "Nha Trang", "Việt Nam", 12.2388, 109.1967),
    ("Huế, Thừa Thiên Huế", "Huế", "Việt Nam", 16.4637, 107.5909),
    ("Mũi Né, Phan Thiết", "Phan Thiết", "Việt Nam", 10.9333, 108.2872),
    ("Phan Thiết, Bình Thuận", "Phan Thiết", "Việt Nam", 10.9289, 108.1021),
    ("Ninh Bình", "Ninh Bình", "Việt Nam", 20.2506, 105.9745),
    ("Mộc Châu, Sơn La", "Mộc Châu", "Việt Nam", 20.8433, 104.6400),
    ("Côn Đảo, Bà Rịa - Vũng Tàu", "Côn Đảo", "Việt Nam", 8.6854, 106.6096),
    ("Vũng Tàu", "Vũng Tàu", "Việt Nam", 10.3460, 107.0843),
    ("Quy Nhơn, Bình Định", "Quy Nhơn", "Việt Nam", 13.7830, 109.2197),
    ("Hà Nội", "Hà Nội", "Việt Nam", 21.0285, 105.8542),
    ("TP. Hồ Chí Minh", "TP. Hồ Chí Minh", "Việt Nam", 10.7769, 106.7009),
    ("Hải Phòng", "Hải Phòng", "Việt Nam", 20.8449, 106.6881),
    ("Cần Thơ", "Cần Thơ", "Việt Nam", 10.0452, 105.7469),
    ("Buôn Ma Thuột, Đắk Lắk", "Buôn Ma Thuột", "Việt Nam", 12.6667, 108.0500),
    ("Pleiku, Gia Lai", "Pleiku", "Việt Nam", 13.9833, 108.0000),
    ("Hà Giang", "Hà Giang", "Việt Nam", 22.8233, 104.9836),
    ("Cao Bằng", "Cao Bằng", "Việt Nam", 22.6667, 106.2500),
    ("Lạng Sơn", "Lạng Sơn", "Việt Nam", 21.8537, 106.7615),
    ("Bắc Ninh", "Bắc Ninh", "Việt Nam", 21.1861, 106.0763),
    ("Bắc Giang", "Bắc Giang", "Việt Nam", 21.2731, 106.1946),
    ("Thái Nguyên", "Thái Nguyên", "Việt Nam", 21.5942, 105.8482),
    ("Việt Trì, Phú Thọ", "Phú Thọ", "Việt Nam", 21.3227, 105.4019),
    ("Vĩnh Yên, Vĩnh Phúc", "Vĩnh Phúc", "Việt Nam", 21.3089, 105.6049),
    ("Hải Dương", "Hải Dương", "Việt Nam", 20.9373, 106.3146),
    ("Hưng Yên", "Hưng Yên", "Việt Nam", 20.6464, 106.0511),
    ("Thái Bình", "Thái Bình", "Việt Nam", 20.4463, 106.3366),
    ("Nam Định", "Nam Định", "Việt Nam", 20.4388, 106.1621),
    ("Phủ Lý, Hà Nam", "Hà Nam", "Việt Nam", 20.5411, 105.9139),
    ("Hòa Bình", "Hòa Bình", "Việt Nam", 20.8172, 105.3376),
    ("Điện Biên Phủ", "Điện Biên", "Việt Nam", 21.3860, 103.0230),
    ("Lai Châu", "Lai Châu", "Việt Nam", 22.3964, 103.4582),
    ("Tuyên Quang", "Tuyên Quang", "Việt Nam", 21.8236, 105.2142),
    ("Yên Bái", "Yên Bái", "Việt Nam", 21.7168, 104.8986),
    ("Bắc Kạn", "Bắc Kạn", "Việt Nam", 22.1470, 105.8348),
    ("Thanh Hóa", "Thanh Hóa", "Việt Nam", 19.8067, 105.7852),
    ("Vinh, Nghệ An", "Vinh", "Việt Nam", 18.6796, 105.6813),
    ("Hà Tĩnh", "Hà Tĩnh", "Việt Nam", 18.3559, 105.8877),
    ("Đồng Hới, Quảng Bình", "Đồng Hới", "Việt Nam", 17.4689, 106.6223),
    ("Đông Hà, Quảng Trị", "Quảng Trị", "Việt Nam", 16.8163, 107.1003),
    ("Quảng Ngãi", "Quảng Ngãi", "Việt Nam", 15.1214, 108.8044),
    ("Tam Kỳ, Quảng Nam", "Quảng Nam", "Việt Nam", 15.5736, 108.4740),
    ("Tuy Hòa, Phú Yên", "Tuy Hòa", "Việt Nam", 13.0955, 109.3209),
    ("Phan Rang, Ninh Thuận", "Ninh Thuận", "Việt Nam", 11.5643, 108.9886),
    ("Kon Tum", "Kon Tum", "Việt Nam", 14.3497, 108.0005),
    ("Gia Nghĩa, Đắk Nông", "Đắk Nông", "Việt Nam", 12.0042, 107.6907),
    ("Thủ Dầu Một, Bình Dương", "Bình Dương", "Việt Nam", 10.9804, 106.6519),
    ("Biên Hòa, Đồng Nai", "Đồng Nai", "Việt Nam", 10.9574, 106.8427),
    ("Tây Ninh", "Tây Ninh", "Việt Nam", 11.3100, 106.0983),
    ("Đồng Xoài, Bình Phước", "Bình Phước", "Việt Nam", 11.5349, 106.8832),
    ("Tân An, Long An", "Long An", "Việt Nam", 10.5359, 106.4137),
    ("Mỹ Tho, Tiền Giang", "Tiền Giang", "Việt Nam", 10.3600, 106.3600),
    ("Bến Tre", "Bến Tre", "Việt Nam", 10.2434, 106.3756),
    ("Trà Vinh", "Trà Vinh", "Việt Nam", 9.9347, 106.3453),
    ("Vĩnh Long", "Vĩnh Long", "Việt Nam", 10.2537, 105.9722),
    ("Cao Lãnh, Đồng Tháp", "Đồng Tháp", "Việt Nam", 10.4602, 105.6329),
    ("Long Xuyên, An Giang", "An Giang", "Việt Nam", 10.3864, 105.4352),
    ("Rạch Giá, Kiên Giang", "Kiên Giang", "Việt Nam", 10.0125, 105.0809),
    ("Sóc Trăng", "Sóc Trăng", "Việt Nam", 9.6025, 105.9739),
    ("Bạc Liêu", "Bạc Liêu", "Việt Nam", 9.2941, 105.7278),
    ("Cà Mau", "Cà Mau", "Việt Nam", 9.1768, 105.1524),
    ("Vị Thanh, Hậu Giang", "Hậu Giang", "Việt Nam", 9.7845, 105.4701),
    ("Đảo Lý Sơn, Quảng Ngãi", "Lý Sơn", "Việt Nam", 15.3827, 109.1157),
    ("Bảo Lộc, Lâm Đồng", "Bảo Lộc", "Việt Nam", 11.5479, 107.8077),
    ("Tam Đảo, Vĩnh Phúc", "Tam Đảo", "Việt Nam", 21.4567, 105.6439),

    # International cities (Asia-Pacific)
    ("Tokyo, Nhật Bản", "Tokyo", "Nhật Bản", 35.6762, 139.6503),
    ("Kyoto, Nhật Bản", "Kyoto", "Nhật Bản", 35.0116, 135.7681),
    ("Osaka, Nhật Bản", "Osaka", "Nhật Bản", 34.6937, 135.5023),
    ("Sapporo, Nhật Bản", "Sapporo", "Nhật Bản", 43.0618, 141.3545),
    ("Fukuoka, Nhật Bản", "Fukuoka", "Nhật Bản", 33.5902, 130.4017),
    ("Okinawa, Nhật Bản", "Okinawa", "Nhật Bản", 26.2124, 127.6809),
    ("Seoul, Hàn Quốc", "Seoul", "Hàn Quốc", 37.5665, 126.9780),
    ("Busan, Hàn Quốc", "Busan", "Hàn Quốc", 35.1796, 129.0756),
    ("Đảo Jeju, Hàn Quốc", "Jeju", "Hàn Quốc", 33.4996, 126.5312),
    ("Bangkok, Thái Lan", "Bangkok", "Thái Lan", 13.7563, 100.5018),
    ("Chiang Mai, Thái Lan", "Chiang Mai", "Thái Lan", 18.7883, 98.9853),
    ("Phuket, Thái Lan", "Phuket", "Thái Lan", 7.8804, 98.3923),
    ("Pattaya, Thái Lan", "Pattaya", "Thái Lan", 12.9236, 100.8825),
    ("Singapore", "Singapore", "Singapore", 1.3521, 103.8198),
    ("Kuala Lumpur, Malaysia", "Kuala Lumpur", "Malaysia", 3.1390, 101.6869),
    ("Penang, Malaysia", "Penang", "Malaysia", 5.4141, 100.3288),
    ("Bali, Indonesia", "Bali", "Indonesia", -8.4095, 115.1889),
    ("Jakarta, Indonesia", "Jakarta", "Indonesia", -6.2088, 106.8456),
    ("Manila, Philippines", "Manila", "Philippines", 14.5995, 120.9842),
    ("Boracay, Philippines", "Boracay", "Philippines", 11.9674, 121.9248),
    ("Phnom Penh, Campuchia", "Phnom Penh", "Campuchia", 11.5564, 104.9282),
    ("Siem Reap, Campuchia", "Siem Reap", "Campuchia", 13.3671, 103.8448),
    ("Viêng Chăn, Lào", "Viêng Chăn", "Lào", 17.9757, 102.6331),
    ("Luang Prabang, Lào", "Luang Prabang", "Lào", 19.8856, 102.1347),
    ("Đài Bắc, Đài Loan", "Đài Bắc", "Đài Loan", 25.0330, 121.5654),
    ("Cao Hùng, Đài Loan", "Cao Hùng", "Đài Loan", 22.6273, 120.3014),
    ("Hồng Kông", "Hồng Kông", "Hồng Kông", 22.3193, 114.1694),
    ("Thượng Hải, Trung Quốc", "Thượng Hải", "Trung Quốc", 31.2304, 121.4737),
    ("Bắc Kinh, Trung Quốc", "Bắc Kinh", "Trung Quốc", 39.9042, 116.4074),
    ("Thâm Quyến, Trung Quốc", "Thâm Quyến", "Trung Quốc", 22.5431, 114.0579),
    ("Quảng Châu, Trung Quốc", "Quảng Châu", "Trung Quốc", 23.1291, 113.2644),
    ("Thành Đô, Trung Quốc", "Thành Đô", "Trung Quốc", 30.5728, 104.0668),
    ("Sydney, Úc", "Sydney", "Úc", -33.8688, 151.2093),
    ("Melbourne, Úc", "Melbourne", "Úc", -37.8136, 144.9631),
    ("Auckland, New Zealand", "Auckland", "New Zealand", -36.8485, 174.7633),
    ("Mumbai, Ấn Độ", "Mumbai", "Ấn Độ", 19.0760, 72.8777),
    ("New Delhi, Ấn Độ", "New Delhi", "Ấn Độ", 28.6139, 77.2090),
    ("Dubai, UAE", "Dubai", "UAE", 25.2048, 55.2708),

    # Europe & Americas
    ("Paris, Pháp", "Paris", "Pháp", 48.8566, 2.3522),
    ("Lyon, Pháp", "Lyon", "Pháp", 45.7640, 4.8357),
    ("Nice, Pháp", "Nice", "Pháp", 43.7102, 7.2620),
    ("London, Anh", "London", "Anh", 51.5072, -0.1276),
    ("Rome, Ý", "Rome", "Ý", 41.9028, 12.4964),
    ("Milan, Ý", "Milan", "Ý", 45.4642, 9.1900),
    ("Venice, Ý", "Venice", "Ý", 45.4408, 12.3155),
    ("Barcelona, Tây Ban Nha", "Barcelona", "Tây Ban Nha", 41.3874, 2.1686),
    ("Madrid, Tây Ban Nha", "Madrid", "Tây Ban Nha", 40.4168, -3.7038),
    ("Berlin, Đức", "Berlin", "Đức", 52.5200, 13.4050),
    ("Munich, Đức", "Munich", "Đức", 48.1351, 11.5820),
    ("Amsterdam, Hà Lan", "Amsterdam", "Hà Lan", 52.3676, 4.9041),
    ("Zurich, Thụy Sĩ", "Zurich", "Thụy Sĩ", 47.3769, 8.5417),
    ("Interlaken, Thụy Sĩ", "Interlaken", "Thụy Sĩ", 46.6863, 7.8632),
    ("Prague, Séc", "Prague", "Séc", 50.0755, 14.4378),
    ("Vienna, Áo", "Vienna", "Áo", 48.2082, 16.3738),
    ("Istanbul, Thổ Nhĩ Kỳ", "Istanbul", "Thổ Nhĩ Kỳ", 41.0082, 28.9784),
    ("Santorini, Hy Lạp", "Santorini", "Hy Lạp", 36.3932, 25.4615),
    ("Reykjavik, Iceland", "Reykjavik", "Iceland", 64.1466, -21.9426),
    ("New York, Mỹ", "New York", "Mỹ", 40.7128, -74.0060),
    ("San Francisco, Mỹ", "San Francisco", "Mỹ", 37.7749, -122.4194),
    ("Los Angeles, Mỹ", "Los Angeles", "Mỹ", 34.0522, -118.2437),
    ("Seattle, Mỹ", "Seattle", "Mỹ", 47.6062, -122.3321),
    ("Las Vegas, Mỹ", "Las Vegas", "Mỹ", 36.1699, -115.1398),
    ("Honolulu, Mỹ", "Honolulu", "Mỹ", 21.3069, -157.8583),
    ("Toronto, Canada", "Toronto", "Canada", 43.6532, -79.3832),
    ("Vancouver, Canada", "Vancouver", "Canada", 49.2827, -123.1207),
]


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_radius_km = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = (
        math.sin(dp / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    )
    return 2 * earth_radius_km * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def reverse_geocode(
    lat: Optional[float], lon: Optional[float], max_distance_km: float = 85.0
) -> Optional[tuple[str, str, str]]:
    """Return (location_name, city, country) for GPS coordinates using offline lookup."""
    if lat is None or lon is None:
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None

    best_match: Optional[tuple[str, str, str]] = None
    best_dist = float("inf")
    for location_name, city, country, ref_lat, ref_lon in KNOWN_LOCATIONS:
        dist = _haversine_km(lat, lon, ref_lat, ref_lon)
        if dist < best_dist:
            best_dist = dist
            best_match = (location_name, city, country)

    if best_match is not None and best_dist <= max_distance_km:
        return best_match

    label = f"Vùng GPS ({lat:.2f}, {lon:.2f})"
    return (label, label, "Quốc tế")
