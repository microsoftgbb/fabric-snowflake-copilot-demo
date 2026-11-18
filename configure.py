"""Render deployment templates locally. Does not authenticate or contact services."""
import argparse
from pathlib import Path

from demo_config import render_document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    destination = args.out.resolve()
    if destination == root or not destination.is_relative_to(root):
        parser.error("--out must be a dedicated directory inside this repository")
    rendered = []
    for source in args.sources:
        source = source.resolve()
        if not source.is_relative_to(root) or source.is_relative_to(destination):
            parser.error("sources must be repository templates outside --out")
        rendered.append((source.relative_to(root), render_document(source)))
    # Validate the entire batch before writing any file.
    for relative, content in rendered:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    print(f"Rendered {len(rendered)} files; review locally before any deployment.")


if __name__ == "__main__":
    main()
