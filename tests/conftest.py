import os
os.environ.setdefault("ATLAS_RATE_DISABLE", "1")  # the rate limiter has its own test; the rest of the suite makes many calls from one 'visitor'
