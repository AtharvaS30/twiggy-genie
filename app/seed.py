import json
from pathlib import Path

from app.db import Base, Dish, Restaurant, Session, engine

DATA = Path(__file__).parent.parent / "data"


def seed():
    Base.metadata.create_all(engine)
    with Session.begin() as s:
        for model, file in ((Restaurant, "restaurants.json"), (Dish, "dishes.json")):
            if s.query(model).first():
                continue  # already loaded, safe to re-run
            s.add_all(model(**row) for row in json.loads((DATA / file).read_text()))
            s.flush()  # restaurants must exist before dishes
        print(s.query(Restaurant).count(), "restaurants,", s.query(Dish).count(), "dishes")


if __name__ == "__main__":
    seed()
