"""Generate the reapy API reference with upstream Sphinx autodoc."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import URLError
import warnings

from bs4 import BeautifulSoup
from markdownify import markdownify
from sphinx.application import Sphinx

REPO = Path(__file__).resolve().parents[1]

# Use public exports in core, plus the modules implementing the top-level API.
# Some upstream RST pages still name modules that have moved.
MODULES = (
    "reapy", "reapy.core", "reapy.core.reapy_object", "reapy.core.reaper.reaper",
    "reapy.core.reaper.audio", "reapy.core.reaper.midi", "reapy.core.reaper.ui",
    "reapy.core.reaper.defer", "reapy.tools._inside_reaper",
    "reapy.tools.network.machines", "reapy.tools.json",
    "reapy.config.config", "reapy.errors",
)


# These upstream NumPy-style descriptions contain indentation that docutils
# treats as invalid RST. Preserve their original text in a code block.
LITERAL_DOCS = (
    "Project.get_info_string", "Project.get_info_value", "Project.set_info_string",
    "Project.set_info_value", "Send.get_info", "Send.get_sws_info",
    "Track.add_midi_item",
    "Take.add_event", "reaper.show_console_message", "machines.reconnect",
    "config.configure_reaper",
)


def preserve_examples(app, what, name, obj, options, lines):
    if name == "reapy.errors.InvalidObjectError":
        lines[:] = [line.replace("object : ReapyObject", "object : reapy.core.ReapyObject")
                    for line in lines]
    # Send lists two properties both as attributes and as autodoc members.
    if name == "reapy.core.Send":
        lines[:] = [line for line in lines if line.strip() not in
                    {"is_muted : bool", "is_phase_flipped : bool"}]
    if name.endswith(LITERAL_DOCS):
        lines[:] = [".. code-block:: text", ""] + ["    " + line for line in lines] + [""]


def build_html(work: Path) -> str:
    # Importing reapy normally probes REAPER's web interface, even for docs.
    sys.path.insert(0, str(REPO))
    with patch.dict(os.environ, REAPY_LOCAL_ONLY="0"), patch("urllib.request.urlopen", side_effect=URLError("offline build")):
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", category=Warning, module=r"reapy\.tools\.network\.machines")
            import reapy
    if Path(reapy.__file__).resolve() != REPO / "reapy/__init__.py":
        raise RuntimeError("Expected reapy from the Git submodule")

    src = work / "source"
    src.mkdir()
    rst = "reapy API\n=========\n"
    for name in MODULES:
        rst += (f"\n{name}\n{'-' * len(name)}\n\n.. automodule:: {name}\n"
                "    :members:\n    :undoc-members:\n    :show-inheritance:\n")
        if name == "reapy.core":
            rst += "    :exclude-members: Marker, Region\n"
            for cls in ("Marker", "Region"):
                rst += (f"\n.. autoclass:: {name}.{cls}\n"
                        "    :members:\n    :inherited-members: ReapyObject\n")
    (src / "index.rst").write_text(rst, encoding="utf-8")
    # Load upstream autodoc/Napoleon settings without changing the checkout.
    conf = REPO / "docs/source/conf.py"
    (src / "conf.py").write_text(
        f"from runpy import run_path\nsettings = run_path({str(conf)!r})\n"
        "extensions = settings['extensions']\nproject = settings['project']\n"
        "language = 'en'\nhtml_theme = 'basic'\nhtml_static_path = []\n",
        encoding="utf-8",
    )
    app = Sphinx(src, src, work / "html", work / "cache", "html",
                 status=None, warningiserror=True)
    app.connect("autodoc-process-docstring", preserve_examples, priority=100)
    app.build()
    if app.statuscode:
        raise RuntimeError("Sphinx build failed")
    return (work / "html/index.html").read_text(encoding="utf-8")


def render(html: str, revision: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.select(".headerlink, .viewcode-link"):
        tag.decompose()
    # Markdown has no portable definition lists. Convert fields to labels.
    for field in soup.select("dl.field-list"):
        field.name = "div"
        for label in field.find_all("dt", recursive=False):
            label.name = "p"
            label.string = label.get_text(strip=True)
        for value in field.find_all("dd", recursive=False):
            value.name = "div"
    for link in soup.select("a, em"):
        link.unwrap()
    signatures = soup.select("dt.sig[id]")
    names = {dt["id"] for dt in signatures}
    required = {"reapy.core.Project", "reapy.core.Track.add_item",
                "reapy.core.Track.GUID", "reapy.core.FX", "reapy.core.Project.begin_undo_block"}
    if required - names:
        raise RuntimeError(f"Missing API entries: {sorted(required - names)}")
    lines = ["# reapy Python API", "",
             f"Generated from [reapy {revision[:7]}](https://github.com/ZX-Ning/reapy/tree/{revision}) "
             "with Sphinx autodoc and Napoleon. See the [usage guide](https://github.com/ZX-Ning/reapy/blob/master/docs/source/api_guide.rst) "
             "and [ReaScript mapping](api.json).", "",
             "Headings use Sphinx names. Classes exported from `reapy.core` are also "
             "available directly on `reapy`, for example `reapy.Project`.", ""]
    for dt in signatures:
        name = dt["id"]
        signature = dt.get_text().replace("\u200b", "").strip()
        lines.extend([f"## {name}", "", f"`{signature}`", ""])
        body = dt.find_next_sibling("dd")
        if body:
            # Nested methods are separate entries. Keep parameter lists and examples.
            parts = [str(node) for node in body.children
                     if not (node.name == "dl" and "py" in node.get("class", []))]
            text = markdownify("".join(parts), bullets="-", escape_underscores=False,
                               escape_asterisks=False).strip()
            if text:
                lines.extend([text, ""])
    print(f"Generated {len(names)} API entries")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=REPO / "docs/api.md")
    output = parser.parse_args().output
    revision = subprocess.check_output(["git", "-C", str(REPO), "rev-parse", "HEAD"],
                                       text=True).strip()
    with TemporaryDirectory() as temp:
        result = render(build_html(Path(temp)), revision)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(result, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
