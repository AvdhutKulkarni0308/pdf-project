from PyPDF2 import PdfReader, PdfWriter

def rotate_pdf(input_path, output_path, degrees=90):
    """Rotate all pages in a PDF by the given degrees (90, 180, or 270)."""
    if degrees not in [90, 180, 270]:
        raise ValueError("Rotation must be 90, 180, or 270 degrees")
    
    reader = PdfReader(input_path)
    writer = PdfWriter()

    for page in reader.pages:
        page.rotate(degrees)
        writer.add_page(page)

    if reader.metadata:
        writer.add_metadata(reader.metadata)

    with open(output_path, 'wb') as f:
        writer.write(f)
