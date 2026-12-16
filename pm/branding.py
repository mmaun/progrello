"""Bundle the website artwork in each offline dashboard."""
from base64 import b64encode
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "brand"


def embed(template):
    for name, mime in (("progrello-logo-dark.svg", "image/svg+xml"),
                       ("progrello-logo-light.svg", "image/svg+xml"),
                       ("favicon.ico", "image/x-icon"),
                       ("apple-touch-icon-180x180.png", "image/png")):
        url = "data:" + mime + ";base64," + b64encode((ASSETS / name).read_bytes()).decode("ascii")
        template = template.replace("__BRAND_" + name + "__", url)
    return template
