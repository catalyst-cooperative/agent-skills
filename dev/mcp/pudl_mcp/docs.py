"""Read PUDL's own documentation, a section at a time."""

import re
import urllib.request
from dataclasses import dataclass, field

from catalog import Catalog
from guides import REFERENCES, for_tools

BASE = "https://docs.catalyst.coop/pudl/en/nightly/"
MAX_SECTION = 8_000


@dataclass
class Docs:
    """The pages that PUDL's metadata and the ``pudl`` skill link to."""

    catalog: Catalog
    release: str = "nightly"
    _text: dict[str, str] = field(default_factory=dict)

    def pages(self) -> dict[str, str]:
        """Each page's address by its short name, such as ``eia860``."""
        linked = [s["documentation"] for s in self.catalog.sources.values()
                  if s.get("documentation")]  # fmt: skip
        for file in sorted(REFERENCES.glob("*.md")):
            linked += re.findall(
                rf"{re.escape(BASE)}[\w/]+\.html", file.read_text(encoding="utf-8")
            )
        return {
            url.removeprefix(BASE).removesuffix(".html").rpartition("/")[2]: url
            for url in linked
            if url.startswith(BASE) and not url.endswith(("index.html", "_db.html"))
        }

    def sections(self, page: str) -> list[tuple[int, str, str]]:
        """The level, heading and text of each section of a page."""
        url = self.pages()[page].replace("/nightly/", f"/{self.release}/")
        if page not in self._text:
            # The site turns away Python's default client name.
            request = urllib.request.Request(
                f"{url}.md", headers={"User-Agent": "mcp-server"}
            )
            with urllib.request.urlopen(request, timeout=30) as reply:
                self._text[page] = reply.read().decode("utf-8")
        return split(self._text[page])

    def section(self, page: str, heading: str) -> str | None:
        """A section with everything under it, by all or part of its heading."""
        parts = self.sections(page)
        wanted = heading.lower().strip("# ")
        start = next(
            (i for i, p in enumerate(parts) if p[1].lower() == wanted),
            next((i for i, p in enumerate(parts) if wanted in p[1].lower()), None),
        )
        if start is None:
            return None
        end = start + 1
        while end < len(parts) and parts[end][0] > parts[start][0]:
            end += 1
        text = "\n\n".join(f"{'#' * n} {h}\n\n{t}" for n, h, t in parts[start:end])
        if len(text) > MAX_SECTION:
            text = text[:MAX_SECTION] + "\n\n(Cut short; ask for a smaller section.)"
        return text


def split(text: str) -> list[tuple[int, str, str]]:
    """The level, heading and text of each section of a Markdown page."""
    parts = re.split(r"(?m)^(#{1,6}) (.+)$", text)
    return [
        (len(parts[i]), parts[i + 1].strip(), tidy(parts[i + 2]))
        for i in range(1, len(parts), 3)
    ]


def tidy(text: str) -> str:
    """A section's text without links between pages or padding in tables."""
    text = for_tools(text).replace("\\_", "_")
    return re.sub(r"(?:-{4,}|[ \t]{2,})", lambda m: "---" if "-" in m[0] else " ", text)
