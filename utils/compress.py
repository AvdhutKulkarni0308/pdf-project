from PyPDF2 import PdfReader, PdfWriter

def compress_pdf(input_path):
    reader = PdfReader(input_path)
    writer = PdfWriter()

    for page in reader.pages:
        # Compress content streams before adding to writer
        page.compress_content_streams()
        writer.add_page(page)

    # Preserve metadata
    if reader.metadata:
        writer.add_metadata(reader.metadata)

    return writer