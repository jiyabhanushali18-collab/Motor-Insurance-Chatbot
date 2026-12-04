
import re
from pathlib import Path


def clean_text(text):

    # Replace Windows line endings
    text = text.replace("\r\n", "\n")

    # Remove extra spaces and tabs
    text = re.sub(r"[ \t]+", " ", text)

    # Remove excessive blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)

    # Remove spaces at the beginning and end
    text = text.strip()

    return text


if __name__ == "__main__":

    backend_folder = Path(__file__).parent

    input_path = backend_folder / "policy_text.txt"
    output_path = backend_folder / "cleaned_policy.txt"

    # Read extracted text
    text = input_path.read_text(encoding="utf-8")

    # Clean the text
    cleaned_text = clean_text(text)

    # Save cleaned text
    output_path.write_text(cleaned_text, encoding="utf-8")

    print("Text cleaning completed successfully!")
    print("Original characters:", len(text))
    print("Cleaned characters:", len(cleaned_text))
    print("Saved at:", output_path)
