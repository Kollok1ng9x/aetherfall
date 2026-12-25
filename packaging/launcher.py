"""PyInstaller entry point for the one-file Aetherfall build.

Kept separate from ``aetherfall.main`` so the frozen executable starts
through the same ``main()`` as the ``aetherfall`` console script.
Build with: ``pyinstaller packaging/aetherfall.spec``
(see docs/RELEASING.md).
"""

from aetherfall.main import main

if __name__ == "__main__":
    main()
