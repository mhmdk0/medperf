"""The reference model: hands in the two files the task asks for, without doing
any analysis. It needs no LLM, and gives the lowest reference score."""

from pathlib import Path

PREDICTIONS_PATH = Path("/mlcommons/volumes/predictions")


def main():
    (PREDICTIONS_PATH / "trace.md").write_text(
        "# Analysis trace\n\nNo analysis was performed: this is the reference model.\n"
    )
    (PREDICTIONS_PATH / "answer.txt").write_text("No answer.\n")
    print("Wrote trace.md and answer.txt")


if __name__ == "__main__":
    main()
