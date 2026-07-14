"""
Depth processing utilities for extracting depth values from depth images.
"""
import numpy as np


def extract_depth_at_bbox(depth_image, bbox, image_encoding='16UC1'):
    """
    Extract depth value at the center of a bounding box.

    Args:
        depth_image: numpy array of depth image
        bbox: list [xmin, ymin, xmax, ymax] in pixels
        image_encoding: '16UC1' (mm) or '32FC1' (m)

    Returns:
        float: depth in meters, or None if invalid
    """
    xmin, ymin, xmax, ymax = bbox

    # Calculate center point
    center_x = int((xmin + xmax) / 2)
    center_y = int((ymin + ymax) / 2)

    # Clamp to image bounds
    height, width = depth_image.shape[:2]
    center_x = max(0, min(center_x, width - 1))
    center_y = max(0, min(center_y, height - 1))

    # Extract depth at center
    depth_value = _get_depth_value(depth_image, center_y, center_x, image_encoding)

    # If center depth is invalid, sample a 3x3 region
    if depth_value is None or depth_value == 0 or np.isnan(depth_value):
        depth_value = _sample_depth_region(depth_image, center_y, center_x, image_encoding)

    return depth_value


def _get_depth_value(depth_image, y, x, encoding):
    """
    Get depth value at specific pixel coordinates.

    Args:
        depth_image: numpy array
        y, x: pixel coordinates
        encoding: '16UC1' or '32FC1'

    Returns:
        float: depth in meters, or None if invalid
    """
    try:
        raw_value = depth_image[y, x]

        if encoding == '16UC1':
            # 16-bit unsigned int, typically in millimeters
            if raw_value == 0:
                return None
            return float(raw_value) / 1000.0  # Convert mm to m
        elif encoding == '32FC1':
            # 32-bit float, typically in meters
            if raw_value == 0 or np.isnan(raw_value):
                return None
            return float(raw_value)
        else:
            return None
    except (IndexError, ValueError):
        return None


def _sample_depth_region(depth_image, center_y, center_x, encoding, region_size=3):
    """
    Sample a region around the center point to find valid depth.

    Args:
        depth_image: numpy array
        center_y, center_x: center pixel coordinates
        encoding: '16UC1' or '32FC1'
        region_size: size of sampling region (default 3x3)

    Returns:
        float: median depth in meters, or 1.0 if no valid depth found
    """
    height, width = depth_image.shape[:2]
    half_size = region_size // 2

    # Define region bounds
    y_min = max(0, center_y - half_size)
    y_max = min(height, center_y + half_size + 1)
    x_min = max(0, center_x - half_size)
    x_max = min(width, center_x + half_size + 1)

    # Extract region
    region = depth_image[y_min:y_max, x_min:x_max]

    # Collect valid depth values
    valid_depths = []
    for y in range(region.shape[0]):
        for x in range(region.shape[1]):
            depth = _get_depth_value(region, y, x, encoding)
            if depth is not None and depth > 0 and not np.isnan(depth):
                valid_depths.append(depth)

    # Return median of valid depths, or default 1.0m
    if valid_depths:
        return float(np.median(valid_depths))
    else:
        return 1.0  # Default fallback depth
