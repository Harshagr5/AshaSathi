"""Append the researched fictional ASHA scenarios without resetting existing data."""
import json

from app.config import Settings
from app.db import Store
from app.demo_data import seed_extended_demo


if __name__ == "__main__":
    print(json.dumps(seed_extended_demo(Store(Settings().database)), ensure_ascii=False))
