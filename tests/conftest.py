import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Smoke tests call /health and /api/... without a real JWT
os.environ.setdefault("JWT_AUTH_ENABLED", "false")
