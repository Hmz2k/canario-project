"""Site 1 for Canario: a demo artist site with three GitLab feature flags.

Settings come from environment variables, set in stack.yml:
  APP_ENV              staging or production, must match the environment in GitLab
  APP_VERSION          the image tag, for example v5
  UNLEASH_URL          GitLab's Unleash API for this project
  UNLEASH_INSTANCE_ID  from Deploy > Feature flags > Configure in GitLab
"""

import logging
import os

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from UnleashClient import UnleashClient

APP_ENV = os.getenv("APP_ENV", "local")
APP_VERSION = os.getenv("APP_VERSION", "dev")
UNLEASH_URL = os.getenv("UNLEASH_URL", "")
UNLEASH_INSTANCE_ID = os.getenv("UNLEASH_INSTANCE_ID", "")

BASE_DIR = os.path.dirname(__file__)

app = FastAPI()
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

log = logging.getLogger("site1")

# The flag client is optional. Without settings (for example in the pipeline
# test), or if GitLab cannot be reached when the container starts, every flag
# is off, so hidden content stays hidden rather than appearing by accident.
# If GitLab becomes unreachable later, the client keeps the last values it fetched.
flags = None
if UNLEASH_URL and UNLEASH_INSTANCE_ID:
    try:
        flags = UnleashClient(
            url=UNLEASH_URL,
            app_name=APP_ENV,
            instance_id=UNLEASH_INSTANCE_ID,
            refresh_interval=10,  # fetch flags every 10 seconds
            disable_metrics=True,
            disable_registration=True,
        )
        flags.initialize_client()
    except Exception as err:  # never let the flag service take the site down
        log.warning("Feature flags unavailable, all flags off: %s", err)
        flags = None


def flag_on(name: str) -> bool:
    if flags is None:
        return False
    try:
        return flags.is_enabled(name)
    except Exception:
        return False


@app.get("/")
def index(request: Request):
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "show_tour": flag_on("tour_dates"),  # tour dates section
            "show_tickets": flag_on("tickets"),   # ticket buttons, only shown with the tour dates
            "show_merch": flag_on("merch"),       # merch section
            # The photo is optional: add app/static/artist.jpg to show one.
            "has_photo": os.path.exists(os.path.join(BASE_DIR, "static", "artist.jpg")),
            "env": APP_ENV,
            "version": APP_VERSION,
        },
    )


@app.get("/health", response_class=PlainTextResponse)
def health():
    return "ok"
