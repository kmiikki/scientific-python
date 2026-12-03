"""Run the shipped Spyder desktop regression with Science Python."""
import runpy
from pathlib import Path


if __name__ == '__main__':
    runpy.run_path(str(Path(__file__).resolve().parents[1] / 'shared/science_spyder_desktop.py'), run_name='__main__')
