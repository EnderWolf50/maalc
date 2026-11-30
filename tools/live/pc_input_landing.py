"""Condition D's visual evidence from two Settings captures, in 1280×720 game coordinates."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

GAME_SIZE = (1280, 720)
TAB_LEFT, TAB_RIGHT = 220, 360
TAB_CENTRES = (250, 306, 361, 417, 473)  # General, Graphics, Audio, Account, Misc.
ACCOUNT_TAB = 3
TAB_HALF_HEIGHT = 22
LIST_LEFT, LIST_MIDDLE, LIST_RIGHT = 390, 700, 1020
LIST_TOP, LIST_BOTTOM = 225, 489  # exclude the scrollbar and Confirm / Cancel
ANCHOR_HALF_HEIGHT = 18


@dataclass(frozen=True)
class SettingsView:
    grey: np.ndarray
    tab: int | None
    panel: np.ndarray  # colour Settings controls, clear of the tabs and animated background

    @classmethod
    def read(cls, image):
        image = cv2.resize(image, GAME_SIZE, interpolation=cv2.INTER_AREA)
        grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        return cls(grey, selected_tab(grey), image[195:588, 375:1090])


def tab_at(x, y) -> int | None:
    return next((i for i, cy in enumerate(TAB_CENTRES)
                 if TAB_LEFT <= x < TAB_RIGHT and abs(y - cy) < TAB_HALF_HEIGHT), None)


def selected_tab(image) -> int | None:
    """The five tab outlines must be present and exactly one must have a dark interior and bright rim."""
    selected = []
    for index, y in enumerate(TAB_CENTRES):
        row = image[y - 12:y + 12]
        interiors = [row[:, x:x + 7].mean() for x in (230, 340)]
        rims = [row[:, x:x + 3].mean() for x in (222, 354)]
        outlines = [row[:, x:x + 4].mean() for x in (218, 357)]
        if all(rim - inside > 65 for rim, inside in zip(rims, interiors)):
            selected.append(index)
        elif not all(inside - edge > 45 for inside, edge in zip(interiors, outlines)):
            return None
    return selected[0] if len(selected) == 1 else None


def vertical_match(source, search, centre) -> int | None:
    """Rows the source anchor moved. Weak matches and repeated patterns cannot establish a shift."""
    top = centre - ANCHOR_HALF_HEIGHT
    anchor = source[top:top + 2 * ANCHOR_HALF_HEIGHT]
    if np.count_nonzero(anchor) < 30:
        return None
    scores = cv2.matchTemplate(search, anchor, cv2.TM_CCOEFF_NORMED).ravel()
    best = int(scores.argmax())
    runners_up = scores[np.abs(np.arange(len(scores)) - best) > 3]
    if scores[best] < 0.78 or scores[best] - runners_up.max(initial=0) < 0.08:
        return None
    return best - top


def list_shift(before, after, start, end) -> int | None:
    x1, y1 = start
    x2, y2 = end
    if (abs(x2 - x1) > 12 or abs(y2 - y1) < 24
            or not all(LIST_LEFT <= x < LIST_RIGHT and LIST_TOP + ANCHOR_HALF_HEIGHT <= y <=
                       LIST_BOTTOM - ANCHOR_HALF_HEIGHT for x, y in (start, end))):
        return None
    # Match distinctive edges of the contents in both directions, using different columns so the two matches
    # cannot confirm a shift from the same pixels. The fixed parts of Settings are outside these crops.
    a, b = [cv2.Canny(image[LIST_TOP:LIST_BOTTOM, LIST_LEFT:LIST_RIGHT], 70, 140) for image in (before, after)]
    split = LIST_MIDDLE - LIST_LEFT
    from_start = vertical_match(a[:, :split], b[:, :split], y1 - LIST_TOP)
    to_end = vertical_match(b[:, split:], a[:, split:], y2 - LIST_TOP)
    if from_start is None or to_end is None or abs(from_start + to_end) > 3:
        return None
    return round((from_start - to_end) / 2)


def check(action, points, before: SettingsView, after: SettingsView) -> dict:
    """Report what the images establish about the requested landing and include the observed selection or shift."""
    first, last = before.tab, after.tab
    evidence = {"before_tab": first, "after_tab": last}
    result = "uncertain"
    if action == "click":
        target = tab_at(*points[0])
        evidence["target_tab"] = target
        if None not in (target, first, last):
            if first != last:
                result = "landed" if last == target else "missed"
            elif first != target and np.array_equal(before.panel, after.panel):
                result = "unchanged"
    elif None not in (first, last) and first != last:
        result = "missed"
    elif first is not None and first == last:
        start, end = points
        expected = end[1] - start[1]
        shift = list_shift(before.grey, after.grey, start, end)
        evidence.update(expected_dy=expected, observed_dy=shift)
        if shift == 0:
            if np.array_equal(before.panel, after.panel):
                result = "unchanged"
        elif shift is not None:
            result = "landed" if abs(shift - expected) <= max(8, abs(expected) * 0.25) else "missed"
    return {"result": result, **evidence}
