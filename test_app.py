import os
from collections import namedtuple
from pathlib import Path

import pytest
from PIL import Image

from app import compare_images, main, process_folders

EXAMPLES = Path(__file__).parent / "examples"
THRESHOLD = 30
BACKGROUND = (200, 200, 200)

Pair = namedtuple("Pair", "a b out")


@pytest.fixture
def pair(tmp_path):
    return Pair(tmp_path / "a.png", tmp_path / "b.png", tmp_path / "diff.png")


def write_image(path, size=(32, 32), color=BACKGROUND, patch=None):
    img = Image.new("RGB", size, color)
    if patch is not None:
        box, patch_color = patch
        img.paste(patch_color, box)
    img.save(path)


def read_gray(path):
    return Image.open(path).convert("L")


def compare(pair, **kwargs):
    compare_images(str(pair.a), str(pair.b), str(pair.out), **kwargs)


def test_strict_mode_writes_black_pixels_where_images_differ(pair):
    write_image(pair.a)
    write_image(pair.b, patch=((4, 4, 8, 8), (0, 0, 0)))

    compare(pair)

    diff = read_gray(pair.out)
    assert diff.size == (32, 32)
    pixels = diff.tobytes()
    assert pixels.count(0) == 16
    assert pixels.count(255) == 32 * 32 - 16
    assert diff.getpixel((5, 5)) == 0
    assert diff.getpixel((0, 0)) == 255


def test_identical_images_write_no_diff(pair):
    write_image(pair.a)
    write_image(pair.b)

    compare(pair)

    assert not pair.out.exists()


def test_size_mismatch_writes_no_diff(pair):
    write_image(pair.a, size=(32, 32))
    write_image(pair.b, size=(32, 16))

    compare(pair)

    assert not pair.out.exists()


def test_unreadable_image_writes_no_diff(pair):
    write_image(pair.a)
    pair.b.write_bytes(b"not an image")

    compare(pair)

    assert not pair.out.exists()


def test_relaxed_mode_ignores_differences_below_threshold(pair):
    write_image(pair.a)
    write_image(pair.b, patch=((4, 4, 12, 12), (190, 190, 190)))

    compare(pair, threshold_value=THRESHOLD, mode="relaxed")
    assert not pair.out.exists()

    compare(pair, threshold_value=THRESHOLD, mode="strict")
    assert pair.out.exists()


@pytest.mark.parametrize("difference, marked", [(THRESHOLD, False), (THRESHOLD + 1, True)])
def test_relaxed_mode_marks_only_differences_above_threshold(pair, difference, marked):
    # An equal change in every channel gives the same grayscale difference.
    level = BACKGROUND[0] - difference
    write_image(pair.a)
    write_image(pair.b, patch=((4, 4, 12, 12), (level, level, level)))

    compare(pair, threshold_value=THRESHOLD, mode="relaxed")

    assert pair.out.exists() == marked


def test_process_folders_only_compares_files_present_in_both(tmp_path):
    ref = tmp_path / "reference"
    new = tmp_path / "new"
    out = tmp_path / "out"
    ref.mkdir()
    new.mkdir()
    write_image(ref / "changed.png")
    write_image(new / "changed.png", patch=((0, 0, 2, 2), (0, 0, 0)))
    write_image(ref / "same.png")
    write_image(new / "same.png")
    write_image(ref / "only-in-reference.png")
    (ref / "notes.txt").write_text("not an image")
    (new / "notes.txt").write_text("not an image")

    process_folders(str(ref), str(new), str(out))

    assert sorted(os.listdir(out)) == ["diff_changed.png"]


def test_process_folders_logs_pairs_in_sorted_filename_order(tmp_path, capsys):
    ref = tmp_path / "reference"
    new = tmp_path / "new"
    out = tmp_path / "out"
    ref.mkdir()
    new.mkdir()
    for name in ["c.png", "a.png", "b.png"]:
        write_image(ref / name)
        write_image(new / name, patch=((0, 0, 2, 2), (0, 0, 0)))

    process_folders(str(ref), str(new), str(out))

    saved = [line for line in capsys.readouterr().out.splitlines() if line.startswith("Diff saved to")]
    assert [Path(line.rsplit(" ", 1)[1]).name for line in saved] == ["diff_a.png", "diff_b.png", "diff_c.png"]


