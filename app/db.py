import os
from sqlalchemy import JSON, ForeignKey, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

URL = os.getenv("DATABASE_URL", "sqlite:///twiggy.db")
# Neon gives postgresql://, SQLAlchemy needs the driver name too
URL = URL.replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(URL, pool_pre_ping=True)
Session = sessionmaker(engine)


class Base(DeclarativeBase):
    pass


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str]
    description: Mapped[str]  # untrusted text: never send to the LLM
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list] = mapped_column(JSON)
    price: Mapped[int]
    prep_minutes: Mapped[int]
    rating: Mapped[float]


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    address: Mapped[str]
    city: Mapped[str]
    diet: Mapped[str]
    allergens: Mapped[list] = mapped_column(JSON)
    budget: Mapped[int]


class Token(Base):
    __tablename__ = "tokens"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


class Cart(Base):
    __tablename__ = "carts"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    restaurant_id: Mapped[str]
    items: Mapped[dict] = mapped_column(JSON)  # {dish_id: quantity}


class Confirmation(Base):
    __tablename__ = "confirmations"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    items: Mapped[dict] = mapped_column(JSON)
    total: Mapped[int]
    expires_at: Mapped[float]
    used: Mapped[bool] = mapped_column(default=False)


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str]
    items: Mapped[dict] = mapped_column(JSON)
    total: Mapped[int]
    created_at: Mapped[float]
    cancelled: Mapped[bool] = mapped_column(default=False)


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str]
    messages: Mapped[list] = mapped_column(JSON)  # what the user sees
    history: Mapped[list] = mapped_column(JSON)   # what the LLM sees
    pending: Mapped[dict | None] = mapped_column(JSON)  # preview waiting for "yes"
    updated_at: Mapped[float]
