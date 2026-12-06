import fitz  # PyMuPDF
import cv2
import numpy as np
from PIL import Image
import ezdxf
from io import BytesIO


def preprocess_image(image):
    """Apply Gaussian blur to reduce noise."""
    img = np.array(image)
    img = cv2.GaussianBlur(img, (5, 5), 0)
    return Image.fromarray(img)


def detect_background_color(image):
    """Detect the dominant background color using OpenCV histogram."""
    img = np.array(image)
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    hist = cv2.calcHist([gray], [0], None, [256], [0, 256])
    dominant_gray = np.argmax(hist)
    is_light_background = dominant_gray > 128
    dominant_color = np.zeros(3)
    for channel in range(3):
        hist = cv2.calcHist([img], [channel], None, [256], [0, 256])
        dominant_color[channel] = np.argmax(hist)
    return is_light_background, dominant_color


def remove_background(image, is_light_background, dominant_color, tolerance):
    """Remove background with specified tolerance."""
    img = np.array(image)
    lower = np.clip(dominant_color - tolerance, 0, 255)
    upper = np.clip(dominant_color + tolerance, 0, 255)
    mask = cv2.inRange(img, lower, upper)
    mask = cv2.bitwise_not(mask)
    result = cv2.bitwise_and(img, img, mask=mask)
    return Image.fromarray(result), mask


def clean_mask(mask):
    """Clean the mask using morphological operations."""
    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    return mask


def extract_contours(mask):
    """Extract contours from a binary mask."""
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return contours


def create_dxf(contours, output_path, image_width, image_height):
    """Create a DXF file from contours."""
    doc = ezdxf.new('R2010')
    msp = doc.modelspace()
    for contour in contours:
        points = [(point[0][0], image_height - point[0][1]) for point in contour]
        if len(points) > 1:
            msp.add_polyline2d(points)
    doc.saveas(output_path)


def process_pdf(pdf_path, output_dxf, tolerance):
    """Process PDF, extract image, remove background, and generate DXF."""
    pdf = fitz.open(pdf_path)
    page = pdf[0]
    image_list = page.get_images(full=True)
    if not image_list:
        raise ValueError("No images found in the PDF.")

    img_info = image_list[0]
    xref = img_info[0]
    base_image = pdf.extract_image(xref)
    image = Image.open(BytesIO(base_image["image"]))

    image = preprocess_image(image)
    is_light_background, dominant_color = detect_background_color(image)
    processed_image, mask = remove_background(image, is_light_background, dominant_color, tolerance)

    mask = cv2.cvtColor(np.array(processed_image), cv2.COLOR_RGB2GRAY)
    _, binary_mask = cv2.threshold(mask, 1, 255, cv2.THRESH_BINARY)
    binary_mask = clean_mask(binary_mask)

    contours = extract_contours(binary_mask)
    create_dxf(contours, output_dxf, image.width, image.height)

    pdf.close()