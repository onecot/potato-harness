"""Show the browser controls Potato detects in a screenshot, without calling a model."""

import argparse
from pathlib import Path

import cv2

from potato import targets

SAMPLE = Path(__file__).resolve().parents[1] / "assets" / "payment-requests.png"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("screenshot", type=Path, nargs="?", default=SAMPLE)
    parser.add_argument("-o", "--output", type=Path, default=Path("numbered.png"))
    args = parser.parse_args()
    if args.output.suffix.lower() != ".png":
        parser.error("Choose a .png file for the output.")
    if args.screenshot.resolve() == args.output.resolve():
        parser.error("Choose an output path different from the screenshot.")
    image = cv2.imread(str(args.screenshot))
    if image is None:
        parser.error(f"Could not read {args.screenshot}")

    controls = dict(enumerate(targets.find(image, "http"), start=1))
    if not cv2.imwrite(str(args.output), targets.draw(image, controls)):
        parser.error(f"Could not write {args.output}")

    print(f"{len(controls)} controls in {args.output}")
    for number, control in controls.items():
        print(f"{number:2}  {control.kind:8}  center {control.center}")


if __name__ == "__main__":
    main()
