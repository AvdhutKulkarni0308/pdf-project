from PyPDF2 import PdfReader, PdfWriter
import os

def split_pdf(input_path, page_number, output_folder='results'):
    reader = PdfReader(input_path)
    total_pages = len(reader.pages)
    
    if page_number < 1 or page_number >= total_pages:
        raise ValueError(f"Invalid page number. Please enter a number between 1 and {total_pages - 1}")
    
    os.makedirs(output_folder, exist_ok=True)

    # Create first part (pages 1 to page_number)
    writer1 = PdfWriter()
    for page in range(page_number):
        writer1.add_page(reader.pages[page])
    
    # Create second part (pages page_number+1 to end)
    writer2 = PdfWriter()
    for page in range(page_number, total_pages):
        writer2.add_page(reader.pages[page])
    
    import uuid
    output_path1 = f'part1_{uuid.uuid4().hex}.pdf'
    output_path2 = f'part2_{uuid.uuid4().hex}.pdf'
    
    with open(os.path.join(output_folder, output_path1), 'wb') as output1:
        writer1.write(output1)
    with open(os.path.join(output_folder, output_path2), 'wb') as output2:
        writer2.write(output2)
    
    return [output_path1, output_path2]