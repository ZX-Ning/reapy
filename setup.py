from setuptools import setup, find_packages
from os import path, walk, sep
from typing import Dict, List

import ast


here = path.abspath(path.dirname(__file__))


# Read the literal version without importing reapy or contacting REAPER.
with open(path.join(here, "reapy", "__init__.py"), encoding="utf-8") as f:
    version = next(ast.literal_eval(node.value) for node in ast.parse(f.read()).body
                   if isinstance(node, ast.Assign) and
                   any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets))

with open(path.join(here, "README.md"), encoding="utf-8") as f:
    long_description = f.read()


def find_stubs(package: str) -> Dict[str, List[str]]:
    stubs = []
    for root, dirs, files in walk(package):
        for file in files:
            if not file.endswith(".pyi"):
                continue
            r_path = path.relpath(path.join(root, file), package).replace(sep, "/")
            stubs.append(r_path)
    stubs.append('py.typed')
    return {package: stubs}


setup(
    name="python-reapy",
    version=version,
    description="A pythonic wrapper for REAPER's ReaScript Python API",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="Roméo Després",
    author_email="mail.reapy@gmail.com",
    license="MIT",
    classifiers=[
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3"
    ],
    keywords="REAPER DAW ReaScript API wrapper music audio",
    packages=find_packages(exclude=["docs"]),
    package_data=find_stubs('reapy'),
    install_requires=[
        'psutil',
        'typing_extensions'
    ],
    python_requires=">=3.0"
)
