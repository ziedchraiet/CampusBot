"""Indexation en ligne de commande : python -m app.cli"""

import json

from app.config import get_settings
from app.main import Services


def main() -> None:
    services = Services(get_settings())
    try:
        result = services.ingest()
        print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))
    finally:
        services.close()


if __name__ == "__main__":
    main()
