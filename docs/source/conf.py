# Configuration file for the Sphinx documentation builder.
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

import subprocess
from pathlib import Path

import filefinder

## Project information

project = "Filefinder"
copyright = "2021, Clément Haëck"
author = "Clément Haëck"

release = filefinder.__version__
version = filefinder.__version__
print(f"filefinder: {version}")

## Generate date element table
docs_root = Path(__file__).parent
subprocess.run(
    [
        "python",
        str(docs_root / "generate_date_elements_table.py"),
        str(docs_root / "_date_elements_table.rst"),
    ],
    check=True,
)


## General configuration

templates_path = ["_templates"]
# exclude_patterns = []
pygments_style = "default"

nitpicky = True


extensions = [
    "sphinx.ext.intersphinx",
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.napoleon",
    "sphinx_design",
    "sphinx_codeautolink",
]

add_module_names = False
toc_object_entries_show_parents = "hide"

pygments_style = "default"

## Code autolink
codeautolink_concat_default = True
codeautolink_global_preface = "\n".join(
    [
        "from filefinder import Finder",
        "import datetime as dt",
    ]
)

## Autodoc config
autodoc_typehints = "description"
autodoc_typehints_format = "short"
autodoc_typehints_description_target = "all"
# autodoc_member_order = "groupwise"
autodoc_class_content = "both"
autodoc_class_signature = "mixed"
autodoc_type_aliases = {
    # "dt.datetime": "datetime.datetime",
}

python_use_unqualified_type_names = True

autodoc_default_options = {
    "show-inheritance": True,
    "inherited-members": False,
    "private-members": False,
}
## Autosummary config
autosummary_generate = ["api.rst"]
autosummary_ignore_module_all = False

## Napoleon config
napoleon_google_docstring = False
napoleon_numpy_docstring = True
napoleon_use_param = True
napoleon_use_rtype = False
napoleon_preprocess_type = False
# napoleon_type_aliases = autodoc_type_aliases.copy()

## Intersphinx config
intersphinx_mapping = {"python": ("https://docs.python.org/3/", None)}

## HTML Output

html_theme = "pydata_sphinx_theme"
# html_static_path = ["_static"]
html_title = "FileFinder"
html_theme_options = dict(
    collapse_navigation=False,
    show_toc_level=2,
    # Social icons
    icon_links=[
        dict(
            name="Repository",
            url="https://github.com/Descanonge/filefinder",
            icon="fa-brands fa-github",
        ),
        dict(
            name="PyPI",
            url="https://pypi.org/project/filefinder",
            icon="fa-brands fa-python",
        ),
    ],
    # Navbar
    navbar_start=["navbar-logo"],
    navbar_center=["spacer"],
    navbar_end=["search-button", "theme-switcher", "navbar-icon-links"],
    # Footer
    show_prev_next=False,
    article_footer_items=[],
    content_footer_items=[],
    footer_start=["copyright", "last-updated"],
    footer_end=["sphinx-version", "theme-version"],
)
html_last_updated_fmt = "%Y-%m-%d"

html_sidebars = {"**": ["sidebar-nav.html"]}
