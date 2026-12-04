
import json
import re
from pathlib import Path


def split_into_chunks(text, chunk_size=1800, overlap=250):

    # Identify numbered legal sections
    sections = re.split(
        r'(?m)(?=^\s*\d{1,3}[A-Z]?\.\s+[A-Z])',
        text
    )

    chunks = []

    for section in sections:

        section = section.strip()

        if not section:
            continue

        # Separate section heading from its content
        lines = section.split("\n", 1)
        heading = lines[0].strip()

        body = lines[1] if len(lines) > 1 else ""

        # Split only at numbered subsection boundaries:
        # (1), (2), (3), etc.
        subsections = re.split(
            r'(?m)(?=^\s*\(\d+\)\s*)',
            body
        )

        # If no subsections exist, retain the complete section
        if len(subsections) <= 1:
            if len(section) <= chunk_size:
                chunks.append(section)
            else:
                chunks.extend(
                    split_long_text(section, chunk_size, overlap)
                )
            continue

        # Keep every legal subsection complete
        for subsection in subsections:

            subsection = subsection.strip()

            if not subsection:
                continue

            complete_chunk = heading + "\n" + subsection

            # Do not cut a legal subsection just to meet chunk_size
            chunks.append(complete_chunk.strip())

    return chunks


def split_long_text(text, chunk_size, overlap):

    # Sentence-based splitting for sections without numbered subsections
    sentences = re.split(r'(?<=[.!?])\s+', text)

    chunks = []
    current = ""

    for sentence in sentences:

        if len(current) + len(sentence) + 1 <= chunk_size:
            current += (" " if current else "") + sentence

        else:
            if current:
                chunks.append(current.strip())

            if len(sentence) > chunk_size:
                start = 0

                while start < len(sentence):
                    end = min(start + chunk_size, len(sentence))
                    chunks.append(sentence[start:end].strip())

                    if end == len(sentence):
                        break

                    start = end - overlap

                current = ""
            else:
                current = sentence

    if current:
        chunks.append(current.strip())

    return chunks


if __name__ == "__main__":

    backend_folder = Path(__file__).parent

    input_path = backend_folder / "cleaned_policy.txt"
    output_path = backend_folder / "policy_chunks.json"

    text = input_path.read_text(encoding="utf-8")

    chunks = split_into_chunks(text)

    chunk_data = []

    for index, chunk in enumerate(chunks, start=1):

        chunk_data.append({
            "chunk_id": index,
            "content": chunk
        })

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(
            chunk_data,
            file,
            ensure_ascii=False,
            indent=4
        )

    print("Document chunking completed!")
    print("Total chunks:", len(chunks))
    print("Saved at:", output_path)
