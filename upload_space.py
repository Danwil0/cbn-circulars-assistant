"""Upload the files the website needs to a Hugging Face Space.

Usage: python upload_space.py your-username/your-space
Log in first with `hf auth login`.
"""

import sys

from huggingface_hub import HfApi

# Only what app.py needs. The PDFs, the local database and .env stay on this computer.
INCLUDE = [
    "app.py",
    "requirements.txt",
    "README.md",
    "pyproject.toml",
    "src/**",
    "web/**",
    "data/catalogue.json",
    "data/extra_documents.json",
    "data/index/**",
]
EXCLUDE = ["**/__pycache__/**", "**/*.pyc", "**/*.egg-info/**", "web/staticfiles/**"]


def main() -> int:
    if len(sys.argv) != 2 or "/" not in sys.argv[1]:
        print(__doc__)
        return 1
    HfApi().upload_folder(
        folder_path=".",
        repo_id=sys.argv[1],
        repo_type="space",
        allow_patterns=INCLUDE,
        ignore_patterns=EXCLUDE,
        commit_message="Update site",
    )
    print(f"Uploaded. Watch the build at https://huggingface.co/spaces/{sys.argv[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