def test_readme_example_writes_one_diff_with_332_black_pixels(tmp_path):
    out = tmp_path / "diff"

    process_folders(str(EXAMPLES / "reference"), str(EXAMPLES / "new"), str(out))

    assert os.listdir(out) == ["diff_card.png"]
    diff = read_gray(out / "diff_card.png")
    assert diff.size == (96, 64)
    assert diff.tobytes().count(0) == 332


@pytest.mark.parametrize("channel", [0, 1, 2], ids=["red", "green", "blue"])
def test_strict_mode_detects_one_level_change_in_each_channel(pair, channel):
    color = list(BACKGROUND)
    color[channel] -= 1
    write_image(pair.a)
    write_image(pair.b, patch=((4, 4, 5, 5), tuple(color)))

    compare(pair, mode="strict", threshold_value=255)

    diff = read_gray(pair.out)
    assert diff.getpixel((4, 4)) == 0
    assert diff.tobytes().count(0) == 1
    assert diff.tobytes().count(255) == 32 * 32 - 1


def test_relaxed_threshold_keeps_grayscale_weighting(pair):
    write_image(pair.a)
    # A 100-level blue change has grayscale difference 11, below threshold 30.
    write_image(pair.b, patch=((4, 4, 12, 12), (200, 200, 100)))

    compare(pair, mode="relaxed", threshold_value=THRESHOLD)

    assert not pair.out.exists()


def test_relaxed_mode_removes_isolated_noise_pixel(pair):
    write_image(pair.a)
    write_image(pair.b, patch=((5, 5, 6, 6), (0, 0, 0)))

    compare(pair, mode="relaxed", threshold_value=THRESHOLD)
    assert not pair.out.exists()

    compare(pair, mode="strict")
    assert pair.out.exists()


def test_relaxed_mode_does_not_merge_nearby_noise_pixels(pair):
    write_image(pair.a)
    img = Image.new("RGB", (32, 32), BACKGROUND)
    img.putpixel((5, 4), (0, 0, 0))
    img.putpixel((5, 6), (0, 0, 0))
    img.save(pair.b)

    compare(pair, mode="relaxed", threshold_value=THRESHOLD)

    assert not pair.out.exists()


def test_relaxed_mode_keeps_larger_patch(pair):
    write_image(pair.a)
    write_image(pair.b, patch=((4, 4, 8, 8), (0, 0, 0)))

    compare(pair, mode="relaxed", threshold_value=THRESHOLD)

    diff = read_gray(pair.out)
    assert diff.tobytes().count(0) == 16


@pytest.mark.parametrize(("threshold", "expected"), [("0", ["diff_changed.png"]), ("254", [])])
def test_main_accepts_threshold_bounds(tmp_path, threshold, expected):
    ref = tmp_path / "reference"
    new = tmp_path / "new"
    out = tmp_path / "out"
    ref.mkdir()
    new.mkdir()
    write_image(ref / "changed.png", color=(0, 0, 0))
    write_image(new / "changed.png", color=(254, 254, 254))
    write_image(ref / "same.png")
    write_image(new / "same.png")

    main([str(ref), str(new), str(out), "--mode", "relaxed", "--threshold", threshold])

    assert os.listdir(out) == expected


@pytest.mark.parametrize("threshold", ["-1", "255", "300", "high"])
def test_main_rejects_invalid_threshold(tmp_path, capsys, threshold):
    out = tmp_path / "out"

    with pytest.raises(SystemExit) as error:
        main([str(EXAMPLES / "reference"), str(EXAMPLES / "new"), str(out), "--threshold", threshold])

    assert error.value.code == 2
    assert "argument --threshold" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize("argument", ["folder1", "folder2"])
@pytest.mark.parametrize("kind", ["missing", "file"])
def test_main_rejects_invalid_folder(tmp_path, capsys, argument, kind):
    invalid = tmp_path / "invalid"
    if kind == "file":
        invalid.write_text("not a folder")
    out = tmp_path / "out"
    folders = {"folder1": str(EXAMPLES / "reference"), "folder2": str(EXAMPLES / "new")}
    folders[argument] = str(invalid)

    with pytest.raises(SystemExit) as error:
        main([folders["folder1"], folders["folder2"], str(out)])

    assert error.value.code == 2
    assert f"argument {argument}" in capsys.readouterr().err
    assert not out.exists()


def test_main_runs_examples_with_defaults(tmp_path):
    out = tmp_path / "diff"

    main([str(EXAMPLES / "reference"), str(EXAMPLES / "new"), str(out)])

    assert os.listdir(out) == ["diff_card.png"]
