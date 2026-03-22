#!/usr/bin/env python3
"""
main.py — Music Orchestra Studio entry point.

Run: python main.py --help
"""
import sys
import os

# Ensure project root is on path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def check_dependencies() -> bool:
    import subprocess
    missing = []
    packages = ['sounddevice', 'numpy', 'scipy', 'flask', 'transformers', 'torch', 'requests']
    for pkg in packages:
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
            
    if missing:
        print(f'Missing required packages: {", ".join(missing)}')
        print('Installing automatically... Please wait.')
        try:
            subprocess.check_call([sys.executable, '-m', 'pip', 'install', *missing])
            print('Installation complete!')
        except Exception as e:
            print(f'Failed to install automatically: {e}')
            print(f'Please install manually: pip install {" ".join(missing)}')
            return False
    return True


if __name__ == '__main__':
    if not check_dependencies():
        sys.exit(1)
    from interface.cli import run_cli
    run_cli()
