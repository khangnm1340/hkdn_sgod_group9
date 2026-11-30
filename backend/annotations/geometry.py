
import math

RECTANGLE = "rectangle"
POLYGON = "polygon"
SHAPES = (RECTANGLE, POLYGON)


class GeometryError(ValueError):
    """An annotation shape is invalid for the image it belongs to."""


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _normalize_points(raw) -> list[tuple[float, float]]:
    if not isinstance(raw, (list, tuple)):
        raise GeometryError("Points must be a list of [x, y] pairs.")

    points = []
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise GeometryError("Each point must be an [x, y] pair.")
        x, y = item
        if not (_is_number(x) and _is_number(y)):
            raise GeometryError("Point coordinates must be finite numbers.")
        points.append((float(x), float(y)))
    return points


def _polygon_area(points: list[tuple[float, float]]) -> float:
    """Shoelace formula. Returns 0 for degenerate polygons such as a straight line."""
    twice_area = 0.0
    for i, (x1, y1) in enumerate(points):
        x2, y2 = points[(i + 1) % len(points)]
        twice_area += x1 * y2 - x2 * y1
    return abs(twice_area) / 2


def validate_shape(shape: str, raw_points, width: int, height: int) -> list[list[float]]:
    """Check a shape against its image size and return normalized points.

    Raises GeometryError with a message the user can act on.
    """
    if shape not in SHAPES:
        raise GeometryError(f"Unsupported shape '{shape}'. Use 'rectangle' or 'polygon'.")

    points = _normalize_points(raw_points)

    for x, y in points:
        if not (0 <= x <= width and 0 <= y <= height):
            raise GeometryError(
                f"Point ({x:g}, {y:g}) is outside the image ({width} x {height})."
            )

    if shape == RECTANGLE:
        if len(points) != 2:
            raise GeometryError("A rectangle needs exactly 2 points: top-left and bottom-right.")
        (x1, y1), (x2, y2) = points
        if not (x1 < x2 and y1 < y2):
            raise GeometryError(
                "Rectangle top-left must be strictly above and left of its bottom-right corner."
            )
    else:  # POLYGON
        if len(points) < 3:
            raise GeometryError("A polygon needs at least 3 points.")
        if _polygon_area(points) == 0:
            raise GeometryError("Polygon must enclose a non-zero area.")

    return [[x, y] for x, y in points]