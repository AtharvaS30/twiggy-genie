from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from app.auth import check_password, hash_password, issue_token, user_for_token
from app.db import Session, User
from app.search import city_centre, search_restaurants
from app.seed import seed

seed()  # creates tables and loads data if empty
app = FastAPI(title="Twiggy Commerce API")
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


@app.get("/api/restaurants")
def restaurants(cuisine: str | None = None, veg: bool = False, max_price: int | None = None,
                min_rating: float = 0, max_eta: int | None = None,
                user: User = Depends(current_user)):
    return search_restaurants(user, cuisine, veg, max_price, min_rating, max_eta)
