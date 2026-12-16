# encoding=utf8
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def run_glados():
    from codes.glados.main import run_check
    return run_check()


def run_workbuddy():
    from codes.workbuddy.main import run_check
    return run_check()


RUNNERS = {
    "glados": run_glados,
    "workbuddy": run_workbuddy,
}


def main(argv):
    names = argv or list(RUNNERS)
    failed = []
    for name in names:
        runner = RUNNERS.get(name)
        if runner is None:
            print(f"未知任务：{name}，可选：{', '.join(RUNNERS)}")
            return 2
        try:
            ok = runner()
        except Exception as error:
            print(f"{name} 运行异常：{type(error).__name__}: {error}")
            ok = False
        if not ok:
            failed.append(name)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
