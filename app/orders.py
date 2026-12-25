"""Menu, cart and order rules. REST and MCP both call these functions."""
import secrets
import time
from collections import Counter

from sqlalchemy import select, update

from app.db import Cart, Confirmation, Dish, Order, Restaurant, Session
from app.guardrails import check_dish, needs_extra_confirmation

CONFIRM_SECONDS = 300
# simulator: (seconds after placing, status)
STAGES = [(0, "PLACED"), (30, "ACCEPTED"), (60, "PREPARING"),
          (180, "OUT_FOR_DELIVERY"), (300, "DELIVERED")]


class OrderError(Exception):
    pass


def _reasons(user, d: Dish) -> list[str]:
    dish = {"veg_type": d.veg_type, "jain_friendly": d.jain_friendly, "allergens": d.allergens}
    return check_dish(dish, {"diet": user.diet, "allergens": user.allergens})


def _restaurant(s, user, restaurant_id) -> Restaurant:
    r = s.get(Restaurant, restaurant_id)
    if not r or r.city.lower() != user.city.lower():
        raise OrderError("Restaurant not found in your city")
    if not r.is_open:
        raise OrderError("Restaurant is closed")
    return r


def get_menu(user, restaurant_id: str) -> list[dict]:
    with Session() as s:
        _restaurant(s, user, restaurant_id)
        dishes = s.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id))
        return [{"id": d.id, "name": d.name, "price": d.price, "veg_type": d.veg_type,
                 "spice_level": d.spice_level, "allergens": d.allergens, "rating": d.rating}
                for d in dishes if not _reasons(user, d)]


def _summary(s, user, restaurant_id, items) -> dict:
    """Price the cart and re-check every safety rule."""
    r = _restaurant(s, user, restaurant_id)
    lines, total = [], 0
    for dish_id, qty in items.items():
        d = s.get(Dish, dish_id)
        if reasons := _reasons(user, d):
            raise OrderError(f"{d.name} is blocked: {'; '.join(reasons)}")
        lines.append({"dish_id": d.id, "name": d.name, "quantity": qty, "price": d.price})
        total += d.price * qty
    return {"restaurant_id": r.id, "restaurant": r.name, "items": lines, "total": total,
            "over_budget": total > user.budget}


def view_cart(user) -> dict:
    with Session() as s:
        cart = s.get(Cart, user.id)
        if not cart:
            return {"items": [], "total": 0}
        return _summary(s, user, cart.restaurant_id, cart.items)


def add_to_cart(user, dish_id: str, quantity: int = 1, replace_cart: bool = False) -> dict:
    """Adds quantity to what is there. A negative quantity removes."""
    with Session.begin() as s:
        d = s.get(Dish, dish_id)
        if not d:
            raise OrderError("Dish not found")
        cart = s.get(Cart, user.id)
        if cart and replace_cart:
            s.delete(cart)
            s.flush()
            cart = None
        current = cart.items.get(dish_id, 0) if cart else 0
        new_qty = current + quantity
        if new_qty > 50:
            raise OrderError("Quantity limit is 50")
        if quantity > 0:
            _restaurant(s, user, d.restaurant_id)
            if reasons := _reasons(user, d):
                raise OrderError(f"{d.name} is blocked: {'; '.join(reasons)}")
            if cart and cart.restaurant_id != d.restaurant_id:
                raise OrderError("Cart has another restaurant. Ask the user, then use replace_cart")
        items = dict(cart.items) if cart else {}
        if new_qty > 0:
            items[dish_id] = new_qty
        else:
            items.pop(dish_id, None)
        if cart and not items:
            s.delete(cart)
        elif cart:
            cart.items = items
        elif items:
            s.add(Cart(user_id=user.id, restaurant_id=d.restaurant_id, items=items))
    return view_cart(user)


def preview_order(user) -> dict:
    with Session.begin() as s:
        cart = s.get(Cart, user.id)
        if not cart:
            raise OrderError("Cart is empty")
        summary = _summary(s, user, cart.restaurant_id, cart.items)
        cid = secrets.token_urlsafe(16)
        s.add(Confirmation(id=cid, user_id=user.id, items=cart.items, total=summary["total"],
                           expires_at=time.time() + CONFIRM_SECONDS))
    return {**summary, "confirmation_id": cid,
            "needs_extra_confirmation": needs_extra_confirmation(summary["total"])}


def place_order(user, confirmation_id: str, high_total_approved: bool = False) -> dict:
    with Session.begin() as s:
        c = s.get(Confirmation, confirmation_id)
        if not c or c.user_id != user.id or c.used or c.expires_at < time.time():
            raise OrderError("Invalid or expired confirmation id. Preview again")
        cart = s.get(Cart, user.id)
        if not cart or cart.items != c.items:
            raise OrderError("Cart changed. Preview again")
        summary = _summary(s, user, cart.restaurant_id, cart.items)
        if summary["total"] != c.total:
            raise OrderError("Price changed. Preview again")
        if needs_extra_confirmation(c.total) and not high_total_approved:
            raise OrderError("Total is above 2000. Ask the user again, then set high_total_approved")
        # only one request can flip used from False to True
        claimed = s.execute(update(Confirmation).where(
            Confirmation.id == c.id, Confirmation.used.is_(False)).values(used=True))
        if claimed.rowcount != 1:
            raise OrderError("Confirmation already used")
        order = Order(user_id=user.id, restaurant_id=cart.restaurant_id, items=cart.items,
                      total=c.total, created_at=time.time())
        s.add(order)
        s.delete(cart)
        s.flush()
        order_id = order.id
    return track_order(user, order_id)


def _status(o: Order) -> str:
    if o.cancelled:
        return "CANCELLED"
    age = time.time() - o.created_at
    return [name for start, name in STAGES if age >= start][-1]


def _own_order(s, user, order_id) -> Order:
    o = s.get(Order, order_id)
    if not o or o.user_id != user.id:
        raise OrderError("Order not found")
    return o


def track_order(user, order_id: int) -> dict:
    with Session() as s:
        o = _own_order(s, user, order_id)
        return {"order_id": o.id, "status": _status(o), "total": o.total, "items": o.items}


def cancel_order(user, order_id: int) -> dict:
    with Session.begin() as s:
        o = _own_order(s, user, order_id)
        if _status(o) not in ("PLACED", "ACCEPTED"):
            raise OrderError("Too late to cancel")
        o.cancelled = True
    return track_order(user, order_id)


def usual(user) -> list[str]:
    """The dishes this user has ordered most, skipping any that are now unsafe."""
    with Session() as s:
        rows = s.query(Order).filter_by(user_id=user.id, cancelled=False)
        counts = Counter()
        for o in rows.order_by(Order.id.desc()).limit(20):
            counts.update(o.items)
        out = []
        for dish_id, _ in counts.most_common():
            d = s.get(Dish, dish_id)
            if d and not _reasons(user, d):
                r = s.get(Restaurant, d.restaurant_id)
                out.append(f"{d.name} from {r.name} (dish_id {d.id})")
        return out[:3]
