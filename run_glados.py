# encoding=utf8
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from codes.glados.main import run_check

if __name__ == "__main__":
    run_check()
