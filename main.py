# -*- coding: utf-8 -*-
import os
import sys

parent_folder_path = os.path.abspath(os.path.dirname(__file__))
for path in (
    parent_folder_path,
    os.path.join(parent_folder_path, "lib"),
    os.path.join(parent_folder_path, "plugin"),
):
    if path not in sys.path:
        sys.path.insert(0, path)

from plugin import run

if __name__ == "__main__":
    run()
