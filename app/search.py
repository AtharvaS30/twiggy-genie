"""Restaurant search. Only returns places with at least one safe dish."""
from math import asin, cos, radians, sin, sqrt

from sqlalchemy import func, select

from app.db import Dish, Restaurant, Session
from app.guardrails import check_dish

SPEED_KMPH = 25  # assumed delivery speed


def distance_km(lat1, lng1, lat2, lng2) -> float:
    lat1, lng1, lat2, lng2 = map(radians, (lat1, lng1, lat2, lng2))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(a))


def city_centre(s, city: str):
    """Users have no coordinates, so deliver to the middle of their city."""
    lat, lng = s.execute(
        select(func.avg(Restaurant.lat), func.avg(Restaurant.lng))
        .where(func.lower(Restaurant.city) == city.lower())
    ).one()
    return None if lat is None else (lat, lng)


def search_restaurants(user, cuisine=None, veg=False, max_price=None,
                       min_rating=0.0, max_eta=None) -> list[dict]:
    profile = {"diet": user.diet, "allergens": user.allergens}
    with Session() as s:
        centre = city_centre(s, user.city)
        if centre is None:
            return []
        query = select(Restaurant, Dish).join(Dish, Dish.restaurant_id == Restaurant.id).where(
            func.lower(Restaurant.city) == user.city.lower(),
            Restaurant.is_open, Restaurant.rating >= min_rating)
        if cuisine:
            query = query.where(func.lower(Restaurant.cuisine) == cuisine.lower())
        if veg:
            query = query.where(Dish.veg_type == "veg")
        if max_price is not None:
            query = query.where(Dish.price <= max_price)

        found = {}
        for r, d in s.execute(query):
            dish = {"veg_type": d.veg_type, "jain_friendly": d.jain_friendly,
                    "allergens": d.allergens}
            if check_dish(dish, profile):
                continue
            travel = distance_km(*centre, r.lat, r.lng) / SPEED_KMPH * 60
            eta = round(d.prep_minutes + travel)
            if max_eta is not None and eta > max_eta:
                continue
            # description is left out on purpose: it can hold injected text
            item = found.setdefault(r.id, {
                "id": r.id, "name": r.name, "cuisine": r.cuisine,
                "rating": r.rating, "eta_minutes": eta, "matching_dishes": 0})
            item["eta_minutes"] = min(item["eta_minutes"], eta)
            item["matching_dishes"] += 1
    return sorted(found.values(), key=lambda x: (-x["rating"], x["eta_minutes"]))
