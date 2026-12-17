#!/usr/bin/env python3
"""Fail a Python file that tests sys.argv with `in`.

A membership test ignores each argument it does not know; argparse refuses it.
Usage: argv_check.py FILE [FILE ...]. Exit 1 on a finding, 0 when none.
"""

import ast
import sys
from pathlib import Path

MSG = "{path}:{line} argv-membership: use argparse, so an unknown argument is refused"


def is_argv(node):
    # sys.argv, or a slice of it such as sys.argv[1:].
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
        node = node.value
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "argv"
        and isinstance(node.value, ast.Name)
        and node.value.id == "sys"
    )


def find(path):
    try:
        tree = ast.parse(Path(path).read_bytes(), filename=str(path))
    except (SyntaxError, ValueError) as err:
        return [f"{path}:{getattr(err, 'lineno', None) or 1} argv-check: file does not parse"]
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        for op, right in zip(node.ops, node.comparators):
            if isinstance(op, (ast.In, ast.NotIn)) and is_argv(right):
                out.append(MSG.format(path=path, line=node.lineno))
    return out


def main(paths):
    findings = [msg for path in paths for msg in find(path)]
    for msg in findings:
        print(msg)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
