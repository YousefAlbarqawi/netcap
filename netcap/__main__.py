from .capture import app
from . import crawler  # noqa: F401  registers the `crawl` command

if __name__ == "__main__":
    app()
