
from pypdf import PdfReader
from pathlib import Path

def extract_pdf_text(pdf_path):

    reader = PdfReader(pdf_path)

    extracted_text = ""

    for page_number, page in enumerate(reader.pages, start=1):
        page_text = page.extract_text() or ""
        extracted_text += page_text + "\n"

    if not extracted_text.strip():
        raise ValueError("No readable text found in PDF.")

    print("PDF extracted successfully!")
    print("Total pages:", len(reader.pages))

    return extracted_text


if __name__ == "__main__":

    backend_folder = Path(__file__).parent

    pdf_path = backend_folder / "policy.pdf"

    policy_text = extract_pdf_text(pdf_path)

    output_path = backend_folder / "policy_text.txt"

    output_path.write_text(policy_text, encoding="utf-8")

    print("Extracted text saved successfully!")
    print("Saved at:", output_path)
