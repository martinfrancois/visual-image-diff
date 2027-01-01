import cv2
import os
import argparse

DEFAULT_THRESHOLD = 30
DEFAULT_MODE = "strict"


def threshold_type(value):
    """Convert a --threshold value to an integer from 0 to 254."""
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not an integer")
    if not 0 <= number <= 254:
        raise argparse.ArgumentTypeError(f"{number} is not between 0 and 254")
    return number


def folder_type(value):
    """Return the path if it is an existing folder."""
    if not os.path.isdir(value):
        raise argparse.ArgumentTypeError(f"{value!r} is not an existing folder")
    return value


def compare_images(image_path1, image_path2, diff_path, threshold_value=DEFAULT_THRESHOLD, mode=DEFAULT_MODE):
    """
    Compare two images and save a binary diff image that only shows differences.

    The output image has a white background with black pixels for differences.
    In strict mode, every RGB channel difference is reported; in relaxed mode, small differences may be filtered out.

    Args:
        image_path1 (str): Path to the first image.
        image_path2 (str): Path to the second image.
        diff_path (str): Path to save the diff image.
        threshold_value (int): Threshold for relaxed mode. Ignored in strict mode.
        mode (str): "strict" (default) or "relaxed". Strict mode reports every RGB channel difference.
    """
    # Load the images
    imgA = cv2.imread(image_path1)
    imgB = cv2.imread(image_path2)

    if imgA is None:
        print(f"Error loading image: {image_path1}")
        return
    if imgB is None:
        print(f"Error loading image: {image_path2}")
        return

    # Check if dimensions match; if not, skip this pair.
    if imgA.shape != imgB.shape:
        print(f"Skipping {image_path1} and {image_path2} due to different dimensions.")
        return

    diff = cv2.absdiff(imgA, imgB)

    if mode == "strict":
        # Grayscale rounding loses small channel changes, so compare channels directly.
        channel_difference = diff.max(axis=2)
        _, diff_mask = cv2.threshold(channel_difference, 0, 255, cv2.THRESH_BINARY_INV)
    else:
        # Relaxed mode: ignore differences below the given threshold and apply morphological opening to reduce noise
        gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
        # Open the mask while differences are white: MORPH_OPEN removes small
        # white regions, so opening the inverted mask would keep the noise.
        _, diff_mask = cv2.threshold(gray, threshold_value, 255, cv2.THRESH_BINARY)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        diff_mask = cv2.morphologyEx(diff_mask, cv2.MORPH_OPEN, kernel, iterations=1)
        diff_mask = cv2.bitwise_not(diff_mask)

    # Check if the diff image contains any differences (i.e., not completely white)
    total_pixels = diff_mask.shape[0] * diff_mask.shape[1]
    if cv2.countNonZero(diff_mask) == total_pixels:
        print(f"No differences found in {os.path.basename(image_path1)}; skipping diff image.")
        return

    # Save the resulting diff image
    cv2.imwrite(diff_path, diff_mask)
    print(f"Diff saved to {diff_path}")

def process_folders(folder1, folder2, output_folder, threshold_value=DEFAULT_THRESHOLD, mode=DEFAULT_MODE):
    """
    Iterate over common image files in two folders and generate diff images if differences exist.

    Args:
        folder1 (str): Path to the first image folder.
        folder2 (str): Path to the second image folder.
        output_folder (str): Folder to save diff images.
        threshold_value (int): Difference threshold for relaxed mode.
        mode (str): "strict" (default) or "relaxed". Strict mode reports every RGB channel difference.
    """
    if not os.path.exists(output_folder):
        os.makedirs(output_folder)

    # List files in both folders and determine common files based on filename.
    files1 = set(os.listdir(folder1))
    files2 = set(os.listdir(folder2))
    common_files = files1.intersection(files2)

    # Define common image file extensions.
    image_extensions = {'.png', '.jpg', '.jpeg', '.bmp', '.gif', '.tiff'}
    common_images = sorted(f for f in common_files if os.path.splitext(f)[1].lower() in image_extensions)

    if not common_images:
        print("No common image files found between folders.")
        return

    # Compare each pair of common images.
    for image_name in common_images:
        image_path1 = os.path.join(folder1, image_name)
        image_path2 = os.path.join(folder2, image_name)
        diff_path = os.path.join(output_folder, f"diff_{image_name}")
        compare_images(image_path1, image_path2, diff_path, threshold_value, mode)

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Compare two image folders and generate binary diff images. "
                    "The diff image has a white background with differences in black. "
                    "Only images with differences are saved."
    )
    parser.add_argument("folder1", type=folder_type, help="Path to the first image folder")
    parser.add_argument("folder2", type=folder_type, help="Path to the second image folder")
    parser.add_argument("output_folder", help="Folder to save the diff images")
    parser.add_argument("--threshold", type=threshold_type, default=DEFAULT_THRESHOLD,
                        help="Threshold for difference detection in relaxed mode, from 0 to 254 (default: %(default)s). Ignored in strict mode.")
    parser.add_argument("--mode", choices=["relaxed", "strict"], default=DEFAULT_MODE,
                        help="Comparison mode: 'strict' (reports every RGB channel difference) or 'relaxed' (filters small differences) (default: %(default)s)")
    args = parser.parse_args(argv)

    process_folders(args.folder1, args.folder2, args.output_folder, args.threshold, args.mode)


if __name__ == "__main__":
    main()
