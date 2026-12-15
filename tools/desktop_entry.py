"""Dispatch the calculator before importing any UI or application data."""
import sys

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--pob-worker":
        from poegraph.engine import worker_main
        raise SystemExit(worker_main(int(sys.argv[2])))

    if sys.argv[1:] == ["--check-classes"]:
        from tools.check_package_classes import main
        raise SystemExit(main())

    from poegraph.desktop import main
    raise SystemExit(main())
