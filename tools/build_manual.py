"""Build the offline manual from the GitHub-readable Markdown source."""
import argparse
import re
from pathlib import Path

from markdown_it import MarkdownIt

TOOLS = Path(__file__).resolve().parent
SOURCE = TOOLS.parent / "docs" / "使用手册.md"
OUTPUT = SOURCE.with_suffix(".html")


def render(source: str) -> str:
    html = MarkdownIt("commonmark", {"html": False}).render(source)
    intro, *chapters = re.split(r"(?=<h2>)", html)
    title = re.search(r"<h1>(.+?)</h1>", intro)
    if not title:
        raise ValueError("Missing manual title")
    overview = [f"<header>{intro}</header>"]
    sections = []
    for chapter in chapters:
        heading, *cases = re.split(r"(?=<h3>)", chapter)
        if not cases:
            summary = heading.replace("<h2>", "<summary>").replace("</h2>", "</summary>")
            overview.append(f"<details>{summary}</details>")
            continue
        articles = []
        for case in cases:
            if case.count('<pre><code class="language-text">') != 1 or case.count("<pre>") != 1:
                raise ValueError(f"Expected one text prompt in {case.splitlines()[0]}")
            articles.append(f"<article>{case}</article>")
        sections.append("<section>" + heading + "".join(articles) + "</section>")
    if not sections:
        raise ValueError("No scenarios found")
    template = (TOOLS / "manual.template.html").read_text(encoding="utf-8")
    return (template.replace("{{title}}", title.group(1))
            .replace("{{overview}}", "\n".join(overview))
            .replace("{{sections}}", "\n".join(sections)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if HTML needs regeneration")
    args = parser.parse_args()
    page = render(SOURCE.read_text(encoding="utf-8"))
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != page:
            raise SystemExit("Manual out of sync. Run python tools/build_manual.py")
    else:
        OUTPUT.write_bytes(page.encode("utf-8"))
    print(f"OK: {page.count('<article>')} scenarios")


if __name__ == "__main__":
    main()
