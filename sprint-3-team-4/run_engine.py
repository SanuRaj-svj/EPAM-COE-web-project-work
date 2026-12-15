
"""Run Team 4's Admissibility Confidence Engine on all Team 2 JSON files."""

import json
from pathlib import Path

from admissibility_engine import calculate_admissibility_confidence


BASE_DIR = Path(__file__).resolve().parent
INPUT_DIR = BASE_DIR / "sample_input"
OUTPUT_DIR = BASE_DIR / "sample_output"


def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    input_files = sorted(INPUT_DIR.glob("*.json"))

    if not input_files:
        print("No JSON input files found in sample_input.")
        return

    successful = 0
    failed = 0

    for input_file in input_files:
        try:
            with input_file.open("r", encoding="utf-8") as file:
                team2_data = json.load(file)

            result = calculate_admissibility_confidence(team2_data)

            output_data = {
                "case_number": team2_data.get("case_number"),
                "source_file": input_file.name,
                **result,
            }

            output_file = OUTPUT_DIR / f"{input_file.stem}.scored.json"

            with output_file.open("w", encoding="utf-8") as file:
                json.dump(output_data, file, indent=4, ensure_ascii=False)

            successful += 1

            print(
                f"SUCCESS: {input_file.name} -> "
                f"{output_file.name} "
                f"(Score: {result['admissibility_confidence_score']})"
            )

        except Exception as error:
            failed += 1
            print(f"FAILED: {input_file.name} -> {error}")

    print("\nProcessing complete.")
    print(f"Successful: {successful}")
    print(f"Failed: {failed}")


if __name__ == "__main__":
    main()
