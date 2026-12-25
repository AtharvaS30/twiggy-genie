import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from app import agent, conversations, orders
from app.auth import check_password, hash_password, issue_token, user_for_token
from app.db import Cart, Session, User
from app.mcp_server import BearerAuth, mcp
from app.search import city_centre, search_restaurants
from app.seed import seed

seed()  # creates tables and loads data if empty
mcp_app = mcp.streamable_http_app()  # serves /mcp


@asynccontextmanager
async def lifespan(_):
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)
app.add_middleware(BearerAuth)
bearer = HTTPBearer()


class Profile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = []
    city: str
    budget: int = Field(gt=0)


class Signup(Profile):
    email: str
    password: str = Field(min_length=8)
    address: str


class Login(BaseModel):
    email: str
    password: str


def create_user(p: Profile, email: str, password_hash: str, address: str) -> int:
    with Session.begin() as s:
        if city_centre(s, p.city) is None:
            raise HTTPException(400, "We do not deliver in this city")
        user = User(email=email, password_hash=password_hash, address=address,
                    city=p.city, diet=p.diet, budget=p.budget,
                    allergens=[a.strip().lower() for a in p.allergens])
        s.add(user)
        s.flush()
        return user.id


def current_user(cred: HTTPAuthorizationCredentials = Depends(bearer)) -> User:
    user = user_for_token(cred.credentials)
    if not user:
        raise HTTPException(401, "Invalid token")
    return user


@app.post("/api/signup")
def signup(body: Signup):
    try:
        uid = create_user(body, body.email.lower(), hash_password(body.password), body.address)
    except IntegrityError:
        raise HTTPException(409, "Email already registered")
    return {"token": issue_token(uid)}


@app.post("/api/login")
def login(body: Login):
    with Session() as s:
        user = s.query(User).filter_by(email=body.email.lower()).first()
    if not user or not check_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return {"token": issue_token(user.id)}


@app.post("/api/eval/token")
def eval_token(body: Profile):
    """Required by the contest tests: a fresh user for each call."""
    import uuid
    uid = create_user(body, f"eval-{uuid.uuid4().hex}@test", "!:!", "Test address")
    return {"token": issue_token(uid)}


@app.get("/api/profile")
def profile(user: User = Depends(current_user)):
    return {k: getattr(user, k) for k in ("email", "address", "city", "diet", "allergens", "budget")}


@app.put("/api/profile")
def update_profile(body: Profile, user: User = Depends(current_user)):
    with Session.begin() as s:
        if city_centre(s, body.city) is None:
            raise HTTPException(400, "We do not deliver in this city")
        row = s.get(User, user.id)
        row.diet, row.city, row.budget = body.diet, body.city, body.budget
        row.allergens = [a.strip().lower() for a in body.allergens if a.strip()]
        # old items may now be unsafe or in another city, so start with an empty cart
        s.query(Cart).filter_by(user_id=user.id).delete()
    return {"ok": True}


@app.get("/api/orders/{order_id}/events")
def order_events(order_id: int, user: User = Depends(current_user)):
    orders.track_order(user, order_id)  # fail early if it is not this user's order

    async def stream():
        last = None
        while last not in ("DELIVERED", "CANCELLED"):
            status = orders.track_order(user, order_id)["status"]
            if status != last:
                last = status
                yield f"data: {status}\n\n"
            await asyncio.sleep(3)

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/api/restaurants")
def restaurants(cuisine: str | None = None, veg: bool = False, max_price: int | None = None,
                min_rating: float = 0, max_eta: int | None = None,
                user: User = Depends(current_user)):
    return search_restaurants(user, cuisine, veg, max_price, min_rating, max_eta)


@app.exception_handler(orders.OrderError)
def order_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user: User = Depends(current_user)):
    return orders.get_menu(user, restaurant_id)


@app.get("/api/cart")
def cart(user: User = Depends(current_user)):
    return orders.view_cart(user)


@app.post("/api/cart")
def add(dish_id: str, quantity: int = 1, replace_cart: bool = False,
        user: User = Depends(current_user)):
    return orders.add_to_cart(user, dish_id, quantity, replace_cart)


@app.post("/api/orders/preview")
def preview(user: User = Depends(current_user)):
    return orders.preview_order(user)


@app.post("/api/orders")
def place(confirmation_id: str, high_total_approved: bool = False,
          user: User = Depends(current_user)):
    return orders.place_order(user, confirmation_id, high_total_approved)


@app.get("/api/orders/{order_id}")
def track(order_id: int, user: User = Depends(current_user)):
    return orders.track_order(user, order_id)


@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: int, user: User = Depends(current_user)):
    return orders.cancel_order(user, order_id)


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    conversation_id: str | None = None


@app.post("/api/chat")
def chat(body: Message, cred: HTTPAuthorizationCredentials = Depends(bearer),
         user: User = Depends(current_user)):
    saved = conversations.load(user, body.conversation_id, body.message)

    async def stream():
        yield json.dumps({"type": "conversation", "id": saved["id"]}) + "\n"
        saved["messages"].append({"type": "user", "text": body.message})
        try:
            async for event in agent.chat(app, user, cred.credentials, body.message, saved):
                saved["messages"].append(event)
                yield json.dumps(event) + "\n"
        finally:
            conversations.save(user, saved)
    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.get("/api/conversations")
def conversation_list(user: User = Depends(current_user)):
    return conversations.listing(user)


@app.get("/api/conversations/{cid}")
def conversation(cid: str, user: User = Depends(current_user)):
    return conversations.load(user, cid)["messages"]


@app.delete("/api/conversations/{cid}")
def delete_conversation(cid: str, user: User = Depends(current_user)):
    conversations.delete(user, cid)
    return {"ok": True}


@app.get("/")
def home():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


app.mount("/", mcp_app)  # keep last, so the routes above match first
