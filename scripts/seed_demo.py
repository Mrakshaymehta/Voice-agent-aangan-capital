#!/usr/bin/env python3
"""Optional: load six realistic demo calls into the dashboard.

The app starts with an empty call log by default. Run this only when you want
sample data for screenshots; it does nothing if calls already exist.
"""
from app import db, seed

db.init_db()
created = seed.seed_if_empty()
print(f"Seeded {created} demo calls." if created else "Call log already has data; nothing seeded.")
