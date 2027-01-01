"""Beat Foundry launcher."""
import sys

if __name__ == "__main__":
    if "--selftest" in sys.argv:
        from beatfoundry.selftest import run
        sys.exit(run())
    from beatfoundry.app import main
    main()
